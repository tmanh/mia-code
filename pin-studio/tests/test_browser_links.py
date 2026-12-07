"""The upload shortcut addresses the foreground browser and never the default."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError

TEMP=tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('browser_link_studio',Path(__file__).parents[1]/'server.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)


def outputs(bundle='com.google.Chrome'):
    return [SimpleNamespace(stdout='ASN:0x0-0x1234:\n'),
            SimpleNamespace(stdout='"CFBundleIdentifier"="'+bundle+'"\n'),
            SimpleNamespace(stdout='')]


class BrowserLinkTests(unittest.TestCase):
    def test_chrome_is_addressed_explicitly_without_default_browser(self):
        with patch.object(s.sys,'platform','darwin'),patch('subprocess.run',side_effect=outputs()) as run:
            self.assertEqual(s.open_pinterest_upload(),{'opened':True,'browser':'Chrome'})
        self.assertEqual(run.call_args.args[0],['/usr/bin/open','-b','com.google.Chrome',s.PINTEREST_UPLOAD_URL])
        self.assertFalse(any(c.kwargs.get('shell') for c in run.call_args_list))

    def test_other_active_browsers_are_preserved(self):
        for bundle,name in [('company.thebrowser.Browser','Arc'),('org.mozilla.firefox','Firefox'),('com.apple.Safari','Safari')]:
            with patch.object(s.sys,'platform','darwin'),patch('subprocess.run',side_effect=outputs(bundle)) as run:
                self.assertEqual(s.open_pinterest_upload()['browser'],name)
                self.assertEqual(run.call_args.args[0][2],bundle)

    def test_unknown_foreground_app_cannot_launch_default_browser(self):
        with patch.object(s.sys,'platform','darwin'),patch('subprocess.run',side_effect=outputs('com.apple.finder')) as run:
            with self.assertRaisesRegex(ValueError,'Keep Pin Studio active'):s.open_pinterest_upload()
            self.assertEqual(run.call_count,2)

    def test_invalid_foreground_output_is_not_used_as_an_argument(self):
        with patch.object(s.sys,'platform','darwin'),patch('subprocess.run',return_value=SimpleNamespace(stdout='--launch anything')) as run:
            with self.assertRaises(ValueError):s.open_pinterest_upload()
            self.assertEqual(run.call_count,1)

    def test_inspection_failure_does_not_fall_back_to_default(self):
        with patch.object(s.sys,'platform','darwin'),patch('subprocess.run',side_effect=subprocess.TimeoutExpired('lsappinfo',4)) as run:
            with self.assertRaisesRegex(ValueError,'Keep Pin Studio active'):s.open_pinterest_upload()
            self.assertEqual(run.call_count,1)

    def test_launch_failure_reports_error_without_retrying_elsewhere(self):
        with patch.object(s.sys,'platform','darwin'),patch('subprocess.run',side_effect=outputs()[:2]+[subprocess.CalledProcessError(1,'open')]) as run:
            with self.assertRaisesRegex(ValueError,'Could not open Pinterest in Chrome'):s.open_pinterest_upload()
            self.assertEqual(run.call_count,3)

    def test_non_mac_never_uses_mac_launcher(self):
        with patch.object(s.sys,'platform','linux'),patch('subprocess.run') as run:
            with self.assertRaises(ValueError):s.open_pinterest_upload()
            run.assert_not_called()

    def test_endpoint_requires_csrf_and_ignores_client_url_and_browser(self):
        s.init();server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);old_port=s.PORT;s.PORT=server.server_port
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();opener=build_opener(ProxyHandler({}))
        try:
            def request(token,host='localhost'):
                return Request(f'http://{host}:{s.PORT}/api/open-pinterest-upload',
                               data=json.dumps({'url':'https://example.com','browser':'com.apple.Safari'}).encode(),
                               headers={'Content-Type':'application/json','X-CSRF-Token':token})
            with patch.object(s,'open_pinterest_upload',return_value={'opened':True,'browser':'Chrome'}) as launch:
                with self.assertRaises(HTTPError):opener.open(request('wrong'))
                launch.assert_not_called()
                with opener.open(request(s.CSRF)) as r:self.assertEqual(json.load(r)['browser'],'Chrome')
                launch.assert_called_once_with()
        finally:server.shutdown();server.server_close();s.PORT=old_port

if __name__=='__main__':unittest.main()
