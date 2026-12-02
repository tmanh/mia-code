import json,hashlib,shutil,csv
from pathlib import Path
from collections import Counter
B=Path(__file__).parent
plan=json.loads((B/'move-plan.json').read_text());queue=json.loads((B/'queue.json').read_text())
available=Counter(p['url'] for p in queue);selected=Counter(p['article_url'] for p in plan)
assert all(n<=available[u] for u,n in selected.items())
assert len({p['source'] for p in plan})==len(plan)
assert len({p['destination'] for p in plan})==len(plan)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for x in plan:
 assert Path(x['source']).is_file()
 assert not Path(x['destination']).exists()
records=[]
for x in plan:
 src,dst=Path(x['source']),Path(x['destination']);h=digest(src)
 shutil.move(str(src),str(dst))
 assert not src.exists() and digest(dst)==h
 records.append(dict(x,sha256=h))
 (B/'moved-files.json').write_text(json.dumps(records,indent=2))
with (B/'matches.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['Image','Article URL','Pin ID','Scheduled UTC'])
 w.writerows((Path(x['destination']).name,x['article_url'],x['pin_id'],x['scheduled_utc']) for x in records)
matched={x['pin_id'] for x in records}
(B/'unmatched-pins.json').write_text(json.dumps([p for p in queue if p['id'] not in matched],indent=2))
print(f'Moved and verified {len(records)} images across {len(selected)} URLs. No overwrites. {len(queue)-len(records)} unmatched slots.')
