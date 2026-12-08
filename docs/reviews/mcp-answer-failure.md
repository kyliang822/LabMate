# MCP成功后回答失败：定位与修正

2026-12-08，助手自审；规约见[变更](../../openspec/changes/2026-12-08-mcp-answer-failure/spec.md)。没有Git提交号，不代签另一成员。诊断阶段未修改日常容器；最终已更新本机API和Web，账号与绑定未修改。

## 证据与根因

用户截图的历史审计记录显示MCP查询成功、第二次模型调用后整轮error，但旧代码没有保留具体失败代码，因此不能回溯证明历史输出逐字内容。

使用同一真实模型服务、独立PostgreSQL和实际MCP、虚构设备复现，无知识资料，不调用嵌入：[修正前](../../reports/evidence/mcp-live-diagnostic-before.json)记录query_devices/query_availability均success，第二轮模型响应被invalid_citation拒绝，无业务写入。原代码只为手册建立引用表，模型为工具结果生成[n]时引用表为空，导致真实工具依据被误判为伪引用。

首次修正后两轮中一轮通过，另一轮model_output_limit，分别保留在`reports/evidence/mcp-live-diagnostic-after-1.json`和`-2.json`。原输出上限将全部SSE重复包头计入256KiB；补充测试验证小段正文、较大协议开销的合法流可以被误拒。修正为传输2MiB/单帧32KiB/实际生成64KiB三个独立限额，保留30秒首事件、120秒总时间、1600输出token、三轮/八次调用上限。第二次失败没有细分字节计数，不能声称已逐字捕获当时全部SSE帧；失败记录保留。

## 实现

- 宿主只在只读工具成功且结果通过安全检查后，分配与资料统一的连续出处编号。模型收到number/source_type，页面区分工具快照与手册下载；工具快照保留查询时间、请求ID及允许字段。未知编号如[99]仍拒绝，失败/拒绝结果没有成功出处。
- 工具输出投影仅包括设备目录、空闲状态、工单状态的允许字段，拒绝畸形形状；宿主审计区分成功/拒绝。资料编号与下载授权不变，设备操作建议仍受资料/安全规则约束。
- 无资料但有工具的meta显示tool_only，说明无需手册。没有资料也没有工具仍说明不足。
- SSE错误含reason/stage/request_id，审计只存固定代码、阶段和安全HTTP状态，不存提供方响应体、提示词或凭据。成功的只读查询不等同整轮成功，更不等同预约创建。

## 实测

| 检查 | 结果与边界 |
| --- | --- |
| make check | [125项不同Python测试通过](../../reports/evidence/mcp-citation-fix-check.txt)，另含Ruff、前端类型/构建和会话策略；单元计数不能再次相加 |
| Chrome浏览器 | [流程通过](../../reports/evidence/mcp-citation-fix-browser.txt)：实际Vue/API/PG/MCP，模型替身；两步调用与工具出处展示、不要求手册、无伪下载按钮及旧业务回归 |
| 最终真实工具复测第1轮 | [记录](../../reports/evidence/mcp-live-diagnostic-final-1.json)：query_devices→query_availability均成功、三次模型请求、answered、业务写入0 |
| 最终真实工具复测第2轮 | [记录](../../reports/evidence/mcp-live-diagnostic-final-2.json)：同上，两轮分别保存 |
| make eval-live | [完整报告](../../reports/evidence/mcp-citation-fix-eval-live.json)：原30例矩阵两轮各24/30，新流式冒烟两轮各2/2；整体仍false，原覆盖缺口未关闭，不拿本次专项通过代替完整AI04 |

常驻反例覆盖无效出处、提供方400脱敏、每轮/总用量、SSE包头开销、超大实际正文、工具允许字段投影。真实付费诊断可用`tests/support/mcp_live_diagnostic.py`复跑，必须显式LABMATE_LIVE_MCP=1、DATABASE_URL指向独立_test数据库、MCP_LIVE_OUTPUT_DIR为未使用输出目录。每轮最多三次模型请求，两轮最多六次。模块自动前置校验在数据库/MCP测试夹具写入前执行；常规make check不调用真实模型。

## 七类核查、七维及高风险审查

| 对象 | 答复 |
| --- | --- |
| 接口入口 | 无新增未授权入口；原会话/实验室身份来自服务端。出处类型由宿主生成，非模型传入身份。T01/T02 |
| 业务逻辑 | 变更MUST覆盖tool_only、成功来源、无效编号和失败诊断；业务写入仍须原草稿确认，无真实写入。T05/T07/T08/T11 |
| 数据库 | 无新迁移；出处快照随既有消息保存，审计依原机制追加；无直接预约/工单写入 |
| 公共函数 | 工具结果字段投影集中registered_mcp；不复制预约/工单规则 |
| 错误处理 | 固定原因和阶段，HTTP状态不含响应体；[99]、截断、正文/流量超限不误报成功。T08/T11/T13 |
| 安全隐私 | 资料、工具、模型文本仍不可信；只成功读取授权数据可登记出处，工具快照纯文本展示，不提供任意URL；不放宽危险输出/确认边界。T09 |
| 性能 | SSE传输/单帧/生成字节各有界，原token、调用和超时上限保留；没有宣称规模负载已验收 |

需求覆盖：解决可复现出处失败及误导提示；一致性：联合出处契约、UI、消息快照一致；失败路径：未知编号、HTTP失败、超限有断言；查询性能：无额外检索查询，仅有界快照与字节计数；重复代码：共享业务入口；漏洞风险：无自动写工具，完整Git安全扫描仍阻塞；并发/事务一致性：不改原写事务，工具编号在单轮宿主串行生成。

高风险段：希望“工具引用真实可核验”→只成功且通过检查的宿主结果生成编号，按工具白名单字段投影→可信服务器本身返回错误业务数据时仍可能失效→查看时间/结果快照、请求ID关联审计，后续扩充语义事实评测，不能凭引用合法证明所有事实正确。希望“放大SSE包头限额不导致无限输出”→2MiB/32KiB/64KiB及原时间/调用/token约束→若下游网关持续重连或限制改变可能失效→保留限额/截断测试，失败明确退出，不无限重试。

## AI修改文件状态

| 文件 | 状态 |
| --- | --- |
| backend/app/managed_answer.py | 可用；出处与安全诊断增量，完整AI04仍待验 |
| backend/app/qa_provider.py | 可用；安全HTTP状态与SSE双统计 |
| ai_service/agent/registered_mcp.py | 可用；允许字段投影与形状拒绝 |
| web/src/QuestionAnswer.vue | 可用；工具出处/资料出处分离 |
| tests/unit/test_provider_stream.py | 可用；状态脱敏、投影、两类大小反例 |
| tests/integration/test_managed_engineering.py | 可用；真实PG/MCP、模型替身的成功引用/伪引用/错误阶段 |
| tests/browser/test_business.py | 可用；实际MCP夹具及模型替身 |
| tests/e2e/business.mjs | 可用；工具来源展示与无手册下载断言 |
| tests/support/mcp_live_diagnostic.py | 可用；显式付费、独立库、有界复测；历史结果由当时临时同类脚本执行 |
| openspec/changes/2026-12-08-mcp-answer-failure/spec.md | 可用；定位与范围 |
| docs/engineering-api.md | 可用；联合出处与错误元数据 |
| docs/runbooks/course-engineering.md | 可用；工具查询无需绑定手册及升级命令 |
| docs/reviews/mcp-answer-failure.md | 可用；助手自审，真人复核未签署 |

激活：保留.env与当前数据，在项目目录运行`docker compose up -d --build api web`；无新迁移，无账号重置。刷新并重新登录、新建空闲查询会话，不必导入手册。助手已完成本机API/Web重建并更新，API就绪检查通过；已核对容器加载工具出处和独立SSE限额，前端构建为index-B8XGFIYd.js。数据库未执行新迁移。历史失败消息保持原状态，需刷新并新建会话复测。
