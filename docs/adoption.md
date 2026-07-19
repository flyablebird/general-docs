# 项目接入指南

## 新项目

从 General Docs 仓库执行：

```bash
python3 scripts/docctl.py init \
  --target /path/to/project \
  --profile core,execution
```

`core` 是默认层，包含架构、规范、决策、指南和参考。需要功能实施指南、流水账、status 和
roadmap 时启用 `execution`；确实维护当前技术债时再启用 `debt`。

初始化不会覆盖已有 `docs-system.toml`、`.rumdl.toml` 或 `.gitignore`。已有 rumdl 配置需要
人工合并；已有 `.gitignore` 必须包含 `.rumdl_cache/`。

## Agent 接入

新仓库可以直接使用 [`AGENTS.snippet.md`](../templates/AGENTS.snippet.md)。已有 `AGENTS.md`
应人工合并文档入口、正式文档同步和 work 只能由用户删除三项约束，初始化器不会自动改写。

## CI

CI 安装配置所要求的 rumdl 版本后，只需执行：

```bash
python3 scripts/docctl.py verify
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

审阅映射后初始化为 `mode = "advisory"`，只要求新文档符合模板。迁移完成后运行 `index`、
修复全部报告并切换为 `mode = "enforced"`。不要维护永久忽略的错误基线。
