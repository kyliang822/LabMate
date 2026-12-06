# LabMate 项目报告草稿
[项目仓库](https://github.com/kyliang822/LabMate)
视频地址与组员实际分工待核实后填写。

## 一句话介绍
LabMate 面向实验室设备使用者与管理员，集中管理设备资料，支持授权查询，并计划提供预约与报修闭环。

## AI 写了什么
本轮使用 Codex。规则和核查依据在 [AGENTS.md](AGENTS.md)，接口用例在 [apitest/cases](apitest/cases)，门禁入口在 [Makefile](Makefile)，启动说明在 [部署手册](docs/runbooks/deployment.md)，验证计划和结果在 [验收对照](reports/course-acceptance.md)。

## 审核记录
[首次复核](reports/review-01.md) 与 [第八课自审](docs/reviews/lesson08-self-review.md) 已归档。本轮补充 [依赖审计](reports/review-02.md) 与 [CI 日志覆盖检查](reports/review-03.md)。首次复核的独立环境信息仍待确认。

## 高风险三查
见 [并发](reports/risk-concurrency.md)、[事务](reports/risk-transaction.md) 与 [权限](reports/risk-authz.md)。各记录按实际环境和验证结果使用。

## 门禁与演示
局部检查使用 `make check-local`，依赖和密钥检查使用 `make check-security`。完整 `make check` 仍受真实数据库和未实现门禁阻塞。安全门禁 [先红后绿证据](reports/gate-red-green.md) 已归档。录屏走查为登录、上传获 202、轮询到 ready、用另一实验室账号请求原文获 404。

## 复盘
资料处理改为后台任务后，接口接收与解析执行分开。最终复盘待用同脚本、同参数的吞吐、P95 与失败率复测补齐。