# 交接清单（一页版）

> 面向下一个接手者：先读这个，再读 `HANDOFF.md`（项目完整说明）。
> 状态时间：2026-12-10 · 插件 0.25.0

## 一、东西在哪

| 资产 | 路径 |
| --- | --- |
| 仓库 | `https://github.com/Fangshuming-star/DSH-JLC-Schematic-Drawer` |
| 发布源（唯一） | `release/DSH-JLC-Schematic-Drawer/` |
| 引擎开发源 | `schopt/`（改这里，再同步到 `release/engine/schopt/`） |
| 插件开发副本 | `plugin/`（index.js / client.js / AGENTS.md） |
| 安装位置 | `~/.dsh/profiles/desktop/node_modules/dsh-jlc-schematic-drawer` |
| 状态文件 | `~/.dsh/jlc-schematic-drawer/state.json`、`gate.lock`、`runs/` |
| 历史构建 | `archive/tgz-history/`（仓内只留 0.23.0 / 0.24.1 / 0.25.0） |
| 历史证据 | `archive/evidence/`（判据升级前后的 revE 报告） |
| 探针与备份 | `archive/probe/`（EDA 探针脚本、备份工程副本） |

## 二、已验证（有实测证据）

- 引擎 69 单测全过；26 条规则可跑；
- `draw stub/relabel/bus/merge/apply` 均实测出计划；`relabel` 预演 SCH12 49.9→58.7；
- 判据锁：`lock-test` 实测 mode 444、直接写被拒、`gate.ok=true`；
- 部署自检：`smoke.mjs`（2 工具 / 12 路由）、`render-test.mjs`（2 组件 render ok）；
- 面板错误边界生效（曾靠它定位 `h is not a function` 崩溃）；
- 跨页/跨 datasheet 标签判据（`net.modules` ≥2 允许 1 标）。

## 三、未验证（别当已完成）

| 项 | 状态 |
| --- | --- |
| `draw emit` 真实落图 | ❌ 未成功。实测 `invoke` 代码片段里没有 `lceda/sch_*` 全局，写接口只在**已注册扩展函数**内注入 |
| BOM 对账数据源 | ⚠️ 工具可用，xlsx 位号列与单元格坐标混杂，需按列名精确解析 |
| `board↔sheet` 校验 | ❌ 未实现（manifest 无工程树） |
| 面板人工目视 | ⚠️ 只做了渲染冒烟，**没有人真看过新面板** |
| 判据被自行重锁的硬防护 | ❌ 只能检测（`gate.ok=false`），ACL 未做 |

## 四、绝不能做

- 改阈值 / 规则 / 权重 / NC / 引擎文件后不重锁（否则分数作废）；
- 在唯一活跃的正式工程上跑 `emit`（先在备份副本）；
- 把 `schopt/` 的改动只留在工作区不同步进 `release/engine/`（0.10.0 踩过）；
- 用 `console.log` 从 `invoke` 取结果（要 `return`）；
- 改 `client.js` 不跑 `scripts/render-test.mjs`。

## 五、下一步优先级

1. 写最小 EDA 扩展，跑通 `emit` → `verify`（打通基元落图）；
2. BOM 列名确认 + 精确解析；
3. `board↔sheet` 校验；
4. `draw bus` 多行分段 / `draw merge` 交叉预测；
5. 无人值守：goal + 定时任务 + `tools/watchdog.py`（脚本已备，未注册）。

## 六、常用命令速查

```bash
# 单测
python -m unittest discover -s tests -q

# 审核一页（结构化一行输出）
python -m schopt.cli verify <页.esch2> --json

# 基元：计划 → 预演 → 生成落图 JS
python -m schopt.cli draw relabel --page <页> --out plan.json
python -m schopt.cli draw apply   --page <页> --ops plan.json
python -m schopt.cli draw emit --ops plan.json --project <uuid> --schematic <名> --page-name <名> --out apply.js

# BOM 对账
python -m schopt.cli bom --page <页> --bom refs.csv

# 看门狗
python tools/watchdog.py --match RevE
```
