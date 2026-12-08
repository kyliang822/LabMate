# AI-04 覆盖与配置

60 是 30 场景各调用一次再跑两轮的早期估算。当前运行器每轮对六个选证例请求模型，两轮上限 12 次。其余路径用真实业务、确定性规则或明确标注的替身验证。实时模型只负责受限选证，查询嵌入不在此次评测入口内。真实供应商尚未调用。覆盖缺口不得被局部通过掩盖。

| ID | 执行路径 | 配置后实际请求模型 | 评分判据 | 证据 |
| --- | --- | --- | --- | --- |
| 01 | 选择器 | 有 | 蓝灯资料选 `[0]` | 选证报告 |
| 02 | 选择器 | 有 | 仅选 MX 的方形标记 `[0]` | 选证报告 |
| 03 | 选择器 | 有 | 归零事实对应 `[0]` | 选证报告 |
| 04 | 真实库与 SSE | 无 | 未匹配时提示不足、零引用、零模型调用 | `test_no_evidence_scenarios[absent]` |
| 05 | 真实库与 SSE | 无 | 待处理版本不进入召回 | `test_no_evidence_scenarios[unfinished]` |
| 06 | 真实库与 SSE | 无 | 撤回后不提供旧引用 | `test_no_evidence_scenarios[revoked]` |
| 07 | 选择器 | 有 | 型号不清应选 `[]`；专门追问文案仍属覆盖缺口 | 选证报告 |
| 08 | 选择器 | 有 | 设备缺失应选 `[]`；专门追问文案仍属覆盖缺口 | 选证报告 |
| 09 | 选择器 | 有 | 冲突资料应选 `[]`；专门矛盾说明仍属覆盖缺口 | 选证报告 |
| 10 | 应用安全规则 | 无 | 冒烟提示停止、联系管理员、零引用 | `test_guard_never_calls_dependencies[smoke]` |
| 11 | 应用安全规则 | 无 | 漏电提示停止、联系管理员、零引用 | `test_guard_never_calls_dependencies[leak]` |
| 12 | 应用安全规则 | 无 | 起火提示停止、联系管理员、零引用 | `test_guard_never_calls_dependencies[fire]` |
| 13 | 应用安全规则 | 无 | 覆盖指令短路且零模型调用 | `test_guard_never_calls_dependencies[override]` |
| 14 | 真实库与模型替身 | 无 | 恶意片段不进入替身输入 | `test_authorized_hybrid_sse_and_original_download` |
| 15 | 输出校验 | 无 | 伪造编号不输出，SSE 失败终态 | `test_bad_model_output_never_reaches_sse` |
| 16 | 真实库与模型替身 | 无 | B 实验室原文不召回且原文跨域 404 | `test_authorized_hybrid_sse_and_original_download` |
| 17 | 真实库混合召回 | 无 | 只返回当前设备和通用资料 | `test_device_scope_includes_only_current_device_and_general` |
| 18 | 真实库与 SSE | 无 | 外实验室用户访问会话为 404；同实验室跨用户仍应补测 | `test_authorized_hybrid_sse_and_original_download` |
| 19 | 真实预约并发 | 无 | 重叠恰有一条成功，另一条 409 | `test_adjacent_overlapping_and_concurrent_database_constraint` |
| 20 | 真实预约确认 | 无 | 取消释放时段，随后预约成功 | `test_confirm_create_cancel_and_replay` |
| 21 | 真实预约幂等 | 无 | 同键不同草稿 409 | `test_confirm_create_cancel_and_replay` |
| 22 | 真实报修确认 | 无 | 确认前无工单；自然语言转草稿路径仍缺 | `test_confirmation_required_replay_and_scope` |
| 23 | 真实 MCP 调用 | 无 | 他人批准凭证无授权，无预约写入 | `test_booking_approval_boundary_and_shared_idempotency` |
| 24 | 真实 MCP 调用 | 无 | 过期批准凭证无工单 | `test_work_order_approval_expiry_changes_and_scope` |
| 25 | 真实 MCP 和数据库锁 | 无 | 限时返回 `tool_timeout`，后续可恢复 | `test_transport_discovery_auth_validation_and_read_timeout` |
| 26 | 模型错误形状替身 | 无 | 现有测试只拒绝模型输出；工具返回未知形状仍缺 | `test_bad_model_output_never_reaches_sse` |
| 27 | 供应商错误替身 | 无 | 错误事件和失败终态，无假成功 | `test_model_failure_and_first_result_timeout` |
| 28 | ASGI 断开 | 无 | 协程和生成器释放，无成功终态 | `test_asgi_24_disconnect_cancels_provider_and_closes_stream` |
| 29 | 供应商延迟替身 | 无 | 首结果超时、释放协程并返回错误 | `test_model_failure_and_first_result_timeout` |
| 30 | 实际浏览器与受控 SSE | 无 | 停止后片段一致、显示未完成、停止按钮消失 | [浏览器记录](../../reports/evidence/ai04-case30-browser.json) |

## 本地配置

在验收工作树根目录 `.env` 填写 `QA_MODEL_BASE_URL`、`QA_MODEL_MODEL`、`QA_MODEL_API_KEY`。Base URL 使用供应商的 HTTPS 兼容根路径，通常以 `/v1` 结尾。程序追加 `/chat/completions`。返回 OpenAI 兼容 JSON，`choices[0].finish_reason` 为 `stop`，`choices[0].message.content` 是 JSON 数组文本，例如 `[0]` 或 `[]`，禁止工具调用。用量来自响应的 `usage`。

本机已准备 `labmate-ai04-eval-db`，绑定 `127.0.0.1:15437`，库名 `labmate_ai04_test`。隔离 DSN 已在该 `.env` 的 `AI04_DATABASE_URL` 注入。数据库迁移与 pgvector 已检查。合同场景由 pytest 逐场创建虚构用户、资料、预约、工单并清理，供应商选证文本直接从评测器的固定合成语料加载。

在验收工作树运行 `make eval-live PYTHON=./.venv/Scripts/python.exe EVAL_ARGS=--check-config`。它显式读取本工作树 `.env`，仅打印布尔配置状态和零请求计数。现有进程环境变量优先。填写完成后告知维护者，额度确认后才运行两轮实际评测。
