import base64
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

TEMP = tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA'] = TEMP.name
spec = importlib.util.spec_from_file_location('manual_studio', Path(__file__).parents[1] / 'server.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class ManualHostingTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('pins', 'articles', 'settings', 'hosted_images', 'export_batches', 'article_policies', 'seasons'):
                c.execute('DELETE FROM ' + table)
        s.WP_CREDS.clear()
        s.WP_CONNECTION_ERRORS.clear()
        self.article = s.save_article('KUC', 'https://keepupcooking.com/recipe/', 'Recipe', 'Recipe details', '')
        raw = io.BytesIO()
        Image.new('RGB', (100, 150), '#557744').save(raw, 'WEBP')
        self.raw = raw.getvalue()

    def store(self, pin):
        with s.db() as c:
            fields = [k for k in pin if k != 'id']
            c.execute('UPDATE pins SET '+','.join(k+'=?' for k in fields)+' WHERE id=?', [pin[k] for k in fields]+[pin['id']])

    def pin(self):
        pin = s.create_pin(self.article, workflow='csv')
        s.attach_local_image(pin, self.raw)
        pin.update(board_name='Recipes', scheduled_at='2035-12-02T18:00:00+00:00')
        self.store(pin)
        return pin

    def remote(self, site, path, *args, **kwargs):
        if path == 'users/me?context=edit':
            return {'name': 'Owner', 'capabilities': {'upload_files': True}}
        if kwargs.get('method') == 'DELETE':
            return {'deleted': True}
        self.assertTrue(path.startswith('media?'))
        self.assertEqual(args[1]['Content-Type'], 'image/webp')
        self.assertEqual(args[0], self.raw)
        return {'id': 42, 'source_url': 'https://keepupcooking.com/uploads/test.webp'}

    def test_webp_stays_local_and_metadata_free(self):
        with patch.object(s, 'wp_request') as remote:
            pin = self.pin()
            self.assertEqual((s.ASSETS/pin['image_webp']).read_bytes(), self.raw)
            self.assertEqual(pin['media_url'], '')
            self.assertEqual(pin['status'], 'draft')
            remote.assert_not_called()
        raw = io.BytesIO()
        Image.new('RGB', (100,150), 'blue').save(raw, 'WEBP', xmp=b'<test>metadata</test>')
        name = s.image_webp_save(raw.getvalue())
        with Image.open(s.ASSETS/name) as image:
            self.assertFalse(image.info.get('xmp'))

    def test_approval_uploads_before_becoming_approved_and_can_export(self):
        pin = self.pin()
        def upload(*args, **kwargs):
            self.assertEqual(s.one('SELECT status FROM pins')['status'], 'draft')
            return self.remote(*args, **kwargs)
        with patch.object(s, 'wp_request', side_effect=upload) as remote:
            approved = s.approve_pin(pin['id'])
            again = s.approve_pin(pin['id'])
        self.assertEqual(remote.call_count, 1)
        self.assertEqual(approved['status'], 'ready')
        self.assertEqual(again['media_url'], approved['media_url'])
        self.assertEqual(s.create_csv_batch('KUC', [pin['id']])['count'], 1)

    def test_approval_validates_before_upload(self):
        pin = self.pin()
        invalid = [('board_name', ''), ('scheduled_at', ''), ('title', ''), ('description', 'x'*501)]
        for field, value in invalid:
            with self.subTest(field=field), patch.object(s, 'wp_request') as remote:
                changed = dict(pin); changed[field] = value; self.store(changed)
                with self.assertRaises(ValueError): s.approve_pin(pin['id'])
                remote.assert_not_called()
                self.assertEqual(s.one('SELECT status FROM pins')['status'], 'draft')

    def test_approval_failure_stays_draft_and_retry_succeeds(self):
        pin = self.pin()
        with patch.object(s, 'wp_request', side_effect=ValueError('Upload failed')):
            with self.assertRaisesRegex(ValueError, 'Upload failed'): s.approve_pin(pin['id'])
        saved = s.one('SELECT * FROM pins')
        self.assertEqual(saved['status'], 'draft')
        self.assertEqual(saved['media_url'], '')
        with patch.object(s, 'wp_request', side_effect=self.remote):
            self.assertEqual(s.approve_pin(pin['id'])['status'], 'ready')

    def test_approval_uses_existing_public_url(self):
        pin = self.pin(); pin['media_url'] = 'https://keepupcooking.com/uploads/existing.webp'; self.store(pin)
        with patch.object(s, 'wp_request') as remote:
            approved = s.approve_pin(pin['id'])
            remote.assert_not_called()
        self.assertEqual(approved['media_url'], pin['media_url'])
        self.assertEqual(approved['status'], 'ready')

    def test_approval_blocks_duplicate_removed_and_locked_pins_before_upload(self):
        pin = self.pin(); other = self.pin(); other['status'] = 'ready'; self.store(other)
        with patch.object(s, 'wp_request') as remote:
            with self.assertRaisesRegex(ValueError, 'already approved'): s.approve_pin(pin['id'])
            for status, removed in [('draft', '2035-01-01'), ('exported', ''), ('published', '')]:
                pin.update(status=status, removed_at=removed); self.store(pin)
                with self.assertRaises(ValueError): s.approve_pin(pin['id'])
            remote.assert_not_called()

    def test_simultaneous_approvals_upload_once(self):
        from concurrent.futures import ThreadPoolExecutor
        pin = self.pin()
        with patch.object(s, 'wp_request', side_effect=self.remote) as remote:
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(s.approve_pin, [pin['id'], pin['id']]))
        self.assertEqual(remote.call_count, 1)
        self.assertTrue(all(result['status'] == 'ready' for result in results))

    def test_remember_restore_and_forget_without_plaintext_storage(self):
        saved = {}
        def keychain(site, operation, credentials=None):
            if operation == 'save': saved[site] = dict(credentials)
            elif operation == 'delete': saved.pop(site, None)
            else: return saved.get(site)
        with patch.object(s, 'keychain_credentials', side_effect=keychain), patch.object(s, 'wp_request', side_effect=self.remote) as remote:
            result = s.connect_wordpress({'site':'KUC','username':'owner','password':'private-test-password','remember':True})
            self.assertTrue(result['remembered'])
            self.assertEqual(remote.call_count, 1)
            self.assertNotIn('private-test-password', json.dumps(s.rows('SELECT * FROM settings')))
            s.WP_CREDS.clear()
            s.restore_wordpress_connections()
            self.assertEqual(s.WP_CREDS['KUC']['password'], 'private-test-password')
            self.assertNotIn('MW', s.WP_CREDS)
            s.disconnect_wordpress('KUC')
            self.assertFalse(saved)
            self.assertFalse(s.remembered_wordpress()['KUC'])
            s.restore_wordpress_connections()
            self.assertNotIn('KUC', s.WP_CREDS)

    def test_keychain_failure_keeps_session_connected(self):
        with patch.object(s, 'keychain_credentials', side_effect=ValueError('Keychain unavailable')), patch.object(s, 'wp_request', side_effect=self.remote):
            result = s.connect_wordpress({'site':'KUC','username':'owner','password':'private-test-password','remember':True})
        self.assertIn('KUC', s.WP_CREDS)
        self.assertFalse(result['remembered'])
        self.assertEqual(result['warning'], 'Keychain unavailable')

    def test_remove_preserves_artwork_and_clears_all_draft_references(self):
        first = self.pin(); second = self.pin()
        with patch.object(s, 'wp_request', side_effect=self.remote) as remote:
            s.upload_wordpress_image(first['id'])
            s.upload_wordpress_image(second['id'])
            self.assertEqual(remote.call_count, 1)
            self.assertTrue(all(p['wp_upload_owned'] for p in s.pin_state()))
            s.remove_wordpress_image(first['id'])
            self.assertEqual(remote.call_count, 2)
            self.assertEqual(remote.call_args.kwargs['method'], 'DELETE')
        for pin in s.pin_state():
            self.assertFalse(pin['media_url'])
            self.assertTrue((s.ASSETS/pin['image']).is_file())
            self.assertTrue((s.ASSETS/pin['image_webp']).is_file())
        self.assertFalse(s.rows('SELECT * FROM hosted_images'))

    def test_cannot_remove_image_used_in_exported_or_uncertain_pin(self):
        first = self.pin(); second = self.pin()
        with patch.object(s, 'wp_request', side_effect=self.remote):
            first = s.upload_wordpress_image(first['id'])
            second = s.upload_wordpress_image(second['id'])
        for status in ('exported','uploaded','published','scheduled','uncertain'):
            second['status'] = status; self.store(second)
            with patch.object(s, 'wp_request') as remote:
                with self.assertRaisesRegex(ValueError, 'Keep it online'):
                    s.remove_wordpress_image(first['id'])
                remote.assert_not_called()

    def test_cannot_delete_media_hosted_outside_app(self):
        pin = self.pin(); pin['media_url'] = 'https://keepupcooking.com/external.webp'; self.store(pin)
        with patch.object(s, 'wp_request') as remote:
            with self.assertRaisesRegex(ValueError, 'Only images uploaded by Pin Studio'):
                s.remove_wordpress_image(pin['id'])
            remote.assert_not_called()

    def test_replacing_owned_upload_requires_removal_first(self):
        pin = self.pin()
        with patch.object(s, 'wp_request', side_effect=self.remote): pin = s.upload_wordpress_image(pin['id'])
        with patch.object(s, 'http') as download:
            with self.assertRaisesRegex(ValueError, 'before replacing'):
                s.use_public_image(pin['id'], 'https://keepupcooking.com/another.webp')
            download.assert_not_called()
        with self.assertRaisesRegex(ValueError, 'before replacing'):
            s.protect_hosted_image_change(pin)
        with patch.object(s, 'wp_request', side_effect=self.remote): pin = s.remove_wordpress_image(pin['id'])
        s.protect_hosted_image_change(pin)
        s.attach_local_image(pin, self.raw)
        self.assertFalse(pin['media_url'])

    def test_failed_delete_keeps_public_url(self):
        pin = self.pin()
        with patch.object(s, 'wp_request', side_effect=self.remote): pin = s.upload_wordpress_image(pin['id'])
        with patch.object(s, 'wp_request', return_value={'deleted':False}):
            with self.assertRaisesRegex(ValueError, 'did not confirm'): s.remove_wordpress_image(pin['id'])
        self.assertEqual(s.one('SELECT media_url FROM pins')['media_url'], pin['media_url'])

    def test_http_upload_is_explicit_idempotent_and_private(self):
        server = ThreadingHTTPServer(('127.0.0.1',0), s.Handler)
        old_port = s.PORT; s.PORT = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        opener = build_opener(ProxyHandler({})); base = f'http://localhost:{s.PORT}'
        def post(path, payload):
            request = Request(base+'/api/'+path, data=json.dumps(payload).encode(), headers={'Content-Type':'application/json','X-CSRF-Token':s.CSRF})
            with opener.open(request) as response: return json.load(response)
        try:
            with patch.object(s, 'wp_request', side_effect=self.remote) as remote:
                pin = post('create', {'article':self.article['id']})
                pin = post('image', {'id':pin['id'],'data':base64.b64encode(self.raw).decode()})
                post('save', {'id':pin['id'],'board_name':'Recipes','scheduled_local':'2035-12-02T13:00'})
                remote.assert_not_called()
                post('wp-connect', {'site':'KUC','username':'owner','password':'never-expose-this'})
                self.assertEqual(remote.call_count, 1)
                with opener.open(base+'/api/state') as response: state = response.read().decode()
                self.assertNotIn('never-expose-this', state)
                post('save', {'id':pin['id'],'title':'Reviewed recipe'})
                self.assertEqual(remote.call_count, 1)
                uploaded = post('approve', {'id':pin['id']})
                self.assertEqual(uploaded['status'], 'ready')
                again = post('approve', {'id':pin['id']})
                self.assertEqual(remote.call_count, 2)
                self.assertEqual(uploaded['media_url'], again['media_url'])
                post('approve', {'id':pin['id']})
                self.assertEqual(remote.call_count, 2)
                with opener.open(base+'/images/'+uploaded['image_webp']) as response:
                    self.assertEqual(response.headers.get_content_type(), 'image/webp')
                    self.assertEqual(response.read(), self.raw)
                post('wp-remove-image', {'id':pin['id']})
                self.assertEqual(remote.call_count, 3)
        finally:
            server.shutdown(); server.server_close(); s.PORT = old_port

    def test_revoked_credentials_offer_reconnection(self):
        pin = self.pin(); s.WP_CREDS['KUC'] = {'username':'owner','password':'revoked'}
        with patch.object(s, 'wp_request', side_effect=HTTPError('https://keepupcooking.com',401,'Unauthorized',{},None)):
            with self.assertRaisesRegex(ValueError, 'Reconnect WordPress'): s.upload_wordpress_image(pin['id'])
        self.assertNotIn('KUC', s.WP_CREDS)
        self.assertFalse(s.one('SELECT media_url FROM pins')['media_url'])


if __name__ == '__main__': unittest.main()
