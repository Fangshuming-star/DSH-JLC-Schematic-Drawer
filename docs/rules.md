# 规则与科目对照表

> 由 `schopt/*.py` + `RulesConfig.weight` + `verify.SUBJECTS` 自动生成。
> 共 **40 条规则**、6 个科目。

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
| `S-CAP-HORIZ` | 软 | 1 | 布局密度 |
| `S-COMP-TIGHT` | 软 | 2 | 穿体压叠 |
| `S-CROSS` | 软 | 1 | 走线质量 |
| `S-GRID` | 软 | 1 | 正交布线 |
| `S-LABEL-COMP` | 软（历史软名） | 1.5 | 标签规范 |
| `S-LABEL-HEAVY` | 软 | 1 | 标签规范 |
| `S-LABEL-LABEL` | 软（历史软名） | 1.5 | 标签规范 |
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
| `S-RAIL-SIDE` | 软 | 1 | 布局密度 |
| `S-STUB-SHORT` | 软 | 1 | 走线质量 |
| `S-TRUNK-MISSING` | 软 | 3 | 走线质量 |
| `S-WHITESPACE` | 软 | 1 | 布局密度 |
| `S-WIRE-CORRIDOR` | 软 | 1 | 走线质量 |
| `S-WIRE-DANGLING` | 软 | 2 | 连通 |
| `S-WIRE-DUP` | 软 | 1 | 走线质量 |

## 计分口径

- 总分：`score = 100 − 12×hard − Σ min(单规则罚分, 12)`
- 分科目：`score = 100 − 25×hard − 6×该科目罚分`，`pass = hard==0 且 score≥60`
- 整页通过：`hard==0` 且 `score≥阈值` 且 **6 科全过** 且 `gate.ok==true`

## 风格类新规则（v0.42）

| 规则 | 含义 |
| --- | --- |
| `S-TRUNK-MISSING` | ≥3 脚的同一网络没有共用干线，却用 ≥2 个标签连接 |
| `S-STUB-SHORT` | 从引脚引出的首段 <8 单位，拐角会贴住引脚名 |
| `S-CAP-HORIZ` | 跨电源/地的电容横放（应竖放 90°） |
| `S-RAIL-SIDE` | 电源标签落在页面下半 / GND 标签落在上半 |

- 未挂科目的规则：无
