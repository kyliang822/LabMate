# 预约到期与故障提醒自审

范围见[规约](../../openspec/changes/reservation-lifecycle/spec.md)、[接口与升级](../assistant-api.md)。新增0016部分索引，无预约历史批量改写；展示状态由数据库时间及当前设备/未解决工单派生，符合PROD-01，取消仍需真实确认。

验证：独立本机PostgreSQL数据库labmate_lifecycle_test；单元与集成135项通过，预约/工单/设备专项17项通过（属于全量子集，不相加）；新增真实Chrome流程验证本人预约、正式报修、重新加载后的全局弹窗、关闭及记录受影响状态，浏览器1项通过。Ruff全仓通过，vue-tsc与Vite构建通过。浏览器使用真实API/PG、可控模型，不作为真实模型评测。初次全量调用因PATH无Node导致浏览器未启动，设置NODE_EXECUTABLE后恢复；增加测试数据后原审计数量断言由2改为3，并增补active预约1条、pending工单1条断言，再跑通过。未跳过断言。新增接口与只读展示不改变模型配置，本次未跑真实模型评测、安全扫描或远端CI。

复跑（先构建web，已准备独立数据库与开发依赖）：

```sh
DATABASE_URL=postgresql:///labmate_lifecycle_test python -m pytest -q tests/unit tests/integration
DATABASE_URL=postgresql:///labmate_lifecycle_test BROWSER_CHANNEL=chrome python -m pytest -q tests/browser
```

测试源码：[生命周期场景](../../tests/integration/test_reservation_lifecycle.py)、[浏览器操作](../../tests/e2e/business.mjs)、[SQL副作用](../../tests/browser/test_business.py)。边界覆盖结束时间等于当前时间、已取消优先、报修草稿不影响、正式故障阻止确认及新预约、所有者/实验室隔离、解决后恢复、设备手工停用独立生效。弹窗不返回报修人、故障描述或工单历史。

七类：接口入口依赖可信身份，提醒SQL同时限定lab_id和user_id，管理员无例外；业务共享预约校验，故障不自动取消；数据库仅新增索引，GET无写入，预约确认/报修仍原事务审计；公共函数HTTP/MCP共享服务；错误处理轮询失败明确显示，非成功空集；安全不信任前端身份，不泄露工单私密内容；性能最多100条提醒、30秒串行轮询、卸载清理、部分索引支持EXISTS。

七维：覆盖正常/故障/权限及恢复；API展示状态与UI一致；失败不误报；有索引和上限；复用服务；无密钥及扩大授权；原事务与约束保留。高风险：希望故障不能预约→设备锁后查未解决工单，确认重校验→外部直接写表或不走服务会失效→保留草稿确认拒绝反例；希望提醒不越权→SQL本人过滤→未来管理员列表复用失误可能泄露→保留管理员非所有者空集断言；希望提醒不冒充取消→原始状态不变→未来界面把affected当cancelled会误导→保留UI文案与SQLactive断言。

限制：只对最近返回的最多100条受影响预约提醒；关闭记录只在当前页面会话内有效，刷新重新提醒；轮询不是实时推送，离线下次登录可见；旧工单pending/in_progress也会参与故障判断。正常预约列表沿用30条默认上限。另一成员复核及完整发布检查仍需单独执行。AI修改文件在上述范围内可用，不代签真人或声称已更新日常容器。
