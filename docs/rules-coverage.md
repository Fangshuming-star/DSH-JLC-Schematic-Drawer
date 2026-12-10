# 绘制要求 → 审核规则 对照表

> 每条要求都有对应的机器判据；表中「覆盖」= 已有规则，「缺口」= 尚未脚本化（如实登记）。

| # | 要求 | 规则 | 覆盖 |
| --- | --- | --- | --- |
| 1 | 同一 datasheet 模块内尽量用导线，少用网络标签 | `S-NET-LABEL-EXCESS`（按可减数量计罚，本地网络目标 0）、`S-LABEL-ONLY-PIN`（引脚只有标签没导线）、`S-LABEL-ONLY-PAGE`（整页导线过少） | ✅ |
| 2 | 只允许直角，禁止斜线 | `H-DIAGONAL`（硬，零容忍） | ✅ |
| 3 | 导线不得穿过电阻/电容等符号 | `H-WIRE-BODY`（硬，不再豁免自身引脚） | ✅ |
| 3b | 导线不得穿过网络标签 | `S-LABEL-WIRE`（软，权重 2.0） | ✅ |
| 4 | 标签不得大量重叠/冗余 | `S-LABEL-COMP`、`S-LABEL-LABEL`、`S-LABEL-HEAVY`、`S-LABEL-REDUNDANT` | ✅ |
| 5 | 模块/引脚之间要留白 | `S-WHITESPACE`（间距 < 4）、`S-COMP-TIGHT`、`S-MODULE-SPARSE` | ✅ |
| 6 | 文字不得倒置 | `S-LABEL-ROT`（默认关：EDA 渲染会自动保持方向，按 rotation 判会误判） | ⚠️ 部分 |
| 7 | 不得共线又相交的重合导线 | `H-WIRE-OVERLAP`（不同网=硬）、`S-WIRE-DUP`（同网重复） | ✅ |
| 8 | 每页必须在对应有 PCB 的图页下绘制 | 无（需工程级解析 board↔sheet 关系） | ❌ 缺口 |
| 9 | 不得靠删器件/删线凑分 | `S-LABEL-ONLY-PAGE`（导线过少）、`S-DUPLICATE-REF`、`H-COMP-OVERLAP` | ⚠️ 部分 |
| 10 | 分科目达标才算过 | `subjects` 六科：连通/正交/穿体压叠/标签/走线/布局 | ✅ |
| 11 | 同页多 datasheet 合页 | 网络跨 ≥2 模块允许 1 个标签；`S-MODULE-GAP` 模块留白 <10 报出 | ✅ |
| 12 | 标签"该共用才共用" | `S-NET-LABEL-EXCESS` 只罚 80 单位内可合并处，电源网罚分 ×0.5 | ✅ |

## 已知缺口（如实登记）

- **E 基元只出计划**：`draw stub/relabel/bus/merge` 不写 EDA，需由 EDA CLI 执行 ops。
- **`draw merge` 只算平移**：不检测合并后新产生的导线交叉/标签重叠，需落图后 verify。

1. **图页是否挂在 board 下**：需要读工程树（board ↔ sheet 绑定），当前 manifest 没有该信息。
2. **文字倒置 / 镜像**：EDA 渲染会归一化文字方向；真正的倒置来自镜像标签或字体异常，需按渲染几何反推，暂未实现。
3. **删器件凑分**：目前只能靠 `S-LABEL-ONLY-PAGE` 与重复位号间接发现；要和 BOM/网表数量比对才能严格判定。

> 判据变更后必须重新锁定（面板「按当前判据重新锁定」），否则 `gate.ok=false` 分数作废。
