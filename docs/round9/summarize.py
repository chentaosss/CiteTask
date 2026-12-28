from pathlib import Path
from collections import Counter
import json,csv,statistics,math
p=Path("docs/round9")
read=lambda f:json.loads((p/f).read_bytes())
imp=read('imports.json')
parts=json.loads(Path('../tmp/round9/parts.json').read_bytes())
questions=read('cases.json')
res=[json.loads(l) for l in (p/'results.jsonl').read_bytes().splitlines()] if (p/'results.jsonl').exists() else []
data=[dict(c,**r) for c,r in zip(questions,res)]

def ok(x):return not x['errors']
def count(rs):return sum(ok(x) for x in rs)
def hit(x,k):return bool(x.get('gold')) and set(x['gold'])<=set(x[k])
def foreign(x,k):
 allowed={r.partition('.')[0] for r in x.get('gold',[])} or {x.get('scope')}
 return any(a.partition('.')[0] not in allowed for a in x[k])
def measure(rs):
 return dict(n=len(rs),passed=count(rs),full_retrieval=sum(hit(x,'retrieved') for x in rs),full_context=sum(hit(x,'selected') for x in rs),full_cites=sum(hit(x,'citations') for x in rs),answered=sum(x['status']=='answered' for x in rs),wrong_doc=sum(foreign(x,'citations') for x in rs if 'citations' in x),avg_ms=round(statistics.mean(x['ms'] for x in rs)),p95_ms=sorted(x['ms'] for x in rs)[math.ceil(.95*len(rs))-1])
qa=[x for x in data if x.get('gold')]
rag=[x for x in data if x['id'][0]!='I']
mem=[x for x in data if x['id'][0]=='I']
def english(x):return any(k.startswith(('W2','W3','D1','D2','D3')) for k in x['gold'])
allgroups={g:[x for x in data if x['id'][0]==g] for g in 'ABCDEFGHI'}
allgroups.update(total=data,rag=rag,answerable=qa,single=[x for x in qa if len(x['gold'])==1],multiple=[x for x in qa if len(x['gold'])>=2],chinese=[x for x in qa if not english(x)],english=[x for x in qa if english(x)],named=[x for x in qa if '《' in x['q']],unnamed=[x for x in qa if '《' not in x['q']],followups=[x for x in qa if x.get('dialogue') and int(x['id'][1:])%5!=1],with_evidence=[x for x in qa if hit(x,'retrieved')],with_context=[x for x in qa if hit(x,'selected')])
stats={k:measure(v) for k,v in allgroups.items() if v}

import hashlib
assert len(res)==len(questions)==len({r['id'] for r in res})==200
assert all(c['id']==r['id'] for c,r in zip(questions,res))
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
for f,h in read("seal.json")['files'].items():assert sha(p/f)==h
for f,h in read("freeze.json")['files'].items():assert sha(Path(f))==h
assert sha(Path('../tmp/round9/parts.json'))==read('seal.json')['parts']
why=lambda x:('通过' if ok(x) else x['errors'][0] if not x.get('gold') else
 '检索未覆盖' if not hit(x,'retrieved') else '未全部送入模型' if not hit(x,'selected') else '有证据未回答' if x['status']!='answered' else '有证据未完整引用' if not hit(x,'citations') else '跨源或事实待核')
names=dict(zip("ABCDEFGHI",['长文档事实','专业知识','跨资料','版本与相似来源','跨段推理','多轮对话','口语与错字','无依据','主动记忆']))
def refs(x,k):return ' '.join(x.get(k,[]))
def savecsv(name,rows):
 with (p/name).open('w',encoding='utf-8-sig',newline='') as f:
  csv.writer(f).writerows(rows)
review=read('review.json') if (p/'review.json').exists() else {}
savecsv("200项逐题对照.csv",[['编号','类型','对话组','原始问题','预期证据段','应拒答范围','预期事实正则或摘录','系统理解','检索段落','选入上下文','最终引用','待核对候选','状态','回答或记忆建议','接口提示','耗时毫秒','自动判分','首个缺口','复核备注']]+
 [[x['id'],names[x['id'][0]],x.get('dialogue',''),x['q'],refs(x,'gold'),x.get('scope',''),x.get('want','；'.join(x.get('terms',[]))),x.get('resolved',''),refs(x,'retrieved'),refs(x,'selected'),refs(x,'citations'),refs(x,'candidates'),x['status'],x.get('answer',x.get('suggestion','')),x['message'],x['ms'],'、'.join(x['errors']) or '通过',why(x),review.get(x['id'],'')] for x in data])
savecsv("资料导入与来源.csv",[['资料编号','文件','来源','大小字节','提取字符','段数','解析毫秒','导入毫秒','说明','文件SHA256']]+[[r['id'],r['file'],r['source'],r['size'],*[sum(t[k] for t in imp if t['id'].startswith(r['id'])) for k in ['parsed_chars','chunks','parse_ms','total_ms']],'原文件超过1500段，分四卷导入' if r['id']=='O1' else '有1页无文字' if r['id']=='T2' else '',r['sha256']] for r in read('sources.json')])
extra=dict(http=Counter(x['http'] for x in data),statuses=Counter(x['status'] for x in data),first_gap=Counter(why(x) for x in qa),errors=Counter(e for x in data for e in x['errors']),out_of_scope_candidates=sum(foreign(x,'candidates') for x in rag),gold_segments=sum(len(x['gold']) for x in qa),retrieved_segments=sum(len(set(x['gold'])&set(x['retrieved'])) for x in qa),cited_segments=sum(len(set(x['gold'])&set(x['citations'])) for x in qa),cited_total=sum(len(x['citations']) for x in rag),dialogs=[count([x for x in qa if x.get('dialogue')==i]) for i in range(1,6)],rag_median=statistics.median(x['ms'] for x in rag),rag_max=max(x['ms'] for x in rag),sha256=sha(p/'results.jsonl'))
(p/'summary.json').write_text(json.dumps(dict(groups=stats,extra=extra),indent=2,ensure_ascii=False),encoding='utf8')
print(extra)
for k,m in stats.items():print(k,*m.values())
