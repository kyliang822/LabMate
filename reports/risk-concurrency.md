# 高风险三查：并发

## 用什么手段查

使用真实PostgreSQL，通过多线程同时请求业务接口，检查响应、业务记录和成功审计。采用独立测试库，不使用模拟存储。

## 查了什么与判据

| 并发场景 | 判据 |
| --- | --- |
| 同设备重叠预约 | 仅一条有效预约，另一请求冲突；相邻区间可同时成立 |
| 同键重复确认 | 返回同一业务结果，只保留一条预约和一条成功审计 |
| 同键上传 | 同内容返回同task，异内容409，资料/任务/outbox不重复 |
| 重复消费与恢复竞争 | 同一任务不能被两个消费者同时处理，恢复不能抢占活跃任务 |
| 删除设备与预约确认竞争 | 预约成功则删除被拒；删除成功则预约被拒，不留孤立有效预约 |

## 结果

5项专项用例全部通过，实际记录满足上述判据：[原始输出](evidence/final-risk-concurrency.txt)。并发由设备/任务锁、唯一约束、预约排斥约束和幂等记录共同保证；不能仅靠页面按钮禁用。

## 复跑命令

安装开发依赖并创建独立PostgreSQL/pgvector测试库，执行：

```sh
DATABASE_URL=postgresql:///labmate_test python -m pytest -q tests/integration/test_reservation_api.py::test_adjacent_overlapping_and_concurrent_database_constraint tests/integration/test_reservation_api.py::test_concurrent_replay_returns_same_response_and_one_audit tests/integration/test_async_foundation.py::test_concurrent_submission_and_constraints tests/integration/test_consumer_db.py::test_concurrent_duplicate_and_recovery_do_not_steal_owner tests/integration/test_management_usability.py::test_delete_races_booking_confirmation_without_orphaned_booking
```

结论：所列并发场景满足判据。该结论不意味着消息代理物理上只投递一次；系统按至少一次投递加业务幂等设计。
