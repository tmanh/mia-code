import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from datetime import datetime,timezone
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener,ProxyHandler,Request

TEMP=tempfile.TemporaryDirectory();os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('reschedule_studio',Path(__file__).parents[1]/'server.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
NOW=datetime(2026,12,4,19,30,tzinfo=timezone.utc)


class AutomaticRescheduleTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('reschedule_events','pins','articles','article_policies','seasons','settings','approval_jobs','media_cleanup_jobs','export_batches','hosted_images'):c.execute('DELETE FROM '+table)
        self.article=s.save_article('KUC','https://keepupcooking.com/recipe/','Recipe','Description','')
        self.index=0

    def pin(self,when='2026-12-04T17:00:00Z',status='draft',url=None,**changes):
        self.index+=1;p=s.create_pin(self.article,workflow='csv')
        p.update(scheduled_at=when,status=status,title='Pin '+str(self.index),link=url or self.article['url'],**changes)
        with s.db() as c:
            keys=[key for key in p if key!='id']
            c.execute('UPDATE pins SET '+','.join(k+'=?' for k in keys)+' WHERE id=?',[p[k] for k in keys]+[p['id']])
        return p

    def run_due(self,site='KUC',now=NOW):return s.reschedule_overdue(site,now=now,require_enabled=False)

    def test_move_overdue_only_and_preserve_artwork_copy_approval_and_hosting(self):
        p=self.pin(status='ready',manual_approved_at='2026-12-01',media_url='https://keepupcooking.com/uploads/design.webp',image='design.jpg',image_webp='design.webp',template_settings='{"layout":"classic"}')
        future=self.pin('2026-12-10T18:00:00Z',url='https://keepupcooking.com/another/')
        with patch.object(s,'wp_request') as wp,patch.object(s,'pinterest') as pinterest:
            result=self.run_due();wp.assert_not_called();pinterest.assert_not_called()
        saved=s.one('SELECT * FROM pins WHERE id=?',(p['id'],))
        self.assertEqual(saved['scheduled_at'],'2026-12-05T17:00:00+00:00');self.assertEqual(saved['status'],'ready')
        for key in p:
            if key not in ('scheduled_at','schedule_timezone'):self.assertEqual(saved[key],p[key],key)
        self.assertEqual(s.one('SELECT * FROM pins WHERE id=?',(future['id'],))['scheduled_at'],future['scheduled_at'])
        self.assertEqual(len(result['moves']),1);self.assertEqual(len(s.rows('SELECT * FROM reschedule_events')),1)
        self.assertFalse(self.run_due()['moves']);self.assertEqual(len(s.rows('SELECT * FROM reschedule_events')),1)
        annotated=next(pin for pin in s.pin_state() if pin['id']==p['id']);self.assertEqual(annotated['rescheduled_from'],p['scheduled_at'])

    def test_approximate_capacity_allows_twenty_second_pin_but_never_twenty_third(self):
        first=self.pin();second=self.pin(url='https://keepupcooking.com/second/')
        for i in range(21):self.pin('2026-12-05T18:00:00Z',url='https://keepupcooking.com/other-'+str(i)+'/')
        result=self.run_due();moves={p['id']:p for p in result['moves']}
        self.assertTrue(moves[first['id']]['to_at'].startswith('2026-12-05'))
        self.assertTrue(moves[second['id']]['to_at'].startswith('2026-12-06'))
        days={}
        for p in s.rows('SELECT * FROM pins'):
            day=s.parse_date(p['scheduled_at']).astimezone(s.ZoneInfo(s.SCHEDULE_ZONE)).date();days[day]=days.get(day,0)+1
        self.assertLessEqual(max(days.values()),22)

    def test_two_overdue_pins_for_same_canonical_url_are_spaced_two_days(self):
        self.pin();self.pin(url='http://www.keepupcooking.com/recipe?utm_source=pinterest#photo')
        result=self.run_due();times=[s.parse_date(p['to_at']) for p in result['moves']]
        self.assertEqual(len(times),2);self.assertGreaterEqual(abs((times[1]-times[0]).total_seconds()),48*3600)
        self.assertEqual(times[0].astimezone(s.ZoneInfo(s.SCHEDULE_ZONE)).day,5)
        self.assertEqual(times[1].astimezone(s.ZoneInfo(s.SCHEDULE_ZONE)).day,7)

    def test_existing_url_neighbors_and_removed_publication_history_are_respected(self):
        target=self.pin();history=self.pin('2026-12-03T04:30:00Z','uploaded',removed_at='2026-12-03')
        future=self.pin('2026-12-07T18:00:00Z')
        result=self.run_due();at=s.parse_date(result['moves'][0]['to_at'])
        self.assertGreaterEqual(abs((at-s.parse_date(history['scheduled_at'])).total_seconds()),48*3600)
        self.assertGreaterEqual(abs((at-s.parse_date(future['scheduled_at'])).total_seconds()),48*3600)
        self.assertEqual(result['moves'][0]['id'],target['id'])

    def test_dst_spring_forward_requires_elapsed_hours_as_well_as_calendar_days(self):
        now=datetime(2027,3,12,20,tzinfo=timezone.utc)
        target=self.pin('2027-03-12T17:00:00Z');self.pin('2027-03-12T18:00:00Z','published')
        result=self.run_due(now=now)
        self.assertEqual(result['moves'][0]['to_at'],'2027-03-14T18:00:00+00:00')
        self.assertEqual(s.parse_date(result['moves'][0]['to_at']).astimezone(s.ZoneInfo(s.SCHEDULE_ZONE)).hour,14)

    def test_new_york_calendar_day_not_utc_is_used_and_times_stay_in_window(self):
        p=self.pin('2026-12-04T04:59:00Z') # Dec 3 at 23:59 New York.
        result=self.run_due(now=datetime(2026,12,5,0,30,tzinfo=timezone.utc))
        local=s.parse_date(result['moves'][0]['to_at']).astimezone(s.ZoneInfo(s.SCHEDULE_ZONE))
        self.assertEqual((local.month,local.day,local.hour,local.minute),(12,5,23,59))

    def test_month_end_or_filled_month_is_reported_without_rollover_or_repeated_audit(self):
        p=self.pin('2026-12-31T17:00:00Z')
        now=datetime(2026,12,31,20,tzinfo=timezone.utc)
        self.assertEqual(len(self.run_due(now=now)['blocked']),1);self.run_due(now=now)
        self.assertEqual(len(s.rows('SELECT * FROM reschedule_events')),1)
        self.assertEqual(s.one('SELECT scheduled_at FROM pins')['scheduled_at'],p['scheduled_at'])
        self.assertTrue(s.pin_state()[0]['auto_reschedule_blocked'])

    def test_season_rules_apply_to_drafts_but_saved_manual_exceptions_are_kept(self):
        tag=s.save_season({'site':'KUC','name':'Later December','start_date':'2026-12-10','end_date':'2026-12-20','annual':True})
        s.save_article_policy({'id':self.article['id'],'season_ids':[tag['id']],'limited':False,'annual_limit':3})
        draft=self.pin();manual=self.pin(status='ready',manual_approved_at='2026-12-01',url='https://keepupcooking.com/manual/')
        result=self.run_due();moves={p['id']:p for p in result['moves']}
        self.assertTrue(moves[draft['id']]['to_at'].startswith('2026-12-10'))
        self.assertTrue(moves[manual['id']]['to_at'].startswith('2026-12-05'))
        self.assertEqual(s.one('SELECT manual_approved_at FROM pins WHERE id=?',(manual['id'],))['manual_approved_at'],'2026-12-01')

    def test_limited_url_draft_is_left_for_review_if_calendar_year_is_full(self):
        self.pin('2026-01-01T18:00:00Z','published');self.pin('2026-05-01T18:00:00Z','uploaded')
        s.save_article_policy({'id':self.article['id'],'season_ids':[],'limited':True,'annual_limit':2})
        draft=self.pin();result=self.run_due()
        self.assertFalse(result['moves']);self.assertIn('Limited',result['blocked'][0]['reason'])

    def test_exported_uploaded_removed_uncertain_and_active_approval_pins_do_not_move(self):
        pinned=[self.pin(status=status) for status in ('exported','uploaded','published','publishing','uncertain')]
        pinned.append(self.pin(removed_at='2026-12-03'));pinned.append(self.pin(exported_batch='unknown-upload-batch'))
        active=self.pin();unknown=self.pin()
        with s.db() as c:
            for p,status in ((active,'queued'),(unknown,'uncertain')):c.execute('INSERT INTO approval_jobs(pin_id,status,queued_at,snapshot) VALUES(?,?,?,?)',(p['id'],status,'2026-12-01','{}'))
        before=s.rows('SELECT * FROM pins ORDER BY id');self.assertFalse(self.run_due()['moves']);self.assertEqual(s.rows('SELECT * FROM pins ORDER BY id'),before)

    def test_api_publishing_grace_period_is_preserved_and_missed_pins_stay_unapproved(self):
        p=self.pin('2026-12-04T19:25:00Z','scheduled',workflow='api');missed=self.pin(status='missed',url='https://keepupcooking.com/missed/',error='Time passed while app was closed')
        result=self.run_due();self.assertEqual([x['id'] for x in result['moves']],[missed['id']]);self.assertEqual(result['moves'][0]['status'],'draft')
        result=self.run_due(now=datetime(2026,12,4,19,50,tzinfo=timezone.utc));self.assertEqual([x['id'] for x in result['moves']],[p['id']]);self.assertEqual(result['moves'][0]['status'],'scheduled')

    def test_disabled_setting_does_not_move_pins_and_enable_is_site_specific(self):
        p=self.pin();other=self.pin(site_id='MW',url='https://miawanders.com/trip/')
        self.assertFalse(s.reschedule_overdue(now=NOW)['moves'])
        with s.db() as c:c.execute("INSERT INTO settings VALUES('auto-reschedule:KUC','true')")
        result=s.reschedule_overdue(now=NOW);self.assertEqual([x['id'] for x in result['moves']],[p['id']])
        self.assertEqual(s.one('SELECT scheduled_at FROM pins WHERE id=?',(other['id'],))['scheduled_at'],other['scheduled_at'])
        s.init();self.assertTrue(s.auto_reschedule_state()['enabled']['KUC'])

    def test_stale_editor_save_keeps_automatic_date_unless_user_explicitly_changes_it(self):
        p=self.pin();old=p['scheduled_at'];self.run_due();saved=s.one('SELECT * FROM pins')
        unchanged={'schedule_expected':old,'scheduled_local':'2026-12-04T12:00'}
        self.assertTrue(s.preserve_automatic_date(saved,unchanged))
        self.assertFalse(s.preserve_automatic_date(saved,{**unchanged,'scheduled_local':'2026-12-08T14:00'}))

    def test_http_preview_is_read_only_configuration_needs_csrf_and_stale_editor_is_safe(self):
        p=self.pin();httpd=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);old_port=s.PORT;s.PORT=httpd.server_port
        thread=threading.Thread(target=httpd.serve_forever,daemon=True);thread.start();opener=build_opener(ProxyHandler({}));base='http://127.0.0.1:'+str(s.PORT)
        def post(path,body,csrf=True):
            headers={'Content-Type':'application/json'}
            if csrf:headers['X-CSRF-Token']=s.CSRF
            return opener.open(Request(base+'/api/'+path,data=json.dumps(body).encode(),headers=headers),timeout=10)
        try:
            with opener.open(base+'/api/reschedule-preview?site=KUC') as response:self.assertEqual(len(json.load(response)['moves']),1)
            self.assertEqual(s.one('SELECT scheduled_at FROM pins')['scheduled_at'],p['scheduled_at'])
            with self.assertRaises(HTTPError):post('auto-reschedule',{'site':'KUC','enabled':True},False)
            with post('auto-reschedule',{'site':'KUC','enabled':True}) as response:result=json.load(response)
            self.assertEqual(len(result['moves']),1);new=result['moves'][0]['to_at']
            with post('save',{'id':p['id'],'title':'Updated title','schedule_expected':p['scheduled_at'],'scheduled_local':'2026-12-04T12:00'}) as response:result=json.load(response)
            self.assertEqual(result['scheduled_at'],new);self.assertEqual(result['title'],'Updated title')
            with post('save',{'id':p['id'],'schedule_expected':new,'scheduled_local':'2026-12-08T14:00'}) as response:result=json.load(response)
            self.assertEqual(result['scheduled_at'],'2026-12-08T19:00:00+00:00')
            with post('auto-reschedule',{'site':'KUC','enabled':False}) as response:self.assertFalse(json.load(response)['settings']['enabled']['KUC'])
        finally:httpd.shutdown();httpd.server_close();thread.join();s.PORT=old_port

if __name__=='__main__':unittest.main()
