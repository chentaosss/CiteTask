"""在仓库根目录用带有 bs4 和 pypdf 的环境运行。优先核对原始文件，网页正文按块转为纯文本。"""
from pathlib import Path
from hashlib import sha256
import json
from urllib.request import urlopen
from bs4 import BeautifulSoup
from pypdf import PdfReader,PdfWriter

d=Path('docs/round9')
p=Path('../tmp/round9')
(p/'source').mkdir(parents=True,exist_ok=True)
(p/'files').mkdir(exist_ok=True)
def write(f,b):
    if f.exists():assert f.read_bytes()==b,f
    else:f.write_bytes(b)
for item in json.loads((d/'sources.json').read_bytes()):
    k,s,name=item['id'],item['source'],item['file']
    if s.startswith('https://'):
        cache=p/'source'/item['original']
        if not cache.exists():
            with urlopen(s,timeout=30) as resp:raw=resp.read(11000000)
            assert sha256(raw).hexdigest()==item['original'],s
            write(cache,raw)
        b=cache.read_bytes()
    else:b=Path(s).read_bytes()
    assert sha256(b).hexdigest()==item['original'],name
    if name.endswith('.txt'):
        soup=BeautifulSoup(b,'html.parser')
        main=soup.select_one('main' if k.startswith('W') else '[role=main]')
        for t in main.select('script,style, .headerlink'):t.decompose()
        for t in main.select('p,li,h1,h2,h3,h4,dt,dd,pre,tr,div.versionchanged'):t.insert_before('\n\n')
        b=('\n\n'.join(v.strip() for v in main.get_text().split('\n\n') if v.strip())).encode('utf8')
    assert sha256(b).hexdigest()==item['sha256'],name
    write(p/'files'/name,b)
    if k=='O1':reader=PdfReader(p/'files'/name)
for item in json.loads((d/'volumes.json').read_bytes()):
    f=p/'files'/item['file']
    if not f.exists():
        a,b=item['pages']
        w=PdfWriter()
        for page in reader.pages[a-1:b]:w.add_page(page)
        w.write(f)
    assert sha256(f.read_bytes()).hexdigest()==item['sha256'],f
