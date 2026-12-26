# Codex 接入

[下载七端套件 1.0.0](../../downloads/JIAYU-CodeVerify-1.0.0.zip) · [校验值](../../downloads/SHA256.txt)

## 安装

需要支持本地插件源的 Codex CLI。从解压后的套件根目录执行命令。项目路径须指向当前用户拥有的独立子目录，授权前先确认其中只有允许检查的文件。

**macOS**

用访达解压完整套件，或使用系统的 `ditto -x -k` 命令。使用 Python 的 zipfile 解压可能丢失启动脚本的执行权限，导致安装成功后看不到 verify_check。若发生这种情况，请按上述方式重新解压已核验的完整包，再从新的目录安装。在源码根目录执行 `test -x codeverify-stepcode/start.sh` 可提前核对。

~~~sh
python3 -IB codeverify-stepcode/prepare.py --project "$HOME/Documents/我的测试项目"
codex plugin marketplace add "$PWD"
codex plugin add codeverify-lab@jiayu-studio
~~~

**Windows x64**

先按[Windows 安装指南](../../WINDOWS.md)建立本机 NTFS 私有测试目录，在套件根目录执行。

~~~powershell
py -3.13 -IB .\codeverify-stepcode\prepare.py --project "$HOME\CodeVerify-Projects\Demo"
codex plugin marketplace add "$HOME\CodeVerify-Lab\windows"
codex plugin add codeverify-lab@jiayu-studio
~~~

启用 DXF、STEP 时在准备命令末尾追加 `--cad`。Windows 预览暂不支持 DWG。请保留套件和本地插件源目录。

## 验证

在授权项目中新开会话，查看 `/mcp`。要求执行 `verify_capabilities`，核对版本和 `approved_scope=project`。用[正反例](README.md#正反例)调用 `verify_check`，核对报告中实际收到的规则。不要在未授权目录复用上一轮的验收结论。

需要检查文件间的依赖关系时，请先按[项目验收](README.md#项目验收)核对清单。另用 `portable.py project` 命令从标准输入读取清单，MCP 仍限单件。核对文件及分组结果、冲突和待复核项。

## 业务验证

在Codex中调用 verify_capabilities，核对该工具返回的 business 包含 contract、copy、database 和 requirements。按[业务验收](README.md#业务验收)跑票价 80 元的正例和 800 元的反例，再选择要核对的专项。确认版本、规则和原始文件一致，分别列出失败和待查项。SQL 仅检查文本，禁止连接生产库。合同技术项通过仍需核对条款语义。

## 1.0.0 候选复验

在已经启用该插件的项目中新开会话。通过 `verify_capabilities` 获取 `domain="quality-boundary"`，将 `input` 放入获准目录的 `probe.json`。通过 `verify_check` 核对这份文件和样例规则。核对响应所属工具、实际文件摘要及授权范围。

预期看到原稿不合格，数量12933增至12934时总价下降38772。建议还要核实。参见[逐项验证](README.md#100-候选复验)和[分配、计价、判定表与按编号交付](../quality.md)。

## 1.0.0 工作流与复验

用插件的MCP工具执行，先核对当前授权根，再传工作流文件名和独立的规则对象。仅加载技能说明而未出现`verify_check`的回执时，检查服务能否启动。

按[三件交付复验](README.md#三件交付复验)确认已加载30个专项、单批上限48件。核对`case_index`中的通过、失败、待核各一件，分歧两件且均有复验记录。详见[可验内容与边界](../field-audit.md)。

## 试验明细对账

重新连接后调用verify_capabilities核实版本为1.0.0。将两份合成回读放进现有授权目录，用verify_check分别传入文件名和同一份规则。 参见[原始清单、映射规则和正反例](../reconcile.md)。posted.json应通过并拦截5个反例。wrong.json应未通过，实交第2、3行的net列有误。完整回执可查看locations，复测时展示report.card。不得用交付的回读反推审批数据。

## 更新与撤销

重新准备新套件，更新本地插件源和已安装插件，重开会话后核对版本。如果旧源指向历史解压目录，保留回退副本，在插件管理中切换至新目录。将准备命令的 `--project` 和路径改为 `--revoke` 可撤销项目。执行 `codex plugin remove codeverify-lab@jiayu-studio` 可移除插件。

## 游戏回放与反例

已接入该插件的独立测试环境可调用 verify_capabilities(domain="game") 查看样例。按批准的设计清单提供audit.expect，用verify_check读取实际游戏回放。核对版本、证据来源、事件和读档值、mutations.cases及未确认项。样例中余额6应通过，保存副本仅把save改成5应失败。不要用示例数据替代真实交付。详见[专项示例与边界](../audit.md)。

## 每轮结果卡

每次验收后在对话中展示report.card。同一MCP连接中使用同一路径和同一条件，程序自动对照上一轮。独立命令复测可加 --previous - 并通过标准输入首行传入上次单行JSON回执。本轮修复、新增问题和证据待查分别列出。[操作和离线历史报告](../reports.md)
