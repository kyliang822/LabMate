# 本地启动与验收
准备 Docker Engine 或 Desktop 与 Compose v2。使用独立演示卷和虚构设备资料。复制 .env.example 为 .env，填入本地 PostgreSQL 密码和真实 embedding 服务配置。服务须支持 HTTPS /v1/embeddings，向量维度须与迁移一致。数据库密码作为 URL 的一部分使用，演示时可用密码管理器生成足够长的 URL 安全字符密码。

```sh
docker compose up -d --build
docker compose ps
curl --fail http://localhost:8000/health/ready
docker compose exec -T api python -m scripts.bootstrap_lesson08 --output /tmp/lesson08-login.json
docker compose exec -T api python -m scripts.verify_lesson08_closeout
```

初始化会重设固定虚构账号的密码并撤销旧演示令牌，仅在独立环境执行。通过私密终端或 [原运行手册](../closeout/lesson08-fast.md) 读取演示账号。打开 http://localhost:8080，用 adminA 登录，上传一份文本资料并核对 HTTP 202。页面显示 queued、processing、ready，快速运行可能跳过中间画面，可查看任务时间字段。用 userB1 请求 A 实验室资料原文应返回 404，检索相同唯一词应返回空列表。录屏时隐藏凭据和令牌。

真实数据库测试需要独立的 labmate_test 库。依赖安装、故障恢复及详细核查命令见 [异步手册](lesson08-consumer.md)。这份手册的 Compose 步骤在本轮待真实环境验证。