# 规则与科目对照表

> 本表由 `schopt/*.py` + `RulesConfig.weight` + `verify.SUBJECTS` 自动生成，改规则后请重跑生成脚本。
> 共 **36 条规则**、6 个科目。

| 规则 | 级别 | 权重 | 所属科目 |
| --- | --- | --- | --- |
| `H-COMP-OVERLAP` | 硬 | 0 | 穿体压叠 |
| `H-CONTENT-OVERFLOW` | 硬 | 0 | 布局密度 |
| `H-DIAGONAL` | 硬 | 0 | 正交布线 |
| `H-DUP-REF` | 硬 | 0 | 标签规范 |
| `H-LABEL-COMP` | 硬 | 0 | 穿体压叠 |
| `H-LABEL-LABEL` | 硬 | 0 | 穿体压叠 |
| `H-OFF-PAGE` | 硬 | 0 | 布局密度 |
| `H-WIRE-BODY` | 硬 | 0 | 穿体压叠 |
| `H-WIRE-OVERLAP` | 硬 | 0 | 穿体压叠 |
| `H-WIRE-PIN-ROW` | 硬 | 0 | 穿体压叠 |
| `S-BENDS` | 软 | 1.5 | 正交布线 |
| `S-COMP-TIGHT` | 软 | 2 | 穿体压叠 |
| `S-CROSS` | 软 | 1 | 走线质量 |
| `S-GRID` | 软 | 1 | 正交布线 |
| `S-LABEL-COMP` | 软（历史软名，现已恒判硬） | 1.5 | 标签规范 |
| `S-LABEL-HEAVY` | 软 | 1 | 标签规范 |
| `S-LABEL-LABEL` | 软（历史软名，现已恒判硬） | 1.5 | 标签规范 |
| `S-LABEL-ONLY-PAGE` | 软 | 2 | 连通 |
| `S-LABEL-ONLY-PIN` | 软 | 1.2 | 连通 |
| `S-LABEL-REDUNDANT` | 软 | 1 | 标签规范 |
| `S-LABEL-ROT` | 软 | 1 | 标签规范 |
| `S-LABEL-WIRE` | 软 | 2 | 标签规范 |
| `S-MISALIGNED` | 软 | 0.5 | 布局密度 |
| `S-MODULE-GAP` | 软 | 1 | 布局密度 |
| `S-MODULE-SPARSE` | 软 | 0.5 | 布局密度 |
| `S-NET-LABEL-EXCESS` | 软 | 1.5 | 标签规范 |
| `S-NET-ORPHAN` | 软 | 2 | 连通 |
| `S-PAGE-UNBOUND` | 软 | 1 | 布局密度 |
| `S-PARALLEL` | 软 | 1.5 | 走线质量 |
| `S-PART-LABEL-ONLY` | 软 | 2 | 连通 |
| `S-PIN-FLOAT` | 软 | 1 | 连通 |
| `S-PLACEMENT-GAIN` | 软 | 0.5 | 布局密度 |
| `S-WHITESPACE` | 软 | 1 | 布局密度 |
| `S-WIRE-CORRIDOR` | 软 | 1 | 走线质量 |
| `S-WIRE-DANGLING` | 软 | 2 | 连通 |
| `S-WIRE-DUP` | 软 | 1 | 走线质量 |

## 计分口径

- 总分：`score = 100 − 12×hard − Σ min(单规则罚分, 12)`
- 分科目：`score = 100 − 25×hard − 6×该科目罚分`，`pass = hard==0 且 score≥60`
- 整页通过：`hard==0` 且 `score≥阈值`（默认 94）且 **6 科全过** 且 `gate.ok==true`
- 任何硬规则命中 → 整页 FAIL，不参与分数讨论

## 关键硬规则（用户口径）

| 规则 | 判定 |
| --- | --- |
| `H-WIRE-PIN-ROW` | 一段导线同时压过 ≥3 个引脚（沿排针/IC 引脚排穿过） |
| `H-LABEL-COMP` | 标签与器件本体**任何**重叠 |
| `H-LABEL-LABEL` | 两个标签**任何**重叠（导线网名文本不豁免） |
| `H-COMP-OVERLAP` | 器件本体互相重叠 |
| `H-WIRE-BODY` | 导线穿过器件本体 |
| `H-WIRE-OVERLAP` | 不同网导线共线重合 |
| `H-DIAGONAL` | 斜线 |
| `H-CONTENT-OVERFLOW` | 内容超出声明图框 |
| `H-OFF-PAGE` | 图元越出页面 |

## 覆盖校验

- 未挂科目的规则：无
- 由 `tests/test_hard_overlaps.py::SubjectCoverageTest` 强制校验（漏挂/重复挂即失败）。
