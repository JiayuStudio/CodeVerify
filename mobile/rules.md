# 附件检查规则

每次一份当前目录下的普通文件，最大 16 MiB。条件 JSON 序列化后最多 4096 字符。仅传用户确认的参数，不传凭据。文件过大或环境不支持时改在可信桌面检查原件。

| 目标 | 条件结构 |
|---|---|
| JSON 整体值 | {"json_exact":{"count":2}} |
| Python 函数签名 | {"python_signature":{"name":"run","args":["path"],"kwonly":[]}} |
| PCM WAV | {"pcm_wave":{"rate":48000,"channels":2,"bits":16,"frames":48000}} |
| 图片尺寸 | {"width":1280,"height":720} |
| STL、OBJ 外形 | {"unit":"mm","size_mm":[40,30,20],"tolerance_mm":0.05} |
| DXF 图块与文字 | {"cad":{"blocks":{"V":1},"no_text":true}} |
| STEP、STP 装配 | {"cad":{"solids":2,"min_clearance_mm":0.1,"no_interference":true}} |
| 推箱子关卡 | {"kind":"sokoban","level_count":3} |
| Step 5 逐项回放 | {"indexed_review":{"kind":"room","ids":["G1"]}} |

逐项回放输入须带原始编号、输入数据和首判，不能用待验答案替代原始数据。逐项结果用 object_status 判断成品，用 original_accuracy 和 final_accuracy 分别表示原判及复审。综合状态保留独立验收中的失败。

复核模式由调用方声明。只在真实首判存在时传 --independent pass、fail 或 review 及 --reviewer。Step 5、Sol、Terra、Luna 可在冲突时复验，使用 step-5、gpt-6.2-sol、gpt-6.1-terra、gpt-6-luna。其他型号传 unknown。仅按提供的证据判断。
