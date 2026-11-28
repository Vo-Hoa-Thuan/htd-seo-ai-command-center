"""Gemini LLM Connector with Real API Verification, Evidence Pack enforcement, and Token Usage tracking."""
from typing import Any, Dict, Optional, Tuple
import requests

from core.config import settings
from core.db import DatabaseManager, db_manager
from core.logging_utils import get_logger
from core.provider_diagnostics import classify_gemini_http,record_gemini_diagnostic,gemini_fingerprint,mark_gemini_verified
from core.db import utc_now_iso
from core.automation_runtime import RuntimeStore
import uuid

logger = get_logger("gemini_connector")

GEMINI_REST_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiLLMConnector:
    """Wrapper for Gemini API that enforces HTD Evidence Pack, real API connection testing, and privacy controls."""

    def __init__(
        self,
        db: Optional[DatabaseManager] = None,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        http_session: Optional[requests.Session] = None,
    ):
        self.db = db or db_manager
        self.api_key = (api_key if api_key is not None else settings.gemini_api_key).strip()
        self.model_name = str(model_name or settings.gemini_model_name).strip().removeprefix('models/')
        self.http = http_session or requests

    def test_connection(self) -> Tuple[bool, str]:
        """Explicit generation-capability probe, never just a models GET.

        Only a user's connection check invokes this path. No website data is
        sent and the response cannot become an article or independent QA proof.
        """
        if not self.api_key:return False,"Thiếu GEMINI_API_KEY trong .env."
        fingerprint=gemini_fingerprint(self.model_name,self.api_key)
        owner=uuid.uuid4().hex;store=RuntimeStore(self.db)
        resource='gemini-verification:'+fingerprint
        if not store.acquire(resource,owner,60):return False,"Đang có yêu cầu xác minh Gemini; chờ kết quả trước."
        reservation=None;code='GEMINI_INVALID_RESPONSE';http_status=0
        try:
            reserve=512 if self.model_name.startswith('gemini-2.5-flash') else 512+settings.gemini_max_output_tokens
            cost=max(0.0,settings.qa_reviewer_call_cost_reserve_usd)
            with self.db.connect() as conn:
                conn.execute('BEGIN IMMEDIATE')
                used=conn.execute("SELECT COALESCE(SUM(total_tokens),0),COALESCE(SUM(cost_usd),0) FROM token_usage_log WHERE SUBSTR(created_at,1,10)=SUBSTR(?,1,10)",(utc_now_iso(),)).fetchone()
                if used[0]+reserve>settings.daily_token_budget or used[1]+cost>settings.daily_api_cost_limit_usd:
                    return False,"BUDGET_EXCEEDED: không đủ ngân sách để xác minh Gemini."
                reservation=conn.execute("INSERT INTO token_usage_log (job_id,module,model_name,total_tokens,cost_usd,created_at) VALUES (?,'GEMINI_GENERATION_PROBE_RESERVED',?,?,?,?)",('gemini-verify:'+owner,self.model_name,reserve,cost,utc_now_iso())).lastrowid
            generation={'temperature':0,'maxOutputTokens':64}
            if self.model_name.startswith('gemini-2.5-flash'):generation['thinkingConfig']={'thinkingBudget':0}
            response=self.http.post(f"{GEMINI_REST_BASE}/{self.model_name}:generateContent",headers={'x-goog-api-key':self.api_key},json={'contents':[{'role':'user','parts':[{'text':'Reply with OK only.'}]}],'generationConfig':generation},timeout=(5,20),allow_redirects=False)
            http_status=response.status_code
            try:body=response.json()
            except (ValueError,TypeError):body={}
            if http_status!=200:
                code=classify_gemini_http(http_status,body)
                raise ValueError(code)
            candidates=body.get('candidates',[]) if isinstance(body,dict) else []
            candidate=candidates[0] if candidates and isinstance(candidates[0],dict) else {}
            usage=body.get('usageMetadata',{}) if isinstance(body,dict) else {}
            text=''.join(str(part.get('text','')) for part in candidate.get('content',{}).get('parts',[]) if isinstance(part,dict)).strip()
            finish=candidate.get('finishReason')
            consumed=int(usage.get('totalTokenCount',0)) if isinstance(usage,dict) else 0
            if finish not in ('STOP','MAX_TOKENS') or not (text or (finish=='MAX_TOKENS' and consumed>0)):
                raise ValueError(code)
            mark_gemini_verified(self.db,self.model_name,self.api_key)
            self.db.execute("UPDATE token_usage_log SET module='GEMINI_GENERATION_PROBE_VERIFIED',total_tokens=? WHERE id=?",(max(reserve,consumed),reservation))
            return True,f"[LIVE_GENERATION] Đã xác minh quyền tạo nội dung Gemini: {self.model_name}. Có thể bấm START ALL."
        except Exception as exc:
            if isinstance(exc,requests.Timeout):code='GEMINI_TIMEOUT'
            elif isinstance(exc,requests.ConnectionError):code='GEMINI_CONNECTION_ERROR'
            record_gemini_diagnostic(self.db,self.model_name,code,http_status,credential_fingerprint=fingerprint)
            if reservation:self.db.execute("UPDATE token_usage_log SET module='GEMINI_GENERATION_PROBE_FAILED' WHERE id=?",(reservation,))
            from services.workflow_status import REASONS
            return False,REASONS.get(code,'Gemini chưa chấp nhận yêu cầu tạo nội dung.')+' ['+code+']'
        finally:store.release(resource,owner)

    def generate_with_evidence(
        self,
        system_instruction: str,
        user_prompt: str,
        include_gsc_ga4: bool = False,
    ) -> Dict[str, Any]:
        """Call Gemini API (`generateContent`) with the compiled HTD Evidence Pack, respecting GSC/GA4 privacy toggle."""
        if include_gsc_ga4 and not settings.allow_send_gsc_ga4_to_ai:
            logger.info("GSC/GA4 evidence sending to external LLM is disabled by policy (`ALLOW_SEND_GSC_GA4_TO_AI=false`).")

        if not self.api_key:
            return {
                "status": "FALLBACK_DETERMINISTIC",
                "model": "HTD-Intent-Specific-Evidence-Engine-v2",
                "text": "",
                "prompt_tokens": len(user_prompt.split()),
                "completion_tokens": 0,
            }

        error_code='GEMINI_INVALID_RESPONSE'
        http_status=0
        try:
            endpoint = f"{GEMINI_REST_BASE}/{self.model_name}:generateContent"
            payload = {
                "systemInstruction": {"parts": [{"text": system_instruction}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": settings.gemini_temperature,
                    "maxOutputTokens": settings.gemini_max_output_tokens,
                },
            }
            resp = self.http.post(
                endpoint,
                headers={"x-goog-api-key": self.api_key},
                json=payload,
                timeout=60,
            )
            if resp.status_code != 200:
                http_status=resp.status_code
                try:error_body=resp.json()
                except (ValueError,TypeError):error_body={}
                error_code=classify_gemini_http(http_status,error_body)
                raise RuntimeError(error_code)

            body = resp.json()
            candidates = body.get("candidates", [])
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            text_out = "".join(p.get("text", "") for p in parts).strip()
            if not text_out:
                error_code='GEMINI_CONTENT_BLOCKED' if body.get('promptFeedback',{}).get('blockReason') else 'GEMINI_EMPTY_OUTPUT'
                raise ValueError(error_code)
            if candidates[0].get('finishReason','STOP')!='STOP':
                error_code='GEMINI_INCOMPLETE_OUTPUT'
                raise ValueError(error_code)
            usage = body.get("usageMetadata", {})
            p_tokens = int(usage.get("promptTokenCount", len(user_prompt) // 4))
            c_tokens = int(usage.get("candidatesTokenCount", len(text_out) // 4))

            self.db.log_audit(
                actor="Gemini_LLM",
                action_type="GENERATE_CONTENT_LIVE",
                entity_type="llm_call",
                entity_id=self.model_name,
                details={
                    "prompt_tokens": p_tokens,
                    "completion_tokens": c_tokens,
                    "output_chars": len(text_out),
                },
                status="SUCCESS",
            )
            record_gemini_diagnostic(self.db,self.model_name,credential_fingerprint=gemini_fingerprint(self.model_name,self.api_key))
            return {
                "status": "LIVE_GEMINI",
                "model": self.model_name,
                "text": text_out,
                "prompt_tokens": p_tokens,
                "completion_tokens": c_tokens,
            }
        except Exception as exc:
            if isinstance(exc,requests.Timeout):error_code='GEMINI_TIMEOUT'
            elif isinstance(exc,requests.ConnectionError):error_code='GEMINI_CONNECTION_ERROR'
            record_gemini_diagnostic(self.db,self.model_name,error_code,http_status,credential_fingerprint=gemini_fingerprint(self.model_name,self.api_key))
            logger.warning("Gemini generation failed: %s (HTTP %s); AI output not verified.",error_code,http_status or 'unavailable')
            return {
                "status": "FALLBACK_DETERMINISTIC",
                "model": "HTD-Intent-Specific-Evidence-Engine-v2",
                "text": "",
                "error": error_code,
                "error_code": error_code,
                "http_status": http_status,
                "prompt_tokens": len(user_prompt.split()),
                "completion_tokens": 0,
            }
