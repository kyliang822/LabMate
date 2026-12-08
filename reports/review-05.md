# 审核05：问答初始化与首次发送竞争

## 发现与方法

读取GitHub任务日志，并对同一提交内容的问答组件进行时序审查。原任务的make check通过，浏览器首次提问时预期片段不可见；日志显示已选新会话但界面回到欢迎状态。初始化逻辑在多个异步请求后读取history.state，可能将刚发送时写入的新会话当作恢复目标，从而清空回答。

远端记录：[Actions任务](https://github.com/kyliang822/LabMate/actions/runs/48135113954/job/147721392694)。本地原正常时序可通过，因此使用Playwright主动挂起首次GET /conversations，验证慢初始化下的操作状态，而不依赖机器偶然调度。

## 判据、修正与结果

| 对象 | 判据 | 结果 |
| --- | --- | --- |
| 初始化操作边界 | 初始请求完成前，输入、发送、助手/会话切换保持禁用 | 通过；延迟请求场景验证 |
| 会话恢复 | 恢复目标在挂载时捕获，不读取发送后写入的新目标 | 通过；初始化代码与已有恢复场景核对 |
| 回答与停止 | 首次流式片段可见，停止后保留片段，后续历史恢复有效 | 通过；完整浏览器流程断言 |
| 其他业务 | 预约、取消、工单、绑定和MCP出处原断言继续成立 | 通过；同一浏览器业务流程覆盖 |

修正：web/src/QuestionAnswer.vue增加initializing状态及发送函数保护，在onMounted的首个await前捕获会话目标，finally恢复操作。tests/e2e/business.mjs通过真实请求拦截增加受控延迟反例。没有跳过测试、扩大超时、修改后端权限/模型/检索或数据库结构。

原代码下新增反例预期disabled却得到enabled：[红项](evidence/qa-initialization-red.txt)。修正后同一反例及完整浏览器流程通过：[绿项](evidence/qa-initialization-green.txt)。[完整本地检查](evidence/qa-initialization-check.txt)验证静态、类型构建及133项Python测试。原远端失败和本地修复证据分开保留。

## 复跑

安装开发依赖、Playwright及Chromium，使用独立PostgreSQL/pgvector测试库：

```sh
DATABASE_URL=postgresql:///labmate_test make check
DATABASE_URL=postgresql:///labmate_test make test-browser
```

本机Chrome可加BROWSER_CHANNEL=chrome；GitHub使用工作流安装的Chromium。推送修正后由远端运行验证，不将本地通过称为远端通过。

## 自审

七类：接口入口及可信身份未改；业务仅防止初始化竞争；无数据库写逻辑变化；共用组件初始化统一控制；失败仍显示原错误并释放初始化状态；不持久化新凭据、不输出秘密；不新增请求或无界等待。七维：需求按延迟场景覆盖、UI与状态一致、错误出口保留、查询数量不增、无重复业务规则、授权边界不变、异步恢复与发送互斥。

高风险段：希望恢复不清空新回答→初始恢复目标快照与初始化操作锁→未来新增绕过锁的自动发送可能失效→自动发送也必须检查initializing，保留真实浏览器延迟用例。AI生成文件状态：QuestionAnswer.vue、business.mjs、该规约和本记录可用于本次范围；另一成员业务确认按独立流程执行。
