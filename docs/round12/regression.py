"""复核第六轮单位、计算及第八轮跨轮对话，读取原题、原判分与第十轮结果。"""
import hashlib, json, sys
from pathlib import Path
folder=Path(__file__).resolve().parent
root=folder.parents[1]
sys.path.insert(0,str(root/'backend'))
from tests.isolated_app import isolated_app
from tests.field_eval import evaluate
from tests.round_eight_eval import SCENARIOS,HOLDOUT,TRANSFER,HISTORY
from tests.round_seven_eval import dialogues
from tests.round_six_eval import NEW

baseline=folder.parent/'round10'
specs=[NEW,('extra','round6_transfer',32),SCENARIOS,HOLDOUT,TRANSFER,('blind20','eighth_blind',20,'B8-')]
specs.extend(HISTORY[-3:])
target = folder / sys.argv[1]
target.mkdir(exist_ok=True)
expected_delta = json.loads((folder/'criteria.json').read_bytes())
stats={}
with isolated_app() as app,(target/'checks.jsonl').open('x',encoding='utf8') as out:
    for suite,name,n,*prefix in specs:
        raw=(root/'backend/tests'/f'{name}.json').read_bytes()
        data=json.loads(raw)
        before=baseline/('blind20.json' if suite=='blind20' else f'legacy/{suite}.json')
        expected=json.loads(before.read_bytes())
        assert len(expected)==n
        saved=json.loads((baseline/'final-freeze.json').read_bytes())['files']
        assert hashlib.sha256(raw).hexdigest()==saved[f'backend/tests/{name}.json']
        stream=dialogues(app,data,False,prefix[0]) if prefix else evaluate(app,data)
        ok=0
        changed=[]
        for old,r in zip(expected,stream,strict=True):
            assert all(r.get(k)==old.get(k) for k in ['id','q','refs','terms','scope','want','reset'])
            if r['errors']!=old['errors']:changed.append(r['id'])
            ok+=not r['errors']
            out.write(json.dumps(dict(suite=suite,before=old['errors'],**r),ensure_ascii=False)+'\n')
            out.flush()
        stats[suite]=dict(ok=ok,n=n,changed=changed)
        print(suite,stats[suite],flush=True)
(target/'checks.json').write_text(json.dumps(stats,indent=2),encoding='utf8')
for suite, scores in stats.items():
    changed = set(scores['changed']) - expected_delta.keys()
    assert not changed, (suite, changed)
