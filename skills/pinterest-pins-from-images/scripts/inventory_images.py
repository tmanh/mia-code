#!/usr/bin/env python3
"""Inventory supplied Pin images and make contact sheets without modifying sources."""

import argparse
import hashlib
import json
from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFont, ImageOps

EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff', '.gif'}


def natural_key(path):
    return [int(part) if part.isdigit() else part.casefold()
            for part in re.split(r'(\d+)', str(path))]


def difference_hash(image):
    small = image.convert('L').resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(small.getdata())
    bits = 0
    for row in range(8):
        for column in range(8):
            bits = (bits << 1) | (pixels[row * 9 + column] > pixels[row * 9 + column + 1])
    return f'{bits:016x}'


def font(size):
    for candidate in ('/System/Library/Fonts/Supplemental/Arial.ttf',
                      '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def caption(draw, text, xy, width, max_lines=3):
    typeface = font(17)
    lines = ['']
    for character in text:
        if draw.textbbox((0, 0), lines[-1] + character, font=typeface)[2] > width:
            if len(lines) == max_lines:
                lines[-1] = lines[-1][:-3] + '...'
                break
            lines.append('')
        lines[-1] += character
    draw.multiline_text(xy, '\n'.join(lines), font=typeface, fill='#222222', spacing=3)


def inventory(folder, output, recursive=False):
    folder, output = folder.expanduser().resolve(), output.expanduser().resolve()
    if not folder.is_dir():
        raise ValueError(f'Image folder not found: {folder}')
    if output == folder or output in folder.parents:
        raise ValueError('Use a separate output directory, not the input folder or its parent')
    paths = folder.rglob('*') if recursive else folder.iterdir()
    paths = sorted((p for p in paths
                    if p.is_file() and p.suffix.lower() in EXTENSIONS
                    and not any(part.startswith('.') for part in p.relative_to(folder).parts)
                    and output not in p.resolve().parents), key=natural_key)
    output.mkdir(parents=True, exist_ok=True)
    records, seen, pages, thumbs = [], {}, [], []
    for index, path in enumerate(paths, 1):
        item = {'id': f'I{index:04d}', 'source': str(path), 'filename': path.name}
        try:
            raw = path.read_bytes()
            item.update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            with Image.open(path) as source:
                if getattr(source, 'n_frames', 1) != 1:
                    raise ValueError('Animated images need review; static Pin artwork is required')
                if source.width * source.height > 40_000_000:
                    raise ValueError('Image exceeds 40 million pixels')
                image = ImageOps.exif_transpose(source).convert('RGB')
                item.update(format=source.format, width=image.width, height=image.height,
                            difference_hash=difference_hash(image))
                pixel_hash = hashlib.sha256(str(image.size).encode() + image.tobytes()).hexdigest()
                item['pixel_sha256'] = pixel_hash
                if pixel_hash in seen:
                    item['duplicate_of'] = seen[pixel_hash]
                else:
                    seen[pixel_hash] = item['id']
                thumbs.append((item, ImageOps.contain(image, (280, 390))))
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            item['error'] = str(error)
        records.append(item)

    for start in range(0, len(thumbs), 16):
        batch = thumbs[start:start + 16]
        sheet = Image.new('RGB', (1200, ((len(batch) + 3) // 4) * 485), '#f2efe9')
        draw = ImageDraw.Draw(sheet)
        for position, (item, thumb) in enumerate(batch):
            x, y = position % 4 * 300, position // 4 * 485
            sheet.paste(thumb, (x + (300 - thumb.width) // 2, y + 8))
            label = item['id'] + (' [duplicate]' if item.get('duplicate_of') else '')
            draw.text((x + 10, y + 404), label, font=font(18), fill='#222222')
            caption(draw, item['filename'], (x + 10, y + 430), 280, max_lines=2)
        target = output / f'contact-sheet-{start // 16 + 1:03d}.jpg'
        sheet.save(target, quality=90)
        pages.append(str(target))
    manifest = {'folder': str(folder), 'recursive': recursive, 'images': records, 'contact_sheets': pages}
    target = output / 'inventory.json'
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return {'inventory': str(target), 'images': len(records), 'readable': len(thumbs),
            'duplicates': sum(bool(r.get('duplicate_of')) for r in records),
            'errors': sum('error' in r for r in records), 'contact_sheets': pages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--recursive', action='store_true')
    args = parser.parse_args()
    try:
        result = inventory(args.folder, args.output_dir, args.recursive)
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + '\n')
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
