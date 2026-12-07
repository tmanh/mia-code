"""Finished-image imports are atomic, local and safe to retry."""
import base64
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError
from PIL import Image

TEMP=tempfile.TemporaryDirectory();os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('pin_import_studio',Path(__file__).parents[1]/'server.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)


class PinImageImportTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:c.execute('DELETE FROM pins');c.execute('DELETE FROM articles')
        self.article=s.save_article('KUC','https://keepupcooking.com/test-recipe/','Recipe title','Recipe description','')
        raw=io.BytesIO();Image.new('RGB',(90,135),'red').save(raw,'PNG')
        self.payload={'site':'KUC','article':self.article['id'],'data':base64.b64encode(raw.getvalue()).decode(),'title':'My Pin title'}

    def test_import_saves_local_draft_and_clean_webp_without_hosting(self):
        with patch.object(s,'http') as remote,patch.object(s,'wp_request') as wp:
            result=s.import_pin_image(self.payload)
            remote.assert_not_called();wp.assert_not_called()
        self.assertFalse(result['duplicate']);pin=result['pin']
        self.assertEqual(pin['title'],'My Pin title');self.assertEqual(pin['description'],'Recipe description')
        self.assertEqual(pin['link'],self.article['url']);self.assertEqual(pin['site_id'],'KUC')
        self.assertEqual(pin['workflow'],'csv');self.assertEqual(pin['status'],'draft')
        for field in ('media_url','scheduled_at','board_name','alt_text','manual_approved_at'):self.assertEqual(pin[field],'')
        self.assertTrue((s.ASSETS/pin['image']).is_file());path=s.ASSETS/pin['image_webp'];self.assertLessEqual(path.stat().st_size,1_000_000)
        with Image.open(path) as im:self.assertEqual(im.format,'WEBP');self.assertFalse(any(im.info.get(key) for key in ('exif','icc_profile','xmp')))

    def test_invalid_images_and_titles_leave_no_drafts(self):
        for data in ('not base64',base64.b64encode(b'not an image').decode(),''):
            with self.assertRaises((ValueError,OSError)):s.import_pin_image({**self.payload,'data':data})
        for title in ('','x'*101):
            with self.assertRaises(ValueError):s.import_pin_image({**self.payload,'title':title})
        self.assertEqual(s.rows('SELECT * FROM pins'),[])

    def test_wrong_website_is_rejected_before_image_processing(self):
        with patch.object(s,'attach_local_image') as attach:
            with self.assertRaisesRegex(ValueError,'selected website'):s.import_pin_image({**self.payload,'site':'MW'})
            attach.assert_not_called()
        self.assertEqual(s.rows('SELECT * FROM pins'),[])

    def test_duplicate_retry_preserves_locked_pin_and_existing_copy(self):
        first=s.import_pin_image(self.payload)['pin']
        with s.db() as c:c.execute("UPDATE pins SET status='uploaded',media_url='https://example.com/image.webp',title='Original saved title' WHERE id=?",(first['id'],))
        before=s.rows('SELECT * FROM pins')
        result=s.import_pin_image({**self.payload,'title':'Replacement title'})
        self.assertTrue(result['duplicate']);self.assertEqual(result['pin']['id'],first['id'])
        self.assertEqual(s.rows('SELECT * FROM pins'),before)

    def test_removed_artwork_is_not_recreated(self):
        first=s.import_pin_image(self.payload)['pin']
        with s.db() as c:c.execute("UPDATE pins SET removed_at='2026-12-01T00:00:00+00:00' WHERE id=?",(first['id'],))
        self.assertTrue(s.import_pin_image(self.payload)['duplicate']);self.assertEqual(len(s.rows('SELECT * FROM pins')),1)

    def test_duplicate_detection_is_per_website(self):
        s.import_pin_image(self.payload)
        article=s.save_article('MW','https://miawanders.com/test-article/','Travel','Travel description','')
        result=s.import_pin_image({**self.payload,'site':'MW','article':article['id']})
        self.assertFalse(result['duplicate']);self.assertEqual(len(s.rows('SELECT * FROM pins')),2)

    def test_concurrent_retries_create_one_record(self):
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(s.import_pin_image,[self.payload,self.payload]))
        self.assertEqual(sum(not result['duplicate'] for result in results),1)
        self.assertEqual(len(s.rows('SELECT * FROM pins')),1)

    def test_http_endpoint_requires_csrf_and_module_is_served(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);old_port=s.PORT;s.PORT=server.server_port
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();opener=build_opener(ProxyHandler({}))
        try:
            def request(token):return Request(f'http://localhost:{s.PORT}/api/import-pin-image',data=json.dumps(self.payload).encode(),headers={'Content-Type':'application/json','X-CSRF-Token':token})
            with self.assertRaises(HTTPError):opener.open(request('wrong'))
            self.assertEqual(s.rows('SELECT * FROM pins'),[])
            with opener.open(request(s.CSRF)) as r:self.assertFalse(json.load(r)['duplicate'])
            with opener.open(f'http://localhost:{s.PORT}/pin_import.js?v=test') as r:self.assertEqual(r.read(),(s.ROOT/'static/pin_import.js').read_bytes())
        finally:server.shutdown();server.server_close();s.PORT=old_port

if __name__=='__main__':unittest.main()
