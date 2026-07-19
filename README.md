# General Docs

General Docs 是一套面向 Rust、C++ 及其它语言项目的文档治理工具包。它把
Markdown 格式检查、文档类型、权威关系、ADR、工作记录和本地链接验证组合为一个
可复制到项目内的工作流。

核心依赖只有 Python 3.11+ 标准库和
[`rumdl`](https://github.com/rvben/rumdl)。项目语言及构建系统不会影响文档检查。

## 快速开始

从本仓库初始化目标项目：

```bash
python3 scripts/docctl.py init \
  --target /path/to/project \
  --profile core,execution
```

初始化器把完整工具 bundle 安装到目标项目的 `.docctl/`，不会占用宿主项目的 `templates`、
`profiles` 或 `scripts`。进入目标项目后执行：

```bash
python3 .docctl/docctl.py index
python3 .docctl/docctl.py verify
```

完整设计和接入说明见[文档入口](docs/README.md)。

## 核心原则

- 代码和测试是实际运行行为的最终事实。
- 活跃工作文档是功能实施意图、过程和验收的权威来源。
- 正式文档记录已经稳定的架构、规范和参考信息。
- 工作文档由用户决定何时删除，工具不会自动删除或归档。
- Rust API 留在 rustdoc，C++ API 留在源码注释或 Doxygen，Markdown 不重复维护。
