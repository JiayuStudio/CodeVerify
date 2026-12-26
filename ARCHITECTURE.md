# 从 Step 5 的一次工具调用到一份验收结果

## 1.0.0 用可重放的验证改进交付

- [quality](codeverify-stepcode/cv_checks/quality.py) 核对批准需求摘要与候选集合，分别返回原稿、建议与仍需核验的条件。检查与取件都沿用授权入口，无需联网、模型权重或新增数学库。
- [allocation](codeverify-stepcode/cv_checks/allocation.py) 在整数约束内计算，先用支配消除、资源界与投影缩小搜索范围，再用整数下界剪枝。可行解、已证明最优与尚未完成区分报告。
- [dispatch](codeverify-stepcode/cv_checks/dispatch.py) 求解带上下限的分层配额。用带势函数的最小费用流，整数权重严格分开主次目标。[dispatch_proof](codeverify-stepcode/cv_checks/dispatch_proof.py) 重新读取给定报价、旧表与上下限，直接复核可行解及全局下界，或核实容量割集。验证时无需访问求解图。
- [arithmetic](codeverify-stepcode/cv_checks/arithmetic.py) 只解释受限整数表达式。[boundaries](codeverify-stepcode/cv_checks/boundaries.py) 定位组合分支和取整临界点。[search](codeverify-stepcode/cv_checks/search.py) 根据批准的样例、范围和增量筛选候选，标明覆盖边界。
- [equivalence](codeverify-stepcode/cv_checks/equivalence.py) 仅在有获准计算基准时做全域对照。[affine_bounds](codeverify-stepcode/cv_checks/affine_bounds.py) 对每个子区间共享符号项，在确定分支和已定义运算上推导差值上下界。覆盖不全、基准错误均不会据此通过。
- [contrast](codeverify-stepcode/cv_checks/contrast.py) 比较缺证下的两种假设，不改观测。[decisions](codeverify-stepcode/cv_checks/decisions.py) 重算原始判定表，按原编号核验。未知编号不猜映射。
- [handoff](codeverify-stepcode/cv_checks/handoff.py) 先按批准清单预览，再按明确选择复算和读回。暂缓或冲突未解时禁止整批取件。回执不代替文件落地、对外发送或审批。参见[接口与示例](docs/quality.md)。

## 0.15.0 从原始要求到逐案回执

[入口](codeverify-stepcode/portable.py)先按目录授权和文件类型读取。办公原件由[受限读取器](codeverify-stepcode/cv_checks/office_readback.py)解析，浏览器、运行时和全片质检等使用经授权另行采集的记录。MCP不执行被验附件。[专项分派](codeverify-stepcode/cv_checks/domains.py)区分[运行和交付](codeverify-stepcode/cv_checks/field_ops.py)、[业务关联](codeverify-stepcode/cv_checks/field_business.py)及[文档、媒体和游戏](codeverify-stepcode/cv_checks/field_assets.py)。

[证据关联](codeverify-stepcode/cv_checks/trace.py)把原始需求映射到检查项，核对约定的证据摘要和第二份读数，按相同领域和条件追踪上版缺项及变化。E1、E2、E3描述来源与绑定强度，不能证明出具人的身份。组合反例对内存副本引入最多三个改动，未覆盖的分支保留待核。

[批次入口](codeverify-stepcode/cv_checks/audit_set.py)检查批准清单摘要和记录编号，再逐项验收。原判保留在各项`independent`。冲突时在同一快照上重新运行可执行的检查，`case_index`区分全部冲突和可重现的冲突。[字段及限制](docs/field-audit.md)｜[分端操作](docs/clients/README.md#三件交付复验)。

## 0.14.3 逐行核对与冲突复验

当某个需求编号的检查路径与批准绑定冲突时，先记录该条件尚未执行，再汇总其他编号。精简回执沿用同一份证据，避免把未检查解释为字段不存在。

[需求清单](codeverify-stepcode/cv_checks/requirements.py)按类型和值分组，一对一消耗批准位置。明细差异只在失败时生成。条件与独立批准项内容冲突时，停止该项的成品归因。其他需求仍继续检查。

[明细核对](codeverify-stepcode/cv_checks/reconcile.py)先确认独立批准清单。按一列或多列建立唯一索引，逐行比对每个声明字段及类型，再回查遗漏项。输入无歧义时，常规检查的预期时间与明细数和列数的乘积成正比。冲突时可在同一快照上重新按类型保留的列投影排序，避免复用第一次索引结论。两个方法共享源文件与要求，无法证明来源真实。

[反例检查](codeverify-stepcode/cv_checks/audit_core.py)在限定数量内分散选择变化位置，复制受影响的分支。可确定依赖的检查仅重算相关部分，数据库的批准计划限本轮使用。真正复核时重新核对同一份完整快照。图纸专项见[CAD实现](codeverify-stepcode/cv_checks/cad.py)，DXF用公差内的一一配对，STEP跳过已确认分离的交集运算。几何无法可靠判断时保留复核。

[项目精简输出](codeverify-stepcode/cv_checks/assurance.py)保留源意见independent、evidence、实测位bit和复核结果。evidence_source单独记录来自附件还是提交的记录。大项目汇总仍计算全量数量，超过2048项时不记录跨轮快照。

## 0.13.1 逐轮汇报

cv_checks/report.py只处理已生成的结果。按授权目录内的文件路径、版本、规则和分组对齐前后回执，未通过变为通过且文件摘要变化才列为修复。cv_checks/timeline.py只从显式输入读取回执并输出HTML。参见[逐轮报告](docs/reports.md)。

## 0.13.0 反例与交叉验证

授权与单文件快照沿用原入口。audit通过[assurance.py](codeverify-stepcode/cv_checks/assurance.py)验证条件和可选基线摘要，由[artifacts.py](codeverify-stepcode/cv_checks/artifacts.py)提取观测值。领域检查器只处理内存数据。[反例引擎](codeverify-stepcode/cv_checks/audit_core.py)在原件无失败时，对副本按领域逐项注入变化，重新运行相同条件。无法验证的反例不计入拦截。来源记录和实际交付物分开标识。双来源差异进入交叉核对记录，同快照复跑仅说明结果能否复现。

只在进程内复用相同文件内容及条件的已通过专项，复验绕过缓存。授权、读盘检查、原判合并及分组均不复用。附件和规则不能选择运行任意命令。[采集器和证明器](docs/audit.md)是单独显式调用的桌面工具。L5仅标在固定模型的证明记录中。

## 0.11.0-beta.3 项目清单与专项复核

验收方先依据需求固定文件 ID、规则和每组的依赖，再把[项目清单](docs/clients/README.md#项目验收)交给独立命令行入口。桌面用 `portable.py project`，手机脚本用 `--project -`，清单从标准输入传入。MCP 仍然只读授权目录内的单件文件。不要直接使用待验包内附带的验收标准。

[项目检查器](codeverify-stepcode/cv_checks/delivery.py)逐件生成技术判定，再按明确列出的文件 ID 汇总各组。首判、证据和实测有出入时要核实原规则与原件。没有覆盖的要求不能通过汇总自动转为合格。可用原始项目单填写 expected_groups，和实际交付记录 groups 逐组比较遗漏或多余的引用。未提供原始项目单时，不作引用完整性保证。

- [图层检查](codeverify-stepcode/portable.py)先按 EXIF 校正方向，在原始分辨率检测非透明像素的坐标。全透明图保留待复核。依赖不可用时不能据此判断图像损坏。
- [音频与 Python 专项](codeverify-stepcode/cv_checks/contracts.py)可选逐声道检测 PCM 全轨数字静音，或将受支持的单一返回表达式与标准半帧进位公式逐值比对。后一项只适用于参数 ms 和仅限关键字传入的 rate，不导入或执行待验脚本。

## 0.10.0 CAD 专项

[CAD 检查器](codeverify-stepcode/cv_checks/cad.py)从已授权快照复制单个文件至临时目录。macOS 子进程限制网络、写入路径和用户目录读取，设有时间及输出上限。DWG 由独立安装的 dwg2dxf 转换。DXF 使用 ezdxf 展开图块，几何按双向端点、逐坐标公差和二分图一一匹配。STEP 使用 Open CASCADE 读取实体和计算交集。解析超时、转换失败和缺失依赖都不放行。

### CAD 图块与实体

对授权目录的 .dxf、.dwg、.step、.stp 逐件复核。读取 verify_capabilities 的 cad 字段。只从原始要求和获准原件提供 rules.cad，不从交付物反推。省略条件只测量，review 保留待核。ZIP 校验不含内部图纸。单件上限 16 MiB，规则序列化后最多 4096 字符。

- DXF 示例为 `{"cad":{"blocks":{"VALVE":1,"PUMP":1},"entities":{"LINE":5,"CIRCLE":1},"no_text":true,"circles":[[25,0,5]],"tolerance_mm":0.01}}`。blocks 核对模型空间全部顶层插入名和次数，entities 核对展开后全部图元类型和次数。no_text 禁止可识别的文本和属性。以原件限定图元种类、数量和坐标排查残框，不能凭矩形形状断定它是边框。
- 原图和结果图分别检查。在图块坐标系一致、已知单位且原图仅含受支持的干净线圆弧时，可从原件 details.geometry_reference 取条件，附原要求的 tolerance_mm 再查成品。坐标按展开后的世界坐标换算为毫米。lines 每项为 [x1,y1,x2,y2]，可交换首尾。circles 为 [cx,cy,r]。arcs 为 [cx,cy,r,起始角,终止角]，角度按逆时针度数比较。各类型全量一一配对，不能复用同一条线。图纸空间、未插入图块、OCR、符号语义和布局未覆盖。看到 truncated 或 pending 先核对未覆盖项。
- DWG 经本机 LibreDWG 转为临时 DXF。转换丢失、代理对象和外部引用须另验，转换成功不保证保真。无冲突时仍为 review，缺少转换器时 unsupported。
- STEP 示例为 `{"cad":{"solids":2,"no_interference":true,"min_clearance_mm":0.1}}`。检查实际实体有效性。size_mm 按 XYZ 包围盒且须带 tolerance_mm。volume_mm3 为各实体体积之和，须带 volume_tolerance_mm3，不扣除重叠。按要求检查 2 至 12 个实体的所有两两间隙和交集。无干涉允许面接触，要求不接触时还需指定正间隙。间隙、重叠或体积处于数值精度附近的情形须工程复核。只核对声明的技术条件，不能替代装配试验。

## 追加复核

Step Code 读取 step.plugin.json，Codex 读取 plugin.json 和 mcp.json。两端启动同一份 start.sh 与 portable.py。目录授权和单文件快照在所有规则之前。reviewer 由调用方自报，插件无法验证真实型号。reviewer_source 标明 self_reported 或 unspecified。未知时使用 unknown，仅附加证据。该字段不授予文件访问权限。冲突在同一份快照上重核，避免第一次和第二次读取不同文件。

- [路由](codeverify-stepcode/portable.py)保存独立结论，调用[增强模块](codeverify-stepcode/enhance.py)。身份不明和 Astra 的原判只附加证据。二次检查一般用于确认结果能否复现。仅当初判范围限定为 Office 包结构、主路径与独立复验都通过时，允许使用 structure_only。Office 复验将受限快照暂存后调用系统 unzip 校验，随后清除临时副本。
- [几何与回放](codeverify-stepcode/cv_checks/indexed.py)按预期 ID 逐件核对。四面体用分离轴投影和线段裁剪。移动矩形用碰撞平面和开区间交集，碰撞时刻使用有理数。两条路径不一致时待查。此类题返回首处差异或接触证据，不运行被检程序。
- [小网格](codeverify-stepcode/cv_checks/small_mesh.py)使用浮点坐标的精确二进制数值，限制 128 面。包围盒相交且不能排除包含时保留待查。[规格检查](codeverify-stepcode/cv_checks/contracts.py)覆盖明确指定的 Python 函数、JSON 和 PCM 结构。音频要另行听审。
- MCP 只读本机已授权目录。模型客户端可接收文件名、测量值和报告，不要用敏感样本或在规则中放入秘密。终端手工运行 check 时由调用者明确指定文件，不使用 MCP 的目录授权。

以下保留早期账单与文件检查的实验背景。


CodeVerify 的核心接口是 `verify_check(paths, rules)`。**路径决定读哪一份成品，条件决定拿什么去比。** Step 5 负责把自然语言变成参数，本机检查器用已有算法读文件、独立计算、给出差异。拿到差异后，仍由 Step 5 决定怎么修改和是否再查。

设计上把两份输入分开很重要。验收条件来自用户原话，测量值来自本轮成品。如果 Agent 从成品倒推出要求，即使检查器算对了，也可能把同一个错误再确认一遍。开发者排查时，先对照原话看 `rules`，再看返回的检查类型与测量值。

## 01　Step Code 如何接入

[step.plugin.json](codeverify-stepcode/step.plugin.json) 同时注册 Skill 和 MCP 服务。以下只保留影响接入的字段。

~~~json
{
  "id": "codeverify-lab",
  "skills": ["skills"],
  "mcpServers": {
    "local": { "command": "sh", "args": ["start.sh"] }
  }
}
~~~

1. [SKILL.md](codeverify-stepcode/skills/codeverify-lab/SKILL.md) 给 Agent 一套操作说明。保留原有功能测试，从原话提取明确条件，写完文件后主动请求核验，修改后按原条件复测。它没有注册保存事件或拦截最终回复。能否触发取决于本轮 Agent。
2. [prepare.py](codeverify-stepcode/prepare.py) 由用户在首次使用时运行。它建立独立 Python 环境并记录授权目录。[start.sh](codeverify-stepcode/start.sh) 由宿主启动，调用该环境里的 `python -IB ./portable.py mcp`。
3. [serve()](codeverify-stepcode/portable.py) 通过 FastMCP 注册两项只读工具，进程用标准输入输出（stdio）同宿主交换消息。服务不需要监听网络端口。接入后可按需查询能力，也可以直接检查。

| 工具 | 输入 | 应该看什么 |
| --- | --- | --- |
| `verify_capabilities()` | 无 | 支持的格式、规则、`max_files` 和 `approved_scope`。`project` 表示已授权项目，`inbox` 表示仅实验收件箱，`inactive` 表示连接已失效 |
| `verify_check(paths, rules)` | 只含一个文件路径的数组，另附可选条件对象 | 先看 `status`，再读 `items`。专项 JSON 还要核对 `details.check` 是否就是需要的检查 |

## 02　一次请求怎样读到正确的文件

[project_scope.py](codeverify-stepcode/project_scope.py) 把授权目录的路径、文件系统身份和每次授权的随机版本写入本地记录，用 HMAC 校验记录完整性。服务启动时打开该目录，保留目录文件描述符 `anchor`。切换项目或撤销授权会改变记录，旧连接不能沿用原权限。

[authorized_run()](codeverify-stepcode/portable.py) 在执行前和返回前分别核对授权。若期间授权失效，结果不会作为有效结论交回。

[run() 与 inspect()](codeverify-stepcode/portable.py) 负责校验请求并按格式分派。命令行批量入口和 MCP 的限制不同。MCP 每次只收一份成品，路径最长 4096 个字符，条件按 `json.dumps(rules, allow_nan=False)` 序列化后最多 4096 个字符，含转义与空格。超限不截断，返回 unsupported。

[local_file() 与 snapshot()](codeverify-stepcode/portable.py) 从固定的目录描述符逐级打开子路径，使用 `O_NOFOLLOW` 拒绝跟随符号链接。要求文件属于当前用户、为单链接的普通文件、至多 16 MiB。读取前后核对文件身份及大小、修改时间等属性，再把后缀和字节交给解析器。JSON 另限 2 MiB。

**权限边界**　检查器不会执行成品代码。它可以读取授权目录中已有的受支持文件，建议只放本次任务的材料。检查结果可能包含文件名、金额、尺寸或走法，并会返回 Step Code 会话。范围限制针对这个工具，不能约束 Agent 的其他工具，也不等同于整个会话离线。

## 03　检查器怎样得出结论

**先区分格式和业务。** [generic()](codeverify-stepcode/portable.py) 对 Python 文件（.py、.pyw）做语法检查，运行和功能测试仍由开发流程负责。[json_check()](codeverify-stepcode/portable.py) 对未指定规则且未识别为关卡的 JSON 只检查能否解析。`details.check = "json"` 即使通过，也没有验证业务逻辑。专项检查按如下方式处理。

### 软件输出　按规则重算

[计费检查器](codeverify-stepcode/billing_check.py) 要求 `kind = "time_billing"` 和六项原始计费参数。它读取结果单中每条记录的起止时间和金额。先应用最低时长，再向上取整为计费段数。每段按开始时刻判定是否属于夜间，跨午夜用一天 1440 分钟取模。每单按十进制四舍五入到分，再汇总。

~~~python
blocks = (max(minutes, minimum)+step-1)//step
offset = start.hour*60 + start.minute - begin
nights = sum((offset + j*step) % 1440 < span for j in range(blocks))
due = (price * (blocks - nights + nights*factor)).quantize(CENT, rounding=ROUND_HALF_UP)
~~~

这里的 `step` 是每段分钟数，`begin` 和 `span` 是夜间开始时刻及持续分钟数。有独立来源时，在 rules 中附 source_rates（上述六项原始参数，不含 kind）和 source_records（非空数组，每项只含 start、end）。两者可分别提供，不接受文件路径。按起止时间及次数比较，忽略顺序，保留合法的相同时段。相同时段的不同客户无法按身份区分。核对 details.rates_check 与 details.records_check，以及缺少和多出的次数。未提供时对应状态为 not_provided。不得从结果单或待核验参数复制原始凭据。

### 三维建模　拓扑与尺寸分开验

[mesh()](codeverify-stepcode/portable.py) 核对二进制 STL 的长度是否等于 `84 + 50 × 面数`，上限 10 万面。精确相同的顶点坐标共用一个编号，叉积为零的三角形被拒绝。每条有向边只能出现一次，且反向边必须存在，最后检查有向总体积为正。这些检查能发现部分拼接问题，仍可能漏掉自相交等缺陷。

[model()](codeverify-stepcode/portable.py) 另算三个坐标轴上的最大值减最小值，按 `unit` 换算为毫米，再逐轴与 `size_mm` 的三个值比较，`tolerance_mm` 为单个容差。缺少单位或公差须保留待确认项。即使技术项都符合，实际装配和打印仍待验证。

### 游戏关卡　搜索可重放的走法

[推箱子求解器](codeverify-stepcode/puzzle_check.py) 用玩家所在格与箱子位置位图组成状态，按移动步数广度优先搜索。每发现一个新状态就记录上一个状态与方向。箱子全部到位后沿父节点回溯，得到可重放的按键序列。

单关最多 4 万个状态、约 0.35 秒，整批最多 15 万个状态、约 1.5 秒。达到搜索预算留作 `review`。只有穷尽合法状态仍未到达目标，才能判无解。这个结论针对读入的关卡与求解器规则。游戏界面的输入、碰撞和关卡加载还要在实际游戏里核对。

## 04　读返回值，决定下一步

受理后回显传入的 `rules`，便于逐项对照原话。逐项核对时，object_status 表示对象实测结果（pass、fail、review）。original_accuracy 和 final_accuracy 表示逐项原判和复审与实测是否一致（correct、incorrect、incomplete，未交复审时为 not_submitted）。二者不评价整份独立审核。若对象合格、原判错误、复审正确，而 independent 为 fail，综合 status 仍保留 fail。查看其他独立发现与待查项，勿仅凭综合状态修改合格对象。

返回对象含 `status`、`summary` 和 `items`。每个受理项含文件名、状态、摘要、测量详情和问题列表。`issues` 里的 `expected`、`actual`、`next` 分别是预期、实测与下一步建议。请求被拒时 `items` 可以为空。

| 状态 | Agent 应怎样处理 |
| --- | --- |
| `pass` | 只报告实际执行且通过的检查，并说明适用文件 |
| `fail` | 先区分规则、判断和成品错误。确认成品有误再在授权范围内修正，重新生成后用原条件再查。若重复尝试没有进展，报告剩余问题 |
| `review` | 保留实机、目视或计算未完成项。`technical_pass = true` 可以与 `review` 同时出现 |
| `unsupported` | 检查授权、格式和规则是否受支持，明确这项没有有效结论 |

没有调用记录就没有本轮核验结果。每次调用都重新读文件，修改后需再查。程序没有持续监控文件，也没有证明软件在所有输入下都正确。

## 05　对照一条真实调用记录

以下来自 Step Code 1.0.6 的 Step 5 实测。两次工具请求参数一致。选取记录中的参数、首条差异和汇总值，省略其余明细。

~~~json
{
  "paths": [
    "bill.json"
  ],
  "rules": {
    "kind": "time_billing",
    "block_minutes": 30,
    "block_price": 80,
    "minimum_minutes": 60,
    "night_start": "22:00",
    "night_end": "08:00",
    "night_multiplier": 1.5
  }
}
~~~

第一次 `fail` 的 `items[0].issues[0]` 如下。Agent 得到的是可以定位的差异。

~~~json
{
  "expected": "第 1 单应收 160.00 元",
  "actual": "第 1 单实收 80.00 元",
  "next": "检查最低时长、整块进位和每块开始时刻的费率。",
  "level": "fail",
  "code": "time_billing"
}
~~~

| 从任务开始 | 返回状态 | 检查类型 | 不符笔数 | 应收合计 | 文件合计 |
| --- | --- | --- | --- | --- | --- |
| 62.98 秒 | fail | time_billing | 6 | 1360.00 元 | 680.00 元 |
| 73.19 秒 | pass | time_billing | 0 | 1360.00 元 | 1360.00 元 |

中间由 Step 5 修正程序并重新运行。插件只能对两次分别读到的文件下结论。完整背景与其余两项任务见[实测记录](TESTS.md)。

### 复现一次「格式通过、业务失败」

我们在独立环境里启动同一版 MCP 服务，分别读取两份当时保存的模拟账单。文件内容的 SHA-256 与原调用记录一致。传入原条件后，修正前、后的完整结构化返回均与当次记录一致。对照组去掉 `rules`，相同的错误文件也会得到格式通过。

| 实际读取的文件 | 条件 | `details.check` | 结果 |
| --- | --- | --- | --- |
| [修正前](examples/before.json) | 省略 | `json` | `pass`，仅可解析 |
| 同一份修正前文件 | 原计费条件 | `time_billing` | `fail`，6 笔不符 |
| [修正后](examples/after.json) | 同一组计费条件 | `time_billing` | `pass`，0 笔不符 |

开发者可在含 `examples` 的目录运行下面三次检查。这里只运行本地命令行入口，复用相同的 `run()` 和计费算法，不会调用模型或更改项目授权。第二次出现失败和非零退出码是预期结果。要测试 MCP 连接和撤销授权，请另外运行 [test_project.py](codeverify-stepcode/test_project.py)。

~~~sh
rules='{"kind":"time_billing","block_minutes":30,"block_price":80,"minimum_minutes":60,"night_start":"22:00","night_end":"08:00","night_multiplier":1.5}'
python3 -IB codeverify-stepcode/portable.py check examples/before.json
python3 -IB codeverify-stepcode/portable.py check examples/before.json --rules "$rules"
python3 -IB codeverify-stepcode/portable.py check examples/after.json --rules "$rules"
~~~

[复跑自动化测试](codeverify-stepcode/README.md)　·　[插件总览](README.md)　·　[安装与授权](INSTALL.md)

## 0.12.0 业务条件分派

portable.inspect 在原有文件授权与只读快照之后按单个规则对象分派。writing 读取 Word 包的正文、标签和表格，或 UTF-8 原文。db_audit 先按独立计划推导期望表，再核对独立证据或内存中的 SQLite 副本，SQL 仅做静态提示。requirements 对照 source、checks 中全部编号，在最终字节上核 JSON 路径及严格类型或字面条件。无适用规则的 TXT、MD、SQL、数据库文件返回未覆盖。单件结构检查和正文验收范围分开。

delivery 保留首判，合同符合时技术位 1 与待复核状态可以并存。原始清单须由验收方控制，后续阶段仍需处理争议、未覆盖项和外部副作用。
