# 嘉立创EDA 专业版：程序化落图通道（EDA WRITE PATH）

> 目标：让 `schopt draw emit` 产出的 ops 真的写进工程源数据，并能证明写对了。
> 本文区分**已核实**（读源码/读接口参考，可复现）与**未实测**（需要一次真实运行）两类事实。
>
> **本会话的硬限制**：沙箱不允许 EDA 写 `C:\Users\方丛治\Documents\LCEDA-Pro\logs\warn\*.log`，
> 任何 `lceda-pro <命令>` 都会先启动整个编辑器进程 → 写日志被拒 → 弹「文件权限不足」并挂住。
> 因此 **落图链路一次都没跑过**，下文所有「实跑」步骤都留待非沙箱会话执行。

环境：`lceda-pro 4.1.126.e878aa07`（`resources/app/package.json`），pro-api `0.3.99.0eaabe05`。

---

## 1. 结论速览

| 问题 | 结论 | 证据 |
| --- | --- | --- |
| 扩展能不能注册一个 CLI 可调的函数？ | **能**：`eda.sys_ExternalApi.register(ns, apiName, callFn, help?)`，调用入口 `external.<ns>.<apiName>` | `compute api-types`：`SYS_ExternalApi` 类注释 + `register` 方法 |
| `invoke --fn` 能指定扩展里的任意函数吗？ | **不能**。`--fn` 只接受 `run`，其它值直接 `FUNCTION_NOT_FOUND` | `app.js:9097` `if((j.fn===void 0?GA:ja(j.fn))!==GA) throw … lH` |
| `--ext-uuid` 是什么？ | 沙盒的**归属 id**：沙盒对象按 uuid 缓存（`_EXTAPI_SCRIPT_SPACES_[uuid]`），`eda` 由 `new Cg(uuid)` 绑定；默认值 `eda` | `api.js:43` 沙盒映射表 + 缓存分支 |
| 扩展里 `eda.sch_*` 能直接写图吗？ | **能**：这批接口标了 `@recommendedFor cli`「直接操作工程源数据，无需前端已打开对应图页」 | `api-types.d.ts:46427-46506` |
| CLI 的 `invoke --code` 沙盒里有 `eda` 吗？ | **静态看应该有**（沙盒对象含 `eda`/`external`），但父任务实测为 `undefined` —— 见 §7 缺口 G1，**不要依赖** | `api.js:43` vs 实测 |
| 写接口的坐标字段叫什么？ | **`line`**，不是 `points`；形状=扁平 `[x1,y1,…]` 或分段扁平 | `ISCH_SourcePrimitiveWireAddOptions` |
| 写完什么时候可信？ | `ok:true` 只代表进了 Source；磁盘要等 `waitForPersistReady`，网络/DRC 还要再等约 1 秒 | `api-types.d.ts` add/removeNetLabel 注释 |
| writer 的逻辑对不对？ | **已自证**：假 `eda` 注入跑 24 项断言全过（`selftest.js`），且抓到过一个真 bug | `integration/probe/selftest.js` |
| 与编辑器的集成通不通？ | **未实测**（沙箱不能起 EDA，见文首） | 本文 §7 |

**一句话**：通道是「自己写一个扩展，用 `sys_ExternalApi.register` 暴露 `external.reveWriter.apply`，由 CLI `invoke` 触发」，
不是「CLI 里直接 `eda.sch_*`」。落地件在 `integration/rev-e-writer/`。

---

## 2. 本会话可用的查询通道（不启动编辑器）

`lceda-pro doc api` 的真实实现不是内建在 CLI 里，而是拿 `assets/pro-api/<ver>/cli.js` 以
`ELECTRON_RUN_AS_NODE=1` 起子进程（`cli-node.js` 的 `Rn()`）。由此得到两条离线通道：

**(a) 直接跑 pro-api 子 CLI**（已验证，在 shell 里可用；但**不能从 node 里 spawn**，本会话返回 `EPERM`）：

```bash
node "D:/Program Files/Jia_Li_Chuang/lceda-pro/resources/app/assets/pro-api/0.3.99.0eaabe05/cli.js" \
     help --namespace eda --class-name SCH_SourcePrimitiveWire --method-name add
```

**(b) 纯进程内读 schema**（`integration/probe/query-api.js`，零子进程，任何会话都能用）：

```bash
node integration/probe/query-api.js list                          # 723 个 $defs 的名字
node integration/probe/query-api.js class ISCH_SourcePrimitiveWireAddOptions
node integration/probe/query-api.js method SCH_SourcePrimitiveWire add
node integration/probe/query-api.js search netlabel
```

(b) 的数据源是 `api-types.schema.json`，与 `doc api` 同源：每个方法带 `x-itemType:"method"`、
`$comment`、`$ref` 参数、`returns`、`x-remarks`；`allOf` 里的 `required` 也能解析出来
（例：`wire.add` 的 options 由 `ISCH_SourceIdentity` + `{required:["line"]}` 组成，`net` 可选）。

注意：`lceda-pro doc api --search <kw>` 的 `--search` **不在** pro-api 子 CLI 里（它只有
`--namespace/--class-name/--method-name`），`--search` 是外层 CLI 读同一份 schema 做的，
所以离线通道用 `query-api.js search` 代替。

**其它会启动编辑器的命令在本会话一律不可用**：`--help`、`doc --help`、`functions`、`doc external`。
（实测：`--help`/`doc --help`/`functions` 均在 25–60s 后超时，并生成 `%LOCALAPPDATA%\LCEDA-Pro\window-state.json`，
即真的拉起了窗口。切勿在沙箱会话里试第二次。）

---

## 3. 扩展注册机制（已核实）

### 3.1 扩展 = 一个目录 + `extension.json`

官方内建扩展 `eext-common` 的清单就是活样本
（`resources/app/assets/eext-common/0.1.32.20ef7394/extension.json`）：

```json
{
  "name": "eext-common",
  "uuid": "builtin64cb04221b36f19b0d39f468a",
  "displayName": "Common Extension",
  "version": "0.1.32",
  "publisher": "Official",
  "activationEvents": { "onStartupFinished": true, "onLogged": true },
  "entry": "js/index.js",
  "headerMenus": { "pcbView": [ { "id": …, "menuItems": [ { "registerFn": "initRaytracer" } ] } ] },
  "files": { "/js/index.js": "013a61cec4de84f33dccd532b8799128" },
  "innerSign": "<已遮罩>"
}
```

要点：

- `entry` 指向入口 JS；`files` 是「虚拟路径 → md5」，安装器据此校验完整性 → **改完 JS 必须重算 md5**。
- `uuid` 是扩展身份；`builtin` 前缀有特殊语义（沙盒里 `isBuiltin` 分支）。
- `innerSign` 字段存在于官方扩展；**第三方扩展是否必需、格式如何，未核实**（G3）。
- 另一个样本 `pro-api/0.3.99…/extension.json` 用 `services: { default:["/api.js"], sch:["/api.js"], pcb:[…] }`
  声明按编辑器上下文加载的脚本 —— 说明清单还支持 `services` 分域装载（我们的 writer 只用 `entry` 即可）。

### 3.2 注册一个可被外部调用的函数

```js
eda.sys_ExternalApi.register(
  'reveWriter',                      // namespace
  'apply',                           // apiName
  async (input) => { … },            // callFn
  { title, description, params:[…], returns:{…} }   // help 元数据（喂给 doc external）
);
// 调用：external.reveWriter.apply(input)
```

- 类注释原文：「提供扩展注入自己开发的上层接口的能力，供其他扩展、独立脚本与 runApi 调用」
  「调用入口为沙盒内的 `external` 对象（Proxy 动态调用），注册/注销统一通过 `register`/`unregister`」。
- 冲突处理：同名接口多个扩展注册时输出告警，调用走**最早注册**的那个。
- 生命周期：扩展卸载自动注销。
- `external` 在沙盒里是 `new Proxy({}, …)`（`api.js` 的 `NH`），所以「没注册就去点」不会早抛，而是调用时报错。

### 3.3 CLI → 扩展 的真实链路

```
lceda-pro invoke --code-file X --ext-uuid U
  └ app.js 桥接层 Ce(): 校验 code 非空、fn 必须是 "run"、extUuid 默认 "eda"   (app.js:9097)
      └ 转发给渲染进程 window._EXTAPI_CLI_COMMAND_SPACE_.run(code, U)        (api.js:43)
          └ hc(code): 把 code 包成 `with (sandbox) { <code> }` 再 new AsyncFunction  (api.js:41)
              └ fc(fn, U): 按 U 复用/新建沙盒 → 调 fn(proxy(sandbox))
```

`with (sandbox)` + Proxy 的三个行为（`api.js:41`）决定了脚本能看到什么：

- `has` → `o in sandbox`：**键不存在就落到外层作用域**，于是 `lceda`/`api`/`editor` 这类名字自然是 `undefined`；
- `get/set/delete`：**所有下划线开头的键都被隐藏**（`__CLI__`、`_EXTAPI_*` 不可枚举/不可写）；
- 黑名单 `zH = {__proto__, eval, Function, globalThis, top, parent, frames, window, opener}` 全部屏蔽。

因此：`__CLI__` 是由 CLI 在脚本开头用 `const __CLI__ = {...}` 注入的**局部量**，不是沙盒属性（这也是
`console.log` 取不到输出的原因：脚本的返回值才是回传通道，`--fn run` 的返回值按 JSON 回给 `invoke`）。

---

## 4. 写接口精确契约（全部来自 `doc api`，已核实）

所有源数据接口**没有「当前图页」隐式上下文**，每次都带三段标识：

```json
{ "projectId": "工程 UUID", "schematicName": "工程内唯一的原理图名", "pageName": "该原理图内唯一的图页名" }
```

### 4.1 `eda.sch_SourcePrimitiveWire.add(options)`

`api-types.d.ts:46427`（类）/ `:46475`（方法）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `projectId` / `schematicName` / `pageName` | string | ✅ | 见上 |
| `line` | `Array<number>` \| `Array<Array<number>>` | ✅ | **折线点序列**：扁平 `[x1,y1,x2,y2,…]` 或分段扁平 `[[x1,y1,x2,y2],[…]]` |
| `net` | string | ❌ | 传了才写网络名（落在首段中点，竖直导线旋转 90°，自动转大写） |

返回 `{ ok:true, value:{ primitiveId, net } }` / `{ ok:false, error:{ code, message } }`。

**写入语义（务必读）**：

- 逐段**原样写入**，不合并、不吸附、不改已有图元；共线中间点保留；零长度线段跳过。
- 每次调用创建一个**新导线组**，`primitiveId` = 组 id。
- **连通由调用方保证**：端点坐标必须完全一致才能接上；T 型必须先拆原线；引脚/连接点必须作为线段端点，穿过不算连通；交叉默认不连通。
- 相邻两点必须水平或垂直，斜线段返回 `WIRE_GEOMETRY_INVALID`。
- add since v4.1.83；坐标单位 10mil（100 ≈ 25.4mm）。

### 4.2 `eda.sch_SourcePrimitiveAttribute.addNetLabel(options)`

`api-types.d.ts:45405`（类）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| 三段标识 | string | ✅ | |
| `net` | string | ✅ | 网络名 |
| `x` / `y` | number | ✅ | 标签锚点 |
| `rotation` | number | ❌ | 缺省 `0` |
| `mirror` | boolean | ❌ | 缺省 `false` |

### 4.3 `eda.sch_SourcePrimitiveAttribute.removeNetLabel(options)`

参数类型是 `ISCH_SourcePrimitiveAttributeUpdateNetLabelOptions`，但其 `required` 只有 **`primitiveId`**
（注释：「仅使用其目标标识与 `primitiveId`」）。`primitiveId` = 网络标签图元 id。

> schopt 的标签 id 形如 `nl:<attrId>`，调用前必须去掉前缀。

### 4.4 `eda.sch_SourceDocument.waitForPersistReady(options)`

`api-types.d.ts:44770`（类），beta，ADD since v4.1.106。

```js
{ projectId: string, docIds?: string[], timeoutMs?: number }   // timeoutMs 缺省 30000，上限 120000
```

- 完成 = 目标文档 `pendingDocs` 为空 **且** `pendingManifest === false`。
- 失败三态：`PERSIST_TIMEOUT`（可重试，加大 timeoutMs）、`PERSIST_FAILED`（真故障，重试通常无效）、`INTERNAL_ERROR`。
- 云端（非 folder）工程返回 `{ notApplicable:true }`，**属成功**，不要当失败重试。

### 4.5 返回值判定

所有写接口返回 `{ ok:true, value:T } | { ok:false, error:{ code, message } }`，
**不抛异常**。`r.ok` 只表示「进了 Source」，网表/DRC/区域查询异步刷新，约 1 秒后才读得到新值。

### 4.6 坐标 / Y 轴（**唯一的判断题**）

- schopt 解析 `.esch2` 时读的是 `LINE.startX/startY/endX/endY` **原值，不取反**（`schopt/easyeda.py:727-751`）；
  实测文件里 `startY:-253.5`、记录带 `"yAxisDirection":"up"`。
- `wire.add` 注释：「每条线段按入参坐标写入（**仅做 API 与源码之间的 Y 轴方向换算**）」——
  说明 API 入参是**画布坐标**，与源码坐标差一个 Y 方向。
- 推论：把文件坐标喂给 API 前应取反（`writer` 的 `ySign=-1` 默认值即此）。
- **但这只是推论**：静态证据不能排除「API 的换算就是恒等」。首跑必须用 `dryRun` 看 `sent[].options.line`，
  再写一条线用 `verify-write.js --wire` 回读磁盘确认位置没镜像。**判断错会整页镜像偏移，备份工程可整目录还原。**

---

## 5. 验证命令（两级）

### 5.1 离线（本会话已跑通）

```bash
# 接口契约
node integration/probe/query-api.js method SCH_SourcePrimitiveWire add

# 生成代码的静态体检（挡住错字段名/错命名空间/乱传 net）
node integration/probe/emit-check.js out/fixer2/SCH10_apply_f2.js

# writer 纯逻辑自测（假 eda 注入，不碰编辑器）：24 项断言
node integration/probe/selftest.js

# 现有计划里要删的标签，在当前磁盘上是否真的存在
node integration/probe/verify-write.js "archive/probe/revE-backup/sch/穿针引线主控板_RevE/SCH10_ToF_电平.esch2" \
     --label-gone nl:a2598cc546194137
```

`selftest.js` 本次结果：**24/24 PASS**。覆盖点对数组摊平、`ySign` 两种取值、`net` 门控、
`nl:` 前缀剥离、`addNetLabel` 的 Y 翻转、每次调用都带三段标识、执行顺序（线→删→加→落盘）、
单条失败不中断且累积 `error.code`、`dryRun` 零写入、`spine+drops` 展开。
它在自测中抓到并修掉了一个真 bug：**只有一个点的「线」原本会被当合法请求发出去**（API 会跳过零长度线段，
表现为「ok 但页面无变化」），现在直接拒并记 `BAD_LINE`。

`emit-check.js` 对 `out/fixer2/SCH10_apply_f2.js` 的实跑结果（本次）：

```
verdict=FAIL  hard=3  soft=1  ops=28  wireShapes={pairs:24}
E1 用了 points 字段（应为 line）
E2 调 lceda.sch_*（应为 eda.sch_*）
E4 无条件传 net: op.net || ''
E7 24 段线是点对数组，需摊平
```

### 5.2 实跑（**必须在非沙箱会话**）

```bash
# 0) 只用备份工程
BK="archive/probe/revE-backup/穿针引线主控板-RevE.eprj3"

# 1) 开无头会话（返回 sessionId）
lceda-pro open --headless true --path "$BK"

# 2) 扩展是否装上、external 是否注册成功
lceda-pro functions --session <id>
lceda-pro doc external --session <id>

# 3) 干跑：只回显将发出的 options，不写盘
node integration/probe/make-call.js out/fixer2/SCH10_apply_f2.js \
     --project "<工程uuid>" --schematic "穿针引线主控板_RevE" --page "SCH10_ToF_电平" \
     --first 1 --dry-run --out out/edaprobe/call-1wire.js
lceda-pro invoke --session <id> --code-file out/edaprobe/call-1wire.js

# 4) 真写一条线（去掉 --dry-run）
node integration/probe/make-call.js … --first 1 --no-dry-run --out out/edaprobe/call-1write.js
lceda-pro invoke --session <id> --code-file out/edaprobe/call-1write.js

# 5) 磁盘回读（唯一验收判据）
node integration/probe/verify-write.js "<备份>/sch/穿针引线主控板_RevE/SCH10_ToF_电平.esch2" \
     --wire <x1,y1,x2,y2> --label-gone nl:<id>

# 6) 关会话（批量循环必须 --destroy，否则每次泄漏一个窗口）
lceda-pro session close --session <id> --destroy
```

---

## 6. 失败模式

| # | 现象 | 根因 | 处置 |
| --- | --- | --- | --- |
| F1 | `wire.add` 返回 `ok:true` 但页面上什么都没有 | 传了 `[[x,y],[x,y]]` 点对数组：被当成「每段只有 2 个数 = 零长度线段」逐个跳过 | 摊平成 `[x1,y1,x2,y2]` |
| F2 | `ok:false` `code` 缺字段/无此字段 | 用了 `points` 而非 `line` | 见 E1 |
| F3 | `WIRE_GEOMETRY_INVALID` | 有斜线段 | 计划阶段就只出正交折线 |
| F4 | `ok:true` 但线没接上任何东西 | 端点坐标差一点；接口不吸附 | 端点取引脚/导线端点的精确坐标 |
| F5 | T 型处显示灰色未连接点、DRC 报 `SHOWFLOATING/SHOWDANDLING` | junction 是派生标记：该点需 ≥3 条 LINE 端点（无引脚时） | 先把原线在该点拆成两段，再让新线端点落在拆分点 |
| F6 | `removeNetLabel` 报找不到标签 | 计划里的 `nl:<id>` 是旧状态（本次实测：27 个 id 在备份工程 337 个 NET 标签里**一个都不存在**） | 跑前用 `verify-write.js --label-gone` 逐条核；id 必须来自同一份磁盘快照 |
| F7 | `invoke` 返回 `{fatal:…}` / `RESULT_NOT_SERIALIZABLE` | 返回值里有函数/循环引用/BigInt | 只回传普通 JSON |
| F8 | `invoke` 报 `command-space not ready in render after Nms` | pro-api 没在窗口上挂出 `_EXTAPI_CLI_COMMAND_SPACE_`（窗口还在初始化/扩展报错） | 等页面 ready 重试；先查扩展控制台错误 |
| F9 | 脚本里 `eda`/`external` 为 `undefined` | 当前沙盒没有该键（§7 G1） | 改走 `external.reveWriter.apply`，或把逻辑整体放进扩展 |
| F10 | `PERSIST_TIMEOUT` | 落盘队列没排空 | 加大 `timeoutMs`（上限 120000）后重试；`PERSIST_FAILED` 则不要重试 |

---

## 7. 未确认的缺口（必须如实交接）

| # | 缺口 | 影响 | 怎么确认 |
| --- | --- | --- | --- |
| G1 | **CLI `invoke --code` 沙盒里 `eda` 是否存在**：静态代码显示沙盒对象含 `eda`/`external`（`api.js:43`），但父任务实测 `lceda`/`eda`/`api`/`editor` 全 `undefined`。两者矛盾，可能是那次运行的 extUuid/加载时序不同 | 决定「能不能省掉扩展、直接 CLI 里调 `eda.sch_*`」 | 正常会话里 `invoke --code 'return {eda:typeof eda, ext:typeof external, keys:Object.keys(external||{})}'` |
| G2 | **扩展安装目录与装载方式**：`Documents\LCEDA-Pro` 下无 `extensions` 目录，配置里也没有扩展路径；装载逻辑不在 `app.js`，在渲染层 bundle 里（未定位） | 决定 writer 怎么被装上 | GUI 里装一个任意扩展后，找新增目录 / 看 `database/web.db` |
| G3 | **`innerSign` 是否必需**：官方扩展有，第三方手写目录是否被拒未知 | 手写目录可能装不进 | 装一次看是否报签名错误 |
| G4 | **Y 轴换算方向**：见 §4.6，静态只能给推论 | 方向错 → 整页镜像 | 干跑 + 单线回读 |
| G5 | **`doc external` 输出的 group/interface 命名**是否就是 `register` 的 ns/apiName | 影响自动化发现函数 | 装上扩展后跑 `lceda-pro doc external --session <id>` |
| G6 | **同一工程多处 uuid 的来源**：`projectId` 从哪取（工程文件 `DOCHEAD` 里是 doc uuid，工程 uuid 另算） | 三段标识填错 → 找不到目标 | `lceda-pro doc api --class-name DMT_Project --method-name list` 之类；或写一个返回 `eda.dmt_Project.list()` 的探针 |

---

## 8. `schopt draw emit` 的最小改造点（**未改源码，仅列补丁点**）

位置：`schopt/cli.py:252` `_draw_emit()`，其产物模板见 `out/fixer2/SCH10_apply_f2.js`。

| # | 现状 | 改成 | 原因 |
| --- | --- | --- | --- |
| P1 | `wire.add({...H, net: op.wire_named ? (op.net||'') : '', points: pts})` | `line: flatten(pts)`，`net` **仅在 `op.wire_named===true` 时出现该键** | 字段名错（`points`→`line`）；点对数组要摊平；无条件传 `net:''` 会把空网络名写进导线 |
| P2 | `lceda.sch_SourcePrimitiveWire` | `eda.sch_SourcePrimitiveWire`，或整体改调 `external.reveWriter.apply(H+ops)` | 编辑器/沙盒里的全局是 `eda`，不是 `lceda` |
| P3 | 逐次 `if (r && r.ok)` 计成功 | 保留，但把 `r.error.code/message` 落进 `errors[]` | 写接口失败不抛异常，只有 `ok:false` |
| P4 | `main().then(o=>console.log(...))` | `return await main()`（脚本本身就是 async 函数体） | `console.log` 取不到；返回值才是 `invoke` 的回传通道 |
| P5 | 直接发 ops | 发前先校验每条 `delete_labels[].id` 在当前磁盘存在，不存在就跳过并记 `STALE_ID` | 实测 27/27 全 stale（见 F6） |
| P6 | 无干跑 | 加 `--dry-run`（默认开），产物只回显 options | Y 轴方向未定（G4），首跑必须先看后写 |
| P7 | 无坐标规整 | 加 `flattenPoints()`，并断言「相邻点水平或垂直」，斜线在 emit 阶段就报错 | 否则到 API 才 `WIRE_GEOMETRY_INVALID` |

优先级：**P1+P2 是阻断级**（不改则一条线也写不进去），P4 是回执级（否则拿不到结果），P5/P6 是安全级。

---

## 9. 证据索引

| 事实 | 位置 |
| --- | --- |
| 写接口类与方法签名 | `…/assets/pro-api/0.3.99.0eaabe05/api-types.d.ts:46427`（Wire）、`:46475`（add）、`:45405`（Attribute）、`:44770`（SourceDocument） |
| `options` 字段表 | `node …/cli.js help --namespace eda --class-name ISCH_SourcePrimitiveWireAddOptions`（同法查其余） |
| `sys_ExternalApi.register` 语义与示例 | `node …/cli.js help --namespace eda --class-name SYS_ExternalApi` / `--method-name register` |
| `--fn` 只允许 `run` | `resources/app/app.js:9097`（`Ce()`）；错误码常量 `app.js:9000` |
| 沙盒构造 / `with(sandbox)` / 黑名单 | `…/assets/pro-api/0.3.99.0eaabe05/api.js:41`、`:43` |
| CLI 命令定义（invoke/functions/doc） | `resources/app/cli-node.js:8805` |
| 扩展清单样本 | `…/assets/eext-common/0.1.32.20ef7394/extension.json`、`…/pro-api/0.3.99.0eaabe05/extension.json` |
| schopt 读文件不取反 Y | `schopt/easyeda.py:727-751` |
| 现有 emit 产物 | `out/fixer2/SCH10_apply_f2.js` |
| 落图扩展实现 | `integration/rev-e-writer/js/index.js`、`extension.json` |

---

## 10. 需要在正常权限会话里执行的命令清单（交接用）

```bash
# A. 判 G1：CLI 沙盒里到底有什么
lceda-pro open --headless true --path "C:/…/archive/probe/revE-backup/穿针引线主控板-RevE.eprj3"
lceda-pro invoke --session <id> --code "return {eda: typeof eda, ext: typeof external, sch: typeof (typeof eda!=='undefined' && eda.sch_SourcePrimitiveWire)};"
lceda-pro session close --session <id> --destroy

# B. 判 G2/G3/G5：装扩展后
lceda-pro functions --session <id>
lceda-pro doc external --session <id>

# C. 判 G4：干跑一条线，比对 line 与文件 startY
node integration/probe/make-call.js out/fixer2/SCH10_apply_f2.js --project "<uuid>" \
     --schematic "穿针引线主控板_RevE" --page "SCH10_ToF_电平" --first 1 --dry-run --out out/edaprobe/call-1wire.js
lceda-pro invoke --session <id> --code-file out/edaprobe/call-1wire.js

# D. 单线真写 + 磁盘回读
node integration/probe/make-call.js … --first 1 --no-dry-run --out out/edaprobe/call-1write.js
lceda-pro invoke --session <id> --code-file out/edaprobe/call-1write.js
node integration/probe/verify-write.js "<备份>/sch/穿针引线主控板_RevE/SCH10_ToF_电平.esch2" --wire <x1,y1,x2,y2>
```

跑通 D 之后，才谈「整份 ops 落图」和「改 E: 正式工程」。
**在 D 通过之前，`draw emit` 的产物不可用于正式工程。**
