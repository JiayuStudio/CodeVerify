# JIAYU CodeVerify

**Step Code 与 Codex 的本地验收插件** · [MIT 开源](LICENSE) · macOS · Python 3.11+ · v0.9.1

代码能运行，生成的账单却可能少收一半。JIAYU CodeVerify 让模型先独立验收，再按调用方传入的条件检查已授权的成品。检查器返回差异和测量值，由模型决定要不要改、改完再复测。

[下载双端安装套件](https://github.com/JiayuStudio/CodeVerify/releases) · [安装和授权](INSTALL.md) · [Step Code 插件源](MARKETPLACE.md)

## 账单算对了，就一定收齐了吗？

假设合同约定每半小时 80 元，助手误传了 40 元。按 40 元生成的账单可以通过算术检查。现在可用独立提供的 `source_rates` 对照六项计费参数，再用 `source_records` 对照每个起止时间出现的次数。检查器会回显收到的 `rules`，分别标明两项核对结果。没有原件时，金额复算通过也不能证明费率正确或订单齐全。

在套件根目录复测[六笔订单](sessions.csv)和[计费条件](examples/billing-rules.json)。

~~~sh
python3 -IB codeverify-stepcode/portable.py check examples/after.json --rules "$(cat examples/billing-rules.json)" --json
~~~

## 新版能复核哪些问题？

| 交付要求 | 实际测量 | 如何处理 |
| --- | --- | --- |
| 两个四面体必须分开 | 一个顶点恰好接触另一个面 | 核对投影间隙和边与实体的接触 |
| 小球回放要逐次记录撞墙 | 2.125 秒撞到左墙，回放漏了这次 | 返回第一个不一致的事件和时间 |
| 按约定接口交付 | 函数签名、JSON 类型或 PCM 帧数发生变化 | 指定原条件后逐项核对 |

逐项复核分开报告对象是否合格（`object_status`）、逐项原判是否正确（`original_accuracy`）和逐项复审是否正确（`final_accuracy`）。综合状态仍会保留独立审核的失败项。

审核型号由调用方声明，插件无法认证。Step 5 支持按固定编号交叉检查装配与碰撞。Sol、Terra、Luna 也支持冲突复验。Astra 和身份未确认的审核者保留原判，只附加证据。[查看输入格式与限制](codeverify-stepcode/skills/codeverify-lab/SKILL.md)。

### Step 5 的 96 道新题

按答案内容统计，独立判断答对 62 道（64.58%），读取测量并复审后答对 96 道（100%），**净增 35.42 个百分点**。总 token 增加 20.19%。预设的严格编号与按内容统计有差异。只涉及两个合成题型，包含额外一次复审，不代表日常项目普遍收益。

[查看逐题数据、计分差异与复现办法](benchmarks/README.md) · [上一版原理视频](https://github.com/JiayuStudio/CodeVerify/releases/download/v0.5.1-rc.4/Step5-CodeVerify-zh-CN.mp4)

## 一份能打开的账单，为什么少了 680 元？

在一次 Step 5 实测里，助手中途把每半小时 80 元写成了 40 元。生成的账单能打开，数字也能相加。把同一份文件交给 CodeVerify，传入不同的检查条件，结果就不同。

| 交给插件的内容 | 实际结果 |
| --- | --- |
| [修正前的账单](examples/before.json)，只查 JSON 格式 | 通过。文件可以解析 |
| 同一份账单，按原话核对单价、最低时长和夜间计费规则 | 发现差异。6 笔都算少了，合计 680 元，应为 1,360 元 |
| 助手修正程序后[重新生成的账单](examples/after.json)，用原条件再查 | 通过。6 笔金额均相符 |

[用仓库里的两份模拟数据复现](ARCHITECTURE.md#复现一次格式通过业务失败)。这次的两组最终金额都正确，插件的作用可以从中途发现的错误和复查记录里看到。

## 在后台做了什么

1. **提取要求。** [Skill](codeverify-stepcode/skills/codeverify-lab/SKILL.md) 提醒 Agent 从原始需求里取出尺寸、计费规则或通关目标。
2. **读取成品。** Agent 通过 MCP 调用 [verify_check](codeverify-stepcode/portable.py)，传入文件路径和条件。本地 Python 程序在授权范围内读取文件，独立计算结果。
3. **带着差异复查。** Agent 收到通过、失败、待复核或未覆盖的结果。修改文件后要重新检查。用户可以在工具记录里看到本次传了什么、查了什么。

![从原始需求到检查结果和返工的流程图](diagrams/runtime.png)

[流程图矢量原图](diagrams/runtime.svg)　·　[按源码读算法与调用过程](ARCHITECTURE.md)　·　[插件源码](codeverify-stepcode/)

## 验收边界

- **软件**　能按传入的计费规则核对账单金额。若漏传条件，单看格式可能漏掉计费错误。
- **3D 模型**　可以查尺寸与部分网格问题。车身比例、造型是否像跑车、能否直接打印，需要另行验收。
- **游戏**　可以给出部分推箱子关卡的走法。搜索达到上限会返回待复核，界面和操作仍需试玩。

[三组原始提示词与实测](TESTS.md)分别记录了 Step 5 开关插件各一次的结果。是否发起检查、是否正确传入条件、是否返工取决于 Agent。插件不监听每次保存，也不自动改写项目。

## 参与开发

- [安装、运行测试与生成导入包](codeverify-stepcode/README.md)
- [用两份模拟账单复现一次失败和复查](ARCHITECTURE.md#复现一次格式通过业务失败)
- [生成完整套件与核对发行文件](RELEASING.md)
- [报告问题或建议](https://github.com/JiayuStudio/CodeVerify/issues) 时请用脱敏的小样，附上插件版本、预期值和实际结果。

## 来源与许可

本项目由 JIAYU STUDIO 独立维护，源自 [StepX Neo 研究所的 0.5.1-rc.4 版本](https://github.com/JiayuStudio/stepx-neo-lab/tree/codeverify-v0.5.1-rc.4/guides/step-code-codeverify)。后续源码、版本和问题跟踪以本仓库为准。

JIAYU STUDIO 原创且有权授权的代码和脚本按 [MIT 许可](LICENSE) 提供，另有声明的文件除外。文档、图示、视频、声音、品牌和第三方内容保留各自权利。
