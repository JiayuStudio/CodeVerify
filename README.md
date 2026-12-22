# JIAYU CodeVerify

JIAYU CodeVerify 是为 **Step Code 和 Codex** 开发的本地验收插件，用来检查 AI 交付的代码、CAD 图纸、三维模型和游戏数据是否符合原始要求。

模型通过 MCP 提交文件路径和验收条件，插件在授权目录内只读检查成品，返回实测值、与要求的偏差和待复核项。模型可以据此定位错误，修改后再用同一组条件复测。

**Windows x64 预览版**　[安装与试用](WINDOWS.md) · [下载测试分支 ZIP](https://github.com/JiayuStudio/CodeVerify/archive/refs/heads/windows-preview.zip) · [Windows 自动测试](https://github.com/JiayuStudio/CodeVerify/actions/workflows/windows.yml)

## Step 5 实测提升

| 验收任务 | 独立首判正确率 | 加入实测值后复审 | 正确率净增 | 总 token 变化 |
|---|---:|---:|---:|---:|
| [CAD 图块与实体 · 72 题](benchmarks/cad/README.md) | 87.50%（63/72） | **98.61%（71/72）** | **+11.11 个百分点** | +63.83% |
| [三维装配与游戏碰撞回放 · 96 题](benchmarks/README.md) | 64.58%（62/96） | **100%（96/96）** | **+35.42 个百分点** | +20.19% |

**CAD 测试中，误放行从 5 次降至 0 次，误拒从 4 次降至 1 次。** 改对的 8 题中，4 题涉及 DXF 图块坐标，3 题涉及 DWG 图块坐标，1 题涉及 STEP 实体体积。

同样复审一次，不加插件时答对 60/72（83.33%），加入实测值后多答对 11 题，正确率高 **15.28 个百分点**。两轮合计用量从 59,808 降至 58,190 token，减少 2.71%。

两组测试均使用合成题，由测试脚本调用插件并把测量值交给 Step 5。表中增幅均相对首判计算。早期 96 题按答案内容计分，未设无插件复审组。结果仅适用于对应测试，未衡量模型自主调用插件的频率。

[CAD 逐题结果](benchmarks/cad/decisions.csv) · [测量记录](benchmarks/cad/measurements.json) · [原始答卷与用量](benchmarks/cad/sessions.json) · [离线计分脚本](benchmarks/cad/replay.py)

## 客户端与模型适配

| 客户端 | 安装方式 |
|---|---|
| Step Code | 导入套件内的 `codeverify-lab-0.10.0.zip`，或添加[社区插件源](MARKETPLACE.md) |
| Codex | 添加套件根目录为本地插件源，安装 `codeverify-lab@jiayu-studio` |

| 模型 | 验收方式 |
|---|---|
| Step 5 | 首判与实测冲突时自动复验一次，支持按编号逐项复核装配和碰撞回放 |
| GPT-6.2 Sol、GPT-6.1 Terra、GPT-6 Luna | 首判与实测的通过、失败结论冲突时自动复验一次 |
| GPT-6.3 Astra、型号未知 | 提供补充测量数据和差异记录 |

型号由调用方声明，插件无法核实实际型号。前述正确率数据仅来自 Step 5。

## 可验收的文件与项目

| 类型 | 检查内容 |
|---|---|
| DXF、DWG | 图块变换后的坐标、图元数量、文字残留、直线与圆弧几何。DWG 经 LibreDWG 转换，转换保真度需人工复核 |
| STEP、STP | 实体有效性、外形尺寸、体积、装配间隙和干涉 |
| STL、OBJ | 网格尺寸及几何检查，二进制 STL 可进一步检查封闭性 |
| Python、JSON | 函数签名、数据结构与指定值 |
| 游戏数据 | 推箱子关卡可解性、碰撞回放中的事件顺序和时间 |
| 图片、PCM WAV、XLSX、PPTX | 图像尺寸和比例、音频采样参数与帧数、文档包结构 |

插件按传入的条件检查。图形外观、交互体验和未指定的工程公差仍需单独验收。

## macOS 正式版安装 v0.10.0

**运行环境**　macOS、Python 3.11 及以上。CAD 功能需额外安装依赖，推荐 Python 3.13。

1. [下载双端安装套件](https://github.com/JiayuStudio/CodeVerify/releases/download/v0.10.0/JIAYU-CodeVerify-0.10.0.zip)，解压外层 ZIP。
2. 按[安装与授权指南](INSTALL.md)选择项目目录，使用图纸或实体检查时先[启用 CAD](INSTALL.md#启用-cad)。
3. 在客户端安装插件，重开会话，通过 `/mcp` 确认连接。可在工具记录中查看 `verify_check` 实际检查的文件与结果。

[发布说明](https://github.com/JiayuStudio/CodeVerify/releases/tag/v0.10.0) · [验收规则](codeverify-stepcode/skills/codeverify-lab/SKILL.md) · [实现原理](ARCHITECTURE.md) · [构建与测试](RELEASING.md) · [反馈问题](https://github.com/JiayuStudio/CodeVerify/issues)

## 来源与许可

本项目由 JIAYU STUDIO 独立维护，源自 [StepX Neo 研究所的 0.5.1-rc.4 版本](https://github.com/JiayuStudio/stepx-neo-lab/tree/codeverify-v0.5.1-rc.4/guides/step-code-codeverify)。

JIAYU STUDIO 原创且有权授权的代码和脚本按 [MIT 许可](LICENSE) 提供，另有声明的文件除外。文档、图示、视频、声音、品牌和第三方内容保留各自权利。
