# dsh-jlc-schematic-drawer

给 **DeepSeek Harness** 用的嘉立创EDA专业版（EasyEDA Pro）原理图**验收闸**：
让 AI 画完图必须过机器判据，而不是"看起来像"。

- 内置零依赖审核引擎 `schopt`，直接读 `.esch2` / `.eprj3` / `.eprj2` / `.epru`
- Agent 工具 `jlc_schematic_verify`：返回 `verdict / score / hard / soft / byRule / subjects / gate / progress`
- 侧边栏面板：分数、分科目、趋势、待办、预览（可缩放拖动）、项目记录、导出
- 判据锁：引擎/阈值/规则被改动，分数一律作废

---

## 前置条件

| 依赖 | 要求 | 说明 |
| --- | --- | --- |
| DeepSeek Harness | 支持插件（`dsh.bundle`）的版本 | 面板与工具都由它加载 |
| Python | **3.9+**，命令为 `python`（或设置 `JLC_SCH_PYTHON`） | 引擎是纯标准库 Python |
| 操作系统 | Windows / macOS / Linux | EDA 落图另需嘉立创EDA客户端（本插件只做审核，不落图） |

> 引擎不依赖任何第三方包；`pip install` 不需要。

## 安装

**方式一：插件市场**
在 DSH 插件市场搜索 `jlc-schematic-drawer` → 安装 → 刷新页面。

**方式二：本地压缩包**
```bash
# 产物：dsh-jlc-schematic-drawer-<version>.tgz
# DSH → 插件 → 从文件安装，选中该 tgz；或
dsh plugin add ./dsh-jlc-schematic-drawer-<version>.tgz
```

**方式三：源码目录（开发）**
```bash
dsh plugin add /path/to/DSH-JLC-Schematic-Drawer
```

安装后：左侧栏出现「嘉立创原理图」图标；输入框上方出现两个工具。

> 替换同版本或升级版本后，**重启 DSH** 才会加载新的 Host 代码。

## 第一次配置（面板里点，自动持久化）

配置文件：`$DSH_HOME/jlc-schematic-drawer/state.json`

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `threshold` | 95 | PASS 最低分；硬违规必须为 0 |
| `autoProceed` | true | 达标即放行，不打断 |
| `allowReview` | false | 打开后达标也停下来等你看图 |
| `autoTodo` | off | `off` / `hard` / `all`：待办自动入列档位 |
| `ncPins` | 空 | 有意悬空脚，如 `J1.3,J2.*` |
| `rules` | `{}` | 规则与权重覆盖（见下） |
| `lang` | zh | 面板语言 `zh` / `en` |

**规则与权重**（面板「审核对象 → 规则与权重」）可覆盖：

```jsonc
{
  "net_label_limit": 2,        // 信号网标签上限
  "power_label_limit": 6,      // 电源/地网标签上限
  "overlap_tolerance": 1.0,    // 导线共线重合容差
  "wire_body_tolerance": 0.5,  // 穿体容差
  "label_rot_penalty_on": false,
  "weight": { "S-LABEL-COMP": 1.5, "S-LABEL-LABEL": 1.5 }
}
```

点「恢复默认」即清空覆盖。

## 用法

1. 面板选一页 `.esch2`（或整个 `.eprj3`）→ 审核。
2. 看三件事：`hard` 必须 0、`score ≥ threshold`、六个分科目全过。
3. 未达标就按问题列表改图，改完**重新审核**（不要沿用旧结论）。
4. 锁定判据（面板按钮）后，任何人都改不了计分口径——改了分数就不认。

### Agent 工具

| 工具 | 作用 |
| --- | --- |
| `jlc_schematic_verify(path)` | 审核一页/整工程，返回判定与建议 |
| `jlc_schematic_todos(action)` | `list` / `done` / `clear_done` 原理图待办 |

未达标时返回 `mustContinue: true` 与 `reminder`（剩余页清单），面板顶部会红字提示「不得收工」。

## 判据锁

- 锁定对象：引擎 4 个关键文件 + 阈值 + NC 配置的 SHA256。
- 锁定后 `gate.lock` 置只读（0444），普通写入被系统拒绝。
- 任何一项被改 → `gate.ok = false`，本次 `passed` 强制为 false。
- 重锁/解锁只能由人在面板点按钮完成。

> 边界：这是"文件只读 + 指纹校验"，不是操作系统账户级防篡改。

## 给 AI 的提示词（通用版）

把下面整段贴到任何要画原理图的会话开头（也随包提供：`prompts/通用-画原理图必用插件.md`）：

```text
你在本机画/改嘉立创EDA专业版原理图。完成判据：
每页 jlc_schematic_verify 返回 hard=0、score>=threshold、subjects 全过、gate.ok=true。

开工三件事：
1) 调一次 jlc_schematic_verify，返回必须含 gate/progress/mustContinue/subjects；
   缺字段=插件未装 → 停手报告并给安装方式。
2) 面板应显示「判据已锁定」；显示「判据被改动」→ 停手报告，不得自行重锁。
3) 看 progress.stale：旧判据下的分数不算数，必须按当前判据重测。

每次审核必读五件事：
- hard>0 → 必修，修完重新 verify；
- score<threshold → 继续修；
- subjects 有科目 pass=false → 该页不算过；
- gate.ok=false → 停手报告；
- mustContinue=true / reminder 非空 → 不得收工。

逐页循环：while 该页 hard>0 或 score<threshold 或 有科目不过 { 按顺序修 → 重新 verify }。
修法顺序：越页 → 斜线(H-DIAGONAL 拆两段正交) → 穿体(H-WIRE-BODY 绕外侧)
→ 共线重合(H-WIRE-OVERLAP/S-WIRE-DUP 删重复段)
→ 标签压件(短桩 8–20 外移) → 标签互压 → 标签可减(S-NET-LABEL-EXCESS：页内减到 0、电源/跨页留 1)
→ 引脚只挂标签没导线(S-LABEL-ONLY-PIN，改实线) → 器件间距过小(S-WHITESPACE，拉开)
→ 交叉/并行/贴体/未对齐/栅格 → 悬空脚(漏连补线；NC 归属交用户，不得自查配置)。

不许中途停：除外部阻塞（GUI 手动、缺凭据、用户裁决设计参数）外，
不得结束回合、不得询问、不得只汇报进度。

禁止：改阈值/规则/权重/NC/引擎（属用户配置，只能读）；删元件改封装凑分；
用自写检查器代替 verify；拿一页代表整套；未 verify 宣称完成。

交付：逐页表（页/score/hard/soft/分科目/是否达标）+ 报告与预览路径 + 未达标原因。
```

多页工程的专项版见 `prompts/工程专项-多页逐页达标.md`。

## 规则一览（v0.10.x）

| 类型 | 规则 |
| --- | --- |
| 硬 | `H-OFF-PAGE` 越页、`H-COMP-OVERLAP` 器件重叠、`H-WIRE-BODY` 导线穿体、`H-DIAGONAL` 斜线、`H-WIRE-OVERLAP` 不同网共线重合 |
| 软 | 标签压件/互压/过密/冗余/超限、导线重复、交叉、并行、贴体、拐角、栅格、未对齐、悬空脚、模块过散、挪位可减拐角 |
| 分科目 | 连通 / 正交布线 / 穿体压叠 / 标签规范 / 走线质量 / 布局密度，任一科不过即整体 FAIL |

详细定义见 `engine/docs/rules.md`。

## 预检（部署后自检）

```bash
# 1. 工具与路由是否注册、引擎能否跑
PKG_DIR=<安装目录> PAGE=<任意页.esch2> node scripts/smoke.mjs
# 期望：tools 两个、routes 十二条、verify.ok true

# 2. 判据锁是否生效
PKG_DIR=<安装目录> PAGE=<任意页.esch2> node scripts/lock-test.mjs
# 期望：mode 444 / direct write blocked / gate.ok true

# 3. 批量看还有哪些页没达标
python tools/watchdog.py --match <工程名>
# 退出码 0 = 全达标；1 = 还有未达标页
```

## 目录

```
package.json  cordis.patch.yml  index.js  client.js
locale/{en,zh}.json  icon.svg
docs/{DETAIL.md,preview.svg}
engine/schopt/**     审核引擎源码（可独立 CLI 运行）
engine/tests/        单元测试（68 用例）
engine/testdata/     样本工程
engine/docs/         规则表 / manifest schema
prompts/             给 AI 的提示词（通用 / 项目专项）
tools/watchdog.py    未达标巡检
scripts/             部署自检（smoke / lock-test）
AGENTS.md            AI 必须遵守的核查闭环
RELEASE.md           发版与上市场步骤
```

## 绘图基元（schopt draw）

只出计划，不写 EDA；落图由 EDA CLI 执行后必须 verify。

| 命令 | 作用 |
| --- | --- |
| `draw stub --page P --pins U1.1,U2.3 [--length 20]` | 按引脚朝外方向补短桩+标签 |
| `draw relabel --page P [--keep 1] [--out plan.json]` | 删冗余标签+正交实线接回同网 |
| `draw bus --page P [--radius 80]` | 母线合并（同网标签相距 >80 不生成，属预期） |
| `draw merge --pages A,B --page-size 1170x825 [--gap 20]` | 多页合页平移计划（含重叠/溢出预测） |
| `draw apply --page P --ops plan.json` | **离线预演**：改前/改后分数与 delta |
| `draw emit --ops plan.json --project <uuid> --schematic <名> --page-name <名> --out apply.js` | 生成 EDA 落图 JS |

> 注意：`invoke` 的代码片段里拿不到 `sch_*` 写接口（实测），`emit` 产物需在**已注册扩展函数**内执行；
> 未在真实工程验证前，请只在备份工程上试。

另：`schopt bom --page P --bom xlsx.csv` 做 BOM 位号与页面器件对账（缺件/多件）。

## 引擎 CLI

```bash
cd engine
python -m schopt verify 某页.esch2 -o report.json
python -m schopt import 某页.esch2 -o page.json
python -m schopt --help
```

## 许可

MIT
