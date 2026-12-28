"""从历史快照制作新一轮封存，不重写历史题库和正式输出。"""
from pathlib import Path
import hashlib, json, datetime, shutil, sys
base = Path(__file__).resolve().parent
root = base.parents[1]
old = base.parent/'round9'
local = root.parent/'tmp/round10'

def read(path):
    return json.loads(path.read_bytes())

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save(path, obj):
    with path.open('x', encoding='utf8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2)

def lock(mode):
    path = base/mode
    path.mkdir(exist_ok=True)
    if mode == 'old':
        for name, value in read(old/'seal.json')['files'].items():
            assert digest(old/name)==value
        sources = [s for s in read(old/'sources.json') if s['id']!='O1']
        sources[8:8] = read(old/'volumes.json')
        save(path/'roster.json', sources)
        shutil.copyfile(old/'cases.json',path/'cases.json')
        parts = read(old/'seal.json')['parts']
    else:
        assert digest(path/'cases.json') == read(base/'precheck/fresh/seal.json')['files']['cases.json']
        parts = read(base/'precheck/fresh/seal.json')['parts']
    files = ['cases.json','roster.json','../session.py','../evaluate.py','../upload.cjs','../final-freeze.json']
    cases = read(path/'cases.json')
    assert len({c['id'] for c in cases}) == len(cases)
    save(path/'seal.json',dict(time=datetime.datetime.now().isoformat(),files={f:digest(path/f) for f in files},
                              parts=parts,count=len(cases)))

if __name__ == '__main__':
    if sys.argv[1]=='freeze':
        previous = read(old/'freeze.json')
        files = {root/f for f in previous['files']}
        for pattern in ['backend/app/**/*.py','backend/tests/*.json','backend/tests/*eval.py',
                        'frontend/dist/**/*','backend/tests/isolated_app.py','backend/tests/test*.py',*['docs/round10/'+f for f in ('lock.py','blind.py','prepare.py','session.py','smoke.py','evaluate.py','upload.cjs','browser.cjs')]]:
            files.update(f for f in root.glob(pattern) if f.is_file())
        save(base/'final-freeze.json',dict(time=datetime.datetime.now().isoformat(),
             files={f.relative_to(root).as_posix():digest(f) for f in sorted(files)},models=previous['models']))
    else:
        lock(sys.argv[1])
