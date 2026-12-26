# Step Code 接入

[下载七端套件 1.0.0](../../downloads/JIAYU-CodeVerify-1.0.0.zip) · [校验值](../../downloads/SHA256.txt)

## 安装

先解压 JIAYU-CodeVerify 外层套件，保留解压目录。一次只启用一个 `codeverify-lab`。

- **macOS**　在套件根目录打开终端，执行 `python3 -IB codeverify-stepcode/prepare.py --project "$HOME/Documents/我的测试项目"`。将路径替换为已存在的独立项目目录。在 Step Code 的插件管理中导入外层根目录下的 `codeverify-lab-版本号.zip`。从源码安装时先执行 `python3 -IB codeverify-stepcode/pack.py`，导入生成在 codeverify-stepcode 内的 ZIP。
- **Windows x64**　在套件根目录打开 PowerShell，执行 `py -3.13 -IB .\codeverify-stepcode\prepare.py --project "$HOME\CodeVerify-Projects\Demo"`。请先创建该私有目录，见[Windows 安装指南](../../WINDOWS.md)。在插件管理里导入本机生成的 `%USERPROFILE%\CodeVerify-Lab\windows\codeverify-lab-windows.zip`。此文件含本机路径，不要转发。

如需 DXF 和 STEP，给上述准备命令追加 `--cad`。macOS 上的 DWG 另需安装 LibreDWG，转换后仍要检查保真度。Windows 预览暂不转换 DWG。

## 验证

重开会话，查看 `/mcp`。让助手调用 `verify_capabilities` 并确认 `approved_scope=project` 和版本。再运行[正反例](README.md#正反例)。验收时查看 `verify_check` 的文件名、规则和结果，单靠开关状态无法确认工具是否运行。

多件文件共同影响同一场次时，按[项目验收](README.md#项目验收)核对清单后另用 `portable.py project` 命令检查。MCP 仍限单件。请按文件名核对每个受影响的场次，并处理所有冲突和未覆盖项。

## 业务验证

在Step Code中调用 verify_capabilities，核对该工具返回的 business 包含 contract、copy、database 和 requirements。按[业务验收](README.md#业务验收)跑票价 80 元的正例和 800 元的反例，再选择要核对的专项。确认版本、规则和原始文件一致，分别列出失败和待查项。SQL 仅检查文本，禁止连接生产库。合同技术项通过仍需核对条款语义。

## 1.0.0 候选复验

在Step Code另开任务，确认当前插件已更新并能读取本次项目。调用 `verify_capabilities` 时传 `domain="quality-boundary"`。将样例的 `input` 另存为 `probe.json`，实际调用 `verify_check` 并传示例规则。可让Step 5或DeepSeek V4.1 Flash分别给出原稿及另一种实现，再用各自会话的回执逐一核对。

预期看到原稿不合格，数量12933增至12934时总价下降38772。建议还要核实。参见[逐项验证](README.md#100-候选复验)和[分配、计价、判定表与按编号交付](../quality.md)。

## 1.0.0 工作流与复验

在Step Code的`/mcp`核对项目授权，调用`verify_capabilities`查询workflow示例。核对工具读到的是保存后的文件。Step 5可保留初判后再逐件看分歧，出现数值冲突时请列出实际字段、单位和计算过程。

按[三件交付复验](README.md#三件交付复验)确认已加载30个专项、单批上限48件。核对`case_index`中的通过、失败、待核各一件，分歧两件且均有复验记录。详见[可验内容与边界](../field-audit.md)。

## 试验明细对账

重新连接后调用verify_capabilities核实版本为1.0.0。将两份合成回读放进现有授权目录，用verify_check分别传入文件名和同一份规则。 参见[原始清单、映射规则和正反例](../reconcile.md)。posted.json应通过并拦截5个反例。wrong.json应未通过，实交第2、3行的net列有误。完整回执可查看locations，复测时展示report.card。不得用交付的回读反推审批数据。

## 更新与撤销

升级时保留旧包，在新套件上重新准备并导入对应内层 ZIP，停用旧来源，重开会话复测。[插件源](../../MARKETPLACE.md)用户需确认来源与安装版本一致。撤销时把准备命令的 `--project` 及路径换成 `--revoke`。新连接仅允许独立 inbox，完全停用请移除插件。

## 游戏回放与反例

Step Code在已授权项目用MCP调用 verify_capabilities(domain="game") 查看样例。按批准的设计清单提供audit.expect，用verify_check读取实际游戏回放。核对版本、证据来源、事件和读档值、mutations.cases及未确认项。样例中余额6应通过，保存副本仅把save改成5应失败。不要用示例数据替代真实交付。详见[专项示例与边界](../audit.md)。

## 每轮结果卡

每次验收后在对话中展示report.card。同一MCP连接中使用同一路径和同一条件，程序自动对照上一轮。独立命令复测可加 --previous - 并通过标准输入首行传入上次单行JSON回执。本轮修复、新增问题和证据待查分别列出。[操作和离线历史报告](../reports.md)
