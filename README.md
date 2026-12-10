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

## 引擎 CLI

```bash
cd engine
python -m schopt verify 某页.esch2 -o report.json
python -m schopt import 某页.esch2 -o page.json
python -m schopt --help
```

## 许可

MIT
