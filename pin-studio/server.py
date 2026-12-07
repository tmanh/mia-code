#!/usr/bin/env python3
"""Local Pin Studio. Python standard library + Pillow; listens on loopback only."""
import base64,csv,hashlib,html,io,ipaddress,json,math,os,re,secrets,sqlite3,ssl,sys,threading,time,uuid
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse,urlencode,parse_qs,unquote
from urllib.request import Request,urlopen,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
from PIL import Image,ImageOps,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parent
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
import template_photos
import pin_import_auto
import auto_reschedule
import editorial_templates
import template_library
DATA=Path(os.environ.get('PIN_STUDIO_DATA',str(ROOT/'data')));DATA.mkdir(parents=True,exist_ok=True)
ASSETS=DATA/'images';ASSETS.mkdir(exist_ok=True)
DB=DATA/'studio.sqlite3';CSRF=secrets.token_urlsafe(32);TOKENS={};WP_CREDS={};WP_CONNECTION_ERRORS={};LOCK=threading.Lock()
WP_AUTH_FLOWS={}
APPROVAL_WAKE=threading.Event();APPROVAL_CONTEXT=threading.local();CLEANUP_WAKE=threading.Event();AUTO_RESCHEDULE_WAKE=threading.Event()
DOWNLOAD_RECEIPTS={};DOWNLOAD_LOCK=threading.Lock()
PORT=int(os.environ.get('PORT','8765'));BASE=f'http://localhost:{PORT}'
SCHEDULE_ZONE='America/New_York'
CSV_ZONE='Europe/Brussels'
APP_VERSION='pin-editor-17'
PINTEREST_UPLOAD_URL='https://www.pinterest.com/settings/bulk-create-pins/'

def open_pinterest_upload():
 # An embedded browser can hand target=_blank links to the macOS default
 # browser. Address the foreground browser explicitly instead. The caller
 # cannot supply a URL, application, or shell command.
 import subprocess
 if sys.platform!='darwin':raise ValueError('Open Pinterest using the upload link in your browser.')
 browsers={'com.google.Chrome':'Chrome','com.google.Chrome.beta':'Chrome Beta',
  'org.chromium.Chromium':'Chromium','com.brave.Browser':'Brave','com.microsoft.edgemac':'Edge',
  'org.mozilla.firefox':'Firefox','org.mozilla.firefoxdeveloperedition':'Firefox Developer Edition',
  'company.thebrowser.Browser':'Arc','com.operasoftware.Opera':'Opera',
  'com.vivaldi.Vivaldi':'Vivaldi','com.apple.Safari':'Safari','com.kagi.kagimacOS':'Orion'}
 try:
  front=subprocess.run(['/usr/bin/lsappinfo','front'],check=True,capture_output=True,text=True,timeout=4).stdout.strip()
  if not re.fullmatch(r'ASN:0x[0-9a-fA-F]+-0x[0-9a-fA-F]+:',front):raise ValueError('No active browser')
  info=subprocess.run(['/usr/bin/lsappinfo','info','-only','bundleid',front],check=True,capture_output=True,text=True,timeout=4).stdout
  match=re.search(r'"CFBundleIdentifier"\s*=\s*"([^"]+)"',info)
  bundle=match.group(1) if match else ''
  if bundle not in browsers:raise ValueError('No active browser')
 except (OSError,ValueError,subprocess.SubprocessError):
  raise ValueError('Keep Pin Studio active in your web browser, then click Upload CSV to Pinterest again.')
 try:subprocess.run(['/usr/bin/open','-b',bundle,PINTEREST_UPLOAD_URL],check=True,capture_output=True,timeout=8)
 except (OSError,subprocess.SubprocessError):raise ValueError('Could not open Pinterest in '+browsers[bundle]+'. Please try again.')
 return {'opened':True,'browser':browsers[bundle]}

def db():
 c=sqlite3.connect(DB,timeout=20);c.row_factory=sqlite3.Row;return c

def init():
 with db() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS sites(id TEXT PRIMARY KEY,name TEXT,url TEXT UNIQUE,env_key TEXT);
CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY,site_id TEXT,url TEXT UNIQUE,title TEXT,description TEXT,image_url TEXT);
CREATE TABLE IF NOT EXISTS pins(id TEXT PRIMARY KEY,site_id TEXT,article_id TEXT,title TEXT,description TEXT,alt_text TEXT,link TEXT,image TEXT,board_id TEXT DEFAULT '',scheduled_at TEXT DEFAULT '',status TEXT DEFAULT 'draft',error TEXT DEFAULT '',pinterest_id TEXT DEFAULT '',created_at TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
''')
  for name,url,key in [('Keep Up Cooking','https://keepupcooking.com','KUC'),('Mia Wanders','https://miawanders.com','MW')]:
   c.execute('INSERT OR IGNORE INTO sites VALUES(?,?,?,?)',(key,name,url,key))
  init_bulk(c)
  c.execute("CREATE TABLE IF NOT EXISTS design_templates(id TEXT PRIMARY KEY,site_id TEXT NOT NULL,name TEXT NOT NULL,category TEXT NOT NULL,description TEXT NOT NULL,recipe TEXT NOT NULL,thumbnail TEXT NOT NULL,created_at TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0)")
  c.execute("CREATE TABLE IF NOT EXISTS approval_jobs(pin_id TEXT PRIMARY KEY,status TEXT NOT NULL,queued_at TEXT NOT NULL,started_at TEXT DEFAULT '',finished_at TEXT DEFAULT '',error TEXT DEFAULT '',snapshot TEXT NOT NULL)")
  if 'manual' not in {r[1] for r in c.execute('PRAGMA table_info(approval_jobs)')}:c.execute('ALTER TABLE approval_jobs ADD COLUMN manual INTEGER NOT NULL DEFAULT 1')
  c.execute("UPDATE approval_jobs SET status='approved' WHERE status='uploading' AND pin_id IN (SELECT id FROM pins WHERE status IN ('ready','scheduled'))")
  c.execute("UPDATE approval_jobs SET status='uncertain',error='App stopped during approval. Check the WordPress Media Library. Use the existing image URL, or choose Retry upload & approve if the image is missing.',finished_at=? WHERE status='uploading'",(datetime.now(timezone.utc).isoformat(),))
  init_media_cleanup(c)
  init_auto_reschedule(c)
  changed=c.execute('UPDATE pins SET schedule_timezone=? WHERE schedule_timezone!=?',(SCHEDULE_ZONE,SCHEDULE_ZONE)).rowcount
  if changed:
   for site in c.execute('SELECT id FROM sites').fetchall():invalidate_approvals(c,site['id'])
  # A stopped process may have sent a request: never automatically send it again.
  c.execute("UPDATE pins SET status='uncertain',error='App stopped during publishing. Check Pinterest before creating another pin.' WHERE status='publishing'")

def rows(sql,args=()):
 with db() as c:return [dict(r) for r in c.execute(sql,args).fetchall()]
def one(sql,args=()):
 r=rows(sql,args)
 if not r:raise ValueError('Record not found')
 return r[0]
def uid():return uuid.uuid4().hex

def http(url,payload=None,headers=None,include_headers=False):
 req=Request(url,data=payload,headers={'User-Agent':'LocalPinStudio/1.0',**(headers or {})})
 with urlopen(req,timeout=40) as r:
  raw=r.read(15_000_001)
  if len(raw)>15_000_000:raise ValueError('Response too large')
  return (raw,dict(r.headers)) if include_headers else raw

def public_url(url):
 p=urlparse(url)
 if p.scheme not in ('http','https') or not p.hostname or p.username:raise ValueError('Enter an http(s) URL')
 return url
def website_key(url):
 p=urlparse(url)
 return (p.hostname.lower().removeprefix('www.'),p.port if p.port not in (80,443) else None,p.path.rstrip('/'))

def add_site(name,url):
 name=str(name).strip();url=public_url(str(url).strip()).rstrip('/')
 if not name:raise ValueError('Enter a website name')
 key=website_key(url)
 # Reuse an existing workspace rather than exposing a database constraint.
 with LOCK:
  with db() as c:
   for site in c.execute('SELECT * FROM sites').fetchall():
    if website_key(site['url'])==key:
     return {'id':site['id'],'name':site['name'],'existing':True}
   sid=uid()
   c.execute('INSERT INTO sites VALUES(?,?,?,?)',(sid,name,url,sid))
 return {'id':sid,'name':name,'existing':False}

class Meta(HTMLParser):
 def __init__(self):super().__init__();self.meta={};self.title='';self.in_title=False
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='meta':self.meta[a.get('property',a.get('name',''))]=a.get('content','')
  if tag=='title':self.in_title=True
 def handle_endtag(self,tag):
  if tag=='title':self.in_title=False
 def handle_data(self,data):
  if self.in_title:self.title+=data

def clean(s):return html.unescape(re.sub('<[^>]*>',' ',s or '')).strip()
def import_url(site_id,url):
 site=one('SELECT * FROM sites WHERE id=?',(site_id,));public_url(url)
 if urlparse(url).hostname!=urlparse(site['url']).hostname:raise ValueError('Article must belong to selected website')
 p=Meta();p.feed(http(url).decode('utf-8','replace'))
 return save_article(site_id,url,p.meta.get('og:title',p.title),p.meta.get('og:description',p.meta.get('description','')),p.meta.get('og:image',''))
def save_article(site_id,url,title,description,image):
 with db() as c:
  c.execute('INSERT INTO articles VALUES(?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET title=excluded.title,description=excluded.description,image_url=excluded.image_url',(uid(),site_id,url,clean(title),clean(description)[:800],image))
 return one('SELECT * FROM articles WHERE url=?',(url,))

def remember_wordpress_article(site_id,post_id,article_id,connection=None):
 if type(post_id) is not int or post_id<=0:return
 sql='INSERT INTO wordpress_article_ids(site_id,post_id,article_id) VALUES(?,?,?) ON CONFLICT(site_id,post_id) DO UPDATE SET article_id=excluded.article_id'
 if connection:connection.execute(sql,(site_id,post_id,article_id))
 else:
  with db() as c:c.execute(sql,(site_id,post_id,article_id))

def add_missing_wordpress_article(site,post):
 url=public_url(post['link'])
 if urlparse(url).hostname.lower().removeprefix('www.')!=urlparse(site['url']).hostname.lower().removeprefix('www.'):raise ValueError('WordPress returned an article from a different website')
 if type(post.get('id')) is not int or post['id']<=0:raise ValueError('WordPress returned an invalid article ID')
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  existing=next((dict(a) for a in c.execute('SELECT * FROM articles WHERE site_id=?',(site['id'],)) if canonical_pin_url(a['url'])==canonical_pin_url(url)),None)
  if existing:article=existing
  else:
   media=(post.get('_embedded',{}).get('wp:featuredmedia') or [{}])[0]
   if not isinstance(media,dict):media={}
   article={'id':uid(),'site_id':site['id'],'url':url,'title':clean(post['title']['rendered']),'description':clean(post.get('excerpt',{}).get('rendered',''))[:800],'image_url':media.get('source_url','')}
   c.execute('INSERT INTO articles VALUES(?,?,?,?,?,?)',tuple(article[k] for k in ('id','site_id','url','title','description','image_url')))
  remember_wordpress_article(site['id'],post['id'],article['id'],c)
 return article,not bool(existing)

def import_new_wordpress(site_id,page=1,include_ids=None):
 site=one('SELECT * FROM sites WHERE id=?',(site_id,))
 existing={canonical_pin_url(a['url']):a['id'] for a in rows('SELECT id,url FROM articles WHERE site_id=?',(site_id,))}
 known=[p['post_id'] for p in rows('SELECT w.post_id FROM wordpress_article_ids w JOIN articles a ON a.id=w.article_id WHERE w.site_id=? AND a.site_id=? ORDER BY w.post_id',(site_id,site_id))]
 setting='wordpress-new-index:'+site_id
 indexed=bool(rows("SELECT key FROM settings WHERE key=? AND value='true'",(setting,)))
 query={'per_page':30,'page':1,'status':'publish','orderby':'id','order':'desc','_embed':'wp:featuredmedia','_fields':'id,link,title,excerpt,_links,_embedded'}
 if include_ids is not None:
  if not isinstance(include_ids,list) or not include_ids or len(include_ids)>30 or any(type(i) is not int or i<=0 for i in include_ids):raise ValueError('Choose between 1 and 30 WordPress article IDs')
  query['include']=','.join(str(i) for i in dict.fromkeys(include_ids))
 elif known:query['exclude']=','.join(str(i) for i in known)
 endpoint=site['url'].rstrip('/')+'/wp-json/wp/v2/posts'
 # Existing libraries need only a one-time ID/link index. Very large exclude
 # queries use that lightweight index too, then fetch only its missing IDs.
 index=include_ids is None and (page>1 or bool(existing) and not indexed and len(known)<len(existing) or len(endpoint+'?'+urlencode(query))>6000)
 if index:query={'per_page':100,'page':page,'status':'publish','orderby':'id','order':'asc','_fields':'id,link'}
 try:raw,headers=http(endpoint+'?'+urlencode(query),include_headers=True)
 except HTTPError as error:
  if not index or page<=1 or error.code!=400:raise
  try:code=json.loads(error.read(10000)).get('code')
  except Exception:code=None
  if code!='rest_post_invalid_page_number':raise
  raw=b'[]';headers={}
 posts=json.loads(raw)
 if not isinstance(posts,list):raise ValueError('This website did not return a WordPress article list')
 headers={k.lower():v for k,v in headers.items()}
 try:pages=int(headers['x-wp-totalpages'])
 except (KeyError,ValueError,TypeError):pages=None
 try:total=int(headers['x-wp-total'])
 except (KeyError,ValueError,TypeError):total=None
 if index:
  missing=[]
  with db() as c:
   for post in posts:
    article_id=existing.get(canonical_pin_url(post['link']))
    if article_id:remember_wordpress_article(site_id,post['id'],article_id,c)
    else:missing.append(post['id'])
   done=not posts or len(posts)<100 or pages is not None and page>=pages
   if done:c.execute("INSERT OR REPLACE INTO settings VALUES(?,'true')",(setting,))
  return {'phase':'index','articles':[],'post_ids':[p['id'] for p in posts],'missing_ids':missing,'checked':len(posts),'page':page,'total_pages':pages,'total_articles':total,'index_done':done,'done':False}
 if include_ids is None and posts and all(p['id'] in known for p in posts):raise ValueError('WordPress did not exclude known articles. Import stopped without refreshing them.')
 added=[];skipped=0
 for post in posts:
  article,is_new=add_missing_wordpress_article(site,post)
  if is_new:added.append(article)
  else:skipped+=1
 with db() as c:c.execute("INSERT OR REPLACE INTO settings VALUES(?,'true')",(setting,))
 return {'phase':'import','articles':added,'post_ids':[p['id'] for p in posts],'checked':len(posts),'skipped':skipped,'done':include_ids is not None or not posts or len(posts)<30 or total is not None and total<=len(posts)}

def import_wp(site_id,page,with_progress=False):
 site=one('SELECT * FROM sites WHERE id=?',(site_id,))
 query={'per_page':30,'page':page,'_embed':1}
 if with_progress:query.update({'orderby':'id','order':'asc'})
 url=site['url'].rstrip('/')+'/wp-json/wp/v2/posts?'+urlencode(query)
 headers={}
 try:
  if with_progress:
   raw,headers=http(url,include_headers=True)
  else:raw=http(url)
 except HTTPError as error:
  # Without pagination headers, the first page past the end is a normal stop.
  if with_progress and page>1 and error.code==400:
   try:code=json.loads(error.read(10000)).get('code')
   except Exception:code=None
   if code=='rest_post_invalid_page_number':
    return {'articles':[],'page':page,'total_pages':None,'total_articles':None,'done':True}
  raise
 posts=json.loads(raw)
 if not isinstance(posts,list):raise ValueError('This website did not return a WordPress article list')
 result=[]
 for p in posts:
  media=(p.get('_embedded',{}).get('wp:featuredmedia') or [{}])[0]
  if not isinstance(media,dict):media={}
  article=save_article(site_id,p['link'],p['title']['rendered'],p.get('excerpt',{}).get('rendered',''),media.get('source_url',''))
  remember_wordpress_article(site_id,p.get('id'),article['id']);result.append(article)
 if not with_progress:return result
 headers={k.lower():v for k,v in headers.items()}
 def total(key):
  try:return max(0,int(headers[key]))
  except (KeyError,ValueError,TypeError):return None
 pages=total('x-wp-totalpages')
 return {'articles':result,'page':page,'total_pages':pages,'total_articles':total('x-wp-total'),
         'done':not posts or (page>=pages if pages is not None else len(posts)<30)}

def image_save(raw):
 if len(raw)>15_000_000:raise ValueError('Image must be under 15 MB')
 with Image.open(io.BytesIO(raw)) as im:
  if im.width*im.height>40_000_000:raise ValueError('Image is too large')
  im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((2000,3000));b=io.BytesIO();im.save(b,'JPEG',quality=92)
 raw=b.getvalue();name=hashlib.sha256(raw).hexdigest()+'.jpg';(ASSETS/name).write_bytes(raw);return name

def image_webp_save(raw):
 if len(raw)>15_000_000:raise ValueError('Image must be under 15 MB')
 with Image.open(io.BytesIO(raw)) as source:
  if source.width*source.height>40_000_000:raise ValueError('Image is too large')
  if (source.format=='WEBP' and not getattr(source,'is_animated',False) and len(raw)<=1_000_000
      and source.width<=2000 and source.height<=3000 and not any(source.info.get(k) for k in ('exif','icc_profile','xmp'))):
   source.load()
  else:
   image=ImageOps.exif_transpose(source).convert('RGB');image.thumbnail((2000,3000))
   for quality in (90,85,80,75,65,55,45):
    out=io.BytesIO();image.save(out,'WEBP',quality=quality,method=6);raw=out.getvalue()
    if len(raw)<=1_000_000:break
   if len(raw)>1_000_000:raise ValueError('Choose a smaller image to make a WebP under 1 MB')
 name=hashlib.sha256(raw).hexdigest()+'.webp';(ASSETS/name).write_bytes(raw);return name

def attach_local_image(pin,raw,template_settings=''):
 webp=image_webp_save(raw)
 pin.update(image=image_save(raw),image_webp=webp,media_url='',status='draft',template_settings=template_settings,manual_approved_at='')

def make_template(a,text,style):
 if not a['image_url']:raise ValueError('Article has no featured image. Upload a photo first.')
 source=Image.open(io.BytesIO(http(public_url(a['image_url'])))).convert('RGB')
 return draw_template(source,text,a['url'],style)
TEMPLATE_PALETTES={'forest':('#153e35','#eff6ef'),'berry':('#731f42','#fff2f5'),'midnight':('#172b4d','#f3f6fc'),'terracotta':('#873f2b','#fcf0e5'),'gold':('#684719','#fff8df'),'plum':('#532d61','#f7effa')}
def template_layers(source,text,url,style,ink=None,paper=None,layout='classic',second=None,text_position=None):
 default_ink,default_paper=TEMPLATE_PALETTES.get(style,TEMPLATE_PALETTES['forest'])
 ink,paper=ink or default_ink,paper or default_paper;im=Image.new('RGB',(1000,1500),paper)
 if layout=='split':
  im.paste(ImageOps.fit(source,(928,540)),(36,36));im.paste(ImageOps.fit(second or source,(928,540)),(36,900))
 else:im.paste(ImageOps.fit(source,(1000,900)),(0,0))
 d=ImageDraw.Draw(im)
 font_path=next((str(p) for p in [Path('/System/Library/Fonts/Supplemental/Georgia Bold.ttf'),Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')] if p.exists()),None)
 def font(size):return ImageFont.truetype(font_path,size) if font_path else ImageFont.load_default()
 size=76
 while True:
  f=font(size);lines=[];line=''
  for word in text.split():
   test=(line+' '+word).strip()
   if d.textbbox((0,0),test,font=f)[2]>860 and line:lines.append(line);line=word
   else:line=test
  if line:lines.append(line)
  if not lines:lines=[' ']
  boxes=[d.textbbox((0,0),line,font=f) for line in lines]
  width=max(1,max(box[2]-box[0] for box in boxes));step=int(size*1.25)
  height=max(1,(len(lines)-1)*step+max(box[3]-box[1] for box in boxes))
  if (len(lines)*step<=(230 if layout=='split' else 405) and width<=860) or size<=24:break
  size-=2
 layer=Image.new('RGBA',(width,height),(0,0,0,0));title=ImageDraw.Draw(layer)
 for index,(line,box) in enumerate(zip(lines,boxes)):
  title.text((-box[0],index*step-box[1]),line,font=f,fill=ink)
 if layout!='split':d.rectangle((70,920,180,930),fill=ink)
 d.text((70,1455 if layout=='split' else 1420),urlparse(url).hostname or '',font=font(27),fill=ink)
 default={'x':round((1000-width)/2),'y':round((738 if layout=='split' else 1170)-height/2)}
 position=text_position if text_position is not None else default
 if not isinstance(position,dict) or not all(type(position.get(key)) in (int,float) and math.isfinite(position[key]) for key in ('x','y')):
  raise ValueError('Choose valid horizontal and vertical text positions')
 position={'x':max(0,min(1000-width,round(position['x']))),'y':max(0,min(1500-height,round(position['y'])))}
 return im,layer,{'position':position,'default_position':default,'width':width,'height':height,'canvas_width':1000,'canvas_height':1500}

def draw_template(source,text,url,style,ink=None,paper=None,layout='classic',second=None,text_position=None):
 im,layer,geometry=template_layers(source,text,url,style,ink,paper,layout,second,text_position)
 im.paste(layer,(geometry['position']['x'],geometry['position']['y']),layer)
 b=io.BytesIO();im.save(b,'JPEG',quality=94);return image_save(b.getvalue())

def _jpeg_bytes(image):
 out=io.BytesIO();image.save(out,'JPEG',quality=94);return out.getvalue()

def save_png(image):
 out=io.BytesIO();image.save(out,'PNG');raw=out.getvalue();name=hashlib.sha256(raw).hexdigest()+'.png';(ASSETS/name).write_bytes(raw);return name

def token(site):return TOKENS.get(site) or os.environ.get('PINTEREST_TOKEN_'+site,'')
def pinterest(site,path,payload=None):
 t=token(site)
 if not t:raise ValueError('Connect Pinterest for this website first')
 return json.loads(http('https://api.pinterest.com/v5/'+path,json.dumps(payload).encode() if payload is not None else None,{'Authorization':'Bearer '+t,'Content-Type':'application/json'}))
def boards(site):
 items=[];bookmark=''
 for _ in range(50):
  result=pinterest(site,'boards?'+urlencode({'page_size':100,**({'bookmark':bookmark} if bookmark else {})}));items+=result.get('items',[]);bookmark=result.get('bookmark')
  if not bookmark:break
 return items

def parse_date(s):
 try:d=datetime.fromisoformat(s.replace('Z','+00:00'))
 except:raise ValueError('Choose a valid date and time')
 if d.tzinfo is None:raise ValueError('Date must include its timezone')
 return d.astimezone(timezone.utc)
def parse_new_york_time(value,previous=''):
 if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}',value):
  raise ValueError('Choose a valid New York date and time')
 try:wall=datetime.fromisoformat(value)
 except ValueError:raise ValueError('Choose a valid New York date and time')
 zone=ZoneInfo(SCHEDULE_ZONE)
 # Preserve the exact instant on an unchanged editor save, including the
 # second occurrence of the repeated fall-back hour and existing seconds.
 if previous:
  old=parse_date(previous)
  if old.astimezone(zone).strftime('%Y-%m-%dT%H:%M')==value:return old.isoformat()
 instant=wall.replace(tzinfo=zone,fold=0).astimezone(timezone.utc)
 if instant.astimezone(zone).replace(tzinfo=None)!=wall:
  raise ValueError('This New York time does not exist because the clocks move forward. Choose another time.')
 # A newly entered repeated fall-back time uses its first (daylight) occurrence.
 return instant.isoformat()

def validate_pin(p,check_rules=True):
 for field,limit in [('title',100),('description',800),('alt_text',500)]:
  if len(p[field])>limit:raise ValueError(f'{field} exceeds {limit} characters')
 rule_error=pin_rule_error(p) if check_rules else ''
 if rule_error:raise ValueError(rule_error)
 if not p['title'].strip() or not p['board_id'].strip():raise ValueError('A title and Pinterest board are required')
 public_url(p['link'])
 if not p['image'] or not (ASSETS/p['image']).is_file():raise ValueError('Upload or generate an image first')
 if not p['scheduled_at'] or parse_date(p['scheduled_at'])<=datetime.now(timezone.utc):raise ValueError('Choose a future publish time')

def pin_draft(a,workflow='api'):
 if article_rule_error(a['id']):raise ValueError(article_rule_error(a['id']))
 p={'id':uid(),'site_id':a['site_id'],'article_id':a['id'],'title':a['title'][:100],'description':a['description'][:500 if workflow=='csv' else 800],'alt_text':'','link':a['url'],'image':'','board_id':'','scheduled_at':'','status':'draft','error':'','pinterest_id':'','created_at':datetime.now(timezone.utc).isoformat()}
 p.update(workflow=workflow,board_name='',media_url='',image_webp='',keywords='',schedule_timezone='America/New_York',exported_batch='',template_settings='')
 return p

def create_pin(a,workflow='api'):
 p=pin_draft(a,workflow)
 with db() as c:c.execute('INSERT INTO pins('+','.join(p)+') VALUES('+','.join('?'*len(p))+')',list(p.values()))
 return p

def import_image_data(data):
 try:raw=base64.b64decode(data['data'],validate=True)
 except (ValueError,TypeError):raise ValueError('Choose a valid image file')
 if not raw or len(raw)>15_000_000:raise ValueError('Choose an image under 15 MB')
 return raw

def import_time(pin,pins,reserved=(),connection=None):
 policies=[dict(row) for row in connection.execute('SELECT * FROM article_policies WHERE article_id=?',(pin['article_id'],))] if connection else rows('SELECT * FROM article_policies WHERE article_id=?',(pin['article_id'],))
 limit=policies[0]['annual_limit'] if policies and policies[0]['limited'] else 0
 return pin_import_auto.next_slot(pin,pins,datetime.now(timezone.utc),canonical_pin_url,
  lambda proposed:pin_rule_error(proposed,connection=connection),reserved,limit)

def analyze_pin_image(data):
 site=one('SELECT * FROM sites WHERE id=?',(data['site'],));raw=import_image_data(data)
 articles=rows('SELECT * FROM articles WHERE site_id=?',(site['id'],));pins=rows('SELECT * FROM pins WHERE site_id=?',(site['id'],))
 chosen=next((article for article in articles if article['id']==data.get('article')),None)
 if data.get('article') and not chosen:raise ValueError('Choose an article from this website')
 try:lines=pin_import_auto.read_artwork(raw,ROOT/'pin_ocr')
 except ValueError:
  if not chosen:raise
  lines=[]
 match={'article':chosen,'matched':True,'candidates':[],'reason':''} if chosen else pin_import_auto.match_article(articles,lines,str(data.get('filename','')),site['url'])
 result={'article':match['article'],'matched':match['matched'],'candidates':match['candidates'],'warning':match['reason']}
 article=match['article']
 if not article:return result
 fields=pin_import_auto.fields_for(article,pins,lines,canonical_pin_url)
 pin={**pin_draft(article,'csv'),**fields}
 reserved=[];by_id={article['id']:article for article in articles}
 pending=data.get('reserved',[])
 if not isinstance(pending,list) or len(pending)>2000:raise ValueError('Too many pending images')
 for index,item in enumerate(pending):
  if not isinstance(item,dict) or item.get('article') not in by_id:continue
  previous=by_id[item['article']]
  reserved.append({'id':'pending:'+str(index),'site_id':site['id'],'link':previous['url'],'scheduled_at':item.get('scheduled_at',''),'status':'draft'})
 fields['scheduled_at']=import_time(pin,pins,reserved)
 fields['publish_label']=parse_date(fields['scheduled_at']).astimezone(ZoneInfo(CSV_ZONE)).strftime('%d %b %Y, %H:%M %Z') if fields['scheduled_at'] else ''
 result.update(fields=fields,board_choices=sorted({pin['board_name'] for pin in pins if pin.get('board_name')}))
 if not fields['board_name']:result['warning']=(result['warning']+' Choose the Pinterest board.').strip()
 if not fields['scheduled_at']:result['warning']=(result['warning']+' No suitable publish slot was found; review the article rules.').strip()
 return result

def import_pin_image(data):
 article=one('SELECT * FROM articles WHERE id=?',(data['article'],))
 if article['site_id']!=data['site']:raise ValueError('Choose an article from the selected website')
 title=str(data.get('title',article['title'][:100])).strip()
 if not title or len(title)>100:raise ValueError('Enter a Pin title of 1–100 characters')
 raw=import_image_data(data)
 pin=pin_draft(article,'csv');pin['title']=title
 if data.get('auto_fill'):
  defaults=pin_import_auto.fields_for(article,rows('SELECT * FROM pins WHERE site_id=?',(article['site_id'],)),[],canonical_pin_url)
  for field,limit in [('description',500),('alt_text',500),('board_name',300),('keywords',2000)]:
   pin[field]=str(data.get(field,defaults[field])).strip()
   if len(pin[field])>limit:raise ValueError(field+' is too long')
 try:attach_local_image(pin,raw)
 except OSError:raise ValueError('Could not read this image. Choose a PNG, JPG or WebP file.')
 with LOCK:
  with db() as c:
   c.execute('BEGIN IMMEDIATE')
   duplicate=c.execute('SELECT * FROM pins WHERE site_id=? AND (image=? OR image_webp=?) ORDER BY created_at LIMIT 1',
    (article['site_id'],pin['image'],pin['image_webp'])).fetchone()
   if duplicate:
    existing=dict(duplicate)
    active=c.execute("SELECT pin_id FROM approval_jobs WHERE pin_id=? AND status IN ('queued','uploading','uncertain')",(existing['id'],)).fetchone()
    if data.get('auto_fill') and existing['article_id']==article['id'] and not existing['removed_at'] and existing['status'] in ('draft','failed','missed') and not active:
     for field in ('description','alt_text','board_name','keywords'):
      if not existing.get(field):existing[field]=pin[field]
     if not existing.get('scheduled_at') or parse_date(existing['scheduled_at'])<=datetime.now(timezone.utc):
      existing['scheduled_at']=import_time(existing,[dict(row) for row in c.execute('SELECT * FROM pins')],connection=c)
     c.execute('UPDATE pins SET description=?,alt_text=?,board_name=?,keywords=?,scheduled_at=? WHERE id=?',tuple(existing[field] for field in ('description','alt_text','board_name','keywords','scheduled_at','id')))
    return {'pin':existing,'duplicate':True}
   if data.get('auto_fill'):pin['scheduled_at']=import_time(pin,[dict(row) for row in c.execute('SELECT * FROM pins')],connection=c)
   c.execute('INSERT INTO pins('+','.join(pin)+') VALUES('+','.join('?'*len(pin))+')',list(pin.values()))
 return {'pin':pin,'duplicate':False}

def publish_due():
 with LOCK:
  if not rows("SELECT * FROM settings WHERE key='publishing' AND value='true'"):return
  for p in rows("SELECT * FROM pins WHERE status='scheduled' AND removed_at='' ORDER BY scheduled_at"):
   rule_error=pin_rule_error(p)
   if rule_error:
    with db() as c:c.execute("UPDATE pins SET status='draft',error=? WHERE id=?",(rule_error,p['id']))
    continue
   now=datetime.now(timezone.utc);due=parse_date(p['scheduled_at'])
   if due>now:continue
   if (now-due).total_seconds()>900:
    with db() as c:c.execute("UPDATE pins SET status='missed',error='Time passed while app was closed or publishing paused. Reschedule to publish.' WHERE id=? AND status='scheduled'",(p['id'],))
    continue
   if not token(p['site_id']):continue
   with db() as c:
    if c.execute("UPDATE pins SET status='publishing' WHERE id=? AND status='scheduled'",(p['id'],)).rowcount!=1:continue
   try:
    data=base64.b64encode((ASSETS/p['image']).read_bytes()).decode()
    r=pinterest(p['site_id'],'pins',{'board_id':p['board_id'],'title':p['title'],'description':p['description'],'alt_text':p['alt_text'],'link':p['link'],'media_source':{'source_type':'image_base64','content_type':'image/jpeg','data':data}})
    if not r.get('id'):raise ValueError('Pinterest did not return a pin ID; check Pinterest before retrying')
    with db() as c:c.execute("UPDATE pins SET status='published',pinterest_id=?,error='' WHERE id=?",(r['id'],p['id']))
   except Exception as e:
    # No automatic retry: a timeout can follow a successful remote write.
    status='failed' if isinstance(e,HTTPError) and 400<=e.code<500 else 'uncertain'
    with db() as c:c.execute('UPDATE pins SET status=?,error=? WHERE id=?',(status,'Pinterest rejected the request. Reconnect/check board and reschedule.' if status=='failed' else 'Publishing outcome unknown. Check Pinterest before rescheduling.',p['id']))
def worker():
 while True:
  try:publish_due()
  except Exception:pass
  time.sleep(20)

# CSV publishing and article rules. These records are separate from imported
# articles so a WordPress refresh cannot overwrite the owner's restrictions.
def init_bulk(c):
 c.executescript('''
 CREATE TABLE IF NOT EXISTS seasons(
  id TEXT PRIMARY KEY,site_id TEXT NOT NULL,name TEXT NOT NULL COLLATE NOCASE,
  start_date TEXT NOT NULL,end_date TEXT NOT NULL,annual INTEGER NOT NULL DEFAULT 1,
  UNIQUE(site_id,name));
 CREATE TABLE IF NOT EXISTS article_policies(
  article_id TEXT PRIMARY KEY,blacklisted INTEGER NOT NULL DEFAULT 0,season_ids TEXT NOT NULL DEFAULT '[]');
 CREATE TABLE IF NOT EXISTS wordpress_article_ids(
  site_id TEXT NOT NULL,post_id INTEGER NOT NULL,article_id TEXT NOT NULL,
  PRIMARY KEY(site_id,post_id));
 CREATE TABLE IF NOT EXISTS export_batches(
  id TEXT PRIMARY KEY,site_id TEXT NOT NULL,pin_ids TEXT NOT NULL,csv_content TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'prepared',created_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS batch_progress(
  batch_id TEXT PRIMARY KEY,downloaded_at TEXT NOT NULL DEFAULT '',published_confirmed_at TEXT NOT NULL DEFAULT '');
 CREATE TABLE IF NOT EXISTS hosted_images(
  site_id TEXT NOT NULL,image TEXT NOT NULL,media_url TEXT NOT NULL,wp_media_id TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(site_id,image));
 ''')
 policy_columns={r[1] for r in c.execute('PRAGMA table_info(article_policies)')}
 if 'limited' not in policy_columns:
  c.execute('ALTER TABLE article_policies ADD COLUMN limited INTEGER NOT NULL DEFAULT 0')
  c.execute('ALTER TABLE article_policies ADD COLUMN annual_limit INTEGER NOT NULL DEFAULT 3')
  c.execute('UPDATE article_policies SET limited=blacklisted,blacklisted=0')
 columns={r[1] for r in c.execute('PRAGMA table_info(pins)')}
 for name,default in [('workflow','api'),('board_name',''),('media_url',''),('keywords',''),
                      ('schedule_timezone','America/New_York'),('exported_batch',''),('removed_at',''),('image_webp',''),('template_settings',''),('manual_approved_at',''),('wp_cleaned_at','')]:
  if name not in columns:c.execute(f"ALTER TABLE pins ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")

def article_state():
 usage=annual_pin_usage()
 policies={r['article_id']:r for r in rows('SELECT * FROM article_policies')}
 result=rows('SELECT * FROM articles ORDER BY rowid DESC')
 for article in result:
  policy=policies.get(article['id'],{})
  article['blacklisted']=False # Compatibility for older draft-creation clients.
  article['limited']=bool(policy.get('limited',False))
  article['annual_limit']=policy.get('annual_limit',3)
  article['annual_year']=datetime.now(timezone.utc).astimezone(ZoneInfo(SCHEDULE_ZONE)).year
  article['annual_used']=usage.get((article['site_id'],canonical_pin_url(article['url']),article['annual_year']),0)
  article['annual_remaining']=max(0,article['annual_limit']-article['annual_used']) if article['limited'] else None
  article['season_ids']=json.loads(policy.get('season_ids','[]'))
 return result

def season_allows(season,day):
 if season['annual']:
  start,end=season['start_date'][5:],season['end_date'][5:]
  current=day.strftime('%m-%d')
  return start<=current<=end if start<=end else current>=start or current<=end
 return season['start_date']<=day.isoformat()<=season['end_date']

def canonical_pin_url(url):
 parsed=urlparse(url)
 query=tuple(sorted((key,tuple(values)) for key,values in parse_qs(parsed.query).items() if not key.lower().startswith('utm_') and key.lower() not in ('fbclid','gclid')))
 return ((parsed.hostname or '').lower().removeprefix('www.'),parsed.path.rstrip('/') or '/',query)

ANNUAL_RESERVED=('ready','scheduled','exported','uploaded','published','publishing','uncertain')
ANNUAL_HISTORY=('exported','uploaded','published','publishing','uncertain')

def annual_reservation(pin):
 return bool(pin.get('scheduled_at')) and pin['status'] in ANNUAL_RESERVED and (not pin.get('removed_at') or pin['status'] in ANNUAL_HISTORY)

def annual_pin_usage():
 usage={}
 for pin in rows('SELECT site_id,link,scheduled_at,status,removed_at FROM pins'):
  if annual_reservation(pin):
   year=parse_date(pin['scheduled_at']).astimezone(ZoneInfo(SCHEDULE_ZONE)).year
   key=(pin['site_id'],canonical_pin_url(pin['link']),year);usage[key]=usage.get(key,0)+1
 return usage

def annual_limit_error(pin,connection=None):
 if not pin.get('scheduled_at'):return ''
 def query(sql,args=()):
  return [dict(row) for row in connection.execute(sql,args).fetchall()] if connection else rows(sql,args)
 policies=query('SELECT a.url,p.annual_limit FROM article_policies p JOIN articles a ON a.id=p.article_id WHERE a.site_id=? AND p.limited=1',(pin['site_id'],))
 key=canonical_pin_url(pin['link']);limits=[p['annual_limit'] for p in policies if canonical_pin_url(p['url'])==key]
 if not limits:return ''
 limit=min(limits);year=parse_date(pin['scheduled_at']).astimezone(ZoneInfo(SCHEDULE_ZONE)).year
 reserved=[p for p in query('SELECT * FROM pins WHERE site_id=?',(pin['site_id'],)) if annual_reservation(p) and canonical_pin_url(p['link'])==key and parse_date(p['scheduled_at']).astimezone(ZoneInfo(SCHEDULE_ZONE)).year==year and p['id']!=pin.get('id')]
 # Keep immutable publication history first, then the earliest approved dates.
 if pin.get('id') and annual_reservation(pin):
  reserved.append(pin)
  reserved.sort(key=lambda p:(p['status'] not in ANNUAL_HISTORY,parse_date(p['scheduled_at']),p.get('created_at',''),p['id']))
  if pin['id'] in {p['id'] for p in reserved[:limit]}:return ''
 elif len(reserved)<limit:return ''
 return f'Limited URL: at most {limit} Pins in {year} (New York calendar year). Choose a different year or review the existing reservations.'

def article_rule_error(article_id,scheduled_at=None,zone='America/New_York',pin_id=None,link=None,include_annual=True,connection=None):
 def query(sql,args=()):
  return [dict(row) for row in connection.execute(sql,args).fetchall()] if connection else rows(sql,args)
 article=query('SELECT * FROM articles WHERE id=?',(article_id,))[0]
 policies=query('SELECT * FROM article_policies WHERE article_id=?',(article_id,))
 ids=json.loads(policies[0]['season_ids']) if policies else []
 if ids and scheduled_at:
  day=parse_date(scheduled_at).astimezone(ZoneInfo(zone)).date()
  seasons=[r for r in query('SELECT * FROM seasons WHERE site_id=?',(article['site_id'],)) if r['id'] in ids]
  if len(seasons)!=len(ids):return 'An assigned season is missing. Review the article rules.'
  if not any(season_allows(r,day) for r in seasons):
   return 'Outside the article’s allowed season dates ('+', '.join(r['name'] for r in seasons)+').'
 if include_annual and scheduled_at:
  found=query('SELECT * FROM pins WHERE id=?',(pin_id,)) if pin_id else []
  pin=found[0] if found else {'id':pin_id,'site_id':article['site_id'],'status':'draft','removed_at':''}
  pin.update(scheduled_at=scheduled_at,link=link or article['url'])
  return annual_limit_error(pin,connection)
 return ''

def pin_rule_error(pin,include_annual=True,connection=None):
 # A human approval applies to this reviewed Pin, not to the article globally.
 if pin.get('manual_approved_at'):return ''
 return article_rule_error(pin['article_id'],pin.get('scheduled_at'),pin.get('schedule_timezone',SCHEDULE_ZONE),pin['id'],pin['link'],include_annual=include_annual,connection=connection)

def invalidate_approvals(c,site_id):
 pins=c.execute("SELECT p.* FROM pins p WHERE p.site_id=? AND p.status IN ('ready','scheduled') ORDER BY scheduled_at,created_at,id",(site_id,)).fetchall()
 for pin in pins:
  error=pin_rule_error(dict(pin),connection=c)
  if error:c.execute("UPDATE pins SET status='draft',error=? WHERE id=?",(error,pin['id']))

def save_article_policy(data):
 article=one('SELECT * FROM articles WHERE id=?',(data['id'],))
 ids=data.get('season_ids',[])
 if not isinstance(ids,list) or not all(isinstance(x,str) for x in ids):raise ValueError('Choose valid season tags')
 ids=list(dict.fromkeys(ids))
 allowed={r['id'] for r in rows('SELECT id FROM seasons WHERE site_id=?',(article['site_id'],))}
 if not set(ids)<=allowed:raise ValueError('Season tags must belong to this website')
 current=rows('SELECT * FROM article_policies WHERE article_id=?',(article['id'],))
 previous=current[0] if current else {}
 limited=data.get('limited',data.get('blacklisted',bool(previous.get('limited',False))))
 limit=data.get('annual_limit',previous.get('annual_limit',3))
 if not isinstance(limited,bool):raise ValueError('Choose a valid Limited setting')
 if type(limit) is not int or limit not in (2,3):raise ValueError('Choose 2 or 3 Pins per year')
 with LOCK:
  with db() as c:
   c.execute('INSERT INTO article_policies(article_id,blacklisted,season_ids,limited,annual_limit) VALUES(?,0,?,?,?) ON CONFLICT(article_id) DO UPDATE SET blacklisted=0,season_ids=excluded.season_ids,limited=excluded.limited,annual_limit=excluded.annual_limit',(article['id'],json.dumps(ids),int(limited),limit))
   invalidate_approvals(c,article['site_id'])
 return {'ok':True,'notice':'Limited URLs allow 2 or 3 Pins per New York calendar year. Already uploaded Pins must be changed or cancelled in Pinterest.'}

def save_season(data):
 site=one('SELECT id FROM sites WHERE id=?',(data['site'],))
 name=str(data.get('name','')).strip()
 if not name or len(name)>80:raise ValueError('Enter a season name of 1–80 characters')
 from datetime import date as calendar_date
 try:
  start=calendar_date.fromisoformat(data['start_date']);end=calendar_date.fromisoformat(data['end_date'])
 except (ValueError,TypeError,KeyError):raise ValueError('Choose valid start and end dates')
 annual=data.get('annual',True)
 if not isinstance(annual,bool):raise ValueError('Choose whether this season repeats annually')
 if not annual and end<start:raise ValueError('The end date must be on or after the start date')
 sid=data.get('id') or uid()
 if data.get('id'):one('SELECT id FROM seasons WHERE id=? AND site_id=?',(sid,site['id']))
 with LOCK:
  with db() as c:
   try:
    c.execute('INSERT INTO seasons VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,start_date=excluded.start_date,end_date=excluded.end_date,annual=excluded.annual',
              (sid,site['id'],name,start.isoformat(),end.isoformat(),int(annual)))
   except sqlite3.IntegrityError:raise ValueError('A season with this name already exists for this website')
   invalidate_approvals(c,site['id'])
 return one('SELECT * FROM seasons WHERE id=?',(sid,))

def public_media_url(url):
 url=public_url(str(url).strip());p=urlparse(url);host=p.hostname.lower()
 if host=='localhost' or host.endswith(('.localhost','.local')) or '.' not in host:
  raise ValueError('Use a public image URL, not a local address')
 try:address=ipaddress.ip_address(host)
 except ValueError:address=None
 if address and not address.is_global:raise ValueError('The image URL must be publicly accessible')
 if p.fragment:raise ValueError('Use a direct image URL without a fragment')
 return url

def validate_csv_pin(pin,require_media=True,check_rules=True):
 if pin.get('workflow')!='csv':raise ValueError('This pin uses the direct API workflow')
 for key,limit in [('title',100),('description',500),('alt_text',500)]:
  if len(pin.get(key,''))>limit:raise ValueError(f'{key.replace("_"," ")} exceeds {limit} characters')
 if not pin['title'].strip():raise ValueError('Add a Pinterest title')
 if not pin.get('board_name','').strip():raise ValueError('Enter the Pinterest board name, not a board ID')
 public_url(pin['link'])
 if require_media and not pin.get('media_url'):raise ValueError('Add a public image URL or upload the finished image to WordPress')
 if pin.get('media_url'):public_media_url(pin['media_url'])
 if not pin.get('image') or not (ASSETS/pin['image']).is_file():raise ValueError('Add the finished image')
 if not pin['scheduled_at'] or parse_date(pin['scheduled_at'])<=datetime.now(timezone.utc):raise ValueError('Choose a future publish date and time')
 ZoneInfo(pin.get('schedule_timezone','America/New_York'))
 error=pin_rule_error(pin) if check_rules else ''
 if error:raise ValueError(error)

def pin_state():
 pins=rows("SELECT * FROM pins WHERE removed_at='' ORDER BY created_at DESC")
 owned={(x['site_id'],x['media_url']) for x in rows("SELECT site_id,media_url FROM hosted_images WHERE wp_media_id!=''")}
 for pin in pins:
  pin['wp_upload_owned']=bool(pin['media_url']) and (pin['site_id'],pin['media_url']) in owned
  pin['policy_warning']=article_rule_error(pin['article_id'],pin['scheduled_at'],pin.get('schedule_timezone',SCHEDULE_ZONE),pin['id'],pin['link'])
  pin['rule_error']='' if pin.get('manual_approved_at') else pin['policy_warning']
  pin['csv_error']=''
  if pin.get('workflow')=='csv' and pin['status'] in ('draft','ready'):
   try:validate_csv_pin(pin)
   except Exception as error:pin['csv_error']=str(error)
 return reschedule_annotations(pins)

def batch_state():
 result=rows('SELECT id,site_id,pin_ids,status,created_at FROM export_batches ORDER BY created_at DESC')
 progress={p['batch_id']:p for p in rows('SELECT * FROM batch_progress')}
 scheduled={p['id']:p['scheduled_at'] for p in rows('SELECT id,scheduled_at FROM pins')}
 for batch in result:
  batch['pin_ids']=json.loads(batch['pin_ids']);batch['count']=len(batch['pin_ids'])
  batch.update({key:progress.get(batch['id'],{}).get(key,'') for key in ('downloaded_at','published_confirmed_at')})
  times=[parse_date(scheduled[pid]) for pid in batch['pin_ids'] if scheduled.get(pid)]
  batch['first_publish_at']=min(times).isoformat() if times else ''
  batch['last_publish_at']=max(times).isoformat() if times else ''
  batch['elapsed_count']=sum(at<=datetime.now(timezone.utc) for at in times)
  batch['can_confirm_published']=batch['status']!='void' and bool(times) and len(times)==batch['count'] and batch['elapsed_count']==batch['count']
  try:batch_download_checks(batch);batch['blocked_reason']=''
  except ValueError as error:batch['blocked_reason']=str(error)
 return result

def csv_text(pins):
 stream=io.StringIO();writer=csv.writer(stream)
 writer.writerow(['Title','Media URL','Pinterest board','Thumbnail','Description','Link','Publish date','Keywords'])
 for pin in pins:
  # Export Central European wall-clock values, including the correct CET/CEST date.
  writer.writerow([pin['title'],pin['media_url'],pin['board_name'],'',pin['description'],pin['link'],
                   parse_date(pin['scheduled_at']).astimezone(ZoneInfo(CSV_ZONE)).strftime('%Y-%m-%dT%H:%M:%S'),pin.get('keywords','')])
 return stream.getvalue()

def create_csv_batch(site_id,ids):
 if not isinstance(ids,list) or not ids or len(ids)>200:raise ValueError('Select between 1 and 200 Pins per CSV upload')
 if not all(isinstance(x,str) for x in ids) or len(set(ids))!=len(ids):raise ValueError('Select each Pin only once')
 one('SELECT id FROM sites WHERE id=?',(site_id,))
 with LOCK:
  pins=[one('SELECT * FROM pins WHERE id=? AND site_id=?',(pid,site_id)) for pid in ids]
  keys=set();urls=set()
  for pin in pins:
   if pin.get('removed_at'):raise ValueError('Restore a removed Pin before exporting it')
   if pin['status']!='ready':raise ValueError('Only approved, unexported Pins can be added to a batch')
   try:validate_csv_pin(pin)
   except ValueError as error:raise ValueError(pin['title']+': '+str(error))
   key=pin['image']
   if key in keys or pin['media_url'] in urls:raise ValueError('The same image appears more than once in this batch')
   keys.add(key);urls.add(pin['media_url'])
   previous=rows("SELECT id FROM pins WHERE site_id=? AND id!=? AND (image=? OR media_url=?) AND status IN ('exported','uploaded','published','publishing','scheduled')",(site_id,pin['id'],key,pin['media_url']))
   if previous:raise ValueError('This image is already exported, scheduled or published for this website')
  pins.sort(key=lambda p:parse_date(p['scheduled_at']))
  bid=uid();created=datetime.now(timezone.utc).isoformat();content=csv_text(pins)
  with db() as c:
   c.execute('INSERT INTO export_batches VALUES(?,?,?,?,?,?)',(bid,site_id,json.dumps([p['id'] for p in pins]),content,'prepared',created))
   for pin in pins:c.execute("UPDATE pins SET status='exported',exported_batch=? WHERE id=?",(bid,pin['id']))
 return {'id':bid,'count':len(pins),'download_url':'/api/batch-csv?id='+bid}

def batch_download_checks(batch):
 if batch['status']=='void':raise ValueError('This batch was discarded. Create a new batch instead.')
 for pid in batch['pin_ids'] if isinstance(batch['pin_ids'],list) else json.loads(batch['pin_ids']):
  pin=one('SELECT * FROM pins WHERE id=?',(pid,))
  if pin.get('wp_cleaned_at'):raise ValueError('WordPress images from this batch were cleaned up after publication. This CSV is retained as history and cannot be reused.')
  error=pin_rule_error(pin,include_annual=batch['status']!='uploaded')
  if error:raise ValueError('Batch blocked by updated article rules: '+error)
  if batch['status']=='prepared' and parse_date(pin['scheduled_at'])<=datetime.now(timezone.utc):
   raise ValueError('A scheduled time has passed. Discard this unuploaded batch and reschedule its Pins.')

def batch_csv(batch_id):
 batch=one('SELECT * FROM export_batches WHERE id=?',(batch_id,))
 batch_download_checks(batch)
 # Keep saved snapshots immutable. Old batches used New York wall time (and
 # the earliest version used UTC); only the downloaded date cells change.
 table=list(csv.reader(io.StringIO(batch['csv_content'])));ids=json.loads(batch['pin_ids'])
 if not table or table[0].count('Publish date')!=1 or len(table)!=len(ids)+1:raise ValueError('This batch has an invalid CSV snapshot. Review it before downloading.')
 column=table[0].index('Publish date')
 for row,pin_id in zip(table[1:],ids):
  if len(row)!=len(table[0]):raise ValueError('This batch has an invalid CSV row. Review it before downloading.')
  pin=one('SELECT scheduled_at FROM pins WHERE id=?',(pin_id,));at=parse_date(pin['scheduled_at'])
  known={at.astimezone(ZoneInfo(zone)).strftime('%Y-%m-%dT%H:%M:%S') for zone in (SCHEDULE_ZONE,CSV_ZONE,'UTC')}
  if row[column] not in known:raise ValueError('A saved CSV date no longer matches its locked Pin. Review this batch before downloading.')
  row[column]=at.astimezone(ZoneInfo(CSV_ZONE)).strftime('%Y-%m-%dT%H:%M:%S')
 stream=io.StringIO();csv.writer(stream).writerows(table)
 return batch,stream.getvalue()

def download_receipt(batch_id):
 now=time.monotonic()
 with DOWNLOAD_LOCK:
  for token,item in list(DOWNLOAD_RECEIPTS.items()):
   if now-item['created']>3600:DOWNLOAD_RECEIPTS.pop(token,None)
  if len(DOWNLOAD_RECEIPTS)>=256:DOWNLOAD_RECEIPTS.pop(next(iter(DOWNLOAD_RECEIPTS)))
  token=secrets.token_urlsafe(24);DOWNLOAD_RECEIPTS[token]={'batch_id':batch_id,'created':now,'confirmed_at':''}
 return token

def confirm_batch_download(data):
 batch=one('SELECT id FROM export_batches WHERE id=?',(data['id'],))
 if data.get('saved') is not True:raise ValueError('Confirm the CSV was saved successfully')
 with DOWNLOAD_LOCK:
  receipt=DOWNLOAD_RECEIPTS.get(data.get('receipt'))
  if not receipt or receipt['batch_id']!=batch['id'] or time.monotonic()-receipt['created']>3600:raise ValueError('Download this CSV again before confirming its save')
  if not receipt['confirmed_at']:
   confirmed=datetime.now(timezone.utc).isoformat()
   with db() as c:c.execute("INSERT INTO batch_progress(batch_id,downloaded_at) VALUES(?,?) ON CONFLICT(batch_id) DO UPDATE SET downloaded_at=excluded.downloaded_at",(batch['id'],confirmed))
   receipt['confirmed_at']=confirmed
 return {'ok':True,'downloaded_at':receipt['confirmed_at']}

def confirm_batch_publication(data):
 if type(data.get('published')) is not bool:raise ValueError('Choose whether you confirmed publication')
 with LOCK:
  batch=one('SELECT * FROM export_batches WHERE id=?',(data['id'],))
  if batch['status']=='void':raise ValueError('A discarded batch cannot be confirmed published')
  pins=[one('SELECT * FROM pins WHERE id=?',(pid,)) for pid in json.loads(batch['pin_ids'])]
  for pin in pins:guard_cleanup_job(pin)
  if data['published'] and (not pins or any(not p.get('scheduled_at') or parse_date(p['scheduled_at'])>datetime.now(timezone.utc) for p in pins)):
   raise ValueError('Some Pins still have future publish times. Confirm the whole batch after its last scheduled time.')
  confirmed=datetime.now(timezone.utc).isoformat() if data['published'] else ''
  with db() as c:
   c.execute("INSERT INTO batch_progress(batch_id,published_confirmed_at) VALUES(?,?) ON CONFLICT(batch_id) DO UPDATE SET published_confirmed_at=excluded.published_confirmed_at",(batch['id'],confirmed))
   if data['published']:
    c.execute("UPDATE export_batches SET status='uploaded' WHERE id=?",(batch['id'],))
    c.execute("UPDATE pins SET status='uploaded' WHERE exported_batch=? AND status IN ('exported','uploaded')",(batch['id'],))
 return {'ok':True,'published_confirmed_at':confirmed}

def change_batch_status(data):
 with LOCK:
  batch=one('SELECT * FROM export_batches WHERE id=?',(data['id'],))
  action=data.get('status')
  if action=='uploaded':
   if batch['status'] not in ('prepared','uploaded'):raise ValueError('This batch is no longer active')
   with db() as c:
    c.execute("UPDATE export_batches SET status='uploaded' WHERE id=?",(batch['id'],))
    c.execute("UPDATE pins SET status='uploaded' WHERE exported_batch=?",(batch['id'],))
  elif action=='void':
   if batch['status']!='prepared' or data.get('not_uploaded') is not True:raise ValueError('Only discard a batch you have not uploaded to Pinterest')
   with db() as c:
    c.execute("UPDATE export_batches SET status='void' WHERE id=?",(batch['id'],))
    c.execute("UPDATE pins SET status='draft',manual_approved_at='',exported_batch='' WHERE exported_batch=?",(batch['id'],))
  else:raise ValueError('Choose a valid batch action')
 return {'ok':True}

def remove_pin(pin_id):
 with LOCK:
  pin=one('SELECT * FROM pins WHERE id=?',(pin_id,))
  guard_approval_job(pin)
  if pin.get('removed_at'):return {'ok':True}
  if pin['status']=='publishing':raise ValueError('This Pin is publishing. Wait for it to finish before removing it.')
  # Keep exported/publication records and image files for immutable batch
  # snapshots and duplicate checks. Unschedule only locally queued Pins.
  status='draft' if pin['status'] in ('draft','ready','scheduled','missed','failed') else pin['status']
  with db() as c:c.execute('UPDATE pins SET removed_at=?,status=?,manual_approved_at=? WHERE id=?',(datetime.now(timezone.utc).isoformat(),status,'' if status=='draft' else pin.get('manual_approved_at',''),pin_id))
 return {'ok':True}

def restore_pin(pin_id):
 with LOCK:
  pin=one('SELECT * FROM pins WHERE id=?',(pin_id,))
  if not pin.get('removed_at'):return {'ok':True}
  with db() as c:c.execute("UPDATE pins SET removed_at='' WHERE id=?",(pin_id,))
 return {'ok':True}

class NoCredentialRedirect(HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  raise ValueError('WordPress redirected this request. Use the website’s final HTTPS address before connecting.')

def wp_request(site_id,path,body=None,headers=None,credentials=None,method=None):
 site=one('SELECT * FROM sites WHERE id=?',(site_id,))
 if urlparse(site['url']).scheme!='https':raise ValueError('WordPress image uploads require an HTTPS website')
 credentials=credentials or WP_CREDS.get(site_id)
 if not credentials:raise ValueError('Connect WordPress in Connections first, or use an existing public image URL')
 auth=base64.b64encode((credentials['username']+':'+credentials['password']).encode()).decode()
 req=Request(site['url'].rstrip('/')+'/wp-json/wp/v2/'+path,data=body,method=method,
             headers={'Authorization':'Basic '+auth,'User-Agent':'LocalPinStudio/1.0',**(headers or {})})
 if path.startswith('media?') and body is not None and getattr(APPROVAL_CONTEXT,'pin_id',None):APPROVAL_CONTEXT.upload_attempted=True
 with build_opener(NoCredentialRedirect()).open(req,timeout=40) as response:
  raw=response.read(2_000_001)
  if len(raw)>2_000_000:raise ValueError('WordPress response is too large')
 return json.loads(raw)

def keychain_credentials(site_id,operation,credentials=None):
 """Access only Pin Studio's own per-site item in the macOS login Keychain."""
 if sys.platform!='darwin':
  if operation=='save':raise ValueError('Remembering connections requires macOS Keychain')
  return None
 import ctypes as ct
 security=ct.CDLL('/System/Library/Frameworks/Security.framework/Security')
 cf=ct.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
 find=security.SecKeychainFindGenericPassword
 find.argtypes=[ct.c_void_p,ct.c_uint32,ct.c_char_p,ct.c_uint32,ct.c_char_p,ct.POINTER(ct.c_uint32),ct.POINTER(ct.c_void_p),ct.POINTER(ct.c_void_p)];find.restype=ct.c_int32
 security.SecKeychainItemFreeContent.argtypes=[ct.c_void_p,ct.c_void_p]
 security.SecKeychainItemModifyAttributesAndData.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_uint32,ct.c_char_p]
 security.SecKeychainAddGenericPassword.argtypes=[ct.c_void_p,ct.c_uint32,ct.c_char_p,ct.c_uint32,ct.c_char_p,ct.c_uint32,ct.c_char_p,ct.c_void_p]
 security.SecKeychainItemDelete.argtypes=[ct.c_void_p]
 cf.CFRelease.argtypes=[ct.c_void_p]
 site=one('SELECT * FROM sites WHERE id=?',(site_id,))
 service=b'Pin Studio WordPress';account=(site_id+'@'+site['url'].rstrip('/')).encode()
 size=ct.c_uint32();secret=ct.c_void_p();item=ct.c_void_p()
 result=find(None,len(service),service,len(account),account,ct.byref(size),ct.byref(secret),ct.byref(item))
 try:
  if result not in (0,-25300):raise ValueError('macOS Keychain could not open this connection. Allow Pin Studio access or connect for this session only.')
  if operation=='read':
   return json.loads(ct.string_at(secret,size.value).decode()) if result==0 else None
  if operation=='delete':
   if result==0 and security.SecKeychainItemDelete(item)!=0:raise ValueError('Could not remove the saved connection from macOS Keychain')
   return
  if operation!='save':raise ValueError('Unknown Keychain operation')
  raw=json.dumps(credentials).encode()
  code=(security.SecKeychainItemModifyAttributesAndData(item,None,len(raw),raw) if result==0 else
        security.SecKeychainAddGenericPassword(None,len(service),service,len(account),account,len(raw),raw,None))
  if code!=0:raise ValueError('Could not save this connection in macOS Keychain. It remains connected for this session.')
 finally:
  if secret.value:security.SecKeychainItemFreeContent(None,secret)
  if item.value:cf.CFRelease(item)

def remembered_wordpress():
 return {s['id']:bool(rows("SELECT key FROM settings WHERE key=? AND value='true'",('wp-remember:'+s['id'],))) for s in rows('SELECT id FROM sites')}

def restore_wordpress_connections():
 for site,remembered in remembered_wordpress().items():
  if not remembered:continue
  try:
   credentials=keychain_credentials(site,'read')
   if not credentials or not credentials.get('username') or not credentials.get('password'):raise ValueError('The saved WordPress connection was not found. Connect WordPress again.')
   WP_CREDS[site]=credentials
  except Exception as error:WP_CONNECTION_ERRORS[site]=str(error)

def connect_wordpress(data):
 username=str(data.get('username','')).strip();password=re.sub(r'\s+','',str(data.get('password','')))
 if not username or ':' in username or not password:raise ValueError('Enter your WordPress username and an application password')
 credentials={'username':username,'password':password}
 try:user=wp_request(data['site'],'users/me?context=edit',credentials=credentials)
 except HTTPError as error:
  code=''
  try:code=json.loads(error.read(4000)).get('code','')
  except Exception:pass
  if not isinstance(code,str) or not re.fullmatch(r'[a-zA-Z0-9_:-]{1,80}',code):code=''
  detail='HTTP '+str(error.code)+(' · '+code if code else '')
  if error.code==401:
   raise ValueError('WordPress did not accept the application password ('+detail+'). Use Connect with WordPress to authorize a new connection, or paste its generated application password, not your usual login password. If this continues, the host may be blocking the Authorization header.') from None
  if error.code==403:raise ValueError('WordPress blocked this connection ('+detail+'). Check that the user can upload media and that the site’s security rules allow REST API authentication.') from None
  raise ValueError('WordPress could not complete the connection ('+detail+'). Please try again.') from None
 except URLError as error:
  if isinstance(error.reason,ssl.SSLError):raise ValueError('Pin Studio could not verify the website’s HTTPS certificate. This is a certificate connection problem, not an incorrect password.') from None
  raise ValueError('Pin Studio could not reach WordPress. Check the website address and internet connection, then try again.') from None
 except (TimeoutError,ConnectionError):raise ValueError('The WordPress connection timed out. Please try again.') from None
 except json.JSONDecodeError:raise ValueError('WordPress returned a page instead of an API response. A login redirect or security rule may be blocking the connection.') from None
 if not user.get('capabilities',{}).get('upload_files'):raise ValueError('This WordPress user does not have permission to upload images')
 WP_CREDS[data['site']]=credentials
 WP_CONNECTION_ERRORS.pop(data['site'],None)
 warning=''
 if data.get('remember'):
  try:
   keychain_credentials(data['site'],'save',credentials)
   with db() as c:c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('wp-remember:'+data['site'],'true'))
  except ValueError as error:warning=str(error)
 elif remembered_wordpress().get(data['site']):
  keychain_credentials(data['site'],'delete')
  with db() as c:c.execute('DELETE FROM settings WHERE key=?',('wp-remember:'+data['site'],))
 return {'ok':True,'name':user.get('name',''),'remembered':remembered_wordpress().get(data['site'],False),'warning':warning}

def start_wordpress_authorization(data):
 site=one('SELECT * FROM sites WHERE id=?',(data['site'],))
 if urlparse(site['url']).scheme!='https':raise ValueError('WordPress connections require an HTTPS website')
 now=time.monotonic();state=secrets.token_urlsafe(32)
 with LOCK:
  for key in list(WP_AUTH_FLOWS):
   if WP_AUTH_FLOWS[key]['expires']<=now:WP_AUTH_FLOWS.pop(key)
  if len(WP_AUTH_FLOWS)>=32:raise ValueError('Too many connection attempts. Wait a few minutes before trying again.')
  for flow in WP_AUTH_FLOWS.values():
   if flow['site']==site['id'] and flow['status']=='pending':flow['status']='cancelled'
  WP_AUTH_FLOWS[state]={'site':site['id'],'remember':bool(data.get('remember')),'expires':now+600,'status':'pending','error':'','warning':''}
 callback=f'http://127.0.0.1:{PORT}/api/wp-auth-callback?'+urlencode({'state':state})
 authorization=site['url'].rstrip('/')+'/wp-admin/authorize-application.php?'+urlencode({
  'app_name':'Pin Studio','app_id':'1a8bc92c-824c-4c3a-baa4-090eea77eb61',
  'success_url':callback,'reject_url':callback+'&success=false'})
 return {'state':state,'authorization_url':authorization}

def wordpress_authorization_status(state):
 with LOCK:
  flow=WP_AUTH_FLOWS.get(state)
  if not flow or flow['expires']<=time.monotonic():return {'status':'expired','error':'Connection setup expired. Click Connect with WordPress to try again.'}
  return {key:flow[key] for key in ('status','error','warning')}

def cancel_wordpress_authorization(state):
 with LOCK:
  flow=WP_AUTH_FLOWS.get(state)
  if flow and flow['status']=='pending':flow['status']='cancelled'
 return {'ok':True}

def finish_wordpress_authorization(query):
 state=query.get('state',[''])[0]
 with LOCK:
  flow=WP_AUTH_FLOWS.get(state)
  if not flow or flow['expires']<=time.monotonic() or flow['status']!='pending':return
  if query.get('success',[''])[0]=='false':flow['status']='cancelled';return
  flow['status']='connecting'
 try:
  site=one('SELECT * FROM sites WHERE id=?',(flow['site'],))
  returned_site=unquote(query.get('site_url',[''])[0])
  if urlparse(returned_site).scheme!='https' or website_key(returned_site)!=website_key(site['url']):raise ValueError('WordPress returned a different website. Start the connection again for the selected site.')
  username=unquote(query.get('user_login',[''])[0]);password=unquote(query.get('password',[''])[0])
  if not username or not password or len(username)>300 or len(password)>300:raise ValueError('WordPress did not return valid connection details. Please try again.')
  result=connect_wordpress({'site':flow['site'],'username':username,'password':password,'remember':flow['remember']})
  with LOCK:flow.update(status='connected',warning=result['warning'])
 except (ValueError,TypeError) as error:
  with LOCK:flow.update(status='failed',error=str(error))
 except Exception:
  with LOCK:flow.update(status='failed',error='Pin Studio could not finish this WordPress connection. Please try again.')

def disconnect_wordpress(site_id):
 if remembered_wordpress().get(site_id):keychain_credentials(site_id,'delete')
 with db() as c:c.execute('DELETE FROM settings WHERE key=?',('wp-remember:'+site_id,))
 WP_CREDS.pop(site_id,None);WP_CONNECTION_ERRORS.pop(site_id,None)
 return {'ok':True}

def editable_pin(pin):
 guard_approval_job(pin)
 guard_cleanup_job(pin)
 if pin.get('removed_at'):raise ValueError('Restore this Pin from Removed before editing it')
 if pin['status'] in ('published','publishing','exported','uploaded'):raise ValueError('This Pin is locked. Discard its unuploaded batch before changing the image.')

def store_hosted_image(pin_id,image,url):
 pin=one('SELECT * FROM pins WHERE id=?',(pin_id,));editable_pin(pin)
 with db() as c:c.execute("UPDATE pins SET image=?,media_url=?,status='draft',manual_approved_at='',error='' WHERE id=?",(image,url,pin_id))
 return one('SELECT * FROM pins WHERE id=?',(pin_id,))

def protect_hosted_image_change(pin):
 if pin.get('media_url') and rows('SELECT image FROM hosted_images WHERE site_id=? AND media_url=?',(pin['site_id'],pin['media_url'])):
  raise ValueError('Remove this Pin’s public upload before replacing its design. The local artwork will stay saved.')

def use_public_image(pin_id,url):
 url=public_media_url(url)
 pin=one('SELECT * FROM pins WHERE id=?',(pin_id,));editable_pin(pin)
 if pin['media_url']!=url:protect_hosted_image_change(pin)
 raw=http(url);name=image_save(raw);webp=image_webp_save(raw)
 with LOCK:
  result=store_hosted_image(pin_id,name,url)
  with db() as c:c.execute("UPDATE pins SET image_webp=?,template_settings='' WHERE id=?",(webp,pin_id))
  return one('SELECT * FROM pins WHERE id=?',(pin_id,))

def upload_wordpress_image(pin_id):
 with LOCK:
  return _upload_wordpress_image(pin_id)

def _upload_wordpress_image(pin_id):
 """Upload or reuse the image while the caller holds LOCK."""
 pin=one('SELECT * FROM pins WHERE id=?',(pin_id,));editable_pin(pin)
 if pin['media_url']:return pin
 if not pin['image'] or not (ASSETS/pin['image']).is_file():raise ValueError('Upload or generate a finished image first')
 webp=pin.get('image_webp') or image_webp_save((ASSETS/pin['image']).read_bytes())
 cached=rows('SELECT * FROM hosted_images WHERE site_id=? AND image=?',(pin['site_id'],webp))
 if cached:return store_hosted_image(pin_id,pin['image'],cached[0]['media_url'])
 try:
  result=wp_request(pin['site_id'],'media?'+urlencode({'title':pin['title'],'alt_text':pin['alt_text']}),(ASSETS/webp).read_bytes(),
                    {'Content-Type':'image/webp','Content-Disposition':'attachment; filename="pin-studio-'+webp[:16]+'.webp"'})
 except HTTPError as error:
  if 400<=error.code<500:APPROVAL_CONTEXT.upload_rejected=True
  if error.code in (401,403):
   WP_CREDS.pop(pin['site_id'],None)
   raise ValueError('WordPress could not authorize this upload. Reconnect WordPress and check that this user can upload images.') from None
  raise
 url=public_media_url(result.get('source_url',''))
 with db() as c:
  c.execute('INSERT OR REPLACE INTO hosted_images VALUES(?,?,?,?)',(pin['site_id'],webp,url,str(result.get('id',''))))
  c.execute('UPDATE pins SET image_webp=? WHERE id=?',(webp,pin_id))
 return store_hosted_image(pin_id,pin['image'],url)

def approve_pin(pin_id,expected_snapshot=None,manual=False):
 with LOCK:
  pin=one('SELECT * FROM pins WHERE id=?',(pin_id,));editable_pin(pin)
  if expected_snapshot is not None and approval_snapshot(pin)!=expected_snapshot:raise ValueError('This Pin changed after it was queued. Review it and approve again.')
  csv=pin.get('workflow')=='csv'
  if csv:validate_csv_pin(pin,require_media=False,check_rules=not manual)
  else:validate_pin(pin,check_rules=not manual)
  duplicates=rows("SELECT id FROM pins WHERE id!=? AND site_id=? AND image=? AND status IN ('scheduled','publishing','published','exported','uploaded','ready')",(pin_id,pin['site_id'],pin['image']))
  if duplicates:raise ValueError('This image is already approved, scheduled or published for this account')
  pin=_upload_wordpress_image(pin_id)
  if csv:validate_csv_pin(pin,check_rules=not manual)
  else:validate_pin(pin,check_rules=not manual)
  # 'ready' is the existing approved state consumed by the CSV batch workflow.
  with db() as c:c.execute("UPDATE pins SET status=?,manual_approved_at=?,error='' WHERE id=?",('ready' if csv else 'scheduled',datetime.now(timezone.utc).isoformat() if manual else '',pin_id))
  return one('SELECT * FROM pins WHERE id=?',(pin_id,))

def approval_snapshot(pin):
 fields=('site_id','article_id','title','description','alt_text','link','board_name','board_id','scheduled_at','schedule_timezone','workflow','image','image_webp','keywords','template_settings')
 return json.dumps({key:pin.get(key) for key in fields},sort_keys=True)

def approval_jobs():
 return rows('SELECT pin_id,status,queued_at,started_at,finished_at,error FROM approval_jobs ORDER BY queued_at,pin_id')

def guard_approval_job(pin):
 if getattr(APPROVAL_CONTEXT,'pin_id',None)==pin['id']:return
 if rows("SELECT pin_id FROM approval_jobs WHERE pin_id=? AND status IN ('queued','uploading')",(pin['id'],)):
  raise ValueError('This Pin is queued for approval. Cancel its queued approval or wait for the upload to finish before changing it.')

def queue_approvals(ids,manual=True,missing_upload_confirmed=False):
 if not isinstance(ids,list) or not ids or len(ids)>200 or any(not isinstance(i,str) for i in ids):raise ValueError('Choose between 1 and 200 Pins to approve')
 if missing_upload_confirmed and (missing_upload_confirmed is not True or not manual or len(ids)!=1):raise ValueError('Review and retry one missing upload at a time')
 accepted=[];failures=[]
 # Do not acquire the upload lock: new selections must remain responsive while
 # WordPress is handling a previous image. Each request is saved before returning.
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  for pin_id in dict.fromkeys(ids):
   pin=c.execute('SELECT * FROM pins WHERE id=?',(pin_id,)).fetchone()
   job=c.execute('SELECT * FROM approval_jobs WHERE pin_id=?',(pin_id,)).fetchone()
   if job and job['status'] in ('queued','uploading'):
    accepted.append(pin_id);continue
   try:
    if not pin:raise ValueError('Pin not found')
    pin=dict(pin)
    guard_cleanup_job(pin)
    if pin.get('removed_at') or pin['status'] not in ('draft','failed','missed'):raise ValueError('Choose an unapproved Pin from the library')
    if job and job['status']=='uncertain' and not pin.get('media_url') and not missing_upload_confirmed:raise ValueError('Check the WordPress Media Library. Use the existing image URL, or choose Retry upload & approve if the image is missing.')
    if pin.get('workflow')=='csv':validate_csv_pin(pin,require_media=False,check_rules=not manual)
    else:validate_pin(pin,check_rules=not manual)
    if not pin.get('media_url') and not WP_CREDS.get(pin['site_id']):raise ValueError('Connect WordPress before approving this Pin')
    error='';status='queued';accepted.append(pin_id)
   except ValueError as e:
    error=str(e);status='uncertain' if job and job['status']=='uncertain' else 'failed';failures.append({'id':pin_id,'error':error})
   if pin:
    c.execute('INSERT OR REPLACE INTO approval_jobs(pin_id,status,queued_at,error,snapshot,manual) VALUES(?,?,?,?,?,?)',(pin_id,status,datetime.now(timezone.utc).isoformat(),error,approval_snapshot(dict(pin)),int(manual)))
 APPROVAL_WAKE.set()
 return {'accepted':accepted,'failures':failures,'jobs':approval_jobs()}

def retry_upload_approval(pin_id,upload_not_found):
 if upload_not_found is not True:raise ValueError('Confirm that you checked the WordPress Media Library and did not find this image')
 return queue_approvals([pin_id],missing_upload_confirmed=True)

def cancel_approval(pin_id):
 with db() as c:
  changed=c.execute("UPDATE approval_jobs SET status='cancelled',finished_at=? WHERE pin_id=? AND status='queued'",(datetime.now(timezone.utc).isoformat(),pin_id)).rowcount
 if not changed:raise ValueError('The upload has already started or this approval is no longer queued')
 return {'jobs':approval_jobs()}

def process_next_approval():
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  row=c.execute("SELECT * FROM approval_jobs WHERE status='queued' ORDER BY queued_at,pin_id LIMIT 1").fetchone()
  if not row:return False
  job=dict(row)
  c.execute("UPDATE approval_jobs SET status='uploading',started_at=? WHERE pin_id=?",(datetime.now(timezone.utc).isoformat(),job['pin_id']))
 APPROVAL_CONTEXT.pin_id=job['pin_id'];APPROVAL_CONTEXT.upload_attempted=False;APPROVAL_CONTEXT.upload_rejected=False
 status='approved';error=''
 try:approve_pin(job['pin_id'],expected_snapshot=job['snapshot'],manual=bool(job['manual']))
 except Exception as e:
  pin=one('SELECT * FROM pins WHERE id=?',(job['pin_id'],))
  uncertain=APPROVAL_CONTEXT.upload_attempted and not APPROVAL_CONTEXT.upload_rejected and not pin.get('media_url')
  status='uncertain' if uncertain else 'failed'
  error='The remote service rejected the request (HTTP '+str(e.code)+').' if isinstance(e,HTTPError) else str(e)
  if uncertain:error='Upload result unknown. Check the WordPress Media Library. Use the existing image URL, or choose Retry upload & approve if the image is missing. '+error
 finally:APPROVAL_CONTEXT.pin_id=None
 with db() as c:c.execute('UPDATE approval_jobs SET status=?,error=?,finished_at=? WHERE pin_id=?',(status,error,datetime.now(timezone.utc).isoformat(),job['pin_id']))
 return True

def approval_worker():
 while True:
  APPROVAL_WAKE.clear()
  try:
   while process_next_approval():pass
  except Exception as error:print('Approval queue: '+str(error),flush=True)
  APPROVAL_WAKE.wait(2)

def article_photo_choices(article_id,refresh=False):
 article=one('SELECT * FROM articles WHERE id=?',(article_id,))
 site=one('SELECT * FROM sites WHERE id=?',(article['site_id'],))
 return template_photos.discover(article,site,http,public_media_url,refresh)

def design_templates(site_id):
 one('SELECT id FROM sites WHERE id=?',(site_id,))
 items=[dict(item) for item in template_library.BUILTINS]
 for row in rows('SELECT * FROM design_templates WHERE site_id=? AND archived=0 ORDER BY created_at DESC',(site_id,)):
  recipe=json.loads(row['recipe']);layout=recipe['layout']
  items.append({'id':row['id'],'name':row['name'],'category':row['category'],'description':row['description'],'builtin':False,'settings':recipe,'photo_count':template_library.photo_count(layout),'thumbnail':row['thumbnail'],'aspect_ratio':'9/16' if template_library.reference_spec(layout) else '2/3'})
 return items

def design_template(template_id,site_id):
 item=next((item for item in design_templates(site_id) if item['id']==template_id),None)
 if not item:raise ValueError('Template not found in this website’s library')
 return item

def save_design_template(data):
 pin=one('SELECT * FROM pins WHERE id=?',(data['pin_id'],))
 try:settings=json.loads(pin.get('template_settings') or '{}')
 except ValueError:settings={}
 if not settings.get('layout'):raise ValueError('Apply an editable template to this Pin first. An uploaded flat image has no editable layout.')
 name=str(data.get('name','')).strip();category=str(data.get('category','food' if pin['site_id']=='KUC' else 'travel'))
 description=str(data.get('description','')).strip()
 if not name or len(name)>80 or len(description)>200 or category not in ('food','travel','general'):raise ValueError('Enter a template name of 1–80 characters and a valid category')
 # Deliberately omit the article, source photos, display wording and destination.
 keys=('layout','style','ink','paper','accent','motif','typography','text_position','text_layers')
 recipe={key:settings[key] for key in keys if key in settings}
 template_id='saved-'+uid()
 with LOCK:
  with db() as c:c.execute('INSERT INTO design_templates VALUES(?,?,?,?,?,?,?,?,0)',(template_id,pin['site_id'],name,category,description,json.dumps(recipe),pin['image'],datetime.now(timezone.utc).isoformat()))
 return design_template(template_id,pin['site_id'])

def archive_design_template(data):
 item=design_template(str(data['id']),str(data['site']))
 if item['builtin']:raise ValueError('Starter templates are kept in the library')
 with LOCK:
  with db() as c:c.execute('UPDATE design_templates SET archived=1 WHERE id=? AND site_id=?',(item['id'],data['site']))
 return {'ok':True}

TEMPLATE_THUMBNAILS={}
TEMPLATE_SAMPLES={};TEMPLATE_SAMPLE_LOCK=threading.Lock()
def design_template_thumbnail(template_id,site_id,article_id=''):
 item=design_template(template_id,site_id)
 if not article_id and item.get('thumbnail') and re.fullmatch(r'[0-9a-f]{64}\.jpg',item['thumbnail']) and (ASSETS/item['thumbnail']).is_file():return (ASSETS/item['thumbnail']).read_bytes()
 settings=dict(item['settings'])
 reference=template_library.reference_spec(settings['layout'])
 sample_directory=DATA/'reference-samples'/item['category']
 sample_files=[sample_directory/(name+'.webp') for name in reference.get('sample_photos',())] if reference and item['builtin'] and not article_id else []
 if not all(path.is_file() for path in sample_files):sample_files=[]
 sources=[]
 if article_id:
  article=one('SELECT * FROM articles WHERE id=? AND site_id=?',(article_id,site_id))
  with TEMPLATE_SAMPLE_LOCK:
   if article_id not in TEMPLATE_SAMPLES:
    choices=article_photo_choices(article['id'])['photos'][:3]
    TEMPLATE_SAMPLES[article_id]=[{'file':image_save(http(public_media_url(photo['url'])))} for photo in choices]
   sources=TEMPLATE_SAMPLES[article_id]
 elif not sample_files:
  for pin in rows("SELECT template_settings FROM pins WHERE site_id=? AND template_settings!='' ORDER BY created_at DESC LIMIT 20",(site_id,)):
   try:candidates=json.loads(pin['template_settings']).get('sources',[])
   except ValueError:continue
   for source in candidates:
    filename=source.get('file','')
    if re.fullmatch(r'[0-9a-f]{64}\.jpg',filename) and (ASSETS/filename).is_file() and source not in sources:sources.append(source)
   if len(sources)>=3:break
 key=(template_id,site_id,article_id,tuple(path.stat().st_mtime_ns for path in sample_files),json.dumps(sources[:3],sort_keys=True))
 if key in TEMPLATE_THUMBNAILS:return TEMPLATE_THUMBNAILS[key]
 photos=[]
 try:
  for path in sample_files:
   with Image.open(path) as photo:photos.append(photo.convert('RGB'))
  for source in sources[:3]:
   with Image.open(ASSETS/source['file']) as photo:
    sample=editorial_templates.crop_photo(photo.convert('RGB'),source.get('crop'));sample.thumbnail((1000,1500));photos.append(sample)
  if not photos:
   # A wireframe clearly identifies empty photo slots; no invented article photography.
   placeholder=Image.new('RGB',(800,1000),'#d9e3df');draw=ImageDraw.Draw(placeholder)
   draw.line((0,1000,800,0),fill='#b9cec5',width=12);draw.line((0,0,800,1000),fill='#b9cec5',width=12)
   photos=[placeholder]
  site_url=one('SELECT url FROM sites WHERE id=?',(site_id,))['url']
  if article_id:
   settings['editorial_text']={'headline':article['title'][:100 if settings['layout'] in template_library.LAYOUTS else 40].strip()}
  elif reference and item['builtin']:
   settings['editorial_text']=reference['sample']
   settings['text_runs']=reference.get('sample_styles',{})
   if sample_files:
    settings['focus']=reference.get('sample_focus') or [{'y':0.05} if name=='belfry' else None for name in reference['sample_photos']]
  else:
   settings['editorial_text']={'eyebrow':'Your next story','headline':'Your title here','subhead':item['name'].split(' · ')[0],'caption':''}
  if settings['layout'] in template_library.LAYOUTS:base,layer,geometry=template_library.render_layers(photos,'Your title here',site_url,settings)
  elif settings['layout'] in editorial_templates.LAYOUTS:base,layer,geometry=editorial_templates.render_layers(photos[0],'Your title here',one('SELECT url FROM sites WHERE id=?',(site_id,))['url'],settings['ink'],settings['paper'],settings['layout'],settings['editorial_text'],second=photos[1] if len(photos)>1 else None)
  else:base,layer,geometry=template_layers(photos[0],'Your title here',one('SELECT url FROM sites WHERE id=?',(site_id,))['url'],settings.get('style','custom'),settings['ink'],settings['paper'],settings['layout'],photos[1] if len(photos)>1 else None)
  base.paste(layer,(geometry['position']['x'],geometry['position']['y']),layer)
  base.thumbnail((270,480) if reference else (240,360))
  output=io.BytesIO();base.save(output,'JPEG',quality=84);raw=output.getvalue()
  if len(TEMPLATE_THUMBNAILS)>100:TEMPLATE_THUMBNAILS.clear()
  TEMPLATE_THUMBNAILS[key]=raw
  return raw
 finally:
  for photo in photos:photo.close()

TEMPLATE_SOURCE_CACHE={}


def template_preview_data(image, kind):
 output=io.BytesIO()
 if kind=='JPEG':
  image=image.copy();image.thumbnail((820,1458),Image.Resampling.LANCZOS)
  image.save(output,kind,quality=87)
 else:
  image.save(output,kind)
 return 'data:image/'+kind.lower()+';base64,'+base64.b64encode(output.getvalue()).decode('ascii')


def apply_template(data,preview=False):
 with LOCK:
  pin=one('SELECT * FROM pins WHERE id=?',(data['id'],));editable_pin(pin);protect_hosted_image_change(pin)
  try:previous=json.loads(pin.get('template_settings') or '{}')
  except ValueError:previous={}
  interactive=preview and data.get('interactive') is True
  if data.get('template_id') and (data['template_id']!=previous.get('template_id') or data.get('reset_template')):
   item=design_template(str(data['template_id']),pin['site_id'])
   data={'text_position':None,**item['settings'],'text_layers':item['settings'].get('text_layers',{}),**data}
  style=data.get('style',previous.get('style','forest'))
  if style not in (*TEMPLATE_PALETTES,'custom'):raise ValueError('Choose a template color preset')
  default=TEMPLATE_PALETTES.get(style,TEMPLATE_PALETTES['forest'])
  ink=data.get('ink',previous.get('ink',default[0]) if style==previous.get('style') else default[0])
  paper=data.get('paper',previous.get('paper',default[1]) if style==previous.get('style') else default[1])
  if not all(isinstance(color,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',color) for color in (ink,paper)):
   raise ValueError('Choose valid text and background colors')
  text_position=data.get('text_position',previous.get('text_position') if data.get('layout',previous.get('layout','classic'))==previous.get('layout','classic') else None)
  if text_position is not None and (not isinstance(text_position,dict) or not all(type(text_position.get(key)) in (int,float) and math.isfinite(text_position[key]) for key in ('x','y'))):
   raise ValueError('Choose valid horizontal and vertical text positions')
  title=str(data.get('title',pin['title'])) if preview else pin['title']
  if preview:public_url(str(data.get('link',pin['link'])))
  if not title.strip() or len(title)>100:raise ValueError('Enter a title of 1–100 characters')
  layout=data.get('layout',previous.get('layout','classic'))
  if layout not in ('classic','split',*editorial_templates.LAYOUTS,*template_library.LAYOUTS):raise ValueError('Choose a template layout')
  library=layout in template_library.LAYOUTS
  reference=template_library.reference_spec(layout)
  layered=bool(reference or interactive or 'text_runs' in data or 'text_layers' in data or previous.get('layered_text'))
  schema=template_library.text_schema(layout)
  copy=data.get('editorial_text',previous.get('editorial_text'))
  if layered or library:
   editorial_text=template_library.validate_text(copy,title,schema)
  elif layout in editorial_templates.LAYOUTS:
   editorial_text=editorial_templates.validate_text(copy,title)
  else:editorial_text=None
  site_url=one('SELECT url FROM sites WHERE id=?',(pin['site_id'],))['url']
  options={key:data.get(key,previous.get(key,default)) for key,default in [('accent',ink),('motif','rules'),('typography',{})]}
  if not isinstance(options['accent'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',options['accent']):raise ValueError('Choose a valid accent color')
  if library:options['typography'],options['motif']=template_library.validate_options(options)
  if layered:
   same_layout=layout==previous.get('layout')
   options['text_layers']=template_library.reference_render.validate_text_layers(
    data.get('text_layers',previous.get('text_layers',{}) if same_layout else {}),
    [entry['id'] for entry in schema])
   artwork_text={**editorial_text}
   if any(entry['id']=='site_name' for entry in schema):
    artwork_text['site_name']=template_library.reference_render.website_brand(site_url)
   old_copy=previous.get('editorial_text') or {}
   previous_runs={role:spans for role,spans in previous.get('text_runs',{}).items()
                  if same_layout and role in artwork_text and old_copy.get(role)==artwork_text[role]}
   if same_layout and 'site_name' in artwork_text and previous.get('site_brand')==artwork_text['site_name']:
    if 'site_name' in previous.get('text_runs',{}):previous_runs['site_name']=previous['text_runs']['site_name']
   options['text_runs']=template_library.reference_render.rich_text.validate_styles(
    data.get('text_runs',previous_runs),artwork_text,template_library.reference_render.FONTS)
   options['layered_text']=True
   options['site_brand']=artwork_text.get('site_name','')
  focus=data.get('photo_focus',{})
  if not isinstance(focus,dict):raise ValueError('Choose valid photo focus settings')
  focus={url:template_library.validate_focus(value) for url,value in focus.items()}
  slot_focus=data.get('photo_slot_focus',[])
  if not isinstance(slot_focus,list) or len(slot_focus)>3:raise ValueError('Choose valid photo slot settings')
  slot_focus=[None if value is None else template_library.validate_focus(value) for value in slot_focus]
  photo_crops=data.get('photo_crops',{})
  if not isinstance(photo_crops,dict):raise ValueError('Choose valid photo crops')
  photo_crops={url:editorial_templates.validate_crop(crop) for url,crop in photo_crops.items()}
  old_sources=previous.get('sources',[])
  selected=data.get('photos')
  if selected is None:selected=[photo['url'] for photo in old_sources]
  max_photos=3 if library else 2
  if not isinstance(selected,list) or len(selected)>max_photos or any(not isinstance(url,str) for url in selected):
   raise ValueError('Choose up to '+str(max_photos)+' article photos')
  choices=None
  if not selected:
   choices=article_photo_choices(pin['article_id'])['photos']
   if not choices:raise ValueError('No article photos found. Refresh photos or choose another article.')
   selected=[choices[0]['url']]
  sources=[]
  count=template_library.photo_count(layout)
  old_by_url={photo.get('url'):photo for photo in old_sources}
  for index,url in enumerate(selected[:count]):
   cached=old_sources[index] if index<len(old_sources) and old_sources[index].get('url')==url else old_by_url.get(url)
   crop_focus=slot_focus[index] if index<len(slot_focus) and slot_focus[index] is not None else focus.get(url)
   if cached and re.fullmatch(r'[0-9a-f]{64}\.jpg',cached.get('file','')) and (ASSETS/cached['file']).is_file():
    chosen=dict(cached)
   else:
    if choices is None:choices=article_photo_choices(pin['article_id'])['photos']
    photo=next((photo for photo in choices if photo['url']==url),None)
    if not photo:raise ValueError('Choose a photo from this Pin’s article. Refresh photos to reload its choices.')
    cache_key=(pin['article_id'],url);filename=TEMPLATE_SOURCE_CACHE.get(cache_key)
    if not filename or not (ASSETS/filename).is_file():
     filename=image_save(http(public_media_url(url)))
     if len(TEMPLATE_SOURCE_CACHE)>=120:TEMPLATE_SOURCE_CACHE.pop(next(iter(TEMPLATE_SOURCE_CACHE)))
     TEMPLATE_SOURCE_CACHE[cache_key]=filename
    chosen={'url':url,'file':filename,'alt':photo['alt']}
   if url in photo_crops:chosen['crop']=photo_crops[url]
   if crop_focus is not None:chosen['focus']=crop_focus
   sources.append(chosen)
  def source_photo(source):
   with Image.open(ASSETS/source['file']) as image:return editorial_templates.crop_photo(image.convert('RGB'),editorial_templates.validate_crop(source.get('crop')))
  source_images=[source_photo(source) for source in sources]
  first=source_images[0];second=source_images[1] if len(source_images)>1 else None
  render_options={'layout':layout,'ink':ink,'paper':paper,'editorial_text':editorial_text,
                  'focus':[source.get('focus') for source in sources],'interactive':interactive,**options}
  render_url='' if layered and not reference else site_url
  try:
   if library:
    base,layer,geometry=template_library.render_layers(source_images,title,render_url,render_options,text_position)
   elif layout in editorial_templates.LAYOUTS:
    base,layer,geometry=editorial_templates.render_layers(first,title,render_url,ink,paper,layout,editorial_text,text_position,second=second)
   else:
    base,layer,geometry=template_layers(first,title,render_url,style,ink,paper,layout,second,text_position)
   if layered and not reference:
    base,layer,geometry=template_library.editable_legacy_layers(base,geometry,layout,editorial_text,render_options,site_url)
  finally:
   for image in source_images:image.close()
  edit_layers=geometry.pop('edit_layers',[])
  if interactive:
   result={'base_data':template_preview_data(base,'JPEG'),**geometry}
   if layered:
    for entry in edit_layers:
     entry['image']=template_preview_data(entry.pop('artwork'),'PNG')
    result['layers']=edit_layers
   else:
    result['text_data']=template_preview_data(layer,'PNG')
   return result
  if preview:return {'base_image':image_save(_jpeg_bytes(base)),'text_image':save_png(layer),**geometry}
  base.paste(layer,(geometry['position']['x'],geometry['position']['y']),layer);name=image_save(_jpeg_bytes(base))
  settings=json.dumps({'style':style,'ink':ink.lower(),'paper':paper.lower(),'layout':layout,'sources':sources,'text_position':geometry.get('group_position',geometry['position']),'editorial_text':editorial_text,'photo_coverage':geometry.get('photo_coverage'),'template_id':data.get('template_id',previous.get('template_id','')),**options})
  attach_local_image(pin,(ASSETS/name).read_bytes(),settings);pin['error']=''
  with db() as c:
   fields=['image','image_webp','media_url','status','error','template_settings','manual_approved_at']
   c.execute('UPDATE pins SET '+','.join(key+'=?' for key in fields)+' WHERE id=?',[pin[key] for key in fields]+[pin['id']])
  return one('SELECT * FROM pins WHERE id=?',(pin['id'],))

def remove_wordpress_image(pin_id):
 with LOCK:
  pin=one('SELECT * FROM pins WHERE id=?',(pin_id,));editable_pin(pin)
  cached=rows('SELECT * FROM hosted_images WHERE site_id=? AND media_url=?',(pin['site_id'],pin['media_url']))
  if not pin['media_url'] or not cached or not str(cached[0]['wp_media_id']).isdigit():raise ValueError('Only images uploaded by Pin Studio can be removed here')
  if rows("SELECT p.id FROM pins p JOIN approval_jobs j ON j.pin_id=p.id WHERE p.site_id=? AND p.media_url=? AND j.status IN ('queued','uploading')",(pin['site_id'],pin['media_url'])):
   raise ValueError('This image is used by a Pin queued for approval. Cancel its approval or wait for it to finish before removing the upload.')
  if rows("SELECT id FROM pins WHERE site_id=? AND media_url=? AND status IN ('published','publishing','exported','uploaded','scheduled','uncertain')",(pin['site_id'],pin['media_url'])):
   raise ValueError('This image is used by an exported or published Pin. Keep it online for Pinterest.')
  result=wp_request(pin['site_id'],'media/'+cached[0]['wp_media_id']+'?force=true',method='DELETE')
  if not result.get('deleted'):raise ValueError('WordPress did not confirm removal. The public image URL has been kept.')
  with db() as c:
   c.execute("UPDATE pins SET media_url='',status='draft',manual_approved_at='',error='' WHERE site_id=? AND media_url=?",(pin['site_id'],pin['media_url']))
   c.execute('DELETE FROM hosted_images WHERE site_id=? AND media_url=?',(pin['site_id'],pin['media_url']))
  return one('SELECT * FROM pins WHERE id=?',(pin_id,))


def init_media_cleanup(c):
 c.execute("CREATE TABLE IF NOT EXISTS media_cleanup_jobs(id TEXT PRIMARY KEY,site_id TEXT NOT NULL,wp_media_id TEXT NOT NULL,media_url TEXT NOT NULL,title TEXT NOT NULL,pin_ids TEXT NOT NULL,status TEXT NOT NULL,queued_at TEXT NOT NULL,started_at TEXT DEFAULT '',finished_at TEXT DEFAULT '',error TEXT DEFAULT '',UNIQUE(site_id,wp_media_id))")
 c.execute("UPDATE media_cleanup_jobs SET status='failed',finished_at=?,error='App stopped during cleanup. Review and retry; WordPress will be checked before another deletion.' WHERE status IN ('checking','deleting')",(datetime.now(timezone.utc).isoformat(),))

def media_cleanup_jobs():
 result=rows('SELECT * FROM media_cleanup_jobs ORDER BY queued_at DESC,id')
 for job in result:job['pin_ids']=json.loads(job['pin_ids'])
 return result

def guard_cleanup_job(pin):
 if rows("SELECT id FROM media_cleanup_jobs WHERE site_id=? AND status IN ('queued','checking','deleting') AND (media_url=? OR pin_ids LIKE ?)",(pin['site_id'],pin.get('media_url',''),'%'+'"'+pin['id']+'"'+'%')):
  raise ValueError('This image is queued for WordPress cleanup. Cancel its waiting cleanup or wait for it to finish before changing this Pin.')

def media_cleanup_candidates(site_id):
 one('SELECT id FROM sites WHERE id=?',(site_id,))
 groups={}
 for image in rows("SELECT * FROM hosted_images WHERE site_id=? AND wp_media_id!=''",(site_id,)):
  if str(image['wp_media_id']).isdigit():groups.setdefault(str(image['wp_media_id']),[]).append(image)
 pins=rows('SELECT * FROM pins WHERE site_id=?',(site_id,))
 batches={b['id']:b for b in rows('SELECT * FROM export_batches WHERE site_id=?',(site_id,))}
 confirmed_batches={b['batch_id'] for b in rows("SELECT batch_id FROM batch_progress WHERE published_confirmed_at!=''")}
 approvals={j['pin_id'] for j in approval_jobs() if j['status'] in ('queued','uploading')}
 running={j['wp_media_id'] for j in media_cleanup_jobs() if j['site_id']==site_id and j['status'] in ('queued','checking','deleting') and j['id']!=getattr(CLEANUP_CONTEXT,'job_id',None)}
 now=datetime.now(timezone.utc);candidates=[];blocked=0
 for media_id,images in groups.items():
  urls={i['media_url'] for i in images};names={i['image'] for i in images}
  refs=[p for p in pins if p.get('media_url') in urls or p.get('image_webp') in names or p.get('image') in names]
  allowed=bool(refs) and len(urls)==1;requires_confirmation=False
  for pin in refs:
   try:past=bool(pin['scheduled_at']) and parse_date(pin['scheduled_at'])<now
   except (ValueError,TypeError):past=False
   batch=batches.get(pin.get('exported_batch'))
   uploaded=pin['status']=='uploaded' and pin.get('workflow')=='csv' and batch and batch['status']=='uploaded' and pin['id'] in json.loads(batch['pin_ids'])
   if not past or pin['id'] in approvals or not (pin['status']=='published' or uploaded):allowed=False
   requires_confirmation=requires_confirmation or bool(uploaded and batch['id'] not in confirmed_batches)
   # The local original must exist before its remote copy can be removed.
   if not pin.get('image') or not (ASSETS/pin['image']).is_file():allowed=False
  if not allowed:blocked+=1;continue
  if media_id in running:continue
  candidates.append({'media_id':media_id,'media_url':next(iter(urls)),'pin_ids':[p['id'] for p in refs],'title':refs[0]['title'],'image':refs[0]['image'],'pin_count':len(refs),'last_publish_at':max(refs,key=lambda p:parse_date(p['scheduled_at']))['scheduled_at'],'requires_confirmation':requires_confirmation})
 return candidates,blocked

def media_cleanup_preview(site_id):
 candidates,blocked=media_cleanup_candidates(site_id)
 return {'candidates':candidates,'blocked_count':blocked,'jobs':[j for j in media_cleanup_jobs() if j['site_id']==site_id],'connected':bool(WP_CREDS.get(site_id))}

def queue_media_cleanup(data):
 site_id=data.get('site','');one('SELECT id FROM sites WHERE id=?',(site_id,))
 ids=data.get('ids')
 if not isinstance(ids,list) or not ids or len(ids)>200 or any(not isinstance(i,str) for i in ids):raise ValueError('Select between 1 and 200 uploaded images')
 if data.get('confirm_delete') is not True:raise ValueError('Review the images and confirm permanent WordPress deletion')
 if not WP_CREDS.get(site_id):raise ValueError('Connect WordPress before cleaning up its uploads')
 with LOCK:
  available={c['media_id']:c for c in media_cleanup_candidates(site_id)[0]}
  selected=[]
  for media_id in dict.fromkeys(ids):
   if media_id not in available:raise ValueError('This image is no longer available for cleanup. Refresh the list; it may still be needed by another Pin.')
   item=available[media_id]
   if item['requires_confirmation'] and data.get('published_confirmed') is not True:raise ValueError('Confirm that the selected CSV Pins have published on Pinterest')
   selected.append(item)
  with db() as c:
   for item in selected:
    c.execute('INSERT OR REPLACE INTO media_cleanup_jobs(id,site_id,wp_media_id,media_url,title,pin_ids,status,queued_at) VALUES(?,?,?,?,?,?,?,?)',(uid(),site_id,item['media_id'],item['media_url'],item['title'],json.dumps(item['pin_ids']),'queued',datetime.now(timezone.utc).isoformat()))
 CLEANUP_WAKE.set()
 return {'queued':len(selected),'jobs':media_cleanup_jobs()}

def cancel_media_cleanup(job_id):
 with db() as c:
  changed=c.execute("UPDATE media_cleanup_jobs SET status='cancelled',finished_at=? WHERE id=? AND status='queued'",(datetime.now(timezone.utc).isoformat(),job_id)).rowcount
 if not changed:raise ValueError('This cleanup has already started or is no longer queued')
 return {'jobs':media_cleanup_jobs()}

def cleanup_item_for_job(job):
 # Include the current job when rechecking eligibility inside the worker.
 items,_=media_cleanup_candidates(job['site_id'])
 item=next((x for x in items if x['media_id']==job['wp_media_id']),None)
 if not item:raise ValueError('Image cleanup was stopped because its Pins, schedules or uploads changed. Refresh the list and review it again.')
 if item['media_url']!=job['media_url'] or set(item['pin_ids'])!=set(json.loads(job['pin_ids'])):raise ValueError('The image references changed after cleanup was queued. Review it again.')
 return item

def process_next_media_cleanup():
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  row=c.execute("SELECT * FROM media_cleanup_jobs WHERE status='queued' ORDER BY queued_at,id LIMIT 1").fetchone()
  if not row:return False
  job=dict(row)
  c.execute("UPDATE media_cleanup_jobs SET status='checking',started_at=? WHERE id=?",(datetime.now(timezone.utc).isoformat(),job['id']))
 try:
  with LOCK:
   CLEANUP_CONTEXT.job_id=job['id']
   cleanup_item_for_job(job)
   missing=False
   try:media=wp_request(job['site_id'],'media/'+job['wp_media_id']+'?context=edit&_fields=id,source_url,post')
   except HTTPError as error:
    if error.code!=404:raise
    # Only WordPress's explicit missing-attachment result confirms removal.
    # https://developer.wordpress.org/reference/classes/wp_rest_posts_controller/get_post/
    try:missing=json.loads(error.read(4000)).get('code')=='rest_post_invalid_id'
    except Exception:missing=False
    if not missing:raise
   if not missing:
    if str(media.get('id'))!=job['wp_media_id'] or media.get('source_url')!=job['media_url']:raise ValueError('WordPress returned a different image. Nothing was deleted.')
    if not unquote(urlparse(media['source_url']).path).rsplit('/',1)[-1].startswith('pin-studio-'):raise ValueError('This WordPress file is not a Pin Studio upload. Nothing was deleted.')
    if media.get('post'):raise ValueError('This image is attached to a WordPress post. Nothing was deleted.')
    cleanup_item_for_job(job)
    with db() as c:c.execute("UPDATE media_cleanup_jobs SET status='deleting' WHERE id=?",(job['id'],))
    result=wp_request(job['site_id'],'media/'+job['wp_media_id']+'?force=true',method='DELETE')
    if result.get('deleted') is not True:raise ValueError('WordPress did not confirm deletion. Local records were kept; review and retry.')
   now=datetime.now(timezone.utc).isoformat()
   with db() as c:
    c.execute("UPDATE pins SET media_url='',wp_cleaned_at=? WHERE site_id=? AND media_url=?",(now,job['site_id'],job['media_url']))
    for pin_id in json.loads(job['pin_ids']):c.execute('UPDATE pins SET wp_cleaned_at=? WHERE id=? AND site_id=?',(now,pin_id,job['site_id']))
    c.execute('DELETE FROM hosted_images WHERE site_id=? AND (wp_media_id=? OR media_url=?)',(job['site_id'],job['wp_media_id'],job['media_url']))
    c.execute("UPDATE media_cleanup_jobs SET status='deleted',finished_at=?,error='' WHERE id=?",(now,job['id']))
 except Exception as error:
  message='WordPress rejected the request (HTTP '+str(error.code)+').' if isinstance(error,HTTPError) else str(error)
  with db() as c:c.execute("UPDATE media_cleanup_jobs SET status='failed',finished_at=?,error=? WHERE id=?",(datetime.now(timezone.utc).isoformat(),message,job['id']))
 finally:CLEANUP_CONTEXT.job_id=None
 return True

CLEANUP_CONTEXT=threading.local()
def media_cleanup_worker():
 while True:
  CLEANUP_WAKE.clear()
  try:
   while process_next_media_cleanup():pass
  except Exception as error:print('WordPress cleanup: '+str(error),flush=True)
  CLEANUP_WAKE.wait(2)

def init_auto_reschedule(c):
 c.execute("CREATE TABLE IF NOT EXISTS reschedule_events(id TEXT PRIMARY KEY,pin_id TEXT NOT NULL,site_id TEXT NOT NULL,from_at TEXT NOT NULL,to_at TEXT NOT NULL,changed_at TEXT NOT NULL,outcome TEXT NOT NULL,reason TEXT NOT NULL DEFAULT '')")
 c.execute('CREATE INDEX IF NOT EXISTS reschedule_pin_history ON reschedule_events(pin_id,changed_at)')

def auto_reschedule_state():
 enabled={site['id']:bool(rows("SELECT value FROM settings WHERE key=? AND value='true'",('auto-reschedule:'+site['id'],))) for site in rows('SELECT id FROM sites')}
 return {'enabled':enabled,'recent':rows("SELECT * FROM reschedule_events WHERE outcome='moved' ORDER BY changed_at DESC,rowid DESC LIMIT 20")}

def reschedule_annotations(pins):
 latest={}
 for event in rows('SELECT * FROM reschedule_events ORDER BY changed_at,rowid'):latest[event['pin_id']]=event
 for pin in pins:
  event=latest.get(pin['id'])
  pin['rescheduled_from']='';pin['rescheduled_at']='';pin['auto_reschedule_blocked']=''
  if event and event['outcome']=='moved' and event['to_at']==pin['scheduled_at']:
   pin['rescheduled_from']=event['from_at'];pin['rescheduled_at']=event['changed_at']
  elif event and event['outcome']=='blocked' and event['from_at']==pin['scheduled_at']:pin['auto_reschedule_blocked']=event['reason']
 return pins

def reschedule_plan(site_id=None,now=None):
 if site_id:one('SELECT id FROM sites WHERE id=?',(site_id,))
 pins=rows('SELECT * FROM pins');protected={j['pin_id'] for j in approval_jobs() if j['status'] in ('queued','uploading')}
 # Unknown upload outcomes also require a human review before dates can move.
 protected.update(j['pin_id'] for j in approval_jobs() if j['status']=='uncertain')
 for job in media_cleanup_jobs():
  if job['status'] in ('queued','checking','deleting'):protected.update(job['pin_ids'])
 return auto_reschedule.plan(pins,now or datetime.now(timezone.utc),canonical_pin_url,pin_rule_error,protected,sites={site_id} if site_id else None)

def reschedule_overdue(site_id=None,now=None,require_enabled=True):
 with LOCK:
  enabled=auto_reschedule_state()['enabled']
  sites=[site_id] if site_id else list(enabled)
  sites=[site for site in sites if not require_enabled or enabled.get(site)]
  result={'moves':[],'blocked':[]}
  for site in sites:
   planned=reschedule_plan(site,now);result['moves'].extend(planned['moves']);result['blocked'].extend(planned['blocked'])
  changed=(now or datetime.now(timezone.utc)).isoformat()
  with db() as c:
   for move in result['moves']:
    p=one('SELECT * FROM pins WHERE id=?',(move['id'],))
    error='' if p['status']=='missed' or p.get('error','').startswith(('Time passed','Choose a future publish')) else p['error']
    c.execute('UPDATE pins SET scheduled_at=?,schedule_timezone=?,status=?,error=? WHERE id=?',(move['to_at'],SCHEDULE_ZONE,move['status'],error,move['id']))
    c.execute("INSERT INTO reschedule_events VALUES(?,?,?,?,?,?,?,?)",(uid(),move['id'],move['site_id'],move['from_at'],move['to_at'],changed,'moved',''))
    c.execute("UPDATE approval_jobs SET status='cancelled',error='' WHERE pin_id=? AND status='failed' AND error IN ('Choose a future publish date and time','Choose a future publish time')",(move['id'],))
   for item in result['blocked']:
    latest=c.execute('SELECT from_at,outcome,reason FROM reschedule_events WHERE pin_id=? ORDER BY changed_at DESC,rowid DESC LIMIT 1',(item['id'],)).fetchone()
    if not latest or tuple(latest)!=(item['from_at'],'blocked',item['reason']):c.execute('INSERT INTO reschedule_events VALUES(?,?,?,?,?,?,?,?)',(uid(),item['id'],item['site_id'],item['from_at'],'',changed,'blocked',item['reason']))
  return result

def set_auto_reschedule(data):
 site=one('SELECT id FROM sites WHERE id=?',(data.get('site',''),))['id']
 if type(data.get('enabled')) is not bool:raise ValueError('Choose whether automatic rescheduling is enabled')
 with db() as c:c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('auto-reschedule:'+site,'true' if data['enabled'] else 'false'))
 result=reschedule_overdue(site) if data['enabled'] else {'moves':[],'blocked':[]}
 AUTO_RESCHEDULE_WAKE.set()
 return {**result,'settings':auto_reschedule_state()}

def auto_reschedule_worker():
 while True:
  AUTO_RESCHEDULE_WAKE.clear()
  try:reschedule_overdue()
  except Exception as error:print('Automatic rescheduling: '+str(error),flush=True)
  AUTO_RESCHEDULE_WAKE.wait(60)

def preserve_automatic_date(pin,data):
 # An editor opened before the automatic move must not undo the new date when
 # the user saves unrelated text. An explicitly changed date still wins.
 if 'schedule_expected' not in data or data['schedule_expected']==pin['scheduled_at']:return False
 expected=data['schedule_expected']
 try:unchanged=data.get('scheduled_local')==parse_date(expected).astimezone(ZoneInfo(SCHEDULE_ZONE)).strftime('%Y-%m-%dT%H:%M')
 except (ValueError,TypeError):return False
 return unchanged and bool(rows("SELECT id FROM reschedule_events WHERE pin_id=? AND outcome='moved' AND to_at=?",(pin['id'],pin['scheduled_at'])))

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def send(self,data,kind='application/json',code=200,filename=None,headers=None):
  if kind=='application/json':data=json.dumps(data).encode()
  elif isinstance(data,str):data=data.encode()
  self.send_response(code)
  if filename:self.send_header('Content-Disposition','attachment; filename="'+filename+'"')
  for key,value in (headers or {}).items():self.send_header(key,value)
  self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer');self.end_headers();self.wfile.write(data)
 def guard(self):
  if self.headers.get('Host') not in (f'localhost:{PORT}',f'127.0.0.1:{PORT}'):raise ValueError('Invalid host')
 def do_GET(self):
  try:
   self.guard();p=urlparse(self.path);query=parse_qs(p.query)
   if p.path=='/api/wp-auth-callback':
    finish_wordpress_authorization(query)
    # Strip credentials from the browser address before displaying any result.
    self.send_response(303);self.send_header('Location','/wordpress-connected');self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Length','0');self.end_headers();return
   if p.path=='/api/wp-auth-status':self.send(wordpress_authorization_status(query.get('state',[''])[0]));return
   if p.path=='/wordpress-connected':
    self.send('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Return to Pin Studio</title><body style="font:18px system-ui;max-width:560px;margin:12vh auto;padding:24px;color:#23483c"><h1>Return to Pin Studio</h1><p>Your connection result is ready in the Pin Studio tab. You can close this window.</p><p><a href="'+BASE+'">Open Pin Studio</a></p><p>Connecting does not upload any images.</p></body></html>','text/html; charset=utf-8');return
   if p.path=='/api/state':
    self.send({'csrf':CSRF,'app_version':APP_VERSION,'native_browser_links':sys.platform=='darwin','template_text_roles':{layout:template_library.text_schema(layout) for layout in ('classic','split',*editorial_templates.LAYOUTS,*template_library.LAYOUTS)},'reference_layouts':[{"value":item['settings']['layout'],"label":item['name'],"slots":item['photo_count']} for item in template_library.BUILTINS],'schedule_timezone':SCHEDULE_ZONE,'csv_timezone':CSV_ZONE,'publish_window':{'start':'18:00','end':'05:00','crosses_midnight':True,'timezone':str(auto_reschedule.WINDOW_ZONE),'label':'Central European time (CET/CEST)'},'sites':rows('SELECT * FROM sites'),'articles':article_state(),'pins':pin_state(),'approval_jobs':approval_jobs(),'cleanup_jobs':media_cleanup_jobs(),'auto_reschedule':auto_reschedule_state(),'removed_pins':rows("SELECT * FROM pins WHERE removed_at!='' ORDER BY removed_at DESC"),'seasons':rows('SELECT * FROM seasons ORDER BY name'),'batches':batch_state(),'wp_connected':{x['id']:bool(WP_CREDS.get(x['id'])) for x in rows('SELECT id FROM sites')},'wp_remembered':remembered_wordpress(),'wp_keychain_available':sys.platform=='darwin','wp_connection_errors':WP_CONNECTION_ERRORS,'connected':{s['id']:bool(token(s['id'])) for s in rows('SELECT id FROM sites')},'publishing':bool(rows("SELECT * FROM settings WHERE key='publishing' AND value='true'"))});return
   if p.path=='/api/templates':self.send({'templates':design_templates(query.get('site',[''])[0])});return
   if p.path=='/api/template-thumbnail':self.send(design_template_thumbnail(query.get('id',[''])[0],query.get('site',[''])[0],query.get('article',[''])[0]),'image/jpeg');return
   if p.path=='/api/reschedule-preview':self.send(reschedule_plan(query.get('site',[''])[0]));return
   if p.path=='/api/wp-cleanup':self.send(media_cleanup_preview(query.get('site',[''])[0]));return
   if p.path=='/api/batch-csv':
    batch,content=batch_csv(query.get('id',[''])[0]);receipt=download_receipt(batch['id']);self.send(content,'text/csv; charset=utf-8',filename='pinterest-'+batch['id'][:12]+'-CET-CEST.csv',headers={'X-Download-Receipt':receipt});return
   if p.path=='/api/article-photos':self.send(article_photo_choices(query.get('article',[''])[0],query.get('refresh',[''])[0]=='1'));return
   if p.path=='/api/boards':self.send(boards(query['site'][0]));return
   if p.path=='/api/export':
    b=io.StringIO();w=csv.writer(b);w.writerow(['Title','Description','URL','Alt text','Board','Scheduled UTC','Status','Image'])
    for r in rows('SELECT * FROM pins'):w.writerow([r[k] for k in ['title','description','link','alt_text','board_id','scheduled_at','status','image']])
    self.send(b.getvalue(),'text/csv');return
   if p.path.startswith('/images/'):
    f=ASSETS/Path(p.path).name
    if f.is_file():self.send(f.read_bytes(),{'.webp':'image/webp','.png':'image/png'}.get(f.suffix,'image/jpeg'));return
   assets={'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),'/pin_import.js':('pin_import.js','text/javascript'),'/library.js':('library.js','text/javascript'),'/studio_editor.js':('studio_editor.js','text/javascript'),'/inline_text.js':('inline_text.js','text/javascript'),'/style.css':('style.css','text/css')}
   if p.path in assets:
    f,kind=assets[p.path];content=(ROOT/'static'/f).read_bytes()
    if f=='index.html':
     document=content.decode('utf-8').replace('</head>','<meta name="pin-studio-version" content="'+APP_VERSION+'"></head>')
     # Give each changed asset a new URL, including when a browser restores an
     # earlier tab or retains an asset from before no-store headers were added.
     for asset in ('style.css','app.js','pin_import.js','library.js','studio_editor.js','inline_text.js'):
      version=hashlib.sha256((ROOT/'static'/asset).read_bytes()).hexdigest()[:12]
      document=document.replace('/'+asset+'"','/'+asset+'?v='+version+'"')
     content=document.encode('utf-8')
    self.send(content,kind);return
   self.send({'error':'Not found'},code=404)
  except Exception as e:self.send({'error':str(e)},code=400)
 def do_POST(self):
  try:
   self.guard()
   if self.headers.get('X-CSRF-Token')!=CSRF:raise ValueError('Refresh the app and try again')
   n=int(self.headers.get('Content-Length','0'))
   if n>22_000_000:raise ValueError('Upload is too large')
   a=json.loads(self.rfile.read(n));path=urlparse(self.path).path
   if path=='/api/site':
    result=add_site(a.get('name',''),a.get('url',''))
   elif path=='/api/import':result=import_url(a['site'],a['url'])
   elif path=='/api/import-wp-new':result=import_new_wordpress(a['site'],max(1,int(a.get('page',1))),a.get('include_ids'))
   elif path=='/api/import-wp-page':result=import_wp(a['site'],max(1,int(a.get('page',1))),with_progress=True)
   elif path=='/api/import-wp':result=import_wp(a['site'],max(1,int(a.get('page',1))))
   elif path=='/api/create':result=create_pin(one('SELECT * FROM articles WHERE id=?',(a['article'],)),workflow='csv')
   elif path=='/api/import-pin-image':result=import_pin_image(a)
   elif path=='/api/analyze-pin-image':result=analyze_pin_image(a)
   elif path=='/api/remove':result=remove_pin(a['id'])
   elif path=='/api/restore':result=restore_pin(a['id'])
   elif path=='/api/article-policy':result=save_article_policy(a)
   elif path=='/api/season':result=save_season(a)
   elif path=='/api/batch':result=create_csv_batch(a['site'],a.get('ids',[]))
   elif path=='/api/batch-status':result=change_batch_status(a)
   elif path=='/api/batch-downloaded':result=confirm_batch_download(a)
   elif path=='/api/batch-published':result=confirm_batch_publication(a)
   elif path=='/api/open-pinterest-upload':result=open_pinterest_upload()
   elif path=='/api/wp-connect':result=connect_wordpress(a)
   elif path=='/api/wp-auth-start':result=start_wordpress_authorization(a)
   elif path=='/api/wp-auth-cancel':result=cancel_wordpress_authorization(a.get('state',''))
   elif path=='/api/wp-disconnect':result=disconnect_wordpress(a['site'])
   elif path=='/api/template-preview':result=apply_template(a,preview=True)
   elif path=='/api/template':result=apply_template(a)
   elif path=='/api/template-save':result=save_design_template(a)
   elif path=='/api/template-archive':result=archive_design_template(a)
   elif path=='/api/approval-queue':result=queue_approvals(a.get('ids'))
   elif path=='/api/approval-retry':result=retry_upload_approval(a['id'],a.get('upload_not_found'))
   elif path=='/api/approval-cancel':result=cancel_approval(a['id'])
   elif path=='/api/approve':result=approve_pin(a['id'],manual=True)
   elif path=='/api/wp-upload':result=upload_wordpress_image(a['id'])
   elif path=='/api/wp-cleanup':result=queue_media_cleanup(a)
   elif path=='/api/wp-cleanup-cancel':result=cancel_media_cleanup(a['id'])
   elif path=='/api/wp-remove-image':result=remove_wordpress_image(a['id'])
   elif path=='/api/use-media':result=use_public_image(a['id'],a['url'])
   elif path=='/api/connect':
    one('SELECT * FROM sites WHERE id=?',(a['site'],));TOKENS[a['site']]=a['token'].strip()
    try:result=boards(a['site'])
    except:TOKENS.pop(a['site'],None);raise ValueError('Pinterest could not validate this token. Check its permissions and access tier.')
   elif path=='/api/disconnect':TOKENS.pop(a['site'],None);result={'ok':True}
   elif path=='/api/auto-reschedule':result=set_auto_reschedule(a)
   elif path=='/api/reschedule-now':result=reschedule_overdue(a.get('site'))
   elif path=='/api/publishing':
    with db() as c:c.execute("INSERT OR REPLACE INTO settings VALUES('publishing',?)",('true' if a['enabled'] else 'false',))
    result={'ok':True}
   elif path in ['/api/save','/api/image','/api/draft','/api/csv-mode']:
    p=one('SELECT * FROM pins WHERE id=?',(a['id'],))
    guard_approval_job(p);guard_cleanup_job(p)
    if p.get('removed_at'):raise ValueError('Restore this Pin from Removed before editing it')
    if p['status'] in ['published','publishing','exported','uploaded']:raise ValueError('This pin is locked. Discard its unuploaded CSV batch before editing, or manage an uploaded Pin in Pinterest.')
    if path=='/api/save':
     for k in ['title','description','alt_text','link','board_id','board_name','keywords','schedule_timezone','scheduled_at']:p[k]=str(a.get(k,p[k]))
     p['schedule_timezone']=SCHEDULE_ZONE
     if 'scheduled_local' in a:
      if not preserve_automatic_date(p,a):p['scheduled_at']=parse_new_york_time(a['scheduled_local'],p['scheduled_at']) if a['scheduled_local'] else ''
     elif p['scheduled_at']:p['scheduled_at']=parse_date(p['scheduled_at']).isoformat()
     for k,lim in [('title',100),('description',500 if p.get('workflow')=='csv' else 800),('alt_text',500),('board_name',300),('keywords',2000)]:
      if len(p[k])>lim:raise ValueError(k+' is too long')
     public_url(p['link']);p['status']='draft'
    elif path=='/api/image':
     protect_hosted_image_change(p)
     attach_local_image(p,base64.b64decode(a['data'],validate=True))
    elif path=='/api/csv-mode':
     if p['status']=='uncertain':raise ValueError('Check the uncertain publishing result in Pinterest before converting this Pin')
     p['workflow']='csv';p['status']='draft'
    elif path=='/api/draft':p['status']='draft'
    p['error']='';p['manual_approved_at']=''
    with LOCK:
     with db() as c:
      guard_approval_job(p);guard_cleanup_job(p)
      current=c.execute('SELECT * FROM pins WHERE id=?',(p['id'],)).fetchone()
      if path=='/api/save' and preserve_automatic_date(dict(current),a):p['scheduled_at']=current['scheduled_at']
      if current['removed_at']:raise ValueError('Restore this Pin from Removed before editing it')
      if current['status'] in ('publishing','published','exported','uploaded'):raise ValueError('Pin is currently publishing or already published')
      if p['status'] in ('ready','scheduled'):
       rule_error=pin_rule_error(p)
       if rule_error:raise ValueError(rule_error)
      fields=[k for k in p if k!='id'];c.execute('UPDATE pins SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',[p[k] for k in fields]+[p['id']])
    result=p
   else:raise ValueError('Unknown action')
   self.send(result)
  except Exception as e:self.send({'error':str(e) if not isinstance(e,HTTPError) else 'The remote service rejected the request (HTTP '+str(e.code)+').'},code=400)

if __name__=='__main__':
 init();restore_wordpress_connections();threading.Thread(target=worker,daemon=True).start();threading.Thread(target=approval_worker,daemon=True).start();threading.Thread(target=media_cleanup_worker,daemon=True).start();threading.Thread(target=auto_reschedule_worker,daemon=True).start()
 print(f'Pin Studio is running at {BASE}',flush=True)
 ThreadingHTTPServer(('127.0.0.1',PORT),Handler).serve_forever()
