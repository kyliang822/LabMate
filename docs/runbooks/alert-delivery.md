# 独立告警接收
现有观察器可将触发与恢复 POST 到独立接收端。配置 LABMATE_ALERT_WEBHOOK_URL 为信任的 HTTPS 接收器地址，按接收器要求在观察器本地设置可选 LABMATE_ALERT_WEBHOOK_TOKEN。仅观察器持有两项值。服务端在五秒内返回 2xx 作为送达。通知 JSON 含 commit、utc、event、ready。接收器若要求专有消息格式，请通过自有转换服务接收此 JSON 再转发。

运行 `python -m scripts.observe_acceptance --commit <SHA> --output <新文件.jsonl>`。隔离演练触发后恢复，核对 JSONL 的 webhook_delivered 均为 true，另由接收端确认两条可见消息。当前用例以本地独立 HTTP 接收器验证传输，健康采样使用固定状态；真实容器停启的历史证据见总验收清单。外部工作区、接收账号和真正的三技能面板仍待完成。
