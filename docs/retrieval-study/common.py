"""从仓库根目录调用，输入只读。向量缓存在仓库外的本地临时目录。"""
import csv, hashlib, json, math, os, socket, subprocess, sys, time
from array import array
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCAL = ROOT.parent / 'tmp'
OLD = HERE.parent / 'round9'
RUN = os.environ.get('CITETASK_STUDY_RUN','')
if RUN and not (RUN.isalnum() and RUN.isascii()):
    raise ValueError('Run name must be alphanumeric')
CACHE = LOCAL / ('retrieval-study-vec-'+(RUN or 'v1'))
os.chdir(ROOT / 'backend')
sys.path.insert(0, str(ROOT / 'backend'))
from app import db, ollama
from tests.isolated_app import isolated_app

def read(path):
    return json.loads(path.read_bytes())

def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf8')

def write_csv(path, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def ms():
    return time.perf_counter() * 1000

def pct(xs, p=50):
    return round(sorted(xs)[math.ceil(len(xs)*p/100)-1], 3)

seal = read(OLD/'seal.json')
parts_path = LOCAL/'round9/parts.json'
assert sha(parts_path) == seal['parts']
for f in ['cases.json','imports.json']:
    assert sha(OLD/f) == seal['files'][f]
parts = read(parts_path)
docs = read(OLD/'imports.json')
chunks = [None] + [(d['document'], int(n), d['id']+'.'+n, d['title'], body)
                    for d in docs for n,body in parts[d['id']].items()]
assert len(chunks) == 4604
questions = {c['id']:c for c in read(OLD/'cases.json')
             if c.get('gold') and not c.get('dialogue') and c['id']!='A27'}
for i,(q,gold,terms) in enumerate([
    ('课设选题设计文档上的申报日期是哪一天？','R1.6',['2026','11','25']),
    ('课设选题设计文档里，安排用两套账号做隔离验证的起止日期是什么？','R1.122',['12','28','1','3']),
    ('西北农林的论文撰写规范是哪天经教务处处务会研究通过的？','T1.2',['2026','4','13']),
    ('选题设计文档排期里，1月4日至1月9日这阶段定在哪天提交报告并答辩？','R1.123',['1','9'])
],1):
    code = f'F0{i}'
    questions[code] = dict(id=code,q=q,gold=[gold],terms=terms)
assert len(questions)==143
sample = 'A01 A04 A10 A24 B01 B06 B13 B18 C02 C06 C19 C23 D05 D10 D13 D15 E01 E09 E15 E19 G01 G05 G10 G13 F01 F02 F03 F04'.split()
assert len(set(sample))==28
assert all(set(c['gold']) <= {r[2] for r in chunks[1:]} for c in questions.values())
out = LOCAL/('retrieval-results-'+RUN) if RUN else HERE/'results'
out.mkdir(exist_ok=True)

@contextmanager
def models():
    """只启动和回收自己创建的回环进程。使用已安装模型，不下载。"""
    home = Path(os.getenv('STUDY_OLLAMA',r'D:\Ollama'))
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port = s.getsockname()[1]
    env = dict(os.environ, OLLAMA_MODELS=str(home/'models'), OLLAMA_NO_CLOUD='1',
               OLLAMA_HOST=f'127.0.0.1:{port}')
    proc = subprocess.Popen([home/'bin/ollama.exe','serve'], env=env,
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    print('study Ollama',proc.pid,port,flush=True)
    try:
        with patch.object(ollama, 'HTTPConnection',
                          lambda host, _port, **kw: HTTPConnection('127.0.0.1',port,**kw)):
            for _ in range(30):
                if proc.poll() is not None:
                    raise RuntimeError('Ollama exited')
                try:
                    tags = {m['name']:m['digest'] for m in ollama._api('tags')['models']}
                    break
                except ollama.EmbeddingError:
                    time.sleep(.5)
            else:
                raise RuntimeError('Ollama not ready')
            yield {k:tags[k] for k in (ollama.MODEL,ollama.CHAT_MODEL)} | ollama._api('version')
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=20)
        print('study Ollama closed',proc.pid,flush=True)

def encode():
    CACHE.mkdir(exist_ok=False)
    with models() as tags:
        digest = tags[ollama.MODEL]
        start = ms()
        with (CACHE/'corpus.bin').open('xb') as f:
            for i in range(1,len(chunks),32):
                for v in ollama.embed([t+'\n'+b for _,_,_,t,b in chunks[i:i+32]],digest):
                    array('f',v).tofile(f)
                if i%512==1:
                    print(i,round(ms()-start),flush=True)
        corpus_ms = ms()-start
        timings = {}
        with (CACHE/'queries.bin').open('xb') as f:
            for k,c in questions.items():
                start = ms()
                v, = ollama.embed([c['q']],digest)
                timings[k] = round(ms()-start,3)
                array('f',v).tofile(f)
    save(out/'freeze.json',dict(models=tags,parts=seal['parts'],cases=seal['files']['cases.json'],
         imports=seal['files']['imports.json'],protocol=sha(HERE/'protocol.md'),
         questions=list(questions.values()),sample=sample,corpus_ms=corpus_ms,
         files={f:sha(CACHE/f) for f in ('queries.bin','corpus.bin')},query_ms=timings))
    print('encoded',len(questions),flush=True)

def vectors():
    info = read(out/'freeze.json')
    assert info['questions']==list(questions.values()) and info['sample']==sample
    assert info['protocol']==sha(HERE/'protocol.md')
    def load(f):
        assert sha(CACHE/f)==info['files'][f]
        a = array('f',(CACHE/f).read_bytes())
        return [a[i:i+1024] for i in range(0,len(a),1024)]
    return info, [None]+load('corpus.bin'), dict(zip(questions,load('queries.bin'),strict=True))

if __name__=='__main__':
    encode()
