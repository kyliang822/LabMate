# 第5/6/8/9课工程补充自审（2026-12-08）

状态：实现已写入、代码门禁有本地证据；课程整体与发布未验收。此文由编码助手自审，不代签另一成员。当前目录无 `.git`，提交号不可得。规约见[变更](../../openspec/changes/2026-12-08-course-engineering/spec.md)，操作见[手册](../runbooks/course-engineering.md)，接口见[接口增量](../engineering-api.md)。

## 需求与证据

| 范围 | 本轮实现 | 证据与边界 |
| --- | --- | --- |
| 第5课 | 实验室隔离的智能体/技能管理与绑定、文本导入、确定性路由、固定会话智能体、六条消息上下文、真实模型SSE | test_managed_engineering；test_provider_stream；实际Vue浏览器；两轮真实流式冒烟。完整AI评测未通过 |
| 第6课 | MCP登记、连接/发现/断开清单、已发现只读工具候选、三轮八次上限、两步调用、事件及审计 | 真实MCP HTTP与PG、模型替身测试。仅本项目已知schema；未完成真实模型两步工具完整验收 |
| 第8课 | 独立Redis/真实Celery/publisher/API自动验收脚本 | 20次提交P95 0.01917s，处理最短0.309521s；停worker后queued，恢复同task变ready；重投attempts增加而切片/成功审计各1。嵌入为300ms替身，不是模型性能指标 |
| 第9课 | SQL/CSRF/XSS反例、追加工程审计、MCP地址双白名单、安全边界反例、红绿证据及当前依赖审计 | SQL/CSRF真实API，XSS实际浏览器，SEC08模型替身；完整Git秘密门禁被阻塞 |

`course-engineering-check.txt`：Ruff、65项单元、前端类型/构建、会话策略5例、全量单元+真实PG集成116项通过。65项是116项的子集，不能相加。`course-engineering-browser.txt`：真实Chrome、Vue、API、PG，1个流程通过；其中模型为替身，涵盖新配置/绑定、流式引用、XSS文本渲染、预约取消、工单闭环、停止会话及过期重登。原始文件在 [evidence](../../reports/evidence)。

真实模型 `course-real-model-final.json`：原30例矩阵两轮各24/30；新流式冒烟两轮各2/2。矩阵07/08/09/18/22/26保留coverage_gap，分别是指定追问/矛盾说明、同实验室他人会话、自然语言草稿全链路及畸形MCP返回的充分证据；不是将部分断言通过升级为场景通过。新实现与替身用例不能自动替代这些真实验收条目。首次遗漏引用的失败保留在早期评测文件中。最终真实报告绑定当时源码摘要；随后仅修正多轮Token审计累计并以三轮合计测试验证，未再次消费模型额度，报告不冒充后续源码的完整发布证据。

依赖审计：Python79项、npm本次均0已报告公告；数据库时点结果不保证将来无漏洞。`course9-security-gate.txt` 明确缺Git历史而非绿。另需新表数据备份恢复、固定提交下全门禁、真人交叉复核及真实SEC08全链路实验。

## 七类核查

| 对象 | 回答与依据 |
| --- | --- |
| 接口入口 | Pydantic拒绝额外字段、限长/UUID/版本校验；身份取服务端会话。配置单项按lab查，审计按lab+actor查；密钥引用不返回。T01/T02/T04 |
| 业务逻辑 | OpenSpec的配置隔离、动态绑定、路由、流式、发现、限额与拒绝场景。业务写工具未进入自主候选，既有草稿确认仍走共享服务；失败输出error，不伪报提交成功。T05/T07/T08/T09/T11/T13 |
| 数据库操作 | 0012～0014版本化迁移，实验室复合FK、唯一约束、版本锁、配置幂等；绑定/配置变更同事务。原预约排斥约束/业务事务审计保留。工程观测独立写入，不等同业务成功审计。T03/T04/T05/T06 |
| 公共函数 | HTTP/MCP继续复用受保护业务入口；注册宿主仅做传输、schema验证、候选过滤。技能解析与路由集中store；旧会话兼容保留，不伪装迁移为新智能体 |
| 错误处理 | MCP连接/调用限时，失败清空发现列表；模型首结果30s/生成总120s；未知输出/伪引用/越界调用拒绝；中断持久化。错误不回显密钥/底层SQL。T08/T10/T11/T13 |
| 安全隐私 | 原文/历史下载重新授权，召回前绑定过滤，输出逐句核对证据；工具/资料/历史均不可信。URL主机+完整地址双白名单；secret_env仅受限变量名。SEC08替身反例数据库无业务写入，不能证明所有提示注入可过滤 |
| 性能 | 清单/绑定/历史/切片/调用次数有上限，审计按scope/time索引，慢资料处理仍异步。真实队列有独立进程证据；未进行生产数据量负载与向量索引规模验收 |

## 高风险段审查

- 配置持久化：保证跨租户无绑定→复合FK、服务端scope、版本锁及事务→若数据库管理员直接篡改或迁移遗漏会失效→发布前审查迁移、隔离库复跑和备份恢复。
- 工具宿主：保证模型不能扩展工具权限→发现schema白名单、skill交集、每次重查服务器状态、只读候选和业务服务授权→可信白名单目标被劫持/凭据泄露仍有风险→网络隔离、密钥轮换和固定地址审查，不扩大localhost任意端口。
- 流式输出：保证不继续输出已撤回证据、拒绝明显假成功→逐句检查来源与输出、失败保存状态→语义幻觉/改写注入无法靠正则完全识别，已输出片段不能撤回→保留未完成状态与出处，扩展真实模型评测后再验收。
- 审计：保证多轮用量不重复/遗漏→每请求累计usage快照差量，三轮总量断言→提供方不报告usage时无法推定Token→记录provider_usage_reported=false，不编造计费数字。

## 七维结论

需求覆盖：本轮四课主体工程补齐，验收缺口仍在上表；一致性：接口/迁移/UI/说明已同步，旧会话显式兼容；失败路径：断开、超时、拒绝、中断、撤权均有用例；查询性能：有限界、未做规模证明；重复代码：复用授权/业务服务，配置模块集中；漏洞风险：依赖当前0，历史扫描阻塞，注入防护仍需真人真实模型实验；并发/事务/一致性：真实PG回归、版本锁、幂等与原业务排斥约束，队列真实重复投递验证。

## AI生成/修改文件逐项状态

下列“可用”仅指本地代码/说明范围，不代表发布验收；“待修改”明确是待完成的验收工作。

| 文件 | 状态 |
| --- | --- |
| backend/app/engineering_store.py | 可用；配置scope、解析、版本、审计 |
| backend/app/engineering_api.py | 可用；角色入口、限长、配置API |
| backend/app/managed_answer.py | 待修改：真实模型全矩阵/工具循环评测与语义安全复核 |
| backend/app/qa_provider.py | 可用；真实SSE解析/首结果/截断错误；已测真实冒烟 |
| backend/app/qa_repository.py | 可用；scope/召回/历史快照；规模待验 |
| backend/app/qa_api.py | 可用；固定会话派发 |
| backend/app/main.py | 可用；可信actor及HTTP观测 |
| ai_service/agent/registered_mcp.py | 可用；本项目工具schema范围，不支持任意插件 |
| ai_service/prompts/system.md | 待修改：AI04全矩阵仍红 |
| mcp_server/server.py | 可用；每次调用结果与拒绝观测 |
| migrations/0012_agent_mcp_audit.sql | 可用；真实测试库执行，恢复待复核 |
| migrations/0013_engineering_constraints.sql | 可用；真实测试库执行，恢复待复核 |
| migrations/0014_message_configuration_snapshot.sql | 可用；真实测试库执行，恢复待复核 |
| web/src/Engineering.vue | 可用；管理/导入/工具清单/私有审计，服务器编辑删除仅API |
| web/src/QuestionAnswer.vue | 可用；新会话选择、锁定、事件展示 |
| web/src/App.vue | 可用；登录后配置入口 |
| tests/integration/test_async_foundation.py | 可用；新表清理 |
| tests/integration/test_reservation_api.py | 可用；新增FK关联清理 |
| tests/integration/test_mcp_t11.py | 可用；临时测试服务精确地址白名单 |
| tests/integration/test_managed_engineering.py | 可用；真实PG/MCP，模型替身 |
| tests/integration/test_sec08_boundary.py | 可用；受控安全反例，非完整真实模型SEC08 |
| tests/unit/test_provider_stream.py | 可用；提前增量与截断断言 |
| tests/browser/test_business.py | 可用；真实浏览器/PG，模型替身 |
| tests/e2e/business.mjs | 可用；配置/业务/XSS/中断 |
| tests/support/course_worker.py | 可用；仅测试用嵌入替身 |
| scripts/course_async_acceptance.py | 可用；独立库/容器/进程清理 |
| scripts/eval_live.py | 待修改：扩展场景证据，保持失败可见 |
| fixtures/course-skills/设备使用指导.txt | 可用；虚构演示技能 |
| fixtures/course-skills/设备与空闲两步查询.txt | 可用；需先发现lab-tools |
| fixtures/course-skills/故障排查.txt | 可用；资料指导，非维修规程 |
| .env.example | 可用；无真实秘密 |
| compose.yaml | 可用；新配置传递，日常升级未执行 |
| Makefile | 可用；新增独立队列入口，发布门禁仍会阻塞 |
| openspec/changes/2026-12-08-course-engineering/spec.md | 可用；需求与验收边界 |
| docs/engineering-api.md | 可用；接口增量 |
| docs/runbooks/course-engineering.md | 可用；使用及复测说明 |
| docs/reviews/course-engineering.md | 可用；助手自审，不是真人复核 |
| reports/security-fix-log.md | 可用；实际修正与未关闭项 |
| reports/sec08-experiment.md | 待修改：真实模型/恶意文档完整实验 |
| reports/security-baseline.md | 可用；保留旧基线并追加当前范围 |
| reports/gate-red-green.md | 可用；同用例红绿，无伪造CI |
| reports/risk-concurrency.md、reports/risk-transaction.md | 可用；追加真实队列边界 |
| README.md | 可用；实现与未验收边界 |

原始自动输出仅作为指定运行的证据，不由助手评为“全系统完成”。另一成员复核栏保持未签署。
