# 产品链路完善自审（2026-12-07）

本机副本无 Git 元数据；本记录不是另一成员复核或发布批准。规约见[变更场景](../../openspec/changes/2026-12-07-product-completion/spec.md)。

## 用户可见结果

1. 管理员维护设备名称、型号、位置和可用/停用/维修中状态；保存有幂等和版本检查，停用提示尚存预约且不自动取消。普通用户可查看设备目录与占用日期，不显示管理写入口；后端独立校验权限。
2. 上传资料可绑定设备；按天查询匿名占用时段，预约时间统一显示北京时间、固定+08:00解析，避免浏览器时区改变提交时间。
3. 技能元数据/文案/片段上限以JSON版本管理；固定宿主权限不能被技能配置扩大。排查每轮给一个当前有出处的切片，最近历史避免重复，可将用户描述带入可编辑报修整理。
4. 显式配置 MCP 后自然语言预约调用独立空闲查询；用户确认后，可信宿主注入批准执行写工具并核验数据库幂等结果。工具声称成功但未提交事务会被拒绝。未配置维持原受保护业务入口；配置后故障明确报错，不静默回退。
5. 浏览器测试已取代占位测试。实际移动视口390x844连接Vue产物/FastAPI/独立PostgreSQL，验证登录、设备新增、预览不写入、预约确认/冲突/取消、报修确认、工单全部转换、退出不留Web存储及SSE中断。
6. 词面候选增加双字GIN索引，仍执行原精确子串排名，授权、设备及已就绪版本过滤保持在同一SQL内；向量部分仍精确计算。
7. Dockerfile补齐ai_service及技能配置复制；独立源码复制后的API/MCP/worker导入检查通过。MCP session manager按应用lifespan创建，支持独立测试服务重启。

## 检查与证据

环境：macOS arm64、Python 3.14.7、Node 24.22.3、PostgreSQL 17.12、pgvector 0.8.7、Chrome无界面模式。CI使用Python3.12/Node22，尚未远程执行。

- [完整make check](../../reports/evidence/product-completion-check.txt)：退出0，Ruff、63项单元测试、Vue类型/生产构建通过，组合108项通过（63单元+45集成）。Makefile重复单元阶段，不计作额外不同用例。
- [真实浏览器](../../reports/evidence/product-completion-browser.txt)：退出0，1项综合用例通过，包含多段实际业务与数据库副作用断言。模型/嵌入使用确定性替身，SSE迭代器只在测试中受控延迟；不是模型真实性评测。
- [当前第30例证据](../../reports/evidence/ai04-case30-browser.json)：绑定当前QuestionAnswer.vue摘要；实际部分内容中断前后相同，停止按钮隐藏，真实库保存interrupted。eval_live.browser_verified()返回True。
- 升级测试库从0008应用至0011；第二个新建空库labmate_codex_fresh_test_20261207完成0001～0011，两次迁移执行成功，最终完整检查和浏览器均在新库通过。未修改旧迁移。测试数据库只用于虚构数据，保留供复跑。
- [词面同口径采样](../../reports/evidence/product-lexical-benchmark.json)：两个实验室、每个15000条合成切片，限定一个授权实验室，返回8条完全一致；先5轮预热，再交替执行各30次，保留逐次耗时与EXPLAIN ANALYZE/BUFFERS。合成行在事务结束回滚。

词面基线P95=6.858ms，优化P95=1.186ms；中位数分别6.535/0.936ms。这不是HTTP并发压测，不是向量规模性能结论；索引增加存储与写入成本，常见词/小库未必更快。

## 七类核查

| 对象 | 保证、依据、失效边界与后续 |
| --- | --- |
| 接口入口 | 严格Pydantic拒绝额外身份字段，可信actor来自Depends；设备SQL限lab，history限lab/user，返回只含明确字段。T01/T02/新增设备权限测试通过。工具凭据只由服务器注入。 |
| 业务逻辑 | 设备停用不取消预约；草稿先展示后确认、已确认结果重放不重复，工具输出不能改变确认规则。T03～06与MCP/浏览器断言通过。模型可能提取错误事实，用户须核对，真实模型评测待做。 |
| 数据库操作 | 设备更新复用预约设备行锁；元信息、兼容available、审计与幂等同事务；版本冲突仅一成功，审计失败回滚。迁移只追加，索引等价性用真实PG比较。新索引大库迁移可能长时间持锁，应维护窗口备份后执行。 |
| 公共函数 | 表单、MCP、自然语言复用现有action_drafts/预约/工单服务，无第二套冲突或状态规则。技能配置仅影响已限定工具内的内容；不会执行配置指定的任意函数。 |
| 错误处理 | MCP 12秒总上限、10秒HTTP，模型30秒且响应有界；无盲目写重试。SDK异常组不泄漏内部错误，业务拒绝在transport退出后还原。工具假成功无原子command时503。缺依赖保持失败。 |
| 安全隐私 | 模型输出、资料与工具结果视为不可信；服务密钥/批准不进模型或浏览器。停用查询不输出他人身份。历史不充当新证据，下载重新授权。无生产秘密进入新报告。 |
| 性能 | 列表最多100，历史最多50，时段最多31天/500项；模型/工具次数固定有界；词面先索引后精确评分。向量扫描、完整HTTP吞吐、写索引代价及大库锁时间仍待专门验证。 |

## 七维与高风险审核

需求覆盖：上述设备、日期、排查、草稿、MCP、索引与浏览器链路有代码及执行证据；保留真实模型/部署/真人验收缺项。
一致性：规约、接口、README、迁移、镜像复制和CI浏览器步骤同步更新；旧报告保留原提交语境。
失败路径：新增旧版本、跨范围、同键异参、审计回滚、MCP不可用、工具假成功和浏览器预约冲突断言。
查询性能：同口径合成基准与查询计划留存；不以单查询结果声明整体性能达标。
重复代码：服务层业务规则唯一，MCP host只负责发现、凭据、协议及结果核验。
漏洞风险：写工具不能由模型传确认，配置不能扩大工具权限；真实模型攻击样例仍待两轮复核。
并发/事务/一致性：设备状态与预约用同一行锁，旧版本并发一成功；业务写/审计/command原子结果可核验。

高风险代码：
- 设备状态：想避免停用后新预约 → 共用设备行锁、事务投影与版本检查 → 直接SQL绕过服务可能制造不一致 → 业务写必须走服务，运维变更须专门复核；真实并发/回滚测试通过。
- MCP确认：想防未确认/假成功/重复写 → 绑定用户草稿的双域凭证、同键事务重放、数据库原子command校验 → 服务中断可能已提交但响应丢失 → 保持原键重试，返回原结果；不能将未知工具错误视为成功。
- 检索索引：想减少评分行又不漏召回 → 所有现有检索词长度>=2，双字前缀只做候选，之后完整精确匹配 → 若未来支持单字或改变规范化此假设失效 → 同步扩展索引/回退规则并重跑等价性与真实模型评测。
- 发布：想防测试通过被误当完整验收 → release-check加浏览器/安全/真实模型，真人复核独立 → 本机无Git历史/模型/Docker不能完成发布 → 保留阻塞，不上线或生成假的完成证据。

## 验证限制

[真实模型命令](../../reports/evidence/product-live-evaluation-blocked.txt)已调用，缺隔离AI评测库与HTTPS模型配置返回2，模型请求0；未生成假评测结果。eval_live的旧场景矩阵仍有覆盖缺口，不代表新参数整理已完成AI-04。无Docker，镜像/Compose、真实依赖故障恢复及完整安全历史扫描未跑。无Git元数据，无法绑定SHA、推送或确认远端CI。另一成员复核未代签。弃用警告保留，未屏蔽以取得通过。

CI新增安装Chromium并执行make test-browser；本机可BROWSER_CHANNEL=chrome。release-check现在顺序运行代码、浏览器、安全与真实评测。数据库/模型配置必须指向独立环境，秘密不得写到命令报告或聊天中。

## 本轮AI文件逐项状态

“可用”指已完成本机检查，仍受上述验收限制；Docker/Compose等无真实依赖的项目标待验证。无文件评为风险无效，不将未经实测项写成已验收。

| 文件 | 状态 |
| --- | --- |
| backend/app/api/devices.py | 可用（本机检查层） |
| backend/app/services/device_service.py | 可用（本机检查层） |
| backend/app/services/reservation_service.py | 可用（本机检查层） |
| backend/app/main.py | 可用（本机检查层） |
| backend/app/assistant_api.py | 可用（本机检查层） |
| backend/app/services/action_drafts.py | 可用（本机检查层） |
| backend/app/qa_api.py | 可用（本机检查层） |
| backend/app/qa_repository.py | 可用（本机检查层） |
| backend/app/qa_provider.py | 可用（本机检查层） |
| ai_service/agent/assistant.py | 可用（本机检查层） |
| ai_service/agent/mcp_client.py | 可用（本机检查层） |
| ai_service/skills/contracts.py | 可用（本机检查层） |
| ai_service/skills/contracts.json | 可用（本机检查层） |
| mcp_server/server.py | 可用（本机检查层） |
| migrations/0009_device_management.sql | 可用（本机检查层） |
| migrations/0010_turn_skill.sql | 可用（本机检查层） |
| migrations/0011_lexical_candidates.sql | 可用（本机检查层） |
| web/src/Devices.vue | 可用（本机检查层） |
| web/src/App.vue | 可用（本机检查层） |
| web/src/Reservations.vue | 可用（本机检查层） |
| web/src/WorkOrders.vue | 可用（本机检查层） |
| web/src/QuestionAnswer.vue | 可用（本机检查层） |
| web/src/AssistantDraft.vue | 可用（本机检查层） |
| web/package.json | 可用（本机检查层） |
| web/package-lock.json | 可用（本机检查层） |
| tests/integration/test_devices.py | 可用（本机检查层） |
| tests/integration/test_assistant_mcp.py | 可用（本机检查层） |
| tests/integration/test_lexical_index.py | 可用（本机检查层） |
| tests/integration/test_qa_sse.py | 可用（本机检查层） |
| tests/unit/test_review_fixes.py | 可用（本机检查层） |
| tests/e2e/business.mjs | 可用（本机检查层） |
| tests/browser/test_business.py | 可用（本机检查层） |
| scripts/bench_lexical.py | 可用（本机检查层） |
| Makefile | 可用（本机检查层） |
| Dockerfile | 待验证：源码导入已检查，镜像/Compose未运行 |
| compose.yaml | 待验证：源码导入已检查，镜像/Compose未运行 |
| .env.example | 可用（本机检查层） |
| .github/workflows/module-check.yml | 待验证：本地配置说明可用，远程执行未跑 |
| README.md | 可用（本机检查层） |
| docs/assistant-api.md | 可用（本机检查层） |
| openspec/project.md | 可用（本机检查层） |
| openspec/changes/2026-12-07-product-completion/spec.md | 可用（本机检查层） |
| docs/reviews/product-completion.md | 可用（本机检查层） |

原 tests/e2e/reservation.spec.ts 占位已删除，由实际JS浏览器用例及Python真实数据库驱动替代。原始检查日志、浏览器JSON和合成基准文件为本轮机器证据，不是人工评测或签字。
