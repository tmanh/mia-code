"""Incremental WordPress imports preserve saved articles and request missing posts only."""
import importlib.util
import io
import json
import os
import re
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import build_opener, ProxyHandler, Request
from http.server import ThreadingHTTPServer

TEMP = tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA'] = TEMP.name
spec = importlib.util.spec_from_file_location('new_article_studio', Path(__file__).parents[1] / 'server.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


def post(n, host='keepupcooking.com'):
    return {'id':n, 'link':f'https://{host}/recipe-{n}/',
            'title':{'rendered':f'Recipe {n}'}, 'excerpt':{'rendered':'<p>A recipe</p>'},
            '_embedded':{'wp:featuredmedia':[{'source_url':f'https://{host}/photo-{n}.jpg'}]}}


def response(posts, headers=None):
    return json.dumps(posts).encode(), headers or {}


def query(remote):
    return parse_qs(urlparse(remote.call_args.args[0]).query)


class NewArticleImportTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('articles','wordpress_article_ids','article_policies','seasons','pins'):
                c.execute('DELETE FROM '+table)
            c.execute("DELETE FROM settings WHERE key LIKE 'wordpress-new-index:%'")

    def existing(self, n=10, site='KUC', host='keepupcooking.com'):
        return s.save_article(site, f'https://{host}/recipe-{n}/', 'My saved title', 'My description', 'https://example.com/my-photo.jpg')

    def test_bootstrap_then_import_preserves_existing_article_and_rules(self):
        a=self.existing()
        with s.db() as c:
            c.execute("INSERT INTO article_policies(article_id,limited,annual_limit,season_ids) VALUES(?,1,2,'[\"winter\"]')", (a['id'],))
        policy=s.rows('SELECT * FROM article_policies')
        with patch.object(s,'http',return_value=response([{'id':10,'link':a['url']},{'id':11,'link':post(11)['link']}])) as remote:
            index=s.import_new_wordpress('KUC')
            q=query(remote)
            self.assertEqual(q['_fields'],['id,link']);self.assertNotIn('_embed',q)
            self.assertEqual(q['per_page'],['100'])
        self.assertEqual(index['missing_ids'],[11]);self.assertTrue(index['index_done'])
        self.assertEqual(s.rows('SELECT * FROM articles'),[a])
        with patch.object(s,'http',return_value=response([post(11)])) as remote:
            added=s.import_new_wordpress('KUC',include_ids=index['missing_ids'])
            self.assertEqual(query(remote)['include'],['11'])
        self.assertEqual(len(added['articles']),1)
        self.assertEqual(added['articles'][0]['image_url'],post(11)['_embedded']['wp:featuredmedia'][0]['source_url'])
        self.assertEqual(s.one('SELECT * FROM articles WHERE id=?',(a['id'],)),a)
        self.assertEqual(s.rows('SELECT * FROM article_policies'),policy)
        with patch.object(s,'http',return_value=response([])) as remote:
            self.assertTrue(s.import_new_wordpress('KUC')['done'])
            self.assertEqual(query(remote)['exclude'],['10,11'])
            self.assertNotEqual(query(remote)['_fields'],['id,link'])

    def test_shrinking_results_always_use_first_page_and_find_old_posts(self):
        with patch.object(s,'http',return_value=response([post(n) for n in range(100,130)],{'X-WP-Total':'31'})):
            first=s.import_new_wordpress('KUC')
        self.assertFalse(first['done'])
        with patch.object(s,'http',return_value=response([post(1)],{'X-WP-Total':'1'})) as remote:
            last=s.import_new_wordpress('KUC')
            self.assertEqual(query(remote)['page'],['1'])
            self.assertEqual(len(query(remote)['exclude'][0].split(',')),30)
        self.assertTrue(last['done']);self.assertEqual(len(s.rows('SELECT * FROM articles')),31)

    def test_canonical_url_retry_does_not_replace_saved_metadata(self):
        a=self.existing();p=post(10);p['link']='http://www.keepupcooking.com/recipe-10?utm_source=pinterest'
        with patch.object(s,'http',return_value=response([p])):
            result=s.import_new_wordpress('KUC',include_ids=[10])
        self.assertEqual(result['articles'],[]);self.assertEqual(result['skipped'],1)
        self.assertEqual(s.rows('SELECT * FROM articles'),[a])

    def test_index_remains_an_index_after_known_articles_are_all_mapped(self):
        self.existing(1)
        with patch.object(s,'http',return_value=response([{'id':n,'link':post(n)['link']} for n in range(1,101)],{'X-WP-TotalPages':'2'})):
            self.assertFalse(s.import_new_wordpress('KUC')['index_done'])
        with patch.object(s,'http',return_value=response([{'id':101,'link':post(101)['link']}])) as remote:
            last=s.import_new_wordpress('KUC',page=2)
            self.assertEqual(query(remote)['_fields'],['id,link'])
        self.assertTrue(last['index_done']);self.assertEqual(last['missing_ids'],[101])
        self.assertEqual(len(s.rows('SELECT * FROM articles')),1)

    def test_large_exclusion_falls_back_to_lightweight_index(self):
        a=self.existing()
        with s.db() as c:
            c.executemany('INSERT INTO wordpress_article_ids VALUES(?,?,?)',[('KUC',n,a['id']) for n in range(1,1800)])
            c.execute("INSERT INTO settings VALUES('wordpress-new-index:KUC','true')")
        with patch.object(s,'http',return_value=response([{'id':1800,'link':post(1800)['link']}])) as remote:
            result=s.import_new_wordpress('KUC')
            self.assertEqual(query(remote)['_fields'],['id,link'])
            self.assertLess(len(remote.call_args.args[0]),6000)
        self.assertEqual(result['missing_ids'],[1800])

    def test_remote_exclusion_ignored_stops_without_refreshing(self):
        a=self.existing();s.remember_wordpress_article('KUC',10,a['id'])
        with patch.object(s,'http',return_value=response([post(10)])):
            with self.assertRaisesRegex(ValueError,'did not exclude'):
                s.import_new_wordpress('KUC')
        self.assertEqual(s.rows('SELECT * FROM articles'),[a])

    def test_failure_after_saved_post_can_retry_safely(self):
        with patch.object(s,'http',return_value=response([post(1),{'id':2}])):
            with self.assertRaises(KeyError):s.import_new_wordpress('KUC')
        saved=s.rows('SELECT * FROM articles');self.assertEqual(len(saved),1)
        with patch.object(s,'http',return_value=response([post(1),post(2)])):
            result=s.import_new_wordpress('KUC',include_ids=[1,2])
        self.assertEqual(len(result['articles']),1)
        self.assertEqual(s.one('SELECT * FROM articles WHERE id=?',(saved[0]['id'],)),saved[0])

    def test_site_isolation_and_cross_site_rejection(self):
        a=self.existing();s.remember_wordpress_article('KUC',10,a['id'])
        with patch.object(s,'http',return_value=response([post(10,'miawanders.com')])) as remote:
            result=s.import_new_wordpress('MW')
            self.assertNotIn('exclude',query(remote))
            self.assertEqual(result['articles'][0]['site_id'],'MW')
        with patch.object(s,'http',return_value=response([post(11,'example.com')])):
            with self.assertRaisesRegex(ValueError,'different website'):s.import_new_wordpress('KUC',include_ids=[11])

    def test_end_page_error_is_not_confused_with_other_errors(self):
        self.existing()
        def error(code):return HTTPError('https://keepupcooking.com',400,'Bad request',{},io.BytesIO(json.dumps({'code':code}).encode()))
        with patch.object(s,'http',side_effect=error('rest_post_invalid_page_number')):
            self.assertTrue(s.import_new_wordpress('KUC',page=2)['index_done'])
        with patch.object(s,'http',side_effect=error('rest_forbidden')):
            with self.assertRaises(HTTPError):s.import_new_wordpress('KUC',page=2)

    def test_invalid_include_lists_rejected_before_fetch(self):
        for ids in ([],[0],['10'],[True],list(range(1,32)),10):
            with patch.object(s,'http') as remote:
                with self.assertRaises(ValueError):s.import_new_wordpress('KUC',include_ids=ids)
                remote.assert_not_called()

    def test_full_refresh_records_ids_and_still_refreshes(self):
        a=self.existing()
        with patch.object(s,'http',return_value=response([post(10)])):
            s.import_wp('KUC',1,with_progress=True)
        self.assertEqual(s.rows('SELECT * FROM wordpress_article_ids'),[{'site_id':'KUC','post_id':10,'article_id':a['id']}])
        self.assertEqual(s.one('SELECT title FROM articles')['title'],'Recipe 10')

    def test_http_endpoint_requires_csrf(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        old_port=s.PORT;s.PORT=server.server_port
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        opener=build_opener(ProxyHandler({}))
        try:
            with opener.open(f'http://localhost:{s.PORT}/?v='+s.APP_VERSION) as r:
                document=r.read().decode()
                self.assertEqual(r.headers['Cache-Control'],'no-store')
            self.assertIn('id="import-new"',document)
            self.assertIn('name="pin-studio-version" content="'+s.APP_VERSION+'"',document)
            assets=re.findall(r'(?:src|href)="(/(?:[\w_]+\.js|style\.css)\?v=[0-9a-f]{12})"',document)
            self.assertEqual(len(assets),6)
            for asset in assets:
                with opener.open(f'http://localhost:{s.PORT}'+asset) as r:
                    self.assertEqual(r.read(),(s.ROOT/'static'/urlparse(asset).path[1:]).read_bytes())
            def request(token):
                return Request(f'http://localhost:{s.PORT}/api/import-wp-new',data=json.dumps({'site':'KUC'}).encode(),headers={'Content-Type':'application/json','X-CSRF-Token':token})
            with patch.object(s,'http',return_value=response([post(1)])) as remote:
                with self.assertRaises(HTTPError):opener.open(request('wrong'))
                remote.assert_not_called()
                with opener.open(request(s.CSRF)) as r:result=json.load(r)
            self.assertEqual(len(result['articles']),1)
        finally:server.shutdown();server.server_close();s.PORT=old_port

if __name__=='__main__':unittest.main()
