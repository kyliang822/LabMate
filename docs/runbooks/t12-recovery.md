# T12 恢复演练

记录提交与目标环境，确认目标项目有全新 PostgreSQL、Redis 和上传卷。部署配置只记键与来源，秘密独立管理。数据库转储含认证哈希和签名材料，应在受限路径留存，绝不入 Git。

1. 在源隔离 Compose 启动 PostgreSQL、Redis 和迁移后的 API。通过 `python -m scripts.bootstrap_lesson08` 创建虚构身份，以 `python -m scripts.recovery_acceptance seed --credentials <private-json> --ids <private-json>` 生成源数据。
2. 停止源 API、发布器、消费者及所有其他写入口。使用 `pg_dump -U labmate -d labmate -Fc -f /tmp/t12.dump` 获取一致数据库快照（含向量、认证、审计及 outbox）；只读挂载源 uploads 执行 `tar -czf /tmp/uploads.tar.gz -C /uploads .`。保存制品 SHA256、大小和配置引用。
3. 确认目标库 public 下无业务表，目标 /uploads 为空。执行 `pg_restore -U labmate -d labmate --exit-on-error --single-transaction --no-owner /tmp/t12.dump`，随后将经校验的可信归档解包到目标卷。重新注入目标配置，启动目标 API。
4. 隔离演练使用 `python -m scripts.recovery_acceptance worker` 启动真实 Redis/Celery 消费者，嵌入用固定替身。将虚构账号文件及 ID 清单私下交给目标 API 容器。执行 `python -m scripts.recovery_acceptance verify --credentials <private-json> --ids <private-json>`。核对原文哈希、权限、业务及审计、恢复重投和唯一就绪审计。
5. 保存不含凭据的验证输出；生产恢复使用经过审批的真实 worker 配置。原始 dump 与归档只保留在受限备份路径。

首次实测服务基线为 960b1b75d31c61276c0ffe0410789264ab8e4d75，演练助手通过 docker cp 装入，未修改源业务代码。证据见 [恢复报告](../../reports/evidence/acceptance-960b1b7-t12-recovery.json)。
