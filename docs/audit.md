# 专项验收和反例

本页介绍原有12项。v0.15.0另有[18项新专项与六项共用能力](field-audit.md)，合计30项。

## 默认验收流程

默认执行完整验收。逐条核对原始委托，涉及多个领域时分项验证。缺少关键证据时，在授权范围内补采并复测，仍缺则列为待查。遇到冲突先分清原始要求、规则、实测与原判的差异，修正后重测相关项和依赖项。只在用户要求时精简回执，不能删减检查。

## 先试一个真实错误

例如，游戏初始余额5，获得3再支出2，应当剩6。检查器先按事件顺序回放，再从独立的设计清单求和，最后核对读档值。把交付副本中的save改成5就能看到读档错误。请用实际记录或测试副本验证，不操作生产存档。

从套件根目录执行下列命令。Windows将python3换成本机已准备的Python。每一份样例都使用虚构数据。

~~~sh
python3 -IB codeverify-stepcode/portable.py example game
cd examples/audit
python3 -IB ../../codeverify-stepcode/portable.py project < plan.json
~~~

[批准计划](../examples/audit/plan.json)与[待验回放](../examples/audit/game.json)分开保存。桌面MCP先查verify_capabilities的audit，传domain为game可取样例。单件把样例中rules作为verify_check的条件，把待验件作为paths的唯一元素。手机脚本用 --example game 查看格式，随后传 --file 和 --rules，整组用 --project - 读取标准输入。样例只演示格式，必须替换为实际要求和获准证据。

|领域|原件或证据|核对范围|
|---|---|---|
|[ui](../examples/audit/ui.json)|页面实测JSON|视口、指定控件位置和宽高、字号、颜色、遮挡及可选截图差异。每种分辨率分别检查|
|[flow](../examples/audit/flow.json)|交互轨迹和重开记录|输入、点击、错误提示、结果顺序、刷新后的保存状态|
|[database](../examples/audit/database.json)|多表JSON或独立SQLite|按主键重建批准的增删改，检查实交全表和指定外键，JSON可要求retry与rollback布尔开关并提供对应表快照|
|[ledger](../examples/audit/ledger.json)|Excel或凭证明细JSON|凭证编号、分值、漏项、重项、合计与公式范围|
|[api](../examples/audit/api.json)|脱敏的请求响应及回读|按顺序核对方法、路径、幂等标识、状态码、响应体、时延，以及目标端的记录数量与编号。请求键只用非保密代号|
|[automation](../examples/audit/automation.json)|执行回执和最终状态|任务目标、重复和遗漏、任务实际落地值|
|[backup](../examples/audit/backup.json)|原件、下载及恢复清单|相对路径、文件大小、SHA-256。默认逐个核对，可用restore限定恢复抽样|
|[game](../examples/audit/game.json)|设计清单、事件回放与读档|时间顺序、奖励扣费、余额上下限和最终存档。另有碰撞回放和推箱子专项|
|[manufacture](../examples/audit/manufacture.json)|二进制STL或测量记录|XYZ尺寸和公差、指定XY处沿Z轴的实体段厚度。已有STEP装配与DXF图块专项仍可单独用|
|[media](../examples/audit/media.json)|PCM WAV或媒体测量JSON|时长、连续数字静音、满幅样本、黑场、首包时间差和字幕时间轴|
|[knowledge](../examples/audit/knowledge.json)|已批准来源登记和逐字引文|来源与观点编号、正文指纹、最早日期、从零开始的Unicode字符偏移和逐字引文。语义支持度与事实真伪仍需审阅|
|[release](../examples/audit/release.json)|ZIP或发布回执|成员、版本清单、必要依赖和逐件指纹。JSON下可指定launch为true，另核安装启动记录。ZIP只查内容，不执行程序|

## 反例和双重核对

默认在内存中改动**从附件解析出的数据副本**，再运行相同条件。例如重复一条订单、使金额少一分、让字幕超出片尾。每件最多16个领域反例，原件已失败则先列原始问题。反例不会提交给真实接口。查看details.mutations.cases的故障名称、定位、变动、拦截项。caught表示这次被拦截。survived或unverified均需复核，规则可能太宽或证据不足。反例数不等于模型准确率。

对于逐条需求，建议在原有requirements中另给批准路径和完整清单。下面的条件既检查数量，又能识别A、A冒充A、B。原始委托、本次规则、成品应来自分开的步骤。

~~~json
{"requirements":{"source":{"Q1":"数组长度必须为2"},"checks":{"Q1":{"path":"/delivered","op":"length","value":2}},"bindings":{"Q1":{"path":"/delivered","items":["A","B"]}}}}
~~~

bindings须完整覆盖原始编号，items可省略，若提供则比较元素、类型和重复次数。路径冲突时标待核。requirements反例单独考查主条件，survived表示主条件漏过违反清单的变体，即使第二道清单核对能拦住。allowed说明变化仍符合声明的条件。source_checked仅表示复核了可解析原句的操作和值，path_checked另看批准路径。无法从缺失的委托自动恢复要求。

要单独核对第二来源，在audit下加入verify_paths，例如 {"/save":"/loaded"}。此时把原游戏回放放入JSON的observed，另将独立读出的存档放入witness（例如 {"loaded":6}）。任何一边缺少证据都保留待查。不得把一次读取的值复制成两路证据。第二次重跑同一快照只证明可复现。Excel凭证复验仍按凭证、公式范围和金额核对。文档能打开不能证明这些条件成立。

单条规则超过4096字符时，把**事先批准的expect对象**保存为UTF-8 JSON。用下面命令取得独立摘要。将规则的expect替换为expect_sha256，证据包放入baseline和observed两项。baseline是原批准对象，observed是正常JSON实测对象。如需交叉核对再放入witness。默认只接受整数，金额用分，时间用毫秒。JSON上限2 MiB，受理的一般文件上限16 MiB。

~~~sh
python3 -IB tools/capture.py baseline approved.json
~~~

## 采集与验收分开

在有授权的测试环境用已有自动化工具操作界面。[observe.mjs](../tools/observe.mjs)提供可导入的layout与recorder。让浏览器在页面上下文执行layout，传入控件名到选择器的映射，例如 {"pay":"#checkout"}。每个选择器须唯一，检查九个命中点，使用整数CSS像素。监听测试过程时，用recorder().step保存动作、目标和实际值，再用同一实例的flow传入刷新后的实测记录。接口用response记录方法、路径、代号、状态、脱敏响应体和耗时，再由api附上独立回读的记录编号。工具不会主动下单或自行登录。

[桌面采集工具](../tools/capture.py)只在命令行显式运行，输出JSON到标准输出。请把结果保存在被扫描目录以外。不要把生产资料交给未授权的工作区。

~~~sh
python3 -IB tools/capture.py screenshot design.png screen.png
python3 -IB tools/capture.py manifest originals
python3 -IB tools/capture.py backup downloaded restored
python3 -IB tools/capture.py video clip.mp4
~~~

- 截图用Pillow读取两张同分辨率单帧PNG（最多1600万像素），返回变化像素、边界及最大通道差。把输出加入ui记录的screenshot，在期望中给screenshot的reference和max_changed。请统一像素密度、窗口大小和动态区域。像素差本身不评价美感。
- 备份命令分别读取原件清单与两份不同目录中的下载、恢复副本。跳过所有大小写形式的.DS_Store，拒绝链接。只核对提交的文件内容，不验证云服务状态。
- 视频需本机FFmpeg和ffprobe。只处理信任的本地MOV、MP4、MKV和WebM，单视频轨与至多一条音轨。测量最长黑场（98%像素、亮度阈值10%）、最长低于−60dB的静音以及音视频流起点之差。起点差无法判断对白口型和后段漂移，黑场边界受帧间隔影响。WAV检查整数PCM，最多600万个声道样本。满幅为风险计数。字幕以起止毫秒对提交。听感和画面内容另审。
- XLSX在指定工作表使用两列。首行两个非空常量表头，A列凭证编号为非空文本或数字，布尔及错误单元格不接受，B列整数分，末行B列为SUM(B2:Bn)及已保存的计算值。其他公式、跨表业务逻辑须另验。SQLite最多16张指定普通表，实际提交、重试、回滚和触发器须在隔离副本另测。
- STL按毫米输入，规则给微米整数。需要方向一致的闭合网格和一至32条不经过边或顶点的探针。按微米四舍五入的结果仅覆盖所选竖直截线。对于临界尺寸、曲面最薄点、实体自交和实际装配须另检。
- 包内默认从package.json读版本，可在expect指定manifest路径，files要求完整成员清单。需要依赖时给dependencies，试装记录以JSON提供launch对象，含version和exit。此工具不会运行交付包。

## 证据与增量复验

L1表示可解析的结构，L2表示规则比对，L3表示执行记录或事件回放，L4表示跨清单、算法或读回数据交叉核对，L5只适用于经证明的特定数学模型。每项单独标注，不能用最高等级代表整个项目。submitted表示收到的记录，artifact表示直接解析的成品。核实记录来源、采集器与业务环境仍由验收者负责。

单件及项目默认返回完整记录。桌面MCP可选brief，命令行加 --brief 可以精简。重复项目用project --stream，手机用 --project - --stream，每行一份完整JSON计划，最多512行。每次重新读附件，按版本、后缀、内容摘要、规则摘要复用进程内至多32份通过的专项结果。分组、冲突与依赖重新计算。退出进程后不保留缓存。快照复验不会从缓存取结论。退出码0为通过、1为失败、2为未覆盖、4为待复核。

## 可选Rattle证明

[prove.py](../tools/prove.py)使用外部已信任的Rattle编译器、证明驱动和隔离环境，独立于附件检查器。仅模板在本机生成，不能把外部附件或用户程序作为证明源码。Mac示例中R、WORK、CACHE和SAFE由操作方设置为受信任的工具目录、可写临时目录、专用缓存和隔离启动器。缺少环境时跳过L5，不能宣称已证明。

~~~sh
python3 -IB tools/prove.py chunk 32769 32768 --actual 1 --compiler "$R/compiler" --driver "$R/src/rattle/tools/prove/rattle-prove" --work "$WORK" --cache "$CACHE" --sandbox "$SAFE"
python3 -IB tools/prove.py gap 70350 69550 --actual 800 --compiler "$R/compiler" --driver "$R/src/rattle/tools/prove/rattle-prove" --work "$WORK" --cache "$CACHE" --sandbox "$SAFE"
~~~

chunk证明单次分块长度与边界，gap证明非负装配间隙。每次再运行故意改错的模板，确认出现指定目标的反例。actual是传入的独立实测值。只有中间表示的指定性质获得证明，实际软件、原生后端和交付物须另验。未在手机或Windows上运行该可选引擎。
