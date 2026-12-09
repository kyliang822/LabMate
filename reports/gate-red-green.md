# 安全门禁先红后绿

## 当前结论

历史失败与修正后的远端结果已核实：`69cec2939584b72f4e7e527550db67e9b67ff9c9`的[postgres任务](https://github.com/kyliang822/LabMate/actions/runs/48135113954/job/147721392694)中浏览器检查失败；`729ea0cb6c5d448d0e32fcf32639980202a67a34`的[修复运行](https://github.com/kyliang822/LabMate/actions/runs/48138962360)中local、postgres、images三个任务全部success。postgres日志显示make check的133项Python测试通过、make test-browser的1项通过；local日志显示make check-security的pip_audit_exit、npm_audit_exit和exit_code均为0。源码修正与本地同例红绿见[review-05.md](review-05.md)。本次只读取GitHub结果，没有重新执行这些测试。

`main`现指向合并提交`3f1919af2cdce2e4c7fdf62cb0f392ea1be732aa`。[main-protection](https://github.com/kyliang822/LabMate/rules/29048718)已Active，明确匹配refs/heads/main、要求PR、三个GitHub Actions检查及分支更新，禁止删除和非快进更新，无绕过者。必需审核人数为0，不能称为平台强制另一成员批准。经GitHub连接器读取的[规则与任务快照](evidence/report-github-verification.json)保存具体字段。

规则建立晚于PR #1合并：本记录证明“CI曾失败、修正后成功、现在已设主干必需检查”，不证明过去的PR被当前规则阻止合并。CI成功绑定PR head 729ea0c，不冒充合并提交或后续报告变更也已单独检查。下文是各阶段原始记录，其中“远端待验证”的描述已由上述新结果补充；保留它们用于说明当时的证据边界。

## 历史安全检查记录

- 红：0508e88 的 [GitHub Actions](https://github.com/kyliang822/LabMate/actions/runs/42196840982) 在 make check-security 失败。第 8 课旧门禁 [摘要](evidence/security-20261106T080829Z-summary.json) 两个审计均为 1。此轮复跑旧 requirements-dev.txt 和 web 锁文件，Python 审计报告 28 条原始公告，npm 3 条中危节点，均退出 1。
- 修复：7da9598 升级 Python 依赖、Vue 类型检查依赖，并在 CI 增加真实 API 日志采集。
- 绿：在修复内容尚处于工作树时，用本机 API 的真实 HTTP 401 启动日志与生产前端产物运行 make check-security，退出 0。原始 [摘要](evidence/security-20261206T073344Z-summary.json)、[秘密扫描](evidence/security-20261206T073344Z-secrets.json)、[Python](evidence/security-20261206T073344Z-pip-audit-status.txt)、[npm](evidence/security-20261206T073344Z-npm-audit.json)。摘要 HEAD 为旧提交且 dirty 为 true，修复随后提交；新版远程 CI 和全量功能门禁的先红后绿仍待验证。

复跑时按部署手册启动演示环境，先构建前端并将真实日志放入 reports/runtime-logs，再执行 make check-security。


## 2026-12-08同一反例先红后绿

`test_unapproved_loopback_endpoint_rejected`在只有主机白名单时登记未批准本地端口返回201，反例失败；加入完整URL白名单后同一反例返回422，且清单无该登记。原始[红](evidence/course9-endpoint-red.txt)、[绿](evidence/course9-endpoint-green.txt)。这是本地同用例证据，没有提交号，不是GitHub Actions同提交证明。完整`make check-security`仍[阻塞](evidence/course9-security-gate.txt)。


## 问答初始化竞争：真实远端红项与本地修正

GitHub提交69cec2939584b72f4e7e527550db67e9b67ff9c9的[postgres任务](https://github.com/kyliang822/LabMate/actions/runs/48135113954/job/147721392694)中make check通过，make test-browser首次问答片段不可见。原组件存在初始化读取新会话状态并恢复清空的竞争。新增受控延迟请求用例，原代码下[反例红](evidence/qa-initialization-red.txt)，修正初始化锁和恢复快照后[同例及浏览器流程绿](evidence/qa-initialization-green.txt)。[自审](review-05.md)列出判据。本地绿不代表远端已绿；需将修正推送同一分支，再核对新提交的Actions。
