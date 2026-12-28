"""沿用第八轮末批脚本，写入独立目录。请从 backend 启动。"""
from pathlib import Path
import json,sys
from lock import base,root,read,digest
sys.path.insert(0,str(root/'backend'))
from tests.isolated_app import isolated_app
from tests.round_seven_eval import dialogues
for name,value in read(base/'final-freeze.json')['files'].items():
    assert digest(root/name)==value
with isolated_app() as app:
    rows = list(dialogues(app,read(root/'backend/tests/eighth_blind.json'),False,"B8-"))
assert len(rows)==20
with (base/'blind20.json').open('x',encoding='utf8') as f:
    json.dump(rows,f,ensure_ascii=False,indent=2)
print('Blind',sum(not r['errors'] for r in rows),'/',len(rows))
