"""Read WordPress metadata without creating drafts or changing published posts."""
import json
from urllib.parse import urlparse
from connectors.wordpress import WordPressConnector
from core.db import utc_now_iso
from core.normalization import normalize_url


class WordPressReadOnlyReader:
    def __init__(self,db,http_session=None):
        self.db=db;self.wp=WordPressConnector(db,http_session=http_session,read_only_mode=True)

    def sync_posts(self,max_pages=3):
        if urlparse(self.wp.base_url).scheme!='https' or urlparse(self.wp.base_url).hostname not in ('htd.net.vn','www.htd.net.vn'):
            return {'status':'BLOCKED_BY_CONFIGURATION','reason':'WP_READ_SCOPE_INVALID'}
        rows=[]
        try:
            for page in range(1,max(1,min(10,max_pages))+1):
                params={'per_page':100,'page':page,'status':'publish','context':'edit' if self.wp.username and self.wp.app_password else 'view'}
                response=self.wp.http.get(self.wp.base_url+'/wp-json/wp/v2/posts',params=params,headers=self.wp._auth_headers(),timeout=(5,20),allow_redirects=False)
                if response.status_code!=200:return {'status':'NOT_VERIFIED','reason':'WP_READ_HTTP_'+str(response.status_code),'rows_processed':0}
                batch=response.json()
                if not isinstance(batch,list):raise ValueError('Invalid posts response')
                for post in batch:
                    url=post.get('link','')
                    if type(post.get('id')) is not int or post['id']<=0 or urlparse(url).hostname not in ('htd.net.vn','www.htd.net.vn') or post.get('status')!='publish':raise ValueError('Invalid post binding')
                    content=post.get('content',{});basis='raw' if isinstance(content.get('raw'),str) else 'rendered'
                    html=content.get(basis,'')
                    if not isinstance(html,str):raise ValueError('Invalid post content')
                    rows.append((post['id'],post.get('title',{}).get('raw') or post.get('title',{}).get('rendered',''),post.get('slug',''),normalize_url(url),'publish',post.get('excerpt',{}).get('rendered',''),html,json.dumps({'content_basis':basis,'modified_gmt':post.get('modified_gmt','')}),utc_now_iso()))
                pages=response.headers.get('X-WP-TotalPages','')
                if isinstance(pages,str) and pages.isdigit() and page>=int(pages):break
                if len(batch)<100:break
            else:return {'status':'NOT_VERIFIED','reason':'WP_READ_PAGINATION_LIMIT','rows_processed':0}
            with self.db.connect() as conn:
                conn.executemany("INSERT INTO wordpress_posts (wp_post_id,is_mock,title,slug,url,status,excerpt,content_html,seo_meta_json,last_synced_at) VALUES (?,0,?,?,?,?,?,?,?,?) ON CONFLICT(wp_post_id) DO UPDATE SET is_mock=0,title=excluded.title,slug=excluded.slug,url=excluded.url,status=excluded.status,excerpt=excluded.excerpt,content_html=excluded.content_html,seo_meta_json=excluded.seo_meta_json,last_synced_at=excluded.last_synced_at",rows)
            return {'status':'SUCCESS','rows_processed':len(rows),'mode':'READ_ONLY'}
        except Exception as exc:return {'status':'NOT_VERIFIED','reason':'WP_READ_'+type(exc).__name__,'rows_processed':0}

    def new_url_absent(self,url):
        if urlparse(url).scheme!='https' or urlparse(url).hostname not in ('htd.net.vn','www.htd.net.vn'):return False
        try:
            response=self.wp.http.get(url,headers={'User-Agent':'HTD-SEO-ReadOnly/1.0'},timeout=(5,15),allow_redirects=False)
            return response.status_code==404
        except Exception:return False
