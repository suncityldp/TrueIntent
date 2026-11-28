# CreativeRanking 数据可得性核查

日期：2026-11-28

目标：取得商品、创意图片、曝光和点击的对应数据，按商品隔离开发与测试，并评估同商品图片点击排序。

## 来源与已取得材料

- [作者官方代码仓库](https://github.com/alimama-creative/A_Hybrid_Bandit_Model_with_Visual_Priors_for_Creative_Ranking)仍指向[天池旧数据集](https://tianchi.aliyun.com/dataset/dataDetail?dataId=93585)下载 `images.zip` 和 `list.zip`。旧详情页在本机跳转到首页，站内搜索没有找到同名数据集。
- 发现第三方 [Hugging Face 镜像](https://huggingface.co/datasets/Evan12/CreativeRanking/tree/main)。其 `list.zip` 已下载至 J 盘，109,755,337 字节，SHA-256 `eb27800b21e01f6be5976bd00d45caffaa459a582c2f53e3413f993d8935efba`，与[镜像文件页](https://huggingface.co/datasets/Evan12/CreativeRanking/blob/main/list.zip)公布值一致。镜像未给出与天池原版文件的哈希对照，来源等同性尚未证实。
- 镜像的 [images.zip](https://huggingface.co/datasets/Evan12/CreativeRanking/blob/main/images.zip) 为 115,644,329,483 字节；未下载整包。通过 HTTP Range 只读取 ZIP64 尾部与中央目录，目录范围为 `115494243960-115644329384`，共 150,085,425 字节，目录 SHA-256 `a70cfa0925d1b9139b24b120eb94ff87a989c35d4ed3c1c81748a5c7860cfb6e`。请求时 CDN ETag 为 `469ceb8b87019728a938d41c3aaa619750bd8241f275515836d7fa3386320c3a`。

## 列表与图片目录核查

作者代码的 `CreativeRanking/VAM/train.py` 将五列制表符字段解释为商品 ID、图片名、日期序号、曝光数、点击数；本地脚本按该契约检查。[列表核查机器结果](CreativeRanking-镜像列表核查.json)与[图片目录核查机器结果](CreativeRanking-镜像图片目录核查.json)可复算。

| 切分 | 记录行数 | 商品数 | 曝光 | 点击 | 无效行 | 图片目录缺失行 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 训练 | 9,718,149 | 300,242 | 133,523,569 | 3,909,637 | 0 | 0 |
| 验证 | 3,163,215 | 100,240 | 41,118,504 | 1,200,913 | 0 | 0 |
| 测试 | 3,180,146 | 100,345 | 40,278,143 | 1,194,326 | 0 | 0 |

- 三组商品 ID 两两交集均为 0。每组日期序号为 0—14；未发现字段数错误、负计数、点击大于曝光或非 PNG 图片名。
- 图片中央目录含 1,204,988 个互不重复的 PNG 名称；三份列表引用的图片名全部命中。
- 图片名并不随商品切分完全隔离：训练与验证交集 3,753 张，训练与测试 4,075 张，验证与测试 1,255 张。训练视觉模型或计算图片特征后做独立测试时，须从留出集排除在开发集出现过的图片，避免同一图片进入两侧。
- ZIP 内 `list/test_data_list.txt` 的未压缩 SHA-256 为 `fb551e6b2b6554caec483ffae9528cc7774e9965fd950a3d3d5c5b25ca90e11b`，与镜像另行发布的 [test_data_list.txt](https://huggingface.co/datasets/Evan12/CreativeRanking/blob/main/test_data_list.txt) 公布值一致。
- 从测试列表第一张图片 `b1e4ccd8967330225de682c84e748204.png` 对应的 ZIP 范围读取 90,824 字节压缩数据；解压后为 256 × 256 RGB PNG，CRC32 与 ZIP 目录一致。此项只验证了一个图片样本，不能代表整包图片均可读。

## 当前判断

镜像列表可用于**来源标明的探索性研究**；商品隔离和列表到图片目录的关联已核查，图片跨切分复用已量化。已在排除复用图片后冻结 30 个商品、90 张图片并运行一次零样本视觉排序；结果见[图片排序探索实验](CreativeRanking-图片排序探索实验.md)。正式评测仍缺更大规模的图片可读性与排序验证、投放机制分析，以及镜像与作者原版数据的来源对照。镜像自述的许可也未与原版资料核对，因此当前不把它标记为官方原始数据或正式任务完成。

复算：在项目根目录运行 `.venv\Scripts\python.exe -m scripts.audit_creative_ranking_list` 和 `.venv\Scripts\python.exe -m scripts.audit_creative_ranking_images_index`。第二项依赖上述 Range 下载得到的 `data/creative-ranking/images-index.bin`，不要求下载 116 GB 整包。
