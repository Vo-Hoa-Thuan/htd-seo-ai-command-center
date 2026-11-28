"""Groq transport for independent QA only. No implicit retries or fallback PASS."""
import json
import requests
from core.config import settings

GROQ_API_BASE = 'https://api.groq.com/openai/v1'


class GroqReviewerConnector:
    def __init__(self, http_session=None, api_key=None, model=None):
        self.http = http_session or requests
        self.api_key = (settings.groq_api_key if api_key is None else api_key).strip()
        self.model = model or settings.groq_model_name

    def test_connection(self):
        if not self.api_key:
            return False, 'MISSING_CREDENTIAL: GROQ_API_KEY'
        try:
            response = self.http.get(GROQ_API_BASE+'/models', headers={'Authorization':'Bearer '+self.api_key}, timeout=(5,15), allow_redirects=False)
            if response.status_code != 200:
                return False, 'GROQ_HTTP_'+str(response.status_code)
            if not any(m.get('id')==self.model for m in response.json().get('data',[]) if isinstance(m,dict)):
                return False, 'MODEL_NOT_AVAILABLE: '+self.model
            return True, 'LIVE: model accessible; this is not a QA review result'
        except Exception as exc:
            return False, 'GROQ_CONNECTION_'+type(exc).__name__

    def request_payload(self, system, payload, schema, max_output_tokens):
        request = {'model':self.model, 'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}],
                   'temperature':0, 'max_completion_tokens':max_output_tokens,
                   'response_format':{'type':'json_schema','json_schema':{'name':'htd_independent_review','strict':True,'schema':schema}}}
        if self.model.startswith('openai/gpt-oss-'):
            request['reasoning_effort']='low'
        return request

    def review_json(self, system, payload, schema, max_output_tokens, timeout):
        if not self.api_key:
            return {'status':'NOT_VERIFIED','reason':'MISSING_CREDENTIAL'}
        request=self.request_payload(system,payload,schema,max_output_tokens)
        response = self.http.post(GROQ_API_BASE+'/chat/completions',headers={'Authorization':'Bearer '+self.api_key},json=request,
                                  timeout=(5,max(1,min(60,timeout))),allow_redirects=False)
        if response.status_code != 200:
            try:retry=max(0,min(86400,float(response.headers.get('retry-after',0))))
            except (ValueError,TypeError):retry=0
            day=False
            if response.status_code==429:
                try:
                    error=response.json().get('error',{});message=str(error.get('message','')).lower()
                    day='tokens per day' in message or 'requests per day' in message or '(tpd)' in message or '(rpd)' in message
                except (ValueError,TypeError,AttributeError):pass
            return {'status':'NOT_VERIFIED','reason':'HTTP_'+str(response.status_code),'retry_after_seconds':retry,'daily_limit':day}
        try:
            body=response.json();choice=body['choices'][0];message=choice['message']
            if not isinstance(choice,dict) or not isinstance(message,dict):raise ValueError()
        except (ValueError,KeyError,IndexError,TypeError):
            return {'status':'NOT_VERIFIED','reason':'INVALID_REVIEW_RESPONSE'}
        if message.get('refusal'):
            return {'status':'NOT_VERIFIED','reason':'REVIEW_REFUSED'}
        if choice.get('finish_reason')!='stop':
            return {'status':'NOT_VERIFIED','reason':'INCOMPLETE_REVIEW'}
        if not isinstance(message.get('content'),str) or not message['content'].strip():
            return {'status':'NOT_VERIFIED','reason':'INVALID_REVIEW_RESPONSE'}
        return {'status':'COMPLETE','text':message['content'],'usage':body.get('usage',{})}
