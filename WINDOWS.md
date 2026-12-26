# Windows 安装与试用

在外层解压目录执行 `py -3.13 -IB tools/quality_demo.py` 验证引擎。再从[Step Code](docs/clients/step-code.md)或[Codex](docs/clients/codex.md)创建会话，取 `quality-boundary` 并复算同一份测试文件。核对版本1.0.0及真实目录授权。Wine中的脚本验证不能代替原生Windows安装与权限验收。

当前为 Windows 预览版。目标环境为 Windows x64、Python 3.13 x64、本地 NTFS 磁盘。Step Code 和 Codex 共用同一份授权，每次只开放一个文件夹。无需 WSL、Git Bash 或管理员权限。

[1.0.0首轮原生验证](https://github.com/JiayuStudio/CodeVerify/actions/runs/51936852738)在Windows Server 2025上实跑安装、中文路径、DXF与STEP、两种客户端的服务入口和撤销。桌面客户端界面、非NTFS磁盘与ARM64需单独验证。[分端范围与离线复算](TESTS.md)

## 安装

1. 选择对应版本的源码或完整套件 ZIP，全部解压到本机可信目录。保留解压后的文件，客户端会从这里启动检查服务。
2. 安装带 Python Launcher 的 Python 3.13 x64。在包含 `README.md` 和 `codeverify-stepcode` 的文件夹内打开 PowerShell。
3. 运行下列命令。它会在用户目录中创建一个独立项目，安装基础依赖，并授权只读检查这个项目。如果已有同名目录，请先改用新名称。

~~~powershell
py -3.13 --version
$project = Join-Path $HOME 'CodeVerify-Projects\Demo'
New-Item -ItemType Directory -Path $project -ErrorAction Stop
py -3.13 -IB .\codeverify-stepcode\prepare.py --project "$project"
~~~

需要 DXF 图块、STEP / STP 尺寸、体积和装配间隙检查时，在同一窗口追加安装 CAD 组件。该命令保留已授权目录。

~~~powershell
py -3.13 -IB .\codeverify-stepcode\prepare.py --cad
~~~

## 接入客户端

- **Step Code**　打开插件页面，选择本地 ZIP 导入。将 `%USERPROFILE%\CodeVerify-Lab\windows\codeverify-lab-windows.zip` 粘贴到选择文件窗口。请用刚才在本机生成的内层 ZIP。
- **Codex**　在装有 Codex CLI 的 PowerShell 中添加生成的本地插件源。

~~~powershell
codex plugin marketplace add "$HOME\CodeVerify-Lab\windows"
codex plugin add codeverify-lab@jiayu-studio
~~~

同一客户端只启用一个 `codeverify-lab`。生成的插件配置包含本机 Python 和源码路径，只在当前电脑使用，请勿转发。移动源码后重新运行安装并重新导入。

## 确认已生效

重开客户端会话。调用 `verify_capabilities`，确认 `approved_scope` 为 `project`。在上面的演示项目中放入自己的测试文件，要求助手调用 `verify_check`。核对工具记录中的文件、条件与测量值。服务未连接、文件未读到或缺少 CAD 依赖时，都不能算验收通过。

更换授权目录时，重新运行安装命令，将 `--project` 后的路径改成用户主目录内已存在的专用项目子目录。项目不能放在 OneDrive、AppData、共享盘或链接目录下。请勿授权整个桌面或文档库。撤销授权后旧会话失效，新会话只读独立的 `CodeVerify-Lab\inbox`。

~~~powershell
py -3.13 -IB .\codeverify-stepcode\prepare.py --revoke
~~~

## 验证范围

v0.15.0在Mac上的Wine兼容环境使用Windows x64 Python 3.13.15。195项单元测试中194项通过，跳过1项POSIX专用测试。30个领域示例、182个错误变体及168个业务样本均通过相应回放。本版未在原生Windows上重新验证安装、NTFS权限或客户端界面。

在已授权的独立测试目录中放入[工作流样本](examples/field/workflow.json)，让已连接的客户端使用[批准规则](examples/field/rules.json)执行[三件交付复验](docs/clients/README.md#三件交付复验)。PowerShell逐文件测试时保留UTF-8字节。

- [Windows 自动测试](https://github.com/JiayuStudio/CodeVerify/actions/workflows/windows.yml)检查 Python 安装、两份插件配置对应的 MCP 服务、目录边界和验收算法。桌面客户端的安装界面、企业策略和杀毒软件兼容性仍需在用户电脑确认。
- 此版本不直接解析 DWG。请从可信 CAD 软件导出 DXF，另行确认转换保真度。CAD 检查在带超时的独立进程中运行，Windows 版未提供 macOS 的系统沙箱。仅使用来源可信的文件。
- 仓库已发布的 Step 5 数据来自此前测试。离线重算用于校对计分，不能据此推断 Windows 上的新一轮模型收益。

## 项目清单

按[项目验收示例](docs/clients/README.md#项目验收)在专用项目中准备两份文件和清单。Windows 仍需本机 NTFS 用户目录。命令以 UTF-8 字节把清单送入标准输入，避免旧版 PowerShell 管道更改中文文件名。请在套件根目录运行，确保 `$project` 指向刚才的测试目录。

~~~powershell
$verify = (Resolve-Path '.\codeverify-stepcode\portable.py').Path
$python = "$HOME\CodeVerify-Lab\.venv\Scripts\python.exe"
Push-Location -LiteralPath $project -ErrorAction Stop
try {
    & $python -IB -Xutf8 -c "import subprocess,sys; sys.exit(subprocess.call([sys.executable, '-IB', '-Xutf8', sys.argv[1], 'project'], stdin=open('plan.json','rb')))" $verify
} finally {
    Pop-Location
}
~~~

这是独立的命令行验收。MCP 连接仍按原有授权逐件读取。上例第二份路由不合格时退出码为 1，修正文件重跑后为 0。不要将未执行或待复核的项目作为通过项。

## 业务核对

在 PowerShell 中重新用本版源码准备授权目录并导入新的适配包，检查 verify_capabilities 的 version 和 business 字段。按[四个专项](docs/clients/README.md#业务验收)逐一验证。请使用 UTF-8 保存样本，金额为整数分。检查 SQLite 时只提交关闭后的无 WAL 独立副本。缺少内存反序列化能力会返回未覆盖，可以改用完整回读证据。

## 30项专项与反例

v1.0.0在Wine兼容环境使用Windows x64 Python 3.13.15，279项测试通过278项，1项POSIX专用测试跳过。中文路径、范围限制、30个专项与8项复验都已测试。实际Windows系统的自动测试与桌面应用内手动操作分开记录。

用新套件重新生成本机适配包，核对audit.domains有30项，audit_set.max_cases为48，再按[端侧说明](docs/clients/step-code.md)用原始证据走一轮正反例。Windows版可用离线检查、项目清单和反例，桌面Rattle证明请在另有可信环境的支持机器执行。

## 逐轮报告

命令行支持 --previous - 传入上轮回执，timeline可生成离线报告。重定向请保留UTF-8，见[结果卡](docs/reports.md)。
