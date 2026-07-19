# Docctl Command Reference

- Type: `reference`
- Status: `current`
- Updated: `2026-07-20`
- Owner: `general-docs`

## Overview

`.docctl/docctl.py` 是不依赖第三方 Python 包的单文件 CLI。默认以 bundle 所在项目根为仓库根，
也可使用全局 `--root` 指定其它仓库。源码仓库的 `scripts/docctl.py` 仅用于开发入口。

## Syntax

```text
docctl.py [--root PATH] init --target PATH --profile core,execution
docctl.py [--root PATH] new TYPE --title TITLE [--owner OWNER]
docctl.py [--root PATH] index|check|format|verify|report|audit|doctor
docctl.py sync --source BUNDLE_PATH
```

支持的 profile 是 `core`、`execution` 和 `debt`。支持通过 `new` 创建的类型是 architecture、
spec、decision、guide、reference、work、status 和 debt。

## Semantics

`check`、`report`、`audit`、`doctor` 和 `sync` 不写受管文件。`verify` 自身只读，它会先
执行 `doctor`，但 rumdl 可以创建忽略的缓存。`init`、`new`、`index` 和 `format` 是显式
写入命令。`init` 安装完整 `.docctl/` bundle，冲突或文档验证失败会回滚本次创建的文件。

`init` 不覆盖已有 `docs-system.toml` 或 `.docctl`；已有 `.rumdl.toml` 和 `.gitignore` 会被保留并
给出合并提示。`sync` 只显示当前 bundle 与指定来源之间的 unified diff，不执行升级。

`advisory` 模式输出结构问题但返回成功，适合迁移；`enforced` 模式将问题作为失败，适合 CI。

## Compatibility

Python 最低版本为 3.11。当前 schema 为 1，工具版本为 0.2.0，bundle 版本为 1，默认要求
rumdl 0.2.37+。
`doctor` 会检查这些前置条件。

## Examples

```bash
python3 .docctl/docctl.py new decision --title "Choose an async runtime" --owner runtime
python3 .docctl/docctl.py index
python3 .docctl/docctl.py verify
```
