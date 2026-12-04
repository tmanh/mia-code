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
from urllib.request import build_opener,ProxyHandler,Request
from PIL import Image

TEMP=tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('cleanup_studio',Path(__file__).parents[1]/'server.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)


class WordpressCleanupTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('media_cleanup_jobs','approval_jobs','pins','articles','article_policies','seasons','export_batches','hosted_images','settings'):c.execute('DELETE FROM '+table)
        s.WP_CREDS.clear();s.WP_CREDS['KUC']={'username':'test','password':'test'}
        self.article=s.save_article('KUC','https://keepupcooking.com/recipe/','Recipe','Description','')
        self.index=0

    def store(self,p):
        with s.db() as c:
            keys=[k for k in p if k!='id']
            c.execute('UPDATE pins SET '+','.join(k+'=?' for k in keys)+' WHERE id=?',[p[k] for k in keys]+[p['id']])

    def pin(self,status='uploaded',when='2020-12-01T18:00:00Z',owned=True):
        self.index+=1;p=s.create_pin(self.article,workflow='csv')
        raw=io.BytesIO();Image.new('RGB',(20,30),(self.index*20%255,20,50)).save(raw,'WEBP');s.attach_local_image(p,raw.getvalue())
        media_id=str(self.index);url='https://keepupcooking.com/uploads/pin-studio-'+media_id+'.webp'
        p.update(title='Pin '+media_id,board_name='Recipes',media_url=url,status=status,scheduled_at=when,manual_approved_at='2019-01-01T00:00:00Z')
        if status in ('uploaded','exported'):
            bid=s.uid();p['exported_batch']=bid
            with s.db() as c:c.execute('INSERT INTO export_batches VALUES(?,?,?,?,?,?)',(bid,'KUC',json.dumps([p['id']]),'immutable historical csv','uploaded' if status=='uploaded' else 'prepared','2020-01-01'))
        self.store(p)
        if owned:
            with s.db() as c:c.execute('INSERT INTO hosted_images VALUES(?,?,?,?)',('KUC',p['image_webp'],url,media_id))
        return p,media_id

    def queue(self,*ids,**changes):
        data={'site':'KUC','ids':list(ids),'confirm_delete':True,'published_confirmed':True};data.update(changes);return s.queue_media_cleanup(data)

    def remote(self,site,path,**kwargs):
        media_id=path.split('/')[1].split('?')[0]
        if kwargs.get('method')=='DELETE':return {'deleted':True}
        return {'id':int(media_id),'source_url':'https://keepupcooking.com/uploads/pin-studio-'+media_id+'.webp','post':0}

    def test_preview_is_read_only_scoped_to_app_uploads_and_completed_pins(self):
        csv,first=self.pin();api,second=self.pin('published');self.pin(owned=False)
        self.pin('draft');self.pin('exported');self.pin('uploaded','2035-12-01T18:00:00Z')
        with patch.object(s,'wp_request') as remote:
            preview=s.media_cleanup_preview('KUC');remote.assert_not_called()
        self.assertEqual({i['media_id'] for i in preview['candidates']},{first,second})
        self.assertTrue(next(i for i in preview['candidates'] if i['media_id']==first)['requires_confirmation'])
        self.assertFalse(next(i for i in preview['candidates'] if i['media_id']==second)['requires_confirmation'])
        self.assertFalse(s.media_cleanup_preview('MW')['candidates'])
        self.assertFalse(s.media_cleanup_jobs())

    def test_every_shared_reference_must_be_finished_including_removed_history(self):
        first,media_id=self.pin();shared,_=self.pin('draft')
        shared.update(media_url=first['media_url'],image_webp=first['image_webp']);self.store(shared)
        self.assertFalse(s.media_cleanup_preview('KUC')['candidates'])
        shared.update(status='published',removed_at='2021-01-01');self.store(shared)
        candidates=s.media_cleanup_preview('KUC')['candidates'];self.assertEqual(len(candidates),1);self.assertEqual(candidates[0]['pin_count'],2)
        shared['scheduled_at']='2035-12-01T18:00:00Z';self.store(shared)
        self.assertFalse(s.media_cleanup_preview('KUC')['candidates'])

    def test_missing_local_original_and_uncertain_publication_are_excluded(self):
        p,_=self.pin();(s.ASSETS/p['image']).unlink()
        self.pin('uncertain');self.pin('scheduled');self.pin('publishing');self.pin('failed');self.pin('ready');self.pin('missed')
        self.assertFalse(s.media_cleanup_preview('KUC')['candidates'])

    def test_queue_requires_review_and_actual_csv_publication_confirmation(self):
        p,media_id=self.pin()
        with patch.object(s,'wp_request') as remote:
            for changes in ({'confirm_delete':False},{'published_confirmed':False},{'ids':[media_id,'999']},{'site':'MW'}):
                with self.assertRaises(ValueError):self.queue(media_id,**changes)
            self.assertFalse(s.media_cleanup_jobs());remote.assert_not_called()
            self.assertEqual(self.queue(media_id)['queued'],1);remote.assert_not_called()
        with self.assertRaises(ValueError):self.queue(media_id)
        self.assertEqual(len(s.media_cleanup_jobs()),1)

    def test_success_keeps_artwork_pin_status_and_batch_history_and_blocks_old_csv(self):
        p,media_id=self.pin();before=s.one('SELECT * FROM export_batches')
        self.queue(media_id)
        with patch.object(s,'wp_request',side_effect=self.remote) as remote:
            self.assertTrue(s.process_next_media_cleanup());self.assertFalse(s.process_next_media_cleanup())
            self.assertEqual(remote.call_count,2);self.assertEqual(remote.call_args.kwargs['method'],'DELETE')
        saved=s.one('SELECT * FROM pins');self.assertEqual(saved['status'],'uploaded');self.assertTrue(saved['wp_cleaned_at']);self.assertEqual(saved['media_url'],'')
        self.assertEqual(saved['manual_approved_at'],p['manual_approved_at'])
        for key in ('image','image_webp'):self.assertTrue((s.ASSETS/p[key]).is_file())
        self.assertEqual(s.one('SELECT * FROM export_batches'),before);self.assertFalse(s.rows('SELECT * FROM hosted_images'))
        self.assertEqual(s.media_cleanup_jobs()[0]['status'],'deleted')
        with self.assertRaisesRegex(ValueError,'cleaned up'):s.batch_csv(p['exported_batch'])

    def test_recheck_prevents_deletion_if_new_pin_needs_the_image(self):
        p,media_id=self.pin();self.queue(media_id)
        shared,_=self.pin('draft');shared.update(media_url=p['media_url'],image_webp=p['image_webp']);self.store(shared)
        with patch.object(s,'wp_request') as remote:
            s.process_next_media_cleanup();remote.assert_not_called()
        self.assertEqual(s.media_cleanup_jobs()[0]['status'],'failed')
        self.assertEqual(s.one('SELECT media_url FROM pins WHERE id=?',(p['id'],))['media_url'],p['media_url'])

    def test_wordpress_identity_and_attached_post_checks_prevent_remote_deletion(self):
        for changes in ({'post':42},{'id':999},{'source_url':'https://keepupcooking.com/uploads/original-blog-photo.webp'}):
            with self.subTest(changes=changes):
                self.setUp();p,media_id=self.pin();self.queue(media_id)
                media=self.remote('KUC','media/'+media_id);media.update(changes)
                with patch.object(s,'wp_request',return_value=media) as remote:
                    s.process_next_media_cleanup();self.assertEqual(remote.call_count,1)
                self.assertEqual(s.media_cleanup_jobs()[0]['status'],'failed');self.assertEqual(s.one('SELECT media_url FROM pins')['media_url'],p['media_url'])
        self.setUp();p,media_id=self.pin();p['media_url']='https://keepupcooking.com/uploads/blog.webp';self.store(p)
        with s.db() as c:c.execute('UPDATE hosted_images SET media_url=?',(p['media_url'],))
        self.queue(media_id)
        with patch.object(s,'wp_request',return_value={'id':int(media_id),'source_url':p['media_url'],'post':0}) as remote:
            s.process_next_media_cleanup();self.assertEqual(remote.call_count,1)
        self.assertEqual(s.media_cleanup_jobs()[0]['status'],'failed')

    def test_failure_does_not_stop_later_images_and_does_not_clear_remote_url(self):
        first,first_id=self.pin();second,second_id=self.pin();self.queue(first_id,second_id)
        def remote(site,path,**kwargs):
            if path.startswith('media/'+first_id+'?'):raise HTTPError('https://keepupcooking.com',403,'Forbidden',{},None)
            return self.remote(site,path,**kwargs)
        with patch.object(s,'wp_request',side_effect=remote):
            while s.process_next_media_cleanup():pass
        jobs={j['wp_media_id']:j for j in s.media_cleanup_jobs()}
        self.assertEqual(jobs[first_id]['status'],'failed');self.assertEqual(jobs[second_id]['status'],'deleted')
        self.assertEqual(s.one('SELECT media_url FROM pins WHERE id=?',(first['id'],))['media_url'],first['media_url'])

    def test_uncertain_delete_can_be_reconciled_without_repeating_the_delete(self):
        p,media_id=self.pin();self.queue(media_id)
        def timeout(site,path,**kwargs):
            if kwargs.get('method')=='DELETE':raise TimeoutError('Timed out after send')
            return self.remote(site,path,**kwargs)
        with patch.object(s,'wp_request',side_effect=timeout):s.process_next_media_cleanup()
        self.assertEqual(s.media_cleanup_jobs()[0]['status'],'failed');self.assertEqual(s.one('SELECT media_url FROM pins')['media_url'],p['media_url'])
        self.queue(media_id)
        with patch.object(s,'wp_request',side_effect=HTTPError('https://keepupcooking.com',404,'Not found',{},io.BytesIO(b'{"code":"rest_post_invalid_id"}'))) as remote:
            s.process_next_media_cleanup();self.assertEqual(remote.call_count,1);self.assertNotIn('method',remote.call_args.kwargs)
        self.assertEqual(s.media_cleanup_jobs()[0]['status'],'deleted');self.assertEqual(s.one('SELECT media_url FROM pins')['media_url'],'')

    def test_generic_404_is_not_treated_as_confirmed_wordpress_deletion(self):
        p,media_id=self.pin();self.queue(media_id)
        with patch.object(s,'wp_request',side_effect=HTTPError('https://keepupcooking.com',404,'Proxy error',{},io.BytesIO(b'not WordPress'))):s.process_next_media_cleanup()
        self.assertEqual(s.media_cleanup_jobs()[0]['status'],'failed')
        self.assertEqual(s.one('SELECT media_url FROM pins')['media_url'],p['media_url'])
        self.assertFalse(s.one('SELECT wp_cleaned_at FROM pins')['wp_cleaned_at'])

    def test_restart_preserves_waiting_work_without_repeating_in_flight_deletes_and_cancel_works(self):
        first,first_id=self.pin();second,second_id=self.pin();self.queue(first_id,second_id)
        with s.db() as c:c.execute("UPDATE media_cleanup_jobs SET status='deleting' WHERE wp_media_id=?",(first_id,))
        with patch.object(s,'wp_request') as remote:s.init();remote.assert_not_called()
        jobs={j['wp_media_id']:j for j in s.media_cleanup_jobs()}
        self.assertEqual(jobs[first_id]['status'],'failed');self.assertEqual(jobs[second_id]['status'],'queued')
        s.cancel_media_cleanup(jobs[second_id]['id']);self.assertFalse(s.process_next_media_cleanup())
        with self.assertRaises(ValueError):s.cancel_media_cleanup(jobs[second_id]['id'])

    def test_api_uses_csrf_and_never_deletes_while_listing_or_enqueuing(self):
        p,media_id=self.pin();httpd=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);old_port=s.PORT;s.PORT=httpd.server_port
        thread=threading.Thread(target=httpd.serve_forever,daemon=True);thread.start();opener=build_opener(ProxyHandler({}));base='http://127.0.0.1:'+str(s.PORT)
        body=json.dumps({'site':'KUC','ids':[media_id],'confirm_delete':True,'published_confirmed':True}).encode()
        try:
            with patch.object(s,'wp_request') as remote:
                with opener.open(base+'/api/wp-cleanup?site=KUC') as response:self.assertEqual(len(json.load(response)['candidates']),1)
                with self.assertRaises(HTTPError):opener.open(Request(base+'/api/wp-cleanup',data=body,headers={'Content-Type':'application/json'}))
                with opener.open(Request(base+'/api/wp-cleanup',data=body,headers={'Content-Type':'application/json','X-CSRF-Token':s.CSRF})) as response:self.assertEqual(json.load(response)['queued'],1)
                with opener.open(base+'/api/state') as response:self.assertEqual(json.load(response)['cleanup_jobs'][0]['status'],'queued')
                remote.assert_not_called()
        finally:httpd.shutdown();httpd.server_close();thread.join();s.PORT=old_port

if __name__=='__main__':unittest.main()
