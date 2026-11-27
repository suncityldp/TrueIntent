# CreativeRanking 数据可得性核查

日期：2026-11-28

任务：取得能够同时关联商品、创意图片、曝光和点击的原始材料，再按商品隔离训练与测试，评估同商品图片点击排序。

## 核查结果

- [论文官方代码仓库](https://github.com/alimama-creative/A_Hybrid_Bandit_Model_with_Visual_Priors_for_Creative_Ranking)仍说明需要从天池下载 `images.zip` 与 `list.zip`，并未在代码仓库内提供这两份原始数据。
- 仓库指向的[天池旧数据集详情](https://tianchi.aliyun.com/dataset/dataDetail?dataId=93585)在本机浏览器中跳转到数据集首页；在首页输入 `CreativeRanking` 搜索，结果显示 `No Data`。
- 当前工作区没有 CreativeRanking 原始图片与列表文件，因此尚不能核验图片和曝光点击的对应关系，也不能冻结商品隔离留出集。

结论：CreativeRanking 图片排序评测当前为 `BLOCKED`。需要取得带来源和版本信息的原始 `images.zip`、`list.zip`，核查字段、图片可读性与许可后再建立评测。不能用同名但来源不明的副本替代正式数据。
