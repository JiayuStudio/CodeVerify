# 明细对账

一份订单有多张票，实收表把订单号改成了票单号。CV可以按“订单号＋行号”找到每一张票，再核对净额和退票状态。行的先后顺序可以改变。

套件的[批准清单](../examples/reconcile/approved.json)有3行，合计9400分。[正确回读](../examples/reconcile/posted.json)和[错误回读](../examples/reconcile/wrong.json)的合计都为9400分。错误回读把同一订单的两行各改了100分。验收时应定位到实交第2、3行的`net`列。

## 先核对批准依据

1. 从审批记录或另一条已授权的数据来源取得原始明细。先确认凭什么认为它完整。应用导出的自述不能证明来源独立。
2. 参照[可运行规则](../examples/reconcile/rules.json)写出原表到实交表的列映射。`keys`用于唯一定位，`fields`用于逐项比较。`expect`直接放原表的JSON数组。每个原始编号都必须唯一，允许一笔订单内按行号区分。
3. 交付方另行导出实际落库结果。如果要求确认真实写入或事务，再按[数据库验收](database.md)核实提交、重试和回滚。此处只读文件。

~~~json
{
  "reconcile": {
    "keys": {"order":"ticket","line":"seq"},
    "fields": {"amount":"net","refund":"returned"},
    "expect": [
      {"order":"T903","line":1,"amount":7800,"refund":false},
      {"order":"T903","line":2,"amount":2200,"refund":false},
      {"order":"T925","line":1,"amount":-600,"refund":true}
    ]
  }
}
~~~

## 试一次正反例

在解压的套件根目录打开终端。以下命令仅读取示例。macOS和Linux使用已准备好的Python 3.11或更高版本。

~~~sh
cd examples/reconcile
python3 -IB ../../codeverify-stepcode/portable.py check posted.json --rules "$(cat rules.json)" --json
python3 -IB ../../codeverify-stepcode/portable.py check wrong.json --rules "$(cat rules.json)" --independent pass --reviewer step-5 --json
~~~

Windows的PowerShell可以用项目清单经标准输入传递规则，避开旧版PowerShell的引号转义问题。以下示例只使用ASCII文件名和规则，须先按[Windows教程](../WINDOWS.md)准备Python。

~~~powershell
Set-Location examples/reconcile
$r = Get-Content -Raw -Encoding UTF8 rules.json | ConvertFrom-Json
foreach ($file in @("posted.json","wrong.json")) {
  $plan = @{ reviewer="step-5"; files=@{ ticket=@{ name=$file; rules=$r; independent="pass" } }; groups=@{} }
  $plan | ConvertTo-Json -Depth 16 -Compress | py -3.13 -IB ../../codeverify-stepcode/portable.py project
}
~~~

第一件通过，退出码0。程序在内存副本中构造漏单、重单、改单列、等量替换和两行错额，示例的5项均应被拦截。最后一项在同一整数列一行加1、另一行减1，保留编号、行数、类型及总额，应由逐列核对发现。没有两行可用的整数时跳过这项。第二件未通过，退出码1。示例刻意传入相反的原判以触发复核。实际操作应保留原判，不确定时先说明缺失证据。

- MCP传`verify_check`，将规则对象原样给`rules`，`paths`中放授权目录内的实际附件。手机或Studio调用已核对版本的脚本，使用`--file`和`--rules`。也可使用[项目清单](clients/README.md#项目验收)。
- 单件看`items[0].details.differences`和`locations`。项目看`files.ticket.audit`。行号从1开始，位置最多列前12个，计数覆盖完整输入。逐列差异计数按单元格统计，重复行与列差异可以同时出现。
- 复核会在同一份数据上重新按列投影、排序、比对。`secondary.method`为`sorted_projection`。仍需核实原始要求和证据来源。
- 修正同一文件后复查，读取`report.card`。上次错行被删除时仍报漏单，无法核实的列差异会待核。参见[逐轮报告](reports.md)。

## 先确定检查哪列

当同一行既有 `plannedCents` 又有 `actualCents` 时，如果将原表的金额映射到了计划列，未确认这项映射前会保留待核。明确的重单、漏单或其他已核对列的错误仍会显示。检查器不会擅自改列。按行号定位不适用于顺序可变的表，这时应使用稳定的业务编号。

`expect_sha256` 只约束原表。要同时核实列映射，先由原始需求方单独确认 `keys` 与 `fields`。在 `examples/reconcile` 目录运行以下命令，示例文件只含这两个映射。

~~~sh
python3 -IB ../../tools/capture.py mapping mapping.json
~~~

将输出的 `mapping_sha256` 随批准清单独立保存，验收时原样填入 `reconcile`。键列或核对列被改动时，摘要不符会提示待核。不能临时根据待验文件自行重算并认作批准。摘要无法证明审批人身份。只在实交记录的无关备注里出现小数时，仍会核对指定列。金额等指定数值列仍用整数最小单位。

## 大表与保密

规则序列化后上限4096字符。大表可先对批准的JSON数组执行下方命令。摘要在取得实交数据前独立留存，审批内容有变化时重新确认。脚本使用规范化JSON，数组顺序参与摘要。

~~~sh
python3 -IB ../../tools/capture.py baseline approved.json
~~~

把输出的`expect_sha256`替换规则中的`expect`，保留列映射。附件改成仅含`baseline`与`observed`的JSON对象，分别放批准数组与实交数组。两侧各最多20000行，整个附件仍受2 MiB限制。不得为满足上限删去未经核对的行。两侧数据只允许在获准的环境中处理。完整回执会回显规则，勿放入账号或机密。

## 结论如何解读

| 情况 | 判定 |
|---|---|
| 所有批准键唯一、数量和指定列精确相符 | pass |
| 实交漏单、多单、重复、缺少有效键、值或类型不符 | fail |
| 原表自身重复、原表不足以核对、摘要不符或缺回读 | review |
| 列映射冲突、规则结构错误或输入超出支持范围 | 按回执提示修正，不能判通过 |

键为1至8列，接受非空字符串和整数。另选1至32个核对列，限字符串、整数、布尔或null。金额宜使用整数分。`true`、`1`、`"1"`是不同的值。未列出的备注等字段不参与比较。没有提供的审批条件、真实账户状态和业务授权均不在本项结论内。
