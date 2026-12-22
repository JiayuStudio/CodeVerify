# JIAYU CodeVerify

JIAYU CodeVerify 是面向 **Step Code、Codex、Step Studio 和手机 Amoo** 的文件验收工具，用来检查 AI 交付的代码、CAD 图纸、三维模型和游戏数据是否符合原始要求。

桌面端通过 MCP 只读检查授权项目，Step Studio 和 Amoo 通过 Python 脚本逐件核对获准附件。各端共用检查核心，返回实测值、与要求的偏差和待复核项。移动端以所在工作区实际具备的依赖为准。

## Step 5 实测提升

| 验收任务 | 独立首判正确率 | 加入实测值后复审 | 正确率净增 | 总 token 变化 |
|---|---:|---:|---:|---:|
| [CAD 图块与实体 · 72 题](benchmarks/cad/README.md) | 87.50%（63/72） | **98.61%（71/72）** | **+11.11 个百分点** | +63.83% |
| [三维装配与游戏碰撞回放 · 96 题](benchmarks/README.md) | 64.58%（62/96） | **100%（96/96）** | **+35.42 个百分点** | +20.19% |

**CAD 测试中，误放行从 5 次降至 0 次，误拒从 4 次降至 1 次。** 改对的 8 题中，4 题涉及 DXF 图块坐标，3 题涉及 DWG 图块坐标，1 题涉及 STEP 实体体积。

同样复审一次，不加插件时答对 60/72（83.33%），加入实测值后多答对 11 题，正确率高 **15.28 个百分点**。两轮合计用量从 59,808 降至 58,190 token，减少 2.71%。

两组测试均使用合成题，由测试脚本调用插件并把测量值交给 Step 5。表中增幅均相对首判计算。早期 96 题按答案内容计分，未设无插件复审组。结果仅适用于对应测试，未衡量模型自主调用插件的频率。

[CAD 逐题结果](benchmarks/cad/decisions.csv) · [测量记录](benchmarks/cad/measurements.json) · [原始答卷与用量](benchmarks/cad/sessions.json) · [离线计分脚本](benchmarks/cad/replay.py)

## 手机端实测 · 三维装配与游戏碰撞回放

| 入口 | 独立首判 | 无插件复审 | 调用 CodeVerify 后 | 相对首判 | 相对普通复审 |
|---|---:|---:|---:|---:|---:|
| Amoo | 22/24（91.67%） | 22/24（91.67%） | 24/24（100%） | +8.33 个百分点 | +8.33 个百分点 |
| Step Studio 插件构建器 | 24/24（100%） | 24/24（100%） | 24/24（100%） | 0 个百分点 | 0 个百分点 |

两端使用同一组 24 道合成题，按首判、无插件复审、指定调用插件的顺序测试。样本取自上面的 96 题，不重复合计。客户端未提供可核实的 token 统计。结果只代表这轮答卷。[逐题答卷、测试条件与复算方法](benchmarks/clients/README.md)

## 客户端与模型适配

| 客户端 | 安装方式 |
|---|---|
| [Step Code](docs/clients/step-code.md) | macOS 导入内层 ZIP，Windows 导入本机生成的 ZIP |
| [Codex](docs/clients/codex.md) | macOS 或 Windows 添加本地插件源 |
| [Step Studio](docs/clients/step-studio.md) | 手机插件构建器附加 .py.txt，私有预览名为 JyVerify |
| [手机 Amoo](docs/clients/amoo.md) | 发送 Python 文本附件，已验证脚本调用及跨会话复用 |

[四端接入与验证](docs/clients/README.md) · [Windows 环境](WINDOWS.md) · [构建多端套件](RELEASING.md)

| 模型 | 验收方式 |
|---|---|
| Step 5 | 首判与实测冲突时自动复验一次，支持按编号逐项复核装配和碰撞回放 |
| GPT-6.2 Sol、GPT-6.1 Terra、GPT-6 Luna | 首判与实测的通过、失败结论冲突时自动复验一次 |
| GPT-6.3 Astra、型号未知 | 提供补充测量数据和差异记录 |

型号由调用方声明，插件无法核实实际型号。桌面 Step 5 数据与移动端测试分开统计。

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

## 安装与更新

[下载四端预览套件 0.11.0-beta.2](https://github.com/JiayuStudio/CodeVerify/raw/refs/heads/main/downloads/JIAYU-CodeVerify-0.11.0-beta.2.zip) · [校验值](https://github.com/JiayuStudio/CodeVerify/blob/main/downloads/SHA256.txt)

从源码运行 `python3 -IB tools/build_release.py`，解压 dist 内的完整套件，按[分端接入教程](docs/clients/README.md)操作。手机和 Studio 使用平台执行工作区，只发送获准交给平台的文件。

[已发布版本](https://github.com/JiayuStudio/CodeVerify/releases) · [验收规则](codeverify-stepcode/skills/codeverify-lab/SKILL.md) · [实现原理](ARCHITECTURE.md) · [反馈问题](https://github.com/JiayuStudio/CodeVerify/issues)

## 来源与许可

本项目由 JIAYU STUDIO 独立维护，源自 [StepX Neo 研究所的 0.5.1-rc.4 版本](https://github.com/JiayuStudio/stepx-neo-lab/tree/codeverify-v0.5.1-rc.4/guides/step-code-codeverify)。

JIAYU STUDIO 原创且有权授权的代码和脚本按 [MIT 许可](LICENSE) 提供，另有声明的文件除外。文档、图示、视频、声音、品牌和第三方内容保留各自权利。
