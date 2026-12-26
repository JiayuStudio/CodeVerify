# 30项专项验收与证据边界

在[原有12项](audit.md)基础上，v0.15.0增加以下18项。每项都能核对标准化的JSON。检查器只读传入的快照，摄取原件、运行程序与平台登录由操作者另行授权。

## 先用两分钟复现

在解压后的套件根目录执行以下命令。Python 3.11以上可用。Windows请用对应解释器。

~~~sh
python3 -IB codeverify-stepcode/portable.py example runtime
cd examples/audit
python3 -IB ../../codeverify-stepcode/portable.py project --brief < plan.json
~~~

确认版本为0.15.0。全套通过时file_bits包含30个1。单项条件和证据结构见[批准清单](../examples/audit/plan.json)。可以在副本中把runtime.json的exit从0改为1，再执行一次。观察退出码、runtime对应位、待核项和每轮的report.card。示例是合成数据，不能当成真实任务的运行证据。

## 选用新专项

|专项与可打开的样例|实际检查|适用范围|
|---|---|---|
|[runtime](../examples/audit/runtime.json)|版本指纹、构建与退出、异常和边界用例、时限|需要独立运行结果。可用下方受信任项目工具|
|[browser](../examples/audit/browser.json)|视口、操作顺序、输入与跳转、报错、溢出、刷新后状态|只审核回放。桌面采集器可在本机测试站操作|
|[document](../examples/audit/document.json)|逐页尺寸、边距、内容、文字框相交、字号与字体|PDF需先采集，扫描页、遮挡、实际可读性另核|
|[spreadsheet](../examples/audit/spreadsheet.json)|指定单元格、保存值、公式、隐藏行列、工作表、透视缓存范围|可直读XLSX。复算整数引用与单列SUM，命名区域、外部数据和复杂公式需复核|
|[crossfile](../examples/audit/crossfile.json)|两个以上来源，按独立目标核对字段、合计与清单重数|没有独立目标时，全部相同仍待核|
|[completion](../examples/audit/completion.json)|交付物、内容摘要、字节、是否确实变更和重开、外部动作回读|读回字节不等于原生应用能编辑|
|[persistence](../examples/audit/persistence.json)|根据增删改推导目标表，对比提交、重开、重试、回滚快照及并发回执|可指定attempts限定请求次数。需要实测证据，禁止写生产库|
|[directives](../examples/audit/directives.json)|按轮次替换失效需求，检查否定、数量、布尔、文本次数和字段路径|仅支持完整匹配的受限中文句式。含歧义的原句保留待核|
|[presentation](../examples/audit/presentation.json)|PPTX页序、形状边界、字号、母版引用、隐藏页、图表序列缓存|复杂组、模板继承和实际渲染可能需要人工复核。图表缓存不证明底层数据已刷新|
|[terms](../examples/audit/terms.json)|合同角色、收付款方向、整数分、日历天、到期日、互斥及禁用文字|可直读有标签的TXT、MD、DOCX。开放语义、例外效力、法律判断另核|
|[statistics](../examples/audit/statistics.json)|样本唯一性、指定分组、分子分母重算、整数比例与图表|默认万分比四舍五入。零分母待核|
|[bom](../examples/audit/bom.json)|递归展开多层物料，检查数量、单位及图块计数|图块计数必须另行取得。DXF与STEP实体另走CAD专项|
|[gameplay](../examples/audit/gameplay.json)|起点可达性、无出口分支、余额、奖励重领、存读档与历史迁移|依赖提供的关卡图和回放，未模拟整个引擎|
|[av_qc](../examples/audit/av_qc.json)|整段时长、黑场、静音、冻结、重复帧、同步锚点、响度、峰值、字幕|FFmpeg采集时间戳及信号。声画内容对齐要另给拍板等实测点，听感和画面审美另核|
|[factcheck](../examples/audit/factcheck.json)|原文摘要、日期、逐字位置、引文、指定数字及来源时效|核对保存的原文。来源本身可信度和观点是否成立需另核|
|[workflow](../examples/audit/workflow.json)|多级依赖、重试上限、提前执行、重复完成和落地回读|已记录事件逐项比较。日志本身的完整性需另证|
|[file_guard](../examples/audit/file_guard.json)|前后清单、增删改与权限、过程记录、外发文件及去向|只审计上报的动作，不充当实时监控或拦截器|
|[performance](../examples/audit/performance.json)|最近秩P95、最大延迟、内存、CPU、错误和时长|不足量保留待核。多次冷启动的RSS跨度不能当作长期泄漏证明|

合同原件使用每行一个字段的受限写法，例如“甲方：海岸剧场”“乙方：远岸音响”“P1：甲方向乙方支付3600元，最迟2026-12-02。”。复杂文本交人工复核。版面坐标为千分之一磅的左、上、右、下边界。max_overlap为万分比，250即较小文字框面积的2.5%。时间为毫秒，响度与真峰值均按百分之一单位。内部计算不把布尔真当成整数1。

## 六项共用能力

1. **需求覆盖矩阵**。在audit.trace.requirements逐项保留批准编号及原句，在checks把每个编号映射到本次records中的实际检查名。缺编号、漏检查、检查不存在或证据不足时会保留待核。可附source_sha256固定批准文字。核对coverage的linked、pass、fail和rows。原句与检查项的语义对应仍由委托方批准。
2. **独立采集和证据绑定**。直接传入支持的原件，或在可信工作区单独采集，使用observed_sha256登记。verify_paths可在observed与witness间按JSON Pointer比对，witness_sha256可另行固定第二份读数。不要把同一回执复制两份。
3. **跨文件关联**。crossfile的refs按“来源、字段”取值。same逐项比较独立目标，sum用整数重算，set按重数核清单。允许在documents中额外固定原件摘要。有效的合同与有效的发票可能属于不同客户。
4. **组合反例**。18个新专项默认开启stress。原12项可以显式开启。在内存中按错误类型抽取最多16个单项，再选最多5个两步和3个三步组合。不提交任何反例到业务系统。mutations.combined为组合数，出现未拦截或无法判定时需复核。原始结果已经失败时先修原件。
5. **历史回归**。把上轮details.history置于本轮audit.previous。较大历史回执使用previous_sha256和证据包里的previous。按同一领域、条件和检查名逐项列出新增、缺失、变差和转好。规则变动不直接算改进。原有--previous和report.card仅作展示，历史专项另行判断。旧快照需妥善保存，摘要本身不证明出具人身份。
6. **证据分级**。E1为提交记录，E2为直接解析或命中事先登记的读回摘要，E3为两份不同读数分别命中登记摘要且指定路径吻合。min_evidence可要求最低等级。此等级只描述证据来源与绑定，和levels中的核验方法分开。未交付的证据不能靠提高等级补齐。

示范规则可和runtime.json配合使用。核对中文检查名应与本版records一致。原始条件和首次映射应来自批准清单。

~~~json
{"audit":{"domain":"runtime","expect":{"source":"151cb9e20e83955d57791e8ed372897bddf30dfa63c417b835f28cd125f75449","tests":["boundary","exception"],"builds":["compile"]},"trace":{"requirements":{"A":"进程正常退出","B":"边界和异常用例均实际通过"},"checks":{"A":["进程退出码"],"B":["用例 boundary","用例 exception","应运行的用例"]}}}}
~~~

## 单文件批次

七端均可使用现有逐件入口提交一个JSON。附件含manifest和records两张以编号为键的表。manifest每项为audit的内部对象。records填每件原始JSON记录。最多48项，文件不超过2 MiB，单项批准条件规范化后不超过64 KiB。批次不执行附件指定的代码或路径。用以下规则提交，值应先取自批准方。independent可省略，提供时按同编号保留原始判断。

~~~json
{"audit_set":{"manifest_sha256":"REPLACE_WITH_APPROVED_SHA256","independent":{"A":"pass","B":"review"}}}
~~~

独立批准的JSON对象可用Python规范化后计算摘要。避免根据已收到的交付件反推审批摘要。

~~~python
import hashlib, json
def fingerprint(approved):
    raw = json.dumps(approved, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
~~~

以`items[0].details.verdicts`逐案核实，在同一层的`case_index`查编号。简报模式在`items[0]`直接查这两项。整批有一项不合格即为`fail`，无失败但仍待查时为`review`。对有数据且能执行的项目，原判和专项不一致时用同一快照再验一次。`independent`保留原判，`secondary.method=same_snapshot`只说明重复检查的方式。输入不全、条件无法解析时可能没有二次结果。复算一致也不能证明材料来源真实。

用[工作流回读](../examples/field/workflow.json)及[独立规则](../examples/field/rules.json)做[三件入门测试](clients/README.md#三件交付复验)。`case_index.pass`、`fail`、`review`各列一件，`conflicts`列出两项分歧，`reproduced`仅列同一快照再验一致的分歧。若规则摘要不符，必须重新取得原批准清单，不能用收到的文件为自己背书。

每轮展示`report.card`。对修复过的文件，再量同名检查项并记录前后值。出现量化分歧时先确认文件摘要、字段位置、单位、分母和边界是否含等号。比如两框相交面积为72,000,000，较小框面积为7,200,000,000，上限为1%，刚好合格。若交集是72,360,000，实际为1.005%，应判超限。保留未取整的原始数值。证据可能含个人信息，请限制回执的保存与传递范围。

## 桌面采集

采集工具独立于只读MCP和手机脚本。以下命令在套件根目录运行。将标准输出保存为独立JSON，标准错误里的observed_sha256供批准人登记。输出文件应保存在被测目录之外。只对授权的本机测试副本操作。

~~~sh
python3 -IB tools/field_capture.py completion ./approved-folder
python3 -IB tools/field_capture.py files ./approved-folder
python3 -IB tools/field_capture.py crossfile order=order.txt invoice=invoice.json
python3 -IB tools/field_capture.py sqlite after.db orders id
python3 -IB tools/field_capture.py pdf final.pdf
python3 -IB tools/field_capture.py av movie.mp4 --srt final.srt
~~~

- 文件清单包含摘要、字节和模式。过程事件需测试程序另行记录。跨文件采集支持JSON对象和每行一个标签的UTF-8文本或简单DOCX，字段名以“分”或“_cents”结尾时可读整数。
- SQLite仅查询已关闭的稳定副本，按指定主键排序。提交、重开、重试、回滚每一步应保留单独快照。并发次数来自调用方实测请求日志。
- PDF需要本机pdftohtml，按其输出的近似文字范围核对。媒体需要FFmpeg和FFprobe，完整解码并检测连续重复帧、冻结、静音、黑场、响度及真峰值。容器时间戳只表示轨道起止时间，需要内容同步时应补充独立标定点。
- 受信任的本机浏览器可调用[browser_capture.mjs](../tools/browser_capture.mjs)中的captureBrowser。传入独立测试页、回环地址、视口、选择器、实际操作和重开后读取的控件。诊断计数来自测试站，不能保证所有网络错误都被报告。只支持已批准的本地测试站，使用前确认操作不会触达生产系统。

只有操作者确认可执行的自有代码才可以运行以下命令。trusted_probe没有沙箱，绝不能对陌生附件执行。运行前隔离环境并限制网络与权限。它不通过MCP启动。

~~~sh
python3 -IB tools/trusted_probe.py --trusted source ./trusted-suite
python3 -IB tools/trusted_probe.py --trusted runtime ./trusted-suite
python3 -IB tools/trusted_probe.py --trusted performance ./trusted-suite/entry.py --samples 24
~~~

代码检查使用平面Python源码目录的顶层.py集合摘要、编译和unittest发现。source命令单独输出摘要供登记。数据文件和依赖版本另核。性能采集器在Mac与Linux测量多次启动的耗时、子进程峰值驻留内存与CPU时间。Windows可导入相同字段的实际测试记录。任何采集器不可用或验证数据不完整时都应保留待核。
