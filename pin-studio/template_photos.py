"""Read photo choices from the Pin's own published article."""
import json
import re
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlencode

CACHE = {}


def image_key(url):
    parts = urlsplit(url)
    path = re.sub(r'-\d+x\d+(?=\.[^.]+$)', '', parts.path)
    return (parts.netloc.lower(), path)


class ArticleImages(HTMLParser):
    def __init__(self, base, article_only=False):
        super().__init__(convert_charrefs=True)
        self.base, self.article_only = base, article_only
        self.photos, self.stack = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag not in ('img', 'br', 'hr', 'input', 'meta', 'link', 'source', 'wbr', 'area', 'embed'):
            self.stack.append((tag, attrs.get('class', '')))
        if tag != 'img':
            return
        if self.article_only and not any(tag == 'article' or 'entry-content' in classes.split() for tag, classes in self.stack):
            return
        if any(word in attrs.get('class', '').lower() for word in ('avatar', 'emoji', 'logo')):
            return
        for key in ('width', 'height'):
            if attrs.get(key, '').isdigit() and int(attrs[key]) < 160:
                return
        candidates = []
        for key in ('data-srcset', 'srcset'):
            for entry in attrs.get(key, '').split(','):
                bits = entry.strip().split()
                if bits:
                    size = re.sub('[^0-9.]', '', bits[-1]) if len(bits) > 1 else '0'
                    try: score = float(size or 0)
                    except ValueError: score = 0
                    candidates.append((score, bits[0]))
        url = attrs.get('data-src') or attrs.get('data-lazy-src') or attrs.get('src', '')
        if candidates:
            url = max(candidates)[1]
        if url and not url.startswith(('data:', 'blob:')):
            thumbnail = min(candidates, key=lambda item: abs(item[0]-400))[1] if candidates else url
            self.photos.append({'url': urljoin(self.base, url), 'thumbnail_url': urljoin(self.base, thumbnail), 'alt': attrs.get('alt', ''), 'featured': False})

    def handle_endtag(self, tag):
        for index in range(len(self.stack)-1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break


def discover(article, site, fetch, validate_url, refresh=False):
    key = (article['id'], article['url'], article['image_url'])
    cached = CACHE.get(key)
    if not refresh and cached and time.monotonic()-cached[0] < 600:
        return cached[1]
    choices, warning = [], ''
    if article['image_url']:
        choices.append({'url': article['image_url'], 'alt': article['title'], 'featured': True})
    try:
        slug = urlsplit(article['url']).path.rstrip('/').split('/')[-1]
        api = site['url'].rstrip('/')+'/wp-json/wp/v2/posts?'+urlencode({'slug': slug, '_embed': 1, 'per_page': 100})
        posts = json.loads(fetch(api))
        post = next((p for p in posts if urlsplit(p.get('link', '')).path.rstrip('/') == urlsplit(article['url']).path.rstrip('/')), None)
        if not post:
            raise ValueError('Article was not found in the WordPress response')
        featured = (post.get('_embedded', {}).get('wp:featuredmedia') or [{}])[0]
        if featured.get('source_url'):
            sizes = featured.get('media_details', {}).get('sizes', {})
            thumbnail = (sizes.get('medium') or sizes.get('thumbnail') or {}).get('source_url', featured['source_url'])
            choices.insert(0, {'url': featured['source_url'], 'thumbnail_url': thumbnail, 'alt': featured.get('alt_text', ''), 'featured': True})
        parser = ArticleImages(article['url'])
        parser.feed(post.get('content', {}).get('rendered', ''))
        choices.extend(parser.photos)
    except Exception:
        try:
            parser = ArticleImages(article['url'], article_only=True)
            parser.feed(fetch(article['url']).decode('utf-8', 'replace'))
            choices.extend(parser.photos)
        except Exception:
            warning = 'Could not retrieve article photos. Showing the saved featured photo; try Refresh photos.'
    result, seen = [], set()
    for photo in choices:
        try: photo['url'] = validate_url(photo['url'])
        except ValueError: continue
        if photo.get('thumbnail_url'):
            try: photo['thumbnail_url'] = validate_url(photo['thumbnail_url'])
            except ValueError: photo.pop('thumbnail_url', None)
        if urlsplit(photo['url']).path.lower().endswith(('.svg', '.gif', '.ico')):
            continue
        identity = image_key(photo['url'])
        if identity in seen:
            continue
        seen.add(identity)
        result.append(photo)
    if not result:
        warning = 'No article photos found. You can upload a source photo instead.'
    data = {'article_id': article['id'], 'photos': result[:40], 'warning': warning}
    CACHE[key] = (time.monotonic(), data)
    return data
