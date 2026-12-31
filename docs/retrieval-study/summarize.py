"""仅依赖 CSV 和冻结文件，核验逐题引用、计分、路径及汇总。"""
import csv, json, math, random, hashlib, os
from pathlib import Path
from collections import Counter
from statistics import mean

here = Path(__file__).resolve().parent
run = os.environ.get('CITETASK_STUDY_RUN','')
out = here.parents[2]/'tmp'/('retrieval-results-'+run) if run else here/'results'
def load(name):
    with (out/(name+'.csv')).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def pct(rows,key,p=50):
    return round(sorted(float(r[key]) for r in rows)[math.ceil(len(rows)*p/100)-1],3)

def rate(rows,key):
    return round(100*mean(float(r[key]) for r in rows),3)

def timings(rows,key):
    return [pct(rows,key),pct(rows,key,95)]

def compare(a,b):
    assert a.keys()==b.keys()
    delta = [float(a[k])-float(b[k]) for k in sorted(a)]
    rng = random.Random(29)
    sims = sorted(sum(rng.choices(delta,k=len(delta)))*100/len(delta) for _ in range(10000))
    return dict(win=sum(x>0 for x in delta),tie=delta.count(0),loss=sum(x<0 for x in delta),
                pp=round(100*mean(delta),3),bootstrap95=[round(sims[i],3) for i in (249,9749)])

def check():
    frozen = json.loads((out/'freeze.json').read_bytes())
    assert hashlib.sha256((here/'protocol.md').read_bytes()).hexdigest()==frozen['protocol']
    cases = {c['id']:c for c in frozen['questions']}
    quality = load('quality')
    qa = load('answers')
    assert len(quality)==429 and len(qa)==84
    mapping = {}
    for r in quality:
        c = cases[r['id']]
        assert c['q']==r['q'] and c['gold']==r['gold'].split()
        top = r['top5'].split()
        assert len(top)==len(set(top))<=5
        n = len(set(c['gold'])&set(top))
        assert n/len(c['gold'])==float(r['recall'])
        assert int(r['complete'])==(n==len(c['gold'])) and int(r['hit'])==(n>0)
        mapping[r['method'],r['id']] = set(top)
    assert len(mapping)==len(quality)
    for r in qa:
        refs = set(r['refs'].split())
        assert refs<=mapping[r['method'],r['id']]
        gold = set(cases[r['id']]['gold'])
        assert int(r['exact'])==(gold==refs) and int(r['covers'])==(gold<=refs)
        assert int(r['joint'])==int(r['correct'])*int(r['exact'])
    groups,answers,pairs = {},{},{}
    for m in ['keyword','vector','fusion']:
        for g in ['',*'ABCDEFG']:
            a = [r for r in quality if r['method']==m and r['id'].startswith(g)]
            groups[m+g] = dict(n=len(a),recall=rate(a,'recall'),complete=sum(int(r['complete']) for r in a),
                               hit=sum(int(r['hit']) for r in a),db=timings(a,'db_ms'),total=timings(a,'sum_ms'))
        a = [r for r in qa if r['method']==m]
        assert {r['id'] for r in a}==set(frozen['sample']) and len(a)==28
        answers[m] = {key:sum(int(r[key]) for r in a) for key in ['correct','covers','exact','joint']}
        answers[m]['gen'] = timings(a,'generation_ms')
        answers[m]['retrieved'] = sum(set(r['gold'].split())<=mapping[m,r['id']] for r in a)
    for x,y in [('vector','keyword'),('fusion','keyword'),('fusion','vector')]:
        for data,key in [(quality,'recall'),(qa,'correct')]:
            pairs[x+'-'+y+'-'+key] = compare(*[{r['id']:r[key] for r in data if r['method']==m} for m in [x,y]])
    summary = dict(groups=groups,answers=answers,pairs=pairs,
                   encode=timings([r for r in quality if r['method']=='vector'],'encode_ms'))
    speed = load('speed')+load('cost')
    assert len(speed)==1092
    summary['speed'] = {}
    for size,m in dict.fromkeys((r['size'],r['method']) for r in speed):
        rows = [r for r in speed if (r['size'],r['method'])==(size,m)]
        assert len(rows)==len(set((r['id'],r['rep']) for r in rows))==84
        path = size+'-'+m
        plan = (out/'plans'/(path+'.json')).read_text(encoding='utf8')
        for r in rows:
            assert int(r['sample_plan_hnsw'])==('ix_chunk_embeddings_cosine' in plan)
            assert len(set(r['ids'].split())&set(r['exact'].split()))/5==float(r['recall'])
        summary['speed'][path] = dict(ms=timings(rows,'ms'),recall=rate(rows,'recall'),
                  hnsw=int(rows[0]['sample_plan_hnsw']),full=sum(float(r['recall'])==1 for r in rows),
                  speedup=round(pct([r for r in speed if r['size']==size and r['method']=='exact'],'ms')/pct(rows,'ms'),2))
    mixed = load('filtered')
    assert len(mixed)==336
    summary['filtered'] = {}
    for scope,m in dict.fromkeys((r['scope'],r['method']) for r in mixed):
        rows = [r for r in mixed if (r['scope'],r['method'])==(scope,m)]
        assert len(rows)==len(set((r['id'],r['rep']) for r in rows))==21
        name = scope+'-'+m
        plan = (out/'plans'/(name+'.json')).read_text(encoding='utf8')
        for r in rows:
            assert int(r['sample_plan_hnsw'])==('ix_chunk_embeddings_cosine' in plan)
            assert int(r['fallback'])==(len(r['raw'].split())<24)
            if int(r['fallback']):
                assert r['dense']==r['original24']
            for got,ref,key in [('raw','original24','raw_recall'),('dense','original24','dense_recall'),('top5','original5','final_overlap')]:
                assert len(set(r[got].split())&set(r[ref].split()))/len(r[ref].split())==float(r[key])
        summary['filtered'][name] = dict(n=int(rows[0]['rows']),hnsw=int(rows[0]['sample_plan_hnsw']),
                      fallback=sum(int(r['fallback']) for r in rows),
                      raw=rate(rows,'raw_recall'),dense=rate(rows,'dense_recall'),final=rate(rows,'final_overlap'),
                      **{k:timings(rows,k) for k in ['primary_ms','dense_ms','sparse_ms','total_ms']})
    stress = load('shortage')
    assert len(stress)==84
    summary['shortage'] = {}
    for scope in ['wide','minor','tiny','document']:
        rows = [r for r in stress if r['scope']==scope]
        assert len(rows)==21
        for r in rows:
            assert (len(r['raw'].split())<24)==bool(int(r['fallback']))
            assert r['final']==(r['exact'] if int(r['fallback']) else r['raw'])
            for col in ('raw','final'):
                assert len(set(r[col].split())&set(r['exact'].split()))/24==float(r[col+'_recall'])
        summary['shortage'][scope] = dict(fallback=sum(int(r['fallback']) for r in rows),
            initial=timings(rows,'initial_ms'),total=timings(rows,'total_ms'),
            raw=rate(rows,'raw_recall'),final=rate(rows,'final_recall'))
    project = load('project')
    extra = load('extra')
    assert len(project)==143 and len(extra)==28
    by_id = {r['id']:r for r in project}
    assert by_id.keys()==cases.keys() and set(r['id'] for r in extra)==set(frozen['sample'])
    for r in project:
        gold = set(cases[r['id']]['gold'])
        n = len(gold&set(r['top5'].split()))
        assert n/len(gold)==float(r['recall']) and (n>0)==int(r['hit']) and (n==len(gold))==int(r['complete'])
    for r in extra:
        refs = set(r['refs'].split())
        assert refs<=set(by_id[r['id']]['top5'].split())
        gold = set(cases[r['id']]['gold'])
        assert (refs==gold)==int(r['exact']) and (refs>=gold)==int(r['covers'])
        assert int(r['joint'])==int(r['correct'])*int(r['exact'])
    summary['project'] = dict(recall=rate(project,'recall'),db=timings(project,'db_ms'),
             complete=sum(int(r['complete']) for r in project),hit=sum(int(r['hit']) for r in project),
             **{k:sum(int(r[k]) for r in extra) for k in ['correct','covers','exact','joint']})
    return summary

if __name__=='__main__':
    result = check()
    (out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print('Verified 572 retrievals, 112 answers, 1092 vector searches, 336 hybrid runs, 84 shortage probes.')
