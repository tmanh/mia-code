import json,re
from pathlib import Path
from collections import defaultdict
from PIL import Image,ImageDraw
B=Path(__file__).parent
ROOT=Path('/Users/thupham/Documents/not yet used pin KUC')
q=json.loads((B/'queue.json').read_text());byurl=defaultdict(list)
for p in q:byurl[p['url']].append(p)
anon=json.loads((B/'anonymous.json').read_text());mapping={}
def assign(indices,slug):
 for i in indices:mapping[anon[i]]='https://keepupcooking.com/'+slug+'/'
assign(range(2,6),'chickpea-egg-salad')
assign(range(8,12),'hu-tieu-muc-recipe-vietnamese-squid-rice-noodle')
assign(range(21,25),'vietnamese-thick-noodle-soup-with-pork-hock-banh-canh-gio-heo')
assign([42,54,56,57,58,59],'pangasius-fish-with-tomato-sauce')
assign([45,47,48],'chamomile-and-monk-fruit-tea-recipe')
assign(range(49,52),'how-to-make-lard-and-pork-greaves')
assign([52,53,55],'how-to-boil-broccoli-correctly')
assign([79,80],'vietnamese-grilled-beef-in-lolot-leaves')
assign([81,82,83],'simple-key-lime-pie-recipe')
assign([90],'crispy-pork-rind-pork-cracklings-scratchings-recipe')
assign(range(129,135),'how-to-make-crispy-fried-wonton')
assign([138,147,148],'30-back-to-school-breakfast-recipes-ideas')
assign([140,146],'simple-healthy-carrot-cake-cupcakes')
assign([149],'comprehensive-guide-on-how-long-to-boil-eggs')
assign(range(150,154),'two-color-snow-skin-mooncake-recipe')
assign(range(154,161),'how-to-store-onions-for-up-to-6-months')
assign(range(161,166),'how-to-cut-butternut-pumpkin-for-cooking')
assign(range(166,171),'simple-pumpkin-milk')
named={
'20-mango-dessert-recipe':'20-mango-dessert-recipes-to-try-this-summer',
'bok-choy-with-oyster-sauce':'bok-choy-with-oyster-sauce-recipe',
'churros-recipe':'easy-homemade-churros-recipe',
'garlic-scape-recipes':'18-garlic-scapes-recipes-ideas',
'how-long-to-cook-corn':'a-full-guide-on-how-long-to-cook-corn',
'how-to-cook-jasmine-rice':'how-to-cook-jasmine-rice',
'how-to-cut-mango':'how-to-cut-a-mango-without-wasting-a-piece',
'longan-lotus-seed-dessert-vietnamese-recipe':'lotus-seed-longan-dessert',
'mashed-potato-recipe':'simple-mashed-potato-recipe-creamy-and-buttery',
'viennese-coffee':'viennese-coffee-recipe',
'vietnamese-fried-spring-rolls-cha-gio':'vietnamese-fried-spring-rolls-recipe-cha-gio-recipe',
}
for f in sorted((ROOT/'0-not use').rglob('*')):
 if f.suffix.lower() not in ['.webp','.png','.jpg','.jpeg'] or f.name.lower().startswith('u-'):continue
 key=re.sub(r'-\d+$','',re.sub(r'^\d+[-_]pinterest[-_]','',f.stem))
 if key in named:mapping[str(f)]='https://keepupcooking.com/'+named[key]+'/'
groups=defaultdict(list)
for f,u in mapping.items():
 if u in byurl:groups[u].append(f)
plan=[]
for u,fs in groups.items():
 fs=sorted(set(fs))
 for p,f in zip(byurl[u],fs):plan.append({'pin_id':p['id'],'article_url':u,'scheduled_utc':p['triggerAt'],'source':f,'destination':str(ROOT/'READY TO USE'/Path(f).name)})
(B/'move-plan.json').write_text(json.dumps(plan,indent=2))
for start in range(0,len(plan),24):
 batch=plan[start:start+24];s=Image.new('RGB',(1200,((len(batch)+5)//6)*330),'white');d=ImageDraw.Draw(s)
 for j,item in enumerate(batch):
  im=Image.open(item['source']).convert('RGB');im.thumbnail((194,292));x=j%6*200;y=j//6*330;s.paste(im,(x,y));d.text((x,y+294),str(start+j)+' '+Path(item['source']).name[:24],fill='black')
 s.save(B/f'selected-{start//24}.jpg')
print('Selected',len(plan),'URLs',len(groups))
for u,fs in groups.items():print(u,len(byurl[u]),min(len(fs),len(byurl[u])))
