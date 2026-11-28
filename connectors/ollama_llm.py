"""Local-only writer transport. Never pulls a model or falls back to a cloud API."""
import hashlib
import json
import re
import uuid
from urllib.parse import urlsplit

import requests

from core.config import settings
from core.db import db_manager, utc_now_iso
from core.automation_runtime import RuntimeStore


OLLAMA_ERRORS = {
    'OLLAMA_NOT_RUNNING', 'OLLAMA_TIMEOUT', 'OLLAMA_MODEL_NOT_INSTALLED',
    'OLLAMA_REMOTE_MODEL_BLOCKED', 'OLLAMA_INVALID_CONFIGURATION',
    'OLLAMA_INVALID_RESPONSE', 'OLLAMA_EMPTY_OUTPUT', 'OLLAMA_INCOMPLETE_OUTPUT',
    'OLLAMA_CONTEXT_LIMIT', 'OLLAMA_HTTP_ERROR', 'OLLAMA_BUSY', 'BUDGET_EXCEEDED',
}


class OllamaError(ValueError):
    pass


def local_endpoint(value):
    """Pin localhost to loopback; credentials, redirects and proxies are forbidden."""
    try:
        parsed = urlsplit(value)
        port = parsed.port or 11434
        valid = (parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost', '::1')
                 and not parsed.username and not parsed.password and parsed.path in ('', '/')
                 and not parsed.query and not parsed.fragment and 1 <= port <= 65535)
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise OllamaError('OLLAMA_INVALID_CONFIGURATION')
    host = '[::1]' if parsed.hostname == '::1' else '127.0.0.1'
    return f'http://{host}:{port}'


class OllamaLLMConnector:
    def __init__(self, db=None, http_session=None):
        self.db = db or db_manager
        self.model_name = settings.ollama_model_name.strip()
        self.base_url = local_endpoint(settings.ollama_base_url)
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,119}', self.model_name):
            raise OllamaError('OLLAMA_INVALID_CONFIGURATION')
        if 'cloud' in self.model_name.lower():
            raise OllamaError('OLLAMA_REMOTE_MODEL_BLOCKED')
        self.context = max(2048, min(65536, settings.ollama_context_length))
        self.output_tokens = max(64, min(16384, settings.ollama_max_output_tokens))
        self.timeout = max(10, min(900, settings.ollama_timeout_seconds))
        if self.output_tokens >= self.context:
            raise OllamaError('OLLAMA_INVALID_CONFIGURATION')
        self.http = http_session or requests.Session()
        if http_session is None:
            self.http.trust_env = False
        self.job_id = ''
        self.module = 'LOCAL_WRITER'

    def _request(self, method, path, **kwargs):
        try:
            response = getattr(self.http, method)(self.base_url + path, timeout=(3, self.timeout),
                                                 allow_redirects=False, **kwargs)
            if response.status_code == 404:
                raise OllamaError('OLLAMA_MODEL_NOT_INSTALLED')
            if response.status_code != 200:
                raise OllamaError('OLLAMA_HTTP_ERROR')
            data = response.json()
            if not isinstance(data, dict) or data.get('error'):
                raise OllamaError('OLLAMA_INVALID_RESPONSE')
            return data
        except requests.Timeout:
            raise OllamaError('OLLAMA_TIMEOUT') from None
        except requests.ConnectionError:
            raise OllamaError('OLLAMA_NOT_RUNNING') from None
        except requests.RequestException:
            raise OllamaError('OLLAMA_HTTP_ERROR') from None
        except (ValueError, TypeError, KeyError) as exc:
            if isinstance(exc, OllamaError):
                raise
            raise OllamaError('OLLAMA_INVALID_RESPONSE') from None

    def model_info(self):
        models = self._request('get', '/api/tags').get('models', [])
        if not isinstance(models, list):
            raise OllamaError('OLLAMA_INVALID_RESPONSE')
        item = next((m for m in models if isinstance(m, dict) and m.get('name') == self.model_name), None)
        if not item:
            raise OllamaError('OLLAMA_MODEL_NOT_INSTALLED')
        info = self._request('post', '/api/show', json={'model': self.model_name})
        if any(obj.get(k) for obj in (item, info) for k in ('remote_host', 'remote_model')):
            raise OllamaError('OLLAMA_REMOTE_MODEL_BLOCKED')
        capabilities = info.get('capabilities', [])
        if not isinstance(capabilities, list) or 'completion' not in capabilities:
            raise OllamaError('OLLAMA_INVALID_CONFIGURATION')
        model_data = info.get('model_info', {})
        if not isinstance(model_data, dict):
            raise OllamaError('OLLAMA_INVALID_RESPONSE')
        lengths = [v for k, v in model_data.items() if k.endswith('.context_length') and type(v) is int]
        if lengths and self.context > max(lengths):
            raise OllamaError('OLLAMA_CONTEXT_LIMIT')
        if not isinstance(item.get('digest'), str) or not item['digest']:
            raise OllamaError('OLLAMA_INVALID_RESPONSE')
        return item

    def cache_identity(self):
        item = self.model_info()
        row = self.db.fetch_one("SELECT config_json FROM integration_settings WHERE service_name='ollama_llm_api'") or {}
        try:
            config = json.loads(row.get('config_json') or '{}')
        except (ValueError, TypeError):
            config = {}
        revision = config.get('verification_revision', '') if isinstance(config, dict) and config.get('model') == self.model_name and config.get('endpoint') == self.base_url else ''
        return hashlib.sha256(json.dumps(['ollama-local-v2', self.base_url, self.model_name,
                                         item['digest'], self.context, self.output_tokens, revision]).encode()).hexdigest()

    def record(self, code='', *, verified=False):
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute("SELECT config_json FROM integration_settings WHERE service_name='ollama_llm_api'").fetchone()
            try:
                config = json.loads(row['config_json'] or '{}') if row else {}
            except (ValueError, TypeError):
                config = {}
            if not isinstance(config, dict):
                config = {}
            if config.get('model') != self.model_name or config.get('endpoint') != self.base_url:
                config = {}
            config.update(model=self.model_name, endpoint=self.base_url, observed_at=utc_now_iso(),
                          last_error=code if code in OLLAMA_ERRORS else '')
            if verified:
                config.update(verified_at=utc_now_iso(), verification_revision=uuid.uuid4().hex)
            status = 'NOT_VERIFIED' if code else 'CONNECTED'
            conn.execute("INSERT INTO integration_settings (service_name,status,data_mode,config_json,updated_at) VALUES ('ollama_llm_api',?,'LOCAL',?,?) ON CONFLICT(service_name) DO UPDATE SET status=excluded.status,data_mode=excluded.data_mode,config_json=excluded.config_json,updated_at=excluded.updated_at",
                         (status, json.dumps(config), utc_now_iso()))

    def generate_with_evidence(self, system_instruction, user_prompt, include_gsc_ga4=False,
                               response_schema=None, job_id=None, module=None, max_output_tokens=None):
        owner = uuid.uuid4().hex
        store = RuntimeStore(self.db)
        resource = 'ollama-local-inference'
        reservation = None
        acquired = False
        try:
            acquired = store.acquire(resource, owner, self.timeout + 45)
            if not acquired:
                raise OllamaError('OLLAMA_BUSY')
            self.model_info()  # Includes cloud-model rejection before any prompt is sent.
            output = min(self.output_tokens, max_output_tokens or self.output_tokens)
            # UTF-8 bytes conservatively bound prompt tokens; never silently truncate evidence.
            prompt_bound = len((system_instruction + '\n' + user_prompt).encode('utf-8')) + 256
            if prompt_bound + output > self.context:
                raise OllamaError('OLLAMA_CONTEXT_LIMIT')
            with self.db.connect() as conn:
                conn.execute('BEGIN IMMEDIATE')
                used = conn.execute("SELECT COALESCE(SUM(total_tokens),0) FROM token_usage_log WHERE SUBSTR(created_at,1,10)=SUBSTR(?,1,10)", (utc_now_iso(),)).fetchone()[0]
                if used + prompt_bound + output > settings.daily_token_budget:
                    raise OllamaError('BUDGET_EXCEEDED')
                reservation = conn.execute("INSERT INTO token_usage_log (job_id,module,model_name,total_tokens,cost_usd,created_at) VALUES (?,?,?,?,0,?)",
                                           (job_id or self.job_id, 'OLLAMA_LOCAL_' + (module or self.module) + '_RESERVED',
                                            'ollama/' + self.model_name, prompt_bound + output, utc_now_iso())).lastrowid
            effective_context = min(self.context, max(4096, ((prompt_bound + output + 2047) // 2048) * 2048))
            payload = {'model': self.model_name, 'stream': False, 'think': False, 'keep_alive': '5m',
                       'messages': [{'role': 'system', 'content': system_instruction}, {'role': 'user', 'content': user_prompt}],
                       'options': {'temperature': 0.2, 'num_ctx': effective_context, 'num_predict': output}}
            if response_schema is not None:
                payload['format'] = response_schema
            body = self._request('post', '/api/chat', json=payload)
            if body.get('done') is not True or body.get('done_reason') != 'stop':
                raise OllamaError('OLLAMA_INCOMPLETE_OUTPUT')
            if body.get('model') != self.model_name:
                raise OllamaError('OLLAMA_INVALID_RESPONSE')
            message = body.get('message')
            if not isinstance(message, dict) or message.get('role') != 'assistant' or message.get('tool_calls'):
                raise OllamaError('OLLAMA_INVALID_RESPONSE')
            text = message.get('content')
            if not isinstance(text, str) or not text.strip():
                raise OllamaError('OLLAMA_EMPTY_OUTPUT')
            p, c = body.get('prompt_eval_count'), body.get('eval_count')
            if type(p) is not int or type(c) is not int or p <= 0 or c <= 0 or p + c > self.context:
                raise OllamaError('OLLAMA_INVALID_RESPONSE')
            self.db.execute("UPDATE token_usage_log SET module='OLLAMA_LOCAL_COMPLETE',prompt_tokens=?,completion_tokens=?,total_tokens=? WHERE id=?", (p, c, p + c, reservation))
            self.record()
            return {'status': 'LOCAL_OLLAMA', 'provider': 'ollama', 'model': self.model_name, 'text': text.strip(),
                    'prompt_tokens': p, 'completion_tokens': c, 'cost_usd': 0.0, 'usage_id': reservation}
        except OllamaError as exc:
            code = str(exc)
            if code != 'OLLAMA_BUSY':
                self.record(code)
            if reservation:
                self.db.execute("UPDATE token_usage_log SET module='OLLAMA_LOCAL_FAILED' WHERE id=?", (reservation,))
            return {'status': 'NOT_VERIFIED', 'provider': 'ollama', 'model': self.model_name,
                    'text': '', 'error_code': code, 'error': code}
        finally:
            if acquired:
                store.release(resource, owner)

    def test_connection(self):
        result = self.generate_with_evidence('Follow the instruction. Return plain text only.', 'Reply OK only.',
                                             module='PROBE', max_output_tokens=32)
        if result['status'] != 'LOCAL_OLLAMA':
            return False, result['error_code']
        self.record(verified=True)
        return True, 'Đã xác minh Ollama local tạo được nội dung. Không gọi API trả phí; bài vẫn phải qua QA và bạn duyệt.'
