# CodeVerify 分端接入

[下载四端预览套件 0.11.0-beta.2](https://github.com/JiayuStudio/CodeVerify/raw/refs/heads/main/downloads/JIAYU-CodeVerify-0.11.0-beta.2.zip) · [校验值](https://github.com/JiayuStudio/CodeVerify/blob/main/downloads/SHA256.txt)

| 入口 | 交付物 | 在哪里执行 |
|---|---|---|
| [Step Code](step-code.md) | macOS 插件 ZIP 或 Windows 本机生成的 ZIP | 桌面授权目录 |
| [Codex](codex.md) | 本地插件源与 MCP | 桌面授权目录 |
| [Step Studio](step-studio.md) | 手机使用 .py.txt 和构建指令，支持 ZIP 的入口可用源码包 | 支持执行脚本的技能工作区 |
| [手机 Amoo](amoo.md) | 可审阅的 Python 文本和校验指令 | Amoo 执行工作区 |

桌面支持 macOS 与 [Windows x64 预览](../../WINDOWS.md)。手机与 Studio 不继承桌面目录授权，也不需要连接桌面 MCP。只有经同意的文件才能交给平台处理。

## 只下载手机所需文件

[两端共用脚本](https://github.com/JiayuStudio/CodeVerify/raw/refs/heads/main/downloads/CodeVerify-Amoo-0.11.0-beta.2.py.txt) · [Step Studio 指令](https://github.com/JiayuStudio/CodeVerify/raw/refs/heads/main/downloads/Step-Studio-接入.txt) · [Amoo 指令](https://github.com/JiayuStudio/CodeVerify/raw/refs/heads/main/downloads/Amoo-接入.txt)

若浏览器直接显示源码，请使用下载文件功能保留原始字节，避免复制粘贴改变换行。文件名、哈希与接入文本须来自同一版。

## 正反例

在空白测试目录中创建 `sample.json`，内容为 `{"count":37}`。如果已有同名文件，请改用新目录。

1. 用 `{"json_exact":{"count":37}}` 检查，应返回 `pass`。
2. 保持文件不变，用 `{"json_exact":{"count":38}}` 检查，应返回 `fail`。上一轮的结果不能沿用。
3. 桌面用 `verify_check`，传入 paths 数组与 rules 对象。Studio 和 Amoo 调用脚本，使用 `--file sample.json --rules '{"json_exact":{"count":37}}'`。手机端退出码应分别为 0 和 1。
4. 确认版本、实际文件和规则一致。未执行、未覆盖和缺权限都不能算通过。
