# 从源码生成发布套件

保持仓库根目录名为 CodeVerify。市场来源和 ZIP 导入共用 [codeverify-stepcode](codeverify-stepcode/) 下的代码。

1. 核对 [插件清单](codeverify-stepcode/step.plugin.json) 的版本、市场索引和变更说明。用 [开发说明](codeverify-stepcode/README.md) 中的命令在独立测试环境执行全部测试，运行 `python3 -IB benchmarks/field/replay.py` 核对本版逐件结果、原件回读与计分，再执行 `python3 -IB benchmarks/quality/replay.py` 核对历史结果，再分别运行 `python3 -IB benchmarks/replay.py` 和 `python3 -IB benchmarks/cad/replay.py`。确认安装包通信测试未跳过。
2. 在仓库根目录执行下方命令。脚本使用标准库，按文件清单打包，拒绝覆盖已有的不同内容。产物在 `dist/`。
3. 解压新套件，按 [首次安装](INSTALL.md) 验证安装、授权、真实工具调用和撤销。再用 [插件源](MARKETPLACE.md) 核对相同的版本与运行结果。
4. 发布时附上套件和校验文件。视频和字幕须经单独审核授权。仅在附件已公开且链接核验成功后加入文档。
5. 发布后在新环境从公开仓库试装，读取发布附件并核对 SHA-256。不要在同一版本下替换已发布文件。

~~~sh
python3 -IB tools/build_release.py
~~~

外层套件保留安装说明、源码、测试、图解、示例和许可。内层 ZIP 由 [pack.py](codeverify-stepcode/pack.py) 的固定清单生成。进入解压后的根目录，可运行 `shasum -a 256 -c SHA256.txt` 核对套件内容。

完整套件中的 codeverify-lab 插件 ZIP 用于 macOS Step Code。Windows 从源码生成本机配置，移动端使用另外两份入口。

[项目首页](README.md) · [版本与下载](https://github.com/JiayuStudio/CodeVerify/releases)

## 每个版本的七端适配与接入教程

在仓库和解压后的完整套件各跑一次[验收命令](TESTS.md)。`benchmarks/domains/replay.py`逐题核对两种工作方式、三种计分、两张CSV和离线网页。`benchmarks/upgrade/compare.py`重放不加插件、0.9与1.0三组计价答卷。核对逐项增幅的分母。直接审查和编程复核不能合算成两倍题量。

更新实测报告时，在新打包的套件中依次运行 `python3 -IB benchmarks/assisted/replay.py`、`python3 -IB benchmarks/upgrade/engines.py`、`python3 -IB benchmarks/upgrade/replay.py`。前者核对各阶段交付、逐题表和离线报告，后两项分别核对内核结果和两版模型交付。新成绩需要独立记录原始输入、版本与实际答卷，标签和首屏说明须对应同一套结果。

每次升级都要同步维护 Step Code、Codex、Step Studio、手机 Amoo、Grok Bot、MiniMax Code 和 DeepSeek Harness。前两个桌面入口覆盖 macOS 与 Windows，新增三个本机 MCP 入口目前覆盖 macOS。每次修改核心后从源码重新打包，禁止沿用旧手机脚本或旧附件校验值。

1. 同步两个插件清单、portable.VERSION 和版本断言。运行 `python3 -IB tools/test_clients.py`，检查七份教程、包内版本、两个移动端入口的内容与哈希、单文件正反例、项目依赖清单、拒绝路径及独立重建。macOS 与 Windows 另跑各自工作流。
2. 运行 `python3 -IB tools/build_release.py`。完整套件内含桌面入口、Step Studio 源码 ZIP、Amoo 纯文本脚本、两份按版本生成的接入说明和 docs/clients 目录。单独提取移动端文件可运行 `python3 -IB tools/build_mobile.py`。
3. 对照[七端教程](docs/clients/README.md)逐端执行。Step Code 和 Codex 各自验证安装、新会话、通过、失败与授权撤销。Step Studio 验证最新私有技能预览的真实工具输出。Amoo 验证附件哈希、自检、新会话复用及实际文件正反例。
4. 在本版测试记录逐项列出通过、失败或未验证的入口、运行环境和依赖。桌面 CI、打包测试和旧版回执均不能替代本版平台实测。缺项不得标成已实测支持。更新安装、验证、升级与撤销说明，跨端差异须在首页标注。
5. 仓库预览下载区随版本同步。先将上一版 downloads 目录移到仓库外保留，在源码仓库执行 `python3 -IB tools/preview.py --export`，同步首页、分端教程的版本链接。导出后用 `python3 -IB tools/preview.py` 检验下载件与源码，执行 `python3 -IB benchmarks/clients/replay.py` 重放移动端历史答卷。新版本实测应单独留档。公开前检查清单、压缩成员、提交身份、隐私与许可。

6. 核对 Mac 共用入口的三份教程、命令、配置与技能。使用独立环境执行 `python3 -IB tools/test_macos_mcp.py`。客户端测试另查本机实际加载、版本、正反例、改进卡与授权外拒绝。更新后重新连接，检查是否仍有旧版服务。按实际覆盖记录原生界面、适配层、本地脚本和在线测试。

## 30项专项与真实端验证

- 完整套件和解压副本分别跑`benchmarks/field/replay.py`，查冻结要求、原件字段、判据、实测答卷与用量。每端再做[三件交付复验](docs/clients/README.md#三件交付复验)，核对原判保留、冲突重跑、重复回读和缺证。数据与脚本均须使用本次对应的清单。
- 每次升级在真实连接重新探测版本。区分单文件脚本、平台封装和服务进程。Studio记录私有构建和脚本摘要，Amoo在新会话确认实际加载，桌面保留逐轮回读和拒绝越界的证据。Windows实机、兼容层、桌面客户端、工具回放分别列示。
- 需要更新收益数据时，在模型测试前固定批准要求、样本和答案。两组使用同一份初判。先保存普通复审，再保留辅助复审中的纠正、改错、未决、新增开销和失败尝试。工具可用性和会话上下文有差异时分别报告，开发调试和正式统计分开。

## 四项业务回归

每版同步维护七端教程、三篇专项说明、安装与能力探测。检查源代码、压缩包和手机脚本所列 business 均包含 contract、copy、database 和 requirements。以独立测试项目验证正常与异常输入、范围外数据、待审和冲突状态。需重新核实 Windows 实机、手机端执行与模型实测结果，勿将本地回放当作端上实测。
