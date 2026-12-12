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

## 按名单生成两组

先将符合参与条件的匿名用户冻结为 eligible.json，使用稳定用户键，不按点击或订单分配。生产实验在看结果前随机生成并保存种子，冻结实验 ID、名单、素材版本、收费账本及观察期。示例种子仅用于演示。

~~~json
{
  "plan": {
    "experiment_id": "install-pilot-01",
    "seed": "example-only",
    "control": "a",
    "treatment": "b"
  },
  "eligible": [
    {
      "unit_id": "user1",
      "assigned_on": "2026-06-01"
    },
    {
      "unit_id": "user2",
      "assigned_on": "2026-06-01"
    },
    {
      "unit_id": "user3",
      "assigned_on": "2026-06-01"
    },
    {
      "unit_id": "user4",
      "assigned_on": "2026-06-01"
    }
  ]
}
~~~

~~~powershell
$env:PYTHONPATH="backend"
python -m trueintent.installation_audit --allocate eligible.json
python -m trueintent.installation_audit snapshot.json --roster eligible.json
~~~

第一条命令在本地输出 plan 和 assignments，交由活动系统执行。每人通过实验 ID、种子和用户键的 SHA-256 第一字节奇偶分组，各有一半概率，人数不强制相等。第二条命令用于回访，请将实际分配日志和 plan 填入上面的快照，替换示例名单及结果，保留全部未购买用户。不能用生成的计划替代实际触达日志。

提供独立保存的原名单时，程序会拒绝名单缺失、换组、日期改动或计划不符。仅提供 plan 时检查分组一致性，无法检出整行丢失。至少 50 人时给出分组人数偏离均分的双侧正态近似 p 值。空组或异常比例应先排查分流与日志。核对通过也不能证明页面已展示。

## 公开数据复算

[聚合结果](../reports/appliance-split.json) · [运行脚本](../scripts/replay_appliance_split.py)

~~~powershell
$env:PYTHONPATH="backend"
python scripts/replay_appliance_split.py data
~~~

按仓库既有 SHA-256 核对 data/rees46/electronics-events.csv.gz 和 data/hillstrom/hillstrom.csv。两组购买率差使用 Newcombe 95% 区间，区间含零则保留未决。

| 检验 | 对照 | 比较组 | 差值及区间，百分点 |
|---|---:|---:|---:|
| [REES46 家电 A/A](../reports/REES46-电子家电事件转化基线.md)，种子 0 | 237/10,325 | 258/10,232 | +0.226 [−0.194, +0.647] |
| [Hillstrom 原始随机分组](../reports/Hillstrom-首轮评测.md)，男装邮件对比不发邮件 | 122/21,306 | 267/21,307 | +0.681 [+0.501, +0.864] |

REES46 在文件内首次浏览 appliances. 前缀商品时入组，按用户统计随后 14×24 小时内任一家电购买，排除同时刻购买，包含窗口终点。以全文件最后事件为截止，1,817 人窗口尚未结束，20,557 人到期，495 人购买。对相同记录按种子 0 至 99 重分组，没有改变展示。仅第 16 号种子的区间排除零。重复利用同一批用户，不能将一次误报比例外推至线上。

Hillstrom 使用已有邮件分组及两周转化标签，方向与仓库既有结果一致。该例仅验证统计计算，不验证家电安装文案、退款预测或选优能力。
