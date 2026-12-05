"""Travel templates traced from the ten compositions in the Bruges reference."""

from PIL import Image, ImageDraw, ImageFilter


WIDTH, HEIGHT = 1000, 1500


def role(box, font, size, color='ink', *, uppercase=False, max_lines=1, label):
    return {'box': box, 'font': font, 'size': size, 'color': color,
            'uppercase': uppercase, 'max_lines': max_lines, 'label': label}


def travel_spec(sample_photos, roles, sample, footer=(0, 1422, 1000, 1500),
                footer_bg='ink', footer_fg='paper', *, sample_styles=None):
    boxes = [field['box'] for field in roles.values()]
    text_box = (min(box[0] for box in boxes), min(box[1] for box in boxes),
                max(box[2] for box in boxes), max(box[3] for box in boxes))
    return {'slots': len(sample_photos), 'text_box': text_box, 'text_roles': roles,
            'sample': dict(zip(roles, sample)), 'footer': footer,
            'sample_photos': sample_photos, 'footer_bg': footer_bg, 'footer_fg': footer_fg,
            'sample_styles': sample_styles or {}}


SPECS = {
    'travel_itinerary': travel_spec(('markt', 'canal', 'belfry'), {
        'eyebrow': role((55, 628, 945, 662), 'sans', 25, uppercase=True, label='Trip context'),
        'subhead': role((98, 678, 902, 805), 'serif', 65, max_lines=2, label='How-to lead-in'),
        'headline': role((55, 814, 945, 971), 'display', 142, 'accent', uppercase=True, label='Destination name'),
        'caption': role((60, 973, 940, 997), 'italic', 20, label='Small note under the destination'),
    }, ('Belgium · one-day itinerary', 'How to Spend\nOne Day in', 'Bruges', '')),
    'travel_landmark': travel_spec(('belfry',), {
        'eyebrow': role((55, 958, 945, 988), 'sans', 24, uppercase=True, label='Itinerary label'),
        'headline': role((63, 1000, 937, 1128), 'display', 146, uppercase=True, label='Landmark or destination'),
        'subhead': role((63, 1137, 937, 1254), 'italic', 99, 'accent', label='Italic title line'),
        'caption': role((84, 1319, 916, 1361), 'sans', 23, label='Details below the divider'),
    }, ('The perfect walking itinerary', 'Bruges', 'in a day', 'Landmarks • canals • beautiful streets')),
    'travel_first_visit': travel_spec(('basilica', 'belfry', 'canal'), {
        'eyebrow': role((60, 46, 940, 76), 'sans', 24, uppercase=True, label='Guide label'),
        'subhead': role((68, 96, 932, 172), 'serif', 78, label='Opening question'),
        'headline': role((46, 173, 954, 311), 'display', 128, uppercase=True, label='Destination name'),
        'caption': role((65, 326, 935, 420), 'italic', 78, 'accent', label='Italic call to action'),
    }, ('Your Belgium travel guide', 'First time in', 'Bruges?', 'Start here.')),
    'travel_fairytale': travel_spec(('canal', 'markt', 'basilica'), {
        'eyebrow': role((60, 557, 940, 585), 'sans', 23, uppercase=True, label='Travel label'),
        'subhead': role((56, 601, 944, 687), 'italic', 83, label='Italic lead-in'),
        'headline': role((50, 704, 950, 822), 'display', 108, max_lines=2, label='Main headline'),
        'caption': role((78, 829, 922, 849), 'sans', 18, label='Small note above the lower photos'),
    }, ('A little Belgian magic', 'A Fairytale', 'Day in Bruges', '')),
    'travel_bucket': travel_spec(('basilica', 'belfry', 'markt'), {
        'eyebrow': role((80, 566, 920, 589), 'sans', 18, uppercase=True, label='Small list label'),
        'headline': role((60, 594, 940, 721), 'display', 128, 'accent', uppercase=True, label='Destination name'),
        'subhead': role((50, 732, 950, 848), 'sans', 107, uppercase=True, label='List headline'),
        'caption': role((132, 885, 868, 941), 'sans', 30, 'paper', uppercase=True, label='Text on the ribbon'),
    }, ('', 'Bruges', 'Bucket List', 'Sights you can’t miss')),
    'travel_day_trip': travel_spec(('belfry',), {
        'eyebrow': role((64, 34, 936, 75), 'sans', 27, uppercase=True, label='Transport label'),
        'subhead': role((42, 87, 958, 156), 'display', 74, label='Headline above the photo'),
        'headline': role((50, 1031, 950, 1172), 'display', 144, uppercase=True, label='Destination below the photo'),
        'caption': role((55, 1196, 945, 1387), 'serif', 76, max_lines=2, label='Departure cities'),
    }, ('Belgium by train', 'A Perfect Day Trip', 'Bruges', 'from Brussels\nor Ghent'),
        footer=(0, 1420, 1000, 1500),
        sample_styles={'caption': [{'start': 14, 'end': 22, 'font': 'italic', 'color': '#cfab6f'}]}),
    'travel_city': travel_spec(('markt', 'basilica', 'canal'), {
        'eyebrow': role((62, 642, 938, 674), 'sans', 24, uppercase=True, label='City guide label'),
        'headline': role((55, 685, 945, 802), 'display', 126, uppercase=True, label='Destination name'),
        'subhead': role((55, 816, 945, 962), 'sans', 71, max_lines=2, label='Bold city description'),
        'caption': role((60, 969, 940, 986), 'sans', 16, label='Small note above the lower photos'),
    }, ('A day in Belgium’s historic city', 'Bruges', 'Canals & Medieval\nStreets', ''),
        footer_bg='paper', footer_fg='ink'),
    'travel_arches': travel_spec(('basilica', 'markt'), {
        'eyebrow': role((65, 54, 935, 85), 'sans', 23, uppercase=True, label='Guide label'),
        'headline': role((55, 109, 945, 232), 'display', 135, uppercase=True, label='Destination name'),
        'subhead': role((64, 249, 936, 354), 'italic', 91, 'accent', label='Italic continuation'),
        'caption': role((55, 360, 945, 462), 'display', 87, label='Final title line above the photos'),
        'lower_caption': role((93, 1256, 907, 1298), 'sans_light', 28, label='Caption below the photos'),
        'guide_note': role((125, 1300, 875, 1337), 'sans_light', 24, label='Small guide note under the caption'),
    }, ('Explore at your own pace', 'Bruges', 'Beyond the', 'Main Square',
        'Quiet corners & beautiful canals', 'A one-day travel guide')),
    'travel_route': travel_spec(('belfry', 'canal'), {
        'eyebrow': role((58, 584, 942, 617), 'sans', 27, uppercase=True, label='Itinerary label'),
        'headline': role((58, 629, 942, 752), 'display', 128, uppercase=True, label='Destination name'),
        'subhead': role((50, 763, 950, 840), 'italic', 70, 'accent', label='Route start'),
        'caption': role((55, 842, 945, 958), 'display', 94, label='Route finish'),
    }, ('One day in', 'Brugge', 'From Markt to', 'Minnewater')),
    'travel_christmas': travel_spec(('christmas',), {
        'eyebrow': role((55, 38, 945, 70), 'sans', 23, uppercase=True, label='Travel label'),
        'subhead': role((55, 91, 945, 168), 'italic', 82, label='Italic opening line'),
        'headline': role((42, 173, 958, 296), 'display', 110, 'accent', max_lines=2, label='Festive headline'),
        'caption': role((58, 298, 942, 395), 'display', 93, label='Location below the title'),
    }, ('Belgium · travel inspiration', 'A Little', 'Christmas Magic', 'in Bruges'),
        footer_bg='paper', footer_fg='ink'),
}


def rounded_mask(size, radius=0, arch=False):
    if not radius and not arch:
        return Image.new('L', size, 255)
    # Oversample contours so the same mask can be used to count photo coverage.
    width, height = (value * 3 for value in size)
    mask = Image.new('L', (width, height), 0)
    draw = ImageDraw.Draw(mask)
    if arch:
        draw.ellipse((0, 0, width - 1, width - 1), fill=255)
        draw.rectangle((0, width // 2, width - 1, height - 1), fill=255)
    else:
        draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=radius * 3, fill=255)
    return mask.resize(size, Image.Resampling.LANCZOS)


def draw_base(shape, photos, focus, ink, paper, accent, fitted):
    """Draw the reference's frames and photographs, leaving all copy editable."""
    base = Image.new('RGB', (WIDTH, HEIGHT), paper)
    coverage = Image.new('L', base.size, 0)
    paint = ImageDraw.Draw(base)
    cream = '#fff8ed'

    def photo(index, box, *, frame=None, radius=0, arch=False, shadow=False):
        x0, y0, x1, y1 = box
        if shadow:
            shadow_layer = Image.new('L', base.size, 0)
            ImageDraw.Draw(shadow_layer).rectangle((x0, y0, x1 + 8, y1 + 10), fill=108)
            base.paste('#583724', mask=shadow_layer.filter(ImageFilter.GaussianBlur(12)))
        if frame:
            width, color = frame
            paint.rectangle((x0 - width, y0 - width, x1 + width - 1, y1 + width - 1), fill=color)
        size = (x1 - x0, y1 - y0)
        mask = rounded_mask(size, radius, arch)
        selected = index % len(photos)
        image = fitted(photos[selected], size, focus[selected] if selected < len(focus) else None)
        base.paste(image, box[:2], mask)
        coverage.paste(mask, box[:2])

    def line(y, color=accent, start=72, end=928, width=2):
        paint.line((start, y, end, y), fill=color, width=width)

    if shape == 'travel_itinerary':
        photo(0, (0, 0, 1000, 610))
        line(611, accent, 0, 999, 5)
        photo(1, (26, 1006, 548, 1392), frame=(4, cream))
        photo(2, (560, 1006, 974, 1392), frame=(4, cream))
    elif shape == 'travel_landmark':
        paint.rectangle((0, 0, 999, 1499), fill=ink)
        photo(0, (33, 30, 967, 902), frame=(5, accent))
        paint.rectangle((33, 932, 966, 1392), fill=paper, outline=accent, width=2)
        line(1298, start=113, end=887)
    elif shape == 'travel_first_visit':
        paint.rectangle((0, 0, 999, 18), fill=ink)
        line(444, start=51, end=949)
        photo(0, (45, 478, 486, 1060), radius=17)
        photo(1, (514, 478, 955, 1060), radius=17)
        photo(2, (45, 1082, 955, 1387), radius=17)
    elif shape == 'travel_fairytale':
        photo(0, (42, 31, 958, 521), frame=(6, cream), shadow=True)
        line(856, start=137, end=863)
        photo(1, (48, 903, 477, 1374), frame=(6, cream), shadow=True)
        photo(2, (523, 903, 952, 1374), frame=(6, cream), shadow=True)
    elif shape == 'travel_bucket':
        paint.rectangle((0, 0, 999, 1499), fill=ink)
        photo(0, (32, 29, 490, 542))
        photo(1, (512, 29, 969, 542))
        paint.rectangle((32, 566, 969, 981), fill=paper)
        paint.rounded_rectangle((83, 874, 917, 953), radius=6, fill=accent)
        photo(2, (32, 1010, 969, 1389))
    elif shape == 'travel_day_trip':
        photo(0, (0, 181, 1000, 1024))
    elif shape == 'travel_city':
        photo(0, (0, 0, 1000, 619))
        paint.rectangle((0, 995, 999, 1421), fill=accent)
        photo(1, (25, 1013, 493, 1386), frame=(5, cream))
        photo(2, (507, 1013, 975, 1386), frame=(5, cream))
    elif shape == 'travel_arches':
        paint.rectangle((25, 19, 975, 1400), outline=ink, width=3)
        line(491, start=110, end=890)
        photo(0, (62, 528, 487, 1234), arch=True)
        photo(1, (513, 528, 938, 1234), arch=True)
    elif shape == 'travel_route':
        photo(0, (36, 31, 964, 540))
        paint.rectangle((36, 540, 963, 565), fill='#c59a5e')
        photo(1, (36, 985, 964, 1400))
    elif shape == 'travel_christmas':
        line(417, start=98, end=902)
        photo(0, (45, 453, 955, 1388), frame=(4, accent), radius=9)
    else:
        raise ValueError('Choose a travel template')
    return base, coverage
