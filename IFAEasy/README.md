# IFAEasy

IFAEasy 是一个面向 Inovance iFA Evolution 的 MCP 服务器，用来读取/修改工程与 PLC 程序、编译并查看诊断。

## 目录结构

```
IFAEasy/
  pyproject.toml
  README.md
  ifaeasy/            # MCP 服务与核心模块
  skills/ifaeasy-st/  # 自带 skill：说明何时用哪个工具
  tests/              # 单元测试
  runtime/            # 离线 Python 运行时
  runtime_pkgs/       # 第三方依赖（grpcio / protobuf 等）
```

## 运行入口

```powershell
python -X utf8 -m ifaeasy.server
```

MCP 客户端直接配置上述 Python 模块入口即可（如运行时使用本目录 `runtime\python\python.exe`，设置 `PYTHONPATH` 指向本项目根目录、`PYTHONUTF8=1`）。

## 工具概览

**基础工具（15 个）**

- 环境与工程：`ifaeasy_health`、`ifaeasy_prepare`、`ifaeasy_restart`、`ifaeasy_project_open`、`ifaeasy_project_save`、`ifaeasy_project_close`、`ifaeasy_project_create`
- 设备与编程辅助：`ifaeasy_device_list`、`ifaeasy_view_tree`、`ifaeasy_logic_tree`、`ifaeasy_compile`、`ifaeasy_messages`
- 底层与诊断：`ifaeasy_call`、`ifaeasy_schema`、`ifaeasy_feedback`

**复合工具（2 个）**

- `ifaeasy_export_st`：导出整台 PLC 的原生 ST 到本地文件树（含 manifest 与基线快照）
- `ifaeasy_apply_st`：把本地改动按对象类型写回工程，编译校验，0 错误才保存，失败自动回滚

## 自带 Skill

`skills/ifaeasy-st/SKILL.md` 说明什么场景使用复合工具、什么场景使用基础工具，以及编辑规则与禁忌（如 Method 走 `UpdateSTMethod`、Action 只有 body、`SYS_VAR` 跳过等）。

## 测试

在项目根目录运行：

```powershell
.\runtime\python\python.exe -X utf8 -m unittest discover -s tests -v
```
