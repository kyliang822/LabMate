# 审查修正自审（2026-12-07）

本机副本无 Git 元数据，不能绑定 SHA、推送或签署另一成员复核。用户确认暂时没有真实数据库和模型环境，保留待验证。此记录不是合并批准。

## 验证

- Python 3.14 临时 venv 安装 requirements-dev.txt 成功；与 CI Python 3.12 不同，CI 待复跑。
- Ruff 扫描 backend/worker/scripts/tests/ai_service/mcp_server：通过。
- 单元测试：62 通过。首次沙箱中告警测试禁止绑定端口，允许本机端口后通过。
- 集成测试：34 项均因缺少独立 DATABASE_URL 在 setup 报错，无业务断言执行。没有跳过或使用 SQLite 替代。
- Vue 类型检查及 Vite 生产构建通过。当前无 npm，使用 bundled Node 与 pnpm 安装依赖（未改 npm 锁）；pnpm 忽略 esbuild 安装脚本返回非零，随后直接运行 vue-tsc 和 vite 均通过。该安装不等于 npm ci 已通过。
- eval-live --check-config：模型与隔离库均为 false，退出 2，模型请求 0。新上下文/参数提取未做 AI-04 两轮实测。
- OpenSpec、README、本轮接口文档与本记录的本地链接检查通过；GitHub Actions 尚未运行，不能声称远端已绿。
- 真实浏览器闭环、迁移/恢复、规模性能、安全完整扫描、另一成员复核待验证。无 Git 历史不能完成安全扫描的要求。

## 七类逐项核查

| 对象 | 本轮保证、手段、失效条件与后续 |
| --- | --- |
| 接口入口 | 身份来自 Depends；模型提取及请求 extra=forbid，设备在模型请求前按 lab_id 查 SQL；模型不能选用户/设备/确认状态。模型伪造字段测试拒绝。真实跨实验室链路待库验证。 |
| 业务逻辑 | T02/T03/T05/T07/T08/T13；新增入口只调用 prepare，确认仍复用原 HTTP 用户点击入口。缺字段无草稿，模型故障 503。自然语言提取不可信，用户必须核对；缺真实模型评测不得验收。 |
| 数据库操作 | 0008 追加消息表与历史索引，原业务事务/排斥约束不变；消息保存与业务交易独立，正常消息保存后才发送 done。中断/错误尽力记录，库不可用会记脱敏警告。迁移与隔离断言待真实库。 |
| 公共函数 | 表单与自然语言共用 action_drafts、reservation_service、work_order_service；MCP 继续共用原服务，无新直接业务表写入。独立 MCP 自主循环未实现。 |
| 错误处理 | 模型规划一次、30 秒上限，限响应大小；没有业务写自动重试，草稿用幂等键。模型重试提取不同字段可能返回 409，页面应重新生成草稿。历史读取失败明确显示，端口/缺库不吞异常。 |
| 安全隐私 | 原文、模型输出、历史均不可信；历史 SQL 同实验室同所有者，下载重新授权；消息内容存业务库，不进日志。旧答案不做证据；模型参数不能生成确认。秘密仅环境配置。 |
| 性能 | 列表/历史 limit<=50，设备页最多100，模型输入和输出有界；历史仅取3条同设备已回答问题，索引支持时间排序。原混合检索扫描风险仍在，缺数据与实测不引入未经证明的索引方案。 |

## 七维及高风险核查

需求覆盖：修正固定失败门禁、设备范围、历史、可用时段与自然语言草稿；完整设备管理、自主 MCP、多步骤技能与浏览器 E2E 仍开放。
一致性：README/AGENTS/OpenSpec 更新；历史报告保留原时间与 SHA 语境。模型配置改变要求真实评测。
失败路径：缺字段、非法参数、伪造字段、未登录、模型不可用、SSE 中断及缺数据库保留失败。
查询性能：消息有历史索引，列表有界；关键词/向量全量评分风险待规模压测。
重复代码：业务规则沿用唯一服务；UI 只预览与确认。
漏洞风险：设备/身份不由模型选；历史数据不能变授权；真实模型攻击样例仍需复核。
并发/事务/一致性：业务事务沿用原实现，消息迁移独立；新增真实库测试覆盖历史所有者与出处快照，但本机未执行断言。

高风险代码：
- 自然语言草稿：想防未确认写入 → 提取严格 schema + 固定 device_id + 共用 prepare → 模型可提取错误事实，用户误确认仍会提交 → 展示可核对摘要、编辑重新生成凭证，真实模型评测与真人复核待补。
- 历史：想防串会话 → 查询与保存 SQL 限 lab/user，设备校验 → 依赖失效时不能保证保存 → 不将中断记成功，异常明确标记，补真实库测试。
- 检查：想防伪绿 → check 实跑原检查，release-check 顺序加安全和真实评测 → 缺历史/配置/数据库时失败 → 保留阻塞，不改测试或捏造证据。

## AI 文件状态

以下为本轮改动文件；可用仅指本地静态/构建/单元层可用，不表示功能验收：

| 文件 | 状态 |
| --- | --- |
| Makefile | 可用；完整入口待 npm/真实库复跑 |
| .github/workflows/module-check.yml | 待修改/待远端验证：action 运行时已更新，远端未跑 |
| backend/app/api/reservations.py | 可用；真实可用性与权限结果待数据库 |
| backend/app/qa_repository.py | 待验证：历史与设备 SQL、迁移未实跑 |
| backend/app/qa_api.py | 可用；消息落库、中断及上下文真实链路待验证 |
| backend/app/qa_provider.py | 可用；提示版本提升，AI-04 待验证 |
| backend/app/assistant_api.py | 可用；模型依赖与真实草稿事务待验证 |
| backend/app/main.py | 可用；路由加载测试通过 |
| ai_service/agent/assistant.py | 可用；严格提取契约测试通过，真实模型待验证 |
| ai_service/skills/equipment-troubleshooting.md | 可用；指导契约，未宣称完整排查实现 |
| migrations/0008_conversation_turns.sql | 待验证：空库/升级/恢复未实跑 |
| web/src/QuestionAnswer.vue | 可用；类型与构建通过，浏览器待验证 |
| web/src/AssistantDraft.vue | 可用；类型与构建通过，浏览器待验证 |
| web/src/Reservations.vue | 可用；类型与构建通过，浏览器待验证 |
| web/src/App.vue | 可用；类型与构建通过 |
| tests/unit/test_review_fixes.py | 可用；5 项通过 |
| tests/integration/test_qa_sse.py | 待验证：新增历史断言未运行真实库 |
| README.md | 可用；新旧状态区分 |
| AGENTS.md | 可用；检查入口状态更新 |
| openspec/project.md | 可用；当前状态更新 |
| openspec/changes/2026-12-07-review-fixes/spec.md | 可用；场景与遗留明确 |
| docs/assistant-api.md | 可用；接口增量说明 |
| docs/reviews/review-fixes.md | 可用；本机自审，非真人签字 |

无文件评为“风险无效”；所有待真实依赖的文件均不能标为验收完成。

## 后续本机真实库复测

2026-12-07 用户配置 PostgreSQL 后，补齐 PostgreSQL 17 的 pgvector 并在独立库完成真实集成测试。完整 make check 退出 0：62 项单元与 34 项集成共 96 项通过，前端类型/构建、Ruff 通过。此前缺库记录保留历史语境，当前数据库相关验证以[本机复测报告](../../reports/local-postgres-20261207.md)为准。真实模型、远端 CI、性能与真人复核仍待验证。
