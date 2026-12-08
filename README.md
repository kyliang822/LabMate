# LabMate

管理交互修正（0015）：新增已上传资料目录、设备逻辑删除确认、复选框绑定、独立智能体编辑及问答诊断，见[说明与验证](docs/reviews/management-usability.md)。需前后端一并重建并执行迁移；不重置账号或现有绑定。

基于知识库与 MCP 工具的实验室设备预约和故障报修助手。选题中的完整智能体尚未验收，以下按实际代码描述状态。

## 使用工作台

使用实验室账号登录后，首页显示设备目录。刷新浏览器可在原有效期内恢复登录和当前功能。新增、编辑在弹窗中完成；资料上传受理后显示处理进度，管理员可在资料列表确认删除。管理员可先登记设备，再到资料库上传对应手册。资料就绪后，在“助手与工具”中配置所需工具、保存技能，并将技能与资料绑定到助手。日常使用时，从导航进入设备预约、资料问答或报修与工单；需要从一段描述整理预约或报修时，在草稿助手中直接描述需求，模型识别预约或报修后再核对确认。问答页顶部可切换当前助手，切换时开启新会话，原会话保留在会话列表中。

## 已有代码

- Vue 3 / TypeScript 页面：登录、资料上传与任务跟踪、预约草稿确认/取消、工单状态处理、问答出处下载。
- 设备管理：管理员维护名称、型号、位置及可用/停用/维修中状态，版本冲突检测、幂等与事务审计；停用时提示尚存预约，不自动取消。按天查看占用时段，不暴露他人身份。资料上传可关联设备。
- FastAPI / PostgreSQL：服务端实验室及所有者隔离、预约排斥约束、草稿确认、事务幂等及业务审计。
- Redis / Celery：资料解析、切分、嵌入、版本原子发布、失败重试和恢复。
- 问答：关键词与向量混合检索、受限选证模型、SSE、危险请求转管理员。问答和草稿助手从描述识别设备；设备不明确时提示补充信息，通用问题仅检索实验室通用资料。会话与消息持久化，有界历史按实验室及所有者授权；最近同设备问题作为不可信上下文，旧回答不能充当新证据。
- 自然语言预约/报修信息整理：一次模型提取参数，严格校验后生成草稿；用户核对并确认后才执行。报修摘要可编辑，修改后须更新草稿。
- 独立 MCP Streamable HTTP 服务：六项工具、服务凭据与用户身份分离、受信任批准及共享业务服务。

运行时技能契约位于 `ai_service/agent/assistant.py`。指导/排查依赖当前授权资料摘录；故障排查每轮展示一个新的证据切片并等待反馈，可将描述带入报修整理。启用 MCP 配置时，自然语言预约先查询空闲，用户确认后由可信宿主通过独立 MCP 写工具提交并核对事务结果。工具链固定且有界，不执行任意自主循环。词面候选已加入双字索引并验证结果等价；向量规模优化、AI-04 两轮真实评测、真实依赖恢复和真人交叉复核仍待完成。前端源码位于 `web/src/`，使用 Vue 3 / TypeScript；构建与部署配置位于 `web/`。

## 启动与迁移

需 Python 3.12、Node.js 22、Docker Compose，以及真实模型/嵌入配置。复制 `.env.example` 为本机 `.env`，填入自己的秘密；不要提交 `.env`。

```sh
docker compose up -d --build
```

Web 入口为 http://localhost:8080 。账号初始化、演示数据、备份与恢复见 [部署手册](docs/runbooks/deployment.md) 和 [复跑指南](docs/runbooks/final-verification.md)。启动前备份数据库与上传卷；迁移由 migrate 服务显式执行。本轮新增 `0009_device_management.sql`、`0010_turn_skill.sql`、`0011_lexical_candidates.sql`（包含 `0008` 消息历史后的增量），不要修改或删除旧迁移。消息历史保存在数据库，不写入运行日志；原文下载始终重新授权。

## 检查

```sh
python -m pip install -r requirements-dev.txt
npm ci --prefix web
make check-local
DATABASE_URL=postgresql://.../labmate_test make check
```

- `make check-local`：Ruff、单元测试、Vue 类型检查及生产构建。
- `make check`：上述检查加真实 PostgreSQL/pgvector 集成测试。没有独立测试库会失败，不跳过数据库，也不再在通过后固定报错。
- `make test-browser`：真实浏览器连接实际 API/独立数据库验证移动端业务与 SSE 中断；先运行 `node web/node_modules/playwright/cli.js install chromium`，本机已有 Chrome 可设置 `BROWSER_CHANNEL=chrome`。
- `make check-security`：Git 历史、构建产物和运行日志秘密扫描及依赖审计；缺证据保留阻塞。
- `make eval-live EVAL_ARGS="--output reports/evidence/unused-live.json"`：真实模型两轮评测，需要隔离评测库与模型配置。现有评测仍有未覆盖项，不能以替身或局部通过代替 AI-04 验收。
- `make release-check EVAL_ARGS="--output reports/evidence/unused-live.json"`：代码、浏览器、安全与真实评测检查；另一成员复核仍是发布必要条件，自动检查通过不等于整个选题完成。

历史报告保留其原提交与环境边界，不作为当前工作目录的通过证据。本轮记录见 [审查修正自审](docs/reviews/review-fixes.md)。当前副本没有 `.git` 元数据，不能核实远端状态或执行推送。

规约入口：[AGENTS.md](AGENTS.md)、[OpenSpec](openspec/project.md)。本轮接口增量见 [问答与草稿接口](docs/assistant-api.md)。

## 本机复测更新（2026-12-07）

PostgreSQL 17.12 + pgvector 0.8.7 的独立测试库已运行完整 make check，退出 0，96 项不同测试通过（62 单元、34 集成）。见[环境、命令与证据](reports/local-postgres-20261207.md)。该结果不代替远端 CI、真实模型评测或真人复核。

## 产品链路更新

本轮新增设备管理、按天占用、版本化技能配置、逐轮排查、报修描述接续、可信 MCP 确认与结果核验、词面索引及浏览器闭环测试。配置与验证见[产品完善记录](docs/reviews/product-completion.md)、[接口说明](docs/assistant-api.md)。独立 MCP 接入时在 API 服务配置 `MCP_BASE_URL=http://mcp:8001/mcp` 和同一 `LABMATE_MCP_SERVICE_KEY`；密钥仅由服务端保存。没有配置时使用原受保护 HTTP 业务入口；显式配置后故障不会静默回退。


## 第5/6/8/9课工程补充（2026-12-08）

新增可配置智能体与技能导入/绑定、会话固定智能体、每轮路由与六条上下文、真实模型流式生成、MCP登记/发现/断开及有界只读工具循环、统一私有审计。旧会话兼容；预约/取消/报修仍需用户核对草稿确认。新增迁移0012～0014，前后端须一起更新。详见[配置与逐步测试](docs/runbooks/course-engineering.md)、[接口](docs/engineering-api.md)、[自审及当前证据](docs/reviews/course-engineering.md)。本节补充前文固定技能链的现状描述，新配置会话可以执行有界读工具循环。

当前本地`make check`通过：116项不同Python测试、Vue类型/构建与会话策略；实际Chrome流程1项通过。独立Redis/真实worker验证了异步提交、停机恢复和重复投递，嵌入为测试替身。Python/npm当前依赖审计未报告公告；完整安全门禁因缺Git历史而阻塞。真实模型原矩阵两轮各24/30，新流式冒烟两轮各2/2，整体仍未通过AI04。真人复核、新表备份恢复和真实SEC08全链路仍待完成。尚未升级现有演示容器，不可写成课程全验收或已发布。
