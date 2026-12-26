# MiniMax Code · macOS

在3.1.24验证。MCP负责执行，技能提供验收步骤和逐轮汇报要求。

## 安装

1. 按[Mac准备步骤](README.md#mac-共用入口)确认本机入口。退出客户端，备份配置和同名技能。
2. 打开[配置示例](../../integrations/macos/minimax-mcp.json)。将 `mcpServers` 下的 `jiayu-codeverify` 条目合并到 `~/.minimax/mcp.json` 的同名对象中。没有配置文件时可使用完整示例。已有同名服务只更新该条目，保留其他服务与凭据。独立套件用户按共用入口替换路径。
3. 如需技能，将[技能目录](../../integrations/macos/jiayu-codeverify/SKILL.md)所在的整个 `jiayu-codeverify` 文件夹放入 `~/.minimax/skills/`。若同名文件夹为链接，先确认其目标，避免改动其他客户端共用的技能。
4. 启动应用，在「插件・技能 → 管理」中检查MCP与技能两页的同名开关。

## 验证

在MCP条目「更多操作 → 测试连接」中应看到两个工具。新会话要求调用 `verify_capabilities`，核对版本、授权范围。再用 `verify_check` 执行[正反例](README.md#正反例)，每轮显示 `report.card`。多件交付物见[项目验收](README.md#项目验收)。

## 1.0.0 候选复验

在启用MCP的项目中新建任务。要求调用 `verify_capabilities` 获取 `quality-boundary`，从 `input` 保存测试副本，再通过 `verify_check` 和原规则核对。若技能卡仍在但工具没有返回新版字段，检查当前MCP命令与解释器。

预期看到原稿不合格，数量12933增至12934时总价下降38772。建议还要核实。参见[逐项验证](README.md#100-候选复验)和[分配、计价、判定表与按编号交付](../quality.md)。

## 1.0.0 工作流与复验

在已启用的本地MCP连接中执行。更新技能文本不会自动替换正在运行的服务，切换版本后重新连接并确认两个工具均已注册。用`verify_check`核验原始文件和独立规则。

按[三件交付复验](README.md#三件交付复验)确认已加载30个专项、单批上限48件。核对`case_index`中的通过、失败、待核各一件，分歧两件且均有复验记录。详见[可验内容与边界](../field-audit.md)。

## 试验明细对账

重新连接后调用verify_capabilities核实版本为1.0.0。将两份合成回读放进现有授权目录，用verify_check分别传入文件名和同一份规则。 参见[原始清单、映射规则和正反例](../reconcile.md)。posted.json应通过并拦截5个反例。wrong.json应未通过，实交第2、3行的net列有误。完整回执可查看locations，复测时展示report.card。不得用交付的回读反推审批数据。

## 更新与撤销

按[共用更新步骤](README.md#mac-共用入口)切换版本，技能有改动时同步更新，重新连接并复测。停用时关闭本服务和技能。移除时只删本条配置和独立技能副本，或按备份恢复。撤销共享项目授权会影响其他使用同一环境的客户端。
