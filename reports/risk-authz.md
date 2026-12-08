# 高风险三查：权限

## 用什么手段查

使用adminA、adminB、userA1、userA2、userB1登录实际API，以真实HTTP切换身份访问现有资源，再读取数据库业务表数量作前后对比。凭据不写入报告或仓库，测试令牌结束时注销，临时凭据副本清除。

## 查了什么与判据

| 场景 | 判据 |
| --- | --- |
| 五个账号的身份 | A组同实验室、B组同实验室且A/B不同，管理员/成员角色由服务端返回 |
| 未登录入口 | 设备、资料、任务、智能体、审计入口返回401 |
| 普通成员管理请求 | 创建设备、智能体、技能均403 |
| 跨实验室设备 | B管理员/成员访问A设备404，与不存在资源业务错误一致 |
| 资料与原文 | A成员可下载本实验室授权原文；B管理员/成员404，B列表不含指定A资料 |
| 任务所有者 | adminA可查自己的任务，其他四个账号均404 |
| 会话所有者 | adminA可查自己的会话，其他四个账号均404 |
| 失败写请求副作用 | 设备、资料/版本/切片、任务/outbox、预约/草稿、工单、智能体/技能表数量保持不变 |

## 结果

52项真实探测全部符合判据，业务表数量前后一致：[脱敏结果](evidence/final-authz.json)。登录、令牌注销和工程审计的预期写入不计入“业务表数量不变”；本次没有建立新的正式预约或工单。

## 复跑方法

脚本：scripts/verify_access_boundaries.py。需准备同样角色/实验室关系的五个虚构账号，A管理员已有设备、已就绪资料、任务和会话；账号JSON只存私密本地路径，不能提交。脚本读取现有资源，写请求仅测试应被拒绝的角色。

在运行当前代码的API容器中执行，使用未占用的临时文件名：

```sh
docker compose cp /你的私密目录/accounts.json api:/tmp/authz-accounts.json
docker compose exec -T -u root api python - --credentials /tmp/authz-accounts.json --output /tmp/authz-result.json < scripts/verify_access_boundaries.py
docker compose cp api:/tmp/authz-result.json reports/evidence/authz-new.json
docker compose exec -T -u root api python -c "from pathlib import Path; Path('/tmp/authz-accounts.json').unlink(); Path('/tmp/authz-result.json').unlink()"
```

`-u root`仅为读取容器中受限临时文件；所有业务请求仍通过HTTP携带对应账号身份，不能替代服务端授权。SQL只读核对数量。新结果文件不可覆盖既有证据。

结论：所列身份、角色、实验室、任务/会话所有者与原文访问场景满足判据。原始证据不包含密码、Token或Cookie。
