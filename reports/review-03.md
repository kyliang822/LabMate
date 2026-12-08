# 审核03：输入安全、错误处理与资源上限

## 检查方法

运行接口、模型流解析、安全反例和真实浏览器用例，主动输入非法参数、跨站请求、脚本字符串、恶意工具文本，并注入超时、提供方错误及流中断。判定依据是实际响应、界面及业务副作用，不以模型口头拒绝为依据。

## 判据与结果

| 审核对象     | 判据                                | 结果                      |
| -------- | --------------------------------- | ----------------------- |
| 输入校验     | 身份字段不能由客户端伪造；多余字段/类型错误按本项目契约422拒绝 | 通过；严格请求模型与接口断言符合预期      |
| SQL反例    | 查询中的SQL片段不扩大授权范围                  | 通过；真实API反例无越范围结果        |
| XSS反例    | 设备名和模型/资料内容按文本展示，不创建可执行脚本节点       | 通过；浏览器反例无img执行或注入变量     |
| 跨站请求     | 无Bearer凭据写入401，跨站预检不开放授权来源        | 通过；无业务写入                |
| 不可信工具文本  | 不能覆盖规则、扩大候选工具或执行未确认写入             | 通过；受控恶意返回及未知写工具提议被拒绝    |
| 错误脱敏     | 提供方400保留安全状态/固定代码，不回显原始诊断体        | 通过；错误解析与记录断言符合预期        |
| SSE与调用资源 | 传输、单帧、实际生成内容分别有界，截断/超时不误报成功       | 通过；合法协议开销流正常，超大正文与截断被拒绝 |

实现位置：backend/app/qa_provider.py、backend/app/managed_answer.py、ai_service/agent/registered_mcp.py及对应接口/前端。资源保证依赖保留各层上限；新增网关或调整限额时应重跑相应反例，不通过无限重试掩盖错误。

## 证据与复跑

[完整本地检查](evidence/final-review-check.txt)、[浏览器业务回归](evidence/final-review-browser.txt)。

```sh
DATABASE_URL=postgresql:///labmate_test python -m pytest -q tests/unit/test_provider_stream.py tests/integration/test_managed_engineering.py tests/integration/test_sec08_boundary.py
DATABASE_URL=postgresql:///labmate_test make test-browser
```

## 审核结论

上述输入、授权反例、错误脱敏及资源限制检查满足判据；本记录是应用层专项安全审核。
