# Managed Document Schema

- Type: `spec`
- Status: `accepted`
- Updated: `2026-07-20`
- Owner: `general-docs`

## Scope

本规范适用于 `docs-system.toml` 中已启用 profile 所拥有的 Markdown 文档。普通 README、
接入说明和迁移说明可以不带受管元数据。

## Contract

受管文档第一行必须是唯一 H1。跳过 H1 后的空行，紧接着必须是连续的英文元数据字段：

```markdown
# Example

- Type: `architecture`
- Status: `current`
- Updated: `2026-07-20`
- Owner: `project`
```

字段名称区分大小写，日期使用真实 ISO 日期。每种文档类型的必需字段、允许状态和章节由
`docctl` schema 定义。未知字段被视为拼写或 schema 漂移并导致检查失败。

## Semantics

`core` profile 管理 architecture、spec、decision、guide 和 reference。`execution`
profile 管理 work、status 和 roadmap。`debt` profile 管理当前技术债。

ADR 使用 `ADR-NNNN`，work 使用 `WORK-YYYY-NNN`，技术债使用 `TD-YYYY-NNN`。ADR 的
替代和修订关系必须双向、无自引用、无环，并指向存在的决策。

Work 允许 `draft`、`active`、`blocked`、`awaiting-validation` 和 `completed`。完成的 work
必须列出同步后的正式受管文档路径，或显式写成 `not-required`；普通 README、源码或未受管
Markdown 不算正式化；无论状态为何，删除权都属于用户。

## Compatibility

正文使用 UTF-8 Markdown，内容语言不限。工具要求 Python 3.11+ 和满足配置最低版本的
`rumdl`。`rumdl_command` 可以指向 PATH 中的命令、仓库内可执行文件或绝对路径。元数据使用
普通 Markdown 列表，避免依赖 YAML/TOML front matter 的渲染器行为。

`docctl` 的 Markdown 扫描器支持 ATX 标题、围栏和缩进代码、行内代码、行内链接和引用定义，
但不宣称完整 CommonMark 兼容。未支持的结构不作为 `docctl` 的结构事实；Markdown 语法仍由
`rumdl` 负责检查。

schema 变更必须提升 `schema_version`；工具版本升级不能在未提升 schema 的情况下改变既有
字段和状态含义。

## Examples

[`templates/`](../../.docctl/templates/) 提供全部受管文档类型的最小合法示例。Rust 和 C++ fixture
使用相同 schema，不引入语言专属字段。
