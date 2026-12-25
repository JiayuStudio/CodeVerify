# v0.14.0 七端验证记录

[七端安装、验证与撤销](../../docs/clients/README.md) · [逐件数据与分轮回执](clients.json) · [Step 5 的143件对照](README.md)

2026年12月26日使用合成数据复测。下表按实际调用入口列出覆盖范围。四个桌面入口共用一组样例，两份移动端交付件共用另一组样例，均按端计数。只有Step Code跑了本轮在线模型对照。

| 入口与教程 | 本轮实际操作 | 结果与边界 |
|---|---|---|
| [Step Code](../../docs/clients/step-code.md) | Mac隔离安装插件、启用、调用本地MCP、撤销授权。另用CLI指定step-5、高推理等级 | 12/12合格样例，拦截37/37个反例。模型判定见[对照表](README.md) |
| [Grok Bot](../../docs/clients/grok-bot.md) | Mac本机连接器命令和MCP进程 | 12/12，拦截37/37。未重测在线对话 |
| [MiniMax Code](../../docs/clients/minimax-code.md) | Mac内置技能注册和MCP连接池 | 12/12，拦截37/37。未重测在线对话 |
| [DeepSeek Harness](../../docs/clients/deepseek-harness.md) | Mac桌面技能加载与Cordis MCP客户端 | 12/12，拦截37/37。未重测在线对话 |
| [Amoo](../../docs/clients/amoo.md) | 在Mac本地执行交付的 `.py.txt` 脚本 | B、C、D三批93/93，未重测手机会话 |
| [Step Studio](../../docs/clients/step-studio.md) | 在Mac本地解压技能ZIP并执行 | 同三批93/93，未重测云端预览 |
| [Codex](../../docs/clients/codex.md) | 插件清单、打包和MCP入口检查 | 未做本版交互式会话验收 |

**怎样读这些数字**　桌面先跑[十二领域的合格样例](../../examples/audit/plan.json)，再逐项在副本里注入已知错误。移动端交付件用28件票务、40件巡演和25件系统移交样例，对照[逐项答案](decisions.csv)中的 `truth`。每批都含不合格文件，项目退出码1符合预期。93件不含需要桌面CAD依赖的A批。上述数据不能用于估算客户端自动调用率或在线模型的净收益。

## 同一张表连续验三次

四个Mac入口都用[相同的三行对账样例](../../docs/reconcile.md)。第2行多100，第3行少100，合计仍一致。

1. 保留原判“通过”，逐笔比对定位到第2、3行。结论发生冲突，同一快照再按列排序核验，仍然失败。
2. 更正两格后通过。结果卡记录修复1个检查项，4个反例全部被拦截。两格差异对应同一个逐列检查项。
3. 原样再测，新增修复为0。四端的记录见 `desktop_macos.reconcile`。

## 安装后另做的两次 Step 5 补测

两次均通过隔离适配器明确调用已安装的Step Code服务，共8,739个token。它们不计入143件主样本，也不改写主测试错题。

| 测试 | 实际观察 | token |
|---|---|---:|
| 行数与总额不变的票务表 | 第一次找出1笔重单、1笔漏单。第二次确认修复2项并核实1项，第三次无新增修复 | 4,525 |
| A12要求数量为17，计划18、实交17 | 未指定批准字段时待核，指定实交时通过，指定计划时失败 | 4,214 |

A12的三次分类均正确，模型随后声称两个字段无法同时满足条件，这句话缺少依据。计划和实交可以同时为17。改动验收条件也不能算作修复文件。数据文件仅保留核验所需的工具回执和统计。

## 系统验证

- macOS的Python 3.11与3.13各通过181项测试。
- Windows x64预览先在Wine下使用Windows Python 3.13执行141项，140项通过，1项仅适用于POSIX。GitHub托管的[原生Windows测试](https://github.com/JiayuStudio/CodeVerify/actions/workflows/windows.yml)单独列出，按对应版本查看。它覆盖安装脚本、授权、MCP与CAD检查，未验证用户电脑的客户端界面。
- [macOS回归](https://github.com/JiayuStudio/CodeVerify/actions/workflows/macos.yml) · [七端打包检查](https://github.com/JiayuStudio/CodeVerify/actions/workflows/clients.yml)
