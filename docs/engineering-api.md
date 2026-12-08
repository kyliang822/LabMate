# 配置智能体、技能、MCP与审计接口

工具出处修正：配置问答的citations现在是联合类型。`source_type=material`保留chunk_id/version/location/original_path，新增number；`source_type=tool`包含number/name/round/request_id/queried_at及本次只读结果的允许字段快照，不含原文下载地址。宿主为成功且安全的查询分配连续编号，工具消息用number告知模型。引用未知编号仍失败；不能把工具状态当成未经确认的业务成功。

当无手册片段但有可用工具时，meta.evidence_state为tool_only。SSE失败增加reason/stage/request_id，审计usage增加failure_code/failure_stage及可用时的provider_http_status，仅存固定代码，不回显提供方响应体。

前缀 `/api/v1`，Bearer身份来自服务端。管理员仅可修改本实验室资源；普通用户写入403，跨实验室单项404。POST/PUT配置携带 `Idempotency-Key`；同键异参409。更新必须传当前 `version`，并发旧版本409。额外字段、非法类型、超长输入422。密钥值不通过这些接口传递。

| 方法与路径 | 请求及结果 |
| --- | --- |
| GET /agents；GET /agents/{id} | 本实验室配置；详情含skill_ids/material_ids |
| POST /agents；PUT /agents/{id} | name、role_prompt、enabled、skill_ids、material_ids；更新加version |
| GET /skills；GET /skills/{id} | 本实验室技能 |
| POST /skills；PUT /skills/{id} | source为完整技能文本；更新加version |
| DELETE /skills/{id} | 删除配置并解除绑定，历史消息技能快照保留 |
| GET /mcp/servers；GET /mcp/servers/{id} | 管理员查询；详情含工具列表、has_token，不返回secret_env |
| POST /mcp/servers；PUT /mcp/servers/{id} | name、url、secret_env（变量名）；更新加version |
| DELETE /mcp/servers/{id} | 删除登记及发现清单 |
| POST /mcp/servers/{id}/connect | 官方MCP会话初始化、发现、验证本项目工具schema、替换清单 |
| POST /mcp/servers/{id}/disconnect | 清空清单，connected=false |
| GET /audit | 仅本用户本实验室；action、skill_id、since/until（带时区）、limit 1～100 |
| POST /conversations | 可传agent_id；配置过智能体的实验室要求显式选择；会话创建后固定 |
| GET /conversations/{id} | 仅所有者；不可通过消息参数替换会话智能体 |

agent名称<=64、角色<=2000、技能文本<=8000字符；至多绑定30技能/100资料。技能格式与工具引用见[配置教程](runbooks/course-engineering.md)。MCP地址必须同时匹配主机和精确URL白名单，不接受凭据、查询参数、重定向和任意端口。环境变量引用仅接受 `LABMATE_MCP_*KEY` 形式；实际变量必须存在于API进程环境。

消息沿用[问答接口](assistant-api.md)。配置会话新增meta（智能体、技能、出处）、tool（start/end、round、status）事件；delta/citations/done/error兼容。状态为真实服务端结果。调用记录区分宿主mcp.call和服务器mcp.server_call，拒绝也记录；request_id/round可关联，不能把两条记录当两次业务提交。

检索在召回前限定绑定/实验室/设备/就绪版本；逐句输出重查证据。历史保存智能体版本、技能ID/名称、提示词版本。统一工程审计是追加式观测，业务成功审计仍和业务事务一起提交；观测写入故障不把已经成功的业务回滚结果伪装成失败。


## 管理可用性增量（0015）

- DELETE /devices/{id}?version=N：管理员、Idempotency-Key必需；按实验室范围锁设备，版本冲突409；有未结束有效预约/device_has_active_reservations或未关闭工单/device_has_open_work_orders返回409。成功写逻辑删除标记、不可用状态及同事务device_audit；同键同参返回原结果。禁止恢复更新及新业务入口，历史关联仍保留。
- GET /materials?limit=100：同实验室目录现在包含未就绪上传，新增name/device_name/ready/status/error_code/task_id/latest_version/latest_name/preview；不返回storage_key。version/ready_at表示当前可下载版本（尚无就绪版本时为最新版本），ready=false时禁止下载/绑定。preview为授权当前版本前400字，前端按纯文本展示。
- POST /materials保存净化后的显示文件名；旧资料name为空，不猜造原文件名。文件名不参与内容幂等摘要。
- GET /agents新增skill_count/material_count，详情仍返回独立绑定数组。
- 配置问答meta新增evidence_state/evidence_count/bound_material_count；仅报告当前授权绑定的就绪/设备范围/命中/安全过滤情况，不扩大检索范围。系统提示词与检索参数未修改。
