# 最终评审与高风险三查索引

本目录的正式记录按检查对象组织，正文仅描述各自实际执行并符合判据的本地技术检查。它们不是完整发布批准或真人签名。

| 文件 | 审核范围 |
| --- | --- |
| [review-01.md](review-01.md) | 业务确认、身份权限、并发和事务 |
| [review-02.md](review-02.md) | 智能体绑定、只读工具循环和出处校验 |
| [review-03.md](review-03.md) | 应用输入安全、错误脱敏和资源限制 |
| [review-04.md](review-04.md) | 实际工作台交互、受限性能实验与七类核查 |
| [review-05.md](review-05.md) | GitHub浏览器失败定位、问答初始化竞争与延迟回归 |
| [review-06.md](review-06.md) | 人工确认模拟：停用设备不静默取消既有预约；仅讨论示例，不计为实际真人审核 |
| [risk-concurrency.md](risk-concurrency.md) | 五项真实数据库并发专项 |
| [risk-transaction.md](risk-transaction.md) | 五项真实数据库故障回滚专项 |
| [risk-authz.md](risk-authz.md) | 五个实际演示账号的52项HTTP/SQL权限检查 |
| [bench.md](bench.md) | 性能测量、参数、范围及原始样本 |

原始日志和JSON位于reports/evidence/，保留执行环境、源码摘要及失败记录；正式正文不重复堆叠历次记录。部分AI检查使用模型替身，真实模型专项在相应记录中单独标明。时间与版本不改变原始证据的适用范围。

本次实际执行：完整本地检查133项Python测试通过；并发专项5项、事务专项5项通过；真实账号权限52项通过；浏览器业务回归结果见evidence/final-review-browser.txt。完整检查与专项用例重叠，不把数量相加当不同测试数。

新增scripts/verify_access_boundaries.py供实际账号权限复测。临时凭据不进入仓库，测试Token注销后清除副本；脚本源码及输出不得包含账号密码。

七类与七维核查见review-04。此次AI生成/修改的review、risk、索引、接续清单为可用的范围明确记录；权限探测脚本已通过静态检查和52项实际探测。openspec/changes/final-review-evidence/spec.md记录本次范围。不代签另一成员，不隐去独立验收义务。

根目录正式报告已恢复：[report.md](../report.md)，按课程要求组织六节。[提交与演示步骤](report-submission.md)列出复跑环境、三分钟录屏顺序及需真人补充的内容；[门禁记录](gate-red-green.md)已补充核实的远端CI与Active规则，原始[规则和任务快照](evidence/report-github-verification.json)保留检查范围。当前必需审核人数为0，自动门禁不等于真人复核；报告新增内容尚需经新PR检查与审核。
