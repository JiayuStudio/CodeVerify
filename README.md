# JIAYU CodeVerify

**CodeVerify（CV）是给AI助手用的交付验收插件。** 把原始要求和交付文件交给它，它能复算结果、定位差异，修订后再检查。可以核对CAD孔位、程序逻辑、合同条款、表格、游戏存档等。每轮都能看到改对了什么、哪里还有问题、哪些证据缺失。

**[下载完整套件 v1.0.0](https://github.com/JiayuStudio/CodeVerify/releases/download/v1.0.0/JIAYU-CodeVerify-1.0.0.zip)**　·　[七端接入](docs/clients/README.md)　·　[试跑图纸与需求变更](examples/first-check/README.md)　·　[20项交互报告](https://github.com/JiayuStudio/CodeVerify/releases/download/v1.0.0/CodeVerify-1.0.0-domains.html)

**Step 5使用CV前后的验收正确率**　20个领域，480批模拟交付，每批12件。漏掉一件或多报一件，整批都算错。两场分别使用同一批材料，分母各480批。

| 验收方式 | 不加CV | 加CV | 净变动（百分点） | 相对增幅 | token变动 |
|---|---:|---:|---:|---:|---:|
| 直接审查 | 377/480 · 78.54% | 442/480 · 92.08% | +13.54 | +17.24% | +80.95% |
| 两边均可编程复核 | 460/480 · 95.83% | 480/480 · 100.00% | +4.17 | +4.35% | +6.96% |

直接审查中，17个领域的正确率提高，净多判对65批。编程复核多对的20批来自财务对账、合同和软件发布。题目给定了明确条件，辅助侧调用实测工具，按模型最终答卷计分。用量含缓存和重试。[查看各项增幅与限制](benchmarks/domains/README.md)

**v1.0.0更新**　新增[方案复验与按编号交付](docs/quality.md)，支持保留已锁定安排再改派，也能找出让两套计价公式算出不同结果的具体输入。[计价同题对照](benchmarks/upgrade/README.md)中，Step 5不加插件、加0.9和加1.0分别答对95、93、96次，共96次。换96份新题分别答对93、91、94次。

**Mac与Windows x64预览**　[Step Code](docs/clients/step-code.md) · [Codex](docs/clients/codex.md)　　**Mac本机服务**　[Grok Bot](docs/clients/grok-bot.md) · [MiniMax Code](docs/clients/minimax-code.md) · [DeepSeek Harness](docs/clients/deepseek-harness.md)

**手机与技能工作区**　[Step Studio](docs/clients/step-studio.md) · [Amoo](docs/clients/amoo.md)　　[30项专项](docs/field-audit.md) · [分端验证范围](TESTS.md#100-验证记录) · [下载七端套件 v1.0.0](./downloads/JIAYU-CodeVerify-1.0.0.zip) · [校验值](./downloads/SHA256.txt)

[最近更新](#最近更新) · [实测结果](#实测结果) · [支持范围](#支持范围) · [Mac](#mac) · [Windows](#windows) · [Step Studio](#step-studio) · [Amoo](#amoo) · [首次验收](#首次验收) · [已发布版本](https://github.com/JiayuStudio/CodeVerify/releases)

## 最近更新

**v1.0.0 · 核对初稿、给出反例、复验后交付**

- **保留原判**　助手先独立完成初稿。验收卡分别列出原稿、建议稿和实际交付状态。批量判定保留原编号，分开核对判定表与被审对象。
- **分配与改派**　在报价、名额、互斥和已锁定任务之间求解。示例中只改一项安排，总成本从165降到112。搜索预算用完且最优性未证实时保留待核。
- **规则迁移**　限定整数表达式支持分段、取整和上下限。示例中数量为18731时，基准应为46780，改写稿算出46830。可直接按这个输入重现。
- **交付复核**　选定原稿或建议稿后核对摘要和最终字节。整组有一项暂缓，取件命令不输出内容。不会替你写入正式系统。
- **直接使用**　接入后可以说「用CV按附件原始要求复核这份排期。保持已经锁定的档期，列出成本、改动和未确认项，先不要写回」。离线演示可运行 `python3 -IB tools/quality_demo.py`。

**v0.15.0 · 从原始要求核对到交付文件**

- **要求和证据**　将批准原文逐条映射到检查项，绑定独立读数，核对跨文件关联。按条件对比上版，区分问题修复与缺证补齐。
- **实物回读**　Excel逐级复算引用和指定的求和公式，核对隐藏行列和缓存。Word核对指定付款义务，PowerPoint核对母版、图表值和文字框重叠。
- **复杂业务**　可验浏览器实际操作记录、断线后持久化、任务重试、游戏死路与声画同步等证据。组合反例会在内存中叠加两到三个变化。详见[18项能力与边界](docs/field-audit.md)。
- **接入验证**　[三份工作流样本](docs/clients/README.md#三件交付复验)可同时复现通过、未通过、待核及两处原判分歧。该轮Windows仅做Wine兼容回归。手机CAD依赖需单独核实。

**v0.14.3 · 条件核验范围**

当验收条件与批准字段不一致，报告列出哪些条件已经通过、哪些失败、哪些仍待核。未获批准的路径既不核值，也不据此断言文件缺项。其他已确认的错误仍会单独拦截。详见[精准需求](docs/requirements.md)。

**v0.14.2 · 清单缺项定位**

当13份交付物的总数正确，但第13项重复第8项，工具会同时列出[批准清单](docs/requirements.md)缺了哪一项。批准清单和检查条件仅排序不同时，按批准清单标位置。内容冲突时先核对规则。

**v0.14.1 · 列映射与计划字段辨别**

新增[列映射核对](docs/reconcile.md)和合计不变的两行错额反例。计划与实交字段并存时，辨别中英文命名，提示核准路径。以下模型数据仍为v0.14.0对照结果。

**v0.14.0 · 逐笔对账、图纸复核与大项目报告**

- [明细对账](docs/reconcile.md)支持不同列名和多列组合编号，列出漏单、重单和改错的单元格。保留原判，出现明确冲突时可对同一份数据改用排序法复查。
- DXF按图块局部坐标展开阵列，公差内逐个配对。STEP检测包含、相交和间隙。Excel同时核对凭证类型、合计范围和缓存值。
- [结果卡](docs/reports.md)区分修复和补证。超过2048项仍统计全量异常，标出末尾问题。项目漏用文件时直接显示分组和编号。

**v0.13.1 · 新增三个 Mac 入口，每轮显示改进**

Grok Bot、MiniMax Code 和 DeepSeek Harness 可共用一份本机验收服务。套件提供[配置与操作步骤](docs/clients/README.md#mac-共用入口)。更新服务文件后，三个入口在下次重连时加载新版本。

在[同一组本机回归测试](benchmarks/desktop/README.md)中，三个入口各通过 **12/12 个领域样例**，各拦截 **37/37 个预设错误**。这组数字衡量工具对指定错误的识别能力，模型正确率单独列在下方。

每次检查返回一张简短的[结果卡](docs/reports.md)。同一份交付物复测时，列出具体修复、实测值变化、新增问题和待核项。也可将多轮回执生成可展开的离线报告。

一份游戏存档要求余额为 6。修复前，文件中保存的是 3。同一份文件改正后再次验收，得到下面的结果卡。

~~~text
CV 第3轮 · 游戏回放 · 游戏存档.json · 通过
■■■■■■■■  7/8 → 8/8 项通过
✓ 已修复  读档结果  3 → 6
~~~

**v0.13.0 · 自动反例与十二领域验收**

在内存副本中自动制造漏件、重复记录、越界值和错误回读。逐项显示哪些错误被发现，哪些仍可能漏过。加入批准路径、独立清单和第二来源核对，保留初判与待确认项。默认提供完整证据，支持增量复验。桌面可另选Rattle检查两个固定数学模型。

[十二领域与操作示例](docs/audit.md) · [反例测试计划](examples/audit/plan.json) · [分端操作](docs/clients/README.md)

| 验收对象 | 重点 |
|---|---|
| UI、功能、API、自动化 | 布局遮挡、操作轨迹、重复请求和目标端读回 |
| 数据库、Excel、备份 | 多表与外键、凭证和合计公式、恢复副本 |
| 游戏、制造、音视频 | 存档与余额、STL截线壁厚、静音与黑场 |
| 知识引用、软件发布 | 原文偏移与来源摘要、包内版本和依赖 |

按证据选择适用的核对项。浏览器操作、生产提交、云端恢复和安装测试需在获准环境另行执行。附件回执只能证明所提交的记录符合条件。

**v0.12.0 · 四端业务验收**

| 场景 | 这版能查什么 | 示例与边界 |
|---|---|---|
| 合同 | Word 正文、表格、分期合计、大写金额、日期和相互冲突的指定措辞 | [合同规则](docs/writing.md) |
| 宣传文案 | 字数、主办方、票价数字、必含词和禁用词 | [文案规则](docs/writing.md) |
| 数据库变更 | 对照批准范围和全表快照，核对重试与回滚证据，提示 SQL 整表改写风险 | [数据库规则](docs/database.md) |
| 精准需求 | 按编号对照原文、条件和最终文件，找出缺项、错误类型和部分原文冲突 | [需求规则](docs/requirements.md) |

默认只读。合同签署、现场事实与真实业务系统提交须单独核实。0.12.0 已在 Mac 试装两端，Amoo 和 Step Studio 以脚本附件实测。Windows 仅完成 Wine 下的业务规则回归，原生安装仍待复测。[四端业务验收示例](docs/clients/README.md#业务验收)

**v0.11.0-beta.3 · 项目验收**

- **项目验收**　按经确认的清单核对每件文件和依赖它的场次，自动汇总技术检查结果，保留首判和冲突，避免人工抄写错位。[项目清单与命令](docs/clients/README.md#项目验收)
- **图片、音频与控制脚本**　兼容旧版 Pillow 的方向校正，增加透明图层安全区、PCM 整轨静音和毫秒转采样帧的半帧进位检查。

**v0.11.0-beta.2 · 上一版适配记录**

- **Mac** 上的 Step Code 和 Codex 共用项目授权。两端已在隔离环境试装，实测能发现游戏回放漏记的碰撞，并拒绝读取项目外的文件。
- **Windows x64** 新增本机安装、目录权限检查和中文路径支持。DXF、STEP 已通过正反例测试。
- **Step Studio 与 Amoo** 新增共用的单文件脚本、附件校验和依赖自检。Step Studio 已验证私有预览，Amoo 已验证跨会话调用。

**[v0.10.0 · Mac 正式版](https://github.com/JiayuStudio/CodeVerify/releases/tag/v0.10.0)** 新增 DXF、DWG 图块坐标与 STEP 实体、体积、间隙验收，附 72 道 CAD 题的逐题结果与复算脚本。

## 实测结果

### v1.0.0 加CV前后

**20项对照长图**　[直接审查](benchmarks/domains/direct.png) · [编程复核](benchmarks/domains/program.png)

- **直接审查**　每次给两批材料，双方都不提供额外计算器。加CV后，89批由错转对，24批由对转错，净多对65批。示例中，Step 5原先放行了同批全部12张图，复查后指出第2张。图块旋转90°，一个孔的X偏差比允许值多0.01毫米。[复现这张图](examples/first-check/README.md)
- **编程复核**　同样的480批，每次给八批。两边都要读入材料、用程序复算。辅助侧再取CV实测结果。两场测的是各自流程的差异。[逐项数据、材料和判据](benchmarks/domains/README.md) · [逐批答案](benchmarks/domains/decisions.csv)
- **三组计价对照**　另取48份模拟计价规则各做两轮。相对不加插件，1.0正确率相对提高1.05%，相对0.9提高3.23%。换96份同类新题，分别提高1.08%和3.30%。不加插件的组在两版对照后补跑。[每轮计分和用量](benchmarks/upgrade/README.md)

| 其他业务模拟 | 普通复查 | CV辅助复查 | 净变动（百分点） | 相对增幅 |
|---|---:|---:|---:|---:|
| Step 5 · 临时改派，按要求完整交付 | 10/24 | 16/24 | +25.00 | +60.00% |
| DeepSeek V4.1 Flash · 同批改派 | 18/24 | 15/24 | −12.50 | −16.67% |
| Step 5 · 业务清单，按原编号作答 | 92/96 | 96/96 | +4.17 | +4.35% |
| DeepSeek V4.1 Flash · 同批清单 | 96/96 | 96/96 | 0 | 0% |
| Amoo真机 · 计价规则迁移 | 24/24 | 24/24 | 0 | 0% |
| Step Studio私有工作区 · 同批迁移 | 24/24 | 24/24 | 0 | 0% |

前四行通过Step Code CLI实跑，两组都能编程。改派只看可复算的方案内容，两款模型分别为20→21、24→24。后两行是同一客户端内连续复核。不同任务的效果和用量差异较大。[逐题数据与用量](benchmarks/assisted/README.md)

### v1.0.0 多轮复查

**从0.9升级到1.0**　原有48项装配和48项游戏回放，两版检查器的测量均为96/96。1.0还能对30类业务证据做专项核验。用48份新计价任务测试，两版都能读入全部文件，0.9未提供全区间公式比对，1.0识别出24份等价和24份有差异的改写。以上衡量工具本身。[两版复测方法与模型成绩](benchmarks/upgrade/README.md)

**0.9和1.0下Step 5的交付**　两路都能编程复算。首轮同为48/48，新版用量少45.11%。次轮45/48到48/48，新版用量多4.75%。两轮合计1,831,025到1,343,191个上报token。差异集中在第二轮的三项冷链整箱进位，样本专门覆盖新版功能，结果不能推及其他业务。

**自己复现整箱多算一次**　冷链计价的5个样例全都正确。在区域24727下，2,855件或2,857件的两次报价相同，刚好2,856件时，改写稿却多收125。运行 `python3 -IB benchmarks/upgrade/box_case.py` 或下载[离线报告](benchmarks/assisted/report.html)切换数量。第一轮两版辅助下的Step 5都答对了。第二轮配0.9时误判等价，配1.0时提交了这个反例。

**试一次专项验收**　在解压后的套件根目录运行 `python3 -IB benchmarks/upgrade/faults.py --case browser`。程序读入一份模拟操作记录，在副本中把手机页面刷新后的票号从TK02改成TK01，再恢复原记录。1.0依次给出通过、失败、通过。省略 `--case browser` 可逐项重放全部30组。[查看原始条件和每处改动](benchmarks/upgrade/faults.py)

**同一模型增加CV复查**　两款模型均使用高推理强度，可以运行程序。已有初稿的题，两路共用同一份初稿。首页按双方完成的配对计分，含服务恢复后的补测。纠正数减去改错数，再除以配对数，得到正确率净增。开发期间分阶段固定各组测试版本。采购和两版同题对照使用最终封存版。

- 临时改派保留锁定工单，再比较总价和改动次数。Step 5纠正9项、改错3项。DeepSeek纠正3项、改错6项。若接受能唯一定位到方案的引用和额外字段，按实际方案重新核算，净增分别为+4.17和0个百分点。
- Step 5计价迁移从46/48到48/48，上报token增加30.20%。另一次中文规则生成从47/48到48/48，上报token增加436.36%。清单从92/96到96/96，上报token减少47.37%。这些计量包括缓存与对应重试，不能直接换算费用。
- Amoo与Step Studio按初答、普通复查、辅助复查的顺序操作，有上下文延续，未回报token。24份计价文件中10份等价，14份存在差异。必须给出能复算的具体反例，只有结论不能得分。

[多轮完整结果与限制](benchmarks/assisted/README.md) · [逐题表](benchmarks/assisted/decisions.csv) · [交互报告，下载后离线打开](benchmarks/assisted/report.html) · [本地复算](TESTS.md)

### v0.15.0 七组业务验收

| [168个业务样本](benchmarks/field/README.md) | 普通复审 | CV辅助复审 | 正确率净增 | 纠正 / 改错 |
|---|---:|---:|---:|---:|
| **Step 5 · 两组都能编程复算** | 327/336（97.32%） | 331/336（98.51%） | **+1.19个百分点** | 5 / 1 |
| Step 5 · 普通组自行推算 | 294/336（87.50%） | 329/336（97.92%） | +10.42个百分点 | 38 / 3 |
| Amoo · 真机 | 165/168（98.21%） | 168/168（100%） | +1.79个百分点 | 3 / 0 |
| Step Studio · 私有工作区 | 166/168（98.81%） | 168/168（100%） | +1.19个百分点 | 2 / 0 |
| Grok Bot · 本机连接 | 167/168（99.40%） | 168/168（100%） | +0.60个百分点 | 1 / 0 |

Step 5两组都能编程时，加入CV后**误放从2次降至0次**，全流程token增加4.20%。普通组不用外部工具时，加入CV后token增加25.67%。两种对照复用同一批初判，各跑两轮。其余三端的增分都来自3个缺证样本。数据来自真实客户端上的合成业务测试。[下载后逐题查看](benchmarks/field/report.html) · [实验设计与限制](benchmarks/field/README.md)

Step 5在版本冻结后新建的48个样本上跑两轮。允许双方编程时，普通复审95/96，CV辅助96/96，净增1.04个百分点。普通组自行推算时为85/96到94/96。同期Amoo、Step Studio、Grok Bot各为48/48到48/48。三个界面的前120题使用第一候选版，最后48题使用修正后的版本。七端最新检查器分别回放168件，均与预先登记的答案相符。模型是否采纳另计。

一次巡演试验包括8份结算表、8份付款条款和8份演示稿。某表的缓存金额与批准金额一致，逐行相加却多了1分。演示稿中1%的文字框重叠合格，1.005%超限。允许编程时，CV帮助Step 5纠正了一次对超限文件的误放。详见[每批样本、误放和改错明细](benchmarks/field/README.md)。

桌面服务只读已授权目录，回执可能包含原始字段。手机工作区可能在云端处理附件，发送前请确认资料获准交给相应平台。

### v0.14.0 实际文件和项目复审

| 样本 | Step 5独立复审 | 旧版辅助 | 新版辅助 |
|---|---:|---:|---:|
| 50件跨域边界样本 | 48 | 48 | 49 |
| 28批票务结算 | 28 | 28 | 28 |
| 40件巡演交付物 | 40 | 40 | 40 |
| 25件数据库、表格、音频、发布包和模型实物 | 24 | 24 | 25 |

共143件合成样本，净增1.40个百分点。审核工具本身的专项判定从121件正确增至143件正确。检查器和模型分别计分。复审阶段的token合计少9.79%，其中两个小批次增加，四个批次的在线复审耗时均上升。[逐件答案、用量、耗时和复算](benchmarks/quality/README.md)

### 历史对照


下面保留各版基准结果。每组分数仅反映对应版本、输入与测试流程。

### Step 5 桌面端

| 验收任务 | 独立首判 | 带实测值复审 | 正确率净增 | 总 token 变化 |
|---|---:|---:|---:|---:|
| [CAD 图块与实体 · 72 题](benchmarks/cad/README.md) | 87.50%（63/72） | 98.61%（71/72） | **+11.11 个百分点** | +63.83% |
| [三维装配与游戏碰撞 · 96 题](benchmarks/README.md) | 64.58%（62/96） | 100%（96/96） | **+35.42 个百分点** | +20.19% |

CAD 测试中，**误放行从 5 次降至 0 次，误拒从 4 次降至 1 次**。如果都复审一次，无插件答对 60 题，带实测值答对 71 题，正确率相差 **15.28 个百分点**，两轮合计用量从 59,808 降至 58,190 token，减少 2.71%。

表中变化均相对独立首判计算。两组均为合成题，测试脚本把测量值交给 Step 5。96 题按答案内容计分，未设无插件复审组。

[CAD 逐题结果](benchmarks/cad/decisions.csv) · [测量记录](benchmarks/cad/measurements.json) · [原始答卷与用量](benchmarks/cad/sessions.json) · [离线计分脚本](benchmarks/cad/replay.py)

### 手机端

| 入口 | 独立首判 | 无插件复审 | 调用 CodeVerify 后 | 正确率净增 |
|---|---:|---:|---:|---:|
| Amoo | 22/24（91.67%） | 22/24 | 24/24（100%） | **+8.33 个百分点** |
| Step Studio 插件构建器 | 24/24 | 24/24 | 24/24 | 0 个百分点 |
| Step Studio 私有预览 | 24/24 | 24/24 | 24/24 | 0 个百分点 |

Amoo 纠正了两处装配误判，一对分离的四面体被误拒，一对相交的四面体被放行。Step Studio 两个入口首判均为满分，复审没有增减。

三个入口各测一次，使用上面 96 题中的 12 道装配题和 12 道回放题。三轮在同一对话内依次进行，最后明确要求调用脚本。结果只适用于这批题，未测自动调用率，手机端没有可核实的 token 数据。[测试方法和首批答卷](benchmarks/clients/README.md) · [私有预览逐题记录](benchmarks/clients/studio-preview.json)

## 支持范围

| 文件或任务 | 可以核对什么 |
|---|---|
| 运行与交付 | [编译与退出、实际网页操作、交付文件、持久化、文件改动、工作流、性能](docs/field-audit.md) |
| 跨文件与多轮任务 | 批准字段与多个来源关联、物料清单、统计和分组、引文、角色义务、指令变更 |
| 文件与媒体 | 受限格式的Word付款条款、Excel公式和保存值、演示文稿、PDF版面记录、全片音视频质检与游戏流程 |
| 明细与账表 | [复合键和列映射](docs/reconcile.md)、凭证、单元格差异、重复、遗漏、Excel汇总范围和合计缓存 |
| 数据库与需求 | [原表及写后回读](docs/database.md)、重试、回滚、[逐条需求及批准路径](docs/requirements.md) |
| 合同与文案 | [指定条款、名称、日期、金额和禁用内容](docs/writing.md)，需另核实语义和签署稿 |
| UI与业务流程 | [控件位置、遮挡、基准截图差异、刷新后状态、接口重试及写入](docs/audit.md) |
| DXF、DWG | 图块变换后的坐标、图元数量、文字残留、直线和圆弧几何 |
| STEP、STP | 实体有效性、外形尺寸、体积、装配间隙和干涉 |
| STL、OBJ | 网格尺寸和几何，二进制 STL 还可检查封闭性 |
| Python、JSON | 函数签名、时间转帧的静态检查、数据结构和指定值 |
| 游戏数据 | 推箱子关卡可解性、碰撞回放的事件顺序和时间 |
| 图片、PCM WAV、XLSX、PPTX | 图像尺寸、比例与透明安全区，音频参数、帧数与声道静音、文档包结构 |

**模型适配**　Step 5、GPT-6.2 Sol、GPT-6.1 Terra 和 GPT-6 Luna 在首判与实测的通过、失败结论冲突时自动复验一次。Step 5 另支持按编号核对装配和碰撞回放。GPT-6.3 Astra 和未知型号可获取补充测量数据与差异记录。型号由调用方声明。

**验收边界**　工具只能核对收到的条件。同时存在计划与实交时，请明确[批准的字段路径](docs/requirements.md)，并核对列映射。若把计划列当成实交列，检查可能误放。请明确单位、公差和文件范围。外观、交互体感、装配试装等仍需单独确认。

## 快速接入

首次接入Step Code或Codex时，先解压页面顶部的七端套件，在含 `codeverify-stepcode` 的根目录打开终端。以下命令新建并授权一个专用测试目录。如果目录已存在，请在命令里改用一个未占用的目录名。首次安装需要下载依赖，完成后保留解压目录。

### Mac

适用 macOS、Python 3.11+。使用 CAD 建议选择 Python 3.13。

~~~sh
mkdir -m 700 "$HOME/Documents/CodeVerify-Demo" &&
python3 -IB codeverify-stepcode/prepare.py --project "$HOME/Documents/CodeVerify-Demo"
~~~

- **Step Code**　在插件页导入套件内的 `codeverify-lab-1.0.0.zip`，保留内层 ZIP 的压缩状态。
- **Codex CLI**　在同一终端执行以下两行。

~~~sh
codex plugin marketplace add "$PWD"
codex plugin add codeverify-lab@jiayu-studio
~~~

启用 DXF 和 STEP 可再运行 `python3 -IB codeverify-stepcode/prepare.py --cad`。DWG 另需 LibreDWG，转换后请人工核对图形保真度。[Mac 安装详解](INSTALL.md)

**其他 Mac 客户端**　[Grok Bot](docs/clients/grok-bot.md) 选择「这台电脑」，[MiniMax Code](docs/clients/minimax-code.md) 合并 MCP 配置，[DeepSeek Harness](docs/clients/deepseek-harness.md) 加载桌面配置后可输入 `/jiayu-codeverify`。三者均可独立使用解压后的套件。

### Windows

预览版适用 Windows x64、Python 3.13 x64 和本机 NTFS 磁盘。在套件根目录打开 PowerShell，执行下方命令。

~~~powershell
$project = Join-Path $HOME 'CodeVerify-Projects\Demo'
New-Item -ItemType Directory -Path $project -ErrorAction Stop
py -3.13 -IB .\codeverify-stepcode\prepare.py --project "$project"
~~~

- **Step Code**　在插件页导入本机生成的 `%USERPROFILE%\CodeVerify-Lab\windows\codeverify-lab-windows.zip`。配置含本机路径，请勿转发。
- **Codex CLI**　在同一窗口执行以下两行。

~~~powershell
codex plugin marketplace add "$HOME\CodeVerify-Lab\windows"
codex plugin add codeverify-lab@jiayu-studio
~~~

启用 DXF 和 STEP 可再运行 `py -3.13 -IB .\codeverify-stepcode\prepare.py --cad`。Windows 暂不支持 DWG 转换。beta.2 已在 Windows Server 2025 验证安装、权限和两端 MCP 通信，桌面界面未实测。[Windows 安装详解](WINDOWS.md)

### Step Studio

1. 下载[共用脚本 .py.txt](./downloads/CodeVerify-Amoo-1.0.0.py.txt)和[Step Studio 接入指令](./downloads/Step-Studio-接入.txt)。
2. 手机端切换到「插件构建器」，点「＋ → 文件」附加脚本，粘贴指令中的手机段落，创建私有插件。实测版本 1.0.4 不接收 ZIP。
3. 项目名可用 **JyCodeVerify**，插件显示名用 **JyVerify**。在私有工作区核验脚本的实际版本和SHA-256。需在手机安装时使用测试二维码。[Step Studio 详细教程](docs/clients/step-studio.md)

### Amoo

1. 下载[共用脚本 .py.txt](./downloads/CodeVerify-Amoo-1.0.0.py.txt)和[Amoo 接入指令](./downloads/Amoo-接入.txt)。
2. 已有私有测试技能时，在Amoo安装 **JyVerify**。直接用脚本时在新会话先输入安装指令，再点「＋ → 文件」附一次脚本，核对字节数、SHA-256和自检结果。
3. 另开会话，要求实际调用已安装技能或已保存的脚本，验证1.0.0。[Amoo 详细教程](docs/clients/amoo.md)

手机两端需要可执行命令的 Python 3.11+ 工作区。附件可能由云端处理，只发送获准文件。实测工作区缺少 CAD 依赖，图纸和实体建议在桌面端验收。

## 首次验收

桌面端按[对应教程](docs/clients/README.md)检查连接并新开会话，让助手调用 `verify_capabilities`。核对版本为 `1.0.0`。用 `--project` 指定项目时应显示 `approved_scope=project`，只授权独立收件箱时应显示 `approved_scope=inbox`。手机端先核对脚本的 `--self-test` 和 `--capabilities`。

建议先做[三件交付复验](docs/clients/README.md#三件交付复验)。观察实际回读顺序是否正确，故意重复一次并缺交一次。若只想检查连接，可用下方最小样例。

在已授权的测试目录或收件箱中创建 `sample.json`，内容为 `{"count":37}`。手机端把文件与下列要求一起发送。

> 用 CodeVerify 检查 sample.json，文件保持不变。先按 count 等于 37 验收，再按 38 验收。两次都用 json_exact，列出实际收到的条件、实测值和状态。

预期先 `pass` 后 `fail`。桌面看 `verify_check` 记录，手机看脚本退出码 0 和 1。`review` 表示还需复核，`unsupported` 表示本次未覆盖。

调用 CAD 验收时，请明确尺寸和公差。

> 验收支架 STEP 文件。外形尺寸应为 80 × 40 × 12 mm，公差 ±0.05 mm。先保留独立判断，再用 CodeVerify 实测，逐轴列出偏差，标明未检查的项目。

## 更新与停用

更新前保留旧包。桌面端重新准备环境、切换插件来源并重开会话，手机端重新核对新版脚本哈希。更换项目时重新指定 `--project`。撤销桌面授权时把准备命令里的 `--project` 和路径换成 `--revoke`，然后重开会话。彻底停用时移除插件或停止引用脚本。

[七端教程](docs/clients/README.md) · [Step Code](docs/clients/step-code.md) · [Codex](docs/clients/codex.md) · [验收规则](codeverify-stepcode/skills/codeverify-lab/SKILL.md) · [实现原理](ARCHITECTURE.md) · [实测记录](TESTS.md) · [从源码构建](RELEASING.md) · [版本历史](https://github.com/JiayuStudio/CodeVerify/releases) · [反馈问题](https://github.com/JiayuStudio/CodeVerify/issues)

## 来源与许可

本项目由 JIAYU STUDIO 独立维护，源自 [StepX Neo 研究所的 0.5.1-rc.4 版本](https://github.com/JiayuStudio/stepx-neo-lab/tree/codeverify-v0.5.1-rc.4/guides/step-code-codeverify)。

JIAYU STUDIO 原创且有权授权的代码和脚本按 [MIT 许可](LICENSE) 提供，另有声明的文件除外。文档、图示、视频、声音、品牌和第三方内容保留各自权利。
