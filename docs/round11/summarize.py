"""只读验收日志，校验完整性，生成两份 UTF-8 BOM 表格和汇总。"""
import csv
import json
import statistics
from collections import Counter
from pathlib import Path

here = Path(__file__).resolve().parent
data = here / 'results'


def read(name):
    return json.loads((data / name).read_bytes())


def rows(name):
    return [json.loads(line) for line in (data / name).read_text(encoding='utf8').splitlines()]


def cell(value):
    if isinstance(value, list):
        return ' | '.join(map(str, value))
    return value


def save(name, headings, records):
    with (here / name).open('w', encoding='utf-8-sig', newline='') as stream:
        output = csv.writer(stream)
        output.writerow(headings)
        for row in records:
            output.writerow([cell(x) for x in row])


labels = {
    'offline-task': '嵌入服务异常时检索原文并完成关联任务',
    'pending-change': '待确认追问在资料变更后失效',
    'empty-workspace': '新账号空工作区与引导',
    'workspace': '工作区导航和资料操作',
    'qa-states': '模拟问答异常与恢复',
    'session-expiry': '真实 401 与本地会话清理',
    'qa': '原文、生成、无依据及跨资料回答',
    'report-scope': '指定资料范围',
    'qa-tasks': '由问答引用创建任务并核对来源',
    'document-import': '导入格式、错误文件与草稿保护',
    'import-qa': '导入后问答和原文定位',
    'acceptance-timing': '检索、筛选、进度共 60 个样本',
    'library-task': '原文检索与任务来源',
    'memories': '回答偏好管理',
    'memory-states': '模拟偏好请求异常',
    'custom-memory': '自定义记忆',
    'custom-memory-return': '重新进入后的偏好',
    'semantic-memory': '条件偏好与自测',
    'proactive-memory': '主动建议与确认',
    'memory-qa': '回答偏好和问答组合',
    'round-eight': '多轮指代与追问',
    'round-seven': '连续对话和切换话题',
    'round-six': '计算、时间差、条件筛选',
    'round-five': '比较与委婉拒绝',
    'field-check': '资料限定、视频时长和未经确认写入检查',
    'round-four-mixed': '称呼前置、后置、无偏好与话题切换',
    'round-three': '范围与记忆组合',
    'auth-sky': '登录页背景',
    'book-opening': '登录过渡',
    'book-spirit': '工作区交互细节',
}
flows = rows('verified.jsonl')
assert Counter(x['name'] for x in flows) == Counter([*labels, 'session-expiry'])
assert {x['user'] for x in flows if x['name'] == 'session-expiry'} == {'demo', 'bench'}
items = [['同源', f['name'], f['user'] or '脚本自建或未登录', labels[f['name']],
          '通过' if f['ok'] else f.get('error', '失败'), f['ms'], 'verified.jsonl'] for f in flows]
s = read('split.json')
assert len(s['registration']) == 7 and s['swagger']['afterReload'] == 401
assert s['swagger']['status'] == 'answered' and s['swagger']['position'] == 2
items.append(['分离', 'registration', '临时账号', s['registration'], '通过', '', 'split.json'])
for key, state, total in [('demo', 'answered', 30), ('guest', 'empty', 0)]:
    case = s[key]
    assert case['account'] == key and case['status'] == state and case['total'] == total
    items.append(['分离', 'split', key, f'问答状态 {state}，可见 {total} 段，{len(case["requests"])} 次请求',
                  '通过', '', 'split.json'])
items.append(['分离', 'swagger', 'demo', '授权调用、引用段号及刷新后 401', '通过', '', 'split.json'])
save('验收清单.csv', ['模式', '脚本', '账号', '验收要点', '结果', '流程毫秒', 'results 下的证据'], items)

checks = rows('checks.jsonl')
scores = read('checks.json')
assert len(checks) == 255 and len({(x['suite'], x['id']) for x in checks}) == 255
for suite, score in scores.items():
    group = [x for x in checks if x['suite'] == suite]
    assert len(group) == score['n'] and sum(not x['errors'] for x in group) == score['ok']
    assert [x['id'] for x in group if x['before'] != x['errors']] == score['changed']
keys = 'suite id group q resolved scope refs terms want status answer actual candidates ms'.split()
save('255项回归对照.csv', ['组别','编号','分类','原问题','解析后问题','范围','预期引用','预期关键内容','预期状态',
     '实际状态','实际回答','引用','候选','耗时毫秒','第十轮判分','本轮判分','判分是否变化'],
     [[*(x.get(k, '') for k in keys), x['before'] or '通过', x['errors'] or '通过',
       '是' if x['before'] != x['errors'] else '否'] for x in checks])
perf = {}
for k, series in read('verified-timing.json').items():
    assert len(series) == 20
    perf[k] = {'median': statistics.median(series), 'p95': sorted(series)[18],
               'max': max(series), 'under_2s': sum(t < 2000 for t in series)}
summary = dict(browser_pass=sum(x[4] == '通过' for x in items), browser_total=len(items),
               regression_pass=sum(not x['errors'] for x in checks), regression_total=len(checks),
               failed=[x['id'] for x in checks if x['errors']], timing_ms=perf)
(here / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
print(summary)
