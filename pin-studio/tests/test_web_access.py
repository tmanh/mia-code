import base64
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import build_opener, ProxyHandler, Request

TEMP = tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA'] = TEMP.name
spec = importlib.util.spec_from_file_location('web_studio', Path(__file__).parents[1] / 'server.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)
WebAccess = s.WebAccess
PASSWORD = 'a-long-test-password-123456'


def credentials(username='studio', password=PASSWORD):
    return 'Basic ' + base64.b64encode(f'{username}:{password}'.encode()).decode()


class WebConfigurationTests(unittest.TestCase):
    def test_local_default_stays_on_loopback(self):
        web = WebAccess({})
        self.assertEqual(web.bind, '127.0.0.1')
        self.assertFalse(web.required)
        self.assertTrue(web.allows_host('localhost:8765', 8765))
        self.assertFalse(web.allows_host('evil.example', 8765))

    def test_remote_startup_requires_https_and_a_strong_password(self):
        for env in (
            {'PIN_STUDIO_BIND': '0.0.0.0'},
            {'PIN_STUDIO_PUBLIC_URL': 'https://pins.example'},
            {'PIN_STUDIO_PUBLIC_URL': 'https://pins.example', 'PIN_STUDIO_PASSWORD': 'short'},
        ):
            with self.assertRaises(ValueError):
                WebAccess(env)
        for url in ('http://pins.example', 'https://pins.example/path', 'https://user@pins.example',
                    'https://pins.example?query=1', 'https://pins.example#fragment'):
            with self.assertRaises(ValueError):
                WebAccess({'PIN_STUDIO_PUBLIC_URL': url, 'PIN_STUDIO_PASSWORD': PASSWORD})

    def test_render_address_and_explicit_custom_domain(self):
        web = WebAccess({'RENDER_EXTERNAL_URL': 'https://pins.onrender.com', 'PIN_STUDIO_PASSWORD': PASSWORD})
        self.assertTrue(web.allows_host('pins.onrender.com', 8765))
        self.assertFalse(web.allows_host('pins.onrender.com.evil.example', 8765))
        web = WebAccess({'RENDER_EXTERNAL_URL': 'https://pins.onrender.com',
                         'PIN_STUDIO_PUBLIC_URL': 'https://custom.example/', 'PIN_STUDIO_PASSWORD': PASSWORD})
        self.assertEqual(web.public_url, 'https://custom.example')
        self.assertTrue(web.allows_host('custom.example', 8765))

    def test_authentication_handles_bad_headers_and_unicode(self):
        web = WebAccess({'PIN_STUDIO_PASSWORD': PASSWORD})
        for header in (None, '', 'Bearer token', 'Basic !!', 'Basic', credentials(password='incorrect'),
                       credentials(username='someone-else')):
            self.assertFalse(web.authenticated(header))
        self.assertTrue(web.authenticated(credentials()))
        web = WebAccess({'PIN_STUDIO_USERNAME': 'Mía', 'PIN_STUDIO_PASSWORD': PASSWORD})
        self.assertTrue(web.authenticated(credentials(username='Mía')))


class HostedWorkspaceTests(unittest.TestCase):
    def setUp(self):
        s.init()
        self.web = patch.object(s, 'WEB', WebAccess({'PIN_STUDIO_PUBLIC_URL': 'https://pins.example',
                                                   'PIN_STUDIO_PASSWORD': PASSWORD}))
        self.web.start()
        self.addCleanup(self.web.stop)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        self.port = patch.object(s, 'PORT', self.server.server_port)
        self.port.start()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.opener = build_opener(ProxyHandler({}))
        self.base = f'http://127.0.0.1:{s.PORT}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.port.stop()

    def request(self, path, auth=None, data=None, extra=None):
        headers = {'Host': 'pins.example', **(extra or {})}
        if auth is not None:
            headers['Authorization'] = auth
        if data is not None:
            headers['Content-Type'] = 'application/json'
        request = Request(self.base + path, headers=headers,
                          data=None if data is None else json.dumps(data).encode())
        return self.opener.open(request, timeout=5)

    def test_gui_library_assets_and_callback_require_sign_in(self):
        for path in ('/', '/app.js', '/style.css', '/api/state', '/images/private.webp',
                     '/api/export', '/api/batch-csv?id=private', '/api/wp-auth-callback?state=private'):
            with self.assertRaises(HTTPError) as error:
                self.request(path)
            self.assertEqual(error.exception.code, 401, path)
            self.assertIn('Basic realm="Pin Studio"', error.exception.headers['WWW-Authenticate'])
            self.assertNotIn(PASSWORD, error.exception.read().decode())
        with self.request('/', credentials()) as response:
            self.assertIn('Pin Studio', response.read().decode())

    def test_health_is_public_but_only_returns_health(self):
        with self.request('/healthz', extra={'Host': 'internal-health-check'}) as response:
            self.assertEqual(json.load(response), {'ok': True})

    def test_password_does_not_bypass_csrf_or_host_checks(self):
        with self.assertRaises(HTTPError) as error:
            self.request('/api/site', data={'name': 'Blocked', 'url': 'https://blocked.example'},
                         extra={'X-CSRF-Token': s.CSRF})
        self.assertEqual(error.exception.code, 401)
        with self.assertRaises(HTTPError) as error:
            self.request('/api/site', credentials(), {'name': 'Blocked', 'url': 'https://blocked.example'})
        self.assertEqual(error.exception.code, 400)
        self.assertFalse(s.rows('SELECT id FROM sites WHERE url=?', ('https://blocked.example',)))
        with self.assertRaises(HTTPError) as error:
            self.request('/api/state', credentials(), extra={'Host': 'evil.example',
                                                           'X-Forwarded-Host': 'pins.example'})
        self.assertEqual(error.exception.code, 400)

    def test_two_browsers_read_the_same_saved_library(self):
        with self.request('/api/state', credentials()) as response:
            first = json.load(response)
        with self.request('/api/site', credentials(), {'name': 'Shared', 'url': 'https://shared.example'},
                          {'X-CSRF-Token': first['csrf']}) as response:
            site = json.load(response)
        try:
            # A second client needs only the URL and workspace login, not local data.
            with self.request('/api/state', credentials()) as response:
                second = json.load(response)
            self.assertIn(site['id'], [row['id'] for row in second['sites']])
            self.assertNotIn(PASSWORD, json.dumps(second))
        finally:
            with s.db() as connection:
                connection.execute('DELETE FROM sites WHERE id=?', (site['id'],))

    def test_wordpress_returns_to_the_hosted_gui(self):
        flow = s.start_wordpress_authorization({'site': 'KUC', 'remember': False})
        query = parse_qs(urlsplit(flow['authorization_url']).query)
        callback = urlsplit(query['success_url'][0])
        self.assertEqual(callback.scheme, 'https')
        self.assertEqual(callback.netloc, 'pins.example')
        self.assertEqual(callback.path, '/api/wp-auth-callback')
        self.assertEqual(parse_qs(callback.query)['state'], [flow['state']])


if __name__ == '__main__':
    unittest.main()
