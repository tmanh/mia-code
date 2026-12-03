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
from urllib.request import build_opener, ProxyHandler, Request
from PIL import Image

TEMP = tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA'] = TEMP.name
spec = importlib.util.spec_from_file_location('template_studio', Path(__file__).parents[1] / 'server.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class TemplateOptionsTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as c:
            for table in ('pins', 'articles', 'settings', 'hosted_images'):
                c.execute('DELETE FROM '+table)
        s.template_photos.CACHE.clear()
        self.red_url = 'https://keepupcooking.com/uploads/red.webp'
        self.blue_url = 'https://keepupcooking.com/uploads/blue.webp'
        self.article = s.save_article('KUC', 'https://keepupcooking.com/recipe/', 'Recipe', 'Description', self.red_url)
        self.pin = s.create_pin(self.article, workflow='csv')
        self.photos = {'photos': [{'url': self.red_url, 'alt': 'Red dish'}, {'url': self.blue_url, 'alt': 'Blue dish'}]}
        self.raw = {}
        for url, color in [(self.red_url, 'red'), (self.blue_url, 'blue')]:
            raw = io.BytesIO(); Image.new('RGB', (800, 1000), color).save(raw, 'WEBP', lossless=True)
            self.raw[url] = raw.getvalue()

    def generate(self, **options):
        with patch.object(s, 'article_photo_choices', return_value=self.photos), patch.object(s, 'http', side_effect=lambda url: self.raw[url]):
            return s.apply_template({'id': self.pin['id'], **options})

    def test_colors_preserve_original_source_and_copy_on_repeated_edits(self):
        first = self.generate(style='berry', photos=[self.red_url])
        metadata = json.loads(first['template_settings'])
        self.assertNotEqual(metadata['sources'][0]['file'], first['image'])
        with patch.object(s, 'http') as remote, patch.object(s, 'article_photo_choices') as choices:
            second = s.apply_template({'id': first['id'], 'style': 'custom', 'ink': '#123456', 'paper': '#f0d0b0'})
            remote.assert_not_called(); choices.assert_not_called()
        with Image.open(s.ASSETS/second['image']) as image:
            color = image.getpixel((950, 1350))
            self.assertTrue(all(abs(a-b) < 5 for a,b in zip(color, (240,208,176))))
            self.assertGreater(image.getpixel((500,300))[0], 240)
        for key in ('title','description','link','board_name','scheduled_at','alt_text'):
            self.assertEqual(second[key], first[key])
        self.assertEqual(json.loads(second['template_settings'])['sources'], metadata['sources'])
        self.assertEqual(second['status'], 'draft')
        self.assertEqual(second['media_url'], '')

    def test_switch_photo_and_split_layout(self):
        result = self.generate(style='gold', layout='split', photos=[self.red_url, self.blue_url])
        with Image.open(s.ASSETS/result['image']) as image:
            top, bottom = image.getpixel((500,200)), image.getpixel((500,1100))
            self.assertGreater(top[0], 240); self.assertLess(top[2], 10)
            self.assertGreater(bottom[2], 240); self.assertLess(bottom[0], 10)
            self.assertEqual(image.size, (1000,1500))
        self.assertEqual(len(json.loads(result['template_settings'])['sources']), 2)
        changed = self.generate(photos=[self.blue_url], layout='classic')
        with Image.open(s.ASSETS/changed['image']) as image:
            self.assertGreater(image.getpixel((500,200))[2], 240)

    def test_rejects_unrelated_photo_and_invalid_settings_before_download(self):
        for options in [dict(photos=['https://other.example/photo.jpg']), dict(ink='red'), dict(paper='bad'), dict(layout='other'), dict(style='other'), dict(photos='bad')]:
            with self.subTest(options=options), patch.object(s, 'http') as download, patch.object(s, 'article_photo_choices', return_value=self.photos):
                with self.assertRaises(ValueError): s.apply_template({'id':self.pin['id'], **options})
                download.assert_not_called()
        self.assertEqual(s.one('SELECT image FROM pins')['image'], '')

    def test_locked_removed_and_hosted_designs_are_protected(self):
        for field,value in [('status','uploaded'),('status','exported'),('removed_at','2030-01-01')]:
            with s.db() as c:c.execute('UPDATE pins SET '+field+'=? WHERE id=?',(value,self.pin['id']))
            with patch.object(s,'http') as remote:
                with self.assertRaises(ValueError):s.apply_template({'id':self.pin['id']})
                remote.assert_not_called()
            with s.db() as c:c.execute("UPDATE pins SET status='draft',removed_at='' WHERE id=?",(self.pin['id'],))
        with s.db() as c:
            c.execute('UPDATE pins SET media_url=? WHERE id=?',(self.red_url,self.pin['id']))
            c.execute('INSERT INTO hosted_images VALUES(?,?,?,?)',('KUC','image',self.red_url,'1'))
        with self.assertRaisesRegex(ValueError,'Remove'):s.apply_template({'id':self.pin['id']})

    def test_manual_replacement_clears_template_settings(self):
        pin = self.generate(photos=[self.red_url])
        s.attach_local_image(pin,self.raw[self.blue_url])
        self.assertEqual(pin['template_settings'],'')

    def test_text_preview_has_clean_background_and_does_not_change_the_pin(self):
        pin=self.generate(layout='split',photos=[self.red_url,self.blue_url])
        with patch.object(s,'http') as remote:
            preview=s.apply_template({'id':pin['id']},preview=True)
            remote.assert_not_called()
        self.assertEqual(s.one('SELECT * FROM pins'),pin)
        with Image.open(s.ASSETS/preview['text_image']) as title:
            self.assertEqual(title.mode,'RGBA')
            self.assertIsNotNone(title.getchannel('A').getbbox())
            self.assertEqual(title.size,(preview['width'],preview['height']))
        self.assertAlmostEqual(preview['default_position']['y']+preview['height']/2,738,delta=1)
        self.assertAlmostEqual(preview['default_position']['x']+preview['width']/2,500,delta=1)
        with Image.open(s.ASSETS/preview['base_image']) as base:
            # The editable background contains no baked title to leave behind.
            region=base.crop((100,620,900,860))
            extrema=region.getextrema()
            self.assertTrue(all(high-low<5 for low,high in extrema))

    def test_moved_text_position_is_saved_and_survives_color_changes(self):
        pin=self.generate(layout='split',photos=[self.red_url,self.blue_url])
        with patch.object(s,'http') as remote:
            moved=s.apply_template({'id':pin['id'],'text_position':{'x':20,'y':950}})
            recolored=s.apply_template({'id':pin['id'],'style':'gold'})
            preview=s.apply_template({'id':pin['id']},preview=True)
            remote.assert_not_called()
        self.assertEqual(json.loads(moved['template_settings'])['text_position'],{'x':20,'y':950})
        self.assertEqual(json.loads(recolored['template_settings'])['text_position'],{'x':20,'y':950})
        self.assertEqual(preview['position'],{'x':20,'y':950})
        for field in ('title','description','link','board_name','scheduled_at','alt_text'):
            self.assertEqual(pin[field],moved[field])

    def test_text_positions_are_clamped_and_invalid_positions_do_not_download(self):
        pin=self.generate(photos=[self.red_url])
        preview=s.apply_template({'id':pin['id'],'text_position':{'x':-100,'y':9999}},preview=True)
        self.assertEqual(preview['position'],{'x':0,'y':1500-preview['height']})
        for position in ({'x':float('nan'),'y':0},{'x':0,'y':float('inf')},{'x':'10','y':0},{'x':2},[1,2]):
            with self.subTest(position=position),patch.object(s,'http') as remote:
                with self.assertRaisesRegex(ValueError,'text positions'):
                    s.apply_template({'id':pin['id'],'text_position':position},preview=True)
                remote.assert_not_called()

    def test_switching_layout_recenters_title_without_an_explicit_position(self):
        pin=self.generate(layout='split',photos=[self.red_url])
        preview=s.apply_template({'id':pin['id'],'layout':'classic'},preview=True)
        self.assertAlmostEqual(preview['position']['y']+preview['height']/2,1170,delta=1)

    def test_editorial_layouts_keep_editable_text_and_original_photos(self):
        copy={'eyebrow':'Caramel','headline':'FLAN','subhead':'Smooth custard','caption':'Make it at home'}
        for layout in ('editorial_hero','editorial_masthead'):
            with self.subTest(layout=layout):
                pin=self.generate(layout=layout,photos=[self.red_url],editorial_text=copy,text_position=None)
                settings=json.loads(pin['template_settings'])
                self.assertEqual(settings['editorial_text'],copy)
                self.assertEqual(settings['layout'],layout)
                preview=s.apply_template({'id':pin['id']},preview=True)
                self.assertEqual(preview['width'],880)
                self.assertEqual(preview['height'],440)
                with Image.open(s.ASSETS/pin['image']) as image:self.assertEqual(image.size,(1000,1500))
                with patch.object(s,'http') as remote:
                    moved=s.apply_template({'id':pin['id'],'text_position':{'x':20,'y':500},'ink':'#113355'})
                    remote.assert_not_called()
                saved=json.loads(moved['template_settings'])
                self.assertEqual(saved['text_position'],{'x':20,'y':500})
                self.assertEqual(saved['editorial_text'],copy)

    def test_saved_source_crop_survives_color_and_heading_edits(self):
        pin=self.generate(layout='editorial_hero',photos=[self.red_url],photo_crops={self.red_url:[0,.2,1,.9]},editorial_text={'headline':'FLAN'})
        with patch.object(s,'http') as remote:
            changed=s.apply_template({'id':pin['id'],'style':'berry','editorial_text':{'headline':'CUSTARD'}})
            remote.assert_not_called()
        settings=json.loads(changed['template_settings'])
        self.assertEqual(settings['sources'][0]['crop'],[0,.2,1,.9])
        self.assertEqual(settings['editorial_text']['headline'],'CUSTARD')

    def test_photo_majority_presets_have_seventy_percent_real_photo_area(self):
        first=Image.new('RGB',(800,1200),'red');second=Image.new('RGB',(800,600),'blue')
        copy={'headline':'CHURROS','eyebrow':'Homemade','subhead':'Cinnamon sugar','caption':'Pipe and fry'}
        for layout in s.editorial_templates.PHOTO_LAYOUTS:
            with self.subTest(layout=layout):
                base,layer,geometry=s.editorial_templates.render_layers(first,'Churros',self.article['url'],'#153e35','#fff6e6',layout,copy,second=second)
                counts=dict((color,count) for count,color in base.getcolors(1_500_001))
                real_pixels=counts.get((255,0,0),0)+counts.get((0,0,255),0)
                self.assertEqual(real_pixels,geometry['photo_area_pixels'])
                self.assertGreaterEqual(real_pixels/1_500_000,.70)
                position=geometry['position'];title=(position['x'],position['y'],position['x']+geometry['width'],position['y']+geometry['height'])
                for left,top,right,bottom in geometry['photo_bounds']:
                    overlap=max(0,min(right,title[2])-max(left,title[0]))*max(0,min(bottom,title[3])-max(top,title[1]))
                    self.assertEqual(overlap,0)

    def test_photo_majority_duo_keeps_both_sources_and_coverage_when_saved(self):
        pin=self.generate(layout='editorial_photo_duo',photos=[self.red_url,self.blue_url],editorial_text={'headline':'CHURROS'})
        settings=json.loads(pin['template_settings'])
        self.assertEqual(len(settings['sources']),2)
        self.assertGreaterEqual(settings['photo_coverage'],.7)
        preview=s.apply_template({'id':pin['id']},preview=True)
        self.assertEqual(preview['width'],904)
        self.assertEqual(preview['height'],250)
        self.assertEqual(preview['photo_coverage'],settings['photo_coverage'])

    def test_invalid_editorial_copy_and_crop_are_rejected_before_fetching(self):
        for options in [dict(editorial_text={'headline':''}),dict(editorial_text={'headline':'x'*41}),dict(photo_crops={self.red_url:[0,-.1,1,1]}),dict(photo_crops={self.red_url:[0,0,1]}),dict(photo_crops=[] )]:
            with self.subTest(options=options),patch.object(s,'http') as remote:
                with self.assertRaises(ValueError):s.apply_template({'id':self.pin['id'],'layout':'editorial_masthead',**options})
                remote.assert_not_called()

    def test_preview_cannot_edit_exported_or_removed_pins(self):
        pin=self.generate(photos=[self.red_url])
        for status,removed in [('exported',''),('draft','2030-01-01')]:
            pin.update(status=status,removed_at=removed);self.store_pin(pin)
            with patch.object(s,'http') as remote:
                with self.assertRaises(ValueError):s.apply_template({'id':pin['id']},preview=True)
                remote.assert_not_called()

    def store_pin(self,pin):
        with s.db() as c:
            fields=[key for key in pin if key!='id']
            c.execute('UPDATE pins SET '+','.join(key+'=?' for key in fields)+' WHERE id=?',[pin[key] for key in fields]+[pin['id']])

    def test_photo_discovery_reads_article_deduplicates_and_caches(self):
        post = {'link':self.article['url'],'content':{'rendered':'''<img src="https://keepupcooking.com/uploads/red-300x300.webp" alt="Red"><img data-src="https://keepupcooking.com/uploads/blue.webp" alt="Blue"><img src="https://keepupcooking.com/logo.svg"><img src="https://keepupcooking.com/tiny.jpg" width="1"><img src="https://keepupcooking.com/uploads/small.jpg" srcset="https://keepupcooking.com/uploads/photo-300x300.jpg 300w, https://keepupcooking.com/uploads/photo.jpg 1200w">'''}}
        with patch.object(s,'http',return_value=json.dumps([post]).encode()) as remote:
            data=s.article_photo_choices(self.article['id'])
            self.assertEqual([x['url'] for x in data['photos']],[self.red_url,self.blue_url,'https://keepupcooking.com/uploads/photo.jpg'])
            s.article_photo_choices(self.article['id']);self.assertEqual(remote.call_count,1)
            s.article_photo_choices(self.article['id'],True);self.assertEqual(remote.call_count,2)

    def test_html_fallback_excludes_theme_images(self):
        content=b'<img src="https://keepupcooking.com/site-logo.jpg"><article><img src="https://keepupcooking.com/uploads/blue.webp" alt="Blue"></article><img src="https://keepupcooking.com/footer.jpg">'
        with patch.object(s,'http',side_effect=[ValueError('REST unavailable'),content]):
            choices=s.article_photo_choices(self.article['id'])['photos']
        self.assertEqual([x['url'] for x in choices],[self.red_url,self.blue_url])

    def test_http_photo_choices_and_apply_are_local_only(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler);old_port=s.PORT;s.PORT=server.server_port
        threading.Thread(target=server.serve_forever,daemon=True).start()
        opener=build_opener(ProxyHandler({}));base=f'http://127.0.0.1:{s.PORT}'
        post={'link':self.article['url'],'content':{'rendered':f'<img src="{self.blue_url}">'}}
        def remote(url):return self.raw[url] if url in self.raw else json.dumps([post]).encode()
        try:
            with patch.object(s,'http',side_effect=remote),patch.object(s,'wp_request') as upload:
                with opener.open(base+'/api/article-photos?article='+self.article['id']) as response:
                    self.assertEqual(len(json.load(response)['photos']),2)
                request=Request(base+'/api/template',data=json.dumps({'id':self.pin['id'],'style':'plum','photos':[self.blue_url]}).encode(),headers={'Content-Type':'application/json','X-CSRF-Token':s.CSRF})
                with opener.open(request) as response:result=json.load(response)
                self.assertEqual(result['status'],'draft');self.assertEqual(result['media_url'],'')
                self.assertEqual(json.loads(result['template_settings'])['style'],'plum')
                saved=s.one('SELECT * FROM pins')
                preview_request=Request(base+'/api/template-preview',data=json.dumps({'id':self.pin['id'],'text_position':{'x':0,'y':0}}).encode(),headers={'Content-Type':'application/json','X-CSRF-Token':s.CSRF})
                with opener.open(preview_request) as response:preview=json.load(response)
                self.assertEqual(s.one('SELECT * FROM pins'),saved)
                with opener.open(base+'/images/'+preview['text_image']) as response:
                    self.assertEqual(response.headers.get_content_type(),'image/png')
                    self.assertEqual(response.read(8),b'\x89PNG\r\n\x1a\n')
                upload.assert_not_called()
        finally:
            server.shutdown();server.server_close();s.PORT=old_port


if __name__=='__main__':unittest.main()
