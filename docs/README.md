# General Docs 文档入口

本目录记录 General Docs 的当前架构、规范、决策、操作指南和命令参考。

## 权威关系

1. 代码和测试是实际运行行为的最终事实。
2. 活跃工作文档是对应功能实施意图、过程和验收的权威来源。
3. 架构、规范和参考文档记录已经稳定的当前事实与长期契约。
4. roadmap、status 和 debt 记录计划、状态和当前妥协。

实施中的目标行为可以先进入 work 文档，但功能完成时必须同步正式文档。正式文档不得依赖
work 文档才能成立。工作文档始终由用户决定何时删除，工具不会自动删除或归档。

## 核心文档

- [文档系统架构](architecture/document-system.md)
- [受管文档规范](specs/document-schema.md)
- [ADR 索引](decisions/INDEX.md)
- [文档编写指南](guides/authoring.md)
- [命令行参考](reference/cli.md)

## 接入和迁移

- [项目接入指南](adoption.md)
- [qhe 风格文档迁移指南](migration-qhe.md)

`execution` profile 提供 `docs/work/`、`docs/status/` 和 `docs/roadmap.md`；`debt`
profile 提供 `docs/debt/`。未启用的 profile 不应创建空目录来伪装项目需要这些文档。
