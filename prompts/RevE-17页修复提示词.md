# RevE 专项提示词（v0.9.2）：17 页修到全达标，未达标不得停

> 在 `Desktop/自动绘制PCB` 工作区开新会话，整段粘贴。工程：
> `E:\嘉立创文件夹\Documents\LCEDA-Pro\projects\穿针引线主控板-RevE\sch\穿针引线主控板_RevE\`

---

## 0. 目标与判据

把 RevE 全部 17 页修到：`hard = 0`、`score >= 94`、`gate.ok = true`；
**全部达标且 `gate.done` 生成，才算完成**。缺一页都不算交付。

## 1. 开工三步（顺序不可换）

1. **确认工具**：调一次 `jlc_schematic_verify`，返回必须含 `gate / progress / mustContinue`；
   没有就停手报告"插件未安装/未启用"。
2. **确认判据锁**：面板应显示「判据已锁定」；显示「判据被改动」→ 停手报告，不得自行重锁。
3. **重建基线**：17 页各 verify 一次，记录每页 `score/hard` 与 `progress.remaining`。
   工程可能正被别的会话改动，不沿用旧分数。

## 2. 逐页循环

```
while 该页 hard>0 或 score<94:
    按下面的顺序修
    jlc_schematic_verify(该页)   # 必须重新 verify，不能沿用上一轮结论
通过后才进入下一页
```

修法顺序（收益从高到低）：

1. `H-OFF-PAGE` 越页 → 元素移回图框；
2. `S-LABEL-COMP` 标签压器件 → 引脚拉 8–20 单位短桩，标签移到桩端朝外；
3. `S-LABEL-LABEL` 互压 → 留一个，另一个改短桩并反向；
4. `S-LABEL-HEAVY` 同网 ≥4 标签 → 收成一条母线 + 一个标签；
5. `S-CROSS` 交叉 → 改通道或一端改网络标签；
6. `S-PARALLEL` / `S-WIRE-CORRIDOR` / `S-MISALIGNED` / `S-GRID` → 拉间距、外移、对齐、吸栅格；
7. `S-PIN-FLOAT` → 确认是否设计 NC；漏连补线；NC 归属由用户裁决，**不得自行改 NC 配置**。

## 3. 不许中途停

除以下唯一情形，不得结束回合、不得询问、不得只汇报进度：

> 需要用户在 EDA 客户端手动操作、缺凭据、或需要用户裁决设计参数（换封装、NC 归属、电气参数）。

页多、分数低、改动多、想确认方向——都不是停下的理由。**未达标就继续。**

## 4. 判据锁与提醒

- `gate.ok = false` → 停手报告，不得自行重新锁定。
- 返回里 `mustContinue = true` 或 `reminder` 非空 → 继续修，不得收工；面板顶部红色横幅会反复提示。
- 外部看门狗：`python tools/watchdog.py --match RevE`，退出码 1 表示未完成，0 表示全达标。

## 5. 多 AI 并行（若你是其中一员）

- 一页只归一个成员；
- 写 EDA 前先 `mkdir C:/Users/方丛治/Desktop/自动绘制PCB/.rev-e.lock` 抢锁，拿不到就等（最多 10 分钟），落图后 `rmdir`；
- `jlc_schematic_verify` 不抢锁，可并行复核；
- 不与其他成员同时改同一页。

## 6. 交付

17 页表格：`页 / score / hard / soft / 是否达标 / 备注`；
报告 JSON 与预览 SVG 路径；未达标页逐条说明原因；全部达标确认 `gate.done` 存在。
