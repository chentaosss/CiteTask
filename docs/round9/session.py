"""从 backend 运行。隔离库、正式前端构建、真实后台队列；本地原文和明细仅写至 tmp。"""
import os,sys,subprocess,threading,time,json,hashlib,logging,runpy
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[1]
local=root.parent/'tmp'/'round9'
sys.path.insert(0,str(root/'backend'))
from tests.isolated_app import isolated_app
from app import db,embedding_jobs,ollama
from app.models import Chunk,Document,User
from werkzeug.serving import make_server
from flask import send_from_directory
def read(f):return json.loads(f.read_bytes())
def save(f,d):f.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def verify():
 for f,v in read(here/'freeze.json')['files'].items():assert digest(root/f)==v,f
 for s in read(here/'sources.json')+read(here/'volumes.json'):assert digest(local/'files'/s['file'])==s['sha256']
verify()
assert not (here/'results.jsonl').exists()
logging.getLogger('werkzeug').setLevel(logging.ERROR)
with isolated_app() as app:
 app.config.update(AUTO_EMBED=True,TESTING=False)
 @app.get('/')
 @app.get('/<path:name>')
 def frontend(name='index.html'):
    return send_from_directory(root/'frontend/dist',name)
 with make_server('127.0.0.1',0,app,threaded=True) as srv:
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    started=time.perf_counter()
    subprocess.run(['node',here/'upload.cjs',f'http://127.0.0.1:{srv.server_port}/'],check=True)
    srv.shutdown()
 with app.app_context():
    owner=db.session.execute(db.select(User.id)).scalar_one()
    ids={s['document']:s['id'] for s in read(here/'imports.json') if 'document' in s}
    parts={s:{} for s in ids.values()}
    key={}
    for r in db.session.scalars(db.select(Chunk).order_by(Chunk.id)):
        k=ids[r.document_id]
        parts[k][str(r.position)]=r.content
        key[r.id]=k+'.'+str(r.position)
    save(local/'parts.json',parts)
    print('imported',len(ids),len(key))
    model=ollama.model_digest()
    while True:
        n,total=embedding_jobs.coverage(owner,model)
        db.session.remove()
        save(here/'indexing.json',dict(ready=n,total=total,seconds=round(time.perf_counter()-started,1)))
        if n==total or time.perf_counter()-started>1600:break
        print('embedding',n,total)
        time.sleep(5)
    print('coverage',n,total)
    assert n==total==len(key)
    db.session.remove()
 try:
    for _ in range(3600):
        if (local/'run').exists():
            (local/'run').unlink()
            verify()
            try:
                runpy.run_path(str(here/'evaluate.py'),init_globals={'app':app,'owner':owner,'key':key,'parts':parts,'here':here,'local':local})
                break
            except Exception:
                import traceback
                traceback.print_exc()
        if (local/'stop').exists():break
        time.sleep(2)
 finally:
    app.extensions['embedding_pool'].shutdown()
