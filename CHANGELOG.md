# 更新记录

本项目的重要变更都记录在此文件。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.1.8] - 2026-12-27

### 新增

- **PLC 公开变量与跨端符号 XML 交接工具**（新增 `ifaeasy/tools_symbol.py`，MCP 工具数 `31 → 33`）：
  - `ifaeasy_list_public_vars`：扫描目标 PLC 的全局变量表（可选 `include_pou=true` 扫描 PRG/FB），筛选带 `symbol` / `{attribute 'NetAccess'}` 的公开变量，支持 `container`、`keyword` 与 `offset`/`limit` 分页，输出与独立 HMI 对齐的完整符号名 `Application.<容器>.<变量>`、IEC 类型、访问权限与注释。
  - `ifaeasy_verify_symbol_xml`：支持完全离线运行，解析原生 `<Symbolconfiguration>` XML（`Header/ProjectInfo`、`TypeList`、`NodeList`），递归解析标量、嵌套结构体字段与一维/多维数组下标（含越界校验、精确字节 `offset` 计算与父容器权限继承），核对 `devicename`、目标符号存在性/类型/读写权限，在线时自动校验 XML 修改时间晚于最近一次编译完成时间，并输出标准 `handoff` 交接清单。
- 文档与自带 skill：补充 PLC → 独立 InoTouchPad（`.hmiproj`）跨端联动规范与工具说明。

### 修复

- 修复无“编程”节点的 PLC 执行 `ifaeasy_export_st` 时误报内部错误的问题，改为返回 `stage="validate"` 与详细提示；`ifaeasy_logic_tree` 同步透出非零错误码与消息。

## [0.1.7] - 2026-12-27

### 改进

- `ifaeasy_prepare` 与 `ifaeasy_health`：返回清晰的 `hint`（未打开工程时提示调用 `ifaeasy_project_open`）；`ifaeasy_prepare` 在扩展已开启且 IDE/API 已连通时默认不强杀重启（支持 `force_restart=true` 与可选 `project_path`）。
- 诊断报告触发策略：`stage="validate"` 的参数校验失败仅记录运行日志，不再覆盖生成 `logs/诊断报告.txt`。
- 文档与自带 skill：补充外部源最小语义差异同步规范、多 PLC 使用提示与内置运行时说明。

### 修复

- 修复 `st_method` 解析 `///` 文档注释（整行及行尾）时残留额外 `/` 字符的问题。

## [0.1.6] - 2026-12-27

### 新增

- **PRG 下 Action 全链路支持**：`ifaeasy_export_st`、`ifaeasy_apply_st`、`ifaeasy_create_object`、`ifaeasy_rename_object`、`ifaeasy_rename_variable`、`ifaeasy_delete_object` 均支持 PRG 下的 Action（含变量重命名同步更新 PRG Action、删除带 Action 的 PRG 支持 `recursive=true`）。
- **`ifaeasy_create_object` 增强**：
  - 支持 `folder`（相对“编程”的分组路径）、`create_folder`（自动逐级创建分组文件夹）与 `parent_id` 指定目标目录，并支持 `object_type="folder"` 直接新建分组；
  - `method` / `action` 递归全部子文件夹查找父 FB / PRG；
  - `method` 支持 `access`（`PUBLIC`/`PRIVATE`/`PROTECTED`/`INTERNAL`/`NONE`）与 `return_type`；
  - 支持传 `out_dir` 将新建对象增量同步进已有导出目录与 manifest。
- **`ifaeasy_apply_st` 支持 `allow_create`**：传 `allow_create=true` 时自动校验并创建本地新增的分组文件夹、POU、DUT、GVL、Method 与 Action，失败时自动回滚修改并逆序删除本次新建节点。
- **`ifaeasy_compile` 默认等待构建完成**：复用编译轮询并直接返回 `ok`、`summary`、`error_count`、`warning_count` 与诊断列表（可传 `wait=false` 立即返回）；`ifaeasy_messages` 同步返回错误/警告摘要。

### 修复

- 修复 `compile_check` 在轮询期间可能误读上次构建残留错误的问题，同时在检测到新鲜“构建完成”消息时完整保留增量编译缓存的警告/错误。
- 修复 `ifaeasy_compile` 在多 PLC 工程未传 `device_id` 时静默传空的问题，改为返回可选 PLC 列表提示。

## [0.1.5] - 2026-12-25

### 新增

- 设备工具 `ifaeasy_add_subdevice`：通用添加子设备，支持 `io_module`、`servo_system`（伺服/驱动器）、`network_slave`（网络从站）、`coupler_io`（耦合器 IO）。

### 修复

- 修复 gRPC 反射描述符在不同调用顺序下 `.Protos/` 路径与同名 proto 合并导致描述符池缺少服务的问题（如先调用 Project.Extension 再调用 DeviceSystem）。
- 硬件节点扁平化按 identity 去重（顶层与父节点 children 同时出现同一模块时不再重复）。

## [0.1.4] - 2026-12-25

### 新增

- 设备工具 `ifaeasy_add_io_module`：给 PLC 添加本地扩展 IO 模块（如 `GL20-1600END`，支持 `count`）。
- 设备工具 `ifaeasy_delete_subdevice`：删除设备下的子设备/扩展模块，通过硬件节点树回读确认。

## [0.1.3] - 2026-12-25

### 新增

- 设备工具 `ifaeasy_replace_device_type`：按目标控制器类型名查询类型 MD5 并调用 `ReplaceDeviceType` 替换设备型号，通过设备列表回读 MD5 验证；保留现有程序/对象，不自动保存工程。

## [0.1.2] - 2026-12-25

### 新增

- 设备与硬件组态工具（6 个）：
  - `ifaeasy_device_types`：查询可添加的 PLC/控制器设备类型及版本列表。
  - `ifaeasy_create_device`：添加 PLC/控制器设备（可指定类型、名称、版本）。
  - `ifaeasy_rename_device`：重命名设备并通过设备列表回读验证。
  - `ifaeasy_delete_device`：删除设备并通过设备列表回读确认。
  - `ifaeasy_device_info`：查询设备信息、端口、协议、IP 配置与硬件节点树。
  - `ifaeasy_module_info`：查询硬件节点（模块/端口）的组态详情（属性、参数、变量映射）。

## [0.1.1] - 2026-12-25

### 新增

- 复合工具 `ifaeasy_create_object`：支持在“编程”节点下新建 PRG、FB、FC、Method、Action、Enum、Struct、Union、Alias、GVL。
- 复合工具 `ifaeasy_rename_object`：重命名程序对象，Method/Action/FB/FC/DUT 等引用由 IFA 原生接口自动更新。
- 复合工具 `ifaeasy_rename_variable`：重命名 GVL/POU/Method 变量，并同步更新 ST 引用。
- 复合工具 `ifaeasy_delete_object`：删除程序对象，FB 带成员时支持 `recursive=true` 递归删除成员。

## [0.1.0] - 2026-12-25

### 新增

- 初始化 IFAEasy MCP 服务器（stdio JSON-RPC 2.0），项目按正常 Python MCP 工程组织。
- 基础工具（15 个）：环境与工程管理、设备列表、HMI 视图树、PLC 逻辑节点树、编译与诊断消息、诊断日志、底层接口透传与元数据查询。
- 复合工具（2 个）：
  - `ifaeasy_export_st`：导出整台 PLC 的原生 ST 到本地 v2 布局文件树，生成 manifest 与基线快照。
  - `ifaeasy_apply_st`：本地校验、工程漂移检测、按对象类型写回、编译校验，0 ERROR 才保存，失败自动回滚。
- 原生 ST 布局拆装：声明与实现分离为 `.decl.st` / `.st`；Method / Action 平铺；DUT / GVL 只有 `.decl.st`。
- Method 文本解析与写回：支持访问修饰、返回类型、变量组与修饰、变量文档注释及属性，写回走 `UpdateSTMethod`。
- 运行时 gRPC 反射客户端：不再依赖静态 `schema_dump.json` 与 `protos/`。
- 自带使用指引 skill：`skills/ifaeasy-st/SKILL.md`。
- 内部调试 CLI：`python -m ifaeasy.cli export/apply`。
- 运行日志与中性诊断报告：`logs/ifaeasy.log`、`logs/诊断报告.txt`。
- 76 个离线单元测试，以及探针工程端到端验证（导出 → 修改 → 写回保存 → 重新导出核对 → 语法错误回滚 → 恢复无改动）。
- 项目文档：`README.md`、本更新记录与 MIT 许可证。
