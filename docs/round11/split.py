"""以提交的 SQL 建临时空库，加载标准测试账号。仅本次实例使用临时 Vite 地址。"""
import json, sys, socket, subprocess, logging, threading
from pathlib import Path
from unittest.mock import patch
from werkzeug.serving import make_server
here=Path(__file__).resolve().parent
root=here.parents[1]
sys.path.insert(0,str(root/'backend'))
from tests.isolated_app import isolated_app
from tests.preview_split import prepare_accounts

logging.getLogger('werkzeug').setLevel(logging.ERROR)
with socket.socket() as temp:
    temp.bind(('127.0.0.1',0))
    port=temp.getsockname()[1]
assert port not in (5173,60855,55173,5000,11434)
ui=f'http://127.0.0.1:{port}'
with patch('app.DEV_ORIGINS',(ui,)), isolated_app(development=True,sql_install=True) as app:
    demo,guest=prepare_accounts(app,False,False)
    app.testing=False
    with make_server('127.0.0.1',0,app,threaded=True) as srv:
        assert srv.server_port not in (5173,60855,55173,5000,11434)
        api=f'http://127.0.0.1:{srv.server_port}'
        thread=threading.Thread(target=srv.serve_forever,daemon=True)
        thread.start()
        try:
            config=dict(ui=ui,api=api,demo=demo,guest=guest)
            subprocess.run(['node',here/'split.cjs'],input=json.dumps(config).encode(),check=True,
                           cwd=root.parent/'tmp/round11',timeout=180)
        finally:
            srv.shutdown()
            thread.join()
