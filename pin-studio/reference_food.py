"""Photo masks, decorative layers and editable text guides for the food references."""

import math

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter


SIZE = (1000, 1500)
CREAM = '#fff8eb'
DARK = '#391808'


def text_role(box, size, font, color='ink', align='center', max_lines=1, line_gap=.05, *, label):
    return {'box': box, 'size': size, 'font': font, 'color': color,
            'align': align, 'max_lines': max_lines, 'line_gap': line_gap, 'label': label}


def layout(photos, ink, paper, accent, roles, sample, *, sample_styles=None):
    boxes = [role['box'] for role in roles.values()]
    return {'slots': len(photos), 'sample_photos': photos, 'palette': (ink, paper, accent),
            'text_box': (min(b[0] for b in boxes), min(b[1] for b in boxes),
                         max(b[2] for b in boxes), max(b[3] for b in boxes)),
            'text_roles': roles, 'sample': sample, 'sample_styles': sample_styles or {}}


SPECS = {
    'food_sandwich': layout(['dish', 'pan'], '#55210e', '#fcf2e3', '#b68042', {
        'eyebrow': text_role((322, 799, 678, 899), 133, 'bodoni_italic', label='Opening word'),
        'headline': text_role((31, 890, 969, 1084), 118, 'times_bold', max_lines=2, label='Recipe name'),
        'subhead': text_role((190, 1089, 810, 1150), 62, 'bodoni_italic', label='Italic subtitle'),
        'caption': text_role((175, 1141, 825, 1158), 18, 'serif', label='Note above the cooking photo'),
    }, {'eyebrow': 'Easy', 'headline': 'Braised Pork Belly\nWith Chestnuts',
        'subhead': 'A glossy, savory braise', 'caption': ''}),
    'food_circle': layout(['dish', 'pan'], '#381d0e', '#fbf2e4', '#a34014', {
        'eyebrow': text_role((55, 859, 586, 938), 88, 'times_bold', align='left', label='Opening line'),
        'headline': text_role((53, 939, 648, 1180), 158, 'bodoni', 'accent', 'left', 2, label='Title beside the photo'),
        'subhead': text_role((54, 1186, 735, 1285), 101, 'times_bold', align='left', label='Title continuation'),
        'caption': text_role((58, 1318, 758, 1410), 59, 'serif', align='left', label='Note below the divider'),
    }, {'eyebrow': 'How to Make', 'headline': 'Braised\nPork Belly',
        'subhead': 'With Chestnuts', 'caption': 'Easy step-by-step inspiration'}),
    'food_one_pan': layout(['dish_detail', 'pan', 'chestnuts'], '#3c1608', '#fbecd3', '#9d4b28', {
        'eyebrow': text_role((742, 21, 959, 234), 85, 'script_heavy', '#e8c89c', 'right', 3, label='Script over the upper photo'),
        'headline': text_role((44, 1076, 641, 1309), 147, 'times_bold', align='left', max_lines=3, line_gap=.007, label='Recipe title'),
        'subhead': text_role((46, 1308, 647, 1374), 81, 'times_bold', align='left', label='Title continuation'),
        'caption': text_role((47, 1403, 671, 1460), 52, 'serif', align='left', label='Note below the divider'),
    }, {'eyebrow': 'Comfort\nin One\nPan', 'headline': 'One-Pan\nBraised\nPork Belly',
        'subhead': 'With Chestnuts', 'caption': 'Chestnut season dinner inspiration'}),
    'food_autumn': layout(['dish', 'chestnuts'], '#fff0d6', '#361406', '#e7aa55', {
        'eyebrow': text_role((122, 18, 878, 131), 115, 'script_heavy', 'accent', label='Script at the top'),
        'headline': text_role((75, 128, 925, 237), 149, 'bodoni', label='First title line'),
        'subhead': text_role((151, 231, 849, 342), 164, 'bodoni', 'accent', label='Accent title line'),
        'caption': text_role((510, 1222, 947, 1381), 68, 'script_heavy', DARK, 'center', 2, label='Text on the lower label'),
    }, {'eyebrow': 'Fall Comfort Food:', 'headline': 'Pork Belly &',
        'subhead': 'Chestnuts', 'caption': 'Warm flavors\nfor cooler days'}),
    'food_seasonal': layout(['chestnuts', 'dish', 'pan'], '#381607', '#fff0d6', '#a54219', {
        'photo_note': text_role((755, 19, 963, 146), 71, 'script_heavy', '#edbf8b', 'right', 2, label='Script over the ingredient photo'),
        'eyebrow': text_role((181, 524, 819, 600), 84, 'times_bold', 'accent', label='Lead-in on the banner'),
        'headline': text_role((94, 593, 906, 723), 177, 'times_bold', label='Main title on the banner'),
        'subhead': text_role((132, 714, 868, 794), 105, 'times_bold', 'accent', label='Accent line on the banner'),
        'caption': text_role((158, 792, 842, 855), 53, 'serif', label='Small note on the banner'),
    }, {'eyebrow': 'Rich and Savory', 'headline': 'Pork Belly',
        'subhead': 'With Chestnuts', 'caption': 'A comforting seasonal favorite',
        'photo_note': 'Fall\nFlavors'}),
    'food_label': layout(['dish_detail', 'chestnuts'], '#411907', '#ffedca', '#9b5b28', {
        'eyebrow': text_role((262, 646, 738, 741), 121, 'times_bold', label='Top of the plaque'),
        'headline': text_role((131, 737, 869, 945), 150, 'times_bold', max_lines=2, label='Main title on the plaque'),
        'subhead': text_role((192, 973, 808, 1036), 61, 'bodoni_italic', label='Italic line below the divider'),
        'caption': text_role((210, 1039, 790, 1065), 30, 'serif', label='Small note at the bottom of the plaque'),
    }, {'eyebrow': 'Tender', 'headline': 'Pork Belly &\nChestnuts',
        'subhead': 'A rich and cozy dinner idea', 'caption': ''},
        sample_styles={'headline': [{'start': 11, 'end': 12, 'color': '#a25117'}]}),
    'food_recipe': layout(['dish', 'chestnuts', 'pan'], '#4b1b09', '#fff1d9', '#9d4418', {
        'eyebrow': text_role((134, 5, 866, 127), 174, 'times_bold', label='Large lead word'),
        'headline': text_role((71, 124, 929, 202), 107, 'times_bold', label='Recipe name'),
        'subhead': text_role((268, 197, 732, 310), 150, 'script_heavy', 'accent', label='Script line'),
        'caption': text_role((114, 315, 886, 382), 56, 'serif', 'paper', label='Text on the ribbon'),
    }, {'eyebrow': 'Chestnut', 'headline': 'Braised Pork Belly',
        'subhead': 'Recipe', 'caption': 'Sweet, savory and deeply flavorful'}),
}


def mix(first, second, amount):
    first = ImageColor.getrgb(first) if isinstance(first, str) else first
    second = ImageColor.getrgb(second) if isinstance(second, str) else second
    return tuple(round(a * (1 - amount) + b * amount) for a, b in zip(first, second))


def paper_gradient(size, paper, tint, strength=.13, center_y=.47, radius_y=.55):
    alpha = Image.new('L', (100, 150))
    alpha.putdata([round(255 * min(1, math.hypot((x / 99 - .5) / .58,
                                                   (y / 149 - center_y) / radius_y)) ** 2)
                   for y in range(150) for x in range(100)])
    dark = Image.new('RGB', size, mix(paper, tint, strength))
    light = Image.new('RGB', size, paper)
    return Image.composite(dark, light, alpha.resize(size, Image.Resampling.BICUBIC))


class Path:
    """Bézier paths in template coordinates, independent of export resolution."""

    def __init__(self, x, y):
        self.points = [(x, y)]

    def line(self, x, y):
        self.points.append((x, y))
        return self

    def curve(self, cx1, cy1, cx2, cy2, x, y):
        x0, y0 = self.points[-1]
        # Sample long segments more densely than small decorative marks.
        length = math.hypot(cx1 - x0, cy1 - y0) + math.hypot(cx2 - cx1, cy2 - cy1) + math.hypot(x - cx2, y - cy2)
        samples = max(8, math.ceil(length / 6))
        for step in range(1, samples + 1):
            t = step / samples
            a = 1 - t
            self.points.append((a**3 * x0 + 3 * a*a*t * cx1 + 3 * a*t*t * cx2 + t**3 * x,
                                a**3 * y0 + 3 * a*a*t * cy1 + 3 * a*t*t * cy2 + t**3 * y))
        return self

    def close(self):
        return self.line(*self.points[0])

    def transformed(self, transform):
        path = Path(*transform(*self.points[0]))
        path.points = [transform(*point) for point in self.points]
        return path

    @classmethod
    def polyline(cls, points):
        first, *rest = points
        result = cls(*first)
        for point in rest:
            result.line(*point)
        return result


def ellipse_path(box):
    left, top, right, bottom = box
    cx, cy = (left + right) / 2, (top + bottom) / 2
    dx, dy = .55228475 * (right - cx), .55228475 * (bottom - cy)
    return (Path(cx, top).curve(cx + dx, top, right, cy - dy, right, cy)
            .curve(right, cy + dy, cx + dx, bottom, cx, bottom)
            .curve(cx - dx, bottom, left, cy + dy, left, cy)
            .curve(left, cy - dy, cx - dx, top, cx, top).close())


def rounded_rect(box, radius):
    left, top, right, bottom = box
    control = radius * .55228475
    return (Path(left + radius, top).line(right - radius, top)
            .curve(right - radius + control, top, right, top + radius - control, right, top + radius)
            .line(right, bottom - radius)
            .curve(right, bottom - radius + control, right - radius + control, bottom, right - radius, bottom)
            .line(left + radius, bottom)
            .curve(left + radius - control, bottom, left, bottom - radius + control, left, bottom - radius)
            .line(left, top + radius)
            .curve(left, top + radius - control, left + radius - control, top, left + radius, top).close())


class Composition:
    """Render photo clipping and decorative paths on the same pixel grid."""

    def __init__(self, photos, focus, ink, paper, accent, fitted, size):
        self.photos = photos
        self.focus = focus
        self.ink = ink
        self.paper = paper
        self.accent = accent
        self.fitted = fitted
        self.size = size
        self.sx, self.sy = size[0] / SIZE[0], size[1] / SIZE[1]
        self.base = paper_gradient(size, paper, accent)
        self.visible = Image.new('L', size)

    def pixel_point(self, x, y):
        return x * self.sx, y * self.sy

    def pixel_box(self, box):
        l, t, r, b = box
        return tuple(round(p) for p in (*self.pixel_point(l, t), *self.pixel_point(r, b)))

    def mask(self, path, bounds=None, width=None):
        points = [self.pixel_point(*p) for p in path.points]
        radius = width * (self.sx + self.sy) / 4 if width else 0
        if bounds is None:
            xs, ys = zip(*points)
            offset = radius + 3
            bounds = (max(0, math.floor(min(xs) - offset)), max(0, math.floor(min(ys) - offset)),
                      min(self.size[0], math.ceil(max(xs) + offset)), min(self.size[1], math.ceil(max(ys) + offset)))
        left, top, right, bottom = bounds
        size = (right - left, bottom - top)
        if min(size) <= 0:
            return Image.new('L', (0, 0)), bounds
        samples = 3
        scaled = [(round((x - left) * samples), round((y - top) * samples)) for x, y in points]
        mask = Image.new('L', (size[0] * samples, size[1] * samples))
        paint = ImageDraw.Draw(mask)
        if width:
            line_width = max(1, round(2 * radius * samples))
            paint.line(scaled, fill=255, width=line_width, joint='curve')
            cap_radius = line_width / 2
            for x, y in (scaled[0], scaled[-1]):
                paint.ellipse((x - cap_radius, y - cap_radius, x + cap_radius, y + cap_radius), fill=255)
        else:
            paint.polygon(scaled, fill=255)
        return mask.resize(size, Image.Resampling.LANCZOS), bounds

    def photo_pixels(self, index, size):
        slot = index % len(self.photos)
        focus = self.focus[slot] if slot < len(self.focus) else None
        return self.fitted(self.photos[slot], size, focus)

    def photo(self, index, box, clip=None, fade_top=0, fade_bottom=0):
        left, top, right, bottom = self.pixel_box(box)
        width, height = right - left, bottom - top
        pixels = self.photo_pixels(index, (width, height))
        if clip is None and not fade_top and not fade_bottom:
            self.base.paste(pixels, (left, top))
            self.visible.paste(255, (left, top, right, bottom))
            return
        mask = self.mask(clip, (left, top, right, bottom))[0] if clip is not None else Image.new('L', (width, height), 255)
        if fade_top or fade_bottom:
            start, end = round(fade_top * self.sy), round(fade_bottom * self.sy)
            ramp = Image.new('L', (1, height))
            ramp.putdata([round(255 * min(1, y / start if start else 1,
                                          (height - 1 - y) / end if end else 1)) for y in range(height)])
            mask = ImageChops.multiply(mask, ramp.resize((width, height), Image.Resampling.NEAREST))
        self.base.paste(pixels, (left, top), mask)
        self.visible.paste(255, (left, top, right, bottom), mask)

    def fill(self, path, color):
        mask, box = self.mask(path)
        if mask.width:
            self.base.paste(color, box, mask)
            self.visible.paste(0, box, mask)

    def stroke(self, path, color, width=3):
        mask, box = self.mask(path, width=width)
        if mask.width:
            self.base.paste(color, box, mask)
            self.visible.paste(0, box, mask)

    def line(self, points, color, width=3):
        self.stroke(Path.polyline(points), color, width)

    def shadow(self, path, opacity=.28, blur=10, dx=0, dy=6):
        shifted = path.transformed(lambda x, y: (x + dx, y + dy))
        mask, box = self.mask(shifted)
        if not mask.width:
            return
        layer = Image.new('L', self.size)
        layer.paste(mask.point(lambda value: round(value * opacity)), box)
        self.base.paste(DARK, (0, 0, *self.size), layer.filter(ImageFilter.GaussianBlur(blur * self.sy)))

    def circle(self, index, box, border, thickness):
        left, top, right, bottom = box
        # Convert the photo and border to the same circle at the actual canvas ratio.
        bottom = top + (right - left) * self.sx / self.sy
        box = (left, top, right, bottom)
        vertical_border = thickness * self.sx / self.sy
        outer = ellipse_path((left - thickness, top - vertical_border, right + thickness, bottom + vertical_border))
        self.shadow(outer, blur=14, dx=-3, dy=9)
        self.fill(outer, border)
        self.photo(index, box, ellipse_path(box))

    def tilted_photo(self, index, size, center, degrees, border=10):
        # Author the frame in vector coordinates. Rasterize its inner photo,
        # border and shadow from the same transform to avoid black seams.
        width, height = size[0] * self.sx, size[1] * self.sy
        center_x, center_y = self.pixel_point(*center)
        angle = math.radians(degrees)
        cos, sin = math.cos(angle), math.sin(angle)

        def rotate(x, y):
            return (center_x + x * cos + y * sin) / self.sx, (center_y - x * sin + y * cos) / self.sy

        def quad(inset):
            w, h = width / 2 + inset, height / 2 + inset
            return Path.polyline([(-w, -h), (w, -h), (w, h), (-w, h)]).close().transformed(rotate)

        frame = quad(border * self.sx)
        self.shadow(frame, opacity=.38, blur=14, dx=9, dy=12)
        self.fill(frame, CREAM)
        inner, (left, top, right, bottom) = self.mask(quad(0))
        photo = self.photo_pixels(index, (round(width) + 4, round(height) + 4))
        delta_x, delta_y = left - center_x, top - center_y
        matrix = (cos, -sin, delta_x * cos - delta_y * sin + photo.width / 2,
                  sin, cos, delta_x * sin + delta_y * cos + photo.height / 2)
        pixels = photo.transform(inner.size, Image.Transform.AFFINE, matrix, Image.Resampling.BICUBIC)
        self.base.paste(pixels, (left, top), inner)
        self.visible.paste(255, (left, top, right, bottom), inner)

    def brush(self, box, color, style='broad'):
        left, top, right, bottom = box
        width, height = right - left, bottom - top

        def anchor(x, y):
            return left + width * x, top + height * y

        # A silhouette with sweeping tapered tips and a few fine bristle
        # strokes reads as a brush. No random scan lines cross the type area.
        profile = (Path(0, .14).curve(.13, .06, .37, .045, .54, .055)
                   .curve(.69, .063, .91, .01, .98, .10)
                   .curve(.95, .13, 1, .17, .99, .24)
                   .curve(1.02, .44, .975, .63, 1, .80)
                   .curve(.91, .96, .67, .99, .55, .955)
                   .curve(.36, .90, .14, 1.01, .02, .94)
                   .curve(.047, .91, .005, .87, .01, .78)
                   .curve(-.01, .58, .025, .31, 0, .14).close())
        self.fill(profile.transformed(anchor), color)
        ends = ((.0, .087, .13, .075), (.008, .041, .081, .018),
                (.03, .971, .135, .965), (.87, .036, .984, .046), (.89, .965, .991, .876))
        for index, (x0, y0, x1, y1) in enumerate(ends):
            a = anchor(x0, y0)
            b = anchor(x1, y1)
            line = Path(*a).curve(a[0] + (b[0] - a[0]) * .35, a[1] + 1,
                                  a[0] + (b[0] - a[0]) * .8, b[1] + 2, *b)
            self.stroke(line, color, (1.0, 2.0, 1.2, 1.7, 2.1)[index] if style == 'broad' else 1.4)

    def autumn_leaf(self, center, size, rotation, color, vein=None):
        leaf = (Path(0, -1).curve(.08, -.71, .16, -.58, .185, -.47).line(.29, -.58)
                .curve(.32, -.43, .23, -.28, .36, -.22).line(.60, -.42).line(.54, -.18)
                .line(.83, -.27).line(.73, -.04).line(1, .02).curve(.85, .17, .59, .25, .48, .29)
                .line(.64, .43).curve(.45, .51, .29, .50, .13, .52).line(.04, .94)
                .line(-.024, .97).line(-.014, .53).curve(-.26, .54, -.53, .49, -.62, .43)
                .line(-.48, .29).curve(-.66, .22, -.82, .17, -.97, .04).line(-.70, -.025)
                .line(-.83, -.24).line(-.51, -.18).line(-.57, -.40).line(-.35, -.25)
                .curve(-.22, -.31, -.31, -.44, -.27, -.57).line(-.16, -.46)
                .curve(-.11, -.65, -.016, -.75, 0, -1).close())
        radians = math.radians(rotation)
        cos, sin = math.cos(radians), math.sin(radians)

        def place(x, y):
            return center[0] + (x * cos - y * sin) * size, center[1] + (x * sin + y * cos) * size

        self.fill(leaf.transformed(place), color)
        if vein:
            main = Path(.0, .78).curve(.03, .32, .03, -.13, .0, -.81)
            self.stroke(main.transformed(place), vein, max(1, size * .022))
            for side in (-1, 1):
                for y, tip_x, tip_y in ((.33, .77, .05), (.18, .64, -.20), (.02, .36, -.32)):
                    branch = Path(0, y).curve(side * .17, y - .11, side * tip_x * .70, tip_y + .10, side * tip_x, tip_y)
                    self.stroke(branch.transformed(place), vein, max(.8, size * .014))


def sandwich(c):
    # The upper photo fades through the cream edge of the plate into the text band.
    c.photo(0, (0, 0, 1000, 851), fade_bottom=58)
    frame = rounded_rect((22, 1158, 978, 1475), 43)
    c.shadow(frame, opacity=.13, blur=7, dy=3)
    c.fill(frame, mix(c.paper, c.accent, .62))
    box = (25, 1161, 975, 1472)
    c.photo(1, box, rounded_rect(box, 40))
    c.line([(145, 869), (330, 869)], c.ink, 3)
    c.line([(670, 869), (855, 869)], c.ink, 3)
    c.line([(73, 1128), (183, 1128)], c.accent, 3)
    c.line([(817, 1128), (927, 1128)], c.accent, 3)


def circular_detail(c):
    gold = '#bd842e'
    frame = Path(0, 0).line(1000, 0).line(1000, 748).curve(741, 908, 283, 907, 0, 749).close()
    photo = Path(0, 0).line(1000, 0).line(1000, 733).curve(739, 895, 282, 894, 0, 736).close()
    c.fill(frame, gold)
    c.photo(0, (0, 0, 1000, 873), photo)
    c.circle(1, (631, 765, 1135, 1269), CREAM, 11)
    c.line([(60, 1305), (248, 1305)], gold, 7)
    for x, y in ((546, 911), (772, 1320)):
        burst = Path(x, y).curve(x + 13, y + 13, x + 23, y + 33, x + 25, y + 43)
        c.stroke(burst, gold, 9)
        c.stroke(Path(x + 39, y + 10).curve(x + 47, y + 14, x + 57, y + 22, x + 63, y + 25), gold, 7)


def one_pan(c):
    c.photo(0, (0, 0, 1000, 1192))
    c.brush((-45, 1019, 1042, 1510), mix(c.accent, DARK, .2))
    c.brush((-30, 1034, 848, 1550), c.paper)
    c.tilted_photo(1, (440, 337), (864, 1088), 8)
    c.circle(2, (712, 1302, 1110, 1700), c.accent, 12)
    c.line([(48, 1389), (559, 1389)], c.ink, 3)
    # The light callout sits on a soft shadow in the photo corner.
    shade = Image.new('L', c.size)
    left, top, right, bottom = c.pixel_box((692, 0, 1000, 273))
    gradient = Image.linear_gradient('L').rotate(180).resize((right - left, bottom - top))
    shade.paste(gradient.point(lambda value: round(value * .23)), (left, top))
    c.base.paste(DARK, (0, 0, *c.size), shade.filter(ImageFilter.GaussianBlur(25 * c.sy)))


def autumn(c):
    c.base = paper_gradient(c.size, c.paper, '#a95826', .36)
    c.photo(0, (0, 393, 1000, 1500), fade_top=58)
    c.circle(1, (-54, 1072, 490, 1616), '#f5daa7', 14)
    c.brush((492, 1207, 974, 1422), c.accent)
    for center, size, rotation in [((22, 137), 97, 55), ((14, 296), 112, 23),
                                   ((977, 45), 95, 10), ((982, 277), 122, -36)]:
        c.autumn_leaf(center, size, rotation, '#b95c25', '#7d3616')
    c.line([(194, 371), (439, 366)], c.accent, 3)
    c.line([(558, 366), (807, 357)], c.accent, 3)
    c.autumn_leaf((498, 364), 24, 43, c.accent)
    c.line([(609, 1386), (705, 1382)], DARK, 3)
    c.line([(754, 1382), (843, 1376)], DARK, 3)
    c.autumn_leaf((730, 1382), 15, 42, DARK)


def seasonal(c):
    c.photo(0, (0, 0, 1000, 560))
    # Soft shadow so the upper-right script stays readable over the ingredients.
    corner = Path(722, -38).line(1040, -38).line(1040, 163).curve(905, 173, 752, 139, 722, -38).close()
    c.shadow(corner, opacity=.40, blur=37, dy=0)
    c.photo(1, (0, 814, 1000, 1500))
    c.brush((-32, 492, 1031, 891), c.paper)
    c.tilted_photo(2, (364, 275), (853, 1005), -13, border=8)
    for center, size, rotation in [((55, 696), 68, 34), ((931, 748), 62, -45)]:
        c.autumn_leaf(center, size, rotation, c.accent, '#6d2d12')
    c.line([(107, 827), (160, 827)], c.accent, 3)
    c.line([(840, 827), (893, 827)], c.accent, 3)


def plaque_outline():
    # Continuous path around the label. Connecting all curves explicitly avoids
    # the tiny path breaks and doubled corners in the former sampled outline.
    return (Path(165, 700).curve(183, 571, 808, 581, 831, 704)
            .curve(847, 733, 912, 689, 917, 747).line(917, 948)
            .curve(913, 1000, 847, 973, 825, 1024)
            .curve(782, 1109, 225, 1114, 173, 1022)
            .curve(146, 975, 89, 1001, 86, 953).line(86, 746)
            .curve(86, 693, 151, 725, 165, 700).close())


def framed_label(c):
    c.photo(0, (0, 0, 1000, 836))
    c.photo(1, (0, 832, 1000, 1500))
    ribbon = (Path(-20, 842).curve(131, 812, 669, 770, 1024, 646).line(1024, 883)
              .curve(755, 927, 371, 1029, -20, 1094).close())
    c.fill(ribbon, c.accent)
    for y, length in ((827, 177), (856, 125), (886, 147), (1004, 160), (1040, 126)):
        c.stroke(Path(-10, y).curve(length * .28, y - 10, length * .82, y - 27, length, y - 40),
                 mix(c.paper, c.accent, .48), 3)
    outline = plaque_outline()
    c.shadow(outline, opacity=.24, blur=14, dy=8)
    c.fill(outline, c.paper)
    c.stroke(outline, '#fce5b8', 12)
    inside = outline.transformed(lambda x, y: (500 + (x - 500) * .984, 851 + (y - 851) * .98))
    c.stroke(inside, c.accent, 3)
    c.line([(159, 961), (442, 961)], c.accent, 3)
    c.line([(558, 961), (841, 961)], c.accent, 3)
    c.autumn_leaf((500, 956), 21, 29, c.accent)


def ingredients_and_method(c):
    c.base = paper_gradient(c.size, c.paper, '#b15a24', .66, center_y=.12, radius_y=.31)
    # Adjacent photo masks meet at a single stroked seam and are tucked below
    # one continuous curve from the hero photograph.
    c.fill(Path(0, 1050).line(1000, 1050).line(1000, 1500).line(0, 1500).close(),
           mix(c.accent, DARK, .43))
    bottom = (Path(0, 1408).curve(134, 1458, 285, 1481, 465, 1488)
              .curve(644, 1495, 851, 1473, 1000, 1447))
    left = (Path(0, 1097).line(588, 1097).line(465, 1488)
            .curve(285, 1481, 134, 1458, 0, 1408).close())
    right = (Path(585, 1097).line(1000, 1097).line(1000, 1447)
             .curve(851, 1473, 644, 1495, 463, 1488).close())
    c.photo(1, (0, 1095, 588, 1500), left)
    c.photo(2, (457, 1095, 1000, 1500), right)
    c.line([(588, 1097), (463, 1488)], CREAM, 7)
    join = Path(0, 1052).curve(322, 1155, 729, 1193, 1000, 1125)
    hero = Path(0, 390).line(1000, 390).line(1000, 1125).curve(729, 1193, 322, 1155, 0, 1052).close()
    c.photo(0, (0, 390, 1000, 1192), hero)
    c.stroke(join, CREAM, 8)
    c.stroke(bottom, CREAM, 7)
    c.brush((57, 284, 944, 430), c.accent, style='narrow')
    for x, sign in ((155, -1), (845, 1)):
        c.line([(x, 65), (x + sign * 24, 37)], c.accent, 6)
        c.line([(x, 82), (x + sign * 35, 83)], c.accent, 6)
    c.line([(179, 253), (302, 253)], c.accent, 4)
    c.line([(696, 253), (823, 253)], c.accent, 4)


DRAWINGS = {
    'food_sandwich': sandwich, 'food_circle': circular_detail, 'food_one_pan': one_pan,
    'food_autumn': autumn, 'food_seasonal': seasonal, 'food_label': framed_label,
    'food_recipe': ingredients_and_method,
}


def draw_base(shape, photos, focus, ink, paper, accent, fitted, canvas_size=SIZE):
    composition = Composition(photos, focus, ink, paper, accent, fitted, canvas_size)
    DRAWINGS[shape](composition)
    return composition.base, composition.visible
