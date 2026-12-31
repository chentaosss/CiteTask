# 复核与复跑

基线提交 `c985ccc25813a39203e4d4fc25fa048d55ab41f3`。从 Web-System-Design 仓库根目录执行。Python 使用项目虚拟环境，不运行预览、前端或正式 API。

## 只复核归档

```powershell
.\backend\.venv\Scripts\python.exe -B -X utf8 docs\retrieval-study\summarize.py
```

只读 CSV、协议和计划，重建本目录 [summary.json](results/summary.json)。无需模型或原文。脚本校验题目和预标段、每次召回、引用是否属于候选、近邻交集、补查结果、计划里的向量索引名和样本数。人工事实复核已固化，脚本不能替代阅读原文。

## 重新运行实验

需要相同的本地原文 `..\tmp\round9\parts.json`、第九轮封存文件、已有后端依赖、PG18 与 vector 扩展，以及独立 Ollama 目录中的两个已安装模型。仓库不附原文或向量。先校验题库、导入清单和语料的 SHA-256。缺少原文或摘要不符时停止，不尝试从正式数据库取数。

```powershell
$env:PG_BIN = 'D:\PostgreSQL\18\bin'
$env:STUDY_OLLAMA = 'D:\Ollama'
.\backend\.venv\Scripts\python.exe -B -X utf8 -u docs\retrieval-study\reproduce.py
```

入口为每次运行分配独立的 `..\tmp\retrieval-results-时间戳`。不要加 Python 的 -O 选项，以保留断言。数据库步骤均用 [isolated_app](../../backend/tests/isolated_app.py) 启动随机端口、随机密码的新库，检查实际数据目录，结束时自动回收。Ollama 仅在回环地址动态端口启动，研究进程局部重定向项目客户端，只结束自己创建的服务。模型目录只提供本地模型，不拉取新模型。建图会话允许使用 768 MB 维护内存，需预留临时磁盘和内存。

| 文件 | 作用 |
|---|---|
| [common.py](common.py) | 固定题号和日期依据，核对第九轮封存，真实编码，记录冻结数据 |
| [quality.py](quality.py) | 在临时表串行查三路前五，首轮 4 题预热，保存逐题计时 |
| [answers.py](answers.py) | 统一生成回答。题目、回答、引用和预标依据都与归档一致时复用原判分，并清理重复的临时回答 |
| [speed.py](speed.py) | 创建真实项目表数据与合成压力数据，逐级建图，比较自然及偏好计划 |
| [filtered.py](filtered.py) | 截取原始 SQL，测试范围和重排，追加成本参数试验 |
| [diagnostics.py](diagnostics.py) | 在另一实例直接运行原项目排序，再扩至 5 万做迭代扫描关闭时的补查测试 |
| [summarize.py](summarize.py) | 对照 CSV 重新验算，生成汇总与配对区间 |
| [reproduce.py](reproduce.py) | 串行调度，清理本次二进制向量临时文件，保留实验输出 |

生成回答可能随软件、驱动或硬件变化。需重新核读的批次会在新目录保留 ungraded-raw.csv 或 ungraded-extra.csv。复核后填写 expected、correct、joint、review 四列，分别保存为 answers.csv 或 extra.csv。在当前 PowerShell 临时设置 CITETASK_STUDY_RUN 为新目录末尾的数字，再执行 summarize.py，即可仅对新结果汇总。HNSW 每次建图和系统缓存均可能改变时间或边界近邻。

## 如何读文件

- [quality.csv](results/quality.csv)、[project.csv](results/project.csv) 的 gold 和 top5 以空格分隔，W1.212 代表第九轮 W1 资料第 212 段。recall 是比例，complete 和 hit 是 0 或 1。db_ms 是检索段，sum_ms 为主实验逐题加编码后的估算。
- [answers.csv](results/answers.csv)、[extra.csv](results/extra.csv) 记录模型原答、引用段号、复核要点和判分。covers 允许多引，exact 要求引用集合完全一致，joint 还要求事实正确。事实标签来自逐条核读，未按预标词命中自动计正确。
- [speed.csv](results/speed.csv) 中 exact、natural、prefer、ef120 对应精确、自然、偏向索引 40 和偏向索引 120。后两者设置 enable_seqscan=off，以实际计划为准。[cost.csv](results/cost.csv) 是发现 5 万自然顺扫后的单独诊断。
- [filtered.csv](results/filtered.csv) 中 original 为原候选，auto40 为实验自然路径，prefer40/120 临时降低排序和顺扫优先级，词法前恢复。primary_ms 为首次向量 SQL，dense_ms 含不足补查，total_ms 延伸至规则重排，偏好路径含计时区间内的参数恢复往返。计时不含预先编译候选 SQL。raw、dense、top5 是首次、补查后、重排后的 ID。原始基线是 original24 和 original5。合成数据使用占位正文，词法成本和重排表现均受影响。
- [shortage.csv](results/shortage.csv) 独立重建图，关闭迭代并偏向向量索引。此表只测向量候选及补查，不含词法和重排。
- [plans](results/plans) 共 43 份 PostgreSQL EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) 结果，均为各配置固定样例 A01。保留节点、读块与实际行数，替换向量长常量。sample_plan_hnsw 只代表该配置样例，未对每次定时请求额外执行 EXPLAIN。性能表使用数字 ID，和质量表中的来源段号分开。
