# 路线图：A（判据冻结）· C（强制分片）· E（绘图基元库）

本文件是 A/C/E 的实施准备；D/B/F 已在 0.13.0 落地。

## A. 判据冻结窗口

**问题**：2026-12-10 的会话里判据被重锁 3 次（`44cd60…` → `c99681…` → `b271890e…`），
每次重锁都让上一轮"达标"作废，AI 被迫重做，这是 24 轮里最大的浪费。

**协议**（写进 AGENTS.md 与提示词，已执行）：

1. 开工时记录 `gate.lockedHash` 与 `lockedAt`，写进台账；
2. 一次整改任务内**不得改判据**；要改必须先发版、由用户确认、重新锁定，并**全量重测**；
3. verify 返回 `gate.ok=false` 时，停手报告，不得自行重锁；
4. 插件侧：`state.json` 记录 `judgeVersion`（hash 前 8 位），面板显示，报告里带。

**待做**：面板"判据历史"一栏（最近 5 次 hash + 时间），便于回溯是哪次升级打断了任务。

## C. 强制分片（多 Agent）

**问题**：归档统计 `subagent`/`agent_teams` 调用 **0 次**；提示词没写分片规则，模型自然单线程。

**规则**（写进 AGENTS.md 与提示词，已执行）：

> 页数 ≥6 时，必须先分片：
> - 用 AgentTeams（captain + N workers）或 subagent；
> - **一页一 owner**；写 EDA 前 `mkdir <工作区>/.sch.lock`，落图后 `rmdir`；
> - `jlc_schematic_verify` 只读，可并行；
> - 汇总口唯一，由 captain 出逐页表。

**团队计划模板**（可直接套用）：

| 成员 | 负责页 | 判据 |
| --- | --- | --- |
| worker-1 | 页 1–4 | hard=0 且 score≥94 且科目全过 |
| worker-2 | 页 5–8 | 同上 |
| worker-3 | 页 9–12 | 同上 |
| worker-4 | 页 13–17 | 同上 |
| verifier | 全部 | 全量复验 + 汇总表 |

任务描述必须包含：绝对路径、目标、`verify` 命令、禁止改阈值/规则/NC、写锁约定。

## E. 绘图基元库（减少 557 次 bash 试错）

> 2026-12-10：`draw stub` / `relabel` / `bus` / `merge` / `apply`(离线预演) / `emit`(生成 EDA JS) 均已实现。

落图链路：`draw <基元> --out plan.json` → `draw apply --ops plan.json`（预演算分）→
`draw emit --ops plan.json --project <uuid> --schematic <名> --page-name <名> --out apply.js` →
`lceda-pro invoke --code-file apply.js` → `jlc_schematic_verify` 复验。

**问题**：归档里 `ops_bash` 557 次、`write` 64 次，说明每个页面都在重新发明同样的操作。

**三个基元**（建议先做）：

| 子命令 | 作用 | 输入 |
| --- | --- | --- |
| `schopt draw stub` | 从引脚沿引出方向补短桩并落标签 | 页 + 引脚列表 + 长度 |
| `schopt draw bus` | 同网多脚按 MST 合并成一条母线，只留 1 个标签 | 页 + 网络名 + 分组 |
| `schopt draw relabel` | 删冗余标签 + 用正交实线连回同网 | 页 + 保留标签清单 |

**实现顺序**：stub → relabel → bus（bus 依赖布局冲突检测）。
**验收**：每个基元自带 `--dry-run`，输出将改动的元素 id；执行后必须复验。

## 建议顺序

1. A 的面板"判据历史"（半天）
2. C 的一键团队计划（已有模板，接 AgentTeams 即可）
3. E 的 `draw stub` 原型（1 天）
