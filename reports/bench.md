# 性能测试与异步边界记录

整理日期：2026-12-09。Harness：Codex；本次复跑者为AI调用脚本，不是真人交叉验收。当前副本无Git元数据，不能绑定当前提交或宣称远端CI通过。以下明确分开本次SQL实验、历史HTTP基线和历史异步实验。

## 1. 本次词面查询对比（已运行）

- 手段：`scripts/bench_lexical.py`，真实独立PostgreSQL/pgvector；构造2个实验室、共30000个合成切片，每个实验室15000条，查询仅授权实验室通用资料。
- 查什么：同一查询`calibration`，同一数据分别执行基线SQL与加入双字GIN候选过滤的SQL。基线仍可能使用其他索引，不能称为完全无索引。
- 判据：两种查询每次返回完全相同的8个切片ID；各预热5次、测量30次，交替运行顺序；失败断言须非零退出。脚本结束回滚合成业务数据。
- 环境与来源：[命令日志](evidence/lexical-benchmark-20261209.txt)、[原始样本和执行计划](evidence/lexical-benchmark-20261209.json)、[时间、Python与源码摘要](evidence/lexical-benchmark-20261209-context.json)。为本机单客户端SQL实验，不调用模型。

| 方案 | 中位数（ms） | P95（ms） | 实测样本数 |
| --- | ---: | ---: | ---: |
| 去掉双字候选过滤的基线 | 5.586 | 6.296 | 30 |
| 双字GIN候选过滤 | 1.109 | 1.273 | 30 |

结论：此次相同结果断言通过、P95观测下降。没有事先约定绝对P95或吞吐门槛，不能事后把测得数字当门禁阈值。EXPLAIN中大切片表使用Bitmap路径，但小资料元数据表仍有Seq Scan，不能写“所有查询无全表扫描”。本实验不测向量召回、模型生成、HTTP并发吞吐或完整系统容量。

复跑前提：已安装requirements-dev.txt，准备独立PostgreSQL/pgvector测试库，并应用迁移。不要指向日常数据库，输出路径须未使用：

```sh
DATABASE_URL=postgresql:///labmate_test make migrate
DATABASE_URL=postgresql:///labmate_test python -m scripts.bench_lexical --output reports/evidence/lexical-new.json
```

## 2. 历史HTTP并发基线（不冒充本次复跑）

来源：[2026-12-06原始报告](evidence/acceptance-6f128c8-bench-baseline.json)，其commit为6f128c8c741bdb2168f734d63e6c2e418997aa90，环境为隔离Docker/PostgreSQL16/pgvector，就绪切片2条；每路径20次请求、并发4，上传39字节虚构文本。

| 路径 | 成功吞吐（次/秒） | 成功请求P95（ms） | 错误率 |
| --- | ---: | ---: | ---: |
| 任务状态查询 | 52.22 | 84.27 | 0 |
| 关键词检索 | 45.43 | 101.74 | 0 |
| 资料提交 | 35.72 | 146.07 | 0 |

这是小样本历史基线，不是2026-12-09代码性能；没有同环境同参数的当前HTTP复测，不能声称完整系统吞吐改善。脚本`scripts/bench_acceptance.py`需要独立Compose、有效的虚构账号凭据文件、已就绪任务/资料ID和能召回该资料的query，固定访问127.0.0.1:8000。它会新增资料任务，不能未经准备在日常系统直接执行。

先用`python -m scripts.bench_acceptance --help`核对参数；从本次隔离环境取真实ID/身份、记录真实提交，再运行。不要把私密账号JSON或密码写入本报告；当前副本没有提交号，所以不提供一个带假SHA/假ID、看似直接可执行的成绩命令。该部分当前版本复测状态：待执行。

## 3. 历史真实队列实验（异步边界，不是吞吐压测）

[evidence/course8-real-queue.json](evidence/course8-real-queue.json)：真实PG、独立Redis、Celery、publisher和API；20次HTTP提交，提交P95为19.169ms，处理最短309.521ms。嵌入固定替身延时300ms，不能视为真实模型耗时。停worker后queued、恢复后同task变ready；重复投递attempts从1到2而切片/成功审计均1。

脚本判据包含异步提交与处理时长关系、恢复及去重断言，已保存结果passed=true；没有定义全系统QPS目标。复跑需Docker/Redis镜像及独立测试库，脚本创建临时Redis和独立进程，输出须未使用：

```sh
COURSE_TEST_DATABASE_URL=postgresql:///labmate_test make check-course8 COURSE_EVIDENCE=reports/evidence/queue-new.json
```

## 4. 性能门禁尚未完成的部分

1. 由小组在测试前约定目标数据量、并发、错误率、P95和吞吐阈值。
2. 在同环境同参数下复跑当前HTTP提交/查询/检索，再保存成功、失败请求及原始样本。
3. 实现阈值判断并纳入CI必需检查。当前Makefile没有把本报告数字设置为自动门槛。
4. 当前SQL对比只说明该合成数据下的局部效果；需要另测向量检索与真实模型场景，不允许以替身推导其性能。

本文件AI生成状态：可用作范围清楚的测试归档；性能阈值门禁、当前HTTP复测及真人复核待完成。不能用本报告给完整性能门禁签“通过”。
