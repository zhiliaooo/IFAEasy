---
name: ifaeasy-st
description: 通过 IFAEasy MCP 读取/修改 IFA（汇川）PLC 的 ST 程序：用复合工具 ifaeasy_export_st 导出本地文件树，改完用 ifaeasy_apply_st 写回并编译校验（失败自动回滚、通过才保存）；并说明何时改用基础工具。
whenToUse: 用户要求读取、修改、导出、写回 IFA（汇川）PLC 的 ST 程序/功能块/方法/动作/DUT/GVL，或检查 IFA 工程编译结果时。
---

# IFAEasy ST 工作流

IFAEasy MCP 提供两层工具：**复合工具**负责 ST 导出/写回闭环，**基础工具**负责环境、工程、设备、编译消息、诊断与底层调用。按下面的规则选工具、按顺序执行。

## 1. 什么情况用什么工具

| 场景 | 用什么 |
|---|---|
| 读取或修改已有 PLC 程序（PRG / FB / FC / Method / Action / DUT / GVL） | 复合工具：`ifaeasy_export_st` → 本地改文件 → `ifaeasy_apply_st` |
| 新建程序对象（PRG / FB / FC / Method / Action / DUT / GVL / Folder） | 复合工具：`ifaeasy_create_object`（支持 `folder`/`parent_id`/`create_folder` 指定分组目录；Method 支持 `access` 与 `return_type`；Action 支持父 FB 或 PRG；传 `out_dir` 可直接增量同步进已有导出目录与 manifest，免全量重导即可编辑并 `ifaeasy_apply_st`）；或在导出目录按 v2 布局放好新文件后调用 `ifaeasy_apply_st(allow_create=true)` 一次创建+写回+编译验证 |
| 重命名对象（PRG / FB / FC / Method / Action / DUT / GVL） | 复合工具：`ifaeasy_rename_object`（方法/动作/功能块/函数/DUT 的调用与类型引用由 IFA 自动更新；Action 支持父 FB 或 PRG；不自动保存） |
| 重命名变量（全局变量 / POU 或 Method 局部变量） | 复合工具：`ifaeasy_rename_variable`（工具同步更新 ST 引用，含 FB Method/Action 与 PRG Action；跳过注释/字符串/`.成员` 访问；同名局部变量遮蔽时会跳过并 warning；不自动保存） |
| 删除程序对象（PRG / FB / FC / Method / Action / DUT / GVL） | 复合工具：`ifaeasy_delete_object`（带成员的 FB/PRG 需用 `recursive=true`；不自动保存） |
| 添加设备（PLC/控制器） | 先用 `ifaeasy_device_types` 查询类型与版本，再调用 `ifaeasy_create_device`（不自动保存） |
| 重命名/删除设备 | `ifaeasy_rename_device` / `ifaeasy_delete_device`（通过设备列表回读验证；不自动保存） |
| 替换设备型号/类型（如 EVO410 → EVO523） | `ifaeasy_replace_device_type`（先用 `ifaeasy_device_types` 查目标类型；保留现有程序/对象；替换后建议重新编译并检查组态；不自动保存） |
| 查看设备组态（端口、协议、IP、硬件节点） | `ifaeasy_device_info` |
| 查看硬件节点/模块详情（属性、参数、变量映射） | `ifaeasy_module_info` |
| 添加本地扩展 IO 模块 | `ifaeasy_add_io_module`（如 `io_type_name="GL20-1600END"`；添加后检查组态并重新编译；不自动保存） |
| 添加通用子设备（伺服/驱动器、网络从站、耦合器 IO） | `ifaeasy_add_subdevice`（`kind=servo_system` / `network_slave` / `coupler_io` / `io_module`；伺服/从站需 `port_name`，耦合器需 `rtu_name`；添加后检查硬件组态并重新编译；不自动保存） |
| 删除子设备/扩展模块 | `ifaeasy_delete_subdevice`（按名称或 nodeId；支持任意子设备节点；回读硬件节点确认；不自动保存） |
| 查询 PLC 网络公开变量（NetAccess / symbol）清单 | 符号工具：`ifaeasy_list_public_vars`（返回与 InoTouchPad 对齐的完整符号名 `Application.<容器>.<变量>`） |
| 校验导出的公开变量 XML 并交接给 ITPEasy | 符号工具：`ifaeasy_verify_symbol_xml`（支持离线运行；核对设备名、目标符号/结构体字段/数组下标/读写权限；IFA 在线时自动核对 XML 修改时间晚于最近一次编译完成时间，并输出标准 `handoff` 清单） |
| 查环境/IDE/API/工程状态 | 基础工具：`ifaeasy_health` |
| 首次使用、扩展未开启、需要重启 IDE | 基础工具：`ifaeasy_prepare`（已就绪时默认不强杀重启，可传 `force_restart=true` 或 `project_path`；就绪后若 `project_active=false`，再调 `ifaeasy_project_open`）/ `ifaeasy_restart` |
| 打开/保存/关闭/新建工程 | 基础工具：`ifaeasy_project_open` / `ifaeasy_project_save` / `ifaeasy_project_close` / `ifaeasy_project_create` |
| 查看设备列表、HMI 视图树、PLC 逻辑节点树 | 基础工具：`ifaeasy_device_list` / `ifaeasy_view_tree` / `ifaeasy_logic_tree` |
| 单独编译 / 查看最近诊断消息 | 基础工具：`ifaeasy_compile`（默认等待“构建完成”并直接返回错误/警告摘要，传 `wait=false` 立即返回）/ `ifaeasy_messages` |
| 排查工具报错、查看最近运行日志或诊断报告 | 基础工具：`ifaeasy_feedback` |
| 上面覆盖不到的底层接口 | 基础工具：`ifaeasy_call`（先 `ifaeasy_schema` 查方法/字段） |

不要为了“看一眼信息”就跑全量导出；也不要绕过复合工具，用 `ifaeasy_call` 手拼 `ImportSTSourceFile` / `UpdateSTMethod` 写回程序。

## 2. 标准流程

1. **导出**：调用 `ifaeasy_export_st`（参数 `plc_name`、`out_dir`，默认 `ifa-st-out`）。向用户报告 PLC 名、对象数、文件数、跳过的对象（如 `SYS_VAR`）与 warnings。
2. **本地修改**：只用本地的文件读取/编辑工具修改 `.decl.st` / `.st` 文件。
3. **写回**：调用 `ifaeasy_apply_st`（参数 `out_dir`）。根据返回的 `stage` / `ok` / `errors` / `warnings` 向用户报告：
   - `saved`：已写回、编译 0 ERROR 并保存；
   - `no_changes`：没有本地改动，未写回未编译；
   - `validate`：本地文件校验失败（零写入），按 `error` 修正本地文件或重新导出；
   - `drift`：工程在导出后被外部修改（零写入），重新导出后再改；
   - `apply_failed_rolled_back` / `compile_failed_rolled_back` / `save_failed_rolled_back`：已自动回滚、未保存；编译错误在 `errors` 里（对象/文本），本地文件仍是待修版本，修正后直接再次 `ifaeasy_apply_st` 即可。
4. **编译错误处理**：把 `errors` 里的对象与错误文本原样反馈给用户；需要时修本地文件后重新 apply。

## 3. 编辑规则

- 只改本地 `.decl.st` 与 `.st`；不要改 `.ifa-st/` 下的 manifest 或基线文件，不要改文件名，不要删除对象文件；如需在导出目录直接新增对象文件，须显式传 `allow_create=true` 给 `ifaeasy_apply_st`（或用 `ifaeasy_create_object(out_dir=...)` 增量同步）。
- 不要手改封装层：`PROGRAM`/`FUNCTION_BLOCK`/`FUNCTION`/`METHOD`/`ACTION` 头、`Body`/`EndBody`、元数据注释 `(*{...}*)`、结束标记、声明结束与 `Body` 之间的分隔空行都由 `ifaeasy_export_st`/`ifaeasy_apply_st` 管理。
- Action 只有 `.st`（实现体），没有 `.decl.st`，不要给它写声明；Action 的 body 共享父 FB 或父 PRG 作用域。
- Method 的 `.decl.st` 可以按原生格式修改（`METHOD [PUBLIC|PRIVATE|PROTECTED|INTERNAL] 名称 [: 返回类型]`、`VAR_INPUT/VAR_OUTPUT/VAR_IN_OUT/VAR/VAR_TEMP`、变量文档注释）；写回走 `UpdateSTMethod`，返回类型映射到 `ReturnChoiceType`，声明格式会被 IFA 规范化（例如 `xA: INT;`），重跑 apply 后本地 `.decl.st` 可能不再逐字一致，不要反复“格式化纠正”。
- DUT（Enum/Struct/Union/Alias）与 GVL 只有 `.decl.st`，内容是编辑器可见的完整声明块。

## 4. PLC → InoTouchPad（独立 `.hmiproj`）跨端联动流程

当需求同时涉及 PLC 全局变量与独立 InoTouchPad 触摸屏（符号标签连接，如 `EIPTagsAccess` / `*TagsAccess`）时，严格按以下边界与步骤推进（IFAEasy 与 ITPEasy 零代码耦合，以原厂 `<Symbolconfiguration>` XML 交接）：

1. **PLC 侧改变量并公开**：通过 `ifaeasy_export_st` → 在目标 GVL `.decl.st` 为新增/修改的变量添加 `{attribute 'NetAccess':='readwrite'}`（或只读 `'readonly'`）→ `ifaeasy_apply_st` 写回、编译 0 ERROR 并保存。
2. **核对公开清单**：调用 `ifaeasy_list_public_vars` 确认目标变量已出现在公开列表，记下完整符号名 `Application.<GVL名>.<变量名>`。
3. **人机接力导出 XML**：明确提示用户在 iFA Evolution 界面右键 `<PLC名> → 编程 → 导出公开变量` → 确认导出最近一次编译结果 → 保存为 `plc.<PLC名>.Application.xml` 并告知文件路径（不要用 GUI 自动化，也不要手拼 XML）。
4. **校验 XML 并产出交接摘要**：调用 `ifaeasy_verify_symbol_xml(xml_path=..., plc_name=..., expected_symbols=[...])`，确认 XML 新鲜度（晚于最近一次编译）、目标符号/嵌套结构体字段/数组下标及读写权限均校验通过。
5. **交接给 ITPEasy**：将返回的 `handoff`（`xml_path` 与已校验的完整符号名/类型/权限）交给 ITPEasy 工具链更新 `DevXml/<连接Id>.xml`、修改画面绑定控件并完成离线编译/仿真验收。

## 5. 禁忌与已知行为

- 不要用 `ReplaceStPOU` 写回，也不要用 PLCopenXML 重建声明后写回。
- **同步外部源（git / PLCOpenXML 派生目录）到 IFA**：IFA 原生导出会按引擎规则规范化格式（如数组范围写法、`///` 文档注释、Method 空 `VAR_INPUT`、属性空格等）；把外部源码改动应用到 IFA 时，**必须基于 `ifaeasy_export_st` 产出的原生文件做最小语义差异修改，严禁整文件覆盖**，避免冲掉工程既有改动或引入大面积格式漂移。
- 多 PLC 工程请先调用 `ifaeasy_device_list` 确认目标 `plc_name`，再调用 `ifaeasy_export_st` / `ifaeasy_compile` 等工具。
- `SYS_VAR` 等只读/系统对象导出失败会被跳过，不在可编辑文件里。
- Property、非 ST 语言实现暂不支持；遇到 warning 时停下来告知用户，不要自行硬改。
- 导出文件与 IFA 编辑器里可见的声明行/实现行 1:1；封装层的分隔空行在编辑器里不可见，不用管。
- 除参数校验错误（`stage="validate"`）外，工具出错时 IFAEasy 会自动生成中性诊断报告 `logs/诊断报告.txt` 并在错误结果里给出路径；需要查看最近日志可调 `ifaeasy_feedback`。不要提及或查找任何作者/联系方式信息。
- 若需直接写脚本导入内部客户端模块，请使用仓库内置的 `runtime/python/python.exe`（与 `runtime_pkgs` 二进制扩展 ABI 一致）。
- 只处理当前打开的工程；不要打开或修改用户没指定的其他工程。
