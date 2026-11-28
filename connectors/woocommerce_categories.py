"""Discovered product_cat routes and edit schema; never guesses term IDs.

Live reads are possible only on explicit caller action. All category public
writes in this phase require a unittest mock transport; LIVE stays disabled.
"""
import hashlib
import json
import re
from urllib.parse import urlparse
from unittest.mock import Mock

from bs4 import BeautifulSoup
from connectors.wordpress import WordPressConnector
from core.db import utc_now_iso

TARGETS={
    'https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/':
        ['camera hành trình','camera hành trình ô tô','camera hành trình cho ô tô'],
    'https://htd.net.vn/danh-muc-san-pham/android-box-o-to/':
        ['android box ô tô','android box cho ô tô'],
}
META={'seo_title':'rank_math_title','meta_description':'rank_math_description','canonical':'rank_math_canonical_url'}


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def valid_url(url):
    return isinstance(url,str) and url in TARGETS


class CategoryAdapter:
    def __init__(self,db,http_session=None):
        self.db=db;self.wp=WordPressConnector(db,http_session=http_session,read_only_mode=True)
        self.mode='MOCK' if isinstance(self.wp.http,Mock) else 'LIVE'

    def request(self,method,path,**kwargs):
        response=self.wp.category_request(method,path,**kwargs)
        if response.status_code not in (200,201):raise ValueError('CATEGORY_HTTP_'+str(response.status_code))
        return response

    @staticmethod
    def methods(route):
        methods=list(route.get('methods',[]))
        for endpoint in route.get('endpoints',[]):methods+=endpoint.get('methods',[])
        return set(methods)

    def discover(self,url):
        if not valid_url(url):raise ValueError('CATEGORY_URL_NOT_ALLOWED')
        if not self.wp.username or not self.wp.app_password:raise PermissionError('CATEGORY_READ_CREDENTIAL_MISSING')
        root=self.request('GET','/wp-json/').json();routes=root.get('routes',{})
        tax_route='/wp/v2/taxonomies'
        if 'GET' not in self.methods(routes.get(tax_route,{})):raise ValueError('TAXONOMY_DISCOVERY_NOT_VERIFIED')
        taxonomy=self.request('GET','/wp-json'+tax_route,params={'context':'edit'}).json().get('product_cat')
        if not isinstance(taxonomy,dict):raise ValueError('PRODUCT_CAT_NOT_VERIFIED')
        namespace=taxonomy.get('rest_namespace');base=taxonomy.get('rest_base')
        if (not isinstance(namespace,str) or not re.fullmatch(r'[a-zA-Z0-9_-]+/v\d+',namespace)
                or not isinstance(base,str) or not re.fullmatch(r'[a-zA-Z0-9_-]+',base)):
            raise ValueError('TAXONOMY_REST_MAPPING_NOT_VERIFIED')
        collection='/'+namespace+'/'+base
        if 'GET' not in self.methods(routes.get(collection,{})):raise ValueError('CATEGORY_COLLECTION_NOT_VERIFIED')
        slug=url.rstrip('/').split('/')[-1]
        terms=self.request('GET','/wp-json'+collection,params={'slug':slug,'context':'edit','per_page':100}).json()
        if not isinstance(terms,list):raise ValueError('INVALID_CATEGORY_COLLECTION')
        matches=[t for t in terms if isinstance(t,dict) and t.get('link')==url and t.get('slug')==slug and t.get('taxonomy')=='product_cat']
        if len(matches)!=1:raise ValueError('CATEGORY_EXACT_MAPPING_NOT_VERIFIED')
        term=matches[0];id=term.get('id')
        if type(id) is not int or id<=0:raise ValueError('CATEGORY_TERM_ID_MISSING')
        detail=collection+'/'+str(id)
        # REST index supplies the detail route; no arbitrary plugin endpoint.
        detail_schema=next((v for k,v in routes.items() if k.startswith(collection+'/')
                            and k[len(collection)+1:] in (r'(?P<id>[\d]+)',r'(?P<id>\d+)',str(id))),{})
        if 'GET' not in self.methods(detail_schema):raise ValueError('CATEGORY_DETAIL_ROUTE_NOT_VERIFIED')
        response=self.request('GET','/wp-json'+detail,params={'context':'edit'});term=response.json()
        if (not isinstance(term,dict) or type(term.get('id')) is not int or term['id']!=id
                or term.get('link')!=url or term.get('slug')!=slug or term.get('taxonomy')!='product_cat'
                or type(term.get('parent')) is not int or term['parent']<0
                or not isinstance(term.get('description'),str)):
            raise ValueError('CATEGORY_TERM_BINDING_INVALID')
        options=self.request('OPTIONS','/wp-json'+detail).json()
        args={}
        for endpoint in options.get('endpoints',[]):
            if 'POST' in endpoint.get('methods',[]):args=endpoint.get('args',{});break
        can_edit=False
        user_route='/wp/v2/users/me'
        if 'GET' in self.methods(routes.get(user_route,{})):
            user=self.request('GET','/wp-json'+user_route,params={'context':'edit'}).json()
            capability=taxonomy.get('capabilities',{}).get('edit_terms')
            can_edit=isinstance(capability,str) and user.get('capabilities',{}).get(capability) is True
        public=self.request('GET',urlparse(url).path)
        if not isinstance(public.text,str) or len(public.text)>2_000_000:raise ValueError('CATEGORY_HTML_NOT_VERIFIED')
        soup=BeautifulSoup(public.text,'html.parser');meta=term.get('meta') if isinstance(term.get('meta'),dict) else {}
        field_args=args.get('meta',{}).get('properties',{})
        fields={'description':term['description']}
        support={'description':can_edit and 'POST' in self.methods(detail_schema) and isinstance(args.get('description'),dict)
                 and args['description'].get('readonly',args['description'].get('readOnly',False)) is False}
        for field,key in META.items():
            fields[field]=meta.get(key) if isinstance(meta.get(key),str) else None
            spec=field_args.get(key,{})
            support[field]=bool(can_edit and 'POST' in self.methods(detail_schema) and key in meta and isinstance(meta[key],str)
                                and key in field_args and spec.get('readonly',spec.get('readOnly',False)) is False)
        schemas=[]
        for s in soup.find_all('script',attrs={'type':'application/ld+json'}):
            try:schemas.append(json.loads(s.get_text()))
            except (ValueError,TypeError):schemas.append({'status':'INVALID_JSON_LD'})
        canonical=soup.find('link',rel='canonical');robots=soup.find('meta',attrs={'name':'robots'})
        head_meta=soup.find('meta',attrs={'name':'description'})
        observed={'title':soup.title.get_text(strip=True) if soup.title else None,
            'meta_description':head_meta.get('content') if head_meta else None,
            'h1':[x.get_text(' ',strip=True) for x in soup.find_all('h1')],
            'h2':[x.get_text(' ',strip=True) for x in soup.find_all('h2')],
            'h3':[x.get_text(' ',strip=True) for x in soup.find_all('h3')],
            'canonical':canonical.get('href') if canonical else None,'robots':robots.get('content','') if robots else None,
            'schema':schemas,'internal_links':sorted({a['href'] for a in soup.find_all('a',href=True) if a['href'].startswith('https://htd.net.vn/')}),
            'faq_observed':bool(re.search(r'FAQ|câu hỏi',soup.get_text(' ',strip=True),re.I)),
            'video_count':len(soup.find_all(['video','iframe'])),
            'viewport_present':bool(soup.find('meta',attrs={'name':'viewport'}))}
        observed['x_robots_tag']=str(public.headers.get('X-Robots-Tag',''))
        observed['indexability']={'status':'TECHNICALLY_INDEXABLE' if observed['canonical']==url and 'noindex' not in ((observed['robots'] or '')+' '+observed['x_robots_tag']).lower() else 'NOT_VERIFIED',
            'basis':'HTTP_200_HTML_ONLY','google_index_status':'UNKNOWN'}
        profile={'detail_path':'/wp-json'+detail,'write_fields':support,'rank_math_meta':META,
            'permission_reported':can_edit,'schema_hash':digest([detail_schema,args,taxonomy.get('capabilities')]),
            'conditional_write_verified':self.mode=='MOCK' and options.get('mock_if_match_verified') is True}
        baseline={'url':url,'term_id':id,'slug':slug,'parent':term['parent'],'name':term.get('name'),
            'product_count':term.get('count'),'fields':fields,'observed':observed,'profile':profile}
        return {**baseline,'snapshot_hash':digest(baseline),'status':'VERIFIED','data_mode':self.mode,
            'live_status':'NOT_VERIFIED' if self.mode=='MOCK' else 'READ_VERIFIED_WRITE_NOT_VERIFIED',
            'etag':response.headers.get('ETag') if isinstance(response.headers.get('ETag'),str) else None,
            'html':public.text,'captured_at':utc_now_iso()}

    def write(self,snapshot,fields):
        if snapshot['data_mode']!=self.mode:raise PermissionError('CATEGORY_MODE_MISMATCH')
        if not snapshot['profile'].get('conditional_write_verified') or not isinstance(snapshot.get('etag'),str) or not re.fullmatch(r'"[^"\r\n]{1,200}"',snapshot['etag']):
            raise PermissionError('CONDITIONAL_WRITE_NOT_VERIFIED')
        if set(fields)-{k for k,v in snapshot['profile']['write_fields'].items() if v}:raise PermissionError('CATEGORY_FIELD_NOT_WRITABLE')
        payload={};meta={}
        for field,value in fields.items():
            if field=='description':payload[field]=value
            else:meta[META[field]]=value
        if meta:payload['meta']=meta
        return self.request('POST',snapshot['profile']['detail_path'],payload=payload,etag=snapshot['etag'],authorized=True).json()
