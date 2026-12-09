# LabMate

LabMate是接入智能体的实验室设备服务系统，面向实验室使用者与管理员，解决设备资料分散、使用与故障咨询缺少指导、预约冲突及报修信息不完整的问题。使用者查询资料、获取指导、核对空闲时段并确认预约或报修；管理员维护本实验室的设备、资料、助手配置和工单。系统按角色、实验室及记录所有者校验权限。

## 功能与使用流程

| 模块 | 功能 |
| --- | --- |
| 登录与权限 | 账号密码登录，服务端校验访问Token；通过HttpOnly会话Cookie在原有效期内恢复登录。不同实验室隔离，普通使用者只能访问自己的预约、工单、会话和任务，管理员按授权管理本实验室业务。 |
| 设备管理 | 查看设备名称、型号、位置及可用/停用/维修中状态；管理员新增、编辑和逻辑删除，存在有效预约或未关闭工单时阻止删除，保留历史关联。 |
| 资料库 | 上传UTF-8 TXT、Markdown及可提取文本PDF，支持关联设备或作为实验室通用资料；后台解析、切片、嵌入及发布，列表显示状态，失败任务可重试，就绪资料可下载并绑定助手。 |
| 设备预约 | 查询时段空闲及按天占用；预约和取消先展示草稿，确认后提交；支持冲突拒绝、幂等和审计。到期显示已结束，设备异常时显示预约受影响。 |
| 报修与工单 | 核对故障现象、已做排查后确认提交；管理员按待处理→处理中→已解决→已关闭顺序处理，保留版本及历史。已解决、已关闭显示绿色。 |
| 故障联动 | 正式报修使原可用设备转维修中，全部未解决工单解决后自动恢复；管理员手工停用/维修不被自动覆盖。预约本人收到设备异常弹窗，已有预约不自动取消。 |
| 资料问答 | 从当前授权、已就绪资料检索依据，生成带出处的流式回答；支持会话历史、停止生成、设备指导与逐轮故障排查，无依据时提示不足，危险操作引导联系管理员。 |
| 智能体与技能 | 管理员配置多个智能体，分别绑定技能和资料，支持取消绑定；技能可从文件导入或手动填写。会话固定智能体，切换助手开启新会话。 |
| 工具与草稿助手 | 登记、发现及断开MCP工具，执行有轮次与次数上限的只读查询；自然语言整理预约或报修参数，真实用户核对确认后才通过业务入口写入。 |
| 审计与恢复 | 业务成功审计与业务变更同事务；私有调用记录展示结果和用量，异步任务支持失败重试、重复投递去重与恢复。 |

管理员先登记设备、上传资料，待资料就绪后在“助手与工具”中保存技能并配置智能体绑定。使用者登录后进入设备预约、资料问答、草稿助手或报修与工单。资料仅向当前实验室授权用户共享，任务与会话等个人记录另按所有者限制；前端入口隐藏不能代替服务端授权。

报修草稿不改变设备，确认提交才触发联动。预约异常提醒登录时检查、在线每30秒更新，离线用户下次登录可见；“我已知晓”仅关闭当前提醒，不代表取消预约或故障解决。工单恢复规则及接口详见[接口说明](docs/assistant-api.md)。

## 技术组成与目录

前端使用Vue 3与TypeScript，后端使用FastAPI，PostgreSQL/pgvector保存业务及检索数据，Redis/Celery处理资料任务。独立MCP服务与HTTP入口复用业务服务；模型及嵌入服务由后端配置，不向浏览器暴露密钥。

| 路径 | 内容 |
| --- | --- |
| `web/` | 前端源码、类型配置、生产构建和Nginx部署。 |
| `backend/app/` | 认证、接口、业务服务、授权检索、会话与审计。 |
| `ai_service/` | 提示词、技能契约、模型与MCP宿主调用逻辑。 |
| `mcp_server/` | MCP服务、工具定义及用户身份传播。 |
| `worker/` | 资料解析、嵌入和版本发布的消费者。 |
| `migrations/` | 顺序执行的数据库结构与数据迁移，不可随意删除旧文件。 |
| `scripts/`、`tests/` | 初始化、迁移、评测、扫描、恢复脚本及各层测试。 |
| `fixtures/` | 虚构设备、资料、技能和安全反例，供演示与测试。 |
| `openspec/`、`docs/` | 需求场景、开发规范、接口和运行手册。 |
| `report.md`、`reports/` | 项目报告、评审、三查、性能实验及原始证据。 |
| `compose.yaml`、`Makefile`、`.github/workflows/` | 容器编排、本地检查入口和CI配置。 |

## 启动与配置

容器运行需要Docker及Compose v2；本机开发与测试需要Python 3.12、Node.js 22/npm及独立PostgreSQL/pgvector测试库。模型问答需要兼容的聊天服务，资料向量化需要嵌入服务。扫描PDF的OCR暂不支持，上传单文件上限20 MiB。

首次配置：

```sh
cp .env.example .env
```

已有`.env`时直接编辑，不再覆盖。主要配置如下：

| 配置 | 用途 |
| --- | --- |
| `POSTGRES_USER`、`POSTGRES_DB`、`POSTGRES_PASSWORD` | Compose内数据库身份与库名；密码使用URL安全字符，保留既有数据库的原凭据。 |
| `DATABASE_URL` | 本机运行后端/脚本时的数据库连接；Compose服务使用内部postgres主机连接。 |
| `QA_MODEL_BASE_URL`、`QA_MODEL_MODEL`、`QA_MODEL_API_KEY` | 聊天模型根地址、模型名和密钥，通常配置兼容服务的`/v1`根路径。 |
| `EMBEDDING_BASE_URL`、`EMBEDDING_MODEL`、`EMBEDDING_API_KEY`、`EMBEDDING_DIMENSIONS` | 嵌入服务及向量维度；维度应与数据库设置一致。 |
| `LABMATE_MCP_SERVICE_KEY` | 独立随机生成、至少32字符的内部服务密钥，API与MCP保持一致。 |
| `MCP_BASE_URL` | 启用可信MCP写操作宿主时使用内部地址`http://mcp:8001/mcp`。 |
| `MCP_ALLOWED_HOSTS`、`MCP_ALLOWED_URLS` | 工具服务主机与完整地址白名单；默认内部地址见模板。 |

`.env`、密码、Token和私密账号JSON不能提交Git或展示在录屏中。MCP登记窗口填写密钥环境变量名称，不填写密钥值。

固定Compose项目名后启动：

```sh
docker compose -p labmate-v2 up -d --build
docker compose -p labmate-v2 ps -a
```

已有环境须沿用原项目名和`.env`。例如从LabMate-v2换到LabMate-git运行代码时，仍用`-p labmate-v2`，避免另建空数据卷并争用端口。Web为 http://localhost:8080 ，API为 http://localhost:8000 ，接口文档为 http://localhost:8000/docs 。migrate完成后退出0是正常状态，其余常驻服务应正常运行。

首次建立独立演示环境时初始化账号：

```sh
docker compose -p labmate-v2 exec -T api python -m scripts.bootstrap_lesson08 --output /tmp/labmate-demo-accounts.json
```

凭据保存在API容器的指定文件中，请私下读取并妥善保存。初始化会重设演示账号密码、撤销旧令牌，已有环境升级不应重复执行。演示账号包括A实验室管理员adminA、成员userA1/userA2及B实验室管理员adminB、成员userB1。

使用资料与技能可参考 [测试数据说明](fixtures/full-test-kit/01_功能与逐步测试.txt)和[配置操作手册](docs/runbooks/course-engineering.md)。演示内容均为虚构，不能据此操作真实设备。

## 升级、数据与排障

升级前备份数据库和上传文件；迁移由Compose的migrate服务执行，前端、API和MCP须使用配套代码。不要删除旧迁移、重新初始化账号或使用`down -v`清除数据卷。升级命令仍为上面的完整构建启动命令。

```sh
docker compose -p labmate-v2 logs --tail=80 migrate api worker
```

端口冲突时先检查 `docker compose ls` 和 `docker ps`，确认是否启动了另一套项目。资料处理失败在对应条目查看状态并重试；问答无依据时核对资料是否就绪、是否绑定到当前助手、是否匹配设备；工具失败核对连接、工具发现及白名单。

详细备份恢复见[恢复手册](docs/runbooks/t12-recovery.md)，其他运行说明见[部署手册](docs/runbooks/deployment.md)。旧手册中的项目名与账号初始化示例应按当前环境调整，不在日常环境重复初始化。

## 开发与验证

先安装依赖；若未创建独立测试库，运行`createdb labmate_test`。下面URL使用本机默认数据库身份，需要时改为自己的测试连接，不能指向日常业务库。

```sh
python -m pip install -r requirements-dev.txt
npm ci --prefix web
node web/node_modules/playwright/cli.js install chromium
make check-local
DATABASE_URL=postgresql:///labmate_test make check
DATABASE_URL=postgresql:///labmate_test make test-browser
make check-security
```

- `make check-local`：Ruff、单元测试、Vue类型/生产构建、会话策略断言。
- `make check`：上述检查及真实PostgreSQL/pgvector集成测试，缺库或失败会非零退出。
- `make test-browser`：真实浏览器连接API和独立数据库，使用受控模型验证交互与副作用；本机Chrome可设置`BROWSER_CHANNEL=chrome`。
- `make check-security`：依赖审计及Git历史、工作目录、前端构建、运行日志秘密扫描，需要完整Git克隆、构建产物、真实运行日志和网络。准备步骤见[验证指南](reports/report-submission.md)。
- `make eval-live EVAL_ARGS="--output reports/evidence/unused-live.json"`：隔离数据库下两轮真实模型评测，需配置`AI04_DATABASE_URL`及模型服务，输出使用未占用路径。
- `make release-check EVAL_ARGS="--output reports/evidence/unused-live.json"`：汇总代码、浏览器、安全和真实模型评测；真人交叉复核不能由脚本代替。

测试证据以对应提交、环境和运行范围为准。局部或替身测试不能证明全部真实模型场景通过；覆盖率百分比、性能阈值门禁及完整发布验收不能仅据页面可见或单次成功宣称完成。详细结果见[评审与证据索引](reports/README.md)、[性能记录](reports/bench.md)、[门禁记录](reports/gate-red-green.md)。

## 文档入口

- [项目报告](report.md)：六节项目说明、审核和复盘。
- [仓库规则](AGENTS.md)、[项目规约](openspec/project.md)：开发约束与验收场景。
- [业务接口](docs/assistant-api.md)、[智能体与工具接口](docs/engineering-api.md)：请求、授权与行为约定。
- [权限三查](reports/risk-authz.md)、[并发三查](reports/risk-concurrency.md)、[事务三查](reports/risk-transaction.md)：判据与复跑方式。
