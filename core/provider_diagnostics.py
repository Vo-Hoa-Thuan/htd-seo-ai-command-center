"""Store only classified Gemini failures, without provider bodies or credentials."""
import json
import hashlib
import uuid
from core.db import utc_now_iso

GEMINI_ERROR_CODES={
    'GEMINI_FREE_TIER_UNAVAILABLE','GEMINI_PERMISSION_DENIED',
    'GEMINI_INVALID_CREDENTIAL','GEMINI_RATE_LIMITED','GEMINI_MODEL_UNAVAILABLE',
    'GEMINI_HTTP_ERROR','GEMINI_TIMEOUT','GEMINI_CONNECTION_ERROR',
    'GEMINI_INVALID_RESPONSE','GEMINI_EMPTY_OUTPUT','GEMINI_INCOMPLETE_OUTPUT',
    'GEMINI_CONTENT_BLOCKED',
}
PERMANENT_GEMINI_ERRORS={'GEMINI_FREE_TIER_UNAVAILABLE','GEMINI_PERMISSION_DENIED','GEMINI_INVALID_CREDENTIAL','GEMINI_MODEL_UNAVAILABLE'}


def gemini_fingerprint(model,key):
    return hashlib.sha256(('gemini\0'+str(model)+'\0'+str(key)).encode()).hexdigest()


def gemini_config(db):
    row=db.fetch_one("SELECT config_json FROM integration_settings WHERE service_name='gemini_llm_api'") or {}
    try:config=json.loads(row.get('config_json') or '{}')
    except (ValueError,TypeError):config={}
    return config if isinstance(config,dict) else {}


def blocked_gemini_reason(db,model,key):
    diagnostic=gemini_config(db).get('last_generation_error')
    if isinstance(diagnostic,dict) and diagnostic.get('code') in PERMANENT_GEMINI_ERRORS and diagnostic.get('credential_fingerprint')==gemini_fingerprint(model,key):
        return diagnostic['code']
    return ''


def gemini_cache_revision(db,model,key):
    fingerprint=gemini_fingerprint(model,key)
    verification=gemini_config(db).get('generation_verification') or {}
    revision=verification.get('revision','') if isinstance(verification,dict) and verification.get('credential_fingerprint')==fingerprint else ''
    return fingerprint+':'+revision


def mark_gemini_verified(db,model,key):
    with db.connect() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row=conn.execute("SELECT config_json FROM integration_settings WHERE service_name='gemini_llm_api'").fetchone()
        try:config=json.loads(row['config_json'] or '{}') if row else {}
        except (ValueError,TypeError):config={}
        if not isinstance(config,dict):config={}
        config['last_generation_error']=None
        config['generation_verification']={'model':model,'credential_fingerprint':gemini_fingerprint(model,key),'revision':uuid.uuid4().hex,'verified_at':utc_now_iso()}
        conn.execute("INSERT INTO integration_settings (service_name,status,data_mode,config_json,updated_at) VALUES ('gemini_llm_api','CONNECTED','LIVE',?,?) ON CONFLICT(service_name) DO UPDATE SET status=excluded.status,data_mode=excluded.data_mode,config_json=excluded.config_json,updated_at=excluded.updated_at",(json.dumps(config),utc_now_iso()))


def classify_gemini_http(status,body):
    error=body.get('error',{}) if isinstance(body,dict) else {}
    message=str(error.get('message','')).lower() if isinstance(error,dict) else ''
    if status==403 and 'free tier is not available for this project' in message:
        return 'GEMINI_FREE_TIER_UNAVAILABLE'
    return {401:'GEMINI_INVALID_CREDENTIAL',403:'GEMINI_PERMISSION_DENIED',404:'GEMINI_MODEL_UNAVAILABLE',429:'GEMINI_RATE_LIMITED'}.get(status,'GEMINI_HTTP_ERROR')


def record_gemini_diagnostic(db,model,code='',http_status=0,*,observed_at=None,source='API_RESPONSE',credential_fingerprint=''):
    if code and code not in GEMINI_ERROR_CODES:return False
    if source not in ('API_RESPONSE','RECORDED_APP_LOG'):return False
    diagnostic={'code':code,'model':model,'http_status':int(http_status),'observed_at':observed_at or utc_now_iso(),'source':source} if code else None
    if diagnostic and len(credential_fingerprint)==64:diagnostic['credential_fingerprint']=credential_fingerprint
    try:
        with db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute("SELECT config_json FROM integration_settings WHERE service_name='gemini_llm_api'").fetchone()
            try:config=json.loads(row['config_json'] or '{}') if row else {}
            except (ValueError,TypeError):config={}
            if not isinstance(config,dict):config={}
            config['last_generation_error']=diagnostic
            conn.execute("INSERT INTO integration_settings (service_name,status,data_mode,config_json,updated_at) VALUES ('gemini_llm_api','NOT_VERIFIED','LIVE',?,?) ON CONFLICT(service_name) DO UPDATE SET config_json=excluded.config_json,updated_at=excluded.updated_at",(json.dumps(config),utc_now_iso()))
        return True
    except Exception:return False
