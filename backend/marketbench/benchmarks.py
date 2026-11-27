"""Single entry point and dataset registry for independent benchmark tasks."""

from .baseline import evaluate as evaluate_uci
from .creative import evaluate as evaluate_upworthy
from .intent import evaluate as evaluate_taobao_intent
from .persona import evaluate as evaluate_twin_persona
from .uplift import evaluate as evaluate_hillstrom


REGISTRY = {
    "uci": {
        "dataset_id": "uci-online-shoppers",
        "benchmark": "ConversionBench",
        "source_url": "https://archive.ics.uci.edu/dataset/468/online",
        "download_url": "https://archive.ics.uci.edu/static/public/468/online%2Bshoppers%2Bpurchasing%2Bintention%2Bdataset.zip",
        "source_version": "UCI dataset 468",
        "license": "CC BY 4.0",
        "measurement_unit": "购物会话",
        "label_definition": "Revenue：会话是否购买",
        "supported_tasks": ["购物会话购买预测"],
        "feature_availability": "仅使用会话入口背景字段；排除浏览过程变量与 PageValues",
        "report_filename": "uci-baseline.json",
        "evaluate": evaluate_uci,
    },
    "upworthy": {
        "dataset_id": "upworthy-exploratory",
        "benchmark": "CreativeBench",
        "source_url": "https://upworthy.natematias.com/about-the-archive",
        "download_url": "https://osf.io/download/3vqmp/",
        "source_version": "upworthy-archive-exploratory-packages-03.12.2020.csv",
        "license": "CC BY 4.0",
        "measurement_unit": "原始标题实验及同图方案",
        "label_definition": "clicks / impressions：方案观测点击率",
        "supported_tasks": ["同图标题效果排序"],
        "feature_availability": "训练只使用标题文字，标签与实验分组不进入模型输入",
        "report_filename": "upworthy-exploratory-baseline.json",
        "evaluate": evaluate_upworthy,
    },
    "hillstrom": {
        "dataset_id": "hillstrom-email-test",
        "benchmark": "UpliftBench",
        "source_url": "https://www.uplift-modeling.com/en/v0.3.0/api/datasets/fetch_hillstrom.html",
        "download_url": "https://hillstorm1.s3.us-east-2.amazonaws.com/hillstorm_no_indices.csv.gz",
        "source_version": "hillstorm_no_indices.csv.gz",
        "license": "待核实",
        "measurement_unit": "随机分配的消费者",
        "label_definition": "conversion：邮件发送后两周内是否购买",
        "supported_tasks": ["随机实验效果估计", "营销策略价值"],
        "feature_availability": "仅使用邮件发送前的八项历史客户属性",
        "report_filename": "hillstrom-uplift-baseline.json",
        "evaluate": evaluate_hillstrom,
    },
    "taobao-intent": {
        "dataset_id": "taobao-serendipity-survey",
        "benchmark": "IntentBench",
        "source_url": "https://github.com/greenblue96/Taobao-Serendipity-Dataset",
        "download_url": "https://raw.githubusercontent.com/greenblue96/Taobao-Serendipity-Dataset/master/umap2020_TSD_Wang.csv",
        "source_version": "umap2020_TSD_Wang.csv (master; checksum in report)",
        "license": "研究用途；来源要求署名，限制再分发和未经许可的商业使用",
        "measurement_unit": "独立用户收到一条商品推荐后的调查及行为",
        "label_definition": "Clicked：记录的推荐点击；Purchased：调查后当天购买或加购的合并标签",
        "supported_tasks": ["真实自报购买意向与点击的关联"],
        "feature_availability": "使用收到推荐后填写的九项量表；不是营销上线前可用特征",
        "report_filename": "taobao-intent-baseline.json",
        "evaluate": evaluate_taobao_intent,
    },
    "twin-persona": {
        "dataset_id": "twin-2k-500-human-retest",
        "benchmark": "PersonaBench",
        "source_url": "https://huggingface.co/datasets/LLM-Digital-Twin/Twin-2K-500",
        "download_url": "https://huggingface.co/datasets/LLM-Digital-Twin/Twin-2K-500/tree/main/question_catalog_and_human_response_csv",
        "source_version": "question catalog and human response CSV at ae844ad; individual file checksums in report",
        "license": "CC BY 4.0",
        "measurement_unit": "独立问卷参与者与重复选择题",
        "label_definition": "第四轮 MC/Matrix 选择题的真人回答",
        "supported_tasks": ["真人重测基线", "消费者画像回答预测参照"],
        "feature_availability": "只用本人早期同题回答；第四轮标签及训练人群题目众数不进入本人输入",
        "report_filename": "twin-persona-baseline.json",
        "evaluate": evaluate_twin_persona,
    },
}
