# v0.9 逐屏预检和宿主示例

将下面参数传给 trueintent_evaluate_app_journey，先读 ready 和 steps 的 issues、advice。该请求不调用模型。

```json
{"report_schema_version":2,"preflight_only":true,"host_mode":true,"personas":[{"id":"p01","segment":"样例","need":"空调","budget":3300,"weight":1}],"steps":[{"step_index":1,"step_id":"start","sku_id":"AC","visible_summary":"本款 2999 元"},{"step_index":2,"step_id":"end","sku_id":"AC","visible_summary":"实付 2999 元"}]}
```

1. 去掉 preflight_only，作为 payload，传给 trueintent_prepare_host_judging，scenario 取 journey_funnel。
2. 为每个角色独立开会话，只交付当题 copy_tasks 的 system、prompt 与对应脱敏附件。看过完整材料的会话属于宿主上下文未隔离。不要把路径、未来材料和账本复制给评审。
3. 取实际 packet_id 与当前 task_id，按任务 ID 汇集 response，调用 trueintent_aggregate_host_judging。回答示例为 `{"step_action":"continue","perceived_price_now":2999}`。next_step_required 时使用新包，completed 后读取结果。
4. 核对 unknown_share、completion_bounds、逐屏 vs_previous 和 vs_first 的覆盖与排除原因。仅个例不排名。Web 查看 /?journey=运行ID，导出 /api/journey/export/运行ID?format=json 。
