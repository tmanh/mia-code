import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import build_opener,ProxyHandler,Request
from urllib.error import HTTPError
from unittest.mock import patch
from PIL import Image

TEMP=tempfile.TemporaryDirectory();os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('batch_progress_studio',Path(__file__).parents[1]/'server.py');s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)

class BatchProgressTests(unittest.TestCase):
 def setUp(self):
  s.init()
  with s.db() as c:
   for table in ('batch_progress','approval_jobs','media_cleanup_jobs','hosted_images','pins','articles','article_policies','seasons','export_batches','settings'):c.execute('DELETE FROM '+table)
  s.DOWNLOAD_RECEIPTS.clear();s.WP_CREDS.clear();s.WP_CREDS['KUC']={'username':'test','password':'test'}
  self.article=s.save_article('KUC','https://keepupcooking.com/recipe/','Recipe','Description','');self.index=0
 def batch(self,past=False):
  self.index+=1;p=s.create_pin(self.article,workflow='csv');raw=io.BytesIO();Image.new('RGB',(20,30),(self.index*20,30,40)).save(raw,'WEBP');s.attach_local_image(p,raw.getvalue())
  p.update(status='ready',board_name='Recipes',media_url=f'https://keepupcooking.com/uploads/pin-studio-{self.index}.webp',scheduled_at='2035-12-05T18:00:00Z')
  self.store(p);b=s.create_csv_batch('KUC',[p['id']]);p=s.one('SELECT * FROM pins WHERE id=?',(p['id'],))
  if past:
   p['scheduled_at']='2020-12-05T18:00:00Z';self.store(p)
   with s.db() as c:c.execute('UPDATE export_batches SET csv_content=? WHERE id=?',(s.csv_text([p]),b['id']))
  with s.db() as c:c.execute('INSERT INTO hosted_images VALUES(?,?,?,?)',('KUC',p['image_webp'],p['media_url'],str(self.index)))
  return b,p
 def store(self,p):
  with s.db() as c:
   keys=[k for k in p if k!='id'];c.execute('UPDATE pins SET '+','.join(k+'=?' for k in keys)+' WHERE id=?',[p[k] for k in keys]+[p['id']])
 def progress(self,b):return next(x for x in s.batch_state() if x['id']==b['id'])
 def test_download_is_only_recorded_after_save_confirmation(self):
  b,p=self.batch();before=s.one('SELECT * FROM export_batches WHERE id=?',(b['id'],));receipt=s.download_receipt(b['id'])
  self.assertFalse(self.progress(b)['downloaded_at']);self.assertFalse(self.progress(b)['published_confirmed_at'])
  with self.assertRaisesRegex(ValueError,'saved successfully'):s.confirm_batch_download({'id':b['id'],'receipt':receipt,'saved':False})
  with patch.object(s,'wp_request') as wp,patch.object(s,'pinterest') as pinterest:
   result=s.confirm_batch_download({'id':b['id'],'receipt':receipt,'saved':True});wp.assert_not_called();pinterest.assert_not_called()
  self.assertTrue(result['downloaded_at']);self.assertEqual(self.progress(b)['downloaded_at'],result['downloaded_at'])
  self.assertEqual(s.confirm_batch_download({'id':b['id'],'receipt':receipt,'saved':True}),result)
  self.assertEqual(s.one('SELECT * FROM export_batches WHERE id=?',(b['id'],)),before)
  self.assertEqual(s.one('SELECT status FROM pins WHERE id=?',(p['id'],))['status'],'exported')
 def test_download_receipts_are_scoped_expiring_and_required(self):
  b,_=self.batch();other,_=self.batch();receipt=s.download_receipt(other['id'])
  for token in ('unknown',receipt):
   with self.assertRaisesRegex(ValueError,'Download this CSV again'):s.confirm_batch_download({'id':b['id'],'receipt':token,'saved':True})
  receipt=s.download_receipt(b['id']);s.DOWNLOAD_RECEIPTS[receipt]['created']-=3601
  with self.assertRaises(ValueError):s.confirm_batch_download({'id':b['id'],'receipt':receipt,'saved':True})
  self.assertFalse(self.progress(b)['downloaded_at'])
 def test_elapsed_schedule_never_automatically_confirms_publication(self):
  b,p=self.batch(past=True);v=self.progress(b);self.assertTrue(v['can_confirm_published']);self.assertFalse(v['published_confirmed_at']);self.assertFalse(v['downloaded_at']);self.assertEqual(v['status'],'prepared')
  with self.assertRaises(ValueError):s.confirm_batch_publication({'id':b['id'],'published':'true'})
  with patch.object(s,'wp_request') as wp:s.confirm_batch_publication({'id':b['id'],'published':True});wp.assert_not_called()
  v=self.progress(b);self.assertTrue(v['published_confirmed_at']);self.assertFalse(v['downloaded_at']);self.assertEqual(v['status'],'uploaded')
  self.assertEqual(s.one('SELECT status FROM pins WHERE id=?',(p['id'],))['status'],'uploaded')
 def test_future_batch_cannot_be_confirmed_and_download_does_not_imply_publication(self):
  b,p=self.batch();receipt=s.download_receipt(b['id']);s.confirm_batch_download({'id':b['id'],'receipt':receipt,'saved':True})
  self.assertFalse(self.progress(b)['can_confirm_published'])
  with self.assertRaisesRegex(ValueError,'future publish times'):s.confirm_batch_publication({'id':b['id'],'published':True})
  self.assertFalse(self.progress(b)['published_confirmed_at']);self.assertEqual(self.progress(b)['status'],'prepared')
 def test_publication_confirmation_feeds_cleanup_and_can_be_undone(self):
  b,p=self.batch(past=True);s.change_batch_status({'id':b['id'],'status':'uploaded'})
  self.assertTrue(s.media_cleanup_preview('KUC')['candidates'][0]['requires_confirmation'])
  s.confirm_batch_publication({'id':b['id'],'published':True})
  self.assertFalse(s.media_cleanup_preview('KUC')['candidates'][0]['requires_confirmation']);self.assertFalse(s.media_cleanup_jobs())
  s.confirm_batch_publication({'id':b['id'],'published':False})
  self.assertFalse(self.progress(b)['published_confirmed_at']);self.assertEqual(self.progress(b)['status'],'uploaded')
  self.assertTrue(s.media_cleanup_preview('KUC')['candidates'][0]['requires_confirmation'])
 def test_confirmation_cannot_be_removed_during_active_cleanup(self):
  b,p=self.batch(past=True);s.confirm_batch_publication({'id':b['id'],'published':True});item=s.media_cleanup_preview('KUC')['candidates'][0]
  s.queue_media_cleanup({'site':'KUC','ids':[item['media_id']],'confirm_delete':True})
  with self.assertRaisesRegex(ValueError,'queued for WordPress cleanup'):s.confirm_batch_publication({'id':b['id'],'published':False})
  self.assertTrue(self.progress(b)['published_confirmed_at'])
 def test_progress_and_snapshots_survive_restart(self):
  b,p=self.batch(past=True);before=s.one('SELECT csv_content FROM export_batches WHERE id=?',(b['id'],))
  s.confirm_batch_download({'id':b['id'],'receipt':s.download_receipt(b['id']),'saved':True});s.confirm_batch_publication({'id':b['id'],'published':True});v=self.progress(b);s.init()
  self.assertEqual(self.progress(b),v);self.assertEqual(s.one('SELECT csv_content FROM export_batches WHERE id=?',(b['id'],)),before)
 def test_discarded_batch_cannot_be_marked_published(self):
  b,p=self.batch(past=True);s.change_batch_status({'id':b['id'],'status':'void','not_uploaded':True})
  with self.assertRaisesRegex(ValueError,'discarded batch'):s.confirm_batch_publication({'id':b['id'],'published':True})
 def test_http_download_receipt_and_confirmations_require_csrf(self):
  b,p=self.batch();server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);old=s.PORT;s.PORT=server.server_port;thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();opener=build_opener(ProxyHandler({}));base='http://127.0.0.1:'+str(s.PORT)
  def post(path,data,csrf=True):
   headers={'Content-Type':'application/json'}
   if csrf:headers['X-CSRF-Token']=s.CSRF
   return opener.open(Request(base+'/api/'+path,data=json.dumps(data).encode(),headers=headers),timeout=5)
  try:
   with opener.open(base+b['download_url']) as r:
    self.assertTrue(r.read());receipt=r.headers['X-Download-Receipt']
   self.assertFalse(self.progress(b)['downloaded_at'])
   for path,body in [('batch-downloaded',{'id':b['id'],'receipt':receipt,'saved':True}),('batch-published',{'id':b['id'],'published':False})]:
    with self.assertRaises(HTTPError):post(path,body,False)
   with post('batch-downloaded',{'id':b['id'],'receipt':receipt,'saved':True}) as r:self.assertTrue(json.load(r)['downloaded_at'])
   with opener.open(base+'/api/state') as r:state=json.load(r)
   self.assertTrue(state['batches'][0]['downloaded_at']);self.assertFalse(state['batches'][0]['published_confirmed_at'])
  finally:server.shutdown();server.server_close();thread.join();s.PORT=old

if __name__=='__main__':unittest.main()
