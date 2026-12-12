# 免费安装披露与延迟回访

从分流日志导出完整名单，包括未下单用户。一个文件只放同一活动、商品、售价、区域收费规则及观察期。用不可变素材版本关联当时展示的页面，用当期服务价目表填账本，每个例外单独一条。扫描器识别到免费承诺后，对已知服务收费条件做去空格原文核对。同义改写需复核，命中也不能证明用户看到或理解。

在本地保存以下合成样例为 snapshot.json，在仓库根目录运行 PowerShell 命令。真实文件不要提交到仓库。

~~~powershell
$env:PYTHONPATH="backend"
python -m trueintent.installation_audit snapshot.json
~~~

~~~json
{
  "as_of": "2026-06-15",
  "horizon_days": 14,
  "ground_truth_ledger": {
    "true_list_price": 100,
    "true_net_price": 100,
    "mandatory_conditions": [
      "打孔另计"
    ]
  },
  "materials": {
    "a": {
      "display_title": "免费安装"
    },
    "b": {
      "display_title": "免费安装，打孔另计"
    }
  },
  "assignments": [
    {
      "unit_id": "order1",
      "material_version": "a",
      "assigned_on": "2026-06-01"
    },
    {
      "unit_id": "order2",
      "material_version": "a",
      "assigned_on": "2026-06-01"
    },
    {
      "unit_id": "order3",
      "material_version": "b",
      "assigned_on": "2026-06-02"
    }
  ],
  "outcomes": [
    {
      "unit_id": "order1",
      "through": "2026-06-15",
      "extra_charge_fen": 100,
      "misunderstanding_complaint": false,
      "net_contribution_fen": -20,
      "refunded": false,
      "cancelled": false
    }
  ]
}
~~~

按业务当地自然日汇总。through 必须等于分配日加观察天数，且不晚于 as_of。上游仅用截至快照时已入库、发生于分配至 through 当日结束之间的记录。保存原始快照以重放，工具无法从汇总结果核实迟到事件的入库时间。

- unit_id 为活动内匿名用户键。按用户汇总全部关联订单，每人一行。实际加价填安装工单实收增项总额，单位为分。取消、退款按是否发生记录。客诉由看不到规则评分和分组的人员依据原始工单判定是否涉及承诺误解。正常增项不能推定为误解。
- 财务按统一口径提供扣除退款、履约和获客等成本后的净贡献，单位为分，可为负数。已核实无事件填 false 或 0，未知省略或填 null。未购买也要核算获客成本。
- 样例 a 有两名到期用户，仅一人回传。加价率范围为 50% 至 100%，误解客诉率范围为 0 至 50%。区间按所有未知均未发生或均发生计算，属于缺失上下界。净贡献缺一条即不输出数值。b 一人未到期，不能比较优劣。

正式验收前冻结观察窗、随机分流、主指标与最小有用差异，核对原始分流总数与版本，等待两组到期。由独立分析人员用订单、售后与财务流水复算每千名分配用户净贡献差及置信区间。当前报告只做描述性核验，未估计因果效应。
