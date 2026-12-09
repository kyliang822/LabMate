# 问答与草稿接口增量

所有接口使用 Bearer 用户身份；客户端不能指定 lab_id、user_id 或 role。错误体包含 code、message、request_id。

## 预约生命周期与故障提醒

工单设备联动（迁移0017）：确认报修后，原本可用的设备在同一事务内转为maintenance/available=false，并记录repair_managed托管标志、设备版本及审计。最后一个未解决工单转resolved后，若设备仍由报修托管则自动恢复available；多工单只解决一张时不能恢复。管理员显式编辑状态会清除托管标志，原先或随后手工停用/维修的设备不被工单自动恢复；未解决工单存在时管理员改可用返回409/device_has_unresolved_work_orders。解决、设备恢复及成功审计任一步失败全部回滚。旧未解决报修关联的当前可用设备在升级时转维修，手工停用数据保留。

工单resolved/closed使用绿色状态标记。资料库仅在各条资料显示状态并定期刷新，不再显示底部处理进度区；本人失败任务可在条目内重试，重试失败保留同一幂等键，资料原文权限不变。升级需备份后执行 `docker compose up -d --build`，应用0017后同步更新API、MCP和web。

`GET /api/v1/reservations` 保留原始 `status=active/cancelled`，新增服务端派生的 `display_status`：cancelled（已取消）优先；结束时间不晚于服务端当前时间为ended（已结束）；其余有效预约若设备停用或有pending/in_progress正式工单为affected（设备异常，预约受影响），否则active。GET不写预约表，已结束/受影响不意味着取消，也不释放未来已占用时段。

`GET /api/v1/reservations/alerts` 要求登录，响应no-store；最多100条本实验室、本人、未结束且受影响预约。管理员也只收到自己的提醒；不返回报修内容、报修人或工单历史。工作台登录即查询、之后每30秒查询，失败显示更新失败；确认只在当前页面会话内记为已知晓，重新登录或刷新仍检查。离线用户下次登录收到提醒，不提供邮件或系统推送。若超过100条受影响预约，优先返回开始时间较晚的100条，完整管理列表仍按原上限查询。

报修草稿不影响预约；真实用户确认后，未解决正式工单使新预约、已有预约草稿确认及空闲查询按不可用处理；工单resolved/closed后解除该故障影响，手工停用设备需管理员另行恢复。HTTP/MCP复用相同服务。故障发生前已成功的幂等操作重放仍返回原结果，不重复创建预约；客户端读取最新记录获得当前展示状态。

升级：先备份，按现有Compose流程执行 `docker compose up -d --build`，migrate应用0016故障查询部分索引，再启动API/MCP；前端与后端须同步部署。预约历史无批量状态改写，通知不修改原预约或幂等记录。

- `GET /api/v1/devices/{id}/availability?start_at=...&end_at=...`：有时区、有序半开区间，返回查询时可用性；跨实验室设备 404，非法时间 422。查询不保证提交成功。
- `GET /api/v1/conversations?limit=20`：仅当前用户当前实验室，最多 50 条，时间倒序。
- `POST /api/v1/conversations`：携带 Idempotency-Key，返回 conversation_id。
- `POST /api/v1/conversations/{id}/messages`：`{question, device_id?}`；设备为空仅通用资料，显式设备只召回该设备及通用资料；start/delta/citations/done/error SSE 事件。最近三条同设备成功问题用于有界上下文；资料仍从当前授权版本检索。
- `GET /api/v1/conversations/{id}/messages?limit=20`：仅同实验室同所有者，最多 50 条倒序历史，包含 question、answer、device_id、citations、status。状态包括 answered、insufficient_evidence、safety_redirect、unsafe_input、error、interrupted。历史出处是快照，打开原文重新授权。历史不可用不伪装为已保存。
- `GET /api/v1/assistant/skills`：返回版本化技能契约。
- `POST /api/v1/assistant/drafts`：携带 Idempotency-Key，正文 `{operation: "reservation"|"repair", device_id, text}`。一次受限模型参数提取，缺字段返回 status=needs_information；成功返回 status=draft 与草稿。额外身份/确认字段拒绝；模型故障 503，参数非法 422，设备越权 404。相同键提取负载不同返回 409，不重复写业务记录。

模型只提取参数，不能创建预约或工单。浏览器展示草稿并由用户点击后调用既有 `POST /api/v1/action-drafts/{id}/confirm`。报修编辑通过原 `POST /work-orders` 重新生成草稿，禁止拿旧凭证确认新摘要。自然语言时间按 Asia/Shanghai 解析，返回 ISO8601，预览明确显示北京时间。会话草稿使用共享 HTTP 业务服务；不宣称自主 MCP 循环已实现。

## 设备与工具链增量

- `GET /api/v1/auth/me`：仅返回当前用户 id、lab_id、role。
- `GET /api/v1/devices` 增加 model、location、state、version，兼容原 available；旧设备未补资料时字段为空，版本0。
- `GET /api/v1/devices/{id}`：设备详情及 future_reservations（尚未结束的有效预约数量）。
- `POST /api/v1/devices`：管理员新增，正文 name/model/location/state（available、disabled、maintenance），需要幂等键。
- `PUT /api/v1/devices/{id}`：管理员更新，增加 version；旧版本409、同键异参409、跨实验室404。设备行锁与预约提交共用；停用不取消已有预约，界面提示预约数。
- `GET /api/v1/devices/{id}/schedule?start_at=...&end_at=...`：有序带时区区间，最多31天、500条；只返回 start_at/end_at，无其他用户身份。
- `POST /api/v1/assistant/drafts/{id}/confirm`：可信宿主确认入口，正文 confirmation_token，加 Idempotency-Key。MCP 未配置时调用原业务确认服务。配置时由服务端校验预览凭证、生成域分离批准，通过 Bearer 用户身份+服务凭据调用与草稿类型匹配的 MCP 工具。批准和服务密钥不进入模型或返回浏览器。工具假称成功却无同事务幂等结果时503。超时后可复用原键查询/重放结果，不能更换键冒充新操作。

配置 MCP 后预约草稿先调用 query_availability；工具发现结果必须与版本化 schema 一致。配置错误、发现不匹配、超时及不可信错误返回503；已知业务拒绝保留403/404/409/422。不会静默切换执行路径。

技能配置为 `ai_service/skills/contracts.json`，受 Git 版本管理；允许名称、版本、必要字段、停止条件、输出说明、片段上限与固定追问文案。固定宿主策略拒绝扩展工具权限。排查一次输出一个证据切片，最近20条历史用于避免重复；最近3条问题用于上下文。新回答仍须重新检索当前授权证据。问答输出为有依据的摘录与追问，不声称已支持任意自由生成的完整维修建议。

空库与升级须依次应用至0011。新增设备sidecar不破坏旧设备种子；词面双字索引是精确子串评分的前置候选筛选，英语长词仍完整匹配，中文双字保持原召回；向量查询保持授权范围内精确计算。
