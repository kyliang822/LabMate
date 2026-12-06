# 最终候选的独立复跑指南

使用候选分支的干净检出。记下 `git rev-parse HEAD`、Docker/Compose/Python/Node 版本、操作系统与 UTC 时间。另选 Compose 项目名，例如 labmate-acceptance，并确认本机 8000、8080 未被其他项目占用。用自己的本地 .env 填入测试数据库密码和真实 HTTPS 嵌入服务配置。仅对新建项目卷执行演示账号初始化。

```sh
docker compose -p labmate-acceptance up -d --build
docker compose -p labmate-acceptance ps
docker compose -p labmate-acceptance exec -T postgres psql -U labmate -d labmate -c 'SELECT extversion FROM pg_extension WHERE extname = $$vector$$'
docker compose -p labmate-acceptance run --rm migrate
docker compose -p labmate-acceptance run --rm migrate
docker compose -p labmate-acceptance exec -T postgres createdb -U labmate labmate_test
docker compose -p labmate-acceptance --profile test run --rm --build tests
docker compose -p labmate-acceptance exec -T api python -m scripts.bootstrap_lesson08 --output /tmp/lesson08-login.json
docker compose -p labmate-acceptance exec -T api python -m scripts.verify_lesson08_closeout --commit <SHA> --output /tmp/final-acceptance.json
docker compose -p labmate-acceptance cp api:/tmp/final-acceptance.json reports/evidence/final-acceptance.json
```

以上示例使用 .env.example 的默认数据库用户名与库名，若本地修改需同步命令。复跑使用新的输出文件名。压测、测试或录屏不要接触日常开发卷。结束用 `docker compose -p labmate-acceptance stop` 停服务。

高风险三查定位到 tests/integration/test_async_foundation.py 的并发唯一约束与事务回滚，以及 tests/integration/test_lesson08_closeout_db.py 的同一路径 200/404。集成套件使用真实 PostgreSQL/pgvector，部分消费者测试使用嵌入替身。额外的 HTTP 验收必须经过独立发布器、Redis、消费者和真实嵌入服务。预期 JSON 中原文检查为 A 普通账号 200 且 bytes_match 为 true，B 普通账号与管理员同一路径为 404。失败时保留原始输出与退出码。

## 三分钟录屏
- 0:00–0:15 介绍 LabMate、候选 SHA 与测试环境。
- 0:15–1:00 录制实际执行功能与安全门禁后的退出状态，可加速等待。
- 1:00–2:15 登录，上传自备的虚构文本，展示 202 与任务 ID，轮询至 ready。可用任务时间字段说明短暂的 processing。
- 2:15–2:50 同一原文地址先用 A 账号展示 200，再用 B 账号展示 404。隐藏密码、Bearer 与私密环境文件。
- 2:50–3:00 展示验收 JSON 及提交 SHA。

## 真人记录模板

| 日期、执行人（自行填写） | 候选 SHA、设备与环境 | 命令或步骤 | 预期 | 实际、证据路径和偏差 |
| --- | --- | --- | --- | --- |
| | | 从独立机器启动、复跑四步演示 | 202、ready、授权 200、跨实验室 404 | |

三名试用者各留一条会话标识、所用设备、触发接口、期望、实际与反馈处理去向。独立复核与手机演示分别留结果，凭据不入证据。
