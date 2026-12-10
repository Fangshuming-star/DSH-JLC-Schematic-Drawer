# 多代理并行画原理图（PARALLEL-DRAWING）

> 适用：一个多页嘉立创EDA专业版（EasyEDA Pro）工程，页数 ≥6，需要多个 Agent 并行整改到页页达标。
> 配套工具：`jlc_schematic_next` / `jlc_schematic_board` / `jlc_schematic_claim` / `jlc_schematic_release`，
> 分片脚本 `tools/teamplan.py`，外部看门狗 `tools/watchdog.py`。

---

## 1. 为什么要并行，以及并行为什么会失败

单 Agent 串行画一整套多页原理图会遇到两个硬问题：

1. **上下文与回合预算**：页多、每页要反复 verify → 一个上下文很快装不下全部细节，开始丢早期约束；
2. **自停倾向**：没有外部机械判据时，模型会在"大部分页过了"时自行结束回合（实测：24 轮里 21 轮主动结束，
   52 轮里 49 轮主动结束，goal 被自行标 complete 两次）。

并行也不能靠"多开几个 Agent 一起改"：多个 Agent 同时写同一个工程，会互相覆盖页面和工程索引。
所以并行必须成对配两件事：**分片（页归属）** + **占用协议（写前 claim）**。

## 2. 角色

| 角色 | 职责 | 不做什么 |
| --- | --- | --- |
| captain（主控/汇总口） | 分片、派活、读 `jlc_schematic_board` 出逐页表、处理冲突、最终交付 | 不代替成员宣布某页达标；不改判据 |
| worker（每页 owner） | `claim` → 改图 → `verify` → `release`，把该页修到达标 | 不改别人的页；不改阈值/规则/NC |
| verifier（可选） | 只读并行复核：verify 不抢锁，可交叉复核别人的页 | 不写图、不 claim 别人的页 |

**汇总口唯一**：只有 captain 对外宣布"整套完成"；成员只报告自己页的 `score / hard / 待办`。

## 3. 分片

- 按页切，**一页一 owner**；页数 ≥6 必须分片（见 `plugin/AGENTS.md`）。
- 用分片脚本产出任务表：

  ```bash
  python tools/teamplan.py <页目录> --workers 4 --out teamplan.json
  ```

  每条任务写死：页绝对路径、验收命令 `jlc_schematic_verify("<path>")`、目标（hard=0、score≥阈值、subjects 全过、gate.ok=true）。
- 分片表只是初稿；真实归属以 `jlc_schematic_board` 的 `pages[].owner` 与 `claims` 为准（有人可能已经占了一页）。

## 4. claim 协议（页级占用）

状态存在 `$DSH_HOME/jlc-schematic-drawer/state.json` 的 `claims`（Windows 默认 `%USERPROFILE%\.dsh\jlc-schematic-drawer\state.json`）：

```json
{
  "claims": {
    "e:/项目的路径/sch/sch03_mcu.esch2": { "owner": "worker-2", "at": "2026-12-10T13:40:00.000Z" }
  },
  "claimTtlMin": 30
}
```

- 键是**规范化路径**（小写、正斜杠、去尾斜杠），所以 `E:\x\SCH03.esch2` 与 `e:/x/sch03.esch2` 视为同一页；
- 值只有 `{owner, at}`，`at` 是最近一次 claim 时间；
- 占用默认 **30 分钟**超时（`claimTtlMin`，环境变量 `JLC_SCH_CLAIM_TTL_MIN` 可临时覆盖），超时后任何人可接管；
- 同一 owner 重复 claim 等于续租（刷新 `at`），长任务要周期性续租或分段 claim。

### 写前

```json
jlc_schematic_claim({ "path": "E:/项目/sch/SCH03_MCU.esch2", "owner": "worker-2" })
```

- 成功：`{ ok: true, owner, at, refreshed, ttlSec }` → 可以开始写；
- 被别人占用：`{ ok: false, holder: "worker-1", holderAt, ttlSec, reason }` → **不要写这一页**。
  换 `jlc_schematic_next({ owner: "worker-2" })` 给出的 `nextPage`，或等对方 release。

### 写完

```json
jlc_schematic_release({ "path": "E:/项目/sch/SCH03_MCU.esch2", "owner": "worker-2" })
```

- 用 `verify` 确实通过后再释放；带 `owner` 时不能替别人释放；
- 不带 `owner` 视为 captain 清理（成员掉线、占用超时误判时用）；
- 释放不存在的占用返回 `ok: true, released: false`，不报错。

### 与目录锁的关系

`claim` 管"页归属"，不替代 EDA 写盘的目录锁：

- 写图前仍然 `mkdir <工作区>/.sch.lock`，落图后 `rmdir`（EDA 会话/索引是工程级共享资源）；
- `jlc_schematic_verify` 只读、不抢目录锁，可并行复核；
- 两者同时遵守：先 claim（确认这页归你），再抢目录锁（确认写盘通道空），再写。

## 5. 写串行，verify 并行

- **写串行**：同一时刻只有一个成员在写工程（目录锁）；不同成员不写同一页（claim）。
- **verify 并行**：只读审核可以同时跑；但注意每次 verify 会写一份新的报告/预览文件，
  交付时以各自 `report`/`preview` 的绝对路径为准，不要拿别人的报告当自己的。
- **不要攒改动后复验**：改一处 → verify → 记录 → 再改；每页的最终结论只认最后一次 verify。

## 6. 唯一的完成判据

```text
jlc_schematic_next({ owner })  →  done === true
并且 gate.done 存在
```

`done` 的机械定义：

- 至少有 1 页有**当前判据**下的核查记录；
- 所有页 `hard === 0` 且 `score >= threshold`；
- 没有页面是旧判据下的记录（`gateHash` 与当前判据不一致的旧分不算数）；
- 判据未被改动（`gateOk !== false`）。

补充规则：

- `done=false`（含"还没有任何记录"）→ 任何成员都不得结束回合；
- `gateOk=false` → 停手报告，由用户决定是否重新锁定，成员不得自行重锁；
- 有页被其他成员占用且自己没页可写 → **也不要直接收工**：等 release / 让 captain 重新分配，
  或在 `next.reason` 里报告"剩余页均被占用"。

## 7. 工具速查

| 工具 | 参数 | 返回（关键字段） | 用途 |
| --- | --- | --- | --- |
| `jlc_schematic_next` | `{path?, owner?}` | `done, mustContinue, reason, nextPage, remaining[], stale, judgeVersion, locked, gateOk, blocked[]` | 机械门：该做哪页 / 能不能收工 |
| `jlc_schematic_board` | 无 | `pages[{file,score,hard,passed,judgedAt,owner,stale}], done, remaining[], judgeVersion, locked, claims[], holders[]` | 全队共享的同一份真相 |
| `jlc_schematic_claim` | `{path, owner}` | `ok, owner, at, ttlSec, refreshed` 或 `ok:false, holder` | 写前占页 |
| `jlc_schematic_release` | `{path, owner?}` | `ok, released, holder` | 写完交还 |
| `jlc_schematic_verify` | `{path, owner?}` | 原字段 + `claim, warnings[], next` | 单页审核；占用不符只 warning 不阻塞 |
| `jlc_schematic_todos` | `{action, id?}` | `pending, items[]` | 逐条修待办 |

HTTP 路由（面板/脚本用，前缀 `/api/jlc-sch`）：`GET /state`、`GET /next?path=&owner=`、`GET /board`、
`POST /claim`、`POST /release`、`POST /verify`。

## 8. 看板读法

`jlc_schematic_board` 的典型输出：

```json
{
  "done": false,
  "total": 17,
  "passed": 9,
  "remaining": [{ "file": "RevE/SCH12_MOTOR.esch2", "score": 82, "hard": 1 }],
  "judgeVersion": "efa39e0f",
  "locked": true,
  "pages": [{ "file": "...", "score": 94.5, "hard": 0, "passed": true, "judgedAt": "...", "owner": "worker-2" }],
  "claims": [{ "path": "e:/...", "owner": "worker-2", "at": "...", "ageSec": 135, "ttlSec": 1800 }],
  "holders": ["worker-2"]
}
```

- `remainingCount` / `remaining`：还没达标的页，按 `hard` 降序、`score` 升序；
- `stale`：**只在顶层**，表示"有旧判据记录、还没按当前判据重测"的页数（这些页不会出现在 `pages[]` 里，必须重测）；
  `pages[]` 只包含当前判据下测过的页，所以页级不再单列 stale；
- `judgeVersion`：当前判据指纹前 8 位；与开工记录不一致说明判据被动过；
- `claims`/`holders`：谁在写哪页；`ageSec` 接近 `ttlSec` 时 captain 可让其续租或释放。

## 9. 冲突与异常处置

| 现象 | 处置 |
| --- | --- |
| claim 返回 `holder` | 换页；不要抢占，不要改 state.json |
| 成员掉线、占用不释放 | 等 30 分钟超时，或 captain `jlc_schematic_release({path})`（不带 owner）清理 |
| `gateOk=false` | 全员停手，报告用户；禁止自行重锁 |
| `stale > 0` | 按当前判据全量重测，旧分不算 |
| 两成员报了同一页 | 以 `claims` 和 `verify` 时间为准，captain 裁定；通常后写者作废自己的改动 |
| 看板没有某页 | 该页还没在当前判据下 verify，先 verify 再 claim/写 |

## 10. 落地清单（captain 用）

- [ ] `python tools/teamplan.py <页目录> --workers N` 生成分片表；
- [ ] 建 AgentTeams / subagent，任务里写死页路径、验收命令、目标与禁止项；
- [ ] 开工时全员 `jlc_schematic_next({owner})`，`done=false` 才开工；
- [ ] 每个成员写前 `claim`、写完 `release`；
- [ ] 周期性 `jlc_schematic_board` 复核归属与进度；
- [ ] 全部页 `done=true` 且 `gate.done` 存在后，captain 出逐页表交付；
- [ ] 确认所有 claim 已释放（无残留占用）。
