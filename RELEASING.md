# 从源码生成发布套件

保持仓库根目录名为 CodeVerify。市场来源和 ZIP 导入共用 [codeverify-stepcode](codeverify-stepcode/) 下的代码。

1. 核对 [插件清单](codeverify-stepcode/step.plugin.json) 的版本、市场索引和变更说明。用 [开发说明](codeverify-stepcode/README.md) 中的命令在独立测试环境执行全部测试并分别运行 `python3 -IB benchmarks/replay.py` 和 `python3 -IB benchmarks/cad/replay.py`。确认安装包通信测试未跳过。
2. 在仓库根目录执行下方命令。脚本使用标准库，按文件清单打包，拒绝覆盖已有的不同内容。产物在 `dist/`。
3. 解压新套件，按 [首次安装](INSTALL.md) 验证安装、授权、真实工具调用和撤销。再用 [插件源](MARKETPLACE.md) 核对相同的版本与运行结果。
4. 发布时附上套件和校验文件。视频和字幕须经单独审核授权。仅在附件已公开且链接核验成功后加入文档。
5. 发布后在新环境从公开仓库试装，读取发布附件并核对 SHA-256。不要在同一版本下替换已发布文件。

~~~sh
python3 -IB tools/build_release.py
~~~

外层套件保留安装说明、源码、测试、图解、示例和许可。内层 ZIP 由 [pack.py](codeverify-stepcode/pack.py) 的固定清单生成。进入解压后的根目录，可运行 `shasum -a 256 -c SHA256.txt` 核对套件内容。

0.10.0 外层同时带有 Codex 市场目录与 Step Code 源码。内层仅用于 Step Code。双端都要在独立目录验证新会话与授权撤销。

[项目首页](README.md) · [版本与下载](https://github.com/JiayuStudio/CodeVerify/releases)
