# 项目报告 · LabMate

**项目：** 实验室设备预约与故障报修助手。**仓库：** [kyliang822/LabMate](https://github.com/kyliang822/LabMate)。**Harness：** Codex。

**成员与分工：** 庾耀丹负责初版登录与权限、设备查询、资料异步入库、预约确认与取消、报修工单流转及MCP基础工具，代码主要位于 `backend/app/`、`worker/`、`mcp_server/` 和 `migrations/`；梁可怡负责后续增加设备与资料管理界面、多智能体及技能独立绑定、自然语言预约报修、流式多轮问答和MCP工具调用（`web/src/`、`ai_service/`、`backend/app/`、`mcp_server/`），并补充自动化测试、CI门禁及评审验收记录（`tests/`、`.github/workflows/`、`reports/`）。

## 1．一句话介绍

LabMate面向实验室使用者与管理员，解决设备资料分散、使用与故障咨询缺少指导、预约冲突及报修信息不完整的问题：使用者通过系统接入的智能体获取设备指导、排查故障并整理预约或报修，管理员维护本实验室的设备、资料、预约和工单，不同角色按权限操作，各实验室数据相互隔离。

## 2．AI 写了什么

代码与规约由 AI 生成，小组提出需求并组织核验；代码与规约之外的 AI 产出如下，每项列出路径及内容：

1. **规则文件**：[AGENTS.md](AGENTS.md)、`docs/standards/`。内容：约定服务端授权、操作确认、秘密管理、七类核查及评审完成条件，作为生成代码和自审的依据。
2. **测试用例**：`tests/unit/`、`tests/integration/`、[tests/e2e/business.mjs](tests/e2e/business.mjs)。内容：检查参数与权限边界、预约冲突和幂等、事务回滚，以及浏览器中的资料、问答、绑定和预约报修流程。
3. **评审与风险记录**：[reports/review-01.md](reports/review-01.md)、[reports/review-02.md](reports/review-02.md)、[reports/review-03.md](reports/review-03.md)、[reports/review-04.md](reports/review-04.md)、[reports/review-05.md](reports/review-05.md)、[reports/risk-concurrency.md](reports/risk-concurrency.md)、[reports/risk-transaction.md](reports/risk-transaction.md)、[reports/risk-authz.md](reports/risk-authz.md)。内容：记录检查手段、对象、判据、结果和证据。
4. **性能脚本与报告**：[scripts/bench_lexical.py](scripts/bench_lexical.py)、[scripts/bench_acceptance.py](scripts/bench_acceptance.py)、[reports/bench.md](reports/bench.md)。内容：分别测量词面SQL查询与HTTP提交/查询性能，保存参数、原始样本、P95和吞吐，并说明结果的适用范围。
5. **验证命令编排**：[Makefile](Makefile)、[.github/workflows/module-check.yml](.github/workflows/module-check.yml)、[scripts/check_security.py](scripts/check_security.py)。内容：编排静态检查、单元与集成测试、前端构建、浏览器回归和依赖/秘密扫描，将相关检查接入CI。
6. **专项验收脚本**：[scripts/verify_access_boundaries.py](scripts/verify_access_boundaries.py)、[scripts/course_async_acceptance.py](scripts/course_async_acceptance.py)。内容：用五账号核对访问权限及业务副作用，并验证真实队列中的异步提交、停机恢复和重复投递去重。
7. **使用与交付文档**：[README.md](README.md)、[docs/runbooks/deployment.md](docs/runbooks/deployment.md)、[reports/report-submission.md](reports/report-submission.md)。内容：说明环境配置、启动与迁移、备份恢复、验证命令、录屏顺序及提交前检查事项。
8. **合成评测资料与评测脚本**：[docs/evaluations/synthetic-qa-cases.tsv](docs/evaluations/synthetic-qa-cases.tsv)、[scripts/eval_live.py](scripts/eval_live.py)。内容：提供虚构设备问答场景，编排真实模型与隔离契约评测，记录依据、引用、安全边界及失败结果。
Harness为Codex；七类清单在 [AGENTS.md](AGENTS.md)，检查手段与证据汇总在 [reports/review-04.md](reports/review-04.md)：

以下将手段分开标明：**脚本**检查能写成断言的结果；**AI自审**检查需求语义、规则复用及证据适用范围。后者不表示永远不能自动化，也不代替真人业务确认；已固化的反例继续由脚本回归。

| 核查类  | 核查问题                          | 用什么手段查、怎么判                                                                                                     |
| ---- | ----------------------------- | -------------------------------------------------------------------------------------------------------------- |
| 接口入口 | 参数、身份和返回范围是否受控？               | **脚本**：接口用例及真实账号反例，断言未登录401、非法参数422、越范围404，返回不泄露数据。                                                            |
| 业务逻辑 | 草稿确认、幂等与工单状态是否符合需求？           | **AI自审**：对照 `openspec/changes/` 判断规则与需求语义是否一致；**脚本**：场景测试断言确认前无写入、重放不重复、非法转换不修改数据。                             |
| 数据库  | 约束、并发、回滚是否有效？                 | **脚本**：真实 PostgreSQL 并发及故障注入，断言记录唯一、失败整体回滚；**AI自审**：结合查询范围审读执行计划，不把局部索引效果推为所有查询均无扫描。                           |
| 公共函数 | HTTP/MCP 是否复用业务规则，边界输入是否正确退出？ | **AI自审**：沿调用链核对规则是否集中、是否存在语义重复，不能仅凭测试通过判断；**脚本**：Ruff 与 `tests/unit/` 检查静态问题和边界结果。                             |
| 错误处理 | 超时、截断、重投是否误报成功？               | **脚本**：模型流、任务重投和审计故障注入，断言安全错误码、失败终态、无重复写入。                                                                     |
| 安全   | 是否越权、执行恶意内容或泄露秘密？             | **脚本**：`make check-security` 及权限、XSS、工具注入反例，断言扫描退出0、恶意内容不执行、拒绝请求无业务副作用。                                        |
| 性能   | 查询是否有界、慢处理是否异步，测量能证明什么？       | **脚本**：SQL对比与真实队列实验；**AI自审**：判断测量范围与结论是否一致。3万切片词面SQL的P95为6.296→1.273ms，不代表整站容量；见 [bench.md](reports/bench.md)。 |

## 3．审核记录

每条对应一份 `reports/review-0X.md`，复跑命令和原始证据在各记录中；同一条含两种手段时，分别说明各自负责的判断。

| **用什么手段查**                                                    | **查了什么**                   | **怎么判的**                                                              | **结果**                                                                                    |
|:------------------------------------------------------------- |:-------------------------- |:--------------------------------------------------------------------- |:----------------------------------------------------------------------------------------- |
| **脚本**：真实库集成测试、五账号HTTP/SQL探测                                  | 业务确认、权限、幂等、事务；             | 确认前无正式写入；重叠预约仅一成功；跨实验室/所有者404；审计失败整体回滚。                               | 相关用例通过；真实账号52项符合预期，拒绝请求前后业务表数量一致。记录：[review-01.md](reports/review-01.md)                  |
| **AI自审**：审读工具与出处的信任边界，无法仅靠现有脚本判断规则是否完整；**脚本**：集成测试和两轮真实模型工具专项 | 智能体绑定、MCP调用范围与引用来源；        | 自审检查出处由宿主授权结果建立、模型文本不能授权；脚本断言只读工具交集、绑定隔离、未知引用拒绝、无未确认写入。               | 所查边界符合规则，反例通过；两轮专项均完成回答、业务写入0，不等于完整模型质量验收。记录：[review-02.md](reports/review-02.md)         |
| **脚本**：接口、模型流与浏览器故障注入                                         | 非法输入、XSS、恶意工具文本、错误脱敏和资源上限； | 非法参数422；脚本内容不执行；提供方诊断不回显；超时、截断、超限不误报成功。                               | 所列反例通过，无越权或未确认业务写入；结论限应用层专项。记录：[review-03.md](reports/review-03.md)                       |
| **脚本**：浏览器操作及SQL对比；**AI自审**：核对指标与结论的适用范围，无法由现有脚本独立判定          | 管理交互、绑定编辑、会话恢复及性能证据；       | 脚本断言页面与读库结果一致、SQL两方案返回相同8条切片；自审不将局部词面实验推为向量或整站性能。                     | 交互断言及结果等价检查通过；性能结论限定在已测数据、查询与环境。记录：[review-04.md](reports/review-04.md)                   |
| **AI自审**：分析异步时序与CI日志；**脚本**：Playwright受控延迟回归                  | 初始化恢复清空首次回答的竞争；            | 自审定位异步等待后误读新会话状态；脚本挂起初始请求，断言初始化时禁用操作、完成后首段可见且停止保留片段。                  | 发现竞争并补反例；旧实现失败，修复后同例及完整浏览器流程通过，远端绿项见第5节。记录：[review-05.md](reports/review-05.md)           |
| **人工确认**：确认业务取舍                                               | 设备停用/维修后，是否应保留已有预约并由管理员核查； | 对照BE-03、BE-05与PROD-03：不可用设备拒绝新预约，不静默取消旧预约，取消需用户核对确认；由真人判断此安排是否符合管理方式。 | 模拟意见认可，并整理出候选规则；已有停用保护用例可复跑。实际组员确认后才能计为人工审核，当前不代签。记录：[review-06.md](reports/review-06.md) |

## 4．高风险三查

**并发：** 多线程请求真实 PostgreSQL，检查重叠预约、同键确认/上传、重复消费及删除与预约竞争；判据是有效结果唯一、相邻时段允许、无孤立预约，5项通过，命令及原始输出见 [risk-concurrency.md](reports/risk-concurrency.md)。

**事务：** 注入 outbox、发布审计、预约审计、工单审计和删除审计失败；判据是业务、状态、版本与成功审计整体回滚，5项通过，见 [risk-transaction.md](reports/risk-transaction.md)。

**权限：** 用两实验室的五个实际演示账号访问真实API并核对SQL；判据是未登录401、普通成员管理请求403、跨实验室/所有者404、失败请求不增加业务记录，52项通过，见 [risk-authz.md](reports/risk-authz.md)。三项均为脚本检查，可按记录复跑；权限凭据只放私密临时文件。

## 5．门禁与演示

在准备好开发依赖、独立 PostgreSQL/pgvector 测试库、完整Git历史及运行日志后，执行以下命令；环境准备见 [reports/report-submission.md](reports/report-submission.md)：

```sh
DATABASE_URL=postgresql:///labmate_test make check
DATABASE_URL=postgresql:///labmate_test make test-browser
make check-security
```

CI配置见 [.github/workflows/module-check.yml](.github/workflows/module-check.yml)。[远端红项](https://github.com/kyliang822/LabMate/actions/runs/48135113954/job/147721392694)在 `69cec29` 的浏览器问答检查失败；修复后 `729ea0c` 的[同一工作流](https://github.com/kyliang822/LabMate/actions/runs/48138962360)三个任务全部成功，其中 `make check` 的133项Python测试和浏览器1项通过，安全命令退出0。

先红后绿的过程证据在[reports/gate-red-green.md](reports/gate-red-green.md)。

## 6．复盘

本轮交付中一次跨环境返工是首次问答的初始化竞争：本机正常时序能够通过，CI中恢复会话却清空刚生成的回答。原因是组件在异步初始化后才读取 `history.state`，把新建会话误当作旧会话恢复。修复将恢复目标在首个等待前捕获，并以 `initializing` 锁住发送和切换；代价是重新定位CI日志、构造延迟请求、修改组件和浏览器用例，再复跑本地与远端检查，而非单纯调整页面。今后初始化与用户操作并行的页面均需保留可控延迟反例；规约见 [qa-initialization-race/spec.md](openspec/changes/qa-initialization-race/spec.md)，红绿证据见 [review-05.md](reports/review-05.md)。
