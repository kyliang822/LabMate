# 授权流式问答验收

先运行 `python -m pytest -q tests/unit/test_qa_contract.py`，再以独立 PostgreSQL/pgvector 运行 `python -m pytest -q tests/integration/test_qa_sse.py`。固定替身只覆盖问答契约。

| 场景 | 断言 |
| --- | --- |
| T07 | start → delta → citations → done。当前授权原文与答案片段一致；同一原文 URL 对另一实验室返回 404。设备限定只召回本设备及通用资料。 |
| T08 | 待处理或撤回证据不进入回答，无出处时明确提示。模型拒绝、故障及首结果和总时限各有终态。 |
| T09 | 用户提示覆盖短路；导入资料中的明显覆盖指令不送模型；模型伪造引用、工具令牌或自由文本不能出流。 |
| T13 | 危险信号提示停止并联系管理员。ASGI 2.4 客户端断开终止模型协程、关闭生成器，不发 done。界面保留已收到文本并显示未完成。 |

`POST /api/v1/conversations` 使用 Bearer 和 Idempotency-Key 创建会话。向 `POST /api/v1/conversations/{id}/messages` 提交 `question` 与可选 `device_id`。模型输出仅用于选择当前授权原文，服务器按片段发送。当前会话独立回答每个问题，前端保留本轮可见内容。出处附 chunk_id、版本和原文定位，由浏览器发送当前 Bearer 下载。模型未配置时，只有需要模型的有资料请求提示服务不可用，预约与报修不依赖模型。

可选环境变量为 QA_MODEL_BASE_URL（HTTPS /v1）、QA_MODEL_MODEL、QA_MODEL_API_KEY。启用后，本轮问题与已授权的少量候选片段会发送到配置的提供商。只在明确允许外发的评测资料上执行真实模型验证。Embedding 配置可用时，合并关键词与同一模型同维向量，向量候选余弦距离上限 0.35。Embedding 不可用时使用关键词路径。AI-04 真实模型评测仍需单独完成。
