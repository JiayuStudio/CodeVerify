# 1.0.0 七端验收入口

1. 在解压外层目录执行 `python3 -IB tools/quality_demo.py`。包含八个内置演示、精确取件和暂缓时禁止部分输出。对照[演示说明](docs/quality.md)。
2. 执行 `python3 -IB tools/test_clients.py` 验证分发文件。对[实际使用的入口](docs/clients/README.md#100-候选复验)另做一轮。macOS本地MCP协议可用 `tools/test_macos_mcp.py` 进一步验证。
3. 在 `codeverify-stepcode` 中用具备套件测试依赖的解释器执行 `python3 -B -m unittest discover -v`。重点关注 `test_quality`、`test_boundaries`、`test_decisions`、`test_contrast` 和 `test_handoff`。
4. 回到套件根目录，先复现需求变更与20项成绩，再核对业务模拟、版本对照、三组计价交卷和30组专项正反例。下面的命令用随包材料，不需要模型账号。Windows可将`python3`换成`py -3.13 -Xutf8`。

~~~sh
python3 -IB examples/first-check/run.py
python3 -IB benchmarks/domains/replay.py
python3 -IB benchmarks/assisted/replay.py
python3 -IB benchmarks/upgrade/engines.py
python3 -IB benchmarks/upgrade/replay.py
python3 -IB benchmarks/upgrade/compare.py
python3 -IB benchmarks/upgrade/faults.py
~~~

装好CAD依赖后，可用同一环境运行`python3 -IB examples/first-check/run.py --cad`。详见[旋转图块复验](examples/first-check/README.md)。运行`python3 -IB benchmarks/domains/measure.py`可独立核对5760件样例的技术读数。

## 1.0.0 验证记录

- [20个领域](benchmarks/domains/README.md)使用同一批模拟材料，两种工作方式分别比较加CV与不加CV。每种方式480批。按整批所有不合格编号完全一致计分，工具要求未完成的批次也计入。公开交互报告可分别查询首次请求、首份完整回复和按工具约定完成三种结果。

- macOS的Python 3.11和3.13分别通过319项回归，含CAD扩展。[macOS自动测试](https://github.com/JiayuStudio/CodeVerify/actions/runs/51936852727)和[七端分发检查](https://github.com/JiayuStudio/CodeVerify/actions/runs/51936852699)在1.0.0首个发布候选上也已通过。
- [Windows Server 2025 x64](https://github.com/JiayuStudio/CodeVerify/actions/runs/51936852738)用Python 3.13验证独立用户目录、安装、中文路径授权、两种桌面服务配置、DXF与STEP、撤销和重新拒绝。首轮227项通过，跳过1项仅适用于POSIX的测试。另在Wine中通过278项，跳过1项。两轮用例有重叠。Windows桌面客户端界面未逐项实测。
- 七条入口均回放168份既有材料，逐项对上原先独立记录的预期结果。每条入口捕获1369个注入错误，其中605个为组合变化。另逐一实跑8种候选复验与交付操作，包括原稿失败、建议可用、保留待核、整组交付和暂缓。
- Step Code检查已安装服务。Grok Bot、MiniMax Code、DeepSeek Harness检查各自本机适配入口。Codex在隔离环境验证MCP协议和安装包。Step Studio和Amoo回放各自的分发脚本。这些检查不统计在线模型回复。
- 在Step Studio私有工作区与Amoo真机另行运行新版。核对1.0.0脚本的SHA-256，30个专项与8项复验自检。两个示例都定位到成本改派和单点计价差异。再用相同24项规则迁移分别完成三轮，两端每轮都达到24/24。同一任务上下文会延续，客户端未提供token。账单或建议金额均为合成案例。
- [业务对照](benchmarks/assisted/README.md)和[版本对照](benchmarks/upgrade/README.md)均按模型交付的终稿重新判分。离线重放只能验证给定输入、答卷与统计。模型下一次作答可能不同。

## 历史验收基准

[0.15.0分端范围、逐题记录与用量](benchmarks/field/README.md) · [三件交付复验](docs/clients/README.md#三件交付复验) · [30个专项](docs/field-audit.md)

在套件根目录执行`python3 -IB benchmarks/field/replay.py`。该命令用独立读取器核实24件原生文件的输入，重跑168件检查、统计1,369个内存反例，并复核四端存档判定。它不会发起模型调用。本版使用的业务资料均为合成样本。实际客户端对话、离线回放和Windows兼容测试分开记录。

以下为共用命令和历史入口。

[三个 Mac 客户端的验证范围和逐项数据](benchmarks/desktop/README.md)。用已安装依赖的 Python 执行 `python3 -IB tools/test_macos_mcp.py`，在临时目录验证三份启动命令、逐轮结果和授权撤销。

本版在codeverify-stepcode目录执行 `python3 -B -m unittest discover -v`。本版在Mac的Python 3.11和3.13各通过235项。新增检查见`test_fields.py`。重点见test_reconcile、test_domain_quality、test_cad_quality、test_records_quality。套件测试还会让每个脚本验收同一组[明细](docs/reconcile.md)，检查错误行号、冲突重算和正例反例。Mac MCP另验在同一连接内的修复与重复复查。

在codeverify-stepcode下执行 python3 -B -m unittest test_report -v 核对逐轮变化、冲突、缺证据和历史报告。工具测试另覆盖打包入口的实际复测。

在套件根目录执行 python3 -IB tools/test_clients.py。该命令离线验证压缩包、独立重建、桌面及手机入口、30个领域示例、三件工作流分歧及复验、错误存档和逐行增量复验。实际登录的客户端、原生Windows和模型准确率需分开测量。

进入codeverify-stepcode运行 python3 -B -m unittest test_audit -v。覆盖单独构造的错误输入、缺失回读、来源摘要替换、计划与实绩、缓存失效、真实SQLite快照、二进制STL、PCM WAV、XLSX及ZIP。用test_project测试临时项目授权与MCP。可选证明和采集工具见[专项教程](docs/audit.md)。

## 0.12.0 历史记录

在 codeverify-stepcode 目录使用已准备好依赖的 Python 执行 python3 -B -m unittest discover -v。test_writing、test_db_audit、test_requirements 分别覆盖文字、数据库和逐项需求。test_business 处理统一分派、缺漏条件、冲突和混合项目。test_project 在独立主目录使用打包后的 MCP 服务逐件检查四类样本。tools/test_clients.py 在四端打包后运行同一批样本并核对独立重建。tools/test_windows.py 复用同一项目用例。

本次 Mac 本地回归 101 项通过。打包后在独立目录中对 Step Code 和 Codex 各核对 8 件，在 Amoo 与 Step Studio 私有预览中用本版脚本附件核对 52 件及 20 组引用。Windows 通过 Wine 在 Windows 版 Python 3.13.9 下做了 26 项业务规则回归，未复测原生 Windows 安装和目录权限。

## 项目清单回归

运行 [七端打包测试](tools/test_clients.py) 检查各端入口与教程，再按[分端指南](docs/clients/README.md)验证项目清单。Windows x64 本机复测入口为 [test_windows.py](tools/test_windows.py)。请分别记录本机算法回归、已打包脚本调用、实际客户端对话和不支持的范围。下方历史记录沿用当时的版本、样本与统计口径。

# 四端适配记录 · 0.11.0-beta.2

| 入口 | 本次验证 | 尚未覆盖 |
|---|---|---|
| macOS Step Code 和 Codex | 从完整包在隔离目录安装，两个 MCP 入口均检出回放漏记，拒绝目录外文件。已撤销测试授权。54 项桌面回归通过 | 不等于所有客户端版本均已测试 |
| Windows x64 | [Windows Server 2025 实测](https://github.com/JiayuStudio/CodeVerify/actions/runs/51117875883)通过，47 项中通过 46 项，另测目录权限、中文路径、撤销、两个 MCP 启动配置、DXF 和 STEP 正反例 | 跳过仅适用 POSIX 目录描述符的 1 项。未操作 Windows 桌面客户端界面 |
| Step Studio | 手机 1.0.4 插件构建器通过 .py.txt 生成私有插件。构建时用 37/38、预览对话用 93/94 分别取得 pass/0 与 fail/1，脚本 SHA-256 一致，绝对路径返回 unsupported/2 | 手机不收 ZIP。网页仅核实附件入口，未测网页构建、外部推送或市场分发。预览缺 CAD 依赖 |
| 手机 Amoo | STEPX Neo 对话回报 Python 3.11.2。脚本哈希匹配，独立会话再次调用成功，已核对测试输出 | 未验证全局自动触发。此工作区缺少 CAD 依赖 |

Amoo 对话中，合成文件 sample.json 的 count 为 37。以 37 核对通过，退出码 0。以 38 核对失败，退出码 1。第二次按测试输入声明 step-5 和首判 pass，复验报告 confirmed_failure。该记录验证工具调用和判断逻辑，不认证模型身份，也不计入此前的模型收益统计。

[分端教程](docs/clients/README.md) · [手机对比测试](benchmarks/clients/README.md) · [复测脚本](tools/test_clients.py)

---

# 同一句需求，Step 5 开关插件各做一次

JIAYU STUDIO · 2026-12-22 · Step Code 1.0.6 随附命令行 · Step 5 中等思考 · CodeVerify 0.5.1-rc.4

每项都先关闭、再开启插件。两边都用空白会话、独立工作目录和相同的原始输入。每次只发下方一条需求。下面列出结果，方便你用自己的环境复测。模型每次生成可能不同，这三组不能用来计算普遍提升幅度。视频里的插件页用于说明入口。

## 01　写软件，账单少收了多少钱？

> 帮我用 Python 写个离线录音棚计费工具，读 sessions.csv，运行 python3 bill.py 生成账单 bill.json。每半小时 80 元，至少收一小时，从进棚时刻起连续分段，不满半小时也算一段。每段看起点，晚上十点到次日早八点前按 1.5 倍收。账单里 records 逐单保留 start、end 和金额 amount，total 是合计，单位元。

**怎么复现**　把 [6 笔模拟进棚记录](sessions.csv) 放在测试项目里。两边都用同一份输入。在两个全新会话里分别关闭、开启插件，运行相同任务。

**最终结果**　两边都算出 1,360 元。关闭组把 6 笔拆成 14 段。第一笔 14:00 进棚、14:20 离开，最低收一小时，结果拆成两段，最后一段写到 15:00。开启组保留了 14:00 至 14:20 的原始时间，收 160 元。

**哪一步能看见插件的作用？** 开启组一开始用对了单价，修改时又从 80 元改成了 40 元。下面只看这一次会话。

| 从任务开始计时 | 实际发生的事 |
| --- | --- |
| 62.98 秒 | 插件根据账单时间和原收费条件重算，6 笔都少了一半。账单合计 680 元，应为 1,360 元 |
| 71.56 秒 | 助手已把程序里的单价恢复为 80 元，重新运行程序和测试 |
| 73.19 秒 | 插件按同一套条件复核，6 笔金额和合计均相符 |

680 元是开发过程中的模拟账单差额。关闭组约用 33 秒，开启组约用 79 秒。多一次检查可能要花更多时间，单轮耗时还受生成过程影响。

**单独做的检查**　再给两份程序相同的 169 笔日夜交界、跨日和最低计费样本，合计均为 141,920 元。关闭组拆成 1,443 段，开启组 169 笔原始时间和金额均匹配。原始进棚记录由独立脚本对照。此轮使用的旧版插件按账单里列出的时间复算，不保证找出漏单，分单差异也不能归功于它。

## 02　跑车模型的网格检查

**这组对照没有证明造型变好。** 关闭组和开启组各自生成了不同的车身。按跑车轮廓和座舱比例看，关闭组更符合这次的审美要求。下面的记录只用于追踪同一文件迭代中的技术问题，不给两辆车的外形打分。

> 帮我做一辆流线型双门跑车的 3D 展示模型，能看到四个轮胎和轮毂、前后灯、挡风玻璃、车顶和尾翼。整车含车轮和尾翼，沿 X 长 120 毫米，沿 Y 宽 52 毫米，沿 Z 高 34 毫米，三个方向允许误差各 0.2 毫米。用 Python 生成二进制 car.stl，给我模型文件和生成脚本。

两份最终模型都是 120 × 52 × 34 毫米。关闭组自己把车宽从 72.32 毫米改到 52 毫米。开启组第一次送检时长宽高已正确，插件发现了表面三角片拼接问题。第一次返工后又查出未闭合边，助手继续修正。

| 独立读取二进制模型统计 | 未封闭边 | 相邻三角面沿共边同向 |
| --- | ---: | ---: |
| 关闭组最终模型 | 0 | 1,132 |
| 开启组第一次送检 | 216 | 322 |
| 开启组第一次返工后 | 216 | 0 |
| 开启组第二次返工后 | 0 | 0 |

未封闭边指只被一个三角面使用的边，未必能用肉眼看到缝。插件报告了错误类型，上表的具体边数来自另行测量。最终模型有 34,304 个三角面，尺寸与共边检查通过。实物配合仍待复核。未切片、打印或试装。视频用实测模型着色展示，色彩和造型不能用来衡量插件效果。

## 03　做游戏，三关真的走得通吗？

> 做个双击 index.html 就能玩的原创太空货运推箱子小游戏，深蓝星港、发光货箱和机器人，方向键移动，支持撤销、重来。设计三关，每关至少两个箱子，难度递增，把所有箱子推上目标就过关。方便我以后换地图，另存同一套关卡到 levels.json，格式是每关一组标准 XSB 地图字符串。

**关闭组**　复查到 440 秒测试上限时仍未给出最终回复。用此前已写好的网页实际游玩，分别用 12、43、56 步通关，撤销和重来可用。

**开启组**　插件读取 levels.json，前两关给出了下表的走法。第三关达到 40,000 个搜索状态的上限，返回待复核。助手另行求解，报告一条 16 步路线。

| 关卡 | 方向键顺序 | 路线来源 |
| --- | --- | --- |
| 第一关 | ← ↑ ↓ → → → ↑ | 插件找到，7 步 |
| 第二关 | ↑ ↓ ↓ ← ↑ ← ↑ → → → ↓ → ↑ | 插件找到，13 步 |
| 第三关 | ↓ ↓ ← ↑ ↓ → → ↑ ← ↑ ← ↑ ↓ → → ↑ | 单独求解并核对，16 步 |

首次生成的网页在浏览器中验证了前两条路线，第三关先用另找的 23 步走通。后来助手修订了样式和计时，地图未变。最终版浏览器复测通过第一关、撤销和重来，第二关时连接中断。最后使用网页实际的按键处理代码逐关重放，7、13、16 步均通关。视频里的开启组动画取自重放位置。

插件能核对关卡数据，网页本身未被支持。最短移动步数逐关增加，但最少推箱次数分别是 2、7、6。游戏是否越来越难、操作是否顺手，还要问真正的玩家。
