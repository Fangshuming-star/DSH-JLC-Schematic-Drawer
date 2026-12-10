# AGENTS.md — 画图时必须遵守的验收闭环

这个仓库是一个 DSH 插件：它把「AI 画原理图」和「核查」连成一条闭环。任何在这个工作区里
画/改嘉立创EDA专业版（EasyEDA Pro）原理图的 Agent，都按下面的顺序执行，不要跳步。

## 每轮先过机械门（防自停，优先级最高）

任何一轮开始、以及每次想结束回合之前，先调用 `jlc_schematic_next`（可传 `path` 限定某一页/工程目录，
传 `owner` 表示你的成员名）：

- `done=false` → **不得结束回合**。按返回的 `nextPage` 继续修；改完调用 `jlc_schematic_verify` 复验，
  再调一次 `jlc_schematic_next`，直到它说 `done=true`；
- `done=true` → 才允许收工；
- `gateOk=false`（判据被改动）→ 停手报告，由用户决定是否重新锁定，**不得自行重锁**。

`done` 是机械结论，不是自评：它只在「有页、每一页 hard=0 且 score>=threshold、且没有旧判据记录」时为 true。
不要用「我觉得画完了」「大部分页过了」代替它。全页分数、占用、判据版本的同一份真相用 `jlc_schematic_board` 看。

## 强制循环

0. **先问机械门**：`jlc_schematic_next`，`done=false` 就按 `nextPage` 干活。
1. **画完或改完一页 → 立刻核查**
   调用 `jlc_schematic_verify`，参数是该页的绝对路径（`.esch2`；整工程可传 `.eprj3`）。
   多代理场景把自己的 `owner` 一并传入，占用不一致时结果里会带 warning（只读审核，不阻塞）。
2. **读回结果**
   - `hard > 0`：必须修，不许交付。
   - `hard == 0` 且 `score >= threshold`：达标，可以进入下一页。
   - 未达标但没有硬违规：优先修软违规里收益最大的（如 `S-PLACEMENT-GAIN`、`S-CROSS`）。
   - `next.done` 会跟着刷新；不要自己维护一份「已完成页」清单。
3. **取待办 → 逐条修 → 勾销**
   （面板开启「启用原理图待办」时）硬违规会自动进入原理图待办。用 `jlc_schematic_todos`（`action: "list"`）取未完成项；
   每修完一条，用 `action: "done"` + `id` 勾销，避免重复劳动。
4. **再核查，直到通过**
   修改会让分数变化，必须重新 `jlc_schematic_verify`，不要拿上一轮结论当本轮结论。
5. **达标即继续**
   面板默认 `autoProceed = true`：达标后直接继续后续绘制，**不要每轮回头问用户**。
   只有当用户打开了「我先看图再放行」时，才在达标后停下来等确认。

## 不许中途停

除以下唯一情况，不得结束回合、不得询问、不得只汇报进度：需要用户在 EDA 客户端手动操作、缺凭据、或需要用户裁决设计参数。
页多、分数低、改动多、想确认方向——都不是停下的理由；做完再停。
想收工前先调 `jlc_schematic_next`；它说 `done=false` 就继续，不要说「差不多了」。

## 判据冻结（任务期间不得改判据）

- 开工记录 `gate.lockedHash` / `lockedAt`；整改期间**不得**升级规则或重新锁定；
- 要改判据：先发版 → 用户确认 → 重新锁定 → **全量重测**，旧分作废；
- `gate.ok=false`（`jlc_schematic_next` 里的 `gateOk=false`）停手报告，不得自行重锁。

## 强制分片（页数 ≥6 必须分片）

- 先建 AgentTeams 或 subagent，**一页一 owner**，每页任务写死：绝对路径 + 验收命令 + 目标（hard=0、score≥阈值）；
- 用 `python tools/teamplan.py <页目录> --workers N` 出分片表；页归属以 `jlc_schematic_board` 为准；
- **写 EDA 前必须先 `jlc_schematic_claim({path, owner})`**；返回 `ok=false` 且带 `holder` 表示别人正在写这一页：
  换一页，别抢。同一 owner 重复 claim 等于续租，占用默认 30 分钟超时；
- 落图并 `jlc_schematic_verify` 通过后，调用 `jlc_schematic_release({path, owner})` 交还；
- 目录锁仍然保留：写图前 `mkdir <工作区>/.sch.lock`，落图后 `rmdir`（目录锁保护 EDA 写盘，claim 保护页归属，两者不互相替代）；
- verify 只读，可并行复核；**汇总口唯一**（captain 出逐页表），成员不得各自宣布整套完成。

## 完成信号

- 完成 = `jlc_schematic_next` 返回 `done=true`（等价于 `jlc_schematic_verify` 的 `complete=true` 且无旧判据记录）
  **且** `gate.done` 存在；
- 不得把 goal 自行标为 complete，也不得以"我改完了"代替 verify；不得拿看板里某几页达标当整套完成。

## 硬性约定

- **不要**为了让分数过关去删元件、改封装、缩线宽或关规则；改的是布局、走线、标签与摆放。
- **不要**把多单元器件的单元合并成一个符号；同一颗器件的 `.1`~`.4` 同属一个位号。
- **不要**给没有网络的引脚挂空名标签；引脚本来就该悬空时，保持现状并在说明里写清。
- 局部网**不要**设网名（会让 EDA 把网名渲染成文字）；确需可读性时，用短桩 + 朝外的标签。
- 报告里的收益是**理论下限**（估算，不是实测），对外表述时不要写成实测数字。

## 交付前自检

- [ ] 最后一轮 `jlc_schematic_verify` 是 `hard = 0`
- [ ] `score >= threshold`（面板里的通过分）
- [ ] `jlc_schematic_next` 返回 `done=true`
- [ ] 自己占用的页都已 `jlc_schematic_release`
- [ ] 待办里没有未完成的硬违规项
- [ ] 预览图与 EDA 里的页面一致（至少抽看一次）

## 面板

侧栏图标「嘉立创原理图」打开完整面板：分数、趋势、按页汇总、待办、预览、项目记录、导出。
Hero 区新增「并行占用」行（`N 页被占用 / 占用者`）与判据版本（`判据 v<8位hash>`），便于判断当前是否有人正在写同一工程。
输入框下方的「待办 N」按钮可展开逐条待办，再点收起。
