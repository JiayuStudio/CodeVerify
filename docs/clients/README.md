# CodeVerify 分端接入

[下载七端套件 1.0.0](../../downloads/JIAYU-CodeVerify-1.0.0.zip) · [校验值](../../downloads/SHA256.txt)

[上版七端验证范围](../../benchmarks/field/README.md#七端验证范围) · [四端业务对照](../../benchmarks/field/README.md) · [试用逐笔对账](../reconcile.md)

| 入口 | 交付物 | 在哪里执行 |
|---|---|---|
| [Step Code](step-code.md) | macOS 插件 ZIP 或 Windows 本机生成的 ZIP | 桌面授权目录 |
| [Codex](codex.md) | 本地插件源与 MCP | 桌面授权目录 |
| [Step Studio](step-studio.md) | 手机使用 .py.txt 和构建指令，支持 ZIP 的入口可用源码包 | 支持执行脚本的技能工作区 |
| [手机 Amoo](amoo.md) | 私有测试技能或可审阅的Python脚本 | Amoo 执行工作区 |
| [Grok Bot](grok-bot.md) | 本机命令连接器 | macOS 桌面授权目录 |
| [MiniMax Code](minimax-code.md) | MCP 配置和技能 | macOS 桌面授权目录 |
| [DeepSeek Harness](deepseek-harness.md) | Cordis 桌面配置和技能 | macOS 桌面授权目录 |

Step Code 和 Codex 支持 macOS 与 [Windows x64 预览](../../WINDOWS.md)。其余三个本机入口在 Mac 验证。手机与 Studio 不继承桌面目录授权，也不需要连接桌面 MCP。只有经同意的文件才能交给平台处理。

已经解压套件的用户可直接使用根目录中的脚本和接入指令，下载链接供仓库浏览时使用。

七个入口均可用[交付清单示例](../requirements.md)复核安装结果。把成品中的 M2 改成 M1，核对提示是否同时指出缺项和重复位置。恢复 M2 后再验一次，确认通过。

## 1.0.0 候选复验

检查助手能否找到跨档降价。授予临时测试目录的读取权限。先确认入口返回 `version=1.0.0`、`quality` 和 `handoff`，再按[完整指南](../quality.md)获取 `quality-boundary`。只将示例的 `input` 存为 `probe.json`，用示例的 `rules` 检查。测试可以在刚解压的外层套件中执行 `python3 -IB tools/quality_demo.py`，再从实际客户端运行一遍。

实际回执应保留不合格原稿。数量从12933增至12934，总价从387990降至349218。建议稿仍待核。只看见示例、命令文本或助手复述，不能确认客户端已装好。

在真实任务里，可把下列要求发给助手。

> 请先依据我的原始要求独立完成和验收。核对原始编号、单位与约束后，用CV复算。发现冲突时给出可以重现的输入、实际值和依据。把原稿、建议与未验证项分开。需要最终交付时按编号取件并读回。每轮展示核验结果卡。

跨多份文件的审核用 `audit_set`，多候选复验用 `quality`，选定交付内容用 `handoff`。工具只把委托给它的条件作为核对标准，须在调用前对照原文。

## Mac 共用入口

Grok Bot、MiniMax Code 和 DeepSeek Harness 均可通过同一份本地脚本启动只读 MCP。二选一。

- **已有 Step Code 插件**　已安装本版插件并准备好环境时，先确认 `$HOME/.stepcode/plugins/codeverify-lab/start.sh` 存在。三份模板默认使用这个位置。若使用其他安装位置，请改用实际的可信脚本路径。
- **独立套件**　不需要安装 Step Code。把完整套件解压到 `$HOME/Applications/CodeVerify`，目录中应直接包含 `codeverify-stepcode`。如果目录已存在，保留旧版，使用自己的空目录。在各端配置和命令里将 `$HOME/.stepcode/plugins/codeverify-lab/start.sh` 换成 `$HOME/Applications/CodeVerify/codeverify-stepcode/start.sh` 或对应实际位置。

首次安装在套件根目录执行 `python3 -IB codeverify-stepcode/prepare.py`，需要 Python 3.11 或更高版本。初始授权仅限 `~/CodeVerify-Lab/inbox`。已有环境接入新客户端时，直接复用已准备的环境并核对当前授权。重复运行无参数的 `prepare.py` 会把项目授权重置为收件箱，影响所有共用客户端。已准备环境单独追加 `--cad` 时会保留现有授权。要改用独立项目或增加 CAD 支持，参阅[准备环境与授权](../../INSTALL.md)。

同一用户下的本地客户端共用一份目录授权。各次连接独立保存复查状态。文件在本机读取，工具回执可包含文件名、规则和实测值，使用前确认可交由客户端处理。未列入支持名单的型号用 `reviewer=unknown` 保留原判。没有原判时同时省略 `independent` 和 `reviewer`。

更新前保留旧版本，核对新套件校验值和依赖，再替换固定位置的整份插件或套件。避免将新旧文件混用。重新连接后调用 `verify_capabilities` 核对实际版本，必要时在空闲时重开应用。切换版本后从首轮重新记录。撤销所有共用客户端的项目授权时，在套件根目录执行 `python3 -IB codeverify-stepcode/prepare.py --revoke`，之后新连接仅能读独立收件箱。只需停用某一端时，移除对应条目即可。

[0.14.0七端验证记录](../../benchmarks/quality/clients.md) · [0.13.1三端历史数据](../../benchmarks/desktop/README.md) · [每轮结果卡](../reports.md)

## 只下载手机所需文件

[两端共用脚本](../../downloads/CodeVerify-Amoo-1.0.0.py.txt) · [Step Studio 指令](../../downloads/Step-Studio-接入.txt) · [Amoo 指令](../../downloads/Amoo-接入.txt)

若浏览器直接显示源码，请使用下载文件功能保留原始字节，避免复制粘贴改变换行。文件名、哈希与接入文本须来自同一版。

## 三件交付复验

在空的测试目录解压[工作流回读](../../examples/field/workflow.json)，将[批准规则](../../examples/field/rules.json)同时备好。此例模拟三个任务都报告了打包、复核、发货，只有一件有完整且正确的最终回读。样例特意在规则里放了两处错误原判，以检查冲突处理。

1. 桌面端请实际调用`verify_capabilities`，移动端执行已校验的脚本加`--capabilities`。确认`version=1.0.0`、`audit.domains`共30项、`audit_set.max_cases=48`。桌面只将工作流文件放在授权目录内，规则可粘贴到对话里。手机端上传这两份合成附件。
2. 在已连接的客户端发送以下要求。工作流是被检文件，规则单独传入。真实任务的批准摘要应来自独立保管的原清单。
3. 查看本次原始回执。A通过，B重复记录review且漏了ship，应失败，C没有最终回读，须补证。整批为fail。`case_index.conflicts`和`case_index.reproduced`都应为A、B。逐件`independent`仍为fail、pass、review。在业务副本补齐回读再验收，展示`report.card`，不要更改原始证据。

> 用CodeVerify实际检查workflow.json，rules参数使用rules.json的完整内容。保留其中的三条原判。给我A、B、C的结果、原判分歧、同一份数据上复验一致的编号、文件摘要和本轮结果卡。

桌面调用`verify_check`传`paths=["workflow.json"]`及上述规则。手机在附件目录执行`python3 -IB 脚本路径 --file workflow.json --rules '规则JSON' --brief`，把参数替换为实际路径和JSON内容。此例特意含错误，预期退出码为1。可在Mac套件根目录直接执行以下命令。

~~~sh
cd examples/field
python3 -IB ../../codeverify-stepcode/portable.py check workflow.json --brief --rules "$(cat rules.json)"
~~~

查看[30个专项和证据等级](../field-audit.md)。同一份快照上重复得到相同结果，仅能说明可复现。没有文件、没有原始回执或没有安装对应依赖时，需明确标出未覆盖的部分。

## 正反例

在空白测试目录中创建 `sample.json`，内容为 `{"count":37}`。如果已有同名文件，请改用新目录。

1. 用 `{"json_exact":{"count":37}}` 检查，应返回 `pass`。
2. 保持文件不变，用 `{"json_exact":{"count":38}}` 检查，应返回 `fail`。上一轮的结果不能沿用。
3. 桌面用 `verify_check`，传入 paths 数组与 rules 对象。Studio 和 Amoo 调用脚本，使用 `--file sample.json --rules '{"json_exact":{"count":37}}'`。手机端退出码应分别为 0 和 1。
4. 确认版本、实际文件和规则一致。未执行、未覆盖和缺权限都不能算通过。

## 业务验收

各端使用同一份规则对象。先按照原始委托独立审阅，再让助手调用已核实为 1.0.0 的入口，核对实际检查项和待审项。手机只传获准由平台处理的脱敏资料，真实客户资料优先在本地处理。

| 要验的内容 | 传给单件 rules 的对象 | 支持文件 |
|---|---|---|
| [合同](../writing.md) | contract | DOCX、UTF-8 TXT 或 MD |
| [文案](../writing.md) | copy | DOCX、UTF-8 TXT 或 MD |
| [数据库](../database.md) | database | 全量证据 JSON、关闭后的独立 SQLite 快照、单条简单 SQL |
| [精确需求](../requirements.md) | requirements | JSON、UTF-8 TXT 或 MD |

在新测试目录创建 notice.txt，写入“票价80元，凭票入场”。使用下方条件应通过。把票价改为 800 元，保持条件不变，应失败。

~~~json
{"copy":{"required":["凭票入场"],"forbidden":["免费"],"numbers":["80"]}}
~~~

桌面让助手将文件路径放入 verify_check 的 paths 数组，上方整个对象传给 rules。手机在放有示例的目录把 VERIFY 指向校验过的脚本，执行下方命令。

~~~sh
python3 -IB "$VERIFY" --file notice.txt --rules '{"copy":{"required":["凭票入场"],"forbidden":["免费"],"numbers":["80"]}}'
~~~

每件条件序列化后上限 4096 字符，一次只用一个专项。不能为满足大小限制截掉未授权变动的行。项目核对由验收方提供独立清单，保存完整回执，按需提取摘要。明确说出只验了哪些字面和结构条件。精确规则、合同技术位、数据库回读均不能替代对真实业务来源的核查。

## 项目验收

一项演出可能同时依赖多份交付文件。请从原始技术单独立整理清单，核对场次与文件的对应关系，保留助手的首判。在专用目录只放允许验收的文件，脚本放在目录外。清单由验收方控制，不使用待验交付物自带的清单。桌面 MCP 仍逐件验收，项目汇总使用独立命令行入口。

例如，A 厅只使用第一个路由，B 厅需要两份路由。新建两个 UTF-8 文件，`routeA.json` 内写 `{"n":2}`，`routeB.json` 内写 `{"n":3}`。将下方清单另存为 UTF-8 无 BOM 的 `plan.json`。

~~~json
{
  "files": {
    "R1": {"name": "routeA.json", "rules": {"json_exact": {"n": 2}}},
    "R2": {"name": "routeB.json", "rules": {"json_exact": {"n": 4}}}
  },
  "groups": {"HallA": ["R1"], "HallB": ["R1", "R2"]}
}
~~~

项目清单限 512 KiB、64 件文件、128 个分组。每个文件使用当前目录内的文件名。实际验收可给每个文件加上 `independent` 和 `evidence`，分别记录初判和按具体证据得到的判断，取值为 `pass`、`fail` 或 `review`。两者都必须来自已有的判断，缺失时省略。

如需排查交付单的引用错误，在顶层增加 `expected_groups`。用原始场次单填入该字段，用实际交付单填入 `groups`。两者应有相同的场次编号。工具逐场列出漏用的 `missing`、多用的 `extra` 和不合格的 `blocked` 文件。例如原始单要求 HallA 使用 R1，但交付单改用了 R2，即使 R1、R2 各自完全合格，HallA 也会被标记失败。不提供原始单时只能检查清单中已列出的依赖。

若已知实际型号，可在顶层传入 `reviewer`。声明为 `step-5` 时，遇到明确冲突会在同一份文件快照上再验一次。型号无法由工具认证，未知时省略。返回的 `conflicts` 与 `needs_review` 需要逐项处理。技术项通过的文件也可能仍需看图、听审或核实原始需求。

**Mac**　从解压后的套件根目录设置脚本路径，切换到经批准的项目目录后调用。请先按对应端的安装步骤准备环境。

~~~sh
VERIFY="$PWD/codeverify-stepcode/portable.py"
cd "$HOME/Documents/我的测试项目" &&
"$HOME/CodeVerify-Lab/.venv/bin/python" -IB "$VERIFY" project < plan.json
~~~

**Windows x64**　见 [PowerShell 项目命令](../../WINDOWS.md#项目清单)。

**Amoo 和 Step Studio**　在有执行权限的工作区，用以下指令代替单件检查。若平台不能访问同一目录下的多件附件，改用桌面端。

> 仅对已确认的两份路由执行项目验收。在两份附件所在目录，将 VERIFY 设为刚核验过的脚本绝对路径，运行 `python3 -IB "$VERIFY" --project - < plan.json`。给出实际退出码、每件文件的依据、受影响的场次以及未覆盖项。不能执行时说明情况。

**结果核对**　上例中 R2 实为 3，清单要求 4。应返回 `file_bits=10` 和 `group_bits=10`。只把第二份文件改为 `{"n":4}`，保持验收清单不变，重跑后两项都应为 `11`。依据 `file_order` 和 `group_order` 对照位序。1 表示指定技术条件通过，0 表示存在失败项，? 表示未能判定。还要核对冲突、待复核信息和实际引用关系，再决定能否交付。

### 可选专项条件

以下对象各自作为一个文件的 `rules`。请用实际要求替换示例数字。

| 用途 | 规则 | 覆盖范围 |
|---|---|---|
| 检查透明图层 | `{"width":1920,"height":1080,"alpha_bounds":[96,54,1823,1025]}` | 方向校正后的原尺寸像素，左上角为零点。凡透明度通道数值大于 0 的像素，都须落在左右和上下边界内，边界本身可用。仍需看实际画面。 |
| 查单边静音 | `{"pcm_wave":{"rate":48000,"channels":2,"bits":24,"frames":96000,"require_signal":true}}` | 每个声道都须有至少一个非静音样本。同样需要试听以确认响度、噪声和内容。 |
| 核对半帧进位 | `{"python_signature":{"name":"cue_frame","args":["ms"],"kwonly":["rate"],"half_up_rates":[44100,48000]}}` | 支持的单一算术返回式按给定采样率核对 0 到 600000 的每个整数毫秒。5 毫秒在 44100 Hz 下应返回 221。遇到范围外代码保留未覆盖，不执行源码。 |

## 1.0.0 专项验收

新用户可先用[3行明细和两份回读](../reconcile.md)检验当前入口。正确件应报告通过并拦截5个反例，错误件应定位到第2、3行。

[18个新增专项](../field-audit.md) · [原12个专项与可选证明工具](../audit.md) · [运行样例](../../examples/audit/plan.json)

1.0.0优先保留逐项证据和所有异常。使用客户端时确认工具确实执行，示例返回与自检成功不代表检查过你的交付物。手机脚本和桌面共用核心，截图与媒体采集、Rattle证明另在桌面执行。

## 每轮结果卡

每次验收后在对话中展示report.card。桌面同一MCP连接自动对比。手机和独立命令用 --previous - 从标准输入读上一轮回执。本轮修复、新增问题和证据待查分别列出。[操作和离线历史报告](../reports.md)
