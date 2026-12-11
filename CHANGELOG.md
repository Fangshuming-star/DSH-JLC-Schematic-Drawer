# Changelog

## 0.42.0（风格判据 v1）

- 新增 4 条风格规则（全部来自用户手绘 vs AI 的实测差异）：
  - `S-TRUNK-MISSING`（权重 3）：同页同网 ≥3 脚却没有共用干线、改用 ≥2 个标签；
  - `S-STUB-SHORT`（1）：引脚首段 <8 单位；
  - `S-CAP-HORIZ`（1）：跨电源/地的电容横放；
  - `S-RAIL-SIDE`（1）：电源标签在下半 / GND 标签在上半。
- 全工程实测命中：`S-CAP-HORIZ` 19、`S-RAIL-SIDE` 50、`S-STUB-SHORT` 17。
- 新增 `docs/drawing-spec.md`：完整绘制规则系统（页面组织/骨架/器件/连线/标签/电源/空脚/几何/验收 + AI 反模式 + 作业顺序），
  每条给出要求、参数、机器判据与反例；`docs/rules.md` 重新生成（40 条规则）。

## 0.41.0

- 图纸预览修复：之前只在 `selected.svgPath` 存在时才渲染，但历史条目并不带 `svgPath`，所以切了页也不出图。
  现在只要选中了记录就按 `id` 出图；`/preview.svg` 也支持 `path=` 参数（按路径找最近一次记录）。
- 柱状对比改为**分数柱**：柱高按窗口 min~max 铺满（默认把通过分附近也纳入），绿色表示比上一根高、红色表示低，
  虚线为通过分；悬停显示分数与环比差值。不再是一堆几乎等高的量柱。
- 上方 K 线图内仍保留量柱（核查次数），两张图各司其职。

## 0.40.3

- 修 K 线图空白：`buildSeries` 的 `runs` 分支参数改名成 `x` 后，函数体仍引用 `h.at / h.score`（此时 `h` 是 createElement），
  导致每个数据点的 `value` 是 `undefined` → 蜡烛全 NaN 不绘制，只剩量柱。已把函数体同步改成 `x`。
- `lint-client.mjs` 增加 `x-shadow` 检查：回调参数已改名 `x` 但正文仍引用 `h.` 时直接失败。

## 0.40.2

- 修面板崩溃 `TypeError: h is not a function`：图纸下拉里 `.map((h) => [h.path, h])` 把 createElement 别名 `h` 遮蔽了。
  全仓库回调参数统一改名为 `x`，并把 `filter` 回调也一起改掉。
- 新增静态守卫 `scripts/lint-client.mjs`：扫描 `.map((h` / `forEach((h` 与未声明的 `ui`，命中即失败；
  发版流程改为 `lint-client → node --check → render-test` 三道闸。

## 0.40.1

- 修面板崩溃 `ReferenceError: ui is not defined`：`useState` 初始化器里引用了组件作用域尚未声明的 `ui`；
  改为空初始值 + 在既有的 ui 恢复 effect 里读 `state.ui.projectRoot`。

## 0.40.0（图纸与项目切换）

- 预览卡片头部新增两个下拉：**项目**（从历史路径按 `/sch/` 前缀推导，可切「全部项目」）与**图纸**（该项目下所有审核过的页，选中最新的那次记录）。
- 选择项目后：K 线趋势、量柱、专项查看、问题列表全部**只统计该项目**的数据（`ui.projectRoot` 持久化）。
- 选择图纸后：Hero 分数、问题与建议、SVG 预览同步切到该页那次审核记录，并写回输入框路径。
- 「全部项目」保持原行为（跨项目混合统计）。

## 0.39.0（图表改成股票风格）

- 分数趋势改为 **K 线图**（同花顺式）：多次核查合成一根蜡烛，开=组内首分、收=组内末分、高/低=组内极值；
  **红涨绿跌**、上下影线、十字光标、悬停显示「开收高低 + 次数」。
- 叠加 **MA5 / MA10** 均线（黄 / 紫），通过分仍是绿色虚线。
- 图下加**量柱**（每根蜡烛对应的核查次数），颜色跟随涨跌。
- 分组粒度可切：自动 / 1 / 3 / 5 / 10 次一根；整图仍可横向拖动 + 滚动。
- 兼容旧调用：`ColumnChart` 变为量柱图，`LineChart` 名称保留并指向 K 线实现。

## 0.38.0（面板图表重做）

- 趋势图与柱状图改为**可横向滚动/拖动**的画布（`ScrollBox`：溢出滚动 + 鼠标拖拽平移 + grab 光标）。
- 点太多时**按桶取最大值抽稀**（折线 ≤160 点、柱状 ≤200 柱），并给出「已抽稀到 N 个」提示，
  不再把上千个点硬挤在 360px 里。
- 折线图随点数自适应宽度（密集时每点 4px、稀疏时 7px），点半径按密度降级（6px→2.0、2.5px→1.2、更密不画点），
  通过线改为绿色虚线，噪声明显下降。
- 柱状图固定柱宽 12px、整块可拖动，柱子不再被 flex 挤爆容器；“空档”仍是虚线柱。

## 0.37.1

- 新增 `docs/rules.md`：**36 条规则 × 6 科目**完整对照表（自动从代码生成，含权重、级别、所属科目），
  并在 README 首页给出入口。补上最后一块文档缺口。
- 明确关键硬规则清单（沿引脚排穿过 / 标签压体 / 标签互压 / 器件重叠 / 穿体 / 导线重合 / 斜线 / 越框 / 越页）。

## 0.37.0

- **规划器修掉沿引脚排穿行**：新增 `_avoid_pin_rows` 后处理——触发 `H-WIRE-PIN-ROW` 的线段改成
  「先垂直让位 offset=10 → 平行走 → 回来」的三段折线，只动该段、不动端点，撞器件或两侧都不行则保持原样让判据暴露。
  规划器测试里 `H-WIRE-PIN-ROW` 已从已知缺口集合中移除。
- 规划器 notes 会记录「沿引脚排穿行的线段已折线让位 N 段」，便于核对是否真的生效。
- 测试 110 条仍全过。

## 0.36.0

- 新增基元 `draw dangling --page P [--out plan.json]`：只按整条线的**首尾端点**判悬空，
  两端都悬空且无网名 → 直接产出 `delete_wire` 计划（可配合 `draw emit` 的 `wire.remove` 落图）。
  实测 SCH12 列出 12 条悬空导线。
- 修 `S-PART-LABEL-ONLY` 假阴性：改用几何判「有没有真导线」（`pin.connected` 在挂标签时也为真），
  不再依赖模型标志。
- 测试 105 → **110 条**（新增 `tests/test_dangling_plan.py` 5 条）。
- 已知缺口仍保留：legacy 规划器会产生 `H-WIRE-PIN-ROW`（已在 test_planner 登记）。

## 0.35.0（判据加严，旧分全部作废）

- **科目覆盖补齐**：6 个科目现在覆盖**全部规则**（新增 `tests/test_hard_overlaps.py::SubjectCoverageTest`
  断言「每条规则恰好属于一个科目」，规则漏挂会直接测试失败）。
- **所有重叠改为硬性**：`H-LABEL-COMP` / `H-LABEL-LABEL` 不再按占比降级、也不再豁免导线网名文本。
- **新增 `H-WIRE-PIN-ROW`（硬）**：一段导线同时压过 ≥3 个引脚即判「沿引脚排穿过」——
  正是 ESP12S / 排针那类问题。实测 RevE 17 页命中 **27 处**。
- **新增 `S-PART-LABEL-ONLY`（软，权重 2.0）**：两端器件两脚全靠标签、一根导线都没有。
- 测试 100 → **105 条**。
- 已知缺口：legacy 规划器仍会产生 `H-WIRE-PIN-ROW`（已登记在 test_planner 的已知缺口集合）。

## 0.34.0

- **找到并接上删除导线的真接口**：`eda.sch_SourcePrimitiveWire.remove({identity, primitiveId})`（`doc api --class-name` 查出方法表：`add` / `remove` / `removePinWires`；之前试的 `delete` 不存在）。
  `draw emit` 现会为 `delete_wire` 类型的 op 生成 `wire.remove` 调用 —— `draw dedup` 的计划从此可以落图。
- **emit 产物自定位**：生成脚本开头用 `eda.dmt_Project.getCurrentProjectInfo()` 按名字解析
  `projectId / schematicUuid / pageUuid`，不再依赖外部传死的工程 uuid（实测同一备份工程重开时 uuid 会变，硬编码会 `PROJECT_NOT_FOUND`）。
- 文档补充该接口契约与「写后需 waitForPersistReady，随后约 1 秒才可读到新数据」。

## 0.33.0

- `draw relayout` 增强：新增 `connect_plan`（位移后每个网络的引脚新坐标表，供重建连线）与 `predicted`
  （`H-CONTENT-OVERFLOW` / `S-MODULE-SPARSE` 是否消解 + 岛密度；明确声明连线/标签类罚分须重建后重算）。
- `tools/watchdog.py` 对齐新判据：读 `gate.lock` 指纹只统计当前判据下的记录，并输出 claims 占用。
- `saveState` 加文件锁（`state.json.lock`，5 秒陈旧锁自动清理），避免多 agent 同时 claim 互相覆盖。

## 0.32.0

- 新增基元 `draw relayout --page P [--page-size A4] [--gap 20] [--cols 0] [--out plan.json]`：
  按共享网做并查集聚类，把器件压进声明图框；输出每个器件的位移与目标包围盒，并给出
  `before_size / after_size / fits / clusters`。用来治 `H-CONTENT-OVERFLOW` 与 `S-MODULE-SPARSE`，
  不改判据、不写图（落位移后用 draw apply/emit 走已验证通道）。
- 实测：SCH10 1382x325 → 634x748（A4 可放入）；SCH06 1387x140 → 615x620。
- 测试 96 → **100 条**（新增 tests/test_relayout.py 4 条，含网聚类相邻性与位移断言）。

## 0.31.0

- **修 `draw emit` 两个阻断级错误**（eda-writer 实跑取证）：
  ① 坐标字段应为 `line` 不是 `points`，且必须是扁平 `[x1,y1,…]`（点对数组会被静默当零长线跳过）；
  ② 命名空间应为 `eda.sch_*` 不是 `lceda.sch_*`（CLI 沙箱里根本没有 `lceda`）。
- 重新生成 SCH10 落图 JS：`emit-check` → hardCount 0（PASS_WITH_WARNINGS，唯一 soft 是静态检查看不到 `.flat()`）。
- 新增 `integration/rev-e-writer/` 扩展实现（`external.reveWriter.apply`）与离线探针（selftest 24/24、emit-check、verify-write、query-api）。
- 新增 `docs/EDA-WRITE-PATH.md`：注册机制、4 个写接口精确契约、失败模式、`--fn` 只认 `run`、沙箱 `with(sandbox)` 屏蔽 globalThis 等结论。

## 0.30.0

- **防自停机械门**：新工具 `jlc_schematic_next`（done/mustContinue/reason/nextPage/blocked）、`jlc_schematic_board`（全页看板）；
  判据被改 → 停手报告；有未达标/无当前判据记录 → `mustContinue=true` 且明确「不得结束回合」。
- **多代理并行**：新工具 `jlc_schematic_claim` / `jlc_schematic_release`（30 分钟 TTL、路径归一、不能替别人释放）；
  verify 增加 `owner`，占用不一致只警告不阻塞读。面板 Hero 增「并行占用」与判据版本。
- **修一个会变成「永不收工」的 bug**：`progressOf` 曾把任何旧判据记录算 stale，重锁后 done 永远 false；改为只有「没有当前判据记录」才算 stale。
- **BOM**：新增 xlsx/csv 双读、位号列自动探测、坐标噪声过滤（真实表定位到 B 列、160 个位号、噪声 0）。
- **board↔sheet**：摸清权威链路并补 manifest 绑定字段；新增 `S-PAGE-UNBOUND`（自由图是常态，**默认关闭**）。
- 测试 69 → **96 条**（三新规则各命中/不命中/边界）。
- 文档：`docs/PARALLEL-DRAWING.md`、`docs/ENGINE-FIX-REPORT.md`、`docs/ORCH-FIX-REPORT.md`；AGENTS 与两套提示词写死 next/claim 流程。

## 0.29.0

- 新增硬规则 `H-CONTENT-OVERFLOW`：`page_conflict` 时 H-OFF-PAGE 被跳过，这里按声明图框（A4/A3/A2/A5）单独判越界。实测 SCH03 内容 1633×841 超出 A4 → FAIL（此前假 hard=0）。
- 新增 `S-NET-ORPHAN`：只有一个引脚且无标签的孤网（断线留下的 N$），实测 SCH03 命中 2 处。
- `draw emit` 连接线不再带网名（`wire_named` 默认 false）——带网名会在 EDA 生成可见 NET 标签，导致"删标签反而增标签"（fixer1 实测的 −10.3 负收益根因）。
- `draw relabel` 增加同线守卫：锚点与目标已在同一条同网导线上时跳过，不再产出重复走线。

## 0.28.0

- 待办去重键改为「路径+规则+归一化消息」（不再含易变元素 id）；新增历史压缩：每页只保留最近 20 条、总量仍封顶 500。
- `S-WIRE-DANGLING` 容差收紧：无名导线的标签必须 ≤0.6 单位，只有命名短桩才放宽到 8；RevE SCH12 重新报出 8 处真实悬空。
- `schopt apply`（adapter.py）标注为遗留命令：正式落图走 `draw emit`。

## 0.27.0

- `draw dedup --page P`：同网共线重复导线，整条被另一条覆盖的计划删除（实测 SCH01 出 1 条）。
- `schopt nc --page P`：列出未连接引脚并给 ncPins 候选（名字含 NC 的优先），只给建议不写配置。

## 0.26.1

- 修正 `S-WIRE-DANGLING` 误报：网标文本锚点相对导线有 5–7 单位偏移（实测 6.0/6.5），容差提到 8；
  同时跳过带网名的导线（命名短桩，端点本就不接器件）。RevE 17 页实测：误报 79 → 0。

## 0.26.0

- 新增 `S-WIRE-DANGLING`（软，权重 2.0）：导线端点既不接引脚、不接其它导线、也没有标签锚点 → 悬空导线。
  实测 RevE：SCH12 命中 14 处（用户截图那条只接一端的线），SCH04 0 处。
- 判据规则数 26 → 27。

## 0.25.0

- README 增补绘图基元与 BOM 对账说明；记录 invoke 代码片段取不到 sch_* 写接口的实测结论。
- 阶段收尾：E 基元 / 判据锁 / 分科 / 待办 / 面板 / 看门狗 / BOM 对账 全部就绪。

## 0.24.1

- 修复面板崩溃（`h is not a function`）：判据历史的 map 回调参数名与 createElement 别名 `h` 冲突，已改名。
- 错误边界生效：崩溃时显示错误栈而不是空白（本次即由它定位）。

## 0.24.0

- 面板加错误边界：渲染异常时显示错误栈与“重试”，不再整块空白。
- 判据历史渲染加防御：过滤缺 hash 的脏数据，避免旧 state 结构导致崩溃。
- 渲染冒烟脚本补 React.Component 替身。

## 0.23.0

- `draw bus` 改为双轴聚类：同时尝试按 y（横排）和按 x（竖排）分组，取能合并更多的那一轴；仍受 share_radius 限制。
- 新增 `schopt bom --page P --bom x.csv`：BOM 位号与页面器件对账，输出 missing_on_page / extra_on_page（防删件凑分）。
- 说明：SCH12 的 MOTOR_NFAULT 三个标签相距 300+，按规则不再生成母线（预期）。

## 0.22.0

- 面板：判据历史改为列表（hash / 时间 / 阈值 / 当前标记），不再挤成一行。
- 新增 `tools/watchdog.bat` 与 `docs/watchdog-schedule.md`：Windows 任务计划注册命令、退出码含义、停止方式。
- `draw merge` 已有 overlaps 预测；`draw bus` 支持横/纵母线（多行分段仍未做，按 80 单位半径跳过远端）。

## 0.21.0

- `draw merge` 增加摆放后包围盒重叠预测（`overlaps`），不再只报溢出。
- `draw bus` 按网络整体朝向（横/纵）选母线；超过 share_radius 的支线跳过并说明原因（距远就该留标签）。
- 说明：按新规则，标签间距 >80 的网络不再输出母线计划，这是预期行为。

## 0.20.0

- E 收尾：`draw emit --ops plan.json --project <uuid> --schematic <名> --page-name <名> --out apply.js`
  把计划编译成嘉立创 EDA CLI 可执行 JS（wire.add / removeNetLabel / addNetLabel + waitForPersistReady）。
- 落图链路打通：基元 → 计划 → 离线预演 → emit JS → EDA invoke → verify 复验。
- emit 生成的脚本会统计 wires/labelsAdded/labelsRemoved/errors，失败逐条回传。

## 0.19.0

- E 收口：`draw apply --page P --ops plan.json` 离线预演 —— 把 wires/label 删除应用到 manifest 副本，重算网表后给出改前/改后分数与 delta，无需写 EDA。
- 实测 SCH12：relabel 计划预演 49.9 → 58.7（+8.8，16 线/删 16 标）。
- 修复 relabel 计划删除键（delete_label 单数）未被预演识别的问题。

## 0.18.0

- E4：`draw merge --page-size 1170x825 --pages A.esch2,B.esch2 --gap 20 --cols 2` 生成合页平移计划（含溢出提示）。
- 文档：rules-coverage 增补“同页多 datasheet”与“标签该共用才共用”，并登记 E 只出计划、merge 不检交叉两个缺口。

## 0.17.0

- 标签罚分改为「只罚可共用却没共用」：同网锚点曼哈顿距离 ≤ share_radius(80) 才算可合并；远距离标签不罚。
- 电源/地网络罚分折扣 power_excess_factor=0.5：鼓励共用，但不强制压到 1 个。
- E3：`draw bus --page P [--radius 80]` 生成母线合并计划（母线 + 支线 + 需删标签 + 保留标签），自动避开穿体/重合。

## 0.16.0

- E2：`schopt draw relabel --page P [--keep 1] [--out ops.json]` 已实现：
  找出每网多余标签，规划“删标签 + 正交实线接到同网引脚/导线”的操作；自动避开穿体与共线重合。
- 标签锚点支持“挂在导线上”的常见情形；锚点既不落在导线也不落在引脚上的，明确跳过并给原因。
- 只输出计划（dry-run），不写 EDA；改完必须 verify。

## 0.15.0

- 同页多 datasheet：网络的模块跨度 ≥2 时视为跨 datasheet，必须保留 1 个标签（不再按本地网清零）。
- 新增 `S-MODULE-GAP`：同页多个功能岛之间留白 < 10 单位即提示（合页时防重叠）。
- E：`schopt draw stub --page P --pins U1.1,U2.3` 已实现（输出 wire+label 计划，默认 dry-run）；bus/relabel 仍为未实现骨架。
- `_draw_stub` 用引脚朝外方向计算短桩端点，改完立即 verify。

## 0.14.0

- 跨页网络自动识别：扫描同目录其它页的 NET 标签，出现在 ≥2 页的网络自动按“允许 1 个标签”计，无需手填白名单（global_nets 仍可强制指定）。
- A：判据版本（`judgeVersion`）与最近 5 次锁定历史，面板显示；verify 返回 judgeVersion。
- C：`tools/teamplan.py`（按目录切分多 Agent 任务）+ `tools/schlock.sh`（写锁）。
- E：`schopt draw` 骨架（stub/bus/relabel），未实现时明确返回 not_implemented，避免误用。

## 0.13.2

- `complete` 增加 stale=0 条件：存在旧判据记录时不算完成。

## 0.13.1

- 修正 continueText：判据被改动时优先提示 gate.ok=false，不再误报“分数未达标”。

## 0.13.0

- D：跨页信号网白名单 `global_nets`（通配符），命中允许保留 1 个标签；面板可填。
- B：verify 返回 `complete`（全部页在当前判据下通过）与 `summary` 一行摘要；完成只认 complete + gate.done。
- F：`schopt verify --json` 输出单行结构化 JSON（verdict/score/hard/soft/subjects_pass/by_rule/top）。
- A/C/E 铺垫：AGENTS 与提示词加入判据冻结、强制分片、完成信号；`docs/roadmap-ace.md` 记录实施细节。

## 0.12.0

- 新增反绕过规则：`S-LABEL-ONLY-PIN`（引脚只挂标签没导线）、`S-LABEL-ONLY-PAGE`（整页导线过少）、`S-WHITESPACE`（器件间距过小）。
- 科目归并：标签科目纳入 label-only-pin，布局科目纳入留白/整页导线。
- 新增 `docs/rules-coverage.md`：逐条绘制要求 → 审核规则对照表，并如实登记三个缺口。

## 0.11.1

- 标签最少数量判据修正：电源/地 + 本页 ≥3 脚干线保留 1 个，其余本地网络目标 0 个；补充 VM/VSYS/AVDD 等电源网名。

## 0.11.0

- 标签规则改为「可减量」：不再设固定上限，按「还能减几个」计罚；本地网络目标 0 个，电源/跨页目标 1 个。
- 规则名 `S-NET-LABEL-LIMIT` → `S-NET-LABEL-EXCESS`（附最少数量与减标签建议）。
- 面板移除「标签上限」输入；提示词改为“标签越少越好，直到不能再减”。

## 0.10.7

- 原理图待办支持折叠：默认只显示前 5 条，汇总条显示总数与分类计数（硬违规/标签/走线/布局/连通），底部可展开。
- 顺带修复 0.10.4 白屏同源问题：客户端改动后必须先做渲染冒烟再发布。

## 0.10.6

- 历史条目持久化 gateHash，修复「重测后 progress 仍为 0」的问题。

## 0.10.5

- 页达标只统计「当前判据指纹」下产生的记录；旧判据记录标记为「需重测」，不再混入达标数。

## 0.10.4

- 修复面板白屏：预览缩放 effect 的依赖在 `selected` 声明前求值，触发 TDZ 报错；改为依赖 `state.last.id`。

## 0.10.3

- 重写 README：前置条件、三种安装方式、首次配置、规则与权重、判据锁边界、预检命令、目录说明、CLI 用法。
- 提示词改为通用版 + 多页工程专项版（占位符，不含任何个人路径）。
- 清理仓库内的个人路径与账号引用。

## 0.10.2

- 标签倒置检查默认关闭：EDA 渲染会自动保持文字方向，按 rotation 判定会误判；保留开关供调试。

## 0.10.1

- 把 0.10.0 的引擎规则真正打进包里（此前只改了工作区 schopt，包内仍是旧引擎）。

## 0.10.0

- 新增硬规则：`H-DIAGONAL`（斜线零容忍）、`H-WIRE-OVERLAP`（不同网共线重合=硬）。
- 新增软规则：`S-WIRE-DUP`（同网重复走线）、`S-LABEL-ROT`（倒置文字）、`S-NET-LABEL-LIMIT`（同网标签超限）。
- `H-WIRE-BODY` 去掉“自身引脚豁免”：导线穿过自己引脚所属器件也判硬。
- 分科目打分：连通/正交布线/穿体压叠/标签规范/走线质量/布局密度，任一科目不过则该页判 fail。
- 面板新增「分科目」卡与「规则与权重」折叠面板（阈值/上限/容差/权重可改，可恢复默认）。
- 预览滚轮改为只缩放（原生监听、阻止面板滚动）。

## 0.9.2

- 未达标提醒：verify 返回 mustContinue/continueText 与整体 reminder（剩余页名单）；面板顶部红色横幅常驻，复述“未达标 N 页，不得收工”。
- 说明：插件只能“提醒 + 判据锁”，无法强制模型开启下一轮；真正续跑靠 goal/定时任务/团队调度。

## 0.9.1

- 判据锁升级为文件硬锁：锁定后 gate.lock 置只读（0444），普通写被系统拒绝；重锁/解锁先清只读位。
- 安装包纳入 tools/（watchdog.py）、prompts/（两套提示词）、scripts/（冒烟），他人部署后功能一致。
- 提示词重写：以 gate/progress 为完成判据，明确禁止改判据、禁止提前收工。

## 0.9.0

- 判据锁：锁定引擎文件/阈值/NC 配置的指纹；被改动后分数不予认可（gate.ok=false），面板可锁定/解除。
- 进度与完成标记：面板显示 X/Y 页达标；全部达标写 gate.done，看门狗据此停止调度。
- 新增 tools/watchdog.py：输出未达标页与继续提示词，退出码 0/1 供外部调度判断。
- 提示词补充判据锁、看门狗与多 AI 写入串行（文件锁）约定。

## 0.8.0

- 待办三档：关闭 / 只收硬违规 / 全部自动；按页重建（同页同规则同元素去重）、不设条数上限；排序：当前页优先 → 硬违规优先 → 新→旧。
- 面板视图状态持久化（统计口径、窗口、聚焦页、预览缩放与平移），刷新后保持；默认按次数/全部。
- 柱状图悬停显示分数与页名，点击进入该页专项视图（曲线+统计）；按页汇总行可点击。
- 图纸预览支持滚轮缩放、拖动平移、复位，并记住上次位置。
- 提示词改为严格版：未达标不得停，只有外部阻塞才停。

## 0.7.4

- 修复工具注册失败：`output.schema.type` 原写 `json`（非法 JSON Schema 类型），改为 `object`。这是市场安装后工具不可用的直接原因。
- 同版本推荐只保留一个安装源（profile 安装 或 市场热挂），双源会因 `Fetch route already registered` 让插件加载失败。

## 0.7.3

- 修复市场安装后工具消失：不再 `import('@deepseek-ai/dsh-tools')`（打包环境解析不到），改为手写完整 JSON Schema 注册工具。

## 0.7.2

- 引擎测试改用可写临时目录并带兜底跳过，装到只读 node_modules 里也能跑（或明确 skip）。
- 去掉多余的 README.engine.md。

## 0.7.1

- 开发目录与发布包对齐：plugin/engine 也带上 tests、docs、testdata、examples，避免链接安装与市场安装内容不一致。

## 0.7.0

- 图表重做：日历模式一次画满整个区间（日/周/月/年），空档补 0 并以虚线柱表示；折线遇空档断开。
- 新增「按次数」模式：最近 5/10/15/30/全部次；折线与柱状同时切换；日历模式可前后翻页。
- 包内补全引擎源码：tests、testdata 样本、docs（规则表/schema/方案说明）、examples；安装后可直接 `python -m unittest` 自检。
- 工作区整理：过程产物移入 archive/，发版笔记整理为 docs/发布方法.md。

## 0.6.0

- 「待办」全面改称「原理图待办」，避免与 DSH 任务混淆；新增总开关，默认关闭。
- 条形图改为竖直柱状，并支持按页 / 按周 / 按月 / 按年切换口径。
- 历史保留上限 50 → 500，项目记录不再快速滚动丢失。
- 新增 NC 引脚：设置里填 `J1.3,J1.4,J*.3` 之类，命中即视为有意悬空，不计未连接（分数同步）。
- 面板最下方新增中英文切换；英文覆盖界面主文案，引擎给出的问题消息仍为中文。

## 0.5.0

- 新增工具 jlc_schematic_todos：AI 可在同一轮里取待办、勾销已修项，形成 verify→fix→verify 自闭环。
- 输入框下方新增「待办 N」开关：点开逐条列出待办，再点收起。
- 侧栏红点与输入框角标统一按未完成待办数。

## 0.4.1

- 侧栏红点改为按「未完成待办」判断，与待办列表一致。

## 0.4.0

- 统计加入条形图：按页最佳分横向条形，绿=达标。
- 新增持久化「待办」：硬违规自动入列（同一页同一问题不重复），可勾选完成、删除、清除已完成。
- 问题分组的“转待办”改为直接写入待办列表，不再只复制到剪贴板。

## 0.3.0

- 新增分数趋势迷你折线、按页汇总（最佳/最近）、阈值档位（草稿 85 / 送审 92 / 投板 95）。
- 侧栏图标带红点：存在未修硬违规时提示。
- 问题分组支持“转待办”：一键复制可发给 AI 的修改指令。
- 项目记录支持导出 CSV / Markdown。

## 0.2.0

- 面板重做为图形化分区块：Hero 分数/通过分、本轮结果、审核设置、审核对象、问题与建议、图纸预览、项目记录。
- 通过分移到 Hero 区，大号输入 + 刻度条。
- 每块都有一句话说明；每条规则带中文解释。
- 新增项目记录：最近 50 次审核（时间/文件/分数/判定），可点选回看对应预览与报告。
- 每次审核单独保存 runs/<id>.svg 与 .json，历史预览可回放。

## 0.1.1

- 面板改到左侧栏（与 PCB Forge 同款入口），不再占用对话输入框下方。
- 默认通过分由 85 提到 95。

## 0.1.0

- 首个可用版本：内置 schopt 引擎、`jlc_schematic_verify` 工具、composer 面板（分数/阈值/两个开关/SVG 预览）。
