import json,hashlib,shutil
from pathlib import Path
base=Path(__file__).parent
plan=json.loads((base/'move-plan.json').read_text())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert len({x['source'] for x in plan})==len(plan)
for x in plan:
    assert Path(x['source']).is_file(),x['source']
    assert not Path(x['destination']).exists(),x['destination']
records=[]
for x in plan:
    src,dst=Path(x['source']),Path(x['destination'])
    before=digest(src)
    shutil.move(str(src),str(dst))
    assert not src.exists() and digest(dst)==before
    records.append(dict(x,sha256=before))
    (base/'moved-files.json').write_text(json.dumps(records,indent=2))
print(f'Moved and verified {len(records)} images. No overwrites.')
