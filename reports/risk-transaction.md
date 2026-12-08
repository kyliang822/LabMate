# 高风险三查：事务

## 用什么手段查

在独立真实PostgreSQL中主动制造约束/审计失败，观察业务事务是否回滚，并核对发布指针、切片、业务记录和审计等实际副作用。

## 查了什么与判据

| 故障注入场景 | 判据 |
| --- | --- |
| 资料提交outbox失败 | 资料、版本、任务和发布记录不留下半成品 |
| 资料发布成功审计失败 | 切片、ready状态与当前版本指针一起回滚，不能检索半成品 |
| 预约确认成功审计失败 | 正式预约、草稿消费和成功审计不出现部分提交 |
| 工单创建/状态更新审计失败 | 工单、状态、版本和处理日志保持事务前一致 |
| 设备删除审计失败 | 删除标记与可用状态一起回滚，设备仍可正常查询 |

## 结果

5项专项用例全部通过，SQL核对符合上述判据：[原始输出](evidence/final-risk-transaction.txt)。业务成功审计与业务变更同事务；工程观测审计是另一用途，不能替代成功审计。

## 复跑命令

```sh
DATABASE_URL=postgresql:///labmate_test python -m pytest -q tests/integration/test_async_foundation.py::test_outbox_rollback tests/integration/test_consumer_db.py::test_store_audit_failure_rolls_back_publication tests/integration/test_reservation_api.py::test_success_audit_failure_rolls_back_confirmation tests/integration/test_work_orders.py::test_audit_failure_rolls_back_create_and_update tests/integration/test_management_usability.py::test_device_delete_audit_failure_rolls_back
```

结论：所列数据库故障回滚场景满足判据。原始文件和数据库不属于同一个事务资源；本记录不承诺操作系统断电时文件与数据库的分布式原子性，恢复时仍按备份手册核对文件引用。
