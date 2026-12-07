import base64
from datetime import datetime,timedelta,timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

TEMP=tempfile.TemporaryDirectory();os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('auto_import_studio',Path(__file__).parents[1]/'server.py');s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
a=s.pin_import_auto
NOW=datetime(2026,12,6,14,tzinfo=timezone.utc)
def article(id,title,path=None):return {'id':id,'site_id':'KUC','title':title,'description':'Read the full recipe.','url':'https://keepupcooking.com/'+(path or id)+'/','image_url':''}
def lines(text):return [{'text':text,'confidence':.95,'height':.04}]
def pin(id='p',link='https://keepupcooking.com/test/',at='',site='KUC',status='draft',board=''):
 return {'id':id,'site_id':site,'article_id':'a','title':'Test','link':link,'scheduled_at':at,'status':status,'removed_at':'','board_name':board,'workflow':'csv'}

class MatchingTests(unittest.TestCase):
 def setUp(self):
  self.articles=[article('roundup','Top 10 Best Vietnamese Recipes of 2026 (According to TasteAtlas)','top-10-best-vietnamese-recipes-2026'),article('coffee','Vietnamese Salted Coffee'),article('chicken','Vietnamese Chicken Rice'),article('flan','Flan Recipe'),article('purin','Japanese Flan Purin')]
 def test_roundup_matches_artwork_with_count_and_year(self):
  result=a.match_article(self.articles,lines("2026’s Best Vietnamese Recipes 10 mouthwatering dishes to save now"),'image.png','https://keepupcooking.com')
  self.assertTrue(result['matched']);self.assertEqual(result['article']['id'],'roundup')
 def test_undated_artwork_can_match_a_dated_roundup(self):
  for text in ('10 Best Vietnamese Recipes to Try','10 Must-Try Vietnamese Recipes','Top Vietnamese Recipes 10 delicious dishes everyone should try'):
   result=a.match_article(self.articles,lines(text),'roundup.png','https://keepupcooking.com')
   self.assertTrue(result['matched'],text);self.assertEqual(result['article']['id'],'roundup')
 def test_small_caption_words_do_not_overrule_the_headline(self):
  artwork=[{'text':'10 BEST VIETNAMESE RECIPES','height':.08},{'text':'Flavor-packed favorites for your kitchen','height':.015}]
  result=a.match_article(self.articles+[article('kitchen','Kitchen Favorites Cooking Tips')],artwork,'image.png','https://keepupcooking.com')
  self.assertTrue(result['matched']);self.assertEqual(result['article']['id'],'roundup')
 def test_undated_artwork_needs_review_when_two_years_are_possible(self):
  previous=article('old','Top 10 Best Vietnamese Recipes of 2025','top-10-best-vietnamese-recipes-2025')
  self.assertFalse(a.match_article(self.articles+[previous],lines('10 Best Vietnamese Recipes'),'image.png','https://keepupcooking.com')['matched'])
 def test_filename_alone_cannot_confirm_article(self):
  result=a.match_article(self.articles,[],'top-10-best-vietnamese-recipes-2026.png','https://keepupcooking.com')
  self.assertFalse(result['matched'])
 def test_ambiguous_broad_topic_needs_review(self):
  result=a.match_article(self.articles,lines('Vietnamese Recipes'),'top-10-best-vietnamese-recipes-2026.png','https://keepupcooking.com')
  self.assertFalse(result['matched'])
 def test_conflicting_count_or_year_is_not_automatically_accepted(self):
  for text in ('20 Best Vietnamese Recipes of 2026','10 Best Vietnamese Recipes of 2025'):
   self.assertFalse(a.match_article(self.articles,lines(text),'roundup.png','https://keepupcooking.com')['matched'])
 def test_wrong_website_branding_blocks_suggestion(self):
  result=a.match_article(self.articles,lines('10 Best Vietnamese Recipes 2026 MIAWANDERS.COM'),'roundup.png','https://keepupcooking.com')
  self.assertIsNone(result['article']);self.assertFalse(result['matched'])
 def test_variant_promise_is_distinguished(self):
  articles=[article('paste','Lotus Seed Paste Recipe'),article('seed','How to Prepare Lotus Seeds'),article('dessert','Lotus Seed Dessert')]
  result=a.match_article(articles,lines('LOTUS SEED PASTE'),'seeds.png','https://keepupcooking.com')
  self.assertTrue(result['matched']);self.assertEqual(result['article']['id'],'paste')
 def test_specific_variant_does_not_confirm_generic_destination(self):
  result=a.match_article(self.articles,lines('Japanese Flan'),'flan.png','https://keepupcooking.com')
  self.assertFalse(result['matched'] and result['article']['id']=='flan')
 def test_board_reuses_same_article_and_avoids_narrow_roundup_board(self):
  target=self.articles[0];target['description']='Vietnamese chicken, coffee and pork dishes.'
  history=[pin('1','https://keepupcooking.com/other/',board='Vietnamese Chicken Recipes'),pin('2','https://keepupcooking.com/other/',board='Vietnamese recipes')]
  self.assertEqual(a.board_for(target,history,s.canonical_pin_url),'Vietnamese recipes')
  history.append(pin('3',target['url'],board='My exact saved board'))
  self.assertEqual(a.board_for(target,history,s.canonical_pin_url),'My exact saved board')
 def test_metadata_fills_supported_copy_and_limits(self):
  target=self.articles[0];target['description']='Recipe details '*100
  fields=a.fields_for(target,[],lines('10 Best Vietnamese Recipes 2026'),s.canonical_pin_url)
  self.assertLessEqual(len(fields['description']),500);self.assertLessEqual(len(fields['alt_text']),500)
  self.assertIn('10 Best Vietnamese Recipes 2026',fields['alt_text']);self.assertEqual(fields['board_name'],'')

class SchedulingTests(unittest.TestCase):
 def schedule(self,history=(),now=NOW,reserved=(),limit=0):return a.next_slot(pin('candidate'),list(history),now,s.canonical_pin_url,lambda _: '',reserved,limit)
 def test_future_slot_in_european_window(self):
  at=s.parse_date(self.schedule());self.assertGreaterEqual(at,NOW+timedelta(hours=1));self.assertTrue(s.auto_reschedule.in_publish_window(at))
 def test_two_days_and_48_hours_between_same_url(self):
  first=self.schedule();second=self.schedule([pin(at=first)])
  self.assertGreaterEqual((s.parse_date(second)-s.parse_date(first)).total_seconds(),48*3600)
  self.assertGreaterEqual((s.parse_date(second).astimezone(s.auto_reschedule.ZONE).date()-s.parse_date(first).astimezone(s.auto_reschedule.ZONE).date()).days,2)
 def test_daily_cap_and_pending_reservations(self):
  first=s.parse_date(self.schedule());history=[pin(str(i),'https://keepupcooking.com/other-'+str(i),first.isoformat()) for i in range(22)]
  self.assertGreater(s.parse_date(self.schedule(history)).astimezone(s.auto_reschedule.ZONE).date(),first.astimezone(s.auto_reschedule.ZONE).date())
  self.assertNotEqual(self.schedule(reserved=[pin(at=first.isoformat())]),first.isoformat())
 def test_removed_unpublished_drafts_do_not_reserve_dates(self):
  first=self.schedule();other=pin(at=first);other['removed_at']='2026-01-01'
  self.assertEqual(self.schedule([other]),first)
  other['status']='uploaded';self.assertNotEqual(self.schedule([other]),first)
 def test_annual_limit_counts_planned_drafts(self):
  history=[pin(str(i),at=f'2026-12-{10+i*2}T20:00:00+00:00') for i in range(3)]
  self.assertEqual(s.parse_date(self.schedule(history,limit=3)).astimezone(s.auto_reschedule.ZONE).year,2027)
 def test_european_window_during_different_us_dst_weeks(self):
  for now in (datetime(2027,3,20,12,tzinfo=timezone.utc),datetime(2027,10,31,12,tzinfo=timezone.utc),datetime(2027,7,1,12,tzinfo=timezone.utc)):
   self.assertTrue(s.auto_reschedule.in_publish_window(s.parse_date(self.schedule(now=now))))

class AutomaticImportIntegrationTests(unittest.TestCase):
 def setUp(self):
  s.init()
  with s.db() as c:
   for table in ('pins','articles','article_policies','approval_jobs'):c.execute('DELETE FROM '+table)
  self.article=s.save_article('KUC','https://keepupcooking.com/vietnamese-salted-coffee/','Vietnamese Salted Coffee','Make Vietnamese salted coffee.','')
  self.other=s.create_pin(self.article,'csv')
  with s.db() as c:c.execute("UPDATE pins SET board_name='Vietnamese Coffee Recipes' WHERE id=?",(self.other['id'],))
  raw=io.BytesIO();Image.new('RGB',(90,135),'red').save(raw,'PNG');self.payload={'site':'KUC','data':base64.b64encode(raw.getvalue()).decode(),'filename':'coffee.png'}
 def test_analyze_fills_all_fields_without_creating_or_uploading(self):
  before=s.rows('SELECT * FROM pins')
  with patch.object(a,'read_artwork',return_value=lines('Vietnamese Salted Coffee')),patch.object(s,'wp_request') as wp:
   result=s.analyze_pin_image(self.payload);wp.assert_not_called()
  self.assertTrue(result['matched']);fields=result['fields']
  self.assertTrue(all(fields[field] for field in ('title','description','alt_text','board_name','scheduled_at')))
  self.assertIn('CET',fields['publish_label']);self.assertEqual(s.rows('SELECT * FROM pins'),before)
 def test_explicit_article_selection_can_finish_unreadable_artwork(self):
  with patch.object(a,'read_artwork',side_effect=ValueError('unreadable')):
   result=s.analyze_pin_image({**self.payload,'article':self.article['id']})
  self.assertTrue(result['matched']);self.assertEqual(result['article']['id'],self.article['id'])
 def test_autofilled_import_is_ready_for_background_approval(self):
  result=s.import_pin_image({**self.payload,'article':self.article['id'],'auto_fill':True,'title':'Vietnamese Salted Coffee','alt_text':'Artwork with salted coffee text'})
  imported=result['pin'];s.validate_csv_pin(imported,require_media=False)
  s.WP_CREDS['KUC']={'username':'fixture','password':'fixture'}
  try:
   with patch.object(s,'wp_request',return_value={'id':1,'source_url':'https://keepupcooking.com/pin.webp'}) as wp:
    queued=s.queue_approvals([imported['id']]);wp.assert_not_called();self.assertEqual(queued['accepted'],[imported['id']])
    s.process_next_approval();self.assertEqual(wp.call_count,1)
   saved=s.one('SELECT * FROM pins WHERE id=?',(imported['id'],));self.assertEqual(saved['status'],'ready');self.assertTrue(saved['media_url'])
  finally:s.WP_CREDS.pop('KUC',None)
 def test_duplicate_fills_only_missing_editable_details(self):
  imported=s.import_pin_image({**self.payload,'article':self.article['id'],'title':'Keep my title'})['pin']
  result=s.import_pin_image({**self.payload,'article':self.article['id'],'auto_fill':True,'title':'New title','description':'New description','alt_text':'Overlay artwork'})
  self.assertTrue(result['duplicate']);saved=result['pin'];self.assertEqual(saved['title'],'Keep my title');self.assertEqual(saved['description'],self.article['description'])
  self.assertTrue(saved['board_name']);self.assertTrue(saved['scheduled_at']);self.assertEqual(saved['alt_text'],'Overlay artwork')
 def test_imports_replan_times_against_fresh_database(self):
  first=s.import_pin_image({**self.payload,'article':self.article['id'],'auto_fill':True})['pin']
  raw=io.BytesIO();Image.new('RGB',(90,135),'blue').save(raw,'PNG')
  second=s.import_pin_image({**self.payload,'data':base64.b64encode(raw.getvalue()).decode(),'article':self.article['id'],'auto_fill':True})['pin']
  self.assertGreaterEqual((s.parse_date(second['scheduled_at'])-s.parse_date(first['scheduled_at'])).total_seconds(),48*3600)

if __name__=='__main__':unittest.main()
