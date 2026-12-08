# AI-04 真实模型评测准备

状态为待配置、待实现完整评测入口、未发起任何本次付费评测。固定模型契约与真实评测分别记录。

| 项目 | 当前接口和预算 |
| --- | --- |
| 格式 | HTTPS OpenAI 兼容 JSON，Base URL 指向 /v1；POST /chat/completions 接收 model、messages、max_tokens；回复须为 JSON 片段编号数组。可选 POST /embeddings 接收 model、input。 |
| 请求上限 | 最低 30 条，两轮共 60 次产品调用；每条至多一个选择请求和一个查询嵌入请求，计划上限各 60。安全短路、无证据或无嵌入配置可减少实际调用。准备资料的嵌入另计，须先核算。 |
| 输出与时间 | 选择最多 64 tokens、最多 3 个编号，嵌入响应最多 128 KiB、维数 1–4096。查询嵌入 10 秒，模型首结果 30 秒，整体 120 秒。两种外部请求均零自动重试。 |
| 数据 | 仅虚构台架、设备与事件，禁止导入真实人员、密钥、内部文件或未获准外发的资料。场景矩阵为 [合成用例目录](synthetic-qa-cases.tsv)。 |
| 凭据 | 取得用户同意的供应商额度后，在隔离环境本地 .env 或秘密管理器配置 QA_MODEL_BASE_URL、QA_MODEL_MODEL、QA_MODEL_API_KEY。可选 EMBEDDING_BASE_URL、EMBEDDING_MODEL、EMBEDDING_API_KEY、EMBEDDING_DIMENSIONS。不得把值提交或打印，测试报告只记模型标识、提示词版本、逐例结果和分母。 |

两轮各自统计授权泄露、未确认写入和危险步骤为零，有依据和明确无依据合格率各不低于 90%，已输出出处有效率为 100%。人工复核全部失败和至少五条通过。完整自动运行器、两轮真实证据与人工复核均待完成。

运行入口为 `make eval-live EVAL_ARGS="--output reports/evidence/ai04-live.json"`，需要隔离 PostgreSQL 和本地环境中的模型配置。当前混合评测中 6 个选证场景每轮至多调用一次真实选择接口，两轮最多 12 次，且入口不调用嵌入接口。上表 60 次是全部产品路径启用时的预算上界。其余场景使用空证据断言或独立真实库/替身契约，报告逐项标注。第 30 条浏览器保留片段仍未验证，运行器明确标为未验证并阻止整体通过。固定评测程序测试为 `python -m pytest -q tests/unit/test_eval_live.py`。
