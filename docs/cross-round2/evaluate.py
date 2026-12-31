"""使用当前工作树和指定轮次的独立实例，基线与新版分别运行。不向接口传标准答案。"""
import os, sys
from pathlib import Path
from unittest.mock import patch

here = Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'retrieval-study'))
if not os.getenv('CITETASK_STUDY_RUN'):
    raise RuntimeError('必须指定新的本地试验名')
from common import *
from speed import populate, build
from app import generation, semantic, rag
from flask_jwt_extended import create_access_token

cases = [questions[k] for k in questions if k[0]=='C' or k in ('D22','D23')]
extra = [
 ('《Web系统设计与开发实践任务书》Flask能用什么生成OpenAPI，《西北农林科技大学论文撰写规范》中文题名一般多少字以内，《武汉理工大学毕业设计管理办法》答辩至少多久？','W1.48 T1.51 T2.76'),
 ('《武汉理工大学毕业设计管理办法》免费查重几次？《Web系统设计与开发实践任务书》缺初始化SQL扣几分？《中文语义检索接口与验收》默认top_k多少？','T2.67 W1.222 N2.8'),
 ('《中文语义检索接口与验收》默认返回几条，《可控记忆设计与验收》首版能保存几条偏好，《数据库初始化与部署验收》模型服务用哪个端口？','N2.8 N3.14 N1.6'),
 ('武汉科技大学获准休学后几日内办完手续，肇庆医学院收到退学通知后几日内可书面申诉？','S1.273 S2.126'),
 ('《哈佛拍卖项目要求》《哈佛搜索项目要求》分别规定演示视频不能超过几分钟？','W3.46 W2.54'),
 ('《中文语义检索接口与验收》相似度相同怎么取舍？《系统需求分析》提问和资料向量采用什么距离？','N2.17 R2.11'),
 ('《武汉理工大学毕业设计管理办法》答辩至少多久，《西北农林科技大学论文撰写规范》规定的地铁票价是多少？',''),
 ('《中文语义检索接口与验收》默认top_k是多少，《不存在的服务清单》地址是什么？',''),
 ('《哈佛搜索项目要求》和《哈佛拍卖项目要求》各自的食堂晚餐价格是多少元？',''),
 ('《Web系统设计与开发实践任务书》演示占几分，《系统需求分析》公交站在哪，《中文语义检索接口与验收》默认top_k是多少？',''),
]
cases.extend(dict(id=f'X{i:02}',q=q,gold=g.split()) for i,(q,g) in enumerate(extra,1))
cases.extend(questions[k] for k in 'A01 A04 A10 B06 D05 E09 G05 F03'.split())
assert len(cases)==45

# 第二轮应用代码冻结后另组问题，仅用于迁移检查。仍复用同一批资料。
transfer = [
    ("《西北农林科技大学论文撰写规范》关键词之间用什么分隔，《武汉理工大学毕业设计管理办法》答辩须回答几个问题？","T1.22 T2.79"),
    ("《Web系统设计与开发实践任务书》报告正文约多少字？《西北农林科技大学论文撰写规范》中文摘要一般多少字？","W1.97 T1.21"),
    ("《中文语义检索接口与验收》未登录会返回什么状态码，《武汉理工大学毕业设计管理办法》个人陈述至少几分钟？","N2.11 T2.77"),
    ("《长江大学操作系统实验指导第3卷》fork失败的返回值是多少，《哈佛拍卖项目要求》录像最长允许几分钟？","O1c.119 W3.46"),
    ("《Web系统设计与开发实践任务书》架构与数据库设计多少分，《上海海洋大学现代操作系统实验》用什么命令查看进程？","W1.212 O2.42"),
    ("《西北农林科技大学论文撰写规范》教务处何时研究通过？《肇庆医学院学籍管理规定》转学申请表需要几份？《中文语义检索接口与验收》query最多多少字符？","T1.2 S2.92 N2.8"),
    ("《武汉理工大学毕业设计管理办法》每人免费检测几次，全文重复率一般上限是多少？《西北农林科技大学论文撰写规范》关键词最多几个？","T2.67 T1.22"),
    ("《肇庆医学院学籍管理规定》接到开除学籍通知后几天内能申诉？《中文语义检索接口与验收》数据库查询失败返回什么状态码？","S2.126 N2.11"),
    ("《武汉理工大学毕业设计管理办法》个人陈述至少几分钟？《中文语义检索接口与验收》机场停车费多少元？",""),
    ("《西北农林科技大学论文撰写规范》中文摘要一般多少字，《哈佛搜索项目要求》演示视频必须用哪款相机拍摄？",""),
]
if '--transfer' in sys.argv:
    sys.argv.remove('--transfer')
    cases=[dict(id=f'H{i:02}',q=q,gold=g.split()) for i,(q,g) in enumerate(transfer,1)]

def labels(items):
    result=[]
    for row in items:
        key=row['chunk_id']
        assert chunks[key][4]==row['content'] and chunks[key][0]==row['document_id']
        result.append(chunks[key][2])
    return result

def run(name):
    if not name.isascii() or not name.isalnum():
        raise ValueError("试验标签只能用英文字母和数字")
    inf,vs,_ = vectors()
    target=out/(name+'.jsonl')
    assert not target.exists()
    save(out/(name+'-inputs.json'),dict(cases=cases,code={p.name:sha(p) for p in Path(semantic.__file__).parent.glob('*.py')},
                                       models=inf['models'],source=inf['parts'],encoded=inf['files']))
    with isolated_app() as app,app.app_context(),db.engine.connect() as sa,models() as tags:
        assert tags==inf['models']
        conn=sa.connection.driver_connection
        digest=tags[ollama.MODEL]
        populate(conn,vs,digest)
        build(conn,0,4603,digest)
        headers={'Authorization':'Bearer '+create_access_token(identity='1')}
        client=app.test_client()
        ollama.embed(['预热'],digest)
        ollama.chat([dict(role='user',content='回答好')],dict(type='object',properties={'ok':{'type':'boolean'}}))
        search,context=semantic.search,generation.context
        def recorded(*args,**kw):
            s=kw['scope']
            trace['scope']=list(s.ids)
            result=search(*args,**kw)
            trace['retrieved']=labels(result['items'])
            return result
        def selected(*args,**kw):
            result=context(*args,**kw)
            # 分问按文件独立装入。全局复核若使用较小子集，不重复记数。
            for label in labels(result[0]):
                if label not in trace.setdefault('selected',[]):
                    trace['selected'].append(label)
            return result
        with target.open('x',encoding='utf8') as f,patch.object(semantic,'search',recorded),patch.object(generation,'context',selected):
            for c in cases:
                trace=dict(scope=[],retrieved=[])
                start=ms()
                r=client.post('/api/qa',headers=headers,json={'query':c['q']})
                elapsed=round(ms()-start,3)
                assert r.status_code==200,(c['id'],r.status_code)
                result=r.json['data']
                trace.setdefault('selected',[])
                refs=labels(result['citations'])
                assert set(refs)<=set(trace['selected'])
                row=dict(id=c['id'],ms=elapsed,status=result['status'],answer=result['answer'] or '',
                         refs=refs,gold=c['gold'],timing=result['timing_ms'],message=r.json['message'],**trace)
                f.write(json.dumps(row,ensure_ascii=False)+'\n')
                f.flush()
                print(c['id'],trace['scope'],row['status'],refs,elapsed,flush=True)
    print(name,'closed')

def compare(before, after):
    """只导出来源编号、时间和摘要。最终答对与否仍须逐题阅读原文判断。"""
    manifests = [read(out/(name+'-inputs.json')) for name in (before,after)]
    for key in ('models','cases','source','encoded'):
        assert manifests[0][key] == manifests[1][key]
    assert manifests[0]['cases']==cases
    export, summary = [], []
    for version, name in zip(('before','after'),(before,after)):
        results = [json.loads(s) for s in (out/(name+'.jsonl')).read_text(encoding='utf8').splitlines()]
        assert len(results)==len(cases)
        for n,(c,r) in enumerate(zip(cases,results,strict=True)):
            assert (r['id'],r['gold'])==(c['id'],c['gold'])
            assert set(r['refs']) <= set(r['selected']) <= set(r['retrieved'])
            group = 'negative' if not c['gold'] else 'cross' if n<33 else 'control'
            # H04 首录误标为成功分支。保留初始标签，离线评分两边统一改用写明失败返回值的前一段。
            gold=set(c['gold'])
            if c['id']=='H04':
                assert gold=={'O1c.119','W3.46'} and '创建失败' in parts['O1c']['118']
                gold={'O1c.118','W3.46'}
            row=dict(version=version,group=group,id=r['id'],status=r['status'],ms=r['ms'],**r['timing'])
            for key in ('gold','retrieved','selected','refs'):
                row[key]=' '.join(r[key])
            row['scored_gold']=' '.join(sorted(gold))
            if gold:
                row['recall5']=len(gold.intersection(r['retrieved'][:5]))/len(gold)
                for key,pool in [('top5',r['retrieved'][:5]),('all',r['retrieved']),
                                 ('context',r['selected']),('citations',r['refs'])]:
                    row[key]=int(gold.issubset(pool))
            row['answer_sha256']=hashlib.sha256(r['answer'].encode()).hexdigest()
            export.append(row)
        for group in ('cross','negative','control','total'):
            records=[r for r in export if r['version']==version and (group=='total' or r['group']==group)]
            if not records:
                continue
            stats=dict(version=version,group=group,n=len(records),
                       answered=sum(r['status']=='answered' for r in records))
            for key in ('recall5','top5','all','context','citations'):
                stats[key]=round(sum(r[key] for r in records)/len(records),5) if group in ('cross','control') else ''
            for key in ('ms','retrieve','generate'):
                for p in (50,95):
                    stats[f'{key}_p{p}']=pct([r[key] for r in records],p)
            summary.append(stats)
    prefix='transfer-' if cases[0]['id'].startswith('H') else ''
    write_csv(out/(prefix+'details.csv'),export)
    write_csv(out/(prefix+'summary.csv'),summary)
    save(out/(prefix+'inputs.json'),dict(models=manifests[0]['models'],source=manifests[0]['source'],
         encoded=manifests[0]['encoded'],cases_sha256=hashlib.sha256(json.dumps(cases,sort_keys=True).encode()).hexdigest(),
         before=manifests[0]['code'],after=manifests[1]['code']))


if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='compare':
        compare(*sys.argv[2:])
    elif len(sys.argv)==2:
        run(sys.argv[1])
    else:
        raise SystemExit("evaluate.py <label> 或 evaluate.py compare <baseline> <new>")
