# DeepSeek Harness · macOS桌面端

在0.3.0-rc.5桌面配置验证。其他配置文件和远程执行主机需要单独核对。

## 安装

1. 完成[Mac准备步骤](README.md#mac-共用入口)。退出客户端，备份桌面配置和同名技能。
2. 将[桌面配置片段](../../integrations/macos/deepseek-desktop.yml)合并到 `~/.dsh/profiles/desktop/cordis.patch.yml` 的顶层列表。保留第一行的短横线和缩进。独立套件用户按共用入口替换路径。已有同名条目时更新原条目。不要改动其他插件或账户配置。
3. 把[技能文件](../../integrations/macos/jiayu-codeverify/SKILL.md)所在的整个 `jiayu-codeverify` 目录放在 `~/.dsh/skills/`，确认文件名为 `SKILL.md`。若原位置是链接，先保留该链接，避免改写共用目标。
4. 启动桌面端。此方式使用内置的MCP客户端，不需要开启实验性插件市场。

## 验证

在输入框键入 `/jiayu-codeverify`，应显示验收技能候选。选择技能后要求调用 `verify_capabilities`，核对版本和授权范围。再用 `verify_check` 跑[正反例](README.md#正反例)并展示每轮 `report.card`。两个工具在桌面注册表中的名称以 `mcp__jiayu-codeverify__` 开头。多件交付物见[项目验收](README.md#项目验收)。

## 1.0.0 候选复验

在正在使用的桌面配置中调用 `verify_capabilities`，传 `domain="quality-boundary"`。用授权目录中的测试副本和示例规则调用 `verify_check`，核对返回的版本及 `scope`。运行模型和桌面程序分别记录，工作区验通不代表实测了特定模型。

预期看到原稿不合格，数量12933增至12934时总价下降38772。建议还要核实。参见[逐项验证](README.md#100-候选复验)和[分配、计价、判定表与按编号交付](../quality.md)。

## 1.0.0 工作流与复验

在使用desktop配置的会话中执行。先核对Cordis中实际加载的工具名，再传工作流文件名和完整规则。若技能可见而工具不可见，先核查配置所属的运行主机及本地启动路径。

按[三件交付复验](README.md#三件交付复验)确认已加载30个专项、单批上限48件。核对`case_index`中的通过、失败、待核各一件，分歧两件且均有复验记录。详见[可验内容与边界](../field-audit.md)。

## 试验明细对账

重新连接后调用verify_capabilities核实版本为1.0.0。将两份合成回读放进现有授权目录，用verify_check分别传入文件名和同一份规则。 参见[原始清单、映射规则和正反例](../reconcile.md)。posted.json应通过并拦截5个反例。wrong.json应未通过，实交第2、3行的net列有误。完整回执可查看locations，复测时展示report.card。不得用交付的回读反推审批数据。

## 更新与撤销

按[共用更新步骤](README.md#mac-共用入口)替换本机版本，同步技能文件并重连。若旧服务仍运行，在空闲时重开客户端。停用时仅删除本次插入的配置块和独立技能副本，或按备份恢复。撤销共享项目授权会影响其他使用同一环境的客户端。
