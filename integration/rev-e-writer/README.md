# rev-e-writer —— 落图扩展（未实测）

把 `schopt draw` 计划里的 `ops` 真正写进工程源数据。对外只暴露一个接口：

```
external.reveWriter.apply({ projectId, schematicName, pageName, ops, ySign?, dryRun?, persistTimeoutMs? })
```

> **状态：契约已静态核实，运行未实测。**
> 本会话所在沙箱不允许 EDA 写 `Documents/LCEDA-Pro/logs`，任何 `lceda-pro <cmd>` 都会拉编辑器并卡住/弹「文件权限不足」，
> 因此落图链路（扩展装载 → external 调用 → 写接口 → 回读）**一次都没跑过**。
> 已确认与未确认的边界见 [`../../docs/EDA-WRITE-PATH.md`](../../docs/EDA-WRITE-PATH.md)。

## 目录

```
integration/rev-e-writer/
├── extension.json        # 扩展清单（entry / activationEvents / files 哈希）
└── js/index.js           # 入口：eda.sys_ExternalApi.register('reveWriter','apply',…)
```

`extension.json` 的 `files` 里是 `js/index.js` 的 md5（`2dd479e1…`）。**改完 index.js 必须重算**：

```bash
node -e 'console.log(require("crypto").createHash("md5").update(require("fs").readFileSync("integration/rev-e-writer/js/index.js")).digest("hex"))'
```

## ops 契约（与 `schopt draw emit` 的产物对齐）

| op 字段 | 含义 | writer 行为 |
| --- | --- | --- |
| `wire` | 一段线，`[[x,y],[x,y],…]` | 摊平成 `line:[x,y,…]` 后 `sch_SourcePrimitiveWire.add` |
| `spine` + `drops[]` | 主干 + 支线 | 逐段 add |
| `net` + `wire_named` | 网络名 | **仅当 `wire_named === true`** 才传 `net`；否则不传该键 |
| `delete_labels[]` / `delete_label` | `{id:"nl:…"}` | `removeNetLabel({primitiveId})`（自动去 `nl:` 前缀） |
| `label` | `{net,x,y,rotation?,mirror?}` | `addNetLabel` |
| 结束时 | — | `sch_SourceDocument.waitForPersistReady({projectId,timeoutMs})` |

每个 op 内部顺序固定：**先 wire → 再删标签 → 再加标签**（与计划注释「先画 wire，再删该标签」一致）。

返回：

```json
{ "ok": true, "ySignUsed": -1, "wires": 24, "labelsAdded": 0, "labelsRemoved": 27,
  "errors": [], "persist": { "ok": true, "value": null } }
```

`dryRun: true` 时**不碰 Source**，只把将要发出的每个 `options` 原样放进 `sent[]`，用于首跑核对坐标方向。

## 为什么写动作在扩展里而不是 CLI `invoke --code` 里

CLI 的脚本沙盒是 `with (sandbox) { … }`，里面有什么取决于 pro-api 当次构造的沙盒对象；
扩展（编辑器内的 iframe 上下文）里 `eda` 是**确定存在**的全局。
把写逻辑放进扩展、由 CLI 通过 `external.reveWriter.apply` 触发，只需要 `external` 在沙盒里可达，
比要求 `eda.sch_*` 在 CLI 沙盒里可达要稳。

## 首次实测（必须在非沙箱会话）

1. **确认工程/图页名**：`schematicName` = `穿针引线主控板_RevE`，`pageName` = `SCH10_ToF_电平`（来自 emit 的 H）。
2. **装扩展**：编辑器 → 设置/扩展 → 导入本地扩展 → 指向 `integration/rev-e-writer/`（或先打包成 zip）。
   清单里 `uuid` 暂填 `revewriter0001`，若管理器要求重新分配 uuid，以分配值为准。
3. **装上了先验通道**（不写盘）：
   ```bash
   lceda-pro open --headless true --path "<备份工程>/穿针引线主控板-RevE.eprj3"
   lceda-pro functions --session <id>                       # 应能看到 rev-e-writer
   lceda-pro doc external --session <id>                    # 应能看到 namespace reveWriter / apiName apply
   ```
4. **干跑**（仍不写盘）——先只取 1 条 op 生成调用文件再喂给 CLI：
   ```bash
   node integration/probe/make-call.js out/fixer2/SCH10_apply_f2.js \
        --project "<工程uuid>" --schematic "穿针引线主控板_RevE" --page "SCH10_ToF_电平" \
        --first 1 --dry-run --out out/edaprobe/call-1wire.js
   lceda-pro invoke --session <id> --code-file out/edaprobe/call-1wire.js
   ```
   核对返回里 `sent[].options.line` 的 Y 符号与文件里 `startY` 的符号关系 —— **这是唯一需要人判断的一步**。
   （`make-call.js` 默认 dry-run；真写必须显式加 `--no-dry-run`。）
5. **单步实测**：同一条 op 去掉 `--dry-run` 真写，再
   ```bash
   node integration/probe/verify-write.js "<备份工程>/sch/…/SCH10_ToF_电平.esch2" --wire x1,y1,x2,y2
   ```
   磁盘回读通过后才跑整份 ops。
6. **失败即停**：备份工程可整目录还原；**绝不先动 E: 正式工程**。

## 已知坑

- **旧计划的标签 id 与备份工程不一致**：`out/fixer2/SCH10_apply_f2.js` 的 27 个删除 id 在 `archive/probe/revE-backup/`
  全工程（337 个 NET 标签）里**一个都不存在**——该计划是对着正式工程生成的。在备份上跑会得到 27 条
  `LABEL_NOT_FOUND`，属**预期**，不是 writer 缺陷。跑之前用 `verify-write.js --label-gone` 逐条核。
- **点对数组不能直接塞给 `line`**：`line` 接受扁平 `[x1,y1,x2,y2,…]` 或分段扁平，`[[x,y],[x,y]]` 会被按零长度线段跳过
  （见 `docs/EDA-WRITE-PATH.md` 失败模式 F1）。
- **不要用 `points`**：那是 `_draw_emit` 的错字段名。
