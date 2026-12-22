# 在 Step Code 中添加 CodeVerify

本仓库提供独立插件源。可以从 GitHub 安装，也可以使用发布套件里的内层 ZIP。两种方式任选其一。两者都需要先在本机[准备 Python 环境并授权项目](INSTALL.md)。

## 已有安装

- 已从研究所或 ZIP 安装 `codeverify-lab` 0.5.1-rc.4 的用户可复用授权目录与 Python 环境。插件 ID 不变，请更新旧安装并在新会话核对版本。
- 希望以后跟随独立仓库更新时，用 `/plugin list` 和 `/plugin marketplace list` 核对当前来源。先保留原安装包和授权环境，再停用或移除旧的同名插件。不同来源可能按插件名合并，请避免同时从两处安装。
- 若旧来源只用于这一个插件，可以在来源管理中移除旧来源再切换。若仍在使用其中的其他插件，先保留该来源，选用 ZIP 路径。无需删除本地项目或 CodeVerify-Lab 环境。

## 从 GitHub 安装

在支持插件命令的 Step Code 会话里逐条执行。先添加仓库，再核对列表中的来源和插件名称。

~~~text
/plugin marketplace add JiayuStudio/CodeVerify
/plugin marketplace list
/plugin install codeverify-lab@CodeVerify
/plugin list
~~~

确认显示 **JIAYU CodeVerify · 验收实验室**，版本为 **0.9.0**。重启 Step Code，在已授权的文件夹打开新会话。用 `/mcp` 查看连接，再按[验证步骤](INSTALL.md)检查实际调用。

要刷新来源，执行 `/plugin marketplace update CodeVerify`。随后用 `/plugin list` 核对已安装版本。更新来源索引和更新本机插件是两个步骤。

## 从 ZIP 安装

[下载完整套件](https://github.com/JiayuStudio/CodeVerify/releases/download/v0.9.0/JIAYU-CodeVerify-0.9.0.zip)，解压外层。准备好环境后，在插件管理页只导入内层 `codeverify-lab-0.9.0.zip`。重启并核对授权。GitHub 自动生成的源码归档不包含这个内层 ZIP。

下图记录 0.5.1-rc.4 时的分发方式。当前版本与命令以上文为准。

![独立插件源、直接导入和默认市场的分发路径](diagrams/distribution.png)

[矢量流程图](diagrams/distribution.svg) · [市场清单](.step-plugin/marketplace.json) · [插件清单](codeverify-stepcode/step.plugin.json)

## 维护与验证

市场清单中的 `source` 指向本仓库下的 `./codeverify-stepcode`。市场名为 `CodeVerify`，插件名与清单 ID 都是 `codeverify-lab`。本地试装时请保留仓库目录名 CodeVerify。

0.9.0 在 Step Code 1.1.0 的插件接口与 Codex 独立环境中完成安装、授权、G11 回放复核和越界拒绝测试。两端共用同一份检查器。[查看双端安装方法](INSTALL.md)。

0.5.1-rc.4 拆分时，使用 Step Code 1.0.6 随附的插件接口在隔离环境中添加本地来源、安装和枚举插件。安装目录的 19 个文件与项目源码逐项一致。通过实际安装的 MCP 服务读取两份[模拟账单](examples/)，复现了格式通过、原始规则下失败、修正后通过。

这是 JIAYU STUDIO 自行维护的社区来源。Step Code 默认市场由官方管理，独立发布不代表已获官方收录。[官方插件说明](https://platform.stepfun.com/docs/zh/step-code/customization/plugins) · [项目首页](README.md)
