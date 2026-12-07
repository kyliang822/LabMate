# T11 MCP 验收

内部地址 `http://mcp:8001/mcp`，官方 MCP Python SDK 1.30.0，Streamable HTTP JSON-RPC。Compose 不发布 8001。在本机 .env 生成独立 32 字符以上随机 `LABMATE_MCP_SERVICE_KEY`，仅服务和可信宿主持有。账号按现有登录获取 Bearer，可信宿主同时发送 `Authorization: Bearer …` 与 `X-LabMate-Service`。先 initialize，再 tools/list 和 tools/call。模型参数不得携带身份、角色、批准凭证或服务密钥。

六工具为 query_devices、query_availability、create_reservation、cancel_reservation、create_work_order、query_work_order_status。工具结果为结构化 status/code/request_id，可选 data。错误包括 denied/invalid_parameters、denied/not_found、dependency_error/tool_timeout。认证失败在传输层返回 401。查询与写入均使用真实业务约束。

可信宿主展示完整草稿。用户点击明确确认后，使用其 Bearer 向 `POST /api/v1/action-drafts/{id}/approve-mcp` 发送原有草稿的 confirmation_token。服务器返回带期限的独立 approval，宿主用 `X-LabMate-Approval` 传给指定 MCP 写调用。只向模型呈现工具名、draft_id 和 idempotency_key，不把两个凭证、账号令牌或服务密钥传入提示词。工具限时 10 秒，数据库语句 2.5 秒及锁等待 1.5 秒。没有自动写重试。外层超时后请先查询结果或用完全相同的幂等键核对，防止响应丢失后重复提交。

`python -m pytest -v tests/integration/test_mcp_t11.py` 使用官方客户端经真实 TCP/HTTP 到 Uvicorn，真实 PostgreSQL 测试锁、授权、草稿和幂等审计。用隔离环境执行 `docker compose up -d --build --wait mcp` 核对 Compose 服务。
