"""Fit character-level formatting inside an editable Pin text box."""

from dataclasses import dataclass
from itertools import groupby
import re
from typing import Optional
import unicodedata


SPAN_KEYS = {'start', 'end', 'font', 'scale', 'color', 'bold', 'italic'}
HEX_COLOR = re.compile(r'#[0-9a-fA-F]{6}')
LINE_BREAKS = {'\r', '\n', '\u2028', '\u2029'}


def validate_styles(styles, text, fonts):
    """Validate half-open Unicode code point ranges for each text location."""
    if not isinstance(styles, dict) or set(styles) - set(text):
        raise ValueError('Choose valid text selections')
    cleaned = {}
    for role, spans in styles.items():
        length = len(text[role])
        if not isinstance(spans, list) or len(spans) > length:
            raise ValueError('Choose valid text selections')
        runs = []
        end_of_previous = 0
        for span in spans:
            if not isinstance(span, dict) or set(span) - SPAN_KEYS:
                raise ValueError('Choose valid formatting for the selected text')
            start, end = span.get('start'), span.get('end')
            if type(start) is not int or type(end) is not int or not end_of_previous <= start < end <= length:
                raise ValueError('Text selections must be ordered and stay within the text')
            if 'font' in span and (not isinstance(span['font'], str) or span['font'] not in fonts):
                raise ValueError('Choose a supported font for the selected text')
            if 'scale' in span and (type(span['scale']) not in (int, float) or not .5 <= span['scale'] <= 1.8):
                raise ValueError('Keep the selected text size between 50% and 180%')
            if 'color' in span and (not isinstance(span['color'], str) or not HEX_COLOR.fullmatch(span['color'])):
                raise ValueError('Choose a valid color for the selected text')
            if any(type(span[key]) is not bool for key in ('bold', 'italic') if key in span):
                raise ValueError('Choose a valid text style')
            end_of_previous = end
            formatting = {key: value for key, value in span.items() if key not in ('start', 'end')}
            if not formatting:
                continue
            if 'color' in formatting:
                formatting['color'] = formatting['color'].lower()
            previous_format = {key: value for key, value in runs[-1].items() if key not in ('start', 'end')} if runs else {}
            if runs and runs[-1]['end'] == start and previous_format == formatting:
                runs[-1]['end'] = end
            else:
                runs.append({'start': start, 'end': end, **formatting})
        if runs:
            cleaned[role] = runs
    return cleaned


@dataclass(frozen=True)
class Format:
    font: str
    color: str
    scale: float = 1
    bold: Optional[bool] = None
    italic: Optional[bool] = None


@dataclass
class Line:
    runs: list
    left: float
    right: float
    top: int
    bottom: int

    @property
    def width(self):
        return self.right - self.left

    @property
    def height(self):
        return self.bottom - self.top


def styled_paragraphs(value, spans, style, uppercase):
    """Keep offsets tied to the original input, including uppercase expansions."""
    default = Format(style['font'], style['color'])
    formats = [default] * len(value)
    for span in spans:
        formatted = Format(**{**vars(default), **{k: v for k, v in span.items() if k not in ('start', 'end')}})
        formats[span['start']:span['end']] = [formatted] * (span['end'] - span['start'])
    paragraphs = [[]]
    for index, (character, formatting) in enumerate(zip(value, formats)):
        if character in LINE_BREAKS:
            if character != '\n' or index == 0 or value[index - 1] != '\r':
                paragraphs.append([])
            continue
        glyphs = character.upper() if uppercase else character
        if glyphs == '\t':
            glyphs = '    '
        paragraphs[-1].append((glyphs, formatting))
    return paragraphs


def grapheme_groups(characters):
    """Keep combining marks, emoji modifiers and joined glyphs together when wrapping."""
    cluster = []
    for character, formatting in characters:
        code = ord(character[0])
        combines = (
            unicodedata.category(character[0]).startswith('M')
            or 0x1F3FB <= code <= 0x1F3FF
            or character == '\u200d'
            or (cluster and cluster[-1][0] == '\u200d')
        )
        if cluster and not combines:
            yield cluster
            cluster = []
        cluster.append((character, formatting))
    if cluster:
        yield cluster


def measure_line(draw, characters, size, default_font, font_resolver):
    left = right = advance = 0
    top = bottom = 0
    runs = []
    for formatting, items in groupby(characters, key=lambda item: item[1]):
        words = ''.join(character for character, _ in items)
        chosen = font_resolver(formatting.font, max(1, round(size * formatting.scale)),
                               formatting.bold, formatting.italic)
        x0, y0, x1, y1 = draw.textbbox((0, 0), words, font=chosen, anchor='ls')
        runs.append((words, advance, chosen, formatting.color))
        left, right = min(left, advance + x0), max(right, advance + x1)
        if y0 != y1:
            top, bottom = min(top, y0), max(bottom, y1)
        advance += draw.textlength(words, font=chosen)
    if top == bottom:
        _, top, _, bottom = draw.textbbox((0, 0), 'Ag', font=default_font, anchor='ls')
    return Line(runs, left, right, top, bottom)


def wrap_paragraph(paragraph, measure, width, max_lines):
    """Wrap at whitespace first and split unusually long words only when needed."""
    if not paragraph:
        return [measure([])]
    lines, line, spacing = [], [], []
    for whitespace, items in groupby(paragraph, key=lambda item: item[0].isspace()):
        chunk = list(items)
        if whitespace:
            spacing = chunk
            continue
        candidate = line + spacing + chunk
        spacing = []
        if measure(candidate).width <= width:
            line = candidate
            continue
        if line:
            lines.append(measure(line))
            line = []
            if len(lines) >= max_lines:
                return None
        if measure(chunk).width <= width:
            line = chunk
            continue
        for cluster in grapheme_groups(chunk):
            candidate = line + cluster
            if measure(candidate).width <= width:
                line = candidate
                continue
            if not line or measure(cluster).width > width:
                return None
            lines.append(measure(line))
            if len(lines) >= max_lines:
                return None
            line = cluster
    lines.append(measure(line))
    return lines


def draw(draw, value, box, role, rule, typography, style, spans, font_resolver):
    """Paint styled text with shared baselines, preserving user-entered line breaks."""
    if not value.strip():
        return
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    if width <= 0 or height <= 0:
        return
    paragraphs = styled_paragraphs(
        value, spans, style, rule.get('uppercase') or (role == 'headline' and typography.get('uppercase')))
    max_lines = max(len(paragraphs), rule.get('max_lines', 1 if role == 'eyebrow' else 2))
    maximum = max(10, round(style['size'] * style['scale']))

    def layout(size):
        base_font = font_resolver(style['font'], size, None, None)
        gap = max(1, round(size * rule.get('line_gap', .10)))
        lines, height_used = [], 0

        def measure(characters):
            return measure_line(draw, characters, size, base_font, font_resolver)

        for paragraph in paragraphs:
            remaining = max_lines - len(lines)
            if remaining <= 0:
                return None
            wrapped = wrap_paragraph(paragraph, measure, width, remaining)
            if wrapped is None:
                return None
            for line in wrapped:
                height_used += line.height + (gap if lines else 0)
                if height_used > height:
                    return None
                lines.append(line)
        return lines, gap, height_used

    fitted = layout(maximum)
    if fitted is None:
        low, high = 9, maximum - 1
        while low <= high:
            middle = (low + high) // 2
            candidate = layout(middle)
            if candidate is None:
                high = middle - 1
            else:
                fitted = candidate
                low = middle + 1
    if fitted is None:
        raise ValueError('Shorten the ' + role + ' to fit this template.')
    lines, gap, used_height = fitted
    y = top + {'top': 0, 'center': (height - used_height) / 2, 'bottom': height - used_height}[rule.get('vertical', 'center')]
    for line in lines:
        x = {'left': left, 'right': right - line.width, 'center': left + (width - line.width) / 2}[style['align']]
        for words, advance, chosen, color in line.runs:
            draw.text((x - line.left + advance, y - line.top), words, font=chosen, anchor='ls', fill=color)
        y += line.height + gap
