"""Local artwork recognition, conservative article matching and import scheduling."""
from collections import Counter
from datetime import datetime,timedelta,timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import unicodedata
from urllib.parse import unquote,urlsplit
from PIL import Image,ImageOps
import auto_reschedule

STOP=set('a an the and or of in on for to from with without by at is your our this that it its how make making recipe recipes easy best top homemade according tasteatlas guide travel things do perfect delicious simple save now more start here full ultimate get discover explore mouthwatering cooking keepupcooking miawanders com www https'.split())
CACHE={};CACHE_LOCK=threading.Lock()


def words(value):
    value=unicodedata.normalize('NFKD',value).encode('ascii','ignore').decode().lower()
    result=set(re.findall(r'[a-z0-9]+',value))
    return {word[:-1] if len(word)>4 and word.endswith('s') and not word.endswith('ss') else word for word in result if word not in STOP and (len(word)>1 or word.isdigit())}


def core(article):
    return words(article['title'])|words(unquote(urlsplit(article['url']).path).replace('-',' '))


def read_artwork(raw,helper):
    digest=hashlib.sha256(raw).hexdigest()
    with CACHE_LOCK:
        if digest in CACHE:return CACHE[digest]
    with Image.open(io.BytesIO(raw)) as image:
        if image.width*image.height>40_000_000:raise ValueError('Image is too large')
        image=ImageOps.exif_transpose(image).convert('RGB');image.thumbnail((1800,3000))
        with tempfile.TemporaryDirectory(prefix='pin-studio-read-') as folder:
            path=Path(folder)/'artwork.jpg';image.save(path,'JPEG',quality=95)
            try:
                result=subprocess.run([str(helper),str(path)],check=True,capture_output=True,text=True,timeout=40)
                lines=json.loads(result.stdout)
            except (OSError,ValueError,subprocess.SubprocessError):raise ValueError('Could not read the artwork automatically. Choose its article to continue.')
    with CACHE_LOCK:
        if len(CACHE)>=256:CACHE.pop(next(iter(CACHE)))
        CACHE[digest]=lines
    return lines


def overlay_text(lines):
    return ' '.join(line['text'] for line in lines if '.com' not in line['text'].lower())


def match_article(articles,lines,filename,site_url):
    overlay=overlay_text(lines)
    text_lines=[line for line in lines if '.com' not in line['text'].lower()]
    largest=max((line.get('height',0) for line in text_lines),default=0)
    headline=' '.join(line['text'] for line in text_lines if not largest or line.get('height',largest)>=largest*.40)
    observed=words(headline)|{word for word in words(overlay) if word.isdigit()}
    filename_words=words(Path(filename).stem.replace('-',' '))
    text=' '.join(line['text'] for line in lines).lower().replace(' ','')
    host=urlsplit(site_url).hostname.removeprefix('www.')
    other=next((domain for domain in ('keepupcooking.com','miawanders.com') if domain in text and domain!=host),None)
    if other:return {'article':None,'matched':False,'candidates':[],'reason':'This artwork is branded '+other+'. Choose the correct website.'}
    documents=[core(article) for article in articles];frequency=Counter(word for doc in documents for word in doc)
    weight=lambda word:1+math.log((len(documents)+1)/(frequency[word]+1))
    observed={word for word in observed if word in frequency}
    ranked=[]
    for article,tokens in zip(articles,documents):
        # A dated article can support undated artwork. Missing year text is
        # not a contradiction; an explicitly different year still is.
        tokens={word for word in tokens if not re.fullmatch(r'20\d{2}',word) or re.search(r'\b20\d{2}\b',overlay)}
        common=tokens&observed
        if not common:continue
        recall=sum(map(weight,common))/max(1,sum(map(weight,tokens)))
        precision=sum(map(weight,common))/max(1,sum(map(weight,observed)))
        hint=len(tokens&filename_words)/max(1,len(tokens))
        harmonic=2*recall*precision/max(.0001,recall+precision)
        score=.85*harmonic+.15*recall+.045*hint
        years=set(re.findall(r'\b20\d{2}\b',article['title']));seen_years=set(re.findall(r'\b20\d{2}\b',overlay))
        count=re.match(r'(?:top\s+|best\s+)?(\d{1,2})\b',article['title'].lower())
        seen_counts=set(re.findall(r'\b\d{1,2}\b',overlay))
        conflict=bool(years and seen_years and not years&seen_years or count and seen_counts and count.group(1) not in seen_counts)
        enough=len(common)>=2 or len(tokens)==1 and len(next(iter(common)))>=5
        distinctive=sum(frequency[word]==1 and len(word)>=3 for word in common)>=2
        ranked.append({'article':article,'score':score,'recall':recall,'enough':enough,'conflict':conflict,'distinctive':distinctive})
    ranked.sort(key=lambda item:item['score'],reverse=True)
    if not ranked:return {'article':None,'matched':False,'candidates':[],'reason':'Choose the article for this image; its text could not identify a destination.'}
    best=ranked[0];margin=best['score']-(ranked[1]['score'] if len(ranked)>1 else 0)
    confident=((best['score']>=.76 and best['recall']>=.68) or best['distinctive'] and best['score']>=.48) and margin>=.10 and best['enough'] and not best['conflict']
    return {'article':best['article'],'matched':confident,'candidates':[{'id':item['article']['id'],'title':item['article']['title'],'url':item['article']['url']} for item in ranked[:3]],'reason':'' if confident else 'Check the suggested article before approving this image.'}


def board_for(article,pins,canonical):
    same=[pin for pin in pins if pin['site_id']==article['site_id'] and canonical(pin['link'])==canonical(article['url']) and pin.get('board_name','').strip()]
    if same:return Counter(pin['board_name'] for pin in same).most_common(1)[0][0]
    boards=Counter(pin['board_name'] for pin in pins if pin['site_id']==article['site_id'] and pin.get('board_name','').strip())
    primary=words(article['title']+' '+unquote(urlsplit(article['url']).path))
    topic=primary|words(article.get('description',''))
    choices=[]
    for board,count in boards.items():
        signature=words(board)
        if signature and signature<=topic:choices.append((signature<=primary,len(signature),count,board))
    return max(choices)[3] if choices else ''


def fields_for(article,pins,lines,canonical):
    title=article['title'][:100].strip()
    description=article.get('description','').strip() or ('Explore '+title+'. Read the full article for details.')
    description=description[:500]
    if len(description)==500:description=description.rsplit(' ',1)[0]
    text=overlay_text(lines).strip()
    alt=('Pin artwork for '+title+('. Overlay text: '+text if text else '.'))[:500]
    return {'title':title,'description':description,'alt_text':alt,'board_name':board_for(article,pins,canonical),'keywords':', '.join(sorted(core(article)))[:2000]}


def next_slot(pin,pins,now,canonical,check_rules,reserved=(),annual_limit=0):
    now=now.astimezone(timezone.utc);earliest=now+timedelta(hours=1)
    reservations=[]
    for other in [*pins,*reserved]:
        if other.get('id')==pin.get('id') or other.get('site_id')!=pin['site_id'] or not other.get('scheduled_at'):continue
        if other.get('removed_at') and other.get('status') not in auto_reschedule.HISTORY:continue
        try:at=auto_reschedule.instant(other['scheduled_at'])
        except (ValueError,TypeError):continue
        reservations.append((canonical(other['link']),at,at.astimezone(auto_reschedule.ZONE).date()))
    counts=Counter(day for _,_,day in reservations);occupied={at for _,at,_ in reservations}
    start=earliest.astimezone(auto_reschedule.ZONE).date();key=canonical(pin['link'])
    for offset in range(731):
        day=start+timedelta(days=offset)
        if counts[day]>=22:continue
        if annual_limit and sum(other_key==key and other_day.year==day.year for other_key,_,other_day in reservations)>=annual_limit:continue
        times=sorted(auto_reschedule.local_slot(day,minute) for minute in auto_reschedule.publish_minutes(day,12*60))
        times=[at for at in times if at>=earliest]
        if not times:continue
        candidate={**pin,'scheduled_at':times[0].isoformat(),'schedule_timezone':'America/New_York'}
        if check_rules(candidate):continue
        for at in times:
            if at in occupied:continue
            if any(other_key==key and (abs((at-other_at).total_seconds())<48*3600 or abs((day-other_day).days)<2) for other_key,other_at,other_day in reservations):continue
            return at.isoformat()
    return ''
