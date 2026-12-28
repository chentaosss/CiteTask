"""从本机真实文档复制原件，保留文档来源与字节摘要。整本教材只用于导入专项。"""
from lock import base,root,local,save,read,digest
from shutil import copyfile

sources = [
    ('P','Python任务管理入门练习','../practice/01_task_manager/README.md'),
    ('J','前后端独立启动与联调','docs/前后端独立启动与联调.md'),
    ('L','任务来源设计与验收','docs/任务来源设计与验收.md'),
    ('A','Axios使用手册','frontend/node_modules/axios/README.md'),
    ('R','follow-redirects使用手册','frontend/node_modules/follow-redirects/README.md'),
    ('Z','fflate压缩库说明','frontend/node_modules/fflate/README.md'),
    ('U','Vue包说明','frontend/node_modules/vue/README.md'),
    ('D','debug日志库说明','frontend/node_modules/debug/README.md'),
]
files = local/'files'
files.mkdir(exist_ok=True)
folder = base/'fresh'
folder.mkdir(exist_ok=True)
roster = []
seen = {s['sha256'] for s in read(base.parent/'round9/sources.json')}
for key, title, source in sources:
    path = root/source
    target = files/(title+path.suffix)
    assert digest(path) not in seen
    seen.add(digest(path))
    copyfile(path,target)
    roster.append(dict(id=key,file=target.name,source=source,sha256=digest(target)))
book = next(s for s in read(base.parent/'round9/sources.json') if s['id']=='O1')
copyfile(local.parent/'round9/files'/book['file'],files/book['file'])
assert digest(files/book['file']) == book['sha256']
save(folder/'roster.json',roster+[book])
