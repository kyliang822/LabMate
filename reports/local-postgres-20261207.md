# 本机 PostgreSQL 复测（2026-12-07）

本轮仅配置独立测试环境、执行已有检查及更新验证记录，未修改业务代码。当前目录没有 Git 元数据，不能绑定提交号或声称远端 CI 已绿。

## 环境与操作

- macOS arm64；PostgreSQL 17.12（Homebrew）；Python 3.14.7；Node 24.22.3；npm 12.2.3。
- 原本机没有 pgvector。Homebrew pgvector 0.8.7_1 瓶装包只含 PostgreSQL 18/19 扩展，随后从官方 v0.8.7 源码针对 PostgreSQL 17 编译安装。无需重启既有实例。
- 新建独立数据库 `labmate_codex_test_20261207`，连接为本机 Unix socket、当前系统用户，不使用或记录密码。没有修改已有业务数据库。测试库暂保留供复跑。
- 迁移 0001～0008 全部执行；测试 fixture 重复调用 migrate 验证已应用迁移可重入。扩展 vector=0.8.7、btree_gist=1.7。0008 为本轮首次在真实库运行。
- 前端按现有 package-lock.json 执行 npm ci 成功，49 包安装、审计 0 漏洞。npm 提示阻止 esbuild/fsevents 安装脚本，但 Vue 类型检查和 Vite 6.4.5 构建随后成功，未绕过提示改锁文件。
- 测试使用受允许的本机数据库连接和临时 HTTP/MCP 端口。最初沙箱 socket 访问受限，不作为应用失败；授权连接后完成真实检查。

## 结果

先单独运行 `python -m pytest -q tests/unit tests/integration`：96 passed，2 项弃用警告，退出 0。

随后执行完整入口：

```sh
DATABASE_URL=postgresql:///labmate_codex_test_20261207 make check PYTHON=/tmp/labmate-review-venv/bin/python
```

本机 PATH 临时加入 bundled Node 与临时 npm 启动器；启动器只调用真实 npm-cli.js，没有替代或跳过检查。临时安装均在 /tmp，下次环境清理后须重新准备工具。

| 检查 | 结果 |
| --- | --- |
| Ruff | 通过 |
| 单元测试 | 62 passed |
| Vue TypeScript 类型检查 | 通过 |
| Vite 生产构建 | 通过 |
| 单元与真实库集成测试 | 96 passed（62 单元 + 34 集成），2 warnings |
| make check | 退出 0 |

Makefile 在单元阶段与组合阶段重复运行单元测试；不是 158 个不同用例。集成测试覆盖预约并发/相邻时间/确认重放/回滚、工单状态与版本竞争、授权范围、异步发布/重投、问答出处与撤销、消息历史及 MCP 协议边界。模型和嵌入在相关测试中使用确定性替身，不能当作真实模型评测。

原始输出：[make check 日志](evidence/local-postgres-20261207-check.txt)。SHA256：`a8f50cc6929f4f9d5017eb85bf58992a224f243c697cb4122a51777c1d3d63f3`。

警告为 Starlette TestClient 的 httpx 弃用提示，以及 Uvicorn 使用 asyncio.iscoroutinefunction 的弃用提示；本轮未通过屏蔽警告取得通过。

## 七类与七维复核

接口入口：既有鉴权/严格参数和真实库隔离测试通过。业务逻辑：原正常/确认/失败场景通过，无新增业务行为。数据库：仅新建独立测试库，迁移、事务、排斥约束和并发测试通过；没有用模拟库替代。公共函数：未改动，无复制规则。错误处理：沙箱、依赖缺失与工具安装故障单独记录，原完整检查退出 0。安全隐私：未读取或输出密钥，未触碰业务数据库，真实模型配置未新增。性能：没有压测或执行计划证据，不据此声称性能达标。

需求覆盖、一致性、失败路径、重复代码、漏洞及并发/事务/一致性由原测试和本次真实库结果核对；查询性能仍待规模验证。高风险数据操作保证隔离 → 仅使用新建且显式命名测试库 → 改成业务 DATABASE_URL 会触发 fixture 写入 → 复跑必须继续使用独立测试库，禁止使用业务库。

本轮 AI 生成文件：本报告、原始检查日志、README 与自审记录追加项；状态均为可用的本机验证记录，不是独立成员签字。没有业务代码变更，无需新业务规约或新增测试。

## 仍未验证

真实模型 AI-04 两轮评测、完整浏览器闭环、Compose 故障恢复、规模性能、安全全历史门禁与另一成员复核仍未完成。本机环境与 CI Python 3.12 / Node 22 不同；未推送，不能确认 GitHub Actions 结果。
