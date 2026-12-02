import importlib.util
import io
import json
import os
from pathlib import Path
import ssl
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

TEMP = tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA'] = TEMP.name
spec = importlib.util.spec_from_file_location('authorization_studio', Path(__file__).parents[1] / 'server.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class WordPressAuthorizationTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            c.execute('DELETE FROM settings')
        s.WP_CREDS.clear(); s.WP_AUTH_FLOWS.clear(); s.WP_CONNECTION_ERRORS.clear()

    def flow(self, site='KUC'):
        return s.start_wordpress_authorization({'site':site, 'remember':False})

    def callback(self, flow, site='https://keepupcooking.com', password='abcd EFGH 1234 ijkl MNOP 6789'):
        return {'state':[flow['state']], 'site_url':[site], 'user_login':['owner'], 'password':[password]}

    def test_loopback_return_url_and_site_specific_setup(self):
        for site, host in [('KUC','keepupcooking.com'),('MW','miawanders.com')]:
            flow = self.flow(site)
            url = urlparse(flow['authorization_url']); params = parse_qs(url.query)
            self.assertEqual(url.hostname, host)
            callback = urlparse(params['success_url'][0])
            self.assertEqual(callback.scheme, 'http')
            self.assertEqual(callback.hostname, '127.0.0.1')
            self.assertEqual(parse_qs(callback.query)['state'][0], flow['state'])
            self.assertEqual(params['app_name'], ['Pin Studio'])
            self.assertNotIn('password', params)

    def test_callback_connects_once_without_retaining_password_in_flow(self):
        flow = self.flow()
        with patch.object(s,'wp_request',return_value={'capabilities':{'upload_files':True},'name':'Owner'}) as remote:
            s.finish_wordpress_authorization(self.callback(flow))
            s.finish_wordpress_authorization(self.callback(flow,password='must-not-replace'))
            self.assertEqual(remote.call_count, 1)
            self.assertEqual(remote.call_args.args[1], 'users/me?context=edit')
        self.assertEqual(s.WP_CREDS['KUC']['password'], 'abcdEFGH1234ijklMNOP6789')
        self.assertEqual(s.wordpress_authorization_status(flow['state'])['status'], 'connected')
        self.assertNotIn('abcd',json.dumps(s.WP_AUTH_FLOWS))
        self.assertNotIn('MW',s.WP_CREDS)

    def test_callback_accepts_wordpress_double_encoded_fields(self):
        flow = self.flow(); query = self.callback(flow, site=quote('https://keepupcooking.com',safe=''))
        query['password'] = [quote('abcd EFGH 1234 ijkl MNOP 6789')]
        with patch.object(s,'wp_request',return_value={'capabilities':{'upload_files':True}}):
            s.finish_wordpress_authorization(query)
        self.assertEqual(s.WP_CREDS['KUC']['password'], 'abcdEFGH1234ijklMNOP6789')

    def test_wrong_site_missing_state_and_expired_callbacks_never_connect(self):
        for site in ('https://miawanders.com','http://keepupcooking.com','https://keepupcooking.com.evil.example'):
            flow = self.flow()
            with patch.object(s,'wp_request') as remote:
                s.finish_wordpress_authorization(self.callback(flow,site=site))
                remote.assert_not_called()
            self.assertEqual(s.wordpress_authorization_status(flow['state'])['status'],'failed')
        flow = self.flow()
        with patch.object(s,'wp_request') as remote:
            s.finish_wordpress_authorization(self.callback({'state':'unknown'}))
            with patch.object(s.time,'monotonic',return_value=s.WP_AUTH_FLOWS[flow['state']]['expires']+1):
                s.finish_wordpress_authorization(self.callback(flow))
                self.assertEqual(s.wordpress_authorization_status(flow['state'])['status'],'expired')
            remote.assert_not_called()

    def test_rejection_cancellation_and_superseded_flows(self):
        flow = self.flow()
        s.finish_wordpress_authorization({'state':[flow['state']], 'success':['false']})
        self.assertEqual(s.wordpress_authorization_status(flow['state'])['status'],'cancelled')
        flow = self.flow(); s.cancel_wordpress_authorization(flow['state'])
        with patch.object(s,'wp_request') as remote:
            s.finish_wordpress_authorization(self.callback(flow)); remote.assert_not_called()
        old = self.flow(); new = self.flow()
        self.assertEqual(s.wordpress_authorization_status(old['state'])['status'],'cancelled')
        self.assertEqual(s.wordpress_authorization_status(new['state'])['status'],'pending')

    def test_actionable_errors_do_not_echo_remote_passwords(self):
        payload=json.dumps({'code':'rest_not_logged_in','message':'private-secret-value'}).encode()
        with patch.object(s,'wp_request',side_effect=HTTPError('https://keepupcooking.com',401,'Unauthorized',{},io.BytesIO(payload))):
            with self.assertRaisesRegex(ValueError,'HTTP 401.*rest_not_logged_in') as error:
                s.connect_wordpress({'site':'KUC','username':'owner','password':'private-secret-value'})
            self.assertNotIn('private-secret-value',str(error.exception))
        with patch.object(s,'wp_request',side_effect=URLError(ssl.SSLCertVerificationError('certificate failed'))):
            with self.assertRaisesRegex(ValueError,'certificate connection problem'):
                s.connect_wordpress({'site':'KUC','username':'owner','password':'private-secret-value'})
        with patch.object(s,'wp_request',side_effect=URLError('network unavailable')):
            with self.assertRaisesRegex(ValueError,'could not reach'):
                s.connect_wordpress({'site':'KUC','username':'owner','password':'private-secret-value'})

    def test_all_pasted_whitespace_is_removed_from_application_password(self):
        with patch.object(s,'wp_request',return_value={'capabilities':{'upload_files':True}}) as remote:
            s.connect_wordpress({'site':'KUC','username':' owner ','password':'abcd\u00a0EFGH\n1234\tijkl MNOP 6789'})
        self.assertEqual(remote.call_args.kwargs['credentials']['password'],'abcdEFGH1234ijklMNOP6789')

    def test_http_handoff_requires_csrf_and_redirects_without_credentials(self):
        server = ThreadingHTTPServer(('127.0.0.1',0),s.Handler); old_port = s.PORT; s.PORT = server.server_port
        threading.Thread(target=server.serve_forever,daemon=True).start()
        opener = build_opener(ProxyHandler({})); base = f'http://127.0.0.1:{s.PORT}'
        def post(csrf):
            request = Request(base+'/api/wp-auth-start',data=b'{"site":"KUC"}',headers={'Content-Type':'application/json','X-CSRF-Token':csrf})
            with opener.open(request) as response:return json.load(response)
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs): return None
        no_redirect = build_opener(ProxyHandler({}),NoRedirect())
        try:
            with self.assertRaises(HTTPError):post('incorrect')
            flow = post(s.CSRF)
            url = base+'/api/wp-auth-callback?'+urlencode({k:v[0] for k,v in self.callback(flow).items()})
            with patch.object(s,'wp_request',return_value={'capabilities':{'upload_files':True}}) as remote:
                with self.assertRaises(HTTPError) as redirect:no_redirect.open(url)
                self.assertEqual(redirect.exception.code,303)
                self.assertEqual(redirect.exception.headers['Location'],'/wordpress-connected')
                self.assertEqual(redirect.exception.headers['Referrer-Policy'],'no-referrer')
                self.assertEqual(remote.call_count,1)
            with opener.open(base+'/wordpress-connected') as response:
                self.assertNotIn('abcd',response.read().decode())
            with opener.open(base+'/api/wp-auth-status?'+urlencode({'state':flow['state']})) as response:
                self.assertEqual(json.load(response)['status'],'connected')
            with opener.open(base+'/api/state') as response:
                self.assertNotIn('abcdEFGH',response.read().decode())
        finally:
            server.shutdown();server.server_close();s.PORT=old_port


if __name__ == '__main__':unittest.main()
