# 安全门禁先红后绿

- 红：0508e88 的 [GitHub Actions](https://github.com/kyliang822/LabMate/actions/runs/42196840982) 在 make check-security 失败。第 8 课旧门禁 [摘要](evidence/security-20261106T080829Z-summary.json) 两个审计均为 1。此轮复跑旧 requirements-dev.txt 和 web 锁文件，Python 审计报告 28 条原始公告，npm 3 条中危节点，均退出 1。
- 修复：7da9598 升级 Python 依赖、Vue 类型检查依赖，并在 CI 增加真实 API 日志采集。
- 绿：在修复内容尚处于工作树时，用本机 API 的真实 HTTP 401 启动日志与生产前端产物运行 make check-security，退出 0。原始 [摘要](evidence/security-20261206T073344Z-summary.json)、[秘密扫描](evidence/security-20261206T073344Z-secrets.json)、[Python](evidence/security-20261206T073344Z-pip-audit-status.txt)、[npm](evidence/security-20261206T073344Z-npm-audit.json)。摘要 HEAD 为旧提交且 dirty 为 true，修复随后提交；新版远程 CI 和全量功能门禁的先红后绿仍待验证。

复跑时按部署手册启动演示环境，先构建前端并将真实日志放入 reports/runtime-logs，再执行 make check-security。


## 2026-12-08同一反例先红后绿

`test_unapproved_loopback_endpoint_rejected`在只有主机白名单时登记未批准本地端口返回201，反例失败；加入完整URL白名单后同一反例返回422，且清单无该登记。原始[红](evidence/course9-endpoint-red.txt)、[绿](evidence/course9-endpoint-green.txt)。这是本地同用例证据，没有提交号，不是GitHub Actions同提交证明。完整`make check-security`仍[阻塞](evidence/course9-security-gate.txt)。
