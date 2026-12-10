# schopt 引擎三处缺陷修复报告

- 日期：2026-12-10
- 工作区：`C:\Users\方丛治\Desktop\DSH工作区\原理图绘制反复核查器`
- 范围：只改 `schopt/bom.py`（新建）、`schopt/cli.py`、`schopt/easyeda.py`、`schopt/rules.py`、`tests/test_*.py`。
  `schopt/model.py` 与 `schopt/verify.py` 未改（`verify.py` 哈希与修改前一致：
  `sha256 7ef522e8924524430734f068506d205f46368c45d42ac45e1886d4f3516b536a`）。
  未动 `release/`、`plugin/`、`index.js`、`client.js`；未提交 git、未打包、未改任何判据阈值。

## 结论摘要

| 缺陷 | 状态 | 关键实测 |
| --- | --- | --- |
| 1 BOM 对账不够健壮 | 完成 | 真实 xlsx 抽出 **160** 个位号（100~300 区间），**无 A1/B1 坐标**；列 B / 表头「位号」/ 工作表「器件引脚连接」 |
| 2 board↔sheet 校验缺失 | 完成 | `.eprj3` 权威链路打通；RevE **17/17 页 bound=False**（`schematic_unbound`）；规则默认关闭 |
| 3 新规则缺回归用例 | 完成 | 新增 27 条测试，全量 **69 → 96**，`OK` |

## 改动文件

| 文件 | 改动 |
| --- | --- |
| `schopt/bom.py` | 新建。xlsx/csv 读取、位号列自动探测、坐标噪声过滤、`read_bom` / `reconcile` |
| `schopt/cli.py` | `cmd_bom` 改为调 `bom.py`；`bom` 子命令帮助改为 `.xlsx/.xlsm/.csv/.tsv` |
| `schopt/easyeda.py` | 新增 `find_project_index` / `read_project_index` / `project_binding` / `_sch_dir_name` / `_project_meta`；`build_manifest` 的 `meta` 补工程绑定字段 |
| `schopt/rules.py` | 新增 `RulesConfig.check_page_unbound`（默认 False）、权重 `S-PAGE-UNBOUND: 1.0`、规则 `check_page_unbound`；`H-CONTENT-OVERFLOW` 补 `geometry`（内容/声明/超出/容差） |
| `tests/test_rules_geometry.py` | 新建。三条规则各「命中 / 不命中 / 边界」+ `S-PAGE-UNBOUND` 3 条 |
| `tests/test_bom.py` | 新建。xlsx 内联字符串、坐标列过滤、混排位号列、CSV 兼容、位号列缺失 |
| `tests/test_project_binding.py` | 新建。向上找 `.eprj3`、绑定/未绑定/标题回退、manifest.meta 集成 |
| `docs/ENGINE-FIX-REPORT.md` | 本报告 |

---

## 缺陷 1：BOM 对账不够健壮

### 实现（`schopt/bom.py`）

1. **xlsx 直接读**：`zipfile` 解包 → `xl/workbook.xml` + `xl/_rels/workbook.xml.rels` 定位工作表 →
   正则解析 `<row>` / `<c>` / `<is><t>` / `<v>`。只用标准库（`zipfile/re/csv/html`），无第三方依赖。
   共享字符串（`xl/sharedStrings.xml`）分支已实现；**RevE 这份 xlsx 全部是内联字符串，无 sharedStrings**。
2. **按列自动探测位号列**：对每列去掉表头行后统计
   - `strict_rate` = 整值命中 `^[A-Z]{1,3}[0-9]+$` 的占比（主判据，要求 >30%）
   - 表头命中「位号 / REF / Reference / Designator / 编号」加 **0.25** 分（只作加分）
   - `token_rate` = 值里含位号词的占比（+0.05 弱先验；无纯位号列时用于退化抽词）
   - 评分 `strict_rate + 0.25*表头 + 0.05*token_rate`，跨所有工作表取最高
3. **坐标噪声过滤**：
   - 整列的值都等于自身单元格地址（`B2` 写在 `B2`……），`coord_ratio>=0.9` 判坐标列直接丢弃；
   - 选中列里「值 == 自身地址」且该列有坐标倾向时逐格剔除，计入 `coordinate_filtered`；
   - 单元格 `r="A1"` 属性从不参与取值——这是旧口径把 A1/B1 当位号的根因。
4. **返回契约**：`reconcile()` 返回 `{missing_on_page, extra_on_page, uncertain_columns}`；
   `uncertain_columns` 记录未选中的可疑列（工作表/列/表头/命中率/唯一位号数/`status`）。
5. **CSV 行为保留**：表头命中「位号/REF/…」直接用该列并保留逗号多值拆分（`"R2, C3"` → R2、C3）；
   无表头时退回按内容自动探测；`xls/et` 明确报不支持。

### 实测（真实数据）

命令：

```
python -m schopt.cli bom \
  --page "E:/…/穿针引线主控板-RevE/sch/穿针引线主控板_RevE/SCH12_电机驱动.esch2" \
  --bom "C:/Users/方丛治/Desktop/DSH工作区/DSH-Go/_out/pin_tables/01_交付_RevE/数据/穿针引线主控板_RevE_表格数据.xlsx"
```

结果（`out/_bom_sch12.json`，退出码 1 = 单页可见的 mismatch，符合预期）：

| 指标 | 值 |
| --- | --- |
| 识别格式 / 工作表 / 列 | `xlsx` / `器件引脚连接` / `B` |
| 位号列表头 | `位号` |
| BOM 位号数 | **160**（100~300 区间内） |
| 坐标噪声过滤数 | **0**（该列本身无自身地址噪声） |
| 页面器件数 | 9（SCH12 实际器件：U10/U11/J6/F2/D4/R160/R164/R80/R150） |
| missing_on_page | 151 |
| extra_on_page | 0 |
| uncertain_columns | 8 条（如 `核查疑点!A ID` 15 个、`PCB元件与走线表!B 位号/名称` 160 个但严格率 0，故未选） |

位号前缀集合：`{BZ, C, D, F, J, JP, L, LED, Q, R, SW, TP, U}`。
A/B 开头只有 `BZ1`（蜂鸣器），**没有 A1 / B1 这类单元格坐标**。

CSV 兼容实测（3 行临时 CSV）：

```
bom_count=3, missing_on_page=["R999"], extra_on_page=["D4","F2","J6","R150","R164","R80","U11"]
```

与历史口径一致（R999 缺失、D4/F2 多出）。

---

## 缺陷 2：board↔sheet 校验

### 权威字段（RevE 实测确认）

`.eprj3` 目录工程索引是 JSON，绑定链路：

```
页面文件里的 SCH_PAGE doc uuid
  == profile.sheets[<uuid>].uuid
  -> profile.sheets[].schematic_uuid
  -> profile.schematics[<uuid>].board
  -> profile.boards[<uuid>].title
```

- `profile.sheets` 的 key 就是 SCH_PAGE uuid（SCH12 实测 `dafebe542e99dd69`，与 eprj3 一致）；
- RevE 的 `profile.schematics["6ee87a118dc1edaa"].board = ""` → 未绑定；
- 顶层 `boards: []` 是空数组，**权威列表在 `profile.boards`**（7 个目录工程全部如此），
  且 `profile.pcbs["da0e54e034c7f110"].board = a0c9efe7c198ea9c`（PCB 已挂 board）；
- `sch/<原理图名>/` 目录名与该 schematic 的 `name` 一致（17/17 页 `sch_dir_match=true`），用作交叉校验。

### 实现

- `find_project_index(path)`：从页文件/目录向上找最近的 `*.eprj3`（同名优先）。
- `read_project_index()`：读 JSON。
- `project_binding(index, page_uuid, page_title)`：按上表链路解析；页 uuid 对不上时按页标题匹配
  sheet（`+matched_by_title`）；返回 `bound / board_uuid / board_name / schematic_uuid /
  schematic_name / sheet_uuid / binding_reason`，缺失一律空串、`bound=None` 表示无工程上下文。
- `build_manifest` 的 `meta` 增加：`project_id`（工程目录名）、`project_name`、`project_index`、
  `board_name`、`board_uuid`、`bound`、`schematic_uuid`、`schematic_name`、`sheet_uuid`、
  `binding_reason`、`sch_dir`、`sch_dir_match`。
- `rules.py` 新增软规则 `S-PAGE-UNBOUND`（权重 1.0，`check_page_unbound` 默认 **False**）：
  只有 `meta.bound is False` 才报；`bound=None`（没有工程树）不报，避免把「不知道」当「未绑定」。

### RevE 17 页统计（`out/_binding17.json`）

| 指标 | 值 |
| --- | --- |
| 页数 | 17 |
| `bound=False` | **17/17** |
| `bound=None` | 0 |
| `binding_reason` | `schematic_unbound` × 17 |
| `sch_dir_match=true` | 17/17 |
| sheet uuid 唯一数 | 17 |
| 规则默认关闭时命中 | **0** |
| `check_page_unbound=true` 时命中 | **17/17**，每条 -1.0 分 |

命中样例：

```
图页「SCH01_主控MCU」未绑定任何 board（schematic_unbound），游离在工程树之外
  elements=[{kind:page, id:58fb783e3530c577, project:穿针引线主控板-RevE, schematic:6ee87a118dc1edaa}]
```

横向抽查 7 个 `.eprj3` 目录工程：4 个存在已绑定 schematic（如 1/2、1/1、1/2、1/2），
3 个全部未绑定（RevE 1/1、`schopt-tsv774-afe` 2/2、`schopt-tsv774-afe-v2` 4/4）。
**结论：自由图并非个例，RevE 是 17/17 全未绑定，属常态而非异常。**
因此按任务要求把规则**默认关闭**、不强行报警；需要时在 config JSON 里设
`{"check_page_unbound": true}` 开启。定级保持 soft（1.0/页），不改总分公式与封顶。

---

## 缺陷 3：新规则回归用例

新增 27 条，全部通过：

### `tests/test_rules_geometry.py`（12 条）

| 规则 | 命中 | 不命中 | 边界（几何断言） |
| --- | --- | --- | --- |
| `S-WIRE-DANGLING` | 无引脚无标签的线两端悬空，断言 `geometry.point` 精确为 (100,0)/(200,0) | 引脚到引脚连线不报 | 无名线标签偏移 7 单位仍悬空；有名线（`w.net`）7 单位内不报，只剩另一端 |
| `H-CONTENT-OVERFLOW` | 内容 1300×50 vs 声明 1000×800，断言 `content/declared/over=[300,0]` 与 message | 900×600 在图框内不报 | 容差 2%：宽 1020.0 不报、1020.1 报（`tolerance=[20,16]`） |
| `S-NET-ORPHAN` | `N$1` 单引脚无标签，断言 message 含 U1/脚号 | 有同名标签或双引脚不报 | 自定义名 `VIN` 单脚不报；无名单脚报且 message 含「(无名)」 |
| `S-PAGE-UNBOUND` | 显式开启 + `bound=False` 报 soft 且含 `schematic_unbound` | 默认关闭时 `bound=False` 也不报 | 开启时 `bound=None`/`bound=True` 均不报 |

### `tests/test_bom.py`（8 条）

xlsx 内联字符串与表头加分；坐标列（B2 写在 B2……）被判 `coordinates` 且不进位号；
混排「位号/名称」列回退抽词；找不到位号列抛 `BomError`；
CSV 表头多值拆分（`"R2, C3"` → C3/R1/R2）、CSV 无表头自动探测、缺列报错、`reconcile` 语义。

### `tests/test_project_binding.py`（7 条）

向上查找 `.eprj3`（页目录/`sch/`/工程根同一份）；已绑定/未绑定解析；
页 uuid 不匹配时按标题回退；`build_manifest` 写入 `project_id/board_name/bound/sch_dir_match`；
无工程上下文时字段留空且 `bound=None`。

---

## 验收

```
$ python -m unittest discover -s tests -q
Ran 96 tests
OK
```

- 修改前：69 条通过；修改后：96 条通过（**新增 27 条**，0 失败、0 跳过）。
- `python -m schopt.cli bom --page <SCH12> --bom <xlsx>`：输出见上表，位号 160、无坐标噪声。
- board 校验：17/17 页 `bound=False`；规则默认关闭时命中 0，开启时命中 17。
- 未改判据：评分公式 `100-12*hard-Σsoft`、每规则封顶 12、`min_score` 默认值、各规则阈值均未动。

## 未解决点 / 限制

1. **xlsx 共享字符串分支未在真实样本上验证**：RevE 全部内联字符串，`sharedStrings.xml` 分支只有实现、没有真实文件回放。
2. **旧版 `.xls` / `.et` 不支持**：二进制格式，需另存为 `.xlsx`/`.csv`（`read_bom` 已给明确报错）。
3. **BOM 只选一列**：若位号分散在两列（如「位号1」「位号2」）不会并集，可能漏件；当前按「最优列」契约实现。
4. **按集合对账**：重复位号去重，不校验数量列（`数量` 未参与）；多单元器件（U2.1~U2.4）位号重复合法，天然去重。
5. **`uncertain_columns` 是启发式**：如 `核查疑点!A ID`（V1..V15 违规编号）会被列为可疑列但未选中；
   不影响最终位号集合，供人工复核。
6. **board 绑定依赖 `.eprj3`**：`.epro2` 归档/单页文件没有工程树时 `bound=None`，`S-PAGE-UNBOUND` 不报。
7. **`S-PAGE-UNBOUND` 默认关闭**：是否对 RevE 开启（每页 -1.0）由使用方决定；本报告只给统计与样例。
   该规则**未加入 `SUBJECTS` 科目集合**（未改 `verify.py`），开启时只扣总分、不影响分科目。
8. 按要求未同步 `release/` 与 `plugin/engine/` 副本，发布以主控（lead）同步为准。
9. 沙箱残留：`out/_bom_test_*` 9 个**空目录**是早期测试临时目录，沙箱拒绝删除（`PermissionError`），
   非源码改动、无文件内容；测试已改为在已存在目录写唯一文件，不再产生此类目录。
10. **坐标噪声判据只覆盖「值 == 自身单元格地址」**（旧解析把 `r="A1"` 当位号的根因）。
    如果某列把坐标当数据列举（`A1,B1,C1…` 但不落在自身单元格），同时又没有更好的位号列，
    仍可能被选中；真实 RevE 数据没有这种列，暂不引入更复杂的网格形状推断。
