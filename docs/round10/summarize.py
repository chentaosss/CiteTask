"""脱机复核。读取冻结题、首次结果及前两轮基线，仅重建第十轮统计和 CSV。"""
import ast
import csv
import json
import math
from hashlib import sha256
import re
import statistics
import unicodedata
from collections import Counter,defaultdict
from lock import base, root, read, digest, local

def readlines(path):
    return [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()]

def output(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')

def validate():
    for name, value in read(base/'final-freeze.json')['files'].items():
        assert digest(root/name)==value,name
    reference = base.parent/'round9'
    for name,value in read(reference/'seal.json')['files'].items():
        assert digest(reference/name)==value,name
    for name in ('fresh','old','transfer'):
        folder = base/name
        seal = read(folder/'seal.json')
        for filename,value in seal['files'].items():
            assert digest(folder/filename)==value,filename
        assert digest(local/name/'parts.json') == seal['parts']
        stats=read(folder/'indexing.json')
        assert stats['ready']==stats['total']==sum(r['chunks'] for r in read(folder/'imports.json'))
    known = {v['sha256'] for v in read(reference/'sources.json') + read(reference/'volumes.json')}
    for name in ('fresh','transfer'):
        for src in read(base/name/'roster.json'):
            if name=='fresh' and src['id']=='O1':
                continue
            assert src['sha256'] not in known
            assert digest(local/'files'/src['file'])==src['sha256']
            known.add(src['sha256'])
    assert digest(base/'transfer/evaluate.py')==digest(base/'evaluate.py')
    assert digest(base/'transfer/final-freeze.json')==digest(base/'final-freeze.json')
    for name in ('old','fresh'):
        assert digest(base/name/'cases.json')==digest(base/'initial'/name/'cases.json')
        assert read(base/name/'seal.json')['parts']==read(base/'initial'/name/'seal.json')['parts']
    assert digest(base/'old/cases.json')==digest(reference/'cases.json')
    assert digest(base/'fresh/cases.json')==read(base/'precheck/fresh/seal.json')['files']['cases.json']
    assert read(base/'old/seal.json')['parts']==read(reference/'seal.json')['parts']
    old_parts = read(local/'old/parts.json')
    whole = read(local/'fresh/parts.json')['O1']
    with (base/'整本分卷对照.csv').open(encoding='utf-8-sig') as f:
        mapping = list(csv.reader(f))[1:]
    volumes = [(doc,str(i)) for doc in ('O1a','O1b','O1c','O1d') for i in range(1,len(old_parts[doc])+1)]
    assert len(mapping)==len(whole)==len(volumes)==1513
    for n,((page,key,same,h),(doc,k)) in enumerate(zip(mapping,volumes),1):
        assert page==str(n) and key==doc+'.'+k and same=='是'
        assert whole[page]==old_parts[doc][k] and sha256(whole[page].encode()).hexdigest()==h
    # 检查旧题判分和标准化函数的语法树未变化。
    def judge(path):
        return [ast.dump(node) for node in ast.parse(path.read_text(encoding='utf8')).body
                if isinstance(node,ast.FunctionDef) and node.name in ('assess','norm')]
    assert judge(base/'evaluate.py')==judge(reference/'evaluate.py')==judge(base/'initial/evaluate.py')
    # 从已核对的判分函数重算每一行，避免把人工备注或聚合标签当作评分。
    tree = ast.parse((base/'evaluate.py').read_text(encoding='utf8'))
    tree.body = [n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('assess','norm')]
    scope = {'re':re,'unicodedata':unicodedata}
    exec(compile(tree,'evaluate.py','exec'),scope)
    for name in ('old','fresh','transfer','initial/old','initial/fresh'):
        path = base/name
        for c,r in zip(read(path/'cases.json'),readlines(path/'results.jsonl'),strict=True):
            assert c['id']==r['id'] and r['errors']==scope['assess'](c,r), c['id']

def oldrows():
    ref=base.parent/'round8'
    previous=read(ref/'final/summary.json')
    current=read(base/'legacy/summary.json')
    assert previous.keys()==current.keys()
    for suite in [k for k in current if k!='review']+['blind20']:
        if suite=='blind20':
            rows=read(base/'blind20.json')
            earlier=read(ref/'blind20.json')
            assert len(rows)==20
        else:
            rows=read(base/'legacy'/(suite+'.json'))
            earlier=read(ref/'final'/(suite+'.json'))
            assert len(rows)==current[suite]['total']==previous[suite]['total']
            assert current[suite]['sha256']==previous[suite]['sha256']
        if suite!='blind20':
            assert sum(not r['errors'] for r in rows)==current[suite]['passed']
        for r,b in zip(rows,earlier,strict=True):
            assert all(r.get(key)==b.get(key) for key in ('id','q','refs','terms','want','scope','reset'))
            c={**r,'gold':r.get('refs','').split(),'terms':r.get('terms','').split()}
            if 'reset' in r:
                c['dialogue']=r['id'].rsplit('-',1)[0]
            for rec in [r,b]:
                if 'want' in rec:
                    rec.update(status='memory',suggestion=rec['actual'])
                else:
                    rec['citations']=rec['actual']
            yield '早期670',suite,c,r,b

def realrows(mode):
    path=base/mode
    cases=read(path/'cases.json')
    earlier=readlines(base.parent/'round9/results.jsonl') if mode=='old' else readlines(base/'initial/fresh/results.jsonl') if mode=='fresh' else [None]*len(cases)
    assert len(cases)==read(path/'seal.json')['count']
    for c,r,b in zip(cases,readlines(path/'results.jsonl'),earlier,strict=True):
        assert c['id']==r['id'] and (not b or b['id']==r['id'])
        assert r['http']==200
        yield {'old':'第九轮200','fresh':'独立70','transfer':'追加30'}[mode],c['id'][0],c,r,b

def status(r):
    return '、'.join(r['errors']) or '通过'

def first_gap(c,r):
    if not r['errors']:
        return '通过'
    if 'want' in c or not c['gold']:
        return status(r)
    for key,title in [('retrieved','检索未覆盖'),('selected','上下文未覆盖')]:
        if key in r and not set(c['gold'])<=set(r[key]):
            return title
    if r['status']!='answered':
        return '未回答'
    if set(c['gold'])-set(r['citations']):
        return '未完整引用'
    return status(r)

def timing(ms):
    return dict(n=len(ms),mean=round(statistics.mean(ms),1),median=statistics.median(ms),
                p95=sorted(ms)[math.ceil(.95*len(ms))-1],maximum=max(ms)) if ms else {}

def count(rows):
    stats=Counter()
    turns=defaultdict(list)
    times=defaultdict(list)
    failures=[]
    for batch,suite,c,r,b in rows:
        ok=not r['errors']
        stats['n']+=1
        stats['pass']+=ok
        if not ok:
            failures.append(c['id'])
        if b:
            stats['before']+=not b['errors']
            stats['lost']+=not ok and not b['errors']
            stats['fixed']+=ok and bool(b['errors'])
        if c.get('dialogue'):
            turns[(batch,suite,c['dialogue'])].append(ok)
        if 'want' in c:
            times['memory'].append(r['ms'])
            stats['memory']+=1
            stats['memory_pass']+=ok
            stats['positive']+=bool(c['want'])
            stats['false_suggest']+=not c['want'] and bool(r['suggestion'])
            continue
        times['qa'].append(r['ms'])
        stats['qa']+=1
        stats['qa_pass']+=ok
        if '范围' in r['errors']:
            stats['scope_error']+=1
        if not c['gold']:
            stats['negative']+=1
            stats['negative_pass']+=ok
            continue
        stats['answerable']+=1
        stats['answerable_pass']+=ok
        stats['answered']+=r['status']=='answered'
        stats[r['status']+'_status']+=1
        if 'retrieved' in r:
            gold=set(c['gold'])
            stats['positions']+=len(gold)
            stats['found']+=len(gold.intersection(r['retrieved']))
            allowed={s.split('.')[0] for s in gold}
            for key in ('retrieved','selected','citations'):
                stats[key]+=gold<=set(r[key])
            for key in ('citations','candidates'):
                stats['extra_'+key]+=any(s.split('.')[0] not in allowed for s in r[key])
            if len(gold)>1:
                stats['multi']+=1
                stats['multi_pass']+=ok
            if len(allowed)>1:
                stats['multidoc']+=1
                stats['multidoc_pass']+=ok
    return dict(**stats,dialogues=len(turns),complete=sum(all(x) for x in turns.values()),
                timing={k:timing(v) for k,v in times.items()},failures=failures)

def write_csv(filename,rows):
    with (base/filename).open('w',encoding='utf-8-sig',newline='') as f:
        notes=read(base/'review.json')
        w=csv.writer(f)
        w.writerow('批次 题组 编号 对话 提问 预标段号 限定或拒答资料 事实正则或精确摘录 上轮结果 上轮答复 上轮引用 上轮毫秒 本轮理解 检索前列 模型上下文 引用 候选 状态 答复或建议 提示 耗时毫秒 严格判分 首个缺口 变化 复核意见'.split())
        for batch,suite,c,r,b in rows:
            delta='首次' if not b else '持平' if bool(r['errors'])==bool(b['errors']) else '回退' if r['errors'] else '修复'
            def source(row,key):
                return ' '.join(row.get(key,[]))
            prior=b or {}
            cells=[batch,suite,c['id'],c.get('dialogue',''),c['q'],source(c,'gold'),c.get('scope',''),
                   c.get('want','；'.join(c['terms'] if 'terms' in c else [])),status(b) if b else '',
                   prior.get('suggestion',prior.get('answer','')),source(prior,'citations'),prior.get('ms',''),
                   r.get('resolved',''),source(r,'retrieved'),source(r,'selected'),source(r,'citations'),
                   source(r,'candidates'),r['status'],r.get('suggestion',r.get('answer','')),r.get('message',''),
                   r['ms'],status(r),first_gap(c,r),delta,notes.get(batch+'/'+c['id'],'')]
            w.writerow(["'"+x if isinstance(x,str) and x.startswith(('=','+','-','@')) else x for x in cells])

def main():
    validate()
    early=list(oldrows())
    old=list(realrows('old'))
    fresh=list(realrows('fresh'))
    transfer=list(realrows('transfer'))
    assert [len(x) for x in (early,old,fresh,transfer)]==[670,200,70,30]
    rows=early+old+fresh+transfer
    initial=[(batch,suite,c,b,None) for batch,suite,c,r,b in fresh]
    def norm(q):
        return ''.join(ch for ch in unicodedata.normalize('NFKC',q).casefold() if ch.isalnum())
    assert len({(batch,c['id']) for batch,_,c,_,_ in rows})==len(rows)
    assert len({norm(c['q']) for _,_,c,_,_ in fresh+transfer}-{norm(c['q']) for _,_,c,_,_ in early+old})==len(fresh)+len(transfer)
    groups=defaultdict(list)
    for row in rows:
        groups[row[0]+'/'+row[1]].append(row)
    summary={k:count(v) for k,v in [('全部',[(a,s,c,r,None) for a,s,c,r,_ in rows]),('新题首次70',initial),('追加',transfer),('新题合集',[(a,s,c,r,None) for a,s,c,r,_ in fresh+transfer]),('早期',early),('第九轮',old),('独立',fresh),('历史',early+old)]}
    summary['分组']={k:count(v) for k,v in groups.items()}
    summary['首个缺口']={k:dict(Counter(first_gap(c,r) for _,_,c,r,_ in v if r['errors']))
                           for k,v in [('早期',early),('第九轮',old),('独立',fresh),('追加',transfer)]}
    summary['导入']={}
    for mode in ('old','fresh','transfer'):
        data=read(base/mode/'imports.json')
        summary['导入'][mode]=dict(records=len(data),**{field:sum(d[field] for d in data)
            for field in ('parsed_chars','chunks','parse_ms','total_ms')},**read(base/mode/'indexing.json'))
    baseline=[(a,s,c,b,None) for a,s,c,r,b in old]
    summary['第九轮基线']=count(baseline)
    summary['首次合计_两个版本']=count(initial+transfer)
    summary['通过且含同文件额外段落的题数']={}
    for mode,x in (('第九轮基线',baseline),('第九轮',old),('独立',fresh),('追加',transfer)):
        summary['通过且含同文件额外段落的题数'][mode]=sum(bool(set(r['citations'])-set(c['gold']))
            for _,_,c,r,_ in x if not r['errors'] and c.get('gold'))
    output(base/'summary.json',summary)
    write_csv('970项逐题对照.csv',rows)
    write_csv('未通过项.csv',[row for row in rows if row[3]['errors']])
    print(summary['全部'])

if __name__=='__main__':
    main()

