import importlib.util
import io
import os
from pathlib import Path
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from PIL import Image

TEMP=tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('queue_studio',Path(__file__).parents[1]/'server.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)


class ApprovalQueueTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('approval_jobs','pins','articles','article_policies','seasons','export_batches','hosted_images','settings'):
                c.execute('DELETE FROM '+table)
        s.WP_CREDS.clear();s.WP_CREDS['KUC']={'username':'test','password':'test'}
        self.article=s.save_article('KUC','https://keepupcooking.com/recipe/','Recipe','Description','')
        self.index=0

    def pin(self,**changes):
        self.index+=1
        p=s.create_pin(self.article,workflow='csv')
        raw=io.BytesIO();Image.new('RGB',(20,30),(self.index*30,40,60)).save(raw,'WEBP')
        s.attach_local_image(p,raw.getvalue())
        p.update(board_name='Recipes',scheduled_at='2035-12-02T18:00:00+00:00',**changes)
        self.store(p);return p

    def store(self,p):
        with s.db() as c:
            fields=[k for k in p if k!='id']
            c.execute('UPDATE pins SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',[p[k] for k in fields]+[p['id']])

    def job(self,p):
        return s.one('SELECT * FROM approval_jobs WHERE pin_id=?',(p['id'],))

    def remote(self,*args,**kwargs):
        return {'id':self.index,'source_url':'https://keepupcooking.com/uploads/test.webp'}

    def test_next_click_returns_while_previous_upload_is_blocked(self):
        first=self.pin();second=self.pin();started=threading.Event();release=threading.Event()
        def upload(*args,**kwargs):
            started.set();self.assertTrue(release.wait(5));return self.remote()
        with patch.object(s,'wp_request',side_effect=upload):
            s.queue_approvals([first['id']])
            with ThreadPoolExecutor(max_workers=2) as pool:
                worker=pool.submit(s.process_next_approval)
                try:
                    self.assertTrue(started.wait(3))
                    next_click=pool.submit(s.queue_approvals,[second['id']])
                    self.assertEqual(next_click.result(timeout=1)['accepted'],[second['id']])
                    self.assertEqual(self.job(first)['status'],'uploading')
                    self.assertEqual(self.job(second)['status'],'queued')
                    self.assertEqual(s.one('SELECT status FROM pins WHERE id=?',(first['id'],))['status'],'draft')
                finally:release.set()
                self.assertTrue(worker.result(timeout=3))
        self.assertEqual(self.job(first)['status'],'approved')
        self.assertEqual(s.one('SELECT status FROM pins WHERE id=?',(first['id'],))['status'],'ready')

    def test_repeat_click_uploads_once_and_job_hides_snapshot(self):
        p=self.pin();s.queue_approvals([p['id'],p['id']]);s.queue_approvals([p['id']])
        self.assertEqual(len(s.approval_jobs()),1);self.assertNotIn('snapshot',s.approval_jobs()[0])
        with patch.object(s,'wp_request',side_effect=self.remote) as remote:
            self.assertTrue(s.process_next_approval());self.assertFalse(s.process_next_approval())
            self.assertFalse(s.queue_approvals([p['id']])['accepted'])
            self.assertEqual(remote.call_count,1)

    def test_failure_does_not_stop_later_pins_and_requires_explicit_retry(self):
        first=self.pin();second=self.pin();s.queue_approvals([first['id'],second['id']])
        with patch.object(s,'wp_request',side_effect=[ValueError('Upload rejected'),self.remote()]):
            while s.process_next_approval():pass
        self.assertEqual(self.job(first)['status'],'failed');self.assertEqual(self.job(second)['status'],'approved')
        self.assertEqual(s.one('SELECT status FROM pins WHERE id=?',(first['id'],))['status'],'draft')
        self.assertFalse(s.process_next_approval())
        s.queue_approvals([first['id']]);self.assertEqual(self.job(first)['status'],'queued')

    def test_mixed_validation_failure_does_not_prevent_valid_enqueue(self):
        valid=self.pin();invalid=self.pin(title='')
        with patch.object(s,'wp_request') as remote:
            result=s.queue_approvals([invalid['id'],valid['id']])
            self.assertEqual(result['accepted'],[valid['id']]);self.assertEqual(len(result['failures']),1)
            remote.assert_not_called()

    def test_queued_data_is_frozen_and_cancellable(self):
        p=self.pin();s.queue_approvals([p['id']])
        with self.assertRaisesRegex(ValueError,'queued'):s.editable_pin(p)
        with self.assertRaisesRegex(ValueError,'queued'):s.remove_pin(p['id'])
        s.cancel_approval(p['id']);s.editable_pin(p);self.assertFalse(s.process_next_approval())
        s.queue_approvals([p['id']]);p['title']='Changed';self.store(p)
        with patch.object(s,'wp_request') as remote:
            s.process_next_approval();remote.assert_not_called()
        self.assertIn('changed after',self.job(p)['error'])

    def test_restart_resumes_waiting_but_does_not_repeat_unknown_upload(self):
        queued=self.pin();uploading=self.pin();s.queue_approvals([queued['id'],uploading['id']])
        with s.db() as c:c.execute("UPDATE approval_jobs SET status='uploading' WHERE pin_id=?",(uploading['id'],))
        s.init()
        self.assertEqual(self.job(queued)['status'],'queued');self.assertEqual(self.job(uploading)['status'],'uncertain')
        self.assertFalse(s.queue_approvals([uploading['id']])['accepted'])
        uploading['media_url']='https://keepupcooking.com/recovered.webp';self.store(uploading)
        self.assertEqual(s.queue_approvals([uploading['id']])['accepted'],[uploading['id']])

    def test_timeout_after_media_request_requires_reconciliation(self):
        p=self.pin();s.queue_approvals([p['id']])
        def unknown(*args,**kwargs):
            s.APPROVAL_CONTEXT.upload_attempted=True
            raise TimeoutError('Timed out')
        with patch.object(s,'wp_request',side_effect=unknown):s.process_next_approval()
        self.assertEqual(self.job(p)['status'],'uncertain');self.assertFalse(s.queue_approvals([p['id']])['accepted'])

    def test_confirmed_missing_upload_can_be_retried_and_duplicate_click_is_idempotent(self):
        p=self.pin();s.queue_approvals([p['id']])
        def unknown(*args,**kwargs):
            s.APPROVAL_CONTEXT.upload_attempted=True
            raise TimeoutError('Timed out')
        with patch.object(s,'wp_request',side_effect=unknown):s.process_next_approval()
        self.assertEqual(self.job(p)['status'],'uncertain')
        for confirmation in (None,False,'true',1):
            with self.assertRaisesRegex(ValueError,'Confirm'):s.retry_upload_approval(p['id'],confirmation)
        self.assertEqual(self.job(p)['status'],'uncertain')
        self.assertFalse(s.queue_approvals([p['id']])['accepted'])
        with patch.object(s,'wp_request',side_effect=self.remote) as remote:
            self.assertEqual(s.retry_upload_approval(p['id'],True)['accepted'],[p['id']])
            self.assertEqual(s.retry_upload_approval(p['id'],True)['accepted'],[p['id']])
            remote.assert_not_called()
            s.process_next_approval();self.assertFalse(s.process_next_approval())
            self.assertEqual(remote.call_count,1)
        saved=s.one('SELECT * FROM pins WHERE id=?',(p['id'],))
        self.assertEqual(saved['status'],'ready');self.assertTrue(saved['media_url'])
        self.assertEqual(saved['image_webp'],p['image_webp']);self.assertEqual(self.job(p)['status'],'approved')

    def test_retry_timeout_requires_another_review_and_does_not_retry_itself(self):
        p=self.pin();s.queue_approvals([p['id']])
        def unknown(*args,**kwargs):
            s.APPROVAL_CONTEXT.upload_attempted=True
            raise TimeoutError('Timed out')
        with patch.object(s,'wp_request',side_effect=unknown) as remote:
            s.process_next_approval();s.retry_upload_approval(p['id'],True);s.process_next_approval()
            self.assertEqual(remote.call_count,2);self.assertFalse(s.process_next_approval())
        self.assertEqual(self.job(p)['status'],'uncertain')
        self.assertFalse(s.queue_approvals([p['id']])['accepted'])

    def test_retry_reuses_reconciled_media_and_preserves_validation(self):
        p=self.pin();s.queue_approvals([p['id']])
        with s.db() as c:c.execute("UPDATE approval_jobs SET status='uncertain' WHERE pin_id=?",(p['id'],))
        p['media_url']='https://keepupcooking.com/recovered.webp';self.store(p)
        with patch.object(s,'wp_request') as remote:
            s.retry_upload_approval(p['id'],True);s.process_next_approval();remote.assert_not_called()
        self.assertEqual(self.job(p)['status'],'approved')
        invalid=self.pin(title='')
        self.assertFalse(s.retry_upload_approval(invalid['id'],True)['accepted'])
        self.assertIn('title',self.job(invalid)['error'])
        with self.assertRaisesRegex(ValueError,'one missing upload'):
            s.queue_approvals([p['id'],invalid['id']],missing_upload_confirmed=True)

    def test_shared_hosted_image_cannot_be_removed_during_approval(self):
        first=self.pin();second=self.pin()
        for p in (first,second):p['media_url']='https://keepupcooking.com/uploads/shared.webp';self.store(p)
        with s.db() as c:c.execute('INSERT INTO hosted_images VALUES(?,?,?,?)',('KUC',first['image_webp'],first['media_url'],'42'))
        s.queue_approvals([second['id']])
        with patch.object(s,'wp_request') as remote:
            with self.assertRaisesRegex(ValueError,'queued for approval'):s.remove_wordpress_image(first['id'])
            remote.assert_not_called()
        self.assertEqual(s.one('SELECT media_url FROM pins WHERE id=?',(second['id'],))['media_url'],second['media_url'])

    def test_queue_api_requires_csrf_returns_jobs_and_preserves_edit_guards(self):
        import json
        from http.server import ThreadingHTTPServer
        from urllib.request import build_opener, ProxyHandler, Request
        from urllib.error import HTTPError
        p=self.pin()
        tag=s.save_season({'site':'KUC','name':'Summer','start_date':'2026-06-01','end_date':'2026-08-31','annual':True})
        s.save_article_policy({'id':self.article['id'],'limited':False,'annual_limit':3,'season_ids':[tag['id']]})
        httpd=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        old_port=s.PORT;s.PORT=httpd.server_port
        thread=threading.Thread(target=httpd.serve_forever,daemon=True);thread.start()
        opener=build_opener(ProxyHandler({}));base='http://127.0.0.1:'+str(s.PORT)
        def post(path,body,csrf=True):
            headers={'Content-Type':'application/json'}
            if csrf:headers['X-CSRF-Token']=s.CSRF
            return opener.open(Request(base+'/api/'+path,data=json.dumps(body).encode(),headers=headers),timeout=2)
        try:
            with self.assertRaises(HTTPError):post('approval-queue',{'ids':[p['id']]},False)
            with self.assertRaises(HTTPError):post('approval-retry',{'id':p['id'],'upload_not_found':True},False)
            with self.assertRaises(HTTPError):post('approval-retry',{'id':p['id'],'upload_not_found':False})
            with post('approval-queue',{'ids':[p['id']]}) as response:self.assertEqual(json.load(response)['accepted'],[p['id']])
            with opener.open(base+'/api/state') as response:state=json.load(response)
            self.assertEqual(state['approval_jobs'][0]['status'],'queued');self.assertNotIn('snapshot',state['approval_jobs'][0])
            with self.assertRaises(HTTPError):post('save',{'id':p['id'],'title':'Unreviewed'})
            with post('approval-cancel',{'id':p['id']}) as response:self.assertEqual(json.load(response)['jobs'][0]['status'],'cancelled')
            self.assertEqual(s.one('SELECT title FROM pins')['title'],p['title'])
            with patch.object(s,'wp_request',side_effect=self.remote):
                with post('approve',{'id':p['id']}) as response:approved=json.load(response)
            self.assertEqual(approved['status'],'ready');self.assertTrue(approved['manual_approved_at'])
            with post('save',{'id':p['id'],'title':'Reviewed next version'}) as response:changed=json.load(response)
            self.assertEqual(changed['status'],'draft');self.assertFalse(changed['manual_approved_at'])
            with s.db() as c:
                c.execute("UPDATE approval_jobs SET status='uncertain' WHERE pin_id=?",(p['id'],))
                c.execute("UPDATE pins SET media_url='' WHERE id=?",(p['id'],))
            with post('approval-queue',{'ids':[p['id']]}) as response:self.assertFalse(json.load(response)['accepted'])
            with patch.object(s,'wp_request',side_effect=self.remote) as remote:
                with post('approval-retry',{'id':p['id'],'upload_not_found':True}) as response:self.assertEqual(json.load(response)['accepted'],[p['id']])
                # The earlier successful approval cached this exact image.
                s.process_next_approval();remote.assert_not_called()
            self.assertEqual(self.job(p)['status'],'approved')
        finally:
            httpd.shutdown();httpd.server_close();thread.join();s.PORT=old_port

    def test_manual_queue_overrides_season_and_cap_through_csv_export(self):
        tag=s.save_season({'site':'KUC','name':'Summer','start_date':'2026-06-01','end_date':'2026-08-31','annual':True})
        s.save_article_policy({'id':self.article['id'],'limited':True,'annual_limit':2,'season_ids':[tag['id']]})
        pins=[self.pin() for _ in range(3)]
        result=s.queue_approvals([p['id'] for p in pins])
        self.assertEqual(len(result['accepted']),3);self.assertFalse(result['failures'])
        uploads=iter(range(3))
        def upload(*args,**kwargs):
            n=next(uploads);return {'id':n+10,'source_url':f'https://keepupcooking.com/uploads/manual-{n}.webp'}
        with patch.object(s,'wp_request',side_effect=upload):
            while s.process_next_approval():pass
        for pin in s.pin_state():
            self.assertEqual(pin['status'],'ready');self.assertTrue(pin['manual_approved_at'])
            self.assertEqual(pin['rule_error'],'');self.assertEqual(pin['csv_error'],'');self.assertIn('Outside',pin['policy_warning'])
        batch=s.create_csv_batch('KUC',[p['id'] for p in pins])
        s.save_season(dict(tag,site='KUC',start_date='2026-02-01',end_date='2026-02-28',annual=True))
        self.assertEqual(s.batch_csv(batch['id'])[0]['status'],'prepared')
        s.init();self.assertEqual(s.batch_csv(batch['id'])[0]['status'],'prepared')
        automatic=self.pin()
        with self.assertRaisesRegex(ValueError,'Outside'):s.validate_csv_pin(automatic,require_media=False)
        s.change_batch_status({'id':batch['id'],'status':'void','not_uploaded':True})
        self.assertTrue(all(not p['manual_approved_at'] for p in s.rows('SELECT * FROM pins')))

    def test_manual_approval_also_overrides_annual_cap_without_season_conflict(self):
        s.save_article_policy({'id':self.article['id'],'limited':True,'annual_limit':2,'season_ids':[]})
        pins=[self.pin() for _ in range(3)]
        for p in pins:
            p['media_url']='https://keepupcooking.com/uploads/'+p['id']+'.webp';self.store(p)
            approved=s.approve_pin(p['id'],manual=True)
            self.assertTrue(approved['manual_approved_at']);self.assertEqual(approved['status'],'ready')
        self.assertIn('Limited',s.article_rule_error(self.article['id'],pins[-1]['scheduled_at'],pin_id=pins[-1]['id']))
        batch=s.create_csv_batch('KUC',[p['id'] for p in pins]);self.assertEqual(batch['count'],3)
        s.save_article_policy({'id':self.article['id'],'limited':True,'annual_limit':2,'season_ids':[]})
        self.assertEqual(s.batch_csv(batch['id'])[0]['status'],'prepared')

    def test_manual_override_is_only_recorded_after_success_and_required_fields_still_apply(self):
        invalid=self.pin(title='');valid=self.pin()
        self.assertFalse(s.queue_approvals([invalid['id']])['accepted'])
        s.queue_approvals([valid['id']])
        with patch.object(s,'wp_request',side_effect=ValueError('Rejected')):s.process_next_approval()
        self.assertFalse(s.one('SELECT manual_approved_at FROM pins WHERE id=?',(valid['id'],))['manual_approved_at'])
        expired=self.pin();expired['scheduled_at']='2020-01-01T18:00:00Z';self.store(expired)
        self.assertFalse(s.queue_approvals([expired['id']])['accepted'])
        with self.assertRaisesRegex(ValueError,'title'):s.approve_pin(invalid['id'],manual=True)

    def test_manual_approval_survives_policy_edits_but_not_artwork_changes(self):
        p=self.pin();p['media_url']='https://keepupcooking.com/uploads/existing.webp';self.store(p)
        approved=s.approve_pin(p['id'],manual=True)
        tag=s.save_season({'site':'KUC','name':'Summer','start_date':'2026-06-01','end_date':'2026-08-31','annual':True})
        s.save_article_policy({'id':self.article['id'],'limited':False,'annual_limit':3,'season_ids':[tag['id']]})
        saved=s.one('SELECT * FROM pins WHERE id=?',(p['id'],));self.assertEqual(saved['status'],'ready');self.assertTrue(saved['manual_approved_at'])
        s.attach_local_image(saved,(s.ASSETS/p['image_webp']).read_bytes());self.store(saved)
        self.assertFalse(saved['manual_approved_at'])
        with self.assertRaisesRegex(ValueError,'Outside'):s.validate_csv_pin(saved,require_media=False)

    def test_direct_api_scheduler_respects_the_saved_manual_approval(self):
        from datetime import datetime,timezone
        tag=s.save_season({'site':'KUC','name':'Summer','start_date':'2026-06-01','end_date':'2026-08-31','annual':True})
        s.save_article_policy({'id':self.article['id'],'limited':False,'annual_limit':3,'season_ids':[tag['id']]})
        p=self.pin();p.update(workflow='api',board_id='board',media_url='https://keepupcooking.com/uploads/api.webp');self.store(p)
        self.assertEqual(s.approve_pin(p['id'],manual=True)['status'],'scheduled')
        with s.db() as c:c.execute("INSERT INTO settings VALUES('publishing','true')")
        class DueTime(datetime):
            @classmethod
            def now(cls,tz=None):return datetime(2035,12,2,18,0,5,tzinfo=timezone.utc)
        with patch.object(s,'datetime',DueTime),patch.object(s,'token',return_value='mock-token'),patch.object(s,'pinterest',return_value={'id':'published-test'}) as remote:
            s.publish_due();remote.assert_called_once()
        self.assertEqual(s.one('SELECT status FROM pins')['status'],'published')

    def test_automatic_worker_rechecks_annual_cap_and_image_duplicates(self):
        s.save_article_policy({'id':self.article['id'],'limited':True,'annual_limit':2,'season_ids':[]})
        pins=[self.pin() for _ in range(3)];s.queue_approvals([p['id'] for p in pins],manual=False)
        with patch.object(s,'wp_request',side_effect=self.remote) as remote:
            while s.process_next_approval():pass
            self.assertEqual(remote.call_count,2)
        self.assertEqual(self.job(pins[-1])['status'],'failed');self.assertIn('Limited',self.job(pins[-1])['error'])
        duplicate=self.pin();duplicate.update(image=pins[0]['image'],image_webp=pins[0]['image_webp']);self.store(duplicate)
        s.save_article_policy({'id':self.article['id'],'limited':False,'annual_limit':3,'season_ids':[]})
        s.queue_approvals([duplicate['id']])
        with patch.object(s,'wp_request') as remote:s.process_next_approval();remote.assert_not_called()
        self.assertIn('already approved',self.job(duplicate)['error'])

if __name__=='__main__':unittest.main()
