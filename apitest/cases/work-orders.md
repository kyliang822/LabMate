# 报修与工单接口验收
独立 PostgreSQL 跑 `python -m pytest -v tests/integration/test_work_orders.py tests/integration/test_reservation_api.py`。

- T05。选择设备，填写故障现象和已做排查。准备草稿显示三项预览，工单列表仍为空。确认后产生一条待处理工单，其历史只有一条提交记录。缺凭证、错误凭证、过期、篡改及跨身份无写入。相同幂等键复用原结果。
- T06。管理员依次接单、填写处理过程与解决结果、关闭并留下说明。穷举其余状态边，非法转换 409 且版本与历史一致。同版本双管理员并发仅一成功，另一 409。审计写入失败时保留原业务状态和版本；确认失败时草稿可重新确认。
- 同实验室其他普通使用者及跨实验室身份看不到工单。同实验室所有者能查看本人和处理记录，普通使用者改状态返回 403。授权义务由后端执行。

接口沿用共享 `POST /api/v1/action-drafts/{id}/confirm`。在 `POST /api/v1/work-orders` 准备草稿，`GET /api/v1/work-orders` 查可见列表，`GET /api/v1/work-orders/{id}` 查详情与历史，`PATCH /api/v1/work-orders/{id}/status` 提交当前版本与下一状态。每个写请求携带 Idempotency-Key。草稿凭证不进日志或持久化前端存储。
