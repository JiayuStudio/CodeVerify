# 附件检查规则

## 候选验证与取件

用 `--example` 后接下列名称查看完整输入。示例仅用于了解结构，实际核验须另读获准的文件与清单摘要。

- `quality-allocation` 复核多资源与互斥分配。`quality-dispatch` 用于一项占一个时段名额的临时改派，检查锁定项、原始报价、分级上下限、改派数与最优性依据。
- `quality-expression` 按获准整数样例验算，`quality-boundary` 检查成对增量。`quality-equivalence` 全域比较批准的原始整数公式和迁移稿，覆盖不全为待核。
- `quality-audit` 比较多份回读。`quality-decisions` 分开报告审核表与被审对象。使用 `case_index.identity.required` 中的原编号逐项核实，勿照搬示例前缀或按位置转换。
- `handoff` 先预览，按编号核对后再带回 `offer_sha256` 和逐项选择。`hold` 或未解决的冲突会阻止整批取件。`--emit-selected` 仅输出已通过的内容，核实退出码、内容摘要及落地回读。未获准不得代写、代发或审批。

单件模式每次一份当前目录下的普通文件，最大 16 MiB。条件 JSON 序列化后最多 4096 字符。仅传用户确认的参数，不传凭据。文件过大或环境不支持时改在可信桌面检查原件。

| 目标 | 条件结构 |
|---|---|
| JSON 整体值 | {"json_exact":{"count":2}} |
| Python 函数签名 | {"python_signature":{"name":"run","args":["path"],"kwonly":[]}} |
| PCM WAV | {"pcm_wave":{"rate":48000,"channels":2,"bits":16,"frames":48000}} |
| 图片尺寸 | {"width":1280,"height":720} |
| STL、OBJ 外形 | {"unit":"mm","size_mm":[40,30,20],"tolerance_mm":0.05} |
| DXF 图块与文字 | {"cad":{"blocks":{"V":1},"no_text":true}} |
| STEP、STP 装配 | {"cad":{"solids":2,"min_clearance_mm":0.1,"no_interference":true}} |
| 推箱子关卡 | {"kind":"sokoban","level_count":3} |
| Step 5 逐项回放 | {"indexed_review":{"kind":"room","ids":["G1"]}} |

逐项回放输入须带原始编号、输入数据和首判，不能用待验答案替代原始数据。逐项结果用 object_status 判断成品，用 original_accuracy 和 final_accuracy 分别表示原判及复审。综合状态保留独立验收中的失败。

复核模式由调用方声明。只在真实首判存在时传 --independent pass、fail 或 review 及 --reviewer。Step 5、Sol、Terra、Luna 可在冲突时复验，使用 step-5、gpt-6.2-sol、gpt-6.1-terra、gpt-6-luna。其他型号传 unknown。仅按提供的证据判断。

### 项目清单与专项字段

~~~json
{"files":{"R1":{"name":"route.json","rules":{"json_exact":{"armed":true}},"independent":"pass","evidence":"fail"}},"groups":{"StageA":["R1"]}}
~~~

- 只从标准输入接收批准的 UTF-8 JSON，最多 512 KiB。files 以编号为键，1 至 64 件，每件必须有当前目录文件名和明确规则。groups 列出最多 128 组依赖。可附 expected_groups 对照原始清单，逐组核对缺失和多余编号。文件名不能重复，不递归寻找文件。
- independent 为已保留的原判，evidence 为文字证据对应的结论，均可省略或传 pass、fail、review。顶层 reviewer 仅按已知型号填写，默认 unknown。增强型号遇冲突时用同一份快照按相同规则复算一次。其余只标记冲突。复算不能证明原始条件正确。
- 输出 file_bits、group_bits 按 file_order、group_order 编号，1 为所列技术条件通过，0 为不合格，? 为未确认。用 file_counts 和 group_counts 读取合计。技术清单不覆盖主观听审、实物试装或其他独立发现。对照 conflicts、needs_review 及各组 blocked、pending、review，不得自动放行有争议的文件或依赖它的场次。
- 图片可加 alpha_bounds 数组，顺序为左、上、右、下，从零开始，归一 EXIF 后检查所有非零透明度像素，边界可取。全透明图需复核。pcm_wave 内加 require_signal 为 true 时逐声道检查全程数字静音，8 位以 128 为中点。不能排除极低电平或短促噪声。
- python_signature 内加 half_up_rates 数组，如 [44100,48000]。仅适用 args 为 ["ms"]、kwonly 为 ["rate"] 的独立毫秒转帧函数。对 0 至 600000 的整数毫秒检查就近取整、恰半进位。仅解释白名单中的单一算术返回式，不执行被验文件。超出支持范围须另验。

## 业务验收

先把原始要求按编号保存，记录独立判断，再读本次成品。每件只选一个规则对象。合同或文案未指定专项时，Word 的通过只表示文件结构正常。不要传入客户隐私、凭据或真实业务库。结果会回显规则，敏感材料在本地脱敏。

- **合同** 用 contract 核对 DOCX、TXT 或 MD 内明确标记的主体、金额、分期、日期、必含和禁用条款。以分为单位。合同技术通过仍需逐条审阅语义和最终签署版本。
- **文案** 用 copy 核对非空白字符数、精确词句和次数、命名字段及数字串。示例为 {"copy":{"required":["凭票入场"],"forbidden":["免费"],"numbers":["80"]}}。仍须核对事实来源。
- **数据变更** 用 database 核对独立批准的 key、before、update、insert、delete 与完整写入证据。JSON 的 affected 须和目标行数一致，retry 与 rollback 可设为 true。只用关闭后的 SQLite 独立副本及受控的测试库，SQL 只查风险。禁止让检查器执行写入、接入生产库或把回读样本说成已提交。
- **逐项需求** 用 requirements 的 source 与 checks 对照编号和成品。如 {"requirements":{"source":{"Q1":"数量必须为2"},"checks":{"Q1":{"path":"/quantity","op":"eq","value":2}}}}。原话只按有限句式核对操作和值。核对路径与未覆盖原文，待审项单列。

使用 --project - 的手机脚本或桌面 project 命令时，逐件看 file_bits、issues 和 needs_review，再核对分组。已核过来源和版本的执行脚本直接按入口调用，避免将整段源码或完整项目回执重复送入模型上下文。保存完整回执，优先提取版本、计数、冲突、失败项与待查内容。

## 明细对账

原始要求是订单编号与行号合成唯一键，按整数分核对实付。已批准来源为两行，实交文件只包含目标数组。

~~~json
{"reconcile":{"keys":{"id":"order","line":"seq"},"fields":{"cents":"net"},"expect":[{"id":"A","line":1,"cents":780},{"id":"A","line":2,"cents":220}]}}
~~~

实交数组可换序。提交 `[{"order":"A","seq":2,"net":221},{"order":"A","seq":1,"net":779}]` 时总额相同，两行均有差异。locations按1开始的行号定位，最多展示前12处，differences列全量计数。原始记录自身重键时先补证，实交重键判错。只核对声明列。规则超过4096字符时改用已独立登记的expect_sha256，实交包传baseline与observed两个数组。核对摘要时使用原表按键排序、无额外空格、保留Unicode的UTF-8 JSON。

## 三十个专项

用 `--capabilities` 查询可用领域。`--example workflow` 展示工作流的批准条件和证据格式。实际调用时给 `--file` 传附件文件名，`--rules` 传完整JSON字符串。单项条件放 `audit.domain` 和 `audit.expect`。所有编号和尺寸按委托方原始要求确认。

批次放一个JSON附件，其中manifest按编号列批准的专项条件，records按同一编号列交付证据。用独立取得的批准清单规范摘要提交 `audit_set.manifest_sha256`，原判放 `audit_set.independent`。最多48项，整件上限2 MiB。查看 `items[0].details.verdicts` 和 `case_index`，精简回执直接在 `items[0]` 下读取。冲突要对照原件，分别报告原判、专项和最终判断。缺少批准摘要时先取得原始验收条件，不要从交付物自证。

保留批准条件的原始语句可使用 `audit.trace`。直接解析或命中预先登记的观测摘要为E2。要达到E3，另需不同来源的独立读数与已登记摘要、逐项路径匹配。仅靠两份文件名不能证明来源。用 `audit.previous` 对照同条件历史，规则改变时先重新建立可比基线。
