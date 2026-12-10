# 编排修复报告（ORCH-FIX-REPORT）

日期：2026-12-10 · 范围：`jlc-schematic-drawer` 的两个核心缺陷
①「AI 会莫名其妙停止」；②「不会用多个子代理并行画图」。

> 本报告只记录**实际跑过**的命令与输出；没有跑过的内容标在「未解决点」里，不写成已通过。

---

## 1. 根因

- **自停**：完成判据只存在于 `jlc_schematic_verify` 的一次返回里，模型判断"差不多了"就结束回合，
  没有任何工具能在每轮开头给出"还有几页没做、该做哪页"的机械结论。实测：第一份 24 轮里 21 轮主动结束
  （end=completed），第二份 52 轮里 49 轮主动结束，goal 被自行标 complete 两次。
- **不并行**：插件没有任何"页归属"概念，多个 agent 同时写同一工程会互相覆盖；提示词里只有一句
  "一页一 owner"，没有可执行的抢占/释放协议，也没有共享进度视图；两次会话里 subagent / agent_teams 调用均为 0。

修法：把"完成判断"和"页归属"都做成插件状态里的机械事实，并写进工具签名、面板与两套提示词。

---

## 2. 改了哪些文件

| 文件 | 改动 |
| --- | --- |
| `plugin/index.js` | 新增 `claims` / `claimTtlMin` 状态；新增 4 个工具 `jlc_schematic_next` / `jlc_schematic_board` / `jlc_schematic_claim` / `jlc_schematic_release`；新增 4 条路由 `/next` `/board` `/claim` `/release`；`/state` 与 `/config` 返回 `claims` / `claimsSummary`；`jlc_schematic_verify` 增加可选 `owner`、返回 `claim` / `warnings` / `next`；`progressOf` 额外返回 `stalePaths`，并修复 stale 口径（见 §5.6）；verify 路由同步返回 `claim` / `warnings` / `next` |
| `plugin/client.js` | Hero 区新增「并行占用」行：`N 页被占用`、占用者、hover 明细，并显示 `判据 v<judgeVersion>`；对 `claims` 缺失/非数组做了防御，渲染不崩 |
| `plugin/AGENTS.md` | 新增「每轮先过机械门（防自停）」；强制循环加第 0 步；强制分片改写为 claim/release 协议（目录锁仍保留）；完成信号改为 `next.done=true` 且 `gate.done` |
| `prompts/通用-画原理图必用插件.md` | 新增「零、每轮先过机械门」；三·五改 claim 协议；四改为收工前先调 next；交付加 done/release 检查 |
| `prompts/工程专项-多页逐页达标.md` | 开工四步→五步（先 next）；3.5/4/5/6 改 claim 协议、board 同一份真相、next 收工门；顺手修正章节编号 3.5/3 乱序 |
| `docs/PARALLEL-DRAWING.md` | 新增：分片、claim 协议、写串行/verify 并行、完成判据、工具速查、看板读法、冲突处置、captain 清单 |
| `tools/orch-smoke.sh` | 新增：假 ctx 加载 `plugin/index.js` 的编排冒烟（41 项断言，见 §5） |
| `tools/render-panel-smoke.sh` | 新增：真正递归渲染 `Panel`（含带 `claims` 的 `/state`），验证 Hero 新行 |

**未动**：`schopt/`、`tests/`、`release/`（按要求），也未打包、未安装、未 git 提交、未改 `package.json` 版本。

---

## 3. 新工具签名

### `jlc_schematic_next`（机械门，零参数或可选参数）

```jsonc
// 参数
{ "path"?: "限定某一页或工程目录", "owner"?: "成员名（传了才会避开别人占用的页）" }

// 返回（实际字段）
{
  "done": false,                 // 机械结论：全部页达标且无旧判据记录才 true
  "mustContinue": true,          // done=false 时 true（判据被改动时为 false，要求停手报告）
  "reason": "仍有 N 页未达标…不得结束回合：…",   // 明确写「不得结束回合」
  "nextPage": "E:/…/SCH01.esch2", // 该做的下一页（字符串，无页时为 null）
  "nextPageFile": "RevE/SCH01.esch2",
  "remaining": [{ "path": "…", "file": "…", "score": 82, "hard": 1 }],
  "blocked": [{ "…": "被其他 owner 占用的未达标页", "holder": "worker-2" }],
  "total": 17, "passed": 9, "stale": 0, "stalePaths": [],
  "threshold": 94, "judgeVersion": "efa39e0f",
  "locked": true, "gateOk": true, "scope": null, "owner": "worker-1"
}
```

判定顺序：判据被改动 → 旧判据记录 → 无记录 → 剩余页全被他人占用 → 仍有未达标页 → 全部达标。
只有最后一种 `done=true`、`reason` 写「可以结束回合」。

### `jlc_schematic_board`（进度看板，无参数）

```jsonc
{
  "pages": [{ "file": "…", "path": "…", "score": 94.5, "hard": 0, "passed": true,
              "judgedAt": "2026-12-10T…Z", "threshold": 94, "owner": "worker-2" }],
  "done": false, "remaining": [{ "file": "…", "score": 82, "hard": 1 }], "remainingCount": 1,
  "judgeVersion": "efa39e0f", "locked": true, "gateOk": true,
  "threshold": 94, "total": 17, "passed": 9, "stale": 0,
  "claims": [{ "path": "e:/…", "owner": "worker-2", "at": "…", "ageSec": 135, "ttlSec": 1800,
               "pagePath": "E:/…", "file": "…" }],
  "claimsCount": 1, "holders": ["worker-2"]
}
```

`stale` 只在顶层，表示"有旧判据记录、还没按当前判据重测"的页数；`pages[]` 只包含当前判据下测过的页。

### `jlc_schematic_claim`

```jsonc
// 参数
{ "path": "E:/项目/sch/SCH03.esch2", "owner": "worker-2" }
// 成功
{ "ok": true, "path": "…", "owner": "worker-2", "at": "2026-12-10T…Z", "refreshed": false, "ttlSec": 1800,
  "claims": [...], "claimsCount": 1 }
// 被占用
{ "ok": false, "holder": "worker-1", "holderAt": "…", "ttlSec": 1800,
  "reason": "该页已被 worker-1 占用（…）。不要写这一页：换一页，或等对方 jlc_schematic_release。" }
```

### `jlc_schematic_release`

```jsonc
// 参数
{ "path": "E:/项目/sch/SCH03.esch2", "owner"?: "worker-2" }   // 不带 owner = captain 强清
// 返回
{ "ok": true, "released": true, "holder": "worker-2", "claims": [], "claimsCount": 0 }
```

### verify 的增量

`jlc_schematic_verify({path, owner?})` 原字段不变，新增：

```jsonc
{
  "claim": { "owner": "worker-1", "at": "…", "…": "…" } | null,
  "warnings": ["该页当前登记占用者为 worker-1，与调用者 worker-2 不一致（verify 只读，不阻塞；但写图前应先 claim）。"],
  "next": { /* 同 jlc_schematic_next 的返回 */ }
}
```

### 路由

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/jlc-sch/state` | 原有字段 + `claims[]` + `claimsSummary{count,holders}` |
| GET | `/api/jlc-sch/next?path=&owner=` | 同 `jlc_schematic_next` |
| GET | `/api/jlc-sch/board` | 同 `jlc_schematic_board` |
| POST | `/api/jlc-sch/claim` | body `{path, owner}` |
| POST | `/api/jlc-sch/release` | body `{path, owner?}` |
| POST | `/api/jlc-sch/verify` | body 增加可选 `owner`；返回 `claim/warnings/next` |

### state.json 形状

```jsonc
{
  "claims": { "e:/项目/sch/sch03.esch2": { "owner": "worker-2", "at": "2026-12-10T13:40:00.000Z" } },
  "claimTtlMin": 30
}
```

键为规范化路径（小写、正斜杠、去尾斜杠），同一页不同分隔符不会重复占用；
值只有 `owner`/`at`；超过 TTL（默认 30 分钟，`JLC_SCH_CLAIM_TTL_MIN` 可覆盖）自动失效。

---

## 4. 面板

Hero 区新增一行（在档位行下方）：

```text
并行占用  [2 页被占用]  占用者：worker-a、worker-b  明细      判据 vdeadbeef
```

- 无占用时显示「0 页被占用（多代理画图时，写前先 claim）」；
- `title` 里带每页 `file → owner（ageSec）`；
- `judgeVersion` 为空时显示「判据 未锁定」；
- 对 `state` 为 null、`claims` 缺失/非数组都做了判空，不会因新字段崩溃。

---

## 5. 实测（都是本机实际输出）

### 5.1 语法

```text
$ node --check plugin/index.js && node --check plugin/client.js
CHECK_OK
```

### 5.2 编排冒烟 `bash tools/orch-smoke.sh` → 41 项全 PASS，退出码 0

覆盖：

- 6 个工具、6 条路由（`/state /verify /next /board /claim /release`）注册成功；
- **无历史时 `jlc_schematic_next` 返回 `done=false`、`mustContinue=true`、`reason` 含「不得结束回合」**；
- `jlc_schematic_board` 无历史时 `pages=[]`、`done=false`、`judgeVersion=null`、`locked=false`；
- claim：首次成功；他人占用返回 `{ok:false, holder}` 且给出 release 出路；不能替别人 release；
  同一 owner 换分隔符重复 claim = 续租；本人 release 成功；
  `JLC_SCH_CLAIM_TTL_MIN=0.001`（60ms）等待 180ms 后他人可接管（超时自动失效）；
- 路由级：`/state` 带 `claims/claimsSummary`；`/next`、`/board`、`/claim`、`/release` 可调用；
- 落盘：`state.json` 里 `claims` 形状为 `{path:{owner,at}}`、`claimTtlMin=30`；
- 机械门语义（用与插件同算法的判据指纹构造 history，**不是真跑 verify**）：
  - 2 页中 1 页未达标 → `done=false`、`nextPage` 指向该页；
  - 该页被 worker-b 占用 → worker-a 拿到 `nextPage=null`、`blocked[0].holder=worker-b`，仍 `mustContinue=true`；
    worker-b 本人仍拿到该页；
  - 两页都达标 → `done=true`、`mustContinue=false`、`reason` 含「可以结束回合」，board 同步 `done=true`，`judgeVersion` = 锁定指纹前 8 位；
  - 判据从 95 变 94（重锁）→ 旧记录全部 stale，`done=false`、`stale=2`、`mustContinue=true`、`reason` 含「旧判据」；
  - 按 94 重新出两份报告 → `stale=0`、`done=true`（防止机械门因为旧记录永远不让收工）。

### 5.3 release 自带渲染冒烟（按要求用它验 client.js）

```text
$ CLIENT_JS=<repo>/plugin/client.js node plugin/scripts/render-test.mjs
registered: jlc-schematic-drawer,jlc-todos
render ok: jlc-schematic-drawer
render ok: jlc-todos
```

### 5.4 深渲染 `bash tools/render-panel-smoke.sh` → 9 项全 PASS

现有 `render-test.mjs` 只调外层组件，不真正执行 `Panel`（`main` 槽位返回的是 `h(ErrorBoundary,…h(Panel))` 元素树）。
为验证新增的 Hero 行，另写了递归渲染器：两轮渲染（第一轮 state=null，跑 effect 注入假 `/state`，第二轮带 2 条 claims），实测：

```text
PASS 组件注册成功
PASS main 槽位拿到主面板组件
PASS state 已通过 refresh 注入
PASS Panel 深渲染不抛错
PASS Hero 出现「并行占用」行
PASS 并行占用显示 N 页被占用
PASS 并行占用显示当前占用者
PASS Hero 显示 judgeVersion
PASS Hero 显示分数
```

### 5.5 真实 state 只读探测（不写盘，采样时间 2026-12-10T13:55:57Z）

```json
{
  "next": { "done": false, "mustContinue": false, "total": 0, "passed": 0, "remaining": 0,
            "stale": 35, "judgeVersion": "efa39e0f", "locked": true, "gateOk": false,
            "reason": "判据被改动（gate.ok=false）：分数不予认可。停手报告，由用户决定是否重新锁定；不要自行重锁。" },
  "board": { "done": false, "total": 0, "passed": 0, "remainingCount": 0, "claimsCount": 0,
             "judgeVersion": "efa39e0f", "locked": true, "stale": 35 }
}
```

即：当前真实状态处于"判据被改动"分支（引擎文件在锁后被改过，35 个页路径的旧记录全部 stale）。
机械门按设计停手而不是让 AI 继续，也不会把旧分当达标。

### 5.6 附带修复：stale 口径（不改判据）

原 `progressOf` 把"历史上任何一条旧判据记录"都算 stale，即使该页已经在当前判据下重测过；
后果是重锁后 `complete` / `done` 永远为 false，机械门会要求无限重测——把"自停"换成"永不收工"。
现改为：只有"存在旧判据记录、但没有当前判据记录"的路径才算 stale。

冒烟里的构造用例实测（阈值 95→94）：

```text
PASS next 判据变化后 stale 页不算达标          # stale=2, done=false
PASS 重测后 stale 归零且 done=true（不会无限要求重测）  # 按 94 重出报告后 stale=0, passed=2
```

这是纯簿记修复，不改阈值、不改规则、不改引擎。同时把 `markDone`（写 `gate.done`）的条件对齐为
`remaining=0 且 stale=0`，避免出现"`gate.done` 已存在但 `next.done=false`"的矛盾信号。

---

## 6. 未解决点 / 未验证项（如实）

1. **未打包、未安装、未提交**（按要求）。当前 DSH 实例跑的还是已安装旧包，新工具要重新打包安装并重启宿主后
   才会出现在工具表；本报告只能证明源码加载与调用正确。
2. **真实 `jlc_schematic_verify` 端到端没有在本会话跑通**：本子会话沙箱禁止 Node 子进程（`spawnSync python` →
   `EPERM`，换绝对路径同样 EPERM），而 verify 需要 spawn python 跑 `schopt`。本次只对 verify 的**返回值**做了增量
   （`claim/warnings/next`），没有改引擎调用；历史冒烟（可 spawn 环境）曾跑通。需要在正常权限的宿主里补跑一次。
3. **真实多 agent 会话未端到端跑过 claim/release**：只用假 ctx + 构造状态验证了协议与判定。真实并发下的
   抢占竞争（两 agent 同一瞬间 claim）依赖 `state.json` 的读-改-写，当前插件没有文件级互斥；极端并发可能后写覆盖
   前写（概率低，因为 claim 是毫秒级、且写前还有目录锁）。如需强一致，后续应在 `saveState` 外层加文件锁。
4. **`tools/watchdog.py` 未同步新语义**：它仍只看每页最新记录（不校验 `gateHash` 是否属于当前判据，也不看 claims），
   可能与 `jlc_schematic_next` 结论不一致（例如判据变化后它会认为旧高分仍达标）。本次未改它，避免改退出码语义；
   建议后续让它读 `/api/jlc-sch/next` 或复刻 gateHash 计算。
5. **claims 过期清理是惰性的**：只在 claim/release/next/board/state 读取时 prune，没有后台清理任务；
   过期条目可能留在 state.json 里，但不会造成误占用。
6. **`jlc_schematic_next` 不传 `owner` 时不考虑占用**（保持零参数调用简单）；多代理必须传 `owner`，否则可能
   被分配到别人正在写的页。提示词与 AGENTS.md 已写死"传 owner"。
7. **面板只显示占用摘要，不能直接 release**；释放仍需走工具或 `POST /release`。
8. **没有版本号变更**：`plugin/package.json` 仍是 0.29.0，发布前需要按发布流程 bump 并重打安装包；
   `plugin/CHANGELOG.md` 未更新（不在本次可改范围）。
9. 冒烟脚本里"全部达标 / stale / 占用避让"三组用**构造 history** 验证（判据指纹按插件同算法计算），
   不是真实 verify 产生的记录；真实记录形状由 verify 的 `historyEntry` 决定，本次未改该函数。

---

## 7. 复跑命令

```bash
cd <repo>
node --check plugin/index.js
node --check plugin/client.js
bash tools/orch-smoke.sh              # 41 项：注册 + next/board/claim/release + 机械门语义
bash tools/render-panel-smoke.sh      # 9 项：Panel 深渲染 + Hero 并行占用行
CLIENT_JS="$(cygpath -m "$(pwd)")/plugin/client.js" node plugin/scripts/render-test.mjs
```
