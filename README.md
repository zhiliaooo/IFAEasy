# IFAEasy

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](#)
[![MCP](https://img.shields.io/badge/MCP-stdio-6E56CF)](#)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D4?logo=windows&logoColor=white)](#)

IFAEasy 是一个面向 Inovance iFA Evolution 的 MCP 服务器，用来读取、修改 PLC 程序并完成编译校验。它把 **“导出原生 ST → 本地修改 → 写回工程 → 编译校验”** 做成一套可直接被 AI 调用的工具链，同时提供工程、设备、编译、诊断等基础能力。

## 特性

- **原生 ST 往返**：导出、写回都使用 IFA 原生 ST 文本，声明区与实现区分别保存为 `.decl.st` / `.st`，与编辑器可见内容 1:1。
- **按类型安全写回**：PRG / FC / FB / GVL / DUT 走 `ImportSTSourceFile`；Method 走 `UpdateSTMethod`；Action 只写 body；`SYS_VAR` 自动跳过。
- **失败可回滚**：写回前做本地校验、工程漂移检测并记录快照；导入失败、编译报错或保存失败都会自动回滚，绝不保存半成品。
- **程序对象管理**：`ifaeasy_create_object` / `ifaeasy_rename_object` / `ifaeasy_delete_object` 支持新建、重命名、删除 PRG / FB / FC / Method / Action / DUT（Enum/Struct/Union/Alias）/ GVL；`ifaeasy_rename_variable` 重命名全局/局部变量并同步更新 ST 引用。
- **设备与硬件组态**：查询设备类型、添加/重命名/删除/替换型号 PLC 设备，添加/删除本地 IO 模块与通用子设备（伺服/驱动器、网络从站、耦合器 IO），查询设备端口、协议、IP、硬件节点树与模块详情。
- **基础 + 复合 + 符号三层工具**：15 个基础工具覆盖环境、工程、设备、编译、诊断与底层调用；6 个复合工具完成对象管理与整台 PLC 的 ST 导出/写回闭环；10 个设备与硬件工具完成设备生命周期/型号替换、子设备增删与组态信息查询；2 个符号与跨端交接工具完成公开变量查询与 `<Symbolconfiguration>` XML 校验。
- **自带使用指引 skill**：`skills/ifaeasy-st/SKILL.md` 告诉 AI 什么场景用复合工具、什么场景用基础工具，以及编辑规则与禁忌。
- **运行时反射**：不依赖静态 schema 文件，按需从本机 IFA 接口获取消息定义。
- **开箱即用**：自带离线 Python 运行时与依赖（`runtime/`、`runtime_pkgs/`），无需额外配置 Python 环境。

## 快速使用

### 1. 前置条件

- Windows 系统
- 本机已安装 Inovance iFA Evolution
- 一个支持 MCP 的客户端（如 OpenCode、Claude Desktop 等）
- 首次使用时，通过 `ifaeasy_prepare` 开启扩展服务并重启 IDE

项目已内置 Python 运行时，直接使用 `runtime\python\python.exe` 即可；如果你使用自己的 Python 3.10+ 环境，也可按 `pyproject.toml` 安装依赖后运行 `python -m ifaeasy.server`。

### 2. 配置 MCP 客户端

**OpenCode**（`~/.config/opencode/opencode.json` 或项目配置）：

```json
{
  "mcp": {
    "servers": {
      "ifaeasy": {
        "type": "local",
        "command": [
          "D:\\workspace\\ifa_easy\\runtime\\python\\python.exe",
          "-X", "utf8", "-m", "ifaeasy.server"
        ],
        "environment": {
          "PYTHONUTF8": "1",
          "PYTHONPATH": "D:\\workspace\\ifa_easy"
        },
        "protocol": "legacy"
      }
    }
  }
}
```

把路径替换成你本机的仓库位置即可。

**Claude Desktop**（`claude_desktop_config.json`）等使用标准 `mcpServers` 格式的客户端：

```json
{
  "mcpServers": {
    "ifaeasy": {
      "command": "D:\\workspace\\ifa_easy\\runtime\\python\\python.exe",
      "args": ["-X", "utf8", "-m", "ifaeasy.server"],
      "env": {
        "PYTHONUTF8": "1",
        "PYTHONPATH": "D:\\workspace\\ifa_easy"
      }
    }
  }
}
```

配置完成后重启或重载 MCP 客户端，工具列表里应出现 `ifaeasy_*` 工具。

### 3. （可选）安装自带 skill

`skills/ifaeasy-st/SKILL.md` 是给 AI 的使用说明，建议一并安装以便 AI 按要求选择工具。以 OpenCode 为例，把该目录链接或复制到技能目录：

```powershell
New-Item -ItemType Junction `
  -Path "$env:USERPROFILE\.config\opencode\skills\ifaeasy-st" `
  -Target "<仓库路径>\skills\ifaeasy-st"
```

### 4. 第一次对话

在 AI 客户端中：

1. 先让 AI 调用 `ifaeasy_health` 检查环境；若返回未就绪，再调用 `ifaeasy_prepare`。
2. 打开你的 IFA 工程。
3. 直接用自然语言提需求，例如：
   - “把 `PLC_1` 的 `Main` 里加一个计数变量并编译保存”
   - “读出 `PLC_1` 的程序，把 `FB_Probe2.M_Add` 的返回类型改成 INT，编译通过后写回”
   - “查看最近一次编译有什么错误”

AI 会按需调用 `ifaeasy_export_st` → 本地修改 → `ifaeasy_apply_st` 完成闭环。

### 5. 命令行快速体验

不通过 MCP 也可以直接用内部 CLI（与复合工具共用同一套核心逻辑）：

```powershell
# 导出整台 PLC 的原生 ST 到本地
.\runtime\python\python.exe -X utf8 -m ifaeasy.cli export --plc PLC_1 --out .\st-out

# 用任意编辑器修改 .decl.st / .st 文件后写回并编译校验
.\runtime\python\python.exe -X utf8 -m ifaeasy.cli apply --out .\st-out
```

## 工作流

```
ifaeasy_export_st
        │
        ▼
本地文件树（.decl.st / .st）
        │  用文件工具修改
        ▼
ifaeasy_apply_st
        │
        ├─ 本地校验（零写入）
        ├─ 漂移检测（工程被外部修改时中止）
        ├─ 按类型写回（PRG/FC/FB/GVL/DUT/Action/Method）
        ├─ 编译校验
        └─ 0 ERROR 保存；否则回滚、不保存
```

`ifaeasy_apply_st` 返回的 `stage` 取值：`exported` / `saved` / `no_changes` / `validate` / `drift` / `apply_failed_rolled_back` / `compile_failed_rolled_back` / `save_failed_rolled_back` / `connection`。

## 工具一览

### 基础工具（15 个）

| 工具 | 说明 |
|---|---|
| `ifaeasy_health` | 查看 IDE / API / 工程 / 扩展配置状态 |
| `ifaeasy_prepare` | 首次准备：开启扩展服务，必要时重启 IDE（已就绪默认不强杀，支持 `force_restart` / `project_path`），返回健康状态与 `hint` |
| `ifaeasy_restart` | 重启 iFA Evolution IDE 并重连 |
| `ifaeasy_project_open` / `ifaeasy_project_save` / `ifaeasy_project_close` / `ifaeasy_project_create` | 打开 / 保存 / 关闭 / 新建工程 |
| `ifaeasy_device_list` | 列出工程中的设备 |
| `ifaeasy_view_tree` | 查看 HMI 视图设备/节点树（保留能力，非 PLC ST 主流程） |
| `ifaeasy_logic_tree` | 查看 PLC 逻辑设备与节点树 |
| `ifaeasy_compile` / `ifaeasy_messages` | 编译指定 PLC（默认等待构建完成并返回诊断摘要，可传 `wait=false` 立即返回）/ 读取最近编译诊断消息及摘要 |
| `ifaeasy_feedback` | 生成诊断报告：读取最近运行日志，用于排查问题 |
| `ifaeasy_call` | 通用底层接口调用（传 service / method / 请求体） |
| `ifaeasy_schema` | 查询接口元数据：服务方法、消息字段、枚举值 |

### 复合工具（6 个）

| 工具 | 参数 | 说明 |
|---|---|---|
| `ifaeasy_create_object` | `object_type`、`name`、`plc_name`（可选）、`parent_name`（Method 填父 FB，Action 填父 FB/PRG）、`folder`/`parent_id`/`create_folder`、`access`、`return_type`、`body`、`out_dir`（可选增量同步） | 在“编程”或指定分组文件夹下新建 `program` / `function_block` / `function` / `method` / `action` / `enum` / `struct` / `union` / `alias` / `global_vars_table` / `folder`；创建后不自动保存 |
| `ifaeasy_export_st` | `plc_name`（可选，单台 PLC 可省略）、`out_dir`（默认 `ifa-st-out`） | 导出整台 PLC 的原生 ST 到本地文件树（含 FB Method/Action 与 PRG Action），并生成 `.ifa-st/manifest.json` 与基线快照；输出目录必须为空或不存在 |
| `ifaeasy_apply_st` | `out_dir`（默认 `ifa-st-out`）、`allow_create`（可选，默认 `false`） | 读取本地改动，按类型写回并编译校验；`allow_create=true` 时可自动创建本地新增对象；0 ERROR 才保存，失败自动回滚（含删除本次新建对象） |
| `ifaeasy_rename_object` | `object_type`、`name`、`new_name`、`plc_name`（可选）、`parent_name`（Method 填父 FB，Action 填父 FB/PRG） | 重命名对象；Method/Action/FB/FC/DUT 等引用由 IFA 原生接口自动更新；不自动保存 |
| `ifaeasy_rename_variable` | `old_name`、`new_name`、`container_type`、`container_name`、`parent_name`（Method 必填）、`plc_name`（可选） | 重命名 GVL/POU/Method 的变量，并在 ST 文本中同步替换引用（含 FB Method/Action 与 PRG Action；跳过注释/字符串/`.成员` 访问；同名局部变量遮蔽的对象会跳过并 warning） |
| `ifaeasy_delete_object` | `object_type`、`name`、`plc_name`（可选）、`parent_name`（Method 填父 FB，Action 填父 FB/PRG）、`recursive`（FB/PRG 带成员时） | 删除对象；FB/PRG 下有成员时需 `recursive=true`，会先删成员再删父对象；不自动保存 |

### 设备与硬件工具（10 个）

| 工具 | 参数 | 说明 |
|---|---|---|
| `ifaeasy_device_types` | `keyword`（可选） | 查询可添加的 PLC/控制器设备类型及可用版本列表 |
| `ifaeasy_create_device` | `type_name`、`device_name`、`device_version`（可选，默认最新版本）、`parent_node_id`（可选） | 添加 PLC/控制器设备；创建后不自动保存 |
| `ifaeasy_rename_device` | `device_name`、`new_name` | 重命名设备，并通过设备列表回读验证；不自动保存 |
| `ifaeasy_delete_device` | `device_name` | 删除设备，并通过设备列表回读确认；不自动保存 |
| `ifaeasy_replace_device_type` | `device_name`、`type_name` | 替换设备型号/类型（按类型 MD5 调 `ReplaceDeviceType`，保留现有程序/对象，回读 MD5 验证）；不自动保存 |
| `ifaeasy_device_info` | `device_name` | 查询设备信息、端口列表、协议列表、IP 配置、硬件节点树 |
| `ifaeasy_module_info` | `device_name`、`node_name`（可选） | 查询硬件节点（模块/端口）属性、总线任务、参数与变量映射；不传 `node_name` 返回全部节点 |
| `ifaeasy_add_io_module` | `device_name`、`io_type_name`（如 `GL20-1600END`）、`count`（可选，默认 1） | 给 PLC 添加本地扩展 IO 模块；不自动保存 |
| `ifaeasy_add_subdevice` | `device_name`、`kind`（`io_module` / `servo_system` / `network_slave` / `coupler_io`）、`type_name`、`port_name`（servo/network 必填）、`rtu_name`（coupler 必填）、`count`（可选） | 通用添加子设备：本地 IO、伺服/驱动器（`AddServoSystem`）、网络从站（`AddNetworkSlaveModule`）、耦合器 IO（`AddInputOutputModuleOfCoupler`）；不自动保存 |
| `ifaeasy_delete_subdevice` | `device_name`、`subdevice_name`（名称或 nodeId） | 删除设备下的任意子设备/扩展模块，回读硬件节点确认；不自动保存 |

### 符号与跨端交接工具（2 个）

| 工具 | 参数 | 说明 |
|---|---|---|
| `ifaeasy_list_public_vars` | `plc_name`（可选）、`container`（可选）、`keyword`（可选）、`include_pou`（默认 `false`）、`offset`/`limit` | 查询 PLC 中已开启网络公开属性（`NetAccess` / `symbol`）的变量清单，返回完整符号名 `Application.<容器>.<变量>`、类型与访问权限 |
| `ifaeasy_verify_symbol_xml` | `xml_path`、`plc_name`（可选）、`expected_symbols`（可选）、`check_freshness`（默认 `true`） | 离线/在线自适应解析并校验 IFA 导出的 `<Symbolconfiguration>` XML：递归解析嵌套结构体与数组下标、校验类型与读写权限、在线时核对新鲜度防旧 XML，并产出标准 `handoff` 清单供 ITPEasy 衔接 |

## 本地文件布局

导出结果与 InoProShop 的 v2 布局同构：

```
PLC_1/
  编程/
    Main/
      Main.decl.st          # 声明面板内容
      Main.st               # 实现面板内容
    FB_Probe2/
      FB_Probe2.decl.st
      FB_Probe2.st
      FB_Probe2.M_Add.decl.st   # Method 平铺在父 FB 目录内
      FB_Probe2.M_Add.st
      FB_Probe2.A_Probe.st      # Action 只有实现体
    DUT_Struct.decl.st      # DUT / GVL 只有声明
    默认变量表.decl.st
.ifa-st/
  manifest.json             # 对象元数据、文件路径、哈希、基线与封装模板
  baseline/                 # 写回前漂移检测用的原文快照
```

规则：

- 只有带实现体的代码对象（PRG / FC / FB）占目录；Method / Action 平铺为 `父名.成员名`。
- 文件内容只包含编辑器可见的声明/实现文本；`PROGRAM`/`FUNCTION_BLOCK` 头、`Body`/`EndBody`、元数据注释、结束标记与分隔空行等封装层由工具自动管理，不需要手动修改。
- 不要修改 `.ifa-st/` 下的文件，不要新增/删除/重命名对象文件。

## 写回规则与已知限制

- **PRG / FC / FB / GVL / DUT**：走 `ImportSTSourceFile`，声明注释、空行、缩进、属性、初值与实现体均保留。
- **Method**：走 `UpdateSTMethod`；声明格式会被 IFA 规范化（例如 `xA: INT;`），变量文档注释保留为注释行，返回类型映射到 `ReturnChoiceType`。
- **Action**：IFA 的 Action 模型没有声明区，只写 body。
- **`SYS_VAR`**：系统变量表只读，导出时自动跳过。
- **Property / 非 ST 语言实现**：暂不支持，检测到时会跳过并给出 warning。
- **对象管理**：支持新建、重命名、删除程序对象与重命名变量；对象重命名的引用更新由 IFA 原生接口完成，变量重命名由工具做词法替换（不处理注释、字符串和 `.成员` 访问）。ST 编辑只处理已有 ST 对象，当前为整台 PLC 全量导出、仅写回发生变化的文件。
- **设备与硬件组态**：已支持设备类型查询、添加/重命名/删除/替换型号设备、本地 IO 模块与通用子设备（伺服/驱动器、网络从站、耦合器 IO）添加、子设备删除、端口/协议/IP/硬件节点树/模块详情查询；协议/链路编辑、IP 写入、IO 绑定暂未封装为工具。不同 PLC 型号支持的端口/子设备类型不同（如 EtherCAT 端口仅部分型号具备）；添加/替换模块或型号后建议重新编译并检查硬件组态。
- **诊断日志**：运行时写入 `logs/ifaeasy.log`；工具调用出错时自动生成 `logs/诊断报告.txt`，不包含任何作者或联系方式信息。

## 自带 Skill

`skills/ifaeasy-st/SKILL.md` 只负责工具选择与流程约定：

- 读取/修改 PLC 程序 → 使用复合工具 `ifaeasy_export_st` → 本地编辑 → `ifaeasy_apply_st`
- 查询状态、工程开关、设备、节点树、编译消息、诊断日志、底层接口 → 使用对应基础工具
- 明确禁止绕过复合工具手拼 `ImportSTSourceFile` / `UpdateSTMethod` 写回，也不使用 `ReplaceStPOU` 或 XML 重建声明

## 开发与测试

```powershell
# 运行全部单元测试
.\runtime\python\python.exe -X utf8 -m unittest discover -s tests -v
```

目录结构：

```
ifaeasy/
  server.py          # MCP stdio 服务入口（薄包装）
  cli.py             # 内部调试 CLI（export / apply）
  tools_basic.py     # 15 个基础工具
  tools_st.py        # 6 个复合工具（对象管理与导出/写回编排）
  tools_device.py    # 10 个设备与硬件组态工具
  tools_symbol.py    # 2 个公开变量与符号 XML 校验工具
  st_layout.py       # 原生 ST 拆分/拼装、路径规划、manifest
  st_method.py       # METHOD 文本解析与元数据合并
  compile_check.py   # 编译轮询与诊断收集
  discovery.py       # IDE 路径发现、扩展配置修补、启动辅助
  grpc_client.py     # 反射式客户端与连接单例
  diagnostics.py     # 运行日志与诊断报告
skills/ifaeasy-st/   # 自带 skill
tests/               # 123 个单元测试
runtime/ runtime_pkgs/  # 离线 Python 运行时与第三方依赖
```

## 更新记录

版本变更见 [CHANGELOG.md](./CHANGELOG.md)。

## 许可证

本项目基于 [MIT License](./LICENSE) 开源。
