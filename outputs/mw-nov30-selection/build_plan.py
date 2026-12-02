import json,re
from pathlib import Path
from collections import defaultdict
from PIL import Image,ImageOps,ImageDraw
ROOT=Path('/Users/thupham/Documents/not yet used pin MW')
OUT=Path(__file__).parent
queue=json.loads((OUT/'queue.json').read_text())
groups=defaultdict(list)
for f in sorted((ROOT/'0-not used').glob('*.webp')):
    if f.name == '261021-pinterest-12-photo-spots-in-prague-1.webp': continue
    key=re.sub(r'-\d+$','',re.sub(r'^\d+-pinterest-','',f.stem))
    groups[key].append(f)
# Explicit article equivalences; similar destinations and different itinerary lengths are excluded.
mapping={
'14-day-china':'14-days-in-china-itinerary',
'easy-fjord':'hananipa-bergen-hiking-guide',
'12-best-photo':'12-photo-spots-in-prague',
'top-things-to-do-in-paris':'top-things-to-do-in-paris-france',
'10-best-destinations-to-visit-in-spain':'10-places-to-visit-in-spain',
'6-day-trip':'6-day-trip-ideas-from-prague',
'top-cities-to-visit-in-belgium':'top-cities-to-visit-in-belgium',
'top-10-places-to-see-the-northern':'best-places-to-hunt-northern-lights-europe',
'how-to-hunt-northern-lights-in-rovaniemi':'how-to-hunt-northern-lights-in-rovaniemi',
'20-top-things-to-do-in-prague':'20-places-to-visit-in-prague',
'top-10-beautiful-scenes':'best-places-to-visit-in-switzerland',
'15-top-things-to-do-in-istanbul':'15-things-to-do-in-istanbul-turkiye',
'15-top-things-to-do-in-vienna':'things-to-do-in-vienna',
'best-things-to-do-in-venice':'best-things-to-do-in-venice-for-a-day-trip',
'15-top-things-to-do-in-rovaniemi':'top-things-to-do-in-rovaniemi-finland',
'20-best-castles':'20-castles-to-visit-in-europe',
'top-boulangeries':'best-bakeries-in-paris',
'top-10-portugal':'places-to-visit-in-portugal',
'complete-5-day':'5-day-zhangjiajie-itinerary',
'best-places-to-see-flowers':'best-flower-fields-europe',
'17-things-to-know':'17-things-you-need-to-know-before-visiting-china',
'how-to-hunt-northern-lights-in-reykjavik':'how-to-hunt-northern-lights-in-reykjavik-iceland',
'top-things-to-do-in-seoul':'best-things-to-do-in-seoul-south-korea',
'top-things-to-do-in-porto':'best-things-to-do-in-porto',
'a-complete-guide-to-visiting-fenghuang':'how-to-visit-fenghuang-ancient-town',
'top-things-to-do-in-gent':'top-things-to-do-in-gent',
'14-top-things-to-do-in-brugge':'things-to-do-in-brugge',
'10-best-places-to-visit-in-iceland':'10-best-places-to-visit-in-iceland',
'top-15-must-see':'15-must-see-dolomites-spots-italy',
'20-epic-things-to-do-in-iceland':'best-things-to-do-in-iceland',
'15-famous-paris':'paris-top-landmarks-to-visit',
'10-things-to-do-in-colmar':'things-to-do-in-colmar',
'hue-vietnam-travel-guide-best':'what-to-visit-in-hue-vietnam',
'how-to-visit-plitvice':'how-to-visit-plitvice-national-park-croatia',
'tuscany-roadtrip':'5-days-in-tuscany-itinerary',
'golden-circle':'golden-circle-day-trip-with-car',
'best-things-to-do-in-genoa':'things-to-do-genoa',
'2-days-in-venice':'2-days-in-venice-itinerary',
'val-di-funes':'val-di-funes-day-trip',
'top-things-to-do-in-lisbon':'things-to-do-in-lisbon-portugal',
'hue-vietnam-travel-guide-what':'what-to-eat-in-hue-vietnam',
'on-budget':'marseille-3-days-itinerary',
'best-time-to-visit-iceland':'when-to-visit-iceland',
'the-perfect-3-days-in-paris':'3-days-itinerary-paris-france',
'21-beautiful':'21-places-to-visit-in-tuscany-roadtrip',
'3-day-itinerary-in-beijing':'china-beijing-itinerary',
}
mapping.update({'best-day-trips-from-seoul': 'seoul-day-trip-ideas', '20-best-places-to-visit-in-france': '20-best-places-to-visit-in-france', '15-best-places-to-visit-in-seoul': 'places-to-visit-in-seoul', '7-days-seoul': 'seoul-7-days-itinerary-itinerary', 'bangkok-food-guide': 'bangkok-food-guide', 'how-to-visit-zhangjiajie': 'zhangjiajie-3-days-itinerary', 'how-to-visit-the-lavender': 'how-to-visit-lavender-fields-valensole-provence-france', 'top-places-to-visit-in-malta': 'things-to-do-in-malta', 'top-10-places-to-visit-in-austria': 'best-places-to-visit-in-austria', 'visit-calanque': 'how-to-visit-calanques', '15-best-things-to-do-in-rome': '15-things-to-do-in-rome-italy', 'the-ultimate-iceland-5': '5-day-iceland-itinerary', '2-days-in-prague': '2-days-in-prague-itinerary', '15-best-places-to-visit-in-prague': '3-day-prague-itinerary', 'best-things-to-do-in-cesky': 'things-to-do-in-cesky-krumlov', 'things-to-do-in-chengdu': '3-day-itinerary-chengdu', '20-best-italian': 'italian-places-to-visit', 'italy-summer-travel': 'italy-summer-destinations', '1-day-hiking-in-cinque': 'blue-trail-cinque-terre', '10-things-to-do-in-chongqing': 'things-to-do-in-chongqing', '15-places-to-visit-in-bangkok': 'places-to-see-in-bangkok'})
byurl=defaultdict(list)
for p in queue:byurl[p['url']].append(p)
plan=[];unmatched=[]
for url,pins in byurl.items():
    slug=url.split('miawanders.com/')[1].strip('/')
    keys=[v for k,v in mapping.items() if slug.startswith(k)]
    files=groups.get(keys[0],[]) if len(keys)==1 else []
    # Prefer the most recent batch, then natural numeric variant order.
    files=sorted(files,key=lambda p:(-int(p.name.split('-')[0]),int(re.search(r'-(\d+)\.webp$',p.name)[1])))
    for pin,f in zip(pins,files):
        plan.append({'pin_id':pin['id'],'scheduled_utc':pin['triggerAt'],'article_url':url,'source':str(f),'destination':str(ROOT/'ready to use'/f.name)})
    if len(files)<len(pins):unmatched.append({'url':url,'slots':len(pins),'selected':min(len(files),len(pins))})
(OUT/'move-plan.json').write_text(json.dumps(plan,indent=2))
(OUT/'unmatched.json').write_text(json.dumps(unmatched,indent=2))
for start in range(0,len(plan),20):
    batch=plan[start:start+20];sheet=Image.new('RGB',(1200, len(range(0,len(batch),5))*390),'white');draw=ImageDraw.Draw(sheet)
    for j,item in enumerate(batch):
        im=Image.open(item['source']).convert('RGB');im.thumbnail((230,350))
        x=(j%5)*240;y=(j//5)*390;sheet.paste(im,(x,y));draw.text((x,y+353),str(start+j+1)+' '+Path(item['source']).name[:28],fill='black')
    sheet.save(OUT/f'preview-{start//20+1}.jpg')
print(json.dumps({'selected':len(plan),'unmatched':unmatched},indent=2))
