# 审核 02 · 依赖审计
手段为 pip-audit 和 npm audit。核查旧分支解析出的 Starlette、multipart、pytest 与 Vue 构建工具依赖树。判据为审计必须正常返回且无未解决公告。旧分支 Python 报 28 条原始公告，去重 14 条，npm 报 3 条中危节点。修复提交为 7da9598，复测见 [验收对照](course-acceptance.md)。
