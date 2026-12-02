#!/usr/bin/env python3
"""Local Pin Studio. Python standard library + Pillow; listens on loopback only."""
import base64,csv,hashlib,html,io,ipaddress,json,os,re,secrets,sqlite3,ssl,sys,threading,time,uuid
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
DATA=Path(os.environ.get('PIN_STUDIO_DATA',str(ROOT/'data')));DATA.mkdir(parents=True,exist_ok=True)
ASSETS=DATA/'images';ASSETS.mkdir(exist_ok=True)
DB=DATA/'studio.sqlite3';CSRF=secrets.token_urlsafe(32);TOKENS={};WP_CREDS={};WP_CONNECTION_ERRORS={};LOCK=threading.Lock()
WP_AUTH_FLOWS={}
PORT=int(os.environ.get('PORT','8765'));BASE=f'http://localhost:{PORT}'
SCHEDULE_ZONE='America/New_York'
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
  result.append(save_article(site_id,p['link'],p['title']['rendered'],p.get('excerpt',{}).get('rendered',''),media.get('source_url','')))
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

def attach_local_image(pin,raw):
 webp=image_webp_save(raw)
 pin.update(image=image_save(raw),image_webp=webp,media_url='',status='draft')

def make_template(a,text,style):
 if not a['image_url']:raise ValueError('Article has no featured image. Upload a photo first.')
 source=Image.open(io.BytesIO(http(public_url(a['image_url'])))).convert('RGB')
 return draw_template(source,text,a['url'],style)
def draw_template(source,text,url,style):
 palettes={'forest':('#153e35','#eff6ef'),'berry':('#731f42','#fff2f5'),'midnight':('#172b4d','#f3f6fc')}
 ink,paper=palettes.get(style,palettes['forest']);im=Image.new('RGB',(1000,1500),paper)
 im.paste(ImageOps.fit(source,(1000,900)),(0,0));d=ImageDraw.Draw(im)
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
  if len(lines)*int(size*1.25)<=405 or size<=24:break
  size-=2
 y=960
 for line in lines:d.text((70,y),line,font=f,fill=ink);y+=int(size*1.25)
 d.rectangle((70,920,180,930),fill=ink);d.text((70,1420),urlparse(url).hostname or '',font=font(27),fill=ink)
 b=io.BytesIO();im.save(b,'JPEG',quality=94);return image_save(b.getvalue())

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

def validate_pin(p):
 for field,limit in [('title',100),('description',800),('alt_text',500)]:
  if len(p[field])>limit:raise ValueError(f'{field} exceeds {limit} characters')
 rule_error=article_rule_error(p['article_id'],p.get('scheduled_at'),p.get('schedule_timezone','America/New_York'))
 if rule_error:raise ValueError(rule_error)
 if not p['title'].strip() or not p['board_id'].strip():raise ValueError('A title and Pinterest board are required')
 public_url(p['link'])
 if not p['image'] or not (ASSETS/p['image']).is_file():raise ValueError('Upload or generate an image first')
 if not p['scheduled_at'] or parse_date(p['scheduled_at'])<=datetime.now(timezone.utc):raise ValueError('Choose a future publish time')

def create_pin(a,workflow='api'):
 if article_rule_error(a['id']):raise ValueError(article_rule_error(a['id']))
 p={'id':uid(),'site_id':a['site_id'],'article_id':a['id'],'title':a['title'][:100],'description':a['description'][:500 if workflow=='csv' else 800],'alt_text':'','link':a['url'],'image':'','board_id':'','scheduled_at':'','status':'draft','error':'','pinterest_id':'','created_at':datetime.now(timezone.utc).isoformat()}
 p.update(workflow=workflow,board_name='',media_url='',image_webp='',keywords='',schedule_timezone='America/New_York',exported_batch='')
 with db() as c:c.execute('INSERT INTO pins('+','.join(p)+') VALUES('+','.join('?'*len(p))+')',list(p.values()))
 return p

def publish_due():
 with LOCK:
  if not rows("SELECT * FROM settings WHERE key='publishing' AND value='true'"):return
  for p in rows("SELECT * FROM pins WHERE status='scheduled' AND removed_at='' ORDER BY scheduled_at"):
   rule_error=article_rule_error(p['article_id'],p['scheduled_at'],p.get('schedule_timezone','America/New_York'))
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
 CREATE TABLE IF NOT EXISTS export_batches(
  id TEXT PRIMARY KEY,site_id TEXT NOT NULL,pin_ids TEXT NOT NULL,csv_content TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'prepared',created_at TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS hosted_images(
  site_id TEXT NOT NULL,image TEXT NOT NULL,media_url TEXT NOT NULL,wp_media_id TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(site_id,image));
 ''')
 columns={r[1] for r in c.execute('PRAGMA table_info(pins)')}
 for name,default in [('workflow','api'),('board_name',''),('media_url',''),('keywords',''),
                      ('schedule_timezone','America/New_York'),('exported_batch',''),('removed_at',''),('image_webp','')]:
  if name not in columns:c.execute(f"ALTER TABLE pins ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")

def article_state():
 policies={r['article_id']:r for r in rows('SELECT * FROM article_policies')}
 result=rows('SELECT * FROM articles ORDER BY rowid DESC')
 for article in result:
  policy=policies.get(article['id'],{})
  article['blacklisted']=bool(policy.get('blacklisted',False))
  article['season_ids']=json.loads(policy.get('season_ids','[]'))
 return result

def season_allows(season,day):
 if season['annual']:
  start,end=season['start_date'][5:],season['end_date'][5:]
  current=day.strftime('%m-%d')
  return start<=current<=end if start<=end else current>=start or current<=end
 return season['start_date']<=day.isoformat()<=season['end_date']

def article_rule_error(article_id,scheduled_at=None,zone='America/New_York'):
 policy=rows('SELECT * FROM article_policies WHERE article_id=?',(article_id,))
 if not policy:return ''
 policy=policy[0]
 if policy['blacklisted']:return 'Article is blacklisted for Pinterest.'
 ids=json.loads(policy['season_ids'])
 if not ids or not scheduled_at:return ''
 day=parse_date(scheduled_at).astimezone(ZoneInfo(zone)).date()
 article=one('SELECT site_id FROM articles WHERE id=?',(article_id,))
 seasons=[r for r in rows('SELECT * FROM seasons WHERE site_id=?',(article['site_id'],)) if r['id'] in ids]
 if len(seasons)!=len(ids):return 'An assigned season is missing. Review the article rules.'
 if not any(season_allows(r,day) for r in seasons):
  return 'Outside the article’s allowed season dates ('+', '.join(r['name'] for r in seasons)+').'
 return ''

def invalidate_approvals(c,site_id):
 for pin in c.execute("SELECT p.* FROM pins p JOIN articles a ON a.id=p.article_id WHERE a.site_id=? AND p.status IN ('ready','scheduled')",(site_id,)).fetchall():
  # Use this transaction's rules, not a second connection with stale values.
  policy=c.execute('SELECT * FROM article_policies WHERE article_id=?',(pin['article_id'],)).fetchone()
  if not policy:continue
  error='Article is blacklisted for Pinterest.' if policy['blacklisted'] else ''
  ids=json.loads(policy['season_ids'])
  if ids and not error and pin['scheduled_at']:
   day=parse_date(pin['scheduled_at']).astimezone(ZoneInfo(pin['schedule_timezone'])).date()
   seasons=[r for r in c.execute('SELECT * FROM seasons WHERE site_id=?',(site_id,)).fetchall() if r['id'] in ids]
   if len(seasons)!=len(ids) or not any(season_allows(r,day) for r in seasons):error='Article season changed. Review the publish date.'
  if error:c.execute("UPDATE pins SET status='draft',error=? WHERE id=?",(error,pin['id']))

def save_article_policy(data):
 article=one('SELECT * FROM articles WHERE id=?',(data['id'],))
 ids=data.get('season_ids',[])
 if not isinstance(ids,list) or not all(isinstance(x,str) for x in ids):raise ValueError('Choose valid season tags')
 ids=list(dict.fromkeys(ids))
 allowed={r['id'] for r in rows('SELECT id FROM seasons WHERE site_id=?',(article['site_id'],))}
 if not set(ids)<=allowed:raise ValueError('Season tags must belong to this website')
 if not isinstance(data.get('blacklisted',False),bool):raise ValueError('Choose a valid blacklist setting')
 with LOCK:
  with db() as c:
   c.execute('INSERT OR REPLACE INTO article_policies VALUES(?,?,?)',(article['id'],int(data.get('blacklisted',False)),json.dumps(ids)))
   invalidate_approvals(c,article['site_id'])
 return {'ok':True,'notice':'Rules apply to new exports. Already uploaded Pins must be changed or cancelled in Pinterest.'}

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

def validate_csv_pin(pin):
 if pin.get('workflow')!='csv':raise ValueError('This pin uses the direct API workflow')
 for key,limit in [('title',100),('description',500),('alt_text',500)]:
  if len(pin.get(key,''))>limit:raise ValueError(f'{key.replace("_"," ")} exceeds {limit} characters')
 if not pin['title'].strip():raise ValueError('Add a Pinterest title')
 if not pin.get('board_name','').strip():raise ValueError('Enter the Pinterest board name, not a board ID')
 public_url(pin['link'])
 if not pin.get('media_url'):raise ValueError('Add a public image URL or upload the finished image to WordPress')
 public_media_url(pin['media_url'])
 if not pin.get('image') or not (ASSETS/pin['image']).is_file():raise ValueError('Add the finished image')
 if not pin['scheduled_at'] or parse_date(pin['scheduled_at'])<=datetime.now(timezone.utc):raise ValueError('Choose a future publish date and time')
 ZoneInfo(pin.get('schedule_timezone','America/New_York'))
 error=article_rule_error(pin['article_id'],pin['scheduled_at'],pin.get('schedule_timezone','America/New_York'))
 if error:raise ValueError(error)

def pin_state():
 pins=rows("SELECT * FROM pins WHERE removed_at='' ORDER BY created_at DESC")
 owned={(x['site_id'],x['media_url']) for x in rows("SELECT site_id,media_url FROM hosted_images WHERE wp_media_id!=''")}
 for pin in pins:
  pin['wp_upload_owned']=bool(pin['media_url']) and (pin['site_id'],pin['media_url']) in owned
  pin['rule_error']=article_rule_error(pin['article_id'],pin['scheduled_at'],pin.get('schedule_timezone','America/New_York'))
  pin['csv_error']=''
  if pin.get('workflow')=='csv' and pin['status'] in ('draft','ready'):
   try:validate_csv_pin(pin)
   except Exception as error:pin['csv_error']=str(error)
 return pins

def batch_state():
 result=rows('SELECT id,site_id,pin_ids,status,created_at FROM export_batches ORDER BY created_at DESC')
 for batch in result:
  batch['pin_ids']=json.loads(batch['pin_ids']);batch['count']=len(batch['pin_ids'])
  try:batch_download_checks(batch);batch['blocked_reason']=''
  except ValueError as error:batch['blocked_reason']=str(error)
 return result

def csv_text(pins):
 stream=io.StringIO();writer=csv.writer(stream)
 writer.writerow(['Title','Media URL','Pinterest board','Thumbnail','Description','Link','Publish date','Keywords'])
 for pin in pins:
  # This workspace's Pinterest workflow uses the New York time shown in the editor.
  writer.writerow([pin['title'],pin['media_url'],pin['board_name'],'',pin['description'],pin['link'],
                   parse_date(pin['scheduled_at']).astimezone(ZoneInfo(SCHEDULE_ZONE)).strftime('%Y-%m-%dT%H:%M:%S'),pin.get('keywords','')])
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
  error=article_rule_error(pin['article_id'],pin['scheduled_at'],pin['schedule_timezone'])
  if error:raise ValueError('Batch blocked by updated article rules: '+error)
  if batch['status']=='prepared' and parse_date(pin['scheduled_at'])<=datetime.now(timezone.utc):
   raise ValueError('A scheduled time has passed. Discard this unuploaded batch and reschedule its Pins.')

def batch_csv(batch_id):
 batch=one('SELECT * FROM export_batches WHERE id=?',(batch_id,))
 batch_download_checks(batch)
 return batch,batch['csv_content']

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
    c.execute("UPDATE pins SET status='draft',exported_batch='' WHERE exported_batch=?",(batch['id'],))
  else:raise ValueError('Choose a valid batch action')
 return {'ok':True}

def remove_pin(pin_id):
 with LOCK:
  pin=one('SELECT * FROM pins WHERE id=?',(pin_id,))
  if pin.get('removed_at'):return {'ok':True}
  if pin['status']=='publishing':raise ValueError('This Pin is publishing. Wait for it to finish before removing it.')
  # Keep exported/publication records and image files for immutable batch
  # snapshots and duplicate checks. Unschedule only locally queued Pins.
  status='draft' if pin['status'] in ('draft','ready','scheduled','missed','failed') else pin['status']
  with db() as c:c.execute('UPDATE pins SET removed_at=?,status=? WHERE id=?',(datetime.now(timezone.utc).isoformat(),status,pin_id))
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
 if pin.get('removed_at'):raise ValueError('Restore this Pin from Removed before editing it')
 if pin['status'] in ('published','publishing','exported','uploaded'):raise ValueError('This Pin is locked. Discard its unuploaded batch before changing the image.')

def store_hosted_image(pin_id,image,url):
 pin=one('SELECT * FROM pins WHERE id=?',(pin_id,));editable_pin(pin)
 with db() as c:c.execute("UPDATE pins SET image=?,media_url=?,status='draft',error='' WHERE id=?",(image,url,pin_id))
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
  with db() as c:c.execute('UPDATE pins SET image_webp=? WHERE id=?',(webp,pin_id))
  return one('SELECT * FROM pins WHERE id=?',(pin_id,))

def upload_wordpress_image(pin_id):
 with LOCK:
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
   if error.code in (401,403):
    WP_CREDS.pop(pin['site_id'],None)
    raise ValueError('WordPress could not authorize this upload. Reconnect WordPress and check that this user can upload images.') from None
   raise
  url=public_media_url(result.get('source_url',''))
  with db() as c:
   c.execute('INSERT OR REPLACE INTO hosted_images VALUES(?,?,?,?)',(pin['site_id'],webp,url,str(result.get('id',''))))
   c.execute('UPDATE pins SET image_webp=? WHERE id=?',(webp,pin_id))
  return store_hosted_image(pin_id,pin['image'],url)

def remove_wordpress_image(pin_id):
 with LOCK:
  pin=one('SELECT * FROM pins WHERE id=?',(pin_id,));editable_pin(pin)
  cached=rows('SELECT * FROM hosted_images WHERE site_id=? AND media_url=?',(pin['site_id'],pin['media_url']))
  if not pin['media_url'] or not cached or not str(cached[0]['wp_media_id']).isdigit():raise ValueError('Only images uploaded by Pin Studio can be removed here')
  if rows("SELECT id FROM pins WHERE site_id=? AND media_url=? AND status IN ('published','publishing','exported','uploaded','scheduled','uncertain')",(pin['site_id'],pin['media_url'])):
   raise ValueError('This image is used by an exported or published Pin. Keep it online for Pinterest.')
  result=wp_request(pin['site_id'],'media/'+cached[0]['wp_media_id']+'?force=true',method='DELETE')
  if not result.get('deleted'):raise ValueError('WordPress did not confirm removal. The public image URL has been kept.')
  with db() as c:
   c.execute("UPDATE pins SET media_url='',status='draft',error='' WHERE site_id=? AND media_url=?",(pin['site_id'],pin['media_url']))
   c.execute('DELETE FROM hosted_images WHERE site_id=? AND media_url=?',(pin['site_id'],pin['media_url']))
  return one('SELECT * FROM pins WHERE id=?',(pin_id,))


class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def send(self,data,kind='application/json',code=200,filename=None):
  if kind=='application/json':data=json.dumps(data).encode()
  elif isinstance(data,str):data=data.encode()
  self.send_response(code)
  if filename:self.send_header('Content-Disposition','attachment; filename="'+filename+'"')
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
    self.send({'csrf':CSRF,'app_version':'new-york-csv-4','schedule_timezone':SCHEDULE_ZONE,'sites':rows('SELECT * FROM sites'),'articles':article_state(),'pins':pin_state(),'removed_pins':rows("SELECT * FROM pins WHERE removed_at!='' ORDER BY removed_at DESC"),'seasons':rows('SELECT * FROM seasons ORDER BY name'),'batches':batch_state(),'wp_connected':{x['id']:bool(WP_CREDS.get(x['id'])) for x in rows('SELECT id FROM sites')},'wp_remembered':remembered_wordpress(),'wp_keychain_available':sys.platform=='darwin','wp_connection_errors':WP_CONNECTION_ERRORS,'connected':{s['id']:bool(token(s['id'])) for s in rows('SELECT id FROM sites')},'publishing':bool(rows("SELECT * FROM settings WHERE key='publishing' AND value='true'"))});return
   if p.path=='/api/batch-csv':
    batch,content=batch_csv(query.get('id',[''])[0]);self.send(content,'text/csv; charset=utf-8',filename='pinterest-'+batch['id'][:12]+'.csv');return
   if p.path=='/api/boards':self.send(boards(query['site'][0]));return
   if p.path=='/api/export':
    b=io.StringIO();w=csv.writer(b);w.writerow(['Title','Description','URL','Alt text','Board','Scheduled UTC','Status','Image'])
    for r in rows('SELECT * FROM pins'):w.writerow([r[k] for k in ['title','description','link','alt_text','board_id','scheduled_at','status','image']])
    self.send(b.getvalue(),'text/csv');return
   if p.path.startswith('/images/'):
    f=ASSETS/Path(p.path).name
    if f.is_file():self.send(f.read_bytes(),'image/webp' if f.suffix=='.webp' else 'image/jpeg');return
   assets={'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),'/style.css':('style.css','text/css')}
   if p.path in assets:
    f,kind=assets[p.path];self.send((ROOT/'static'/f).read_bytes(),kind);return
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
   elif path=='/api/import-wp-page':result=import_wp(a['site'],max(1,int(a.get('page',1))),with_progress=True)
   elif path=='/api/import-wp':result=import_wp(a['site'],max(1,int(a.get('page',1))))
   elif path=='/api/create':result=create_pin(one('SELECT * FROM articles WHERE id=?',(a['article'],)),workflow='csv')
   elif path=='/api/remove':result=remove_pin(a['id'])
   elif path=='/api/restore':result=restore_pin(a['id'])
   elif path=='/api/article-policy':result=save_article_policy(a)
   elif path=='/api/season':result=save_season(a)
   elif path=='/api/batch':result=create_csv_batch(a['site'],a.get('ids',[]))
   elif path=='/api/batch-status':result=change_batch_status(a)
   elif path=='/api/wp-connect':result=connect_wordpress(a)
   elif path=='/api/wp-auth-start':result=start_wordpress_authorization(a)
   elif path=='/api/wp-auth-cancel':result=cancel_wordpress_authorization(a.get('state',''))
   elif path=='/api/wp-disconnect':result=disconnect_wordpress(a['site'])
   elif path=='/api/wp-upload':result=upload_wordpress_image(a['id'])
   elif path=='/api/wp-remove-image':result=remove_wordpress_image(a['id'])
   elif path=='/api/use-media':result=use_public_image(a['id'],a['url'])
   elif path=='/api/connect':
    one('SELECT * FROM sites WHERE id=?',(a['site'],));TOKENS[a['site']]=a['token'].strip()
    try:result=boards(a['site'])
    except:TOKENS.pop(a['site'],None);raise ValueError('Pinterest could not validate this token. Check its permissions and access tier.')
   elif path=='/api/disconnect':TOKENS.pop(a['site'],None);result={'ok':True}
   elif path=='/api/publishing':
    with db() as c:c.execute("INSERT OR REPLACE INTO settings VALUES('publishing',?)",('true' if a['enabled'] else 'false',))
    result={'ok':True}
   elif path in ['/api/save','/api/image','/api/template','/api/approve','/api/draft','/api/csv-mode']:
    p=one('SELECT * FROM pins WHERE id=?',(a['id'],))
    if p.get('removed_at'):raise ValueError('Restore this Pin from Removed before editing it')
    if p['status'] in ['published','publishing','exported','uploaded']:raise ValueError('This pin is locked. Discard its unuploaded CSV batch before editing, or manage an uploaded Pin in Pinterest.')
    if path=='/api/save':
     for k in ['title','description','alt_text','link','board_id','board_name','keywords','schedule_timezone','scheduled_at']:p[k]=str(a.get(k,p[k]))
     p['schedule_timezone']=SCHEDULE_ZONE
     if 'scheduled_local' in a:
      p['scheduled_at']=parse_new_york_time(a['scheduled_local'],p['scheduled_at']) if a['scheduled_local'] else ''
     elif p['scheduled_at']:p['scheduled_at']=parse_date(p['scheduled_at']).isoformat()
     for k,lim in [('title',100),('description',500 if p.get('workflow')=='csv' else 800),('alt_text',500),('board_name',300),('keywords',2000)]:
      if len(p[k])>lim:raise ValueError(k+' is too long')
     public_url(p['link']);p['status']='draft'
    elif path=='/api/image':
     protect_hosted_image_change(p)
     attach_local_image(p,base64.b64decode(a['data'],validate=True))
    elif path=='/api/template':
     protect_hosted_image_change(p)
     if p['image']:p['image']=draw_template(Image.open(ASSETS/p['image']),p['title'],p['link'],a.get('style','forest'))
     else:p['image']=make_template(one('SELECT * FROM articles WHERE id=?',(p['article_id'],)),p['title'],a.get('style','forest'))
     attach_local_image(p,(ASSETS/p['image']).read_bytes())
    elif path=='/api/approve':
     if p.get('workflow')=='csv':validate_csv_pin(p)
     else:validate_pin(p)
     duplicates=rows("SELECT id FROM pins WHERE id!=? AND site_id=? AND image=? AND status IN ('scheduled','publishing','published','exported','uploaded','ready')",(p['id'],p['site_id'],p['image']))
     if duplicates:raise ValueError('This image is already scheduled or published for this account')
     p['status']='ready' if p.get('workflow')=='csv' else 'scheduled'
    elif path=='/api/csv-mode':
     if p['status']=='uncertain':raise ValueError('Check the uncertain publishing result in Pinterest before converting this Pin')
     p['workflow']='csv';p['status']='draft'
    elif path=='/api/draft':p['status']='draft'
    p['error']=''
    with LOCK:
     with db() as c:
      current=c.execute('SELECT status,removed_at FROM pins WHERE id=?',(p['id'],)).fetchone()
      if current['removed_at']:raise ValueError('Restore this Pin from Removed before editing it')
      if current[0] in ('publishing','published','exported','uploaded'):raise ValueError('Pin is currently publishing or already published')
      if p['status'] in ('ready','scheduled'):
       rule_error=article_rule_error(p['article_id'],p['scheduled_at'],p.get('schedule_timezone','America/New_York'))
       if rule_error:raise ValueError(rule_error)
      fields=[k for k in p if k!='id'];c.execute('UPDATE pins SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',[p[k] for k in fields]+[p['id']])
    result=p
   else:raise ValueError('Unknown action')
   self.send(result)
  except Exception as e:self.send({'error':str(e) if not isinstance(e,HTTPError) else 'The remote service rejected the request (HTTP '+str(e.code)+').'},code=400)

if __name__=='__main__':
 init();restore_wordpress_connections();threading.Thread(target=worker,daemon=True).start()
 print(f'Pin Studio is running at {BASE}',flush=True)
 ThreadingHTTPServer(('127.0.0.1',PORT),Handler).serve_forever()
