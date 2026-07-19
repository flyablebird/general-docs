# 项目接入指南

## 新项目

从 General Docs 仓库执行：

```bash
python3 /path/to/general-docs/scripts/docctl.py init \
  --target /path/to/project \
  --profile core,execution
```

初始化后在目标项目中使用 `.docctl/docctl.py`。`core` 是默认层，包含架构、规范、决策、指南和
参考。需要功能实施指南、流水账、status 和 roadmap 时启用 `execution`；确实维护当前技术债时
再启用 `debt`。

初始化不会覆盖已有 `docs-system.toml`、`.rumdl.toml` 或 `.gitignore`。已有 rumdl 配置需要
人工合并；已有 `.gitignore` 必须包含 `.rumdl_cache/`。

## rumdl 安装

rumdl 是运行期可执行文件，不要求目标项目把构建系统改为 Cargo。Rust 环境可以使用固定版本的
`cargo install`，C++ 或其它环境可以使用预编译二进制，并通过 `rumdl_command` 配置命令名或
路径；`doctor` 会验证实际版本是否满足 `rumdl_min_version`。

## Agent 接入

新仓库可以直接使用 [`AGENTS.snippet.md`](../.docctl/templates/AGENTS.snippet.md)。已有 `AGENTS.md`
应人工合并文档入口、正式文档同步和 work 只能由用户删除三项约束，初始化器不会自动改写。

## CI

CI 安装配置所要求的 rumdl 版本后，只需执行：

```bash
python3 .docctl/docctl.py verify
```

不要在 CI 中运行 `format` 或 `index` 后提交结果。CI 应拒绝格式漂移和过期索引，而不是静默
修改仓库。

## 现有项目

先从工具包运行只读审计：

```bash
python3 /path/to/general-docs/scripts/docctl.py \
  --root /path/to/project \
  audit
```

审阅映射后初始化为 `mode = "advisory"`，只要求新文档符合模板。`.docctl/` 是目标项目唯一的
bundle 目录，不会占用已有的 `templates`、`profiles` 或 `scripts`。迁移完成后运行 `index`、
修复全部报告并切换为 `mode = "enforced"`。不要维护永久忽略的错误基线。
