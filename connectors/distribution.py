"""Official-API blueprints and encrypted mock connection verification.

No LIVE publisher, browser automation, SMTP, OAuth bypass or messaging client.
Unsupported channels still support locally prepared manual drafts.
"""
import json
import re
from datetime import datetime,timedelta,timezone
from unittest.mock import Mock

from connectors.google_oauth import EncryptedTokenStore
from connectors.woocommerce_categories import digest
from core.config import settings
from core.db import utc_now_iso
from services.keyword_intelligence import parsed

CHANNELS={
 'youtube':{'name':'YouTube','source':'youtube','medium':'organic_video','mock_publish':True,'video_required':True,
    'scopes':['https://www.googleapis.com/auth/youtube.upload'],'docs':'https://developers.google.com/youtube/data/reference/rest/v3/videos/insert'},
 'facebook_page':{'name':'Facebook Page','source':'facebook','medium':'social','mock_publish':True,'scopes':['pages_manage_posts'],'docs':'https://developers.facebook.com/docs/pages-api/posts/'},
 'facebook_group':{'name':'Facebook Groups','source':'facebook','medium':'social','mock_publish':False,'reason':'NO_VERIFIED_OFFICIAL_GROUP_PUBLISH_ADAPTER','scopes':[],'docs':'https://developers.facebook.com/docs/graph-api/changelog/version19.0/'},
 'tiktok':{'name':'TikTok','source':'tiktok','medium':'organic_video','mock_publish':True,'video_required':True,'scopes':['video.publish'],'docs':'https://developers.tiktok.com/doc/content-posting-api-get-started'},
 'zalo_oa':{'name':'Zalo OA','source':'zalo','medium':'social','mock_publish':True,'scopes':[],'docs':'https://developers.zalo.me/docs/official-account'},
 'email':{'name':'Email consent list','source':'newsletter','medium':'email','mock_publish':True,'scopes':[],'docs':None,'reason':'OFFICIAL_PROVIDER_AND_CONSENT_CONFIGURATION_REQUIRED'},
 'partner':{'name':'Website đối tác','source':'partner','medium':'referral','mock_publish':False,'scopes':[],'docs':None,'reason':'NO_UNIVERSAL_OFFICIAL_PARTNER_CMS_ADAPTER'},
}


def require_mock(client):
    if not isinstance(client,Mock) or client._mock_wraps is not None:raise PermissionError('LIVE_DISTRIBUTION_API_DISABLED')


def require_mock_account(channel,account,client):
    require_mock(client);proof=client.inspect_account()
    if (not isinstance(proof,dict) or proof.get('verified') is not True or proof.get('data_mode')!='MOCK'
        or proof.get('account')!=account or proof.get('channel')!=channel or proof.get('oauth_authorized') is not True
        or proof.get('publish_permission_verified') is not True or not set(CHANNELS[channel]['scopes'])<=set(proof.get('scopes',[]))):raise PermissionError('ACCOUNT_OR_PERMISSION_NOT_VERIFIED')
    return proof


class DistributionConnections:
    def __init__(self,db,now=None):self.db=db;self.fixed_now=now
    @property
    def now(self):return self.fixed_now or datetime.now(timezone.utc)

    def _store(self,ref):
        if not isinstance(ref,str) or not re.fullmatch(r'[a-f0-9]{64}\.enc',ref):raise ValueError('INVALID_DISTRIBUTION_SECRET_REFERENCE')
        return EncryptedTokenStore(token_path=settings.secrets_dir/'distribution'/ref,auto_generate_local_key_if_missing=False)

    def register_mock(self,channel,account,client,credential):
        if channel not in CHANNELS or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',str(account or '')):raise ValueError('INVALID_CHANNEL_ACCOUNT')
        require_mock(client)
        id=digest([channel,account]);status='ERROR';ref=None;expires=None;metadata={}
        if not CHANNELS[channel]['mock_publish']:return self.status(channel,account)
        try:
            require_mock_account(channel,account,client)
            if not isinstance(credential,dict) or not isinstance(credential.get('access_token'),str) or not credential['access_token']:raise ValueError('MOCK_CREDENTIAL_REQUIRED')
            ref=id+'.enc';self._store(ref).save_token(credential)
            expires=(self.now+timedelta(hours=24)).strftime('%Y-%m-%d %H:%M:%S UTC')
            metadata={'channel':channel,'account':account,'scopes':sorted(CHANNELS[channel]['scopes']),
                'credential_hash':digest(credential),'oauth_verified':'MOCK_ONLY','live_publishing_supported':False}
            status='CONNECTED'
        except Exception as exc:
            safe_codes={'ACCOUNT_OR_PERMISSION_NOT_VERIFIED','MOCK_CREDENTIAL_REQUIRED','INVALID_DISTRIBUTION_SECRET_REFERENCE'}
            metadata={'reason':str(exc) if str(exc) in safe_codes else type(exc).__name__}
        self.db.execute('INSERT INTO distribution_channels VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(channel,account) DO UPDATE SET status=excluded.status,data_mode=excluded.data_mode,capability_json=excluded.capability_json,secret_ref=excluded.secret_ref,expires_at=excluded.expires_at,updated_at=excluded.updated_at',
            (id,channel,account,status,'MOCK',json.dumps(metadata),ref,expires,utc_now_iso()))
        return self.status(channel,account)

    def status(self,channel,account=None):
        if channel not in CHANNELS:raise ValueError('DISTRIBUTION_CHANNEL_UNKNOWN')
        spec=CHANNELS[channel]
        base={'channel':channel,'name':spec['name'],'account':account,'status':'NOT_CONNECTED' if spec['mock_publish'] else 'NOT_SUPPORTED',
            'data_mode':'UNKNOWN','live_publishing_supported':False,'draft_supported':True,'docs':spec['docs'],'reason':spec.get('reason','NO_VERIFIED_CONNECTION')}
        row=self.db.fetch_one('SELECT * FROM distribution_channels WHERE channel=?'+(' AND account=?' if account else '')+' ORDER BY rowid DESC LIMIT 1',(channel,account) if account else (channel,))
        if not row:return base
        result=dict(base,**{k:row[k] for k in ('account','status','data_mode')},connection_id=row['id'],capability=json.loads(row['capability_json']))
        if row['status']=='CONNECTED':
            if not parsed(row['expires_at']) or parsed(row['expires_at'])<=self.now:return dict(result,status='NOT_CONNECTED',reason='CONNECTION_EXPIRED')
            try:
                data=self._store(row['secret_ref']).load_token()
                if not data or digest(data)!=result['capability']['credential_hash']:return dict(result,status='ERROR',reason='CREDENTIAL_CHANGED_REVALIDATE')
            except Exception:return dict(result,status='ERROR',reason='SECRET_UNAVAILABLE')
            result['reason']='MOCK_OAUTH_ACCOUNT_PERMISSION_VERIFIED_LIVE_PUBLISHING_DISABLED'
        return result

    def overview(self):return [self.status(k) for k in CHANNELS]
