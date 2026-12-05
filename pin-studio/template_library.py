"""Reusable Pin layouts. Recipes contain editable settings, never baked-in copy."""
import math
from urllib.parse import urlparse
from PIL import Image, ImageDraw, ImageOps
import editorial_templates
from editorial_templates import font
import reference_render

TEXT_LIMITS = {'eyebrow': 80, 'headline': 100, 'subhead': 100, 'caption': 100}
FONTS = ('reference', 'editorial', 'classic', 'modern')
SHAPES = ('hero', 'masthead', 'duo', 'upper_pair', 'lower_pair', 'arches', 'circle')

# Photo areas are deliberately large; compact headings occupy the remaining space.
def spec(shape):
    if shape in ('hero', 'circle'):
        return [(20, 20, 980, 1160)], (32, 1180, 968, 1418)
    if shape == 'masthead':
        return [(20, 300, 980, 1440)], (32, 26, 968, 264)
    if shape == 'arches':
        return [(20, 260, 494, 1450), (506, 260, 980, 1450)], (32, 20, 968, 238)
    top = [(20, 20, 980, 590)]
    bottom = [(20, 880, 980, 1450)]
    if shape == 'upper_pair':
        top = [(20, 20, 494, 590), (506, 20, 980, 590)]
    if shape == 'lower_pair':
        bottom = [(20, 880, 494, 1450), (506, 880, 980, 1450)]
    return top + bottom, (32, 614, 968, 852)


def preset(key, name, category, shape, ink, paper, accent, description):
    layout = reference_render.SPECS[shape]
    ink, paper, accent = layout.get('palette', (ink, paper, accent))
    return {'id': key, 'name': name, 'category': category, 'builtin': True,
            'description': description, 'photo_count': layout['slots'], 'aspect_ratio': '9/16',
            'settings': {'layout': 'library_' + shape, 'style': 'custom', 'ink': ink,
                         'paper': paper, 'accent': accent, 'motif': 'rules',
                         'typography': {'family': 'reference', 'scale': 1, 'align': 'reference', 'uppercase': False}}}


BUILTINS = [
    preset('travel-one-day', 'One day · photo story', 'travel', 'travel_itinerary', '#173e35', '#f9f1df', '#9a3d28', 'An edge-to-edge scene, three lines of editorial type and two lower views.'),
    preset('travel-tower', 'Landmark · navy frame', 'travel', 'travel_landmark', '#152d43', '#f8efda', '#a6492f', 'One framed landmark photograph above a cream title card.'),
    preset('travel-first-time', 'First visit · title first', 'travel', 'travel_first_visit', '#173e35', '#faf7e8', '#983d28', 'A title-first masthead followed by two portrait views and a wide photograph.'),
    preset('travel-fairytale', 'Fairytale · berry & blush', 'travel', 'travel_fairytale', '#742238', '#f7e8df', '#a77360', 'A shadowed landscape photograph and two framed details on blush.'),
    preset('travel-bucket-list', 'Bucket list · green collage', 'travel', 'travel_bucket', '#173e35', '#f8efda', '#a5442b', 'Two upper photos, bold list typography, a colored ribbon and a wide lower view.'),
    preset('travel-train', 'Day trip · midnight', 'travel', 'travel_day_trip', '#fbf1d9', '#152d43', '#cfab6f', 'A navy masthead and a second title band separated by a tall photograph.'),
    preset('travel-city-collage', 'City guide · terracotta', 'travel', 'travel_city', '#fcf0d8', '#a34429', '#f7d8bf', 'A full-width upper photo, terracotta headline panel and two lower views.'),
    preset('travel-arches', 'Beyond the square · arches', 'travel', 'travel_arches', '#173e35', '#f9f1df', '#ae4b33', 'Two arched photographs below a stacked serif headline.'),
    preset('travel-route', 'Walking route · two views', 'travel', 'travel_route', '#152d43', '#f8efda', '#a3452f', 'A framed landmark and a low landscape with the route in the middle.'),
    preset('travel-christmas', 'Christmas · burgundy & gold', 'travel', 'travel_christmas', '#fff1d6', '#722035', '#ddb05c', 'A gold and cream masthead on burgundy above one framed photo.'),
    preset('food-editorial', 'Recipe · photo sandwich', 'food', 'food_sandwich', '#58200d', '#fbf2df', '#9d5929', 'A full-bleed dish, cream recipe title and rounded cooking photo.'),
    preset('food-circle', 'Recipe · circular detail', 'food', 'food_circle', '#361606', '#fff4df', '#a64113', 'A curved hero and a large circular cooking detail beside the headline.'),
    preset('food-one-pan', 'One pan · process collage', 'food', 'food_one_pan', '#37160a', '#f8edd6', '#9b4c23', 'An overhead dish, brush-edged headline and angled cooking inset.'),
    preset('food-autumn', 'Autumn · warm gold', 'food', 'food_autumn', '#fff0d3', '#3b1506', '#edb75c', 'A dark autumn masthead, gold lettering and a circular ingredient photo.'),
    preset('food-seasonal', 'Seasonal · ingredient story', 'food', 'food_seasonal', '#3a1609', '#f9ebce', '#a2441a', 'A brush-edged title between ingredient and finished-dish photos.'),
    preset('food-label', 'Recipe · framed label', 'food', 'food_label', '#411909', '#f9ebcf', '#a25117', 'An ornate central recipe label over two full-bleed photos.'),
    preset('food-recipe', 'Recipe · ingredients & method', 'food', 'food_recipe', '#551c07', '#fff0d4', '#994219', 'A warm masthead, a curved hero photo and two diagonal detail panels.'),
]
# Additional photo-led interpretations of the ten Prague posters supplied Dec 4.
for key,name,shape,description in (
 ('travel-prague-after-dark','After dark · navy & gold','after_dark','A large scene, gold editorial title, diamond dividers and a lower panoramic view.'),
 ('travel-prague-christmas','Christmas · gold masthead','christmas','A burgundy title-first poster with gold rules and one large framed photograph.'),
 ('travel-prague-sunrise','Sunrise to sunset · framed duo','sunrise','Two shadowed photographs around an oversized serif headline and italic journey line.'),
 ('travel-prague-beyond','Castle & beyond · asymmetric','beyond','A broad hero photo with a narrow title column and a framed detail on the right.'),
 ('travel-prague-views','Beautiful views · forest & gold','views','Two wide photographs separated by a forest-green editorial panel and gold details.'),
 ('travel-prague-explore','Eat, drink & explore · three photos','explore','An italic invitation, oversized destination, fine green border and three photographs.'),
 ('travel-prague-bucket','Bucket list · navy ribbon','bucket','A pair of upper photographs, cream headline card, red ribbon and a wide lower view.'),
 ('travel-prague-first','First time · framed question','first','One large gold-framed photo above a compact question and italic call to action.'),
 ('travel-prague-fairytale','Fairytale · burgundy double arches','fairytale','A double border and two tall arched photos below a burgundy editorial heading.'),
 ('travel-prague-guide','Travel guide · number & banner','guide','A large opening number, oversized destination, colored banner and two wide photos.'),
):
 BUILTINS.append(preset(key,name,'travel','travel_prague_'+shape,'#173e35','#fff8e7','#b18b3b',description+' Photos cover at least 70% at the default positions.'))

LAYOUTS = tuple('library_' + shape for shape in (*SHAPES, *reference_render.SPECS))


def reference_spec(layout):
    return reference_render.SPECS.get(layout.removeprefix('library_'))


def photo_count(layout):
    reference = reference_spec(layout)
    if reference:
        return reference['slots']
    return {'library_upper_pair': 3, 'library_lower_pair': 3, 'library_duo': 2,
            'library_arches': 2, 'library_circle': 2, 'split': 2, 'editorial_photo_duo': 2}.get(layout, 1)


def legacy_text_areas(layout):
    """Recreate the visible text areas of the 2:3 layouts for individual editing."""
    footer = {'font': 'sans', 'size': 20, 'color': 'paper', 'max_lines': 1}
    if layout in ('classic', 'split'):
        middle = layout == 'split'
        return {
            'headline': {'box': (70, 605 if middle else 965, 930, 870 if middle else 1375),
                         'font': 'sans', 'size': 76, 'max_lines': 5},
            'site_name': {**footer, 'box': (70, 1450 if middle else 1410, 935, 1491 if middle else 1455),
                          'size': 27, 'color': 'ink', 'align': 'left'},
        }
    if layout in ('editorial_hero', 'editorial_masthead'):
        top = 866 if layout == 'editorial_hero' else 70
        rows = ((0, 91, 'italic', 78), (93, 310, 'display', 236),
                (312, 370, 'sans', 30), (373, 440, 'italic', 35))
        footer_top = 1400 if layout == 'editorial_hero' else 1408
        footer = {**footer, 'box': (210, footer_top + 9, 790, footer_top + 52), 'size': 28}
    else:
        shape = layout.removeprefix('library_')
        if shape in SHAPES:
            _, (_, top, _, _) = spec(shape)
            footer = {**footer, 'box': (205, 1460, 795, 1484), 'size': 16}
        else:
            top = {'editorial_photo_hero':1180, 'editorial_photo_masthead':38, 'editorial_photo_duo':616}[layout]
            footer_top = {'editorial_photo_hero':1440, 'editorial_photo_masthead':1456, 'editorial_photo_duo':1464}[layout]
            footer = {**footer, 'box': (205, footer_top + 2, 795, min(1490, footer_top + 31))}
        rows = ((0, 47, 'italic', 44), (48, 177, 'display', 145),
                (178, 214, 'sans', 25), (215, 250, 'italic', 28))
    rules = {
        role: {'box': (48, top + low, 952, top + high), 'font': kind, 'size': size, 'max_lines': 2,
               'uppercase': role in ('headline', 'subhead') and not layout.startswith('library_')}
        for role, (low, high, kind, size) in zip(reference_render.TEXT_ROLES, rows)
    }
    rules['site_name'] = footer
    return rules


def text_schema(layout):
    reference = reference_spec(layout)
    if reference:
        rules = reference_render.reference_roles(reference)
        limits = {role: rule.get('limit', TEXT_LIMITS.get(role, 100)) for role, rule in rules.items()}
    else:
        rules = legacy_text_areas(layout)
        limits = editorial_templates.TEXT_LIMITS if layout in editorial_templates.LAYOUTS else TEXT_LIMITS
    return reference_render.describe_roles(rules, limits)


def editable_legacy_layers(base, old_geometry, layout, text, settings, brand_url):
    rules = legacy_text_areas(layout)
    boxes = [rule['box'] for role, rule in rules.items() if role != 'site_name']
    left = min(box[0] for box in boxes)
    top = min(box[1] for box in boxes)
    right = max(box[2] for box in boxes)
    bottom = max(box[3] for box in boxes)
    old_pos, old_default = old_geometry['position'], old_geometry['default_position']
    position = {
        'x': max(0, min(1000 - (right - left), left + old_pos['x'] - old_default['x'])),
        'y': max(0, min(1500 - (bottom - top), top + old_pos['y'] - old_default['y'])),
    }
    photo_boxes = old_geometry.get('photo_bounds')
    if not photo_boxes and layout.startswith('library_'):
        photo_boxes, _ = spec(layout.removeprefix('library_'))
    mask = old_geometry.get('photo_mask')
    if mask is None and photo_boxes:
        mask = Image.new('L', base.size)
        for x0, y0, x1, y1 in photo_boxes:
            mask.paste(photo_mask((x1-x0, y1-y0), layout == 'library_arches'), (x0, y0))
    typography = settings.get('typography') or {'family':'reference','scale':1,'align':'reference','uppercase':False}
    palette = {key:settings[key] for key in ('ink','paper','accent')}
    artwork = {**text, 'site_name':reference_render.website_brand(brand_url)}
    base, layer, geometry = reference_render.compose_layers(
        base, mask, rules, artwork, settings, typography, palette, (left, top, right, bottom),
        position, {'left':0,'top':0,'right':1000-(right-left),'bottom':1500-(bottom-top)})
    geometry['group_position'] = old_pos
    return base, layer, geometry


def validate_options(data):
    typography = data.get('typography') or {}
    if not isinstance(typography, dict):
        raise ValueError('Choose valid typography settings')
    result = {'family': typography.get('family', 'editorial'), 'scale': typography.get('scale', 1),
              'align': typography.get('align', 'center'), 'uppercase': typography.get('uppercase', False)}
    if result['family'] not in FONTS or result['align'] not in ('reference', 'left', 'center', 'right'):
        raise ValueError('Choose a valid font and text alignment')
    if type(result['scale']) not in (int, float) or not math.isfinite(result['scale']) or not .7 <= result['scale'] <= 1.3:
        raise ValueError('Text size must be between 70% and 130%')
    if type(result['uppercase']) is not bool:
        raise ValueError('Choose a valid uppercase setting')
    motif = data.get('motif', 'rules')
    if motif not in ('rules', 'brush', 'leaves', 'label'):
        raise ValueError('Choose a valid decoration style')
    return result, motif


def validate_text(value, title, schema=None):
    if value is None:
        value = {'headline': title}
    if not isinstance(value, dict):
        raise ValueError('Enter valid template text')
    limits = {entry['id']: entry['limit'] for entry in schema if not entry['auto']} if schema else TEXT_LIMITS
    result = {key: str(value.get(key, title if key=='headline' else '')) for key in limits}
    if not result['headline'].strip():
        raise ValueError('Add the display headline')
    if any(len(result[key]) > limit for key, limit in limits.items()):
        raise ValueError('Shorten the template text')
    return result


def validate_focus(value):
    if value is None:
        return {'x': .5, 'y': .5, 'zoom': 1}
    if not isinstance(value, dict):
        raise ValueError('Choose a valid photo focus')
    result = {key: value.get(key, default) for key, default in [('x', .5), ('y', .5), ('zoom', 1)]}
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in result.values()):
        raise ValueError('Choose a valid photo focus')
    if not 0 <= result['x'] <= 1 or not 0 <= result['y'] <= 1 or not 1 <= result['zoom'] <= 2.5:
        raise ValueError('Keep photo focus inside the image and zoom between 100% and 250%')
    return result


def fitted(photo, size, focus):
    focus = validate_focus(focus)
    photo = photo.convert('RGB')
    if focus['zoom'] > 1:
        width, height = photo.size
        cw, ch = width / focus['zoom'], height / focus['zoom']
        left, top = (width - cw) * focus['x'], (height - ch) * focus['y']
        photo = photo.crop((round(left), round(top), round(left + cw), round(top + ch)))
    return ImageOps.fit(photo, size, Image.Resampling.LANCZOS, centering=(focus['x'], focus['y']))


def photo_mask(size, arch=False):
    mask = Image.new('L', size, 255)
    if arch:
        radius = size[0] // 2
        mask.paste(0, (0, 0, size[0], radius))
        draw = ImageDraw.Draw(mask)
        draw.ellipse((0, 0, size[0] - 1, size[0] - 1), fill=255)
        draw.rectangle((0, radius, size[0], size[1]), fill=255)
    return mask


def wrap(draw, text, chosen, width):
    lines = []
    for paragraph in text.split('\n'):
        line = ''
        for word in paragraph.split():
            test = (line + ' ' + word).strip()
            if line and draw.textlength(test, font=chosen) > width:
                lines.append(line)
                line = word
            else:
                line = test
        if line:
            lines.append(line)
    return lines


def heading_layer(text, size, ink, accent, typography):
    width, height = size
    family = typography['family']
    kinds = {'eyebrow': 'italic' if family != 'modern' else 'sans',
             'headline': 'display' if family == 'editorial' else 'serif' if family == 'classic' else 'sans',
             'subhead': 'italic' if family != 'modern' else 'sans', 'caption': 'sans'}
    layer = Image.new('RGBA', size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    # Fit the whole heading as a group, including multiline headlines and long words.
    for base in range(round(144 * typography['scale']), 12, -1):
        rows = []
        for key in TEXT_LIMITS:
            value = text[key].upper() if key == 'headline' and typography['uppercase'] else text[key]
            chosen = font(kinds[key], max(12, round(base * {'eyebrow': .22, 'headline': 1, 'subhead': .28, 'caption': .18}[key])))
            for line in wrap(draw, value, chosen, width - 32):
                bbox = draw.textbbox((0, 0), line, font=chosen)
                rows.append((key, line, chosen, bbox, max(1, bbox[3] - bbox[1])))
        gap = max(5, round(base * .08))
        total = sum(row[4] for row in rows) + gap * max(0, len(rows) - 1)
        if total <= height - 12 and all(row[3][2] - row[3][0] <= width - 32 for row in rows):
            break
    else:
        raise ValueError('The heading is too long for this layout. Shorten it or use fewer supporting lines.')
    y = (height - total) / 2
    for key, line, chosen, bbox, line_height in rows:
        tw = bbox[2] - bbox[0]
        x = {'left': 16, 'center': (width - tw) / 2, 'right': width - tw - 16}[typography['align']]
        draw.text((x - bbox[0], y - bbox[1]), line, font=chosen, fill=accent if key in ('eyebrow', 'subhead') else ink)
        y += line_height + gap
    return layer


def render_layers(photos, title, url, settings, text_position=None):
    shape = settings['layout'].removeprefix('library_')
    if settings['layout'] not in LAYOUTS or not photos:
        raise ValueError('Choose a library layout and an article photo')
    typography, motif = validate_options(settings)
    text = validate_text(settings.get('editorial_text'), title, text_schema(settings['layout']))
    ink, paper, accent = settings['ink'], settings['paper'], settings.get('accent', settings['ink'])
    if shape in reference_render.SPECS:
        return reference_render.render_layers(shape, photos, url, text, {**settings, 'accent': accent},
                                              typography, fitted, text_position)
    if typography['family'] == 'reference':
        typography['family'] = 'editorial'
    if typography['align'] == 'reference':
        typography['align'] = 'center'
    base = Image.new('RGB', (1000, 1500), paper)
    visible = Image.new('L', base.size, 0)
    boxes, text_box = spec(shape)
    draw = ImageDraw.Draw(base)
    focus = settings.get('focus', [])
    for index, box in enumerate(boxes):
        left, top, right, bottom = box
        size = (right - left, bottom - top)
        mask = photo_mask(size, shape == 'arches')
        photo = fitted(photos[index % len(photos)], size, focus[index % len(focus)] if focus else None)
        base.paste(photo, (left, top), mask)
        visible.paste(mask, (left, top))
    if shape == 'circle':
        circle = (650, 774, 944, 1068)
        draw.ellipse((642, 766, 952, 1076), fill=paper)
        ImageDraw.Draw(visible).ellipse((642, 766, 952, 1076), fill=0)
        mask = Image.new('L', (294, 294), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 293, 293), fill=255)
        photo = fitted(photos[1 % len(photos)], mask.size, focus[1 % len(focus)] if focus else None)
        base.paste(photo, circle[:2], mask)
        visible.paste(255, circle[:2] + circle[2:], mask)
    draw.rectangle((8, 8, 991, 1491), outline=accent, width=2)
    tx, ty, tr, tb = text_box
    if motif == 'label':
        draw.rounded_rectangle((24, ty - 12, 976, tb + 12), radius=42, outline=accent, width=3)
        draw.rounded_rectangle((30, ty - 6, 970, tb + 6), radius=38, outline=accent, width=1)
    else:
        draw.line((70, ty - 8, 930, ty - 8), fill=accent, width=3 if motif == 'brush' else 1)
        draw.line((70, tb + 8, 930, tb + 8), fill=accent, width=3 if motif == 'brush' else 1)
    if motif == 'leaves':
        for x, direction in ((35, 1), (965, -1)):
            for y in (ty + 36, tb - 36):
                draw.ellipse((x - 10, y - 16, x + 10, y + 16), fill=accent)
                draw.line((x, y + 14, x + direction * 13, y + 28), fill=accent, width=2)
    # Footer is outside every photo mask.
    draw.rectangle((20, 1460, 980, 1484), fill=ink)
    brand = (urlparse(url).hostname or '').removeprefix('www.').upper()
    chosen = font('sans', 16)
    while draw.textlength(brand, font=chosen) > 860:
        brand = brand[:-1]
    bb = draw.textbbox((0, 0), brand, font=chosen)
    draw.text(((1000 - draw.textlength(brand, font=chosen)) / 2, 1465 - bb[1]), brand, font=chosen, fill=paper)
    layer = heading_layer(text, (tr - tx, tb - ty), ink, accent, typography)
    default = {'x': tx, 'y': ty}
    position = text_position if text_position is not None else default
    # Keep headings in the dedicated band so photo coverage remains valid after dragging.
    if not isinstance(position, dict) or any(type(position.get(k)) not in (int, float) or not math.isfinite(position[k]) for k in ('x', 'y')):
        raise ValueError('Choose valid horizontal and vertical text positions')
    position = {'x': max(0, min(1000 - layer.width, round(position['x']))), 'y': ty}
    visible_area = sum(visible.histogram()[1:])
    geometry = {'position': position, 'default_position': default, 'width': layer.width,
                'height': layer.height, 'canvas_width': 1000, 'canvas_height': 1500,
                'photo_area_pixels': visible_area, 'photo_coverage': visible_area / 1_500_000,
                'position_bounds': {'left': 0, 'top': ty, 'right': 1000 - layer.width, 'bottom': ty}}
    if settings.get('layered_text'):
        geometry['photo_mask'] = visible
    return base, layer, geometry
