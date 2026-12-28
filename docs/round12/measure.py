"""锁定问题、预期内容与引用。对照运行和最终运行使用不同文件，防止覆盖。"""
from pathlib import Path
import hashlib, json, sys, re, time
p = Path(__file__).resolve().parent
sys.path.insert(0, str(p.parents[1]/'backend'))
from tests.field_eval import seed, norm
from tests.isolated_app import isolated_app

source = p / ('challenge.json' if sys.argv[1].startswith('challenge') else 'cases.json')
raw = source.read_bytes()
assert hashlib.sha256(raw).hexdigest() == source.with_suffix('.sha256').read_text().strip()
cases = json.loads(raw)
failed = []
with isolated_app() as app, (p/(sys.argv[1]+'.jsonl')).open('x', encoding='utf8') as out:
    owner, neighbor, keys = seed(app, cases['documents'])
    client = app.test_client()
    def ask(q, context, headers):
        r = client.post('/api/qa', headers=headers, json={'query':q, 'context':context})
        assert r.status_code == 200
        return r.json['data'],r.json['message']
    for i, group in enumerate(cases['groups'],1):
        ctx = ''
        for j,(q,refs,terms,*negative) in enumerate(group,1):
            start = time.perf_counter()
            d,msg = ask(q,ctx,owner)
            assert d['ready'] == d['total'] == len(keys)
            for row in d['citations']+d['candidates']:
                key = keys[row['chunk_id']]
                title,parts = cases['documents'][key[0]]
                assert (row['document_title'], row['content']) == (title,parts[int(key[1:])-1])
            answer = d['answer'] or ''
            actual = [keys[r['chunk_id']] for r in d['citations']]
            errors = []
            if refs:
                if d['status']!='answered':errors.append('漏答')
                if sorted(actual)!=sorted(refs.split()): errors.append('引用')
                if any(not re.search(t,norm(answer)) for t in terms.split()):errors.append('内容')
                if any(re.search(t,norm(answer)) for t in negative):errors.append('误合并')
            elif d['status'] not in ['needs_review','insufficient'] or answer or actual:
                errors.append('应澄清或拒答')
            ctx=d.get('context',ctx)
            case_id=f'L{i:02}-{j}'
            row=dict(id=case_id,q=q,refs=refs,terms=terms,status=d['status'],resolved=d.get('resolved_query',''),
                     actual=actual,answer=answer,message=msg,errors=errors,ms=round((time.perf_counter()-start)*1000))
            out.write(json.dumps(row, ensure_ascii=False)+'\n')
            out.flush()
            if errors:failed.append(case_id)
            print(case_id,errors,flush=True)
        if ctx:
            d,_=ask('那地点呢？',ctx,neighbor)
            assert d['status']=='needs_review' and not (d['answer'] or d['citations'] or d['candidates'])
    print('failed',failed)
