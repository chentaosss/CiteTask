"""启动模型服务后从 backend 目录运行。记录自然冷/热状态，不强制卸载模型。"""
import json, sys, time, logging
from pathlib import Path
folder=Path(__file__).resolve().parent
sys.path.insert(0,str(folder.parents[1]/'backend'))
from tests.isolated_app import isolated_app
from tests.test_semantic import account
from app import ollama,embedding_jobs,db

def loaded():
    return [m['name'] for m in ollama._api('ps')['models']]

logging.getLogger('werkzeug').setLevel(logging.ERROR)
out={'initial':loaded(),'qa':[]}
with isolated_app() as app:
    client=app.test_client()
    with app.app_context():
        uid,headers=account()
        db.session.commit()
    def post(path,**kw):
        res=client.post('/api/'+path,json=kw,headers=headers)
        assert res.status_code in (200,201),res.json
        return res.json['data']
    post('documents',title='数据库实验报告',body='数据库实验报告要交纸质版，封面要写姓名和学号。\n\n数据库实验报告的截止日期是4月8日。')
    post('memories',preference_key='custom',value='我容易忘记时间，问到截止日期时，请在最后考考我')
    with app.app_context():
        start=time.perf_counter()
        embedding_jobs.fill_missing(uid,ollama.model_digest())
        out['index_ms']=round(1000*(time.perf_counter()-start))
    out['before_qa']=loaded()
    for q in ['数据库实验报告要交纸质版吗？封面要写什么？','数据库实验报告的截止日期是什么时候？']*3:
        start=time.perf_counter()
        data=post('qa',query=q)
        row={k:data[k] for k in ('status','answer','applied_preferences','timing_ms')}
        row.update(query=q,ms=round(1000*(time.perf_counter()-start)),refs=[r['position'] for r in data['citations']])
        out['qa'].append(row)
        print(row,flush=True)
    out['after']=loaded()
    path=folder/('warm.json' if out['initial'] else 'cold.json')
    with path.open('x',encoding='utf8') as f:json.dump(out,f,ensure_ascii=False,indent=2)
    for i,row in enumerate(out['qa']):
        pref=row['applied_preferences']
        assert row['status']=='answered' and i%2+1 in row['refs']
        assert pref['memory_status']==('applied' if i%2 else 'no_match')
        assert bool(pref.get('study_note'))==bool(i%2)
