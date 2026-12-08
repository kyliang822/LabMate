# LabMate 课程验收对照
以[第 11 课最终说明](https://devops.hello1023.com/课件/第11课-课件-展示与复盘/index.html)为交付与评分依据。阶段任务保留作工程核查。CampusClaw 的班级、讲义、批改与数据库选型是示例，对应 LabMate 的实验室、设备资料、异步处理与 PostgreSQL/pgvector。

| 要求 | 来源和性质 | 现状、验证与缺口 |
| --- | --- | --- |
| 仓库、规范、OpenSpec、可启动骨架 | [第 7 课](https://devops.hello1023.com/课程任务清单-第7课.html)，阶段必做 | 已有 AGENTS、八份规范、变更文档与就绪探针。严格校验、归档标签、主干保护和独立换机记录待补查。 |
| 异步 202、后台任务、并发/事务/权限三查 | [第 8 课](https://devops.hello1023.com/课程任务清单-第8课.html)，阶段必做，三查计入最终报告 | 有入队、消费、重试和三份风险记录。旧提交 GitHub PostgreSQL 任务通过。本轮需独立数据库与 Redis/嵌入环境复跑端到端。 |
| SEC-01～07 基线、独立评审 | 第 8 课必做 | 固定路径已有报告和部分真实历史证据。review-01 缺独立环境信息，不能确认换机复核。 |
| 安全修复、持续回归、先红后绿 | [第 9 课](https://devops.hello1023.com/课程任务清单-第9课.html)，阶段必做 | 原依赖审计已复现。此分支升级依赖并让 CI 收集真实启动日志。完整安全反例、拒绝审计及复测记录仍待补。 |
| SEC-08 | 第 8 课选做准备，第 9 课阶段实验 | 已有素材。模型工具执行及可复核实验记录缺失。 |
| 全量门禁、构建和提交可追溯、换机启动 | [第 10 课](https://devops.hello1023.com/课程任务清单-第10课.html)，阶段必做 | CI 有局部检查、安全检查与独立 DB 任务。make check 仍明确失败。缺完整业务测试、镜像构建到提交的证据和换机验证。 |
| 指标、面板、真实告警 | 第 10 课阶段必做 | 有部分技能日志，缺面板和已触发通知证据。 |
| 移动端演示、三名用户、前后压测 | 第 10 课阶段必做 | 有提交计时脚本与历史资料，缺同口径的提交/查询/检索压测复测、三条真实反馈及手机完整复跑。 |
| 根目录报告、三份审核、三查、门禁、复盘 | 第 11 课最终交付 | 已有报告草稿及三查路径。审核记录、完整门禁绿证据和复盘数字仍需补齐。 |
| 三分钟内录屏、课堂派报告、五分钟汇报 | 第 11 课最终交付 | 待组员参与。报告与视频链接必须与实际上传一致。PPT 属可选形式。 |

README 主体和 OpenSpec 项目入口仍描述早期阶段，但提交 0508e88 已有密码登录、实验室授权检索、管理配置和资料查询子技能。现有检索以词面匹配为主，预约、报修、流式问答与完整 MCP 仍缺实现。以可运行代码、测试和具体证据判定完成程度，当前属于第 8 课异步闭环基础，已进入第 9 课部分处置。

原仓库分支实际名称为 work/lesson08-followup。远端 main 为 c1a456f，本地 main 为 9b9d580，两者均先于 0508e88。验收工作树从 0508e88 建立，原目录 8 个跟踪文件的修改与 4 个未跟踪文件保留。GitHub 公共 PR 查询没有返回相关 PR。唯一公开 [CI 运行](https://github.com/kyliang822/LabMate/actions/runs/42196840982) 的局部检查和 PostgreSQL 任务成功，安全步骤失败。原始日志 API 返回 403。依赖公告由本地独立重跑确认。原工作流缺真实运行日志采集步骤，扫描器会把缺少该目录标为部分覆盖。
## 本轮验证

| 执行 | 结果 |
| --- | --- |
| Python 3.12 新虚拟环境安装 requirements-dev.txt，随后 pip check | 安装成功，无依赖冲突 |
| npm ci --prefix web（旧锁文件），npm --prefix web install --save-dev --save-exact vue-tsc@3.4.0（新锁文件） | 均完成，新依赖树审计为 0 |
| make check-local PYTHON=./.venv/Scripts/python.exe | Ruff 通过，41 项测试通过，Vue 类型与 Vite 生产构建通过，TestClient 仍有弃用警告 |
| python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 18764 | 真实 HTTP 匿名任务请求 401，含 X-Request-ID |
| make check-security PYTHON=./.venv/Scripts/python.exe | 退出 0，旧 Git 历史、修复工作树、前端产物和 API 启动日志的扫描候选为 0，Python 与 npm 审计均退出 0。见 [先红后绿记录](gate-red-green.md) |
| make check（原依赖基线） | 局部检查通过，12 个集成用例因缺独立 DATABASE_URL 未执行断言，make 退出 2 |

Windows 测试使用新生成的 pytest --basetemp 路径解决共享临时目录的权限冲突。对照表所列模型流程、Compose、真实依赖、生产构建流水线、真人反馈和录屏待后续验证。课程第 7 课演练链接返回 502，第 9 课实验附件链接返回 404。任务清单和最终说明可读取。

七类复核覆盖了入口匿名 401、未改动的业务状态及事务、未引入公共业务规则、启动探测失败保留非零、安全扫描范围、短时有界启动重试。新依赖下的真实库副作用及查询性能无本轮结果。

## 最终验收与项目承诺的区别

[第 11 课评分原文](https://devops.hello1023.com/课件/第11课-课件-展示与复盘/index.html)按 10、20、25、25、20 分核查定位、AI 产物、审核、高风险三查、门禁与演示。复盘必写但不计分。报告、汇报、录屏均为最终交付件。[第 10 课清单](https://devops.hello1023.com/课程任务清单-第10课.html)另将构建、可观测性、压测改进、轻量端与真实反馈列为阶段要求，当前缺证据。课程示例中的解题、改分、讲解和跨班检索须按本组实际场景映射。预约、报修、SSE 问答、MCP 是 [LabMate 项目规约](../openspec/project.md) 的承诺，最终评分页没有把它们逐项列为通用评分项。保留项目规约与全量门禁对这些缺项的约束。CampusClaw 的领域流程、数据库技术选型和使用 PPT 是示例或可选形式。

| 核查对象 | 具体判据与方法 | 当前证据边界 |
| --- | --- | --- |
| 接口入口 | pytest 匿名保护入口应返回 401，严格模型拒绝身份字段。独立 HTTP 复测同一 ID 与版本的 200/404 | 单元及同一原文的真实 HTTP 断言已通过 |
| 业务逻辑 | 对照规约 T02/T10，提交须 202、终态须 ready；按演示指南核对有权账号字节一致 | 隔离 Compose 的真实工作流已通过 |
| 数据库 | pytest 在真实 pgvector 测试库验证并发唯一约束、回滚与重投 | 候选 SHA 已通过真实库并发、回滚和重投用例 |
| 公共函数 | Ruff，既有单元测试，审查 HTTP 探测函数保留 JSON 行为，仅成功下载保留字节 | 本轮局部检查通过 |
| 错误处理 | 权限/不存在状态断言，独立环境重投与外部依赖失败后应有明确终态 | 仅局部通过，真实依赖故障需复跑 |
| 安全隐私 | make check-security 扫历史、产物与日志，原文复测对相同路径区分身份，报告不保存原文和令牌 | 上一轮安全扫描通过，当前候选原文权限已实跑 |
| 性能 | 相同数据与负载对提交、查询、检索记录吞吐、P95 和错误率，并核对改进前后差异 | 现有脚本仅有串行提交，三个接口压测与观测证据缺失 |

独立启动、演示与真人记录见 [复跑指南](../docs/runbooks/final-verification.md)。

## 候选 6f128c8 实跑证据

- [Windows 全量门禁](evidence/acceptance-6f128c8-native-db.txt) 在 PostgreSQL 16.15、pgvector 0.8.6 上通过 53 项，含并发唯一约束、回滚、重复投递和权限断言。Ruff 与前端构建通过。Makefile 到达明确的剩余业务及 AI 门禁，make 退出 2。
- [隔离 Compose 启动与迁移](evidence/acceptance-6f128c8-compose.txt) 使用 Docker Linux 引擎、PostgreSQL 16.15、pgvector 0.8.7 和 Redis。重建 API 后临时凭据文件随容器消失，重新初始化虚构账号后通过。
- [候选原始 HTTP JSON](evidence/acceptance-6f128c8-http.json) 中 22 条全绿。使用真实嵌入服务。A 普通账号访问同一原文 200 且内容字节一致，B 普通账号、管理员均获 404。轮询确认任务 ready。
- [迁移修复前原始门禁](evidence/acceptance-2a8935d-native-db.txt) 记录 Windows 默认 GBK 解码失败。6f128c8 显式读入 UTF-8 后真实库测试通过。现有完整门禁仍保留。

自动验证结果由上述 SHA 产生。后续证据归档提交只包含报告与原始记录。

- [三查逐项原始输出](evidence/acceptance-6f128c8-three-risks.txt) 记录 4 个带名称的用例在 Compose 真实 pgvector 测试库全部通过，退出 0。

## 交付候选 543bb16

- [远程日志摘要](evidence/acceptance-543bb16-ci.txt) 记录 push 与 PR 两次工作流。现有 53 项用例均通过。完整 make check 在用例之后执行 Makefile 的未实现保护分支，配方 exit 1，由 make 返回 2。没有失败用例。历史曾缺测试库且 Windows 曾有 GBK 读取迁移失败，候选的 CI 和真实库复跑没有这两项故障。eval-live 是独立发布检查，当前命令及证据均缺，未调用真实模型。
- [当前候选完整 HTTP](evidence/acceptance-543bb16-http.json) 与 [真实库三查](evidence/acceptance-543bb16-three-risks.txt) 均复跑。远程 local 含完整安全检查，images 记录 API/Web 镜像 ID、实际检出 revision 与标签。PR 运行检出的是 GitHub 合成提交，push 运行检出候选本身。
- [负载基线原始样本](evidence/acceptance-6f128c8-bench-baseline.json) 使用 6f128c8 服务、06d854b 工具，20 请求/路径、并发 4、2 个起始就绪切片。查询/检索/提交为 52.2/45.4/35.7 请求每秒，成功 P95 为 84/102/146 毫秒，错误率均为零。39 字节上传只测接收。样本规模小，尚无可比优化后结果或饱和点。
- [就绪演练原始采样](evidence/acceptance-readiness-drill.jsonl) 和 [监测快照](evidence/acceptance-readiness-drill.html) 来自隔离栈，06d854b 时将随后在 543bb16 入库的监测脚本复制到发布器容器运行。短时停止并恢复 API，三次失败通知及首次恢复通知均实际写入。通知接收点为本地进程输出和 JSONL，尚缺三技能时序图与独立通知通道。就绪延迟 P95 与业务接口 P95 是两个指标。

## T11 MCP 接入
已实现独立内部 Compose 服务、Streamable HTTP 六工具、可信宿主批准及共享草稿事务。T11 只在真实 PostgreSQL 和官方 MCP 客户端通过后移除缺项保护。详见 [MCP 复跑用例](../apitest/cases/mcp-t11.md)。

T12 完整产品备份恢复、AI-04 两轮真实模型评测、第 10 课三技能观测面板、独立告警通道与同口径优化前后压测仍开放。[评测准备与预算](../docs/evaluations/qa-evaluation.md) 包含 30 条合成场景，尚无真实模型结果。

## T12 和 AI-04 更新
T12 在两套独立 Compose 项目中通过恢复演练，见 [命令与恢复步骤](../docs/runbooks/t12-recovery.md) 和 [清单、摘要、耗时与 17 项结果](evidence/acceptance-960b1b7-t12-recovery.json)。AI-04 已提供独立 eval-live，未配置报告阻塞，真实调用和完整验收仍待完成。第 10 课三技能面板、独立外部告警和同口径优化对照仍开放。

## AI-04 覆盖和工程证据更新
- [逐例矩阵与配置](../docs/evaluations/ai04-coverage.md) 明确两轮最多 12 个实际模型请求和现存场景缺口。隔离库已建好。第 30 条使用实际浏览器与受控 SSE 通过。
- 实际停止和恢复隔离 API 后，本地独立 HTTP 接收器各收到一条告警并返回 204。见 [采样](evidence/ai04-service-drill.jsonl) 和 [接收器](evidence/ai04-receiver.jsonl)。外部接收平台待配置。
- 面板增加三项技能的覆盖状态，只有资料查询子技能具备现有运行记录。其余技能实际面板及同口径优化前后压测缺有效结果。
- T12 可沿用 960b1b7 证据。对比其后的代码与本次变更，迁移、业务事务、上传存储、Redis/outbox/worker 及 Compose 未变。问答选证返回用量、评测器、浏览器夹具与可观测性改动不参与恢复步骤。

## AI-04 最终证据

候选 `aac436f` 在 DeepSeek 上两轮均为 30/30。B 在项目聊天确认抽查 01、07、08、09、22 五条均通过，两轮无失败样例。见 [原始评测证据](evidence/ai04-live-aac436f-20261208-195004.json) 和 [独立复核记录](review-ai04-aac436f.md)。此前段落保留各阶段历史状态。第 10 课三技能面板完整实测、外部告警接收和同口径优化对照仍待验证。
