"""Single entry point and dataset registry for independent benchmark tasks."""

from .baseline import evaluate as evaluate_uci
from .creative import evaluate as evaluate_upworthy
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
}
