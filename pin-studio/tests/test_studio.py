import importlib.util,io,json,os,tempfile,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from PIL import Image
TMP=tempfile.TemporaryDirectory();os.environ['PIN_STUDIO_DATA']=TMP.name
spec=importlib.util.spec_from_file_location('studio',Path(__file__).parents[1]/'server.py');s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
class StudioTests(unittest.TestCase):
 def setUp(self):
  s.init()
  with s.db() as c:
   c.execute('DELETE FROM pins');c.execute('DELETE FROM articles');c.execute('DELETE FROM settings')
  s.TOKENS.clear()
 def pin(self):
  a=s.save_article('KUC','https://keepupcooking.com/test/','A good recipe','An article excerpt','')
  p=s.create_pin(a);b=io.BytesIO();Image.new('RGB',(800,1200),'green').save(b,'PNG');p['image']=s.image_save(b.getvalue());p['board_id']='123';p['scheduled_at']=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
  return p
 def store(self,p):
  with s.db() as c:
   ks=[k for k in p if k!='id'];c.execute('UPDATE pins SET '+','.join(k+'=?' for k in ks)+' WHERE id=?',[p[k] for k in ks]+[p['id']])
 def enable(self):
  s.TOKENS['KUC']='fake'
  with s.db() as c:c.execute("INSERT INTO settings VALUES('publishing','true')")
 def test_existing_site_is_selected_without_duplicates(self):
  for url in ['https://keepupcooking.com','https://KEEPUPCOOKING.com/','http://www.keepupcooking.com/']:
   result=s.add_site('My blog',url)
   self.assertTrue(result['existing']);self.assertEqual(result['id'],'KUC')
  self.assertEqual(len(s.rows('SELECT * FROM sites WHERE id=?',('KUC',))),1)
  self.assertEqual(s.one('SELECT * FROM sites WHERE id=?',('KUC',))['name'],'Keep Up Cooking')
  with self.assertRaises(ValueError):s.add_site('  ','https://example.com')
 def test_new_site_can_be_added_once(self):
  result=s.add_site('A new blog','https://unique-example.com/')
  try:
   self.assertFalse(result['existing'])
   again=s.add_site('Different name','https://unique-example.com')
   self.assertTrue(again['existing']);self.assertEqual(result['id'],again['id'])
  finally:
   with s.db() as c:c.execute('DELETE FROM sites WHERE id=?',(result['id'],))
 def test_image_normalization_and_template(self):
  p=self.pin();name=s.draw_template(Image.open(s.ASSETS/p['image']),'A very lovely recipe worth cooking','https://keepupcooking.com/test/','forest')
  with Image.open(s.ASSETS/name) as im:self.assertEqual(im.size,(1000,1500))
  self.assertEqual(s.image_save((s.ASSETS/p['image']).read_bytes()),s.image_save((s.ASSETS/p['image']).read_bytes()))
 def test_validation(self):
  p=self.pin();s.validate_pin(p)
  for field,value in [('board_id',''),('title','x'*101),('image',''),('link','javascript:alert(1)'),('scheduled_at','2020-01-01T00:00:00Z')]:
   bad=dict(p);bad[field]=value
   with self.assertRaises(ValueError):s.validate_pin(bad)
  with self.assertRaises(ValueError):s.parse_date('2026-01-01T00:00')
 def test_publish_exactly_once(self):
  p=self.pin();p['scheduled_at']=(datetime.now(timezone.utc)-timedelta(seconds=30)).isoformat();p['status']='scheduled';self.store(p);self.enable()
  with patch.object(s,'pinterest',return_value={'id':'remote123'}) as remote:
   s.publish_due();s.publish_due();self.assertEqual(remote.call_count,1)
   payload=remote.call_args.args[2];self.assertEqual(payload['media_source']['source_type'],'image_base64')
  self.assertEqual(s.one('SELECT * FROM pins')['status'],'published')
 def test_uncertain_is_not_retried(self):
  p=self.pin();p['scheduled_at']=(datetime.now(timezone.utc)-timedelta(seconds=30)).isoformat();p['status']='scheduled';self.store(p);self.enable()
  with patch.object(s,'pinterest',side_effect=TimeoutError()) as remote:
   s.publish_due();s.publish_due();self.assertEqual(remote.call_count,1)
  self.assertEqual(s.one('SELECT * FROM pins')['status'],'uncertain')
 def test_pause_missed_and_restart(self):
  p=self.pin();p['status']='scheduled';p['scheduled_at']=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat();self.store(p)
  with patch.object(s,'pinterest') as remote:
   s.publish_due();self.assertEqual(s.one('SELECT * FROM pins')['status'],'scheduled');self.enable();s.publish_due();remote.assert_not_called()
  self.assertEqual(s.one('SELECT * FROM pins')['status'],'missed')
  with s.db() as c:c.execute("UPDATE pins SET status='publishing'")
  s.init();self.assertEqual(s.one('SELECT * FROM pins')['status'],'uncertain')
 def test_import_metadata_and_dedup(self):
  raw=b'<title>Fallback</title><meta property="og:title" content="Dinner &amp; More"><meta name="description" content="A simple meal"><meta property="og:image" content="https://example.com/image.jpg">'
  with patch.object(s,'http',return_value=raw):
   a=s.import_url('KUC','https://keepupcooking.com/test/');b=s.import_url('KUC','https://keepupcooking.com/test/')
  self.assertEqual(a['id'],b['id']);self.assertEqual(a['title'],'Dinner & More')
  with self.assertRaises(ValueError):s.import_url('KUC','https://miawanders.com/test/')
 def test_http_edit_approval_and_duplicate_guard(self):
  import threading,urllib.request,urllib.error
  from http.server import ThreadingHTTPServer
  p=self.pin();self.store(p)
  server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);old_port=s.PORT;s.PORT=server.server_port
  threading.Thread(target=server.serve_forever,daemon=True).start()
  base='http://127.0.0.1:'+str(s.PORT)
  def post(path,data,csrf=True):
   headers={'Content-Type':'application/json'}
   if csrf:headers['X-CSRF-Token']=s.CSRF
   return json.load(urllib.request.urlopen(urllib.request.Request(base+'/api/'+path,data=json.dumps(data).encode(),headers=headers)))
  try:
   state=json.load(urllib.request.urlopen(base+'/api/state'));self.assertFalse(state['publishing'])
   with self.assertRaises(urllib.error.HTTPError):post('approve',{'id':p['id']},False)
   saved=post('save',dict(p,title='Edited pin'));self.assertEqual(saved['status'],'draft')
   with patch.object(s,'wp_request',return_value={'id':42,'source_url':'https://keepupcooking.com/uploads/test.webp'}) as upload:
    scheduled=post('approve',{'id':p['id']});self.assertEqual(scheduled['status'],'scheduled')
    upload.assert_called_once()
   self.assertTrue(scheduled['media_url'])
   duplicate=s.create_pin(s.one('SELECT * FROM articles'));duplicate.update(image=p['image'],board_id=p['board_id'],scheduled_at=p['scheduled_at']);self.store(duplicate)
   with self.assertRaises(urllib.error.HTTPError):post('approve',{'id':duplicate['id']})
   reverted=post('save',dict(p,title='Edited again'));self.assertEqual(reverted['status'],'draft')
  finally:
   server.shutdown();server.server_close();s.PORT=old_port
if __name__=='__main__':unittest.main()
