"""用独立 PostgreSQL、临时 HTTP 端口、Chrome 和离线模型运行原有浏览器验收脚本。"""
from pathlib import Path
import json, logging, secrets, shutil, subprocess, sys, threading
from flask import send_from_directory
from unittest.mock import patch
from contextlib import nullcontext
from werkzeug.serving import make_server

here=Path(__file__).resolve().parent
root=here.parents[1]
tmp=root.parent/'tmp/round12'
tmp.mkdir(parents=True,exist_ok=True)
dist=root/'frontend/dist'
sys.path.insert(0,str(root/'backend'))
from tests.isolated_app import isolated_app
from app import ollama
from tests.preview_sources import seed_qa, seed_benchmark

groups={
 'offline':['offline-task'],
 'core':[':pending-change',':empty-workspace','workspace','qa-states','session-expiry','qa','report-scope','qa-tasks','document-import',':import-qa'],
 'speed':['bench:acceptance-timing+library-task','bench:session-expiry'],
 'style':['memories+memory-states'],
 'return':['custom-memory+custom-memory-return'],
 'quiz':['semantic-memory'],
 'suggest':['proactive-memory'],
 'personal':['memory-qa'],
 'dialog':[':grouped',':round-eight',':round-seven',':round-six',':round-five',':field-check+round-four-mixed','round-three'],
 'visual':[':auth-sky',':book-opening',':book-spirit'],
}

def run(group, cases):
    with isolated_app() as app:
        app.config.update(TESTING=False,AUTO_EMBED=True)
        @app.get('/')
        @app.get('/<path:name>')
        def site(name='index.html'):
            return send_from_directory(dist,name)
        password=secrets.token_hex(12)
        if group=='speed':
            seed_benchmark(app,password)
        else:
            seed_qa(app,password)
        with make_server('127.0.0.1',0,app,threaded=True) as server:
            assert server.server_port not in (5000,5173,60855,55173)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                cfg=dict(url=f'http://127.0.0.1:{server.server_port}/',password=password,cases=cases)
                outage=patch.object(ollama,'model_digest',side_effect=ollama.EmbeddingError('离线验收')) if group=='offline' else nullcontext()
                with outage:
                    return subprocess.run(['node',here/'accept.cjs'],input=json.dumps(cfg).encode(),cwd=tmp,timeout=360).returncode
            finally:
                server.shutdown()
                thread.join()

if __name__=='__main__':
    assert (dist/'index.html').exists()
    for file in ['示例.docx','大纲.md','分段.txt','讲义.pdf','无文字.pdf','错误.docx','空白.txt','旧版.doc']:
        shutil.copyfile(root/'frontend/output/playwright'/file,tmp/file)
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    failed=[]
    for arg in sys.argv[1:] or groups:
        group,_,only=arg.partition('/')
        if run(group,[only] if only else groups[group]):
            failed.append(arg)
    if failed:
        sys.exit('Failed: '+str(failed))
