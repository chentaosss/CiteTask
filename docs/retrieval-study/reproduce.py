"""在独立输出目录串行复测。保留已归档的测量。"""
import datetime, os, sys, subprocess
from pathlib import Path

here = Path(__file__).resolve().parent
tmp = here.parents[2]/'tmp'
run = datetime.datetime.now().strftime('%Y%m%d%H%M%S%f')
env = dict(os.environ,CITETASK_STUDY_RUN=run)
cache = tmp/('retrieval-study-vec-'+run)
out = tmp/('retrieval-results-'+run)
assert not out.exists() and not cache.exists()
print('New output',out,flush=True)
def step(name,*args):
    subprocess.run([sys.executable,'-B','-X','utf8','-u',here/(name+'.py'),*args],env=env,check=True)
try:
    for name in ['common','quality','answers','speed','diagnostics']:
        step(name)
    step('answers','--project')
    if not all((out/name).is_file() for name in ('answers.csv','extra.csv')):
        raise RuntimeError('新回答须复核，见输出目录中的 ungraded-*.csv')
    step('summarize')
finally:
    # 即使模型回答变化需重新复核，也只清理本次生成的向量。
    if cache.is_dir() and cache.resolve().parent==tmp.resolve() and not cache.is_symlink():
        for name in ['queries.bin','corpus.bin']:
            (cache/name).unlink(missing_ok=True)
        for name in ['raw.csv','extra.csv']:
            if (cache/name).is_file():
                (cache/name).rename(out/('ungraded-'+name))
        if not any(cache.iterdir()):
            cache.rmdir()
