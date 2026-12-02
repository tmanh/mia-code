import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request
from http.server import ThreadingHTTPServer

TEMP = tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA'] = TEMP.name
spec = importlib.util.spec_from_file_location('studio', Path(__file__).parents[1] / 'server.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class BulkImportTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            c.execute('DELETE FROM articles')

    def posts(self, start, count):
        return [{'id':n, 'link':f'https://keepupcooking.com/recipe-{n}/',
                 'title':{'rendered':f'Recipe {n}'}, 'excerpt':{'rendered':'A recipe'},
                 '_embedded':{'wp:featuredmedia':[]}} for n in range(start, start+count)]

    def test_pagination_and_repeat_is_safe(self):
        first = (json.dumps(self.posts(1,30)).encode(), {'X-WP-TotalPages':'2','X-WP-Total':'31'})
        last = (json.dumps(self.posts(31,1)).encode(), {'x-wp-totalpages':'2','x-wp-total':'31'})
        with patch.object(s,'http',side_effect=[first,last,first]) as remote:
            a=s.import_wp('KUC',1,with_progress=True)
            b=s.import_wp('KUC',2,with_progress=True)
            self.assertFalse(a['done']); self.assertTrue(b['done'])
            self.assertEqual(a['total_articles'],31)
            self.assertIn('orderby=id',remote.call_args.args[0])
            again=s.import_wp('KUC',1,with_progress=True)
            self.assertEqual(a['articles'][0]['id'],again['articles'][0]['id'])
        self.assertEqual(len(s.rows('SELECT * FROM articles')),31)

    def test_empty_site(self):
        with patch.object(s,'http',return_value=(b'[]',{})):
            result=s.import_wp('KUC',1,with_progress=True)
        self.assertTrue(result['done']); self.assertIsNone(result['total_articles'])

    def test_missing_headers(self):
        with patch.object(s,'http',return_value=(json.dumps(self.posts(1,30)).encode(),{})):
            self.assertFalse(s.import_wp('KUC',1,with_progress=True)['done'])
        with patch.object(s,'http',return_value=(json.dumps(self.posts(31,2)).encode(),{})):
            self.assertTrue(s.import_wp('KUC',2,with_progress=True)['done'])

    def test_only_end_of_pages_is_success(self):
        def error(code):
            return HTTPError('https://keepupcooking.com',400,'Bad request',{},io.BytesIO(json.dumps({'code':code}).encode()))
        with patch.object(s,'http',side_effect=error('rest_post_invalid_page_number')):
            self.assertTrue(s.import_wp('KUC',2,with_progress=True)['done'])
        for failure in [error('rest_forbidden'),TimeoutError()]:
            with patch.object(s,'http',side_effect=failure):
                with self.assertRaises(type(failure)):
                    s.import_wp('KUC',2,with_progress=True)

    def test_legacy_single_page_import(self):
        with patch.object(s,'http',return_value=json.dumps(self.posts(1,1)).encode()):
            result=s.import_wp('KUC',1)
        self.assertIsInstance(result,list); self.assertEqual(len(result),1)

    def test_real_http_header_capture(self):
        response=io.BytesIO(b'[]'); response.headers={'X-WP-Total':'0'}
        with patch.object(s,'urlopen',return_value=response):
            raw,headers=s.http('https://example.com',include_headers=True)
        self.assertEqual(raw,b'[]'); self.assertEqual(headers['X-WP-Total'],'0')

    def test_http_endpoint(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        old_port=s.PORT;s.PORT=server.server_port
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        opener=build_opener(ProxyHandler({}))
        try:
            request=Request(f'http://localhost:{s.PORT}/api/import-wp-page',
                            data=json.dumps({'site':'KUC','page':1}).encode(),
                            headers={'Content-Type':'application/json','X-CSRF-Token':s.CSRF})
            with patch.object(s,'http',return_value=(json.dumps(self.posts(1,1)).encode(),{'X-WP-TotalPages':'1','X-WP-Total':'1'})):
                with opener.open(request) as r: result=json.load(r)
            self.assertTrue(result['done']); self.assertEqual(result['total_articles'],1)
            self.assertEqual(len(s.rows('SELECT * FROM articles')),1)
        finally:
            server.shutdown();server.server_close();s.PORT=old_port

if __name__=='__main__':unittest.main()
