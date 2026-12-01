# MarketBench 数据契约

当前实现以 `backend/marketbench/models.py`、`backend/marketbench/business_data.py` 和 `backend/marketbench/storage.py` 为实际 Schema；本文件说明其业务含义和尚缺的关联。

## 方案实验

`ExperimentInput` 保存商品事实、2～8 个营销方案、1～100 位消费者及权重、模型连接参数（密钥除外）、随机种子、SSR 锚点版本（默认 `zh-v0.1`，可选探索候选 `zh-v0.2`）和可选 `business_context`（`campaign_id`、`experiment_id`、`sku_id`、`material_version`、`audience_id`）。每条消费者结果以 `persona_id + variant_id` 定位；只有全部方案均成功的消费者进入配对汇总。原始模型响应、提示、向量、SSR 分布和 `ssr_diagnostics`（锚点几何与余弦跨度健康检查）随实验保存。失败重跑追加旧尝试，并禁止改写已有预测锁定或真实结果的实验。

商品的 `final_price`、`benefits` 是默认实际条件。方案可选 `offer: {final_price, benefits}` 提供该方案的完整实际条件快照；仅覆盖当前方案提示中的这两个商品事实，规格、画像及其他商品字段仍共用。未设置 `offer` 的旧方案继续使用商品默认值。报价试算与方案条件尚未自动关联，方案输入应依据已确认的价格和资格规则填写；预测锁定包含每套方案保存的 `offer`。

新建运行任务同时保存 `product_snapshot_sha256`（默认商品事实）与 `offer_snapshot_sha256`（按方案 ID 排序后的实际到手价和权益），后者版本为 `effective-offers-v1`。两次运行的默认商品相同而方案报价不同，商品摘要可相同，实际条件摘要必须不同；旧任务没有该新增字段，仍以完整输入和预测锁定快照核对。

持久化运行任务以 `run_id` 对应最终实验 ID，保存公开输入、计划调用总数、逐条消费者记录、完成数、状态及起止时间。每条记录写入后完成数加一；最终实验和任务 `completed` 状态在同一 SQLite 事务落库。中断或向量阶段失败后只补未保存的聊天记录；原失败聊天记录保留，完成实验后可单独重跑失败项。模型密钥只在启动或恢复请求中使用，不进入数据库。

方案实验输入已提供可选 `business_context`（`campaign_id`、`experiment_id`、`sku_id`、`material_version`、`audience_id`），用于与企业导入行对齐；未填写的旧实验不能凭文案或商品名称自动关联。商品、流量和结果的真实配对必须先核对原始标识及时间，再建立联合样本。

## 业务导入

批量输入支持 UTF-8 CSV、首工作表 XLSX、行对象 JSON 和 Parquet。必填列及两行**虚构示例**见 [基础业务数据](../examples/business-data-example.csv)；[带对照标记的结果样例](../examples/business-outcome-labeled-example.csv)与事前输入样例按稳定 ID 配对。可选事前结构列包括 `brand`、`category`、`list_price`、`competitor_context`（存在时稳定 ID 升为 `business-stimulus-v3` 且基线特征升为 `business-basic-v3`，缺省时保持 `v1`/`v2` 向后兼容）；可选实验与结果列包括 `assigned_users`、`assignment_unit`、`audience_id`、`experiment_id`、`measurement_unit` 和 `treatment_assignment`。后者只能填 `control` 或 `treatment`，用于描述性对照差值，不参与事前稳定 ID。一行对应一个营销方案、目标人群和统计窗口。原始文件字节及 SHA-256 保留在 SQLite，整批有效才写入，重复字节文件幂等。

逐行检查价格为有限非负数、计数非负、支付用户不超过独立访客或已填写的分配人数、分配人数与单位同时出现、素材可用日期不晚于统计开始日期、统计结束不早于开始，并检查组合键重复。质量摘要报告案例、商品、版本、可配对组、分配字段覆盖和逐行计数。可配对组只是键值相容，不等同随机分组核验。当前日期字段只达到日粒度，同日先后顺序须凭原始时间记录另行核对。

CTR 的分母为曝光次数，支付 CVR 的分母为对应独立访客数；随机实验组支付率的分母为分配人数。跨重叠统计窗口的逐行合计不能直接当作去重总体率。更完整的成本、订单、GMV、退款和原始随机分配字段需要按真实业务资料确定粒度与空值语义后接入。

事前预测可附加 `marketbench.preregistration freeze` 生成的预注册 JSON。预测输入的全部 `experiment_id` 必须与记录一致；预测包保存原文件与 SHA-256，回流包继续保留并复核。记录的本机冻结时间、摘要及实验 ID 只证明本地文件一致性，正式上线先后还须外部时间记录。无预注册文件的历史预测包仍按原有格式读取。

## 当前来源状态

公开任务各使用自己的官方文件、标签及统计单位，详见 `GET /api/benchmarks` 和对应报告。企业真实联合数据目前未提供；本地数据库中的实验和图片记录均为演示或合成验证，不能作为目标业务模型训练样本。

二分类独立评测要求预测 CSV 与标签 CSV 的 `id` 集合完全一致且各自唯一；预测概率在 `[0,1]`，标签为 `0/1`。营销排序评测要求每个 `id` 有一个 `A/B` 选择及两方案各自的非负曝光、点击整数，曝光大于零、点击不超过曝光。原始两文件、SHA-256 与计算报告保存在 `evaluations` 表。文件内容与模型训练逻辑分离；来源、预测冻结时点及统计单位仍由外部清单证明。

五级意向评测要求预测 CSV 提供 `id,p1,p2,p3,p4,p5`，真人计数 CSV 提供同 ID 的 `count_1`～`count_5`；每个 ID 应对应同一商品及营销刺激，概率和为 1、真人计数至少一份。系统只验证字段与数值，刺激实际一致性、真人来源和分区由外部清单证明。

二元随机处理策略评测要求冻结预测 CSV 为 `id,choice`，其中 `choice=1` 表示处理；独立标签 CSV 为 `id,treatment,outcome,propensity`，`treatment` 和 `outcome` 是 0/1，`propensity` 是该分析样本内被分配到处理组的已知概率，严格介于 0 与 1。两个文件必须有完全相同且唯一的随机化单位 ID。入口计算逆概率加权策略价值、全部对照／全部处理基线及消费者级区间；随机化、分配概率来源、冻结时点与样本选择须在外部研究记录中核对。
