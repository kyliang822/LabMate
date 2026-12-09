# 报告提交与演示准备

正式报告是仓库根目录 [report.md](../report.md)，本文件仅放复跑步骤、录屏顺序与提交前核对项。按用户要求，正文暂不写小组编号、演示视频链接和提交日期。课程最终要求提供录屏下载地址，上传网盘后应补到报告开头，并保证课堂派与仓库中的报告一致。

## 1．复跑环境与命令

必须在有完整 `.git` 历史的克隆目录操作；下载的 ZIP 副本不能提供历史秘密扫描证据。当前 LabMate-v2 副本的文档需同步到你实际使用的 LabMate-git 再提交，经新PR审核合并。这里没有替你修改克隆目录、提交或推送。

依赖：Python 3.12、Node.js 22、PostgreSQL/pgvector；浏览器回归需要 Playwright Chromium。测试库须独立于日常 `labmate`，由当前本机数据库身份具有建库及安装扩展权限的用户准备。已有 `labmate_test` 则跳过建库，远程/密码连接应改为自己的私密配置，不把真实DSN展示在录屏中。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm ci --prefix web
node web/node_modules/playwright/cli.js install chromium
createdb labmate_test
DATABASE_URL=postgresql:///labmate_test make check
printf 'make check exit=%s\n' "$?"
DATABASE_URL=postgresql:///labmate_test make test-browser
printf 'make test-browser exit=%s\n' "$?"
```

集成测试会运行迁移并创建、清理虚构测试数据，不能指向日常数据库。`printf`只显示上一命令的退出码；实际失败应保留并修复，不能据后续打印成功宣称检查通过。本机已有Chrome时可在浏览器命令前加 `BROWSER_CHANNEL=chrome`。

安全检查需要完整历史、生产构建和实际运行日志。前述检查已生成 `web/dist/`；在另一个终端中启动一个仅绑定本机的测试API，生成真实启动及401访问日志：

```sh
source .venv/bin/activate
mkdir -p reports/runtime-logs
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 18080 > reports/runtime-logs/report-api.log 2>&1
```

保持该终端运行，在检查终端中执行：

```sh
curl --silent --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:18080/api/v1/tasks
make check-security
printf 'make check-security exit=%s\n' "$?"
```

未登录响应应为401；扫描结果应退出0，输出的JSON路径保留作为本次证据。缺Git历史、运行日志或联网依赖审计失败时，命令会失败。不要创建空日志冒充。用完后在API终端按Ctrl+C。CI已按 `.github/workflows/module-check.yml` 自动完成对应准备；本次写报告只读取既有结果，没有重新运行这些业务检查。

三查的专项命令分别在 [risk-concurrency.md](risk-concurrency.md)、[risk-transaction.md](risk-transaction.md)、[risk-authz.md](risk-authz.md)；性能实验见 [bench.md](bench.md)，不用在三分钟录屏中重复跑所有专项。

## 2．三分钟录屏顺序

| 时段 | 实际展示内容 |
| --- | --- |
| 0:00–0:15 | 介绍用户、问题与系统角色，显示 `git rev-parse HEAD`。 |
| 0:15–0:55 | 真实运行报告中的三个验证命令，展示结果与退出码，等待可快进；本视频不展示GitHub门禁证据页面。 |
| 0:55–1:15 | adminA登录，说明Token与服务端密钥边界，展示A实验室设备、就绪资料和助手绑定。 |
| 1:15–1:45 | userA1登录，展示资料引用和工具查询；切换助手新建会话，模型等待可快进。 |
| 1:45–2:15 | userA1生成并确认预约、报修草稿，展示正式记录，记住名称、时间和故障描述。 |
| 2:15–2:35 | 退出后登录userA2：同实验室设备/授权资料仍可见，自己的预约、工单与会话不出现userA1私人记录。 |
| 2:35–2:55 | 退出后登录adminB：展示B实验室设备和资料列表不出现A资料；管理员也不能跨实验室管理。 |
| 2:55–3:00 | 结束说明：按角色、实验室和记录所有者授权。 |

登录旁白：登录后，服务端校验账号并签发访问Token，前端在内存保存Token并用于请求；刷新通过HttpOnly会话Cookie恢复，退出或过期后不能继续使用原登录。模型API密钥与MCP服务密钥仅由后端保存，不发送到浏览器；MCP服务密钥也不能代替当前用户权限。视频只说明机制，不展示真实Token、Cookie、密码或.env。

隔离演示前提：A1/A2属于A实验室且均为普通使用者，adminB属于B实验室；提前在A准备容易辨认的设备与就绪资料，B可准备另一套虚构设备。使用同一浏览器时每次明确退出再登录，不用两个普通标签页假设能维持独立账号。A1/A2应共享授权设备与资料，不能用它们仍可见来判断隔离失效；个人预约、工单、会话才用于所有者隔离演示。管理员按授权可查看本实验室管理记录，故不能用adminA替代userA2来证明所有者隔离。空列表仅证明本次列表观察，不等于已经演示直接越权访问返回404。

真实模型演示会使用已配置的模型服务。若出现错误保留实际结果，不把既有两轮工具专项或模型替身录制冒充当前实时模型演示。

## 3．提交前还需要人处理什么

- 补录屏并上传百度网盘或北大网盘，在正式报告开头补下载地址；当前按用户要求暂略。
- 核对成员分工与各自实际工作相符；当前依据仓库REVIEW-01整理，没有推断每条提交的个人作者贡献。
- 邀请另一成员实际复核并留结论；已有AI自审不代签真人。若要求平台强制一人审核，在规则中将required approvals由0改为1。当前只核实自动门禁Active。
- 如需证明“在当前规则下确实阻止合并”，在后续经授权的测试PR保留失败时不可合并的页面，再修复至绿；现有证据证明历史CI失败与修复成功，而规则建立晚于PR #1合并，不能倒推此前已拦截。
- 当前没有覆盖率百分比阈值和P95/吞吐阈值自动门禁，真实模型原30例矩阵两轮各24/30；报告如实披露，不据本报告宣称课程所有工程项或完整发布验收通过。

## 4．本次文档核查

七类：接口入口、业务逻辑、数据库操作、公共函数、错误处理均无代码修改；安全方面只保存脱敏GitHub规则和任务元数据，不保存账号、令牌或密钥；性能方面不新增业务请求，仅读取已有统计。七维：六节需求与提交路径逐项核对；数值和证据一致；失败及未覆盖范围保留；不新增查询或重复业务规则；无业务写入、事务或并发行为变更。本次报告、提交步骤和规则快照可用于说明各自已核实的范围，真人复核与完整发布验收另行执行。
