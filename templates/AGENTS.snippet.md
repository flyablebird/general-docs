# Agent 文档工作流片段

修改代码前先读取 `docs/README.md` 及相关正式文档和活动工作文档。涉及边界、契约、
数据流、设计决策或长期妥协时同步文档。工作记录只能由用户决定何时删除。

完成修改前运行：

```bash
python3 scripts/docctl.py index
python3 scripts/docctl.py verify
```
