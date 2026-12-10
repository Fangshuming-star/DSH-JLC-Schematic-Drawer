# 在嘉立创EDA专业版里真正落一张图（已验证）

本目录是**本机实测通过**的最小可复现流程：从零建工程 → 建原理图页 → 放 3 个器件 →
按引脚连接点画 4 条导线 → 落盘 → 用 schopt 回读审核，结果 **PASS 100 分**。

- 客户端：JLCEDA Pro `4.1.126.e878aa07`（`lceda-pro.exe`）
- 会话：`open --headless true` 开隐藏窗口，不动用户已开的 GUI
- 落盘格式：`eprj3`（半离线模式默认），路径
  `E:\嘉立创文件夹\Documents\LCEDA-Pro\projects\<工程名>\`

## 三步

```bash
EXE="/d/Program Files/Jia_Li_Chuang/lceda-pro/lceda-pro.exe"

# 1) 开 headless 会话（返回 sessionId）
"$EXE" open --headless true
# {"ok":true,"value":{"sessionId":"8fe6ed03-...","headless":true}}

# 2) 建工程 + 原理图页 + 放器件，回读 projectId / schematicName / pageName / 引脚几何
"$EXE" invoke --session 8fe6ed03-... --code-file examples/eda/draw_phase1.js

# 3) 用上一步的 projectId 画导线
"$EXE" invoke --session 8fe6ed03-... --code-file examples/eda/draw_phase2.js \
  --args '{"projectId":"5fe0e533...","schematicName":"分压电路","pageName":"P1"}'

# 4) 回读审核（schopt 直接读 eprj3 里的 .esch2）
python -m schopt verify \
  "E:/嘉立创文件夹/Documents/LCEDA-Pro/projects/schopt-demo-mxg5wwli/sch/分压电路/P1.esch2" \
  -o out/eda_drawn.report.json --svg out/eda_drawn.svg

# 5) 收尾：关会话、停后台服务
"$EXE" session close <sessionId>
"$EXE" stop
```

## 本机确认过的 API（4.1.126）

| 用途 | 调用 | 关键参数 |
| --- | --- | --- |
| 建工程 | `eda.dmt_Project.createProject(friendlyName, name, teamUuid, folderUuid, desc)` | 创建后**不初始化任何文档** |
| 设为当前工程 | `eda.dmt_Project.openProject(projectId)` | `createSchematic` 只作用于当前工程，**必须先 open** |
| 等工程树 | `eda.dmt_Project.waitForReady()` | 返回 boolean |
| 建原理图 | `eda.dmt_Schematic.createSchematic()` | 返回 uuid，**自带图页 P1** |
| 查图页名 | `eda.dmt_Schematic.getSchematicInfo(uuid)` | `info.name`、`info.page[].name` |
| 搜器件 | `eda.lib_Device.search(key, libraryUuid?, classification?, symbolType?, 10, 1)` | 返回项含 `name/uuid/libraryUuid/symbol` |
| 符号几何 | `eda.lib_Symbol.getGeometry(symbolUuid, libraryUuid)` | 返回 `bodyBBox/fullBBox/pins[]`（引脚 `x,y` 是连接点） |
| 放器件 | `eda.sch_SourcePrimitiveComponent.add({projectId, schematicName, pageName, libraryUuid, name, x, y, designator})` | `x/y` 是**锚点**，不是外形中心 |
| 画导线 | `eda.sch_SourcePrimitiveWire.add({projectId, schematicName, pageName, line:[[x,y],...], net})` | Source 接口不存在「当前图页」，三段必须带全 |
| 等落盘 | `eda.sch_SourceDocument.waitForPersistReady({projectId})` | 少 `projectId` 报 `PARAM_REQUIRED` |

## 两个坑（都是实测踩到的）

1. **必须完全访问**：`lceda-pro.exe` 启动时要写
   `%USERPROFILE%\Documents\LCEDA-Pro\logs\...`；沙箱只读会让它弹「文件权限不足 EPERM」。
   另外客户端把 stdout 绑在控制台上，**PowerShell 捕获不到**（官方帮助也这么写），
   用重定向到文件或 bash 管道。
2. **`--help` 不是命令**：`lceda-pro --help` 会走 GUI 路径（无输出、可能挂住）；
   命令是 `open / invoke / doc / functions / session / format / stop / doctor`。

## 这张图的内容

| 位号 | 器件 | 锚点 |
| --- | --- | --- |
| R1 | `0603WAF1002T5E`（10k 0603，C25804） | (120, -100) |
| R2 | 同上 | (120, -180) |
| C1 | `CC0603KRX7R9BB104`（100nF 0603，C14663） | (240, -100) |

网络：`MID`（R1.1–R2.1，并分支到 C1.1）、`GND`（R2.2–C1.2）、`VIN`（R1.2 引出）。
schopt 回读：器件 4（含 1 个图框符号）、引脚 6、导线 4（6 段）、网络 3、未连接 0、
硬违规 0、软违规 0、**PASS 100.0**。

## 工程最终结构（2026-12-09 收尾后）

```
schopt-demo-mxg5wwli
└─ Board1
   └─ 分压电路 / P1     ← 唯一原理图，挂在本板；3 器件 + 4 导线，PASS 100
```

原先客户端自动生成的空 `Schematic1_1` 与游离的 `Schematic1` 已删除；改名后 API 回读可能短暂显示旧名，
以磁盘目录名 `sch/分压电路/` 为准。
