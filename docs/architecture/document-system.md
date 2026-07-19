# General Docs Architecture

- Type: `architecture`
- Status: `current`
- Updated: `2026-07-20`
- Owner: `general-docs`

## Purpose

General Docs 为不同编程语言的仓库提供一致的 Markdown 文档分类、生命周期、格式和结构
检查。目标项目不需要把文档工具绑定到 Cargo、CMake 或其它项目构建系统。

## Boundaries

`.docctl/docctl.py` 负责文档类型、元数据、关系、本地链接和生成索引；General Docs 源码仓库的
`scripts/docctl.py` 只是开发入口。`rumdl` 负责 Markdown 格式与语法。源代码 API 文档仍由
rustdoc、Doxygen 或语言自身工具负责。

工具不检查产品实现是否符合文档，也不访问外部链接，不会删除或归档工作文档。

## Interfaces

仓库通过 `docs-system.toml` 声明 schema 版本、工具版本、文档根目录、检查模式、rumdl 可执行
文件和启用的 profile。初始化项目将 `.docctl/` 作为自包含 bundle；bundle manifest 管理工具、
profile 和模板资产。受管 Markdown 使用 H1 后的固定英文元数据字段块，并按类型提供必需章节。

CLI 的只读入口是 `check`、`verify`、`report`、`audit`、`doctor` 和 `sync`。显式写入入口是
`init`、`new`、`index` 和 `format`。

## Data Flow

`docctl` 从当前 bundle 读取 profile 和模板，由配置得到受管文档类型，随后解析文档、建立 ID
与 ADR 关系图、验证 work 生命周期、本地链接和索引。所有仓库路径在配置加载阶段验证为仓库内
路径。`verify` 再执行环境与版本自检，并调用
`rumdl fmt --check` 和 `rumdl check`，任一强制检查失败都会返回非零状态。

`index` 从独立 ADR、work 和 debt 文档生成各自的 `INDEX.md`，使记录保持独立审阅的同时
支持按状态和日期批量浏览。

## Invariants

- 所有结构检查默认只读且输出稳定的失败状态。
- 写入命令不得访问所选仓库之外的路径。
- `init` 不覆盖已有 `docs-system.toml`、`.docctl` 或项目文件；失败时回滚本次创建的文件。
- 初始化项目的工具资产只位于 `.docctl/`，不占用宿主的 `templates`、`profiles` 或 `scripts`。
- work 的 `Retirement` 必须为 `user-decision`。
- completed work 的 `Formal-Docs` 必须指向正式受管文档，或显式使用 `not-required`。
- 正式文档不得链接 work 作为成立条件。
- 生成索引不得成为原始事实来源。
- 未启用的 profile 不影响项目检查。

## References

- [受管文档规范](../specs/document-schema.md)
- [采用独立文档和生成索引](../decisions/ADR-0001-independent-records-generated-indexes.md)
- [命令行参考](../reference/cli.md)
