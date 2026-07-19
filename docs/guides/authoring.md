# Author And Maintain Documentation

- Type: `guide`
- Status: `current`
- Updated: `2026-07-20`
- Owner: `general-docs`

## Goal

在不混淆当前事实、实施意图和历史记录的前提下新增或更新项目文档。

## Prerequisites

项目已经完成 [General Docs 接入](../adoption.md)，并能通过
`python3 .docctl/docctl.py doctor` 检查 Python、rumdl、配置和缓存忽略规则。

## Procedure

先判断内容归属：当前边界进入 architecture，稳定契约进入 specs 或 reference，设计理由进入
decision，操作步骤进入 guide，实施计划与流水账进入 work，当前妥协进入 debt。

使用 `python3 .docctl/docctl.py new <type> --title "..."` 创建受管文档。填写元数据和模板必需
章节；完成开发时同步正式文档、更新 work 的验证和形式化信息，但不要替用户删除 work。

修改 ADR、work 或 debt 后运行 `python3 .docctl/docctl.py index` 更新派生索引。

## Verification

运行：

```bash
python3 .docctl/docctl.py verify
```

该命令必须同时通过结构检查、`rumdl fmt --check` 和 `rumdl check`。

## Troubleshooting

索引过期时运行 `index`。格式检查失败时先运行 `format`，再审阅 diff。旧仓库问题过多时使用
`mode = "advisory"` 渐进迁移，但新仓库应直接使用 `enforced`。

不要通过关闭关系、链接或生命周期规则来隐藏真实冲突。确需修改 schema 时新增 ADR 并提升
schema 版本。
