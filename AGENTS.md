# Agent 文档规则

修改代码前先从 `docs/README.md` 查找相关架构、规范、决策和活动工作文档。

涉及边界、契约、数据流、设计决策或长期妥协的改动，必须同步对应正式文档。独立功能的
实施计划、流水账、验证结果和人工验收记录进入 `docs/work/`；工作文档只能由用户决定
何时删除。

修改文档后运行：

```bash
python3 scripts/docctl.py index
python3 scripts/docctl.py verify
```
