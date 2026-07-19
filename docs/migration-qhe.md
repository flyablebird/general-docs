# qhe 风格文档迁移指南

## 目标

本指南只描述从 qhe 风格文档系统到 General Docs 的概念映射，不会修改 qhe，也不会自动
移动、合并、删除或格式化任何文件。

## 映射

| qhe 位置 | General Docs 位置 | 处理原则 |
| --- | --- | --- |
| `docs/project/modules/` | `docs/architecture/` | 保留当前职责、接口、状态机和数据流 |
| `docs/project/design/` | `docs/specs/` | 提炼稳定契约，移除实现日志 |
| `docs/design/` | `docs/specs/` | 通过 Scope 表达宿主无关范围 |
| `docs/project/adr/` | `docs/decisions/` | 每条 ADR 独立文件，保留稳定 ID 和关系 |
| `docs/project/status/` | `docs/status/` | 仅在启用 execution profile 时迁移 |
| `docs/project/debt/` | `docs/debt/` | 每条当前债务独立文件 |
| `docs/work/` | `docs/work/` | 保留实施指南、流水账、验证和用户删除权 |
| `docs/archive/` | 无默认位置 | 仅在确有独立保留理由时启用归档 |

## 主要差异

General Docs 不固定 ADR 或 debt 领域，不把大量记录汇编进共享文件，不使用中文机器字段，
也不限制项目根目录只能出现极少数 Markdown。README、CONTRIBUTING、SECURITY、CHANGELOG
等行业惯例文件可以继续保留。

Work 文档并非噪音。它在功能开发期间承担权威实施指南和完整流水账；与正式文档的区别在于
前者描述正在发生的变化，后者描述已经稳定的事实。完成后仍由用户决定是否以及何时删除。

## 迁移顺序

先运行只读 `audit`，再建立文档入口和核心目录。随后逐条拆分 ADR/debt、迁移正式事实，最后
处理 work 的 `Formal-Docs` 和状态。索引只能在原始记录完成后生成，不能从旧索引反向恢复
事实。
