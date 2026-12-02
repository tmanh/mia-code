import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from zoneinfo import ZoneInfo

TEMP=tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA']=TEMP.name
spec=importlib.util.spec_from_file_location('timezone_studio',Path(__file__).parents[1]/'server.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)


class NewYorkTimezoneTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('pins','articles','article_policies','seasons','export_batches'):
                c.execute('DELETE FROM '+table)

    def test_winter_and_summer_conversions(self):
        self.assertEqual(s.parse_new_york_time('2030-01-15T09:00'),'2030-01-15T14:00:00+00:00')
        self.assertEqual(s.parse_new_york_time('2030-07-15T09:00'),'2030-07-15T13:00:00+00:00')

    def test_spring_gap_rejected(self):
        with self.assertRaisesRegex(ValueError,'does not exist'):
            s.parse_new_york_time('2030-03-10T02:30')
        self.assertEqual(s.parse_new_york_time('2030-03-10T03:30'),'2030-03-10T07:30:00+00:00')

    def test_fall_repeated_hour_and_unchanged_save(self):
        self.assertEqual(s.parse_new_york_time('2030-11-03T01:30'),'2030-11-03T05:30:00+00:00')
        self.assertEqual(s.parse_new_york_time('2030-11-03T01:30','2030-11-03T06:30:15Z'),'2030-11-03T06:30:15+00:00')

    def test_invalid_wall_times(self):
        for value in ['2030-02-30T09:00','2030-01-15T09:00Z','2030-01-15','2030-01-15T25:00','invalid']:
            with self.assertRaises(ValueError):s.parse_new_york_time(value)

    def test_existing_schedule_migration_keeps_instant(self):
        article=s.save_article('KUC','https://keepupcooking.com/recipe/','Recipe','Excerpt','')
        pin=s.create_pin(article,workflow='csv')
        with s.db() as c:
            c.execute("UPDATE pins SET schedule_timezone='Europe/Brussels',scheduled_at='2030-07-01T10:00:00+00:00' WHERE id=?",(pin['id'],))
        s.init();updated=s.one('SELECT * FROM pins WHERE id=?',(pin['id'],))
        self.assertEqual(updated['schedule_timezone'],'America/New_York')
        self.assertEqual(updated['scheduled_at'],'2030-07-01T10:00:00+00:00')
        newer=s.create_pin(article,workflow='csv');self.assertEqual(newer['schedule_timezone'],'America/New_York')

if __name__=='__main__':unittest.main()
