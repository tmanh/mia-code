"""Typography and photo fitting shared by the reference-based templates."""

from functools import lru_cache
import math
from pathlib import Path
import re
from urllib.parse import urlparse

from PIL import Image, ImageChops, ImageDraw, ImageFont

import reference_food
import reference_travel
import reference_prague
import rich_text
from editorial_templates import font


WIDTH, HEIGHT = 1000, 1778
DESIGN_HEIGHT = 1500
SPECS = {**reference_travel.SPECS, **reference_food.SPECS, **reference_prague.SPECS}
MAC_FONTS = Path('/System/Library/Fonts/Supplemental')
FONTS = {
    'display': ('Didot.ttc', 2, 'display'),
    'bodoni': ('Bodoni 72.ttc', 2, 'display'),
    'bodoni_italic': ('Bodoni 72.ttc', 1, 'italic'),
    'serif': ('Georgia.ttf', 0, 'serif'),
    'bold': ('Georgia Bold.ttf', 0, 'serif'),
    'serif_bold': ('Georgia Bold.ttf', 0, 'serif'),
    'times_bold': ('Times New Roman Bold.ttf', 0, 'serif'),
    'italic': ('Georgia Italic.ttf', 0, 'italic'),
    'sans': ('Arial Bold.ttf', 0, 'sans'),
    'sans_light': ('Arial.ttf', 0, 'sans'),
    'script': ('SnellRoundhand.ttc', 0, 'italic'),
    'script_heavy': ('Brush Script.ttf', 0, 'italic'),
}
TEXT_ROLES = ('eyebrow', 'headline', 'subhead', 'caption')
ROLE_LABELS = dict(zip(TEXT_ROLES, ('Small heading', 'Headline', 'Subtitle', 'Caption')))
ROLE_LABELS['site_name'] = 'Website footer'


@lru_cache(maxsize=512)
def reference_font(kind, size, bold=None, italic=None):
    filename, index, fallback = FONTS[kind]
    original_bold = kind in ('display', 'bodoni', 'bold', 'serif_bold', 'times_bold', 'sans', 'script_heavy')
    original_italic = kind in ('bodoni_italic', 'italic')
    target_bold = original_bold if bold is None else bold
    target_italic = original_italic if italic is None else italic
    if kind in ('script', 'script_heavy') and target_bold != original_bold:
        filename, index = 'SnellRoundhand.ttc', 1 if target_bold else 0
    elif (target_bold, target_italic) != (original_bold, original_italic) and kind not in ('script', 'script_heavy'):
        family = 'Arial' if kind in ('sans', 'sans_light') else 'Times New Roman' if kind == 'times_bold' else 'Georgia'
        if kind in ('bodoni', 'bodoni_italic') and not (target_bold and target_italic):
            filename, index = 'Bodoni 72.ttc', 1 if target_italic else 2 if target_bold else 0
        else:
            suffix = (' Bold' if target_bold else '') + (' Italic' if target_italic else '')
            filename, index = family + suffix + '.ttf', 0
        fallback = 'italic' if target_italic and family != 'Arial' else fallback
    path = MAC_FONTS / filename
    if path.exists():
        return ImageFont.truetype(str(path), size, index=index)
    return font(fallback, size)


def validate_text_layers(layers, roles=TEXT_ROLES):
    if not isinstance(layers, dict) or set(layers) - set(roles):
        raise ValueError('Choose valid text layers')
    cleaned = {}
    for role, options in layers.items():
        if not isinstance(options, dict) or options.keys() - {'font', 'scale', 'color', 'align', 'x', 'y'}:
            raise ValueError('Choose valid text layer settings')
        if 'font' in options and (not isinstance(options['font'], str) or options['font'] not in FONTS):
            raise ValueError('Choose a supported font')
        if 'align' in options and options['align'] not in ('left', 'center', 'right'):
            raise ValueError('Choose a supported text alignment')
        if 'color' in options and (not isinstance(options['color'], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', options['color'])):
            raise ValueError('Choose a valid text color')
        for key, low, high in [('x', -WIDTH, WIDTH), ('y', -HEIGHT, HEIGHT), ('scale', .5, 1.8)]:
            if key in options:
                value = options[key]
                if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
                    raise ValueError('Keep text position and size within the editor limits')
        if options:
            cleaned[role] = dict(options)
    return cleaned


def pixel_y(y):
    return round(y * HEIGHT / DESIGN_HEIGHT)


def pixel_box(box):
    left, top, right, bottom = box
    return left, pixel_y(top), right, pixel_y(bottom)


def color(value, palette):
    return palette.get(value, value)


def website_brand(url):
    hostname = (urlparse(url).hostname or '').removeprefix('www.')
    return hostname.upper()


def reference_roles(spec):
    roles = dict(spec['text_roles'])
    if spec.get('footer'):
        left, top, right, bottom = spec['footer']
        roles['site_name'] = {
            'box': (left + 205, top + 5, right - 205, bottom - 5),
            'font': spec.get('footer_font','sans_light'), 'size': spec.get('footer_font_size', min(28, max(12, pixel_y(bottom - top) // 3))),
            'color': spec.get('footer_fg', 'paper'), 'max_lines': 1,
        }
    return roles


def describe_roles(rules, limits):
    return [{'id': role, 'label': rule.get('label', ROLE_LABELS.get(role, role.replace('_', ' ').capitalize())),
             'auto': role == 'site_name', 'limit': limits.get(role, 100)} for role, rule in rules.items()]


def text_lines(draw, value, chosen, width):
    lines = []
    for paragraph in value.splitlines():
        line = ''
        for word in paragraph.split():
            combined = (line + ' ' + word).strip()
            if line and draw.textlength(combined, font=chosen) > width:
                lines.append(line)
                line = word
            else:
                line = combined
        if line:
            lines.append(line)
    return lines


def role_style(role, rule, typography, palette, adjustments):
    family = typography['family']
    kind = rule.get('font', 'display' if role == 'headline' else 'italic')
    if family == 'modern':
        kind = 'sans'
    elif family in ('classic', 'editorial') and role == 'headline':
        kind = 'serif' if family == 'classic' else 'display'
    align = rule.get('align', 'center') if typography['align'] == 'reference' else typography['align']
    return {
        'font': adjustments.get('font', kind),
        'color': adjustments.get('color', color(rule.get('color', 'ink'), palette)),
        'align': adjustments.get('align', align),
        'size': rule.get('size', 90 if role == 'headline' else 36),
        'scale': typography['scale'] * adjustments.get('scale', 1),
    }


def draw_role(draw, value, box, role, rule, typography, style):
    if not value.strip():
        return
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    if width <= 0 or height <= 0:
        return
    if rule.get('uppercase') or (role == 'headline' and typography['uppercase']):
        value = value.upper()
    max_size = max(10, round(style['size'] * style['scale']))
    max_lines = max(value.count('\n') + 1, rule.get('max_lines', 1 if role == 'eyebrow' else 2))
    for size in range(max_size, 8, -1):
        chosen = reference_font(style['font'], size)
        gap = max(1, round(size * rule.get('line_gap', .10)))
        lines = text_lines(draw, value, chosen, width)
        boxes = [draw.textbbox((0, 0), line, font=chosen) for line in lines]
        total = sum(b[3] - b[1] for b in boxes) + gap * (len(boxes) - 1)
        if len(lines) <= max_lines and total <= height and all(b[2] - b[0] <= width for b in boxes):
            break
    else:
        raise ValueError('Shorten the ' + ('headline' if role == 'headline' else role) + ' to fit this template.')
    y = top + {'top': 0, 'center': (height - total) / 2, 'bottom': height - total}[rule.get('vertical', 'center')]
    for line, bounds in zip(lines, boxes):
        length = bounds[2] - bounds[0]
        x = {'left': left, 'right': right - length, 'center': left + (width - length) / 2}[style['align']]
        draw.text((x - bounds[0], y - bounds[1]), line, font=chosen,
                  fill=style['color'])
        y += bounds[3] - bounds[1] + gap


def draw_footer(base, spec, palette):
    if not spec.get('footer'):
        return
    left, top, right, bottom = pixel_box(spec['footer'])
    draw = ImageDraw.Draw(base)
    background = color(spec.get('footer_bg', 'ink'), palette)
    foreground = color(spec.get('footer_fg', 'paper'), palette)
    draw.rectangle((left, top, right - 1, bottom - 1), fill=background)
    y = (top + bottom) // 2
    for x1, x2 in ((left + 60, left + 180), (right - 180, right - 60)):
        draw.line((x1, y, x2, y), fill=foreground, width=1)


def scaled_role_box(box, scale, alignment, canvas_size):
    left, top, right, bottom = box
    grow_x = (right - left) * (scale - 1)
    grow_y = (bottom - top) * (scale - 1)
    anchor = {'left': 0, 'center': .5, 'right': 1}[alignment]
    return (max(0, round(left - grow_x * anchor)), max(0, round(top - grow_y / 2)),
            min(canvas_size[0], round(right + grow_x * (1 - anchor))),
            min(canvas_size[1], round(bottom + grow_y / 2)))


def render_layers(shape, photos, url, text, settings, typography, fitted, text_position):
    spec = SPECS[shape]
    palette = {key: settings[key] for key in ('ink', 'paper', 'accent')}
    module = reference_food if shape in reference_food.SPECS else reference_prague if shape in reference_prague.SPECS else reference_travel

    def fit_reference(photo, size, focus):
        width, height = size
        fitted_photo = fitted(photo, (width, pixel_y(height)), focus)
        return fitted_photo.resize(size, Image.Resampling.LANCZOS)

    args = (shape, photos, settings.get('focus', []), palette['ink'], palette['paper'], palette['accent'])
    if module is reference_food:
        base, photo_mask = module.draw_base(*args, fitted, canvas_size=(WIDTH, HEIGHT))
    else:
        base, photo_mask = module.draw_base(*args, fit_reference)
        base = base.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        photo_mask = photo_mask.resize(base.size, Image.Resampling.BILINEAR)
    draw_footer(base, spec, palette)
    if spec.get('footer'):
        ImageDraw.Draw(photo_mask).rectangle(pixel_box(spec['footer']), fill=0)

    box = pixel_box(spec['text_box'])
    left, top, right, bottom = box
    default = {'x': left, 'y': top}
    position = text_position if text_position is not None else default
    if not isinstance(position, dict) or any(type(position.get(k)) not in (int, float) or not math.isfinite(position[k]) for k in ('x', 'y')):
        raise ValueError('Choose valid horizontal and vertical text positions')
    x_min, x_max = max(0, left - 12), min(WIDTH - (right - left), left + 12)
    y_min, y_max = max(0, top - 8), min(HEIGHT - (bottom - top), top + 8)
    position = {'x': max(x_min, min(x_max, round(position['x']))),
                'y': max(y_min, min(y_max, round(position['y'])))}
    roles = {role: {**rule, 'box': pixel_box(rule['box'])}
             for role, rule in reference_roles(spec).items()}
    return compose_layers(base, photo_mask, roles, {**text, 'site_name': website_brand(url)},
                          settings, typography, palette, box, position,
                          {'left': x_min, 'top': y_min, 'right': x_max, 'bottom': y_max})


def compose_layers(base, photo_mask, roles, text, settings, typography, palette, box, position, position_bounds):
    width, height = base.size
    left, top, _, _ = box
    default = {'x': left, 'y': top}
    canvas = Image.new('RGBA', base.size)
    layers = []
    layer_defaults = {}
    adjustments = validate_text_layers(settings.get('text_layers', {}), roles)
    text = {key: text.get(key, '') for key in roles}
    spans_by_role = rich_text.validate_styles(settings.get('text_runs', {}), text, FONTS)
    offset_x, offset_y = position['x'] - left, position['y'] - top
    for role, rule in roles.items():
        change = adjustments.get(role, {})
        style = role_style(role, rule, typography, palette, change)
        if settings.get('interactive'):
            layer_defaults[role] = role_style(role, rule, typography, palette, {})
        x0, y0, x1, y1 = scaled_role_box(rule['box'], change.get('scale', 1), style['align'], base.size)
        artwork = Image.new('RGBA', (x1 - x0, y1 - y0))
        draw = ImageDraw.Draw(artwork)
        bounds = (0, 0, artwork.width, artwork.height)
        spans = spans_by_role.get(role, [])
        if spans or '\n' in text[role]:
            rich_text.draw(draw, text[role], bounds, role, rule, typography, style, spans, reference_font)
        else:
            draw_role(draw, text[role], bounds, role, rule, typography, style)
        content = artwork.getbbox()
        if not content:
            continue
        artwork = artwork.crop(content)
        global_x, global_y = (0, 0) if role == 'site_name' else (offset_x, offset_y)
        origin_x, origin_y = x0 + content[0] + global_x, y0 + content[1] + global_y
        x = max(0, min(width - artwork.width, round(origin_x + change.get('x', 0))))
        y = max(0, min(height - artwork.height, round(origin_y + change.get('y', 0))))
        canvas.alpha_composite(artwork, (x, y))
        if settings.get('interactive'):
            layers.append({'role': role, 'x': x, 'y': y, 'width': artwork.width, 'height': artwork.height,
                           'offset_x': x - origin_x, 'offset_y': y - origin_y, 'artwork': artwork})

    alpha = canvas.getchannel('A')
    photo_area = None
    if photo_mask is not None:
        visible = ImageChops.multiply(photo_mask, ImageChops.invert(alpha))
        photo_area = round(sum(value * count for value, count in enumerate(visible.histogram())) / 255)
    # Keep the original group bounds for old previews and expand for independently moved text.
    left, top = position['x'], position['y']
    right, bottom = left + box[2] - box[0], top + box[3] - box[1]
    if content_bounds := alpha.getbbox():
        left, top = min(left, content_bounds[0]), min(top, content_bounds[1])
        right, bottom = max(right, content_bounds[2]), max(bottom, content_bounds[3])
    layer = canvas.crop((left, top, right, bottom))
    return base, layer, {
        'position': {'x': left, 'y': top}, 'group_position': position, 'default_position': default,
        'width': layer.width, 'height': layer.height, 'edit_layers': layers, 'layer_defaults': layer_defaults,
        'canvas_width': width, 'canvas_height': height, 'photo_area_pixels': photo_area,
        'photo_coverage': None if photo_area is None else photo_area / (width * height),
        'position_bounds': position_bounds,
    }
