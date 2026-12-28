"""临时实例的浏览器和条件偏好补测。"""
import logging, subprocess, sys, threading
from pathlib import Path
root=Path.cwd().parent
base=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'backend'))
from tests.isolated_app import isolated_app
from app import custom_style
from flask import send_from_directory
from werkzeug.serving import make_server

logging.getLogger('werkzeug').setLevel(logging.ERROR)
with isolated_app() as app:
    app.config.update(AUTO_EMBED=True,TESTING=False)
    @app.get('/')
    @app.get('/<path:name>')
    def front(name='index.html'):
        return send_from_directory(root/'frontend/dist',name)
    try:
        with make_server('127.0.0.1',0,app,threaded=True) as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:
                subprocess.run(['node',base/'history.cjs',f'http://127.0.0.1:{srv.server_port}/'],cwd=root/'docs/round10',check=True)
            finally:
                srv.shutdown()
    finally:
        app.extensions['embedding_pool'].shutdown()

