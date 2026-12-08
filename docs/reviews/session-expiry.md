# 登录失效提示修正自审（2026-12-08）

问题实查：运行容器中adminA为admin、enabled=true；唯一登录令牌已过期，POST /devices返回401。只读查看角色与有效期，不输出密码、Token或密钥，不修改运行库账号。用户重新登录即可解决当前登录失效。

修改：普通API请求绑定发送时Token；匹配的受保护请求401时清除旧会话并提示重新登录。403保持业务错误。错误登录不清除原有效会话，迟到的旧请求401不清除新会话。SSE和下载路径同样绑定旧Token并通知统一退出。无自动续期、持久化或业务写重试，后端认证与角色规则不变。

验证：make check退出0，108项不同Python测试通过，Ruff及Vue类型/构建通过；新增Node会话策略5种条件断言通过，纳入check-local。真实移动浏览器连接独立PostgreSQL测试库，过期测试Token后设备POST返回401、管理表单隐藏、明确提示、重新登录恢复、没有多建设备；原预约/工单/SSE中断流程仍通过。新测试过期端点只存在于tests/browser测试服务器，不存在于生产API。首次浏览器测试因SSE历史后台读取未结束，先触发401退出而未等到设备POST；等待networkidle后再次测试通过，未吞掉异常。

原始证据：
- [完整检查](../../reports/evidence/session-expiry-check.txt)
- [浏览器检查](../../reports/evidence/session-expiry-browser.txt)
- [Web容器构建更新](../../reports/evidence/session-expiry-web-build.txt)，以命令实际退出结果为准。

七类核查：入口只改客户端错误处理，不改变参数/可信身份/SQL；业务对应T01/T02/登录失效和失败不写入，真实库断言通过；数据库无迁移，运行库仅只读，测试库只过期虚构测试令牌；统一公共策略避免普通API/SSE/下载各自处理；401/403/错误登录/迟到响应有明确出口，不自动重试写；Token仅内存，不进报告，退出清理会话；不增加轮询或后台请求，原调用仍有界。

七维：需求覆盖登录失效与重登录；提示/身份状态一致；过期、错误登录和竞态路径可测；无查询性能变化；公共策略复用；不绕过权限；无新增生产事务，旧响应隔离以Token绑定保证。高风险保证：旧请求不能退出新会话→比较请求Token与当前Token→若未来移除绑定即失效→保留5条件回归及浏览器拒绝写入场景。

AI文件状态：web/src/apiSession.ts、web/src/App.vue、web/src/QuestionAnswer.vue、tests/e2e/session-policy.mjs、tests/e2e/business.mjs、tests/browser/test_business.py、Makefile、本规约openspec/changes/2026-12-08-session-expiry/spec.md、本自审均可用（本地检查层）；原始日志和更新的第30例JSON为机器证据，不代替真实模型评测。真实模型、完整安全门禁、远端CI和另一成员复核未由本轮代签。无文件标风险无效。

部署结果：仅Web容器重建更新成功，未重启API或数据库。直连127.0.0.1:8080返回200，实际提供的JS包含新失效提示。首次urllib沿系统代理访问localhost返回502，关闭该检查请求的代理后直连成功，未更改系统代理设置。
