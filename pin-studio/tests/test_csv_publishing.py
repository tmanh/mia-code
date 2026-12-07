import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request
from PIL import Image, ImageDraw

TEMP = tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA'] = TEMP.name
spec = importlib.util.spec_from_file_location('csv_studio', Path(__file__).parents[1] / 'server.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class CsvPublishingTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('export_batches','pins','articles','article_policies','seasons','hosted_images','settings'):
                c.execute('DELETE FROM '+table)
        s.WP_CREDS.clear();s.TOKENS.clear()
        self.article=s.save_article('KUC','https://keepupcooking.com/recipe/','A good recipe','A recipe description','')

    def pin(self,index=1,status='ready'):
        pin=s.create_pin(self.article,workflow='csv')
        data=io.BytesIO();image=Image.new('RGB',(80,120),'white');draw=ImageDraw.Draw(image)
        for bit in range(8):
            if index&(1<<bit):draw.rectangle((bit*10,0,bit*10+9,119),fill='black')
        image.save(data,'PNG')
        pin.update(image=s.image_save(data.getvalue()),media_url=f'https://keepupcooking.com/uploads/design-{index}.jpg',
                   board_name='Vietnamese recipes/Dinners',scheduled_at='2030-07-01T12:15:00+02:00',
                   status=status,keywords='dinner, easy')
        self.store(pin);return pin

    def store(self,pin):
        with s.db() as c:
            keys=[key for key in pin if key!='id']
            c.execute('UPDATE pins SET '+','.join(k+'=?' for k in keys)+' WHERE id=?',[pin[k] for k in keys]+[pin['id']])

    def season(self,name='Christmas',start='2026-11-15',end='2026-12-25',annual=True):
        return s.save_season({'site':'KUC','name':name,'start_date':start,'end_date':end,'annual':annual})

    def assign(self,tags=(),limited=False,annual_limit=3):
        return s.save_article_policy({'id':self.article['id'],'limited':limited,'annual_limit':annual_limit,'season_ids':[t['id'] for t in tags]})

    def test_csv_quotes_unicode_and_central_european_time(self):
        pin=self.pin();pin.update(title='Phở, "family style"',description='Line one\nLine two');self.store(pin)
        result=s.create_csv_batch('KUC',[pin['id']]);batch,content=s.batch_csv(result['id'])
        parsed=list(csv.DictReader(io.StringIO(content.lstrip('\ufeff'))))
        self.assertEqual(list(parsed[0]),['Title','Media URL','Pinterest board','Thumbnail','Description','Link','Publish date','Keywords'])
        self.assertEqual(parsed[0]['Title'],pin['title']);self.assertEqual(parsed[0]['Description'],pin['description'])
        self.assertEqual(parsed[0]['Publish date'],'2030-07-01T12:15:00')
        self.assertEqual(parsed[0]['Pinterest board'],'Vietnamese recipes/Dinners')
        self.assertEqual(s.one('SELECT status FROM pins')['status'],'exported')

    def test_csv_uses_cet_cest_and_rolls_over_to_the_correct_european_date(self):
        pin=self.pin()
        for stored,expected in [
            ('2030-01-15T19:45:00Z','2030-01-15T20:45:00'),
            ('2030-07-15T18:45:00Z','2030-07-15T20:45:00'),
            ('2030-12-31T23:45:00Z','2031-01-01T00:45:00'),
            ('2031-01-01T02:45:00Z','2031-01-01T03:45:00'),
            ('2027-03-20T17:00:00Z','2027-03-20T18:00:00'),
            ('2027-03-28T00:30:00Z','2027-03-28T01:30:00'),
            ('2027-03-28T01:30:00Z','2027-03-28T03:30:00'),
        ]:
            pin['scheduled_at']=stored
            row=next(csv.DictReader(io.StringIO(s.csv_text([pin]))))
            self.assertEqual(row['Publish date'],expected)

    def test_old_new_york_and_utc_batches_download_as_cet_without_mutating_snapshot(self):
        pin=self.pin();pin.update(title='Phở, "family style"',description='Line one\nLine two',scheduled_at='2031-01-01T04:00:00Z');self.store(pin)
        result=s.create_csv_batch('KUC',[pin['id']]);before=s.one('SELECT * FROM pins WHERE id=?',(pin['id'],))
        original=s.one('SELECT * FROM export_batches WHERE id=?',(result['id'],))
        for legacy_time in ('2030-12-31T23:00:00','2031-01-01T04:00:00'):
            table=list(csv.reader(io.StringIO(original['csv_content'])));column=table[0].index('Publish date');table[1][column]=legacy_time
            stream=io.StringIO();csv.writer(stream).writerows(table);snapshot=stream.getvalue()
            with s.db() as c:c.execute('UPDATE export_batches SET csv_content=? WHERE id=?',(snapshot,result['id']))
            with patch.object(s,'wp_request') as wp,patch.object(s,'pinterest') as pinterest:
                _,content=s.batch_csv(result['id']);wp.assert_not_called();pinterest.assert_not_called()
            downloaded=list(csv.reader(io.StringIO(content)))
            self.assertEqual(downloaded[1][column],'2031-01-01T05:00:00')
            for index in range(len(table[0])):
                if index!=column:self.assertEqual(downloaded[1][index],table[1][index])
            self.assertEqual(s.one('SELECT csv_content FROM export_batches WHERE id=?',(result['id'],))['csv_content'],snapshot)
            self.assertEqual(s.one('SELECT * FROM pins WHERE id=?',(pin['id'],)),before)
            self.assertEqual(s.batch_csv(result['id'])[1],content)

    def test_saved_batch_with_unrecognized_date_is_not_silently_rewritten(self):
        result=s.create_csv_batch('KUC',[self.pin()['id']])
        batch=s.one('SELECT * FROM export_batches WHERE id=?',(result['id'],))
        table=list(csv.reader(io.StringIO(batch['csv_content'])));table[1][table[0].index('Publish date')]='2030-07-09T15:00:00'
        stream=io.StringIO();csv.writer(stream).writerows(table)
        with s.db() as c:c.execute('UPDATE export_batches SET csv_content=? WHERE id=?',(stream.getvalue(),result['id']))
        with self.assertRaisesRegex(ValueError,'locked Pin'):s.batch_csv(result['id'])

    def test_limited_keeps_two_approvals_and_blocks_another(self):
        pins=[self.pin(index) for index in (1,2,3)];self.assign(limited=True,annual_limit=2)
        self.assertEqual(len(s.rows("SELECT id FROM pins WHERE status='ready'")),2)
        blocked=next(p for p in s.rows('SELECT * FROM pins') if p['status']=='draft')
        with self.assertRaisesRegex(ValueError,'Limited'):s.validate_csv_pin(blocked)
        self.assertEqual(s.create_pin(self.article,workflow='csv')['status'],'draft')
        blocked['status']='ready';self.store(blocked)
        with self.assertRaisesRegex(ValueError,'Limited'):s.create_csv_batch('KUC',[blocked['id']])
        self.assertFalse(s.rows('SELECT * FROM export_batches'))

    def test_season_boundaries_and_new_year(self):
        tag=self.season(start='2026-12-20',end='2027-01-07');self.assign([tag])
        for when in ['2030-12-20T12:00:00Z','2031-01-07T12:00:00Z']:
            self.assertEqual(s.article_rule_error(self.article['id'],when),'')
        for when in ['2030-12-19T12:00:00Z','2031-01-08T12:00:00Z']:
            self.assertIn('Outside',s.article_rule_error(self.article['id'],when))

    def test_specific_year_and_multiple_tags(self):
        tag=self.season('Spring event','2030-04-01','2030-04-10',False);self.assign([tag])
        self.assertEqual(s.article_rule_error(self.article['id'],'2030-04-10T12:00:00Z'),'')
        self.assertIn('Outside',s.article_rule_error(self.article['id'],'2031-04-10T12:00:00Z'))
        other=self.season();self.assign([tag,other])
        self.assertEqual(s.article_rule_error(self.article['id'],'2031-12-10T12:00:00Z'),'')

    def test_rule_uses_new_york_calendar_day(self):
        tag=self.season('New Year','2026-01-01','2026-01-01');self.assign([tag])
        self.assertEqual(s.article_rule_error(self.article['id'],'2030-01-01T05:30:00Z'),'')
        self.assertEqual(s.article_rule_error(self.article['id'],'2030-01-02T04:30:00Z'),'')
        self.assertIn('Outside',s.article_rule_error(self.article['id'],'2030-01-02T05:30:00Z'))

    def test_reimport_keeps_rules_and_season_edits_remove_approval(self):
        tag=self.season('Summer','2026-06-01','2026-08-31');self.assign([tag]);pin=self.pin()
        updated=s.save_article('KUC',self.article['url'],'New title','New excerpt','')
        self.assertEqual(updated['id'],self.article['id'])
        self.assertEqual(s.article_state()[0]['season_ids'],[tag['id']])
        s.save_season(dict(tag,site='KUC',start_date='2026-12-01',end_date='2026-12-25',annual=True))
        self.assertEqual(s.one('SELECT status FROM pins')['status'],'draft')

    def test_batch_is_atomic_and_cannot_reexport(self):
        first=self.pin(1);second=self.pin(2,status='draft')
        with self.assertRaises(ValueError):s.create_csv_batch('KUC',[first['id'],second['id']])
        self.assertFalse(s.rows('SELECT * FROM export_batches'))
        self.assertEqual(s.one('SELECT status FROM pins WHERE id=?',(first['id'],))['status'],'ready')
        batch=s.create_csv_batch('KUC',[first['id']])
        with self.assertRaises(ValueError):s.create_csv_batch('KUC',[first['id']])
        self.assertEqual(len(s.rows('SELECT * FROM export_batches')),1)
        s.change_batch_status({'id':batch['id'],'status':'void','not_uploaded':True})
        self.assertEqual(s.one('SELECT status FROM pins WHERE id=?',(first['id'],))['status'],'draft')
        with self.assertRaises(ValueError):s.batch_csv(batch['id'])

    def test_updated_limit_blocks_over_quota_unuploaded_batch(self):
        pins=[self.pin(index) for index in (1,2,3)]
        batch=s.create_csv_batch('KUC',[p['id'] for p in pins]);self.assign(limited=True,annual_limit=2)
        with self.assertRaisesRegex(ValueError,'Limited'):s.batch_csv(batch['id'])
        self.assertTrue(all(p['status']=='exported' for p in s.rows('SELECT * FROM pins')))

    def test_uploaded_batch_cannot_be_discarded(self):
        batch=s.create_csv_batch('KUC',[self.pin()['id']])
        with self.assertRaises(ValueError):s.change_batch_status({'id':batch['id'],'status':'void'})
        s.change_batch_status({'id':batch['id'],'status':'uploaded'})
        with self.assertRaises(ValueError):s.change_batch_status({'id':batch['id'],'status':'void','not_uploaded':True})
        self.assertEqual(s.one('SELECT status FROM pins')['status'],'uploaded')

    def test_200_pin_limit_and_duplicate_images(self):
        with self.assertRaisesRegex(ValueError,'200'):s.create_csv_batch('KUC',['x']*201)
        pins=[self.pin(i) for i in range(1,201)]
        result=s.create_csv_batch('KUC',[p['id'] for p in pins]);self.assertEqual(result['count'],200)
        _,content=s.batch_csv(result['id']);self.assertEqual(len(list(csv.DictReader(io.StringIO(content.lstrip('\ufeff'))))),200)

    def test_duplicate_image_and_description_limit(self):
        first=self.pin();second=self.pin()
        with self.assertRaisesRegex(ValueError,'same image'):s.create_csv_batch('KUC',[first['id'],second['id']])
        first['description']='x'*501
        with self.assertRaisesRegex(ValueError,'500'):s.validate_csv_pin(first)

    def test_local_image_urls_rejected(self):
        for url in ['http://localhost:8765/images/a.jpg','http://127.0.0.1/a.jpg','http://192.168.1.5/a.jpg','http://thing.local/a.jpg','file:///tmp/a.jpg']:
            with self.assertRaises(ValueError):s.public_media_url(url)

    def test_wordpress_upload_cache_and_no_secrets_in_state(self):
        pin=self.pin(status='draft');pin['media_url']='';self.store(pin)
        with patch.object(s,'wp_request',return_value={'capabilities':{'upload_files':True},'name':'Owner'}):
            s.connect_wordpress({'site':'KUC','username':'owner','password':'secret-value'})
        self.assertEqual(s.WP_CREDS['KUC']['username'],'owner')
        with patch.object(s,'wp_request',return_value={'id':88,'source_url':'https://keepupcooking.com/uploads/pin.jpg'}) as remote:
            result=s.upload_wordpress_image(pin['id']);s.upload_wordpress_image(pin['id'])
            self.assertEqual(remote.call_count,1)
        self.assertEqual(result['media_url'],'https://keepupcooking.com/uploads/pin.jpg')
        self.assertNotIn('secret-value',json.dumps(s.pin_state()+s.article_state()+s.batch_state()))

    def test_rules_and_csv_never_invoke_direct_publishing(self):
        pin=self.pin();s.TOKENS['KUC']='not-used'
        with s.db() as c:c.execute("INSERT INTO settings VALUES('publishing','true')")
        with patch.object(s,'pinterest') as remote:
            s.publish_due();s.create_csv_batch('KUC',[pin['id']]);s.publish_due();remote.assert_not_called()

    def test_old_database_migration_preserves_pins(self):
        with tempfile.TemporaryDirectory() as folder:
            old=Path(folder)/'old.sqlite3'
            with sqlite3.connect(old) as c:
                c.execute("CREATE TABLE pins(id TEXT PRIMARY KEY,site_id TEXT,article_id TEXT,title TEXT,description TEXT,alt_text TEXT,link TEXT,image TEXT,board_id TEXT DEFAULT '',scheduled_at TEXT DEFAULT '',status TEXT DEFAULT 'draft',error TEXT DEFAULT '',pinterest_id TEXT DEFAULT '',created_at TEXT)")
                c.execute("INSERT INTO pins(id,title,status) VALUES('old-pin','Keep this draft','draft')")
            with patch.object(s,'DB',old):
                s.init();pin=s.one('SELECT * FROM pins');self.assertEqual(pin['title'],'Keep this draft')
                self.assertEqual(pin['workflow'],'api');self.assertEqual(pin['board_name'],'')

    def test_expired_unuploaded_batch_is_blocked(self):
        pin=self.pin();batch=s.create_csv_batch('KUC',[pin['id']])
        with s.db() as c:c.execute("UPDATE pins SET scheduled_at='2020-01-01T10:00:00Z' WHERE id=?",(pin['id'],))
        with self.assertRaisesRegex(ValueError,'passed'):s.batch_csv(batch['id'])
        self.assertIn('passed',s.batch_state()[0]['blocked_reason'])

    def test_publisher_rechecks_limit(self):
        for index in (1,2):
            history=self.pin(index,status='published');history['scheduled_at']='2026-01-01T10:00:00Z';self.store(history)
        pin=self.pin(3,status='draft');self.assign(limited=True,annual_limit=2)
        pin.update(workflow='api',status='scheduled',board_id='123',scheduled_at='2026-01-01T10:00:00Z');self.store(pin)
        s.TOKENS['KUC']='not-used'
        with s.db() as c:c.execute("INSERT INTO settings VALUES('publishing','true')")
        with patch.object(s,'pinterest') as remote:s.publish_due();remote.assert_not_called()
        self.assertEqual(s.one('SELECT status FROM pins WHERE id=?',(pin['id'],))['status'],'draft')

    def test_credentials_cannot_follow_redirects(self):
        with self.assertRaisesRegex(ValueError,'redirected'):
            s.NoCredentialRedirect().redirect_request(None,None,302,'Moved',{},'https://other.example/')

    def test_http_create_to_csv_and_locked_images(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);old_port=s.PORT;s.PORT=server.server_port
        threading.Thread(target=server.serve_forever,daemon=True).start()
        opener=build_opener(ProxyHandler({}));base=f'http://localhost:{s.PORT}'
        def post(path,data):
            req=Request(base+'/api/'+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json','X-CSRF-Token':s.CSRF})
            with opener.open(req) as response:return json.load(response)
        try:
            legacy=s.create_pin(self.article)
            converted=post('csv-mode',{'id':legacy['id']});self.assertEqual(converted['workflow'],'csv')
            created=post('create',{'article':self.article['id']});self.assertEqual(created['workflow'],'csv')
            raw=io.BytesIO();Image.new('RGB',(20,30),'green').save(raw,'PNG')
            with patch.object(s,'http',return_value=raw.getvalue()):post('use-media',{'id':created['id'],'url':'https://keepupcooking.com/pin.jpg'})
            saved=post('save',{'id':created['id'],'board_name':'Recipes','scheduled_local':'2030-07-01T06:00','schedule_timezone':'America/New_York'})
            self.assertEqual(saved['board_name'],'Recipes')
            self.assertEqual(saved['scheduled_at'],'2030-07-01T10:00:00+00:00')
            self.assertEqual(saved['schedule_timezone'],'America/New_York')
            with self.assertRaises(HTTPError):post('save',{'id':created['id'],'scheduled_local':'2030-03-10T02:30'})
            with self.assertRaises(HTTPError):post('save',{'id':created['id'],'description':'x'*501})
            approved=post('approve',{'id':created['id']});self.assertEqual(approved['status'],'ready')
            batch=post('batch',{'site':'KUC','ids':[created['id']]})
            with opener.open(base+batch['download_url']) as response:
                self.assertIn('attachment',response.headers['Content-Disposition'])
                self.assertIn('-CET-CEST.csv',response.headers['Content-Disposition'])
                self.assertIn('2030-07-01T12:00:00',response.read().decode())
            with self.assertRaises(HTTPError):post('save',{'id':created['id'],'title':'Locked'})
            with self.assertRaises(HTTPError):post('use-media',{'id':created['id'],'url':'https://keepupcooking.com/other.jpg'})
            draft=self.pin(5,status='draft')
            import base64
            normalized=post('image',{'id':draft['id'],'data':base64.b64encode(raw.getvalue()).decode()})
            self.assertEqual(normalized['media_url'],'')
            s.WP_CREDS['KUC']={'username':'owner','password':'never-return-this'}
            with opener.open(base+'/api/state') as response:raw_state=response.read().decode()
            self.assertNotIn('never-return-this',raw_state)
            post('article-policy',{'id':self.article['id'],'limited':True,'annual_limit':2,'season_ids':[]})
            with opener.open(base+batch['download_url']) as response:self.assertEqual(response.status,200)
        finally:server.shutdown();server.server_close();s.PORT=old_port

if __name__=='__main__':unittest.main()
