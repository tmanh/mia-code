import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request
from PIL import Image

TEMP=tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('removal_studio',Path(__file__).parents[1]/'server.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)


class PinRemovalTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('pins','articles','article_policies','seasons','export_batches','settings'):
                c.execute('DELETE FROM '+table)
        self.article=s.save_article('KUC','https://keepupcooking.com/recipe/','Recipe','An excerpt','')

    def pin(self,status='draft'):
        pin=s.create_pin(self.article,workflow='csv')
        image=io.BytesIO();Image.new('RGB',(20,30),'green').save(image,'PNG')
        pin.update(image=s.image_save(image.getvalue()),media_url='https://keepupcooking.com/pin.jpg',board_name='Recipes',scheduled_at='2030-07-01T10:00:00Z',status=status)
        with s.db() as c:
            for key in ('image','media_url','board_name','scheduled_at','status'):
                c.execute('UPDATE pins SET '+key+'=? WHERE id=?',(pin[key],pin['id']))
        return pin

    def test_remove_and_restore_preserve_image_and_article(self):
        pin=self.pin('ready');s.remove_pin(pin['id'])
        self.assertFalse(s.pin_state())
        removed=s.one('SELECT * FROM pins');self.assertTrue(removed['removed_at'])
        self.assertEqual(removed['status'],'draft')
        self.assertTrue((s.ASSETS/pin['image']).is_file())
        self.assertEqual(len(s.article_state()),1)
        s.restore_pin(pin['id']);self.assertEqual(len(s.pin_state()),1)
        self.assertEqual(s.pin_state()[0]['status'],'draft')
        s.restore_pin(pin['id']);self.assertEqual(len(s.pin_state()),1)

    def test_remove_stops_local_api_schedule(self):
        pin=self.pin('scheduled')
        with s.db() as c:
            c.execute("UPDATE pins SET workflow='api',board_id='123' WHERE id=?",(pin['id'],))
            c.execute("INSERT INTO settings VALUES('publishing','true')")
        s.remove_pin(pin['id']);s.restore_pin(pin['id'])
        with patch.object(s,'pinterest') as remote:s.publish_due();remote.assert_not_called()
        self.assertEqual(s.pin_state()[0]['status'],'draft')

    def test_publishing_pin_cannot_be_removed(self):
        pin=self.pin('publishing')
        with self.assertRaisesRegex(ValueError,'publishing'):s.remove_pin(pin['id'])
        self.assertFalse(s.one('SELECT * FROM pins')['removed_at'])

    def test_exported_pin_keeps_batch_and_duplicate_protection(self):
        pin=self.pin('ready');batch=s.create_csv_batch('KUC',[pin['id']])
        _,before=s.batch_csv(batch['id']);s.remove_pin(pin['id'])
        _,after=s.batch_csv(batch['id']);self.assertEqual(before,after)
        self.assertEqual(s.one('SELECT * FROM pins')['status'],'exported')
        duplicate=self.pin('ready')
        with self.assertRaisesRegex(ValueError,'already exported'):s.create_csv_batch('KUC',[duplicate['id']])
        s.restore_pin(pin['id'])
        self.assertEqual(s.one('SELECT * FROM pins WHERE id=?',(pin['id'],))['status'],'exported')

    def test_removed_pin_cannot_be_edited_or_hosted(self):
        pin=self.pin();s.remove_pin(pin['id']);removed=s.one('SELECT * FROM pins')
        with self.assertRaisesRegex(ValueError,'Restore'):s.editable_pin(removed)
        with patch.object(s,'http') as remote:
            with self.assertRaisesRegex(ValueError,'Restore'):s.use_public_image(pin['id'],'https://keepupcooking.com/other.jpg')
            remote.assert_not_called()

    def test_restore_does_not_bypass_annual_limit(self):
        pin=self.pin('ready');s.remove_pin(pin['id'])
        self.pin('uploaded');self.pin('uploaded')
        s.save_article_policy({'id':self.article['id'],'limited':True,'annual_limit':2,'season_ids':[]})
        s.restore_pin(pin['id'])
        restored=next(p for p in s.pin_state() if p['id']==pin['id'])
        self.assertEqual(restored['status'],'draft')
        self.assertIn('Limited',restored['csv_error'])

    def test_http_remove_restore_and_csrf(self):
        pin=self.pin();server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        old_port=s.PORT;s.PORT=server.server_port
        threading.Thread(target=server.serve_forever,daemon=True).start()
        opener=build_opener(ProxyHandler({}));base=f'http://localhost:{s.PORT}'
        def post(path,data,csrf=True):
            headers={'Content-Type':'application/json'}
            if csrf:headers['X-CSRF-Token']=s.CSRF
            req=Request(base+'/api/'+path,data=json.dumps(data).encode(),headers=headers)
            with opener.open(req) as response:return json.load(response)
        try:
            with self.assertRaises(HTTPError):post('remove',{'id':pin['id']},False)
            post('remove',{'id':pin['id']});post('remove',{'id':pin['id']})
            with opener.open(base+'/api/state') as response:state=json.load(response)
            self.assertFalse(state['pins']);self.assertEqual(len(state['removed_pins']),1)
            with self.assertRaises(HTTPError):post('save',{'id':pin['id'],'title':'Should not save'})
            with self.assertRaises(HTTPError):post('approve',{'id':pin['id']})
            post('restore',{'id':pin['id']})
            with opener.open(base+'/api/state') as response:state=json.load(response)
            self.assertEqual(len(state['pins']),1);self.assertFalse(state['removed_pins'])
        finally:server.shutdown();server.server_close();s.PORT=old_port

if __name__=='__main__':unittest.main()
