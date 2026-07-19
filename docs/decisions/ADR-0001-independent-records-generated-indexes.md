# Keep Records Independent And Generate Indexes

- Type: `decision`
- ID: `ADR-0001`
- Status: `accepted`
- Date: `2026-07-20`
- Updated: `2026-07-20`
- Owner: `general-docs`
- Supersedes: `none`
- Superseded-By: `none`
- Amends: `none`
- Amended-By: `none`

## Context

按领域把大量 ADR 或技术债汇编到少数文件，能够连续浏览，但会扩大合并冲突、降低单条记录
的审阅粒度，并使领域清单变成工具硬编码。完全使用独立文件则会让大量记录难以浏览。

## Decision

ADR、work 和 debt 各自使用独立 Markdown 文件。`docctl index` 根据受管元数据生成按 ID、
状态和日期排列的 `INDEX.md`，结构检查拒绝缺失或过期的索引。

## Alternatives

考虑过按领域维护汇编文件，但拒绝将项目 owner 固化进通用工具。也考虑过完全依赖文件系统
和搜索命令，但它无法为普通 Markdown 阅读者提供稳定入口。

## Consequences

独立记录获得更好的合并和审阅边界，同时仍可通过生成索引浏览。修改受管记录后必须运行
`docctl index`。索引只是派生导航，不能承载原始决策或状态事实。
