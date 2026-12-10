# 项目交接说明：嘉立创原理图 AI 绘图验收插件（schopt）

> 交接对象：下一个接手本项目的 AI / 开发者
> 生成时间：2026-12-10 · 版本 **0.25.0** · 远端 `31336c3`
> 仓库：`https://github.com/Fangshuming-star/DSH-JLC-Schematic-Drawer`

---

## 1. 这个项目是做什么的

给 **DeepSeek Harness（DSH）** 用的插件，解决的问题是：**AI 画的嘉立创EDA专业版原理图，"看起来画完了"但实际一堆问题，没人能机器判定。**

插件提供三层能力：

1. **审核引擎 `schopt`**（纯 Python、零依赖）：读 `.esch2`/`.eprj3`/`.eprj2`/`.epru`，按 26 条规则输出分数、硬/软违规、逐条建议、六个分科目结果；
2. **DSH 插件**：Agent 工具 `jlc_schematic_verify` / `jlc_schematic_todos` + 侧栏面板（分数、趋势、待办、预览、判据锁）；
3. **绘图基元 `schopt draw`**：把"删标签补线、母线合并、多页合页、补短桩"变成可复算的计划，而不是让 AI 每次手写脚本。

---

## 2. 目录结构

```
原理图绘制反复核查器/
├── schopt/                 引擎源码（工作副本，事实上的开发源）
├── tests/                  引擎单测（69 条）
├── examples/ testdata/     样例与样本工程
├── plugin/                 插件开发副本（index.js / client.js / AGENTS.md）
├── release/DSH-JLC-Schematic-Drawer/   ★唯一发布源（git 仓库）
│   ├── index.js             Host 半：工具、路由、判据锁、状态
│   ├── client.js            Client 半：侧栏面板 + 输入框待办 Dock
│   ├── engine/              打进包的引擎副本（发布前必须与 schopt/ 同步！）
│   ├── prompts/             两套 AI 提示词
│   ├── tools/               watchdog.py、watchdog.bat、teamplan.py、schlock.sh
│   ├── scripts/             smoke.mjs、lock-test.mjs、render-test.mjs
│   └── docs/                rules-coverage.md、roadmap-ace.md、watchdog-schedule.md
├── prompts/                 提示词工作副本
├── tools/ docs/             工具与文档工作副本
├── out/                    运行产物（runs、revE 报告、probe 探针脚本）
└── archive/                历史归档
```

> **重要**：`release/` 是唯一发布源。改引擎必须 `schopt/ → release/engine/schopt/` 同步，否则包里还是旧引擎（0.10.0 就踩过这个坑，打了包但引擎没更新）。

---

## 3. 当前版本与安装状态

| 项 | 值 |
| --- | --- |
| 插件版本 | **0.25.0** |
| 安装位置 | `~/.dsh/profiles/desktop/node_modules/dsh-jlc-schematic-drawer` |
| 状态文件 | `~/.dsh/jlc-schematic-drawer/state.json`（阈值、历史、待办、规则覆盖、判据历史） |
| 判据锁 | `gate.lock`（0444，hash = 引擎 4 文件 + 阈值 + NC 配置） |
| 远端 | `31336c3`（main） |
| 单测 | 69 条全过 |

安装/更新：

```bash
cd release/DSH-JLC-Schematic-Drawer
npm pack --cache ../../out/npm-cache          # 产出 dsh-jlc-schematic-drawer-<ver>.tgz
# 用 plugin_manager install_bundle 安装该 tgz，然后重启 DSH
```

---

## 4. 判据（这是项目的核心）

### 4.1 通过条件

```
verdict = pass  ⇔  hard == 0 且 score >= min_score 且 subjects 全过
```

插件侧另有完成信号：`complete = 当前判据下测过的页全部通过 且 remaining 为空 且 stale == 0`，全部达标才写 `gate.done`。

### 4.2 六科目（subjects）

`连通 / 正交布线 / 穿体压叠 / 标签规范 / 走线质量 / 布局密度`，任一科 `pass=false` 则整页 FAIL。

### 4.3 规则一览（26 条）

| 类型 | 规则 |
| --- | --- |
| 硬 | `H-OFF-PAGE` 越页、`H-COMP-OVERLAP` 器件重叠、`H-WIRE-BODY` 导线穿体（**不再豁免自身引脚**）、`H-DIAGONAL` 斜线、`H-WIRE-OVERLAP` 不同网共线重合 |
| 软·标签 | `S-LABEL-COMP`、`S-LABEL-LABEL`、`S-LABEL-HEAVY`、`S-LABEL-REDUNDANT`、`S-LABEL-WIRE`、`S-NET-LABEL-EXCESS`（只罚 80 单位内可共用却没共用）、`S-LABEL-ONLY-PIN`、`S-LABEL-ROT`（默认关） |
| 软·走线 | `S-WIRE-DUP`、`S-CROSS`、`S-PARALLEL`、`S-WIRE-CORRIDOR`、`S-BENDS`、`S-GRID` |
| 软·布局 | `S-COMP-TIGHT`、`S-WHITESPACE`、`S-MODULE-GAP`、`S-MODULE-SPARSE`、`S-MISALIGNED`、`S-PLACEMENT-GAIN`、`S-LABEL-ONLY-PAGE` |
| 软·电气 | `S-PIN-FLOAT`（NC 脚按 `ncPins` 豁免） |

完整「要求 → 规则」对照见 `release/DSH-JLC-Schematic-Drawer/docs/rules-coverage.md`，含 3 个已登记缺口。

### 4.4 判据锁（防"改规则过关"）

- 锁定 = 引擎 4 个文件 + 阈值 + NC 的 SHA256，存 `gate.lock` 并置 0444；
- 任一被改 → `gate.ok=false`，本次 `passed` 强制 false，`continueText` 提示"判据被改动，停手报告"；
- 重锁只能由人在面板点按钮；面板显示最近 5 次锁定历史（hash/时间/阈值）。

---

## 5. 绘图基元（`schopt draw`）

全部**只出计划**，不写 EDA；落图后必须 verify。

| 命令 | 作用 | 状态 |
| --- | --- | --- |
| `draw stub --page P --pins U1.1,U2.3 [--length 20]` | 按引脚朝外方向补短桩 + 标签 | ✅ 已验证输出 |
| `draw relabel --page P [--keep 1] [--out plan.json]` | 删冗余标签 + 正交实线接回同网（**先验锚点**，不在同网导线/引脚则跳过） | ✅ 实测 SCH12 生成 16 条 ops |
| `draw bus --page P [--radius 80]` | 母线合并，双轴聚类 | ✅ 但同网标签相距 >80 时输出 0 条（**预期**） |
| `draw merge --pages A,B --page-size 1170x825 [--gap 20] [--cols 2]` | 多页合页平移计划 + 溢出/重叠预测 | ✅ |
| `draw apply --page P --ops plan.json` | **离线预演**：把 ops 应用到 manifest 副本、重算网表，给改前/改后分数与 delta | ✅ 实测 SCH12 relabel 49.9→58.7 |
| `draw emit --ops plan.json --project <uuid> --schematic <名> --page-name <名> --out apply.js` | 生成 EDA 落图 JS | ⚠️ 生成 OK，**未实跑成功**（见 §7） |

另：`schopt bom --page P --bom x.csv` 做位号对账（缺件/多件）。

---

## 6. 已知问题与限制（接手第一件事就看这里）

| # | 问题 | 现状 | 下一步 |
| --- | --- | --- | --- |
| 1 | **`draw emit` 无法实跑** | 实测 `lceda-pro invoke --code-file` 的代码片段上下文里 **没有** `lceda/eda/sch_*` 全局（`cliKeys` 只有 sessionId/renderId/invocationId）；`sch_*` 写接口只在**已注册扩展函数**（`--ext-uuid` + `--fn`）里注入 | 写一个最小 EDA 扩展，把 ops 传进去调用 `sch_SourcePrimitiveWire.add` / `removeNetLabel` / `addNetLabel` / `waitForPersistReady` |
| 2 | BOM 对账数据源脏 | xlsx 里位号与单元格坐标（`A1/B1`）混在一起，`schopt bom` 会误报 | 按"位号列"精确解析；表头名待用户确认 |
| 3 | `board↔sheet` 校验 | 未实现（manifest 无工程树） | 需 EDA 扩展或读 `.eprj3` 结构 |
| 4 | 判据被自行重锁 | 只能检测（`gate.ok=false`），不能阻止 | 要 OS 级 ACL 才是硬防护（需用户授权） |
| 5 | 自动续跑 | 插件能力边界（不能注入对话/开轮次） | 用 goal / 定时任务 / AgentTeams |
| 6 | 文字倒置/镜像 | EDA 会归一化方向，按 rotation 判会误杀；`S-LABEL-ROT` 默认关 | 需按渲染几何反推 |
| 7 | `draw merge` 只算包围盒 | 交叉/标签重叠须落图后 verify | 可用 `draw apply` 预演辅助 |
| 8 | `draw bus` 多行分段 | 单条母线/整网；远端支线跳过 | 复杂页需人工复核 |

---

## 7. 关键实测结论（省得重踩）

1. **`invoke` 的 `--code/--code-file` 是 async 函数体**，用 `return` 回传值，参数走 `__CLI__.args`；用 `console.log` 取不到输出。
2. **代码片段里没有 `lceda` 全局**，写接口要靠扩展函数注入。
3. **嘉立创网标（NET）挂在导线上**（ATTR `key=NET`，有 parentId），不是挂在引脚上；删标前必须确认锚点在同网导线或引脚，否则断网。
4. **EDA 会自动保持标签文字方向**，用 rotation 判倒置会误伤。
5. **`完整压到 1 个标签` 是错的**：规则只罚 80 单位内「可共用却没共用」，远距离标签应保留。
6. **同页多 datasheet 合页**：网络跨 ≥2 个功能岛（`net.modules`）时允许保留 1 个标签；模块间距 <10 由 `S-MODULE-GAP` 报出。
7. 面板白屏两个已修根因：① effect 依赖数组引用了后面才声明的变量（TDZ）；② map 回调参数名遮蔽了 `h`（createElement 别名）。**改 client.js 必须跑 `scripts/render-test.mjs`**。

---

## 8. 开发与发版流程

```bash
# 1. 改引擎（schopt/、tests/），跑单测
python -m unittest discover -s tests -q          # 期望 OK（69 tests）

# 2. 同步到发布源（关键步骤！）
cp -r schopt/. release/DSH-JLC-Schematic-Drawer/engine/schopt/
cp -r tests/.  release/DSH-JLC-Schematic-Drawer/engine/tests/
cp plugin/index.js plugin/client.js release/DSH-JLC-Schematic-Drawer/

# 3. 预检
cd release/DSH-JLC-Schematic-Drawer
node --check index.js && node --check client.js
CLIENT_JS=client.js node scripts/render-test.mjs   # 两个组件 render ok
python -m unittest discover -s engine/tests -q

# 4. 打包 → 安装 → 重锁判据 → 推送
npm pack --cache ../../out/npm-cache
# plugin_manager install_bundle <tgz>
# 面板「按当前判据重新锁定」
git add -A && git commit -m "..." && git push origin main
```

部署自检（他人安装后）：

```bash
PKG_DIR=<安装目录> PAGE=<某页.esch2> node scripts/smoke.mjs      # 2 工具 / 12 路由 / verify.ok
PKG_DIR=<安装目录> PAGE=<某页.esch2> node scripts/lock-test.mjs  # mode 444 / 写入被拒 / gate.ok
python tools/watchdog.py --match <工程名>                        # 退出码 0=全达标
```

---

## 9. 交接时的实际状态（2026-12-10，交接整理后）

- 插件 **0.25.0** 已安装；判据已锁定（引擎 hash 随 0.25.0 生效）；
- 交付仓：`HANDOFF.md`、`docs/HANDOFF-INDEX.md` 已入库；仓内只保留 0.23.0 / 0.24.1 / 0.25.0 三个构建产物，其余在 `archive/tgz-history/`；
- 运行产物已归置：探针与备份工程 → `archive/probe/`，历史报告 → `archive/evidence/`，`out/` 只留 `npm-cache/`；
- **漂移核对结果：`schopt/` ↔ `release/engine/schopt/`、`plugin/*.js` ↔ `release/*.js`、`prompts/`、`tools/` 内容一致**（差异仅为 CRLF，规范化后哈希相同）；
- 用户正在自测面板与审核流程，**自测期冻结代码，只做文档与搬运**；
- 推送状态以 `git ls-remote` 为准，不认 `push` 退出码（本次曾出现 `rc=124` 超时但本地提交完好）。

## 10. 下一步优先级（建议）

1. **EDA 扩展 + emit 实跑**（打通基元落图，最高价值）；
2. BOM 列解析确认（要用户给表头名）；
3. `board↔sheet` 校验；
4. `draw bus` 多行分段 / `draw merge` 交叉预测；
5. 若用户要求无人值守：goal + 定时任务 + 看门狗三件套（脚本已备）。
