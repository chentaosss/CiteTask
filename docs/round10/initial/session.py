"""独立 Chrome 导入。old 直接重放，fresh 等待验收题封存。"""
import hashlib, json, logging, runpy, subprocess, sys, threading, time
from pathlib import Path
from werkzeug.serving import make_server
from flask import send_from_directory

base = Path(__file__).resolve().parent
root = base.parents[1]
local = root.parent / 'tmp' / 'round10'
sys.path.insert(0, str(root / 'backend'))
from tests.isolated_app import isolated_app
from app import db, embedding_jobs, ollama
from app.models import Chunk, User

def read(path):
    return json.loads(path.read_bytes())

def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check():
    for f, v in read(base/'final-freeze.json')['files'].items():
        assert digest(root/f) == v, f
    tags = {e['name']:e['digest'] for e in ollama._api('tags')['models']}
    for name, v in read(base/'final-freeze.json')['models']:
        assert tags[name] == v
    for record in read(here/'roster.json'):
        assert digest(files/record['file']) == record['sha256']
    assert not (here/'results.jsonl').exists()

def run():
    check()
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with isolated_app() as app:
        app.config.update(AUTO_EMBED=True, TESTING=False)
        @app.get('/')
        @app.get('/<path:name>')
        def frontend(name='index.html'):
            return send_from_directory(root/'frontend/dist', name)
        try:
            with make_server('127.0.0.1', 0, app, threaded=True) as srv:
                threading.Thread(target=srv.serve_forever, daemon=True).start()
                started = time.perf_counter()
                url = f'http://127.0.0.1:{srv.server_port}/'
                try:
                    subprocess.run(['node', base/'upload.cjs', url, here, files], check=True)
                finally:
                    srv.shutdown()
            with app.app_context():
                owner = db.session.execute(db.select(User.id)).scalar_one()
                ids = {s['document']:s['id'] for s in read(here/'imports.json')}
                assert len(ids) == len(read(here/'roster.json'))
                parts = {s:{} for s in ids.values()}
                key = {}
                for r in db.session.scalars(db.select(Chunk).order_by(Chunk.id)):
                    k = ids[r.document_id]
                    parts[k][str(r.position)] = r.content
                    key[r.id] = k+'.'+str(r.position)
                temp.mkdir(exist_ok=True)
                save(temp/'parts.json', parts)
                if mode == 'old':
                    assert parts == read(local.parent/'round9/parts.json')
                    assert digest(temp/'parts.json') == read(base.parent/'round9/seal.json')['parts']
                model = ollama.model_digest()
                while True:
                    n, total = embedding_jobs.coverage(owner, model)
                    db.session.remove()
                    seconds = round(time.perf_counter()-started, 1)
                    save(here/'indexing.json', dict(ready=n,total=total,seconds=seconds))
                    if n == total or seconds > 1600:
                        break
                    time.sleep(5)
                assert n == total == len(key)
                print('ready', n, seconds, flush=True)
            if mode == 'fresh' and not (here/'seal.json').exists():
                for _ in range(3600):
                    if (temp/'stop').exists():
                        return
                    if (temp/'run').exists():
                        break
                    time.sleep(2)
                else:
                    raise TimeoutError()
            check()
            runpy.run_path(str(base/'evaluate.py'), init_globals=dict(app=app,owner=owner,key=key,
                           parts=parts,here=here,local=temp))
            check_hashes = read(base/'final-freeze.json')['files']
            assert all(digest(root/f)==v for f,v in check_hashes.items())
        finally:
            app.extensions['embedding_pool'].shutdown()

if __name__ == '__main__':
    mode = sys.argv[1]
    assert mode in ('old','fresh')
    here, temp = base/mode, local/mode
    files = local.parent/('round9' if mode == 'old' else 'round10')/'files'
    run()
