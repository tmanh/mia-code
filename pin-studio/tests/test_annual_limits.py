import importlib.util
import io
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from PIL import Image

TEMP=tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('limited_studio',Path(__file__).parents[1]/'server.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)


class AnnualLimitTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('pins','articles','article_policies','seasons','export_batches','hosted_images','settings'):
                c.execute('DELETE FROM '+table)
        self.article=s.save_article('KUC','https://keepupcooking.com/recipe/','Recipe','Description','')
        self.index=0

    def pin(self,status='draft',when='2030-07-01T18:00:00Z',link=None,removed=False,site='KUC'):
        self.index+=1
        p=s.create_pin(self.article,workflow='csv')
        raw=io.BytesIO();Image.new('RGB',(20,30),(self.index*17%255,30,50)).save(raw,'PNG')
        p.update(image=s.image_save(raw.getvalue()),media_url=f'https://keepupcooking.com/photo-{self.index}.webp',board_name='Recipes',status=status,scheduled_at=when,link=link or self.article['url'],removed_at='2030-01-01' if removed else '',site_id=site)
        self.store(p);return p

    def store(self,p):
        with s.db() as c:
            keys=[key for key in p if key!='id']
            c.execute('UPDATE pins SET '+','.join(key+'=?' for key in keys)+' WHERE id=?',[p[key] for key in keys]+[p['id']])

    def limit(self,n=3,**options):
        return s.save_article_policy({'id':self.article['id'],'limited':True,'annual_limit':n,'season_ids':[],**options})

    def test_three_approvals_then_stop_before_wordpress_upload(self):
        self.limit(3)
        for _ in range(3):self.assertEqual(s.approve_pin(self.pin()['id'])['status'],'ready')
        blocked=self.pin();blocked['media_url']='';self.store(blocked)
        with patch.object(s,'wp_request') as upload:
            with self.assertRaisesRegex(ValueError,'at most 3 Pins in 2030'):s.approve_pin(blocked['id'])
            upload.assert_not_called()
        self.assertEqual(s.one('SELECT status FROM pins WHERE id=?',(blocked['id'],))['status'],'draft')
        self.assertEqual(s.create_pin(self.article,workflow='csv')['status'],'draft')

    def test_two_per_year_option_and_own_reservation_is_not_double_counted(self):
        self.limit(2)
        pins=[s.approve_pin(self.pin()['id']) for _ in range(2)]
        for p in pins:s.validate_csv_pin(p)
        self.assertEqual(s.create_csv_batch('KUC',[p['id'] for p in pins])['count'],2)
        with self.assertRaisesRegex(ValueError,'Limited'):s.approve_pin(self.pin()['id'])

    def test_new_york_calendar_year_boundary(self):
        self.pin('published','2031-01-01T04:00:00Z');self.pin('uploaded','2031-01-01T04:30:00Z');self.limit(2)
        with self.assertRaisesRegex(ValueError,'2030'):s.validate_csv_pin(self.pin(when='2031-01-01T04:59:00Z'))
        s.validate_csv_pin(self.pin(when='2031-01-01T05:00:00Z'))

    def test_canonical_url_cannot_bypass_limit_with_tracking_or_another_article(self):
        self.pin('published',link='http://www.keepupcooking.com/recipe?utm_source=pinterest#photo')
        self.pin('exported',link='https://keepupcooking.com/recipe/')
        self.limit(2)
        other=s.save_article('KUC','https://keepupcooking.com/other/','Other','Description','')
        p=self.pin();p['article_id']=other['id'];self.store(p)
        with self.assertRaisesRegex(ValueError,'Limited'):s.validate_csv_pin(p)
        p['link']='https://keepupcooking.com/another-recipe/';s.validate_csv_pin(p)

    def test_removed_publication_history_counts_but_removed_drafts_do_not(self):
        self.pin('published',removed=True);self.pin('uploaded',removed=True)
        self.pin('draft',removed=True);self.pin('draft',removed=True)
        self.limit(2)
        with self.assertRaisesRegex(ValueError,'Limited'):s.validate_csv_pin(self.pin())

    def test_failed_missed_and_other_site_do_not_reserve_quota(self):
        for status in ('failed','missed','draft'):self.pin(status)
        self.pin('published',site='MW');self.limit(2)
        s.validate_csv_pin(self.pin())
        self.pin('uncertain');self.pin('publishing')
        with self.assertRaisesRegex(ValueError,'Limited'):s.validate_csv_pin(self.pin())

    def test_lowering_limit_keeps_history_and_only_earliest_approved_slot(self):
        locked=self.pin('uploaded','2030-09-01T18:00:00Z')
        early=self.pin('ready','2030-01-01T18:00:00Z')
        late=self.pin('ready','2030-10-01T18:00:00Z')
        self.limit(2)
        saved={p['id']:p for p in s.rows('SELECT * FROM pins')}
        self.assertEqual(saved[locked['id']]['status'],'uploaded')
        self.assertEqual(saved[early['id']]['status'],'ready')
        self.assertEqual(saved[late['id']]['status'],'draft')
        self.assertIn('Limited',saved[late['id']]['error'])

    def test_remove_approval_or_discard_unuploaded_batch_frees_a_slot(self):
        self.limit(2)
        first=s.approve_pin(self.pin()['id']);second=s.approve_pin(self.pin()['id'])
        batch=s.create_csv_batch('KUC',[first['id'],second['id']])
        s.change_batch_status({'id':batch['id'],'status':'void','not_uploaded':True})
        s.approve_pin(self.pin()['id'])
        approved=s.approve_pin(self.pin()['id']);s.remove_pin(approved['id'])
        s.approve_pin(self.pin()['id'])

    def test_batch_is_atomic_if_manually_restored_approvals_exceed_cap(self):
        pins=[self.pin('ready') for _ in range(3)];self.limit(2)
        with s.db() as c:c.execute("UPDATE pins SET status='ready'")
        with self.assertRaisesRegex(ValueError,'Limited'):s.create_csv_batch('KUC',[p['id'] for p in pins])
        self.assertFalse(s.rows('SELECT * FROM export_batches'))
        self.assertTrue(all(p['status']=='ready' for p in s.rows('SELECT * FROM pins')))

    def test_simultaneous_approvals_cannot_take_the_same_final_slot(self):
        self.limit(2);s.approve_pin(self.pin()['id']);pins=[self.pin(),self.pin()]
        def approve(p):
            try:return s.approve_pin(p['id'])['status']
            except ValueError:return 'blocked'
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(approve,pins))
        self.assertEqual(sorted(results),['blocked','ready'])

    def test_season_and_limited_rules_apply_together(self):
        tag=s.save_season({'site':'KUC','name':'Summer','start_date':'2026-06-01','end_date':'2026-08-31','annual':True})
        self.limit(2,season_ids=[tag['id']]);s.validate_csv_pin(self.pin())
        with self.assertRaisesRegex(ValueError,'Outside'):s.validate_csv_pin(self.pin(when='2030-12-01T18:00:00Z'))
        self.assertEqual(s.article_state()[0]['season_ids'],[tag['id']])

    def test_invalid_quota_and_disabling_limited(self):
        for invalid in (0,1,4,'2',2.0,True):
            with self.subTest(value=invalid),self.assertRaises(ValueError):self.limit(invalid)
        self.assertFalse(s.rows('SELECT * FROM article_policies'))
        self.pin('published');self.pin('published');self.limit(2)
        s.save_article_policy({'id':self.article['id'],'limited':False,'annual_limit':2,'season_ids':[]})
        s.validate_csv_pin(self.pin())

    def test_uploaded_batch_is_preserved_when_limit_is_lowered(self):
        pins=[self.pin('ready') for _ in range(3)];batch=s.create_csv_batch('KUC',[p['id'] for p in pins])
        s.change_batch_status({'id':batch['id'],'status':'uploaded'});self.limit(2)
        self.assertEqual(s.batch_csv(batch['id'])[0]['status'],'uploaded')
        self.assertTrue(all(p['status']=='uploaded' for p in s.rows('SELECT * FROM pins')))

    def test_legacy_blacklist_migrates_to_limited_three_without_changing_pins(self):
        with tempfile.TemporaryDirectory() as folder:
            old=Path(folder)/'old.sqlite3'
            with sqlite3.connect(old) as c:
                c.execute("CREATE TABLE article_policies(article_id TEXT PRIMARY KEY,blacklisted INTEGER NOT NULL DEFAULT 0,season_ids TEXT NOT NULL DEFAULT '[]')")
                c.execute("INSERT INTO article_policies VALUES('legacy',1,'[]')")
            with patch.object(s,'DB',old):
                s.init();policy=s.one('SELECT * FROM article_policies')
                self.assertEqual(policy['blacklisted'],0);self.assertEqual(policy['limited'],1);self.assertEqual(policy['annual_limit'],3)
                s.init();self.assertEqual(s.one('SELECT * FROM article_policies'),policy)


if __name__=='__main__':unittest.main()
