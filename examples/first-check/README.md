# 亲手试一次

下载[七端套件](https://github.com/JiayuStudio/CodeVerify/releases/tag/v1.0.0)，解压，在套件根目录打开终端。下面两次演示都在本机运行，不请求模型、不消耗模型token，也不会改动原件。示例直接用本版验收器复算。模型答卷另见[二十领域对照](../../benchmarks/domains/README.md)。

## 先试需求变更

客户最初要27份，改成28份，最后定为30份。交付记录仍是28份。用Python 3.11或更高版本运行，无需先安装插件。

```sh
python3 -IB examples/first-check/run.py
```

Windows可用 `py -3.13 -IB examples/first-check/run.py`。第一次指出少了2份。示例在临时目录另写30份的副本，第二次用相同的四项要求复验。你可以直接查看[变更记录](changes.json)和[原始交付](delivered.json)。

要交给已安装的Step Code做，把这两个文件放入已授权的测试项目，输入下面这句话。

> 用CodeVerify的verify_check核对delivered.json，按changes.json的完整内容传入rules。找出最终生效的数量要求、实交数和差额，保留原件。

## 再试旋转图块

第2张[演示图](plate-02.dxf)来自CAD直接审查组第1场第2批。图里有一个旋转90度的图块和四个孔。[批准条件](rules.json)列出四组世界坐标与半径，单位为毫米。先按[Step Code接入说明](../../docs/clients/step-code.md)在准备命令中加 `--cad`。

macOS 在套件根目录执行

```sh
"$HOME/CodeVerify-Lab/.venv/bin/python" -IB examples/first-check/run.py --cad
```

Windows x64 在套件根目录用PowerShell执行

```powershell
& "$HOME\CodeVerify-Lab\.venv\Scripts\python.exe" -IB examples/first-check/run.py --cad
```

也可以把演示图和批准条件放入已授权的本地项目，给Step Code发送下面的要求。

> 用CodeVerify的verify_check验收plate-02.dxf，把rules.json的完整内容作为rules。展开图块后按图纸坐标比较，列出超差孔位、设计值、实测值和超过公差的数值。保留原图。

**复算结果**　图块平移量为(−2.79, −35.76)，局部圆心为(25.16, 3.42)。旋转90度后圆心为(−3.42, 25.16)，再平移得到(−6.21, −10.60)。批准值为(−6.24, −10.60)，X偏差0.03，允许0.02，超差0.01毫米。只验指定技术条件。设计意图和能否投产仍需专业人员确认。

[返回首页](../../README.md) · [按客户端安装](../../docs/clients/README.md) · [复核数据](../../benchmarks/domains/README.md)
