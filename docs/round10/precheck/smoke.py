"""临时实例的浏览器和条件偏好补测。"""
import logging, subprocess, sys, threading
from lock import base,root,save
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
                subprocess.run(['node',base/'browser.cjs',f'http://127.0.0.1:{srv.server_port}/'],check=True)
            finally:
                srv.shutdown()
    finally:
        app.extensions['embedding_pool'].shutdown()

values = ["我容易忘记时间，问到截止日期时，请在最后考考我"]
results = []
for question,answer in [
        ('数据库实验报告要交纸质版吗？封面要写什么？','交纸质版，封面写姓名。'),
        ('报告的截止日期是什么时候？','截止日期为4月8日。')]:
    for repeat in range(3):
        results.append([question, custom_style.interpret(values,question,answer)])
save(base/'conditional.json',results)
print(results)
