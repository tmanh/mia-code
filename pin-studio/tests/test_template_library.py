import hashlib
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
from urllib.request import build_opener, ProxyHandler, Request
from PIL import Image

TEMP = tempfile.TemporaryDirectory()
os.environ['PIN_STUDIO_DATA'] = TEMP.name
spec = importlib.util.spec_from_file_location('library_studio', Path(__file__).parents[1] / 'server.py')
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class TemplateLibraryTests(unittest.TestCase):
    def setUp(self):
        s.init()
        with s.db() as connection:
            for table in ('design_templates', 'pins', 'articles', 'settings', 'hosted_images', 'approval_jobs', 'media_cleanup_jobs'):
                connection.execute('DELETE FROM ' + table)
        self.urls = ['https://keepupcooking.com/uploads/' + color + '.jpg' for color in ('red', 'blue', 'green')]
        self.raw = {}
        for url, color in zip(self.urls, ('red', 'blue', 'green')):
            image = Image.new('RGB', (400, 600), color)
            output = io.BytesIO(); image.save(output, 'JPEG'); self.raw[url] = output.getvalue()
        self.article = s.save_article('KUC', 'https://keepupcooking.com/recipe/', 'A recipe title', 'Description', self.urls[0])
        self.pin = s.create_pin(self.article, workflow='csv')

    def generate(self, pin=None, **changes):
        photos = {'photos': [{'url': url, 'alt': 'Photo'} for url in self.urls]}
        with patch.object(s, 'article_photo_choices', return_value=photos), patch.object(s, 'http', side_effect=lambda url: self.raw[url]):
            return s.apply_template({'id': (pin or self.pin)['id'], 'template_id': 'food-editorial', 'photos': self.urls[:2], **changes})

    def test_each_reference_has_a_distinct_photo_mask_and_editable_headline(self):
        photos = [Image.new('RGB', (400, 600), color) for color in ('red', 'blue', 'green')]
        arrangements = set()
        for item in s.template_library.BUILTINS:
            with self.subTest(template=item['id']):
                options = item['settings']
                spec = s.template_library.reference_spec(options['layout'])
                base, layer, geometry = s.template_library.render_layers(
                    photos, 'Your recipe or destination', 'https://example.com',
                    {**options, 'editorial_text': spec['sample']})
                self.assertEqual(base.size, (1000, 1778))
                self.assertGreater(geometry['photo_coverage'], .35)
                self.assertLess(geometry['photo_coverage'], .90)
                self.assertEqual(layer.mode, 'RGBA')
                self.assertIsNotNone(layer.getchannel('A').getbbox())
                arrangements.add(hashlib.sha256(base.tobytes()).digest())
        self.assertEqual(len(arrangements), len(s.template_library.BUILTINS))

    def test_ten_prague_presets_meet_photo_rule_and_have_editable_text_and_brand(self):
        photos=[Image.new('RGB',(800,1200),color) for color in ('red','blue','green')]
        items=[item for item in s.template_library.BUILTINS if item['id'].startswith('travel-prague-')]
        self.assertEqual(len(items),10)
        for item in items:
            with self.subTest(template=item['id']):
                spec=s.template_library.reference_spec(item['settings']['layout'])
                base,layer,geometry=s.template_library.render_layers(photos,'Your destination','https://keepupcooking.com',{**item['settings'],'editorial_text':spec['sample'],'interactive':True})
                self.assertGreaterEqual(geometry['photo_coverage'],.7)
                self.assertEqual(base.size,(1000,1778))
                roles={field['id'] for field in s.template_library.text_schema(item['settings']['layout'])}
                self.assertIn('headline',roles);self.assertIn('site_name',roles)
                rendered={entry['role'] for entry in geometry['edit_layers']}
                self.assertIn('headline',rendered);self.assertIn('site_name',rendered)
                self.assertTrue(all(name.startswith('prague-') for name in spec['sample_photos']))

    def test_new_template_slots_recolor_and_reopen_without_example_copy_or_photo_refetch(self):
        for template in ('travel-prague-explore','travel-prague-christmas','travel-prague-fairytale'):
            with self.subTest(template=template):
                pin=self.generate(template_id=template,photos=self.urls,editorial_text={'headline':'Actual recipe','caption':'Verified detail'})
                before=json.loads(pin['template_settings'])
                self.assertEqual(len(before['sources']),s.template_library.photo_count(before['layout']))
                self.assertEqual(before['editorial_text']['headline'],'Actual recipe')
                self.assertNotIn('PRAGUE',pin['template_settings']);self.assertEqual(pin['media_url'],'')
                with patch.object(s,'http') as remote:
                    changed=s.apply_template({'id':pin['id'],'ink':'#123456','text_layers':{'headline':{'x':8,'y':4,'color':'#6a2035'}}})
                    remote.assert_not_called()
                after=json.loads(changed['template_settings'])
                self.assertEqual(after['sources'],before['sources']);self.assertEqual(after['text_layers']['headline']['x'],8)
                self.assertEqual(changed['link'],pin['link']);self.assertEqual(changed['title'],pin['title']);self.assertEqual(changed['status'],'draft')

    def test_original_photo_led_layouts_remain_above_seventy_percent(self):
        photo = Image.new('RGB', (400, 600), 'red')
        for shape in s.template_library.SHAPES:
            with self.subTest(layout=shape):
                options = {'layout': 'library_' + shape, 'ink': '#332211', 'paper': '#ffdfab'}
                base, _, geometry = s.template_library.render_layers([photo], 'Your title', 'https://example.com', options)
                self.assertEqual(base.size, (1000, 1500))
                self.assertGreaterEqual(geometry['photo_coverage'], .7)

    def test_three_original_sources_and_settings_survive_reopening_and_recoloring(self):
        pin = self.generate(template_id='food-recipe', photos=self.urls,
                            editorial_text={'headline': 'Pork belly', 'eyebrow': 'Your recipe', 'subhead': 'With chestnuts'})
        before = json.loads(pin['template_settings'])
        self.assertEqual(len(before['sources']), 3)
        self.assertTrue(all(source['file'] != pin['image'] for source in before['sources']))
        with patch.object(s, 'http') as remote:
            changed = s.apply_template({'id': pin['id'], 'ink': '#123456', 'editorial_text': {'headline': 'New editable words'}})
            remote.assert_not_called()
        after = json.loads(changed['template_settings'])
        self.assertEqual(after['sources'], before['sources'])
        self.assertEqual(after['editorial_text']['headline'], 'New editable words')
        self.assertEqual(changed['status'], 'draft'); self.assertEqual(changed['media_url'], '')
        self.assertEqual(changed['link'], pin['link'])

    def test_saved_template_is_reusable_without_old_copy_photos_or_brand(self):
        first = self.generate(typography={'family': 'modern', 'scale': 1.15, 'align': 'left'},
                              editorial_text={'headline': 'Do not copy this recipe title'})
        saved = s.save_design_template({'pin_id': first['id'], 'name': 'My recipe style', 'category': 'food'})
        self.assertNotIn('sources', saved['settings'])
        self.assertNotIn('editorial_text', saved['settings'])
        self.assertNotIn('link', saved['settings'])
        other = s.save_article('KUC', 'https://keepupcooking.com/another/', 'Another recipe', '', self.urls[2])
        next_pin = s.create_pin(other, workflow='csv')
        result = self.generate(pin=next_pin, template_id=saved['id'], photos=[self.urls[2]])
        recipe = json.loads(result['template_settings'])
        self.assertEqual(recipe['editorial_text']['headline'], 'Another recipe')
        self.assertEqual(recipe['sources'][0]['url'], self.urls[2])
        self.assertEqual(recipe['typography']['family'], 'modern')
        self.assertEqual(result['link'], other['url'])
        self.assertNotIn('Do not copy', result['template_settings'])
        s.init()
        self.assertIn(saved['id'], [item['id'] for item in s.design_templates('KUC')])

    def test_saved_templates_are_website_scoped_and_archive_keeps_pins_editable(self):
        pin = self.generate()
        saved = s.save_design_template({'pin_id': pin['id'], 'name': 'Saved recipe'})
        self.assertNotIn(saved['id'], [item['id'] for item in s.design_templates('MW')])
        with self.assertRaises(ValueError): s.design_template(saved['id'], 'MW')
        pin = self.generate(template_id=saved['id'])
        s.archive_design_template({'id': saved['id'], 'site': 'KUC'})
        self.assertNotIn(saved['id'], [item['id'] for item in s.design_templates('KUC')])
        edited = s.apply_template({'id': pin['id'], 'template_id': saved['id'], 'ink': '#223344'})
        self.assertEqual(json.loads(edited['template_settings'])['ink'], '#223344')
        with self.assertRaises(ValueError): s.archive_design_template({'id': 'food-editorial', 'site': 'KUC'})

    def test_focus_zoom_and_source_crops_are_retained_without_refetching(self):
        pin = self.generate(photo_focus={self.urls[0]: {'x': .2, 'y': .8, 'zoom': 1.5}},
                            photo_crops={self.urls[0]: [.1, .1, .9, .9]})
        original = json.loads(pin['template_settings'])['sources']
        self.assertEqual(original[0]['focus']['zoom'], 1.5)
        with patch.object(s, 'http') as remote:
            pin = s.apply_template({'id': pin['id'], 'accent': '#b19933'})
            remote.assert_not_called()
        self.assertEqual(json.loads(pin['template_settings'])['sources'], original)

    def test_preview_and_save_template_do_not_publish_or_change_metadata(self):
        pin = self.generate()
        with patch.object(s, 'wp_request') as wordpress, patch.object(s, 'pinterest') as pinterest:
            preview = s.apply_template({'id': pin['id'], 'editorial_text': {'headline': 'A preview only'}}, preview=True)
            s.save_design_template({'pin_id': pin['id'], 'name': 'Keep this look'})
            wordpress.assert_not_called(); pinterest.assert_not_called()
        self.assertEqual(s.one('SELECT * FROM pins'), pin)
        self.assertTrue((s.ASSETS / preview['text_image']).exists())

    def test_moving_text_preserves_the_photography_band(self):
        pin = self.generate()
        preview = s.apply_template({'id': pin['id'], 'text_position': {'x': -100, 'y': -100}}, preview=True)
        self.assertEqual(preview['position']['y'], preview['position_bounds']['top'])
        self.assertGreaterEqual(preview['photo_coverage'], .7)

    def test_interactive_layers_move_independently_and_save_with_independent_crops(self):
        pin = self.generate(photos=[self.urls[0], self.urls[0]],
                            editorial_text={'headline': 'Pork belly', 'subhead': 'With chestnuts'})
        base = s.apply_template({'id': pin['id'], 'interactive': True}, preview=True)
        changed = {'headline': {'x': 70, 'y': -50, 'font': 'bold', 'color': '#a34014'}}
        crops = [{'x': .2, 'zoom': 1.6}, {'x': .8, 'zoom': 1.1}]
        options = {'id': pin['id'], 'text_layers': changed, 'photo_slot_focus': crops}
        preview = s.apply_template({**options, 'interactive': True}, preview=True)
        roles = {layer['role']: layer for layer in preview['layers']}
        original_roles = {layer['role']: layer for layer in base['layers']}
        self.assertEqual(roles['headline']['offset_x'], 70)
        self.assertEqual(roles['headline']['offset_y'], -50)
        self.assertEqual(roles['subhead']['x'], original_roles['subhead']['x'])
        self.assertTrue(roles['headline']['image'].startswith('data:image/png;base64,'))
        self.assertEqual(s.one('SELECT * FROM pins'), pin)
        saved = s.apply_template(options)
        reopened = json.loads(saved['template_settings'])
        self.assertEqual(reopened['text_layers'], changed)
        self.assertEqual(reopened['sources'][0]['url'], reopened['sources'][1]['url'])
        self.assertEqual([source['focus']['zoom'] for source in reopened['sources']], [1.6, 1.1])

    def test_reference_copy_includes_every_location_and_uses_the_registered_website(self):
        copy = {'headline':'Bruges\nBeyond the square', 'lower_caption':'Quiet corners', 'guide_note':'A one-day guide'}
        spans = {'headline':[{'start':0,'end':6,'font':'bodoni','scale':1.2,'color':'#913722'}],
                 'site_name':[{'start':0,'end':4,'italic':True}]}
        with s.db() as connection:
            connection.execute('UPDATE pins SET link=? WHERE id=?', ('https://elsewhere.example/post', self.pin['id']))
        saved = self.generate(template_id='travel-arches', editorial_text=copy, text_runs=spans)
        settings = json.loads(saved['template_settings'])
        self.assertEqual(settings['site_brand'], 'KEEPUPCOOKING.COM')
        self.assertEqual(settings['editorial_text']['guide_note'], 'A one-day guide')
        self.assertEqual(settings['text_runs'], spans)
        preview = s.apply_template({'id':saved['id'],'interactive':True}, preview=True)
        self.assertTrue({'lower_caption','guide_note','site_name'} <= {entry['role'] for entry in preview['layers']})
        updated = s.apply_template({'id':saved['id'],'editorial_text':{**copy,'headline':'A better title'}})
        self.assertEqual(json.loads(updated['template_settings'])['text_runs'], {'site_name':spans['site_name']})

    def test_mixed_formatting_and_line_breaks_work_on_the_older_photo_led_layout(self):
        photos = {'photos': [{'url':url,'alt':'Photo'} for url in self.urls]}
        options = {'id':self.pin['id'],'layout':'editorial_photo_hero','photos':[self.urls[0]],
                   'editorial_text':{'headline':'Café\n\nPork belly'},
                   'text_runs':{'headline':[{'start':0,'end':4,'bold':False,'italic':True,'color':'#9a3212'}]}}
        with patch.object(s,'article_photo_choices',return_value=photos), patch.object(s,'http',side_effect=self.raw.__getitem__):
            saved = s.apply_template(options)
        settings = json.loads(saved['template_settings'])
        self.assertEqual(settings['editorial_text']['headline'], 'Café\n\nPork belly')
        self.assertEqual(settings['text_runs'], options['text_runs'])
        preview = s.apply_template({'id':saved['id'],'interactive':True}, preview=True)
        self.assertEqual({entry['role'] for entry in preview['layers']}, {'headline','site_name'})
        self.assertEqual(preview['canvas_height'], 1500)

    def test_invalid_options_and_locked_pins_never_download(self):
        invalid = [dict(typography={'family': 'unknown'}), dict(typography={'scale': float('nan')}),
                   dict(typography={'scale': 9}), dict(motif='bad'), dict(accent='red'),
                   dict(photo_focus={self.urls[0]: {'zoom': 99}}), dict(template_id='missing')]
        for changes in invalid:
            with self.subTest(changes=changes), patch.object(s, 'http') as remote:
                with self.assertRaises(ValueError): s.apply_template({'id': self.pin['id'], 'template_id': 'food-editorial', **changes})
                remote.assert_not_called()
        for status in ('uploaded', 'exported', 'published'):
            with s.db() as c: c.execute('UPDATE pins SET status=? WHERE id=?', (status, self.pin['id']))
            with patch.object(s, 'http') as remote:
                with self.assertRaises(ValueError): self.generate()
                remote.assert_not_called()

    def test_long_headlines_wrap_without_leaving_the_text_layer(self):
        photo = Image.new('RGB', (400, 600), 'red')
        for family in s.template_library.FONTS:
            settings = {**s.template_library.BUILTINS[0]['settings'], 'typography': {'family': family, 'scale': 1.3, 'align': 'left'}}
            base, layer, geometry = s.template_library.render_layers([photo], 'How to make braised pork belly with chestnuts for a cozy family dinner', 'https://keepupcooking.com', settings)
            bbox = layer.getchannel('A').getbbox()
            self.assertGreaterEqual(bbox[0], 0); self.assertLessEqual(bbox[2], layer.width)
            self.assertLessEqual(bbox[3], layer.height)

    def test_http_catalog_thumbnail_and_save_require_csrf_for_writes(self):
        self.generate()
        server = ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        old_port = s.PORT; s.PORT = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        opener = build_opener(ProxyHandler({})); base = f'http://127.0.0.1:{s.PORT}'
        try:
            with opener.open(base + '/api/templates?site=KUC') as response:
                self.assertEqual(len(json.load(response)['templates']), len(s.template_library.BUILTINS))
            with opener.open(base + '/api/template-thumbnail?site=KUC&id=food-editorial') as response:
                self.assertEqual(response.headers['Content-Type'], 'image/jpeg')
                with Image.open(io.BytesIO(response.read())) as thumbnail: self.assertEqual(thumbnail.size, (270, 480))
            body = json.dumps({'pin_id': self.pin['id'], 'name': 'From the GUI'}).encode()
            with self.assertRaises(HTTPError): opener.open(Request(base + '/api/template-save', data=body))
            with opener.open(Request(base + '/api/template-save', data=body, headers={'X-CSRF-Token': s.CSRF})) as response:
                self.assertEqual(json.load(response)['name'], 'From the GUI')
        finally:
            server.shutdown(); server.server_close(); s.PORT = old_port


if __name__ == '__main__': unittest.main()
