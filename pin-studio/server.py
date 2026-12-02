#!/usr/bin/env python3
"""Local Pin Studio. Python standard library + Pillow; listens on loopback only."""
import base64,csv,hashlib,html,io,json,os,re,secrets,sqlite3,threading,time,uuid
from datetime import datetime,timezone
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse,urlencode,parse_qs
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from PIL import Image,ImageOps,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('PIN_STUDIO_DATA',str(ROOT/'data')));DATA.mkdir(parents=True,exist_ok=True)
ASSETS=DATA/'images';ASSETS.mkdir(exist_ok=True)
DB=DATA/'studio.sqlite3';CSRF=secrets.token_urlsafe(32);TOKENS={};LOCK=threading.Lock()
PORT=int(os.environ.get('PORT','8765'));BASE=f'http://localhost:{PORT}'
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
def validate_pin(p):
 for field,limit in [('title',100),('description',800),('alt_text',500)]:
  if len(p[field])>limit:raise ValueError(f'{field} exceeds {limit} characters')
 if not p['title'].strip() or not p['board_id'].strip():raise ValueError('A title and Pinterest board are required')
 public_url(p['link'])
 if not p['image'] or not (ASSETS/p['image']).is_file():raise ValueError('Upload or generate an image first')
 if not p['scheduled_at'] or parse_date(p['scheduled_at'])<=datetime.now(timezone.utc):raise ValueError('Choose a future publish time')

def create_pin(a):
 p={'id':uid(),'site_id':a['site_id'],'article_id':a['id'],'title':a['title'][:100],'description':a['description'][:800],'alt_text':'','link':a['url'],'image':'','board_id':'','scheduled_at':'','status':'draft','error':'','pinterest_id':'','created_at':datetime.now(timezone.utc).isoformat()}
 with db() as c:c.execute('INSERT INTO pins('+','.join(p)+') VALUES('+','.join('?'*len(p))+')',list(p.values()))
 return p

def publish_due():
 with LOCK:
  if not rows("SELECT * FROM settings WHERE key='publishing' AND value='true'"):return
  for p in rows("SELECT * FROM pins WHERE status='scheduled' ORDER BY scheduled_at"):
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

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def send(self,data,kind='application/json',code=200):
  if kind=='application/json':data=json.dumps(data).encode()
  elif isinstance(data,str):data=data.encode()
  self.send_response(code);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
 def guard(self):
  if self.headers.get('Host') not in (f'localhost:{PORT}',f'127.0.0.1:{PORT}'):raise ValueError('Invalid host')
 def do_GET(self):
  try:
   self.guard();p=urlparse(self.path);query=parse_qs(p.query)
   if p.path=='/api/state':
    self.send({'csrf':CSRF,'sites':rows('SELECT * FROM sites'),'articles':rows('SELECT * FROM articles ORDER BY rowid DESC'),'pins':rows('SELECT * FROM pins ORDER BY created_at DESC'),'connected':{s['id']:bool(token(s['id'])) for s in rows('SELECT id FROM sites')},'publishing':bool(rows("SELECT * FROM settings WHERE key='publishing' AND value='true'"))});return
   if p.path=='/api/boards':self.send(boards(query['site'][0]));return
   if p.path=='/api/export':
    b=io.StringIO();w=csv.writer(b);w.writerow(['Title','Description','URL','Alt text','Board','Scheduled UTC','Status','Image'])
    for r in rows('SELECT * FROM pins'):w.writerow([r[k] for k in ['title','description','link','alt_text','board_id','scheduled_at','status','image']])
    self.send(b.getvalue(),'text/csv');return
   if p.path.startswith('/images/'):
    f=ASSETS/Path(p.path).name
    if f.is_file():self.send(f.read_bytes(),'image/jpeg');return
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
   elif path=='/api/create':result=create_pin(one('SELECT * FROM articles WHERE id=?',(a['article'],)))
   elif path=='/api/connect':
    one('SELECT * FROM sites WHERE id=?',(a['site'],));TOKENS[a['site']]=a['token'].strip()
    try:result=boards(a['site'])
    except:TOKENS.pop(a['site'],None);raise ValueError('Pinterest could not validate this token. Check its permissions and access tier.')
   elif path=='/api/disconnect':TOKENS.pop(a['site'],None);result={'ok':True}
   elif path=='/api/publishing':
    with db() as c:c.execute("INSERT OR REPLACE INTO settings VALUES('publishing',?)",('true' if a['enabled'] else 'false',))
    result={'ok':True}
   elif path in ['/api/save','/api/image','/api/template','/api/approve','/api/draft']:
    p=one('SELECT * FROM pins WHERE id=?',(a['id'],))
    if p['status'] in ['published','publishing']:raise ValueError('Published or publishing pins cannot be edited')
    if path=='/api/save':
     for k in ['title','description','alt_text','link','board_id','scheduled_at']:p[k]=str(a.get(k,p[k]))
     if p['scheduled_at']:p['scheduled_at']=parse_date(p['scheduled_at']).isoformat()
     for k,lim in [('title',100),('description',800),('alt_text',500)]:
      if len(p[k])>lim:raise ValueError(k+' is too long')
     public_url(p['link']);p['status']='draft'
    elif path=='/api/image':p['image']=image_save(base64.b64decode(a['data'],validate=True));p['status']='draft'
    elif path=='/api/template':
     if p['image']:p['image']=draw_template(Image.open(ASSETS/p['image']),p['title'],p['link'],a.get('style','forest'))
     else:p['image']=make_template(one('SELECT * FROM articles WHERE id=?',(p['article_id'],)),p['title'],a.get('style','forest'))
     p['status']='draft'
    elif path=='/api/approve':
     validate_pin(p)
     duplicates=rows("SELECT id FROM pins WHERE id!=? AND site_id=? AND image=? AND status IN ('scheduled','publishing','published')",(p['id'],p['site_id'],p['image']))
     if duplicates:raise ValueError('This image is already scheduled or published for this account')
     p['status']='scheduled'
    elif path=='/api/draft':p['status']='draft'
    p['error']=''
    with LOCK:
     with db() as c:
      current=c.execute('SELECT status FROM pins WHERE id=?',(p['id'],)).fetchone()
      if current[0] in ('publishing','published'):raise ValueError('Pin is currently publishing or already published')
      fields=[k for k in p if k!='id'];c.execute('UPDATE pins SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',[p[k] for k in fields]+[p['id']])
    result=p
   else:raise ValueError('Unknown action')
   self.send(result)
  except Exception as e:self.send({'error':str(e) if not isinstance(e,HTTPError) else 'The remote service rejected the request (HTTP '+str(e.code)+').'},code=400)

if __name__=='__main__':
 init();threading.Thread(target=worker,daemon=True).start()
 print(f'Pin Studio is running at {BASE}',flush=True)
 ThreadingHTTPServer(('127.0.0.1',PORT),Handler).serve_forever()
