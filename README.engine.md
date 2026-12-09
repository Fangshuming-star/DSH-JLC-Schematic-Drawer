# 原理图绘制反复核查器（schopt）

把「AI 画的原理图」变成可核查、可回读、可交给上游 AI 修的工程对象。

它做三件事：

1. **审图**：直接读嘉立创EDA专业版工程（`.epro2` / `.epru` / `.esch2` / `.eprj3` 目录），
   重建器件主体、引脚、导线、网络标签的真实几何，按硬/软两层规则出报告；
2. **规划**：从模块规格（器件 + 引脚 + 网络）直接排布局、放标签、走正交线，
   生成 `layout_manifest.json` 再交给执行层去画；
3. **给出写计划**：把清单翻成与 API 无关的写操作序列（`writeplan.json`）+ 编辑器脚本骨架，
   避免「猜 API 签名 → 静默画错」。

> 定位：**校验器 + 报错器 + 建议器**。不自动改图——错报回传上游 AI，由它优化后重来。

## 实测（本机真实工程，非构造样例）

`testdata/drv8701e.epru`（DRV8701E 电机驱动板原理图 P1）逐项回读结果：

| 项目 | 数值 |
| --- | --- |
| 器件 / 引脚 | 62 / 190（未连接 14） |
| 导线 / 线段 | 116 / 192 |
| 网络标签 | 35 |
| 网络 / 功能岛 | 57 / 4 |
| 坐标变换回验（引脚落在导线端点上） | **83.2%**（其余为悬空脚与零长度占位） |
| 硬违规 | 1 处：`H-WIRE-BODY`，导线 `e5108#2` 穿过 `SW1` 主体 5.5 单位 |
| 软违规 | 33 处（交叉 23、拐角 61、未连接脚 14、轻微压边等） |
| 判定 | FAIL，56.8 分 |

### 在嘉立创里真画了一张（写入通道已验证）

用 `lceda-pro open --headless true` + `invoke --code-file`，在客户端 `4.1.126` 上实际做了：
建工程 → 建原理图页 → 放 3 个器件（10k×2 + 100nF）→ 按回读的引脚连接点画 4 条导线 → 强制落盘，
再用本工具回读 `.esch2` 复核：

| 项目 | 数值 |
| --- | --- |
| 器件 / 引脚 | 4（含 1 个图框符号）/ 6，未连接 0 |
| 导线 / 网络 | 4（6 段）/ 3（MID、GND、VIN） |
| 判定 | **PASS 100.0**（硬 0、软 0） |

![在嘉立创EDA里画出的分压电路](out/eda_drawn_crop.png)

工程留在 `E:\嘉立创文件夹\Documents\LCEDA-Pro\projects\schopt-demo-mxg5wwli`，可用 GUI 直接打开；
工程里只有一张原理图 `分压电路`（已挂到板级下），自动生成的空图与游离副本已清理。
完整命令与逐条确认过的 API 签名见 [examples/eda/README.md](examples/eda/README.md)。


同一套代码对 `examples/buck_5v.json`（Buck 5V + LDO 3V3 两个模块、11 器件）做规划：
11 器件全部无主体重叠、29 个引脚全部连通、**标签只用 6 个**（两个模块各一个 GND/5V 标签 + BOOT/EN），
硬违规 0，判定 **PASS 86.5**。

## 安装与运行

零第三方依赖，Python ≥ 3.10。

```bash
# 直接跑（仓库根目录）
python -m schopt --help

# 或安装成命令
pip install -e .
schopt --help
```

## 快速开始

```bash
# 0) 先看文件里有什么（未知格式先跑这个）
python -m schopt probe  my.epro2

# 1) 导入成清单（坐标单位 10 mil）
python -m schopt import my.epro2 -o out/my.manifest.json

# 2) 审核：人读摘要 + JSON 报告 + SVG 预览
python -m schopt verify out/my.manifest.json -o out/my.report.json --svg out/my.svg
#    PASS 退出码 0，FAIL 退出码 1（可接 CI / 上游 AI 的闸门）

# 3a) 让它「一次画对」：从模块规格规划
python -m schopt plan examples/buck_5v.json -o out/buck.manifest.json --svg out/buck.svg

# 3b) 生成执行层用的写计划 + 脚本骨架
python -m schopt apply out/buck.manifest.json --out out/buck.writeplan.json --emit-js out/buck.place.js

# 4) 用一批真实工程校准阈值，再带着 profile 审
python -m schopt calibrate testdata/*.epru -o out/profile.json
python -m schopt verify out/my.manifest.json --profile out/profile.json
```

## 命令一览

| 命令 | 作用 |
| --- | --- |
| `probe <path>` | 打印文档类型、记录数，用于确认是不是可读的专业版工程 |
| `import <path> -o m.json` | 工程 → 清单（含器件主体、引脚绝对坐标、导线折线、标签矩形、网络表） |
| `verify <m.json\|工程>` | 跑全部规则；`--svg` 出预览，`--profile` 用校准阈值，`--json` 出机器报告 |
| `plan <spec.json>` | 规格 → 清单（布局 / 标签 / 布线），并立刻自审一遍 |
| `render <m.json> -o x.svg` | 只出预览图 |
| `calibrate <paths...> -o p.json` | 统计指标分位数，生成阈值 profile |
| `apply <m.json>` | 生成 `writeplan.json`；`--emit-js` 出脚本骨架；`--env` 自检 CLI |
| `env` | 找 `lceda-pro` / `easyeda-pro` 并尝试读版本与命令列表 |

## 判定口径

- **硬违规**（必须修，直接 FAIL）：器件主体重叠、导线穿过他人主体、标签被主体「吃掉一大半」、
  标签互相覆盖、位号重复、超出图框。
- **软违规**（扣分，汇总成可优化项）：器件贴边、导线贴主体、标签压线、拐角过多、
  平行线过近、交叉过多、未对齐、离网格、未连接引脚、单网络标签过多。
- 分数：`100 − 12×硬违规数 − Σ(每条规则软扣分，单规则封顶 12)`；硬违规为 0 且分数 ≥ 75 才 PASS。
- 双层几何：**主体核心区**（符号 `BBOX`，禁止穿越）+ **引脚引出走廊**（软惩戒，
  正常引线允许穿过）。这正是「导线从引脚引出不算错、穿透整个符号才算错」的落地方式。

细节见 [规则表](docs/rules.md)。

## 判定与历史决策的对应

方案来自与用户逐条确认的实现约定，全部落在代码里（逐条对照见 [方案说明](docs/方案说明.md)）：

| 确认项 | 落地位置 |
| --- | --- |
| 只做嘉立创EDA专业版 | `schopt/easyeda.py` 只解析专业版 V3 日志格式 |
| 布局→审核→标签→审核→布线→审核 | `planner.py` 三段 + `verify.py` 单闸门（可多次调用） |
| 审核只报错、修由上游 AI 做 | 无自动修正代码；报告含 `suggest` 与最小平移量 |
| 标签锚点在左下角、按字号/字宽估算 | `labels.py`：ASCII 0.60 / 数字 0.55 / 全角 1.00，可校准 |
| 跨模块一律标签、模块内优先导线 | `planner._classify` + `_route_bus` + 失败降级 |
| 以更少标签为目标 | 同网络同模块先并总线 / MST，再退化为每脚一标签 |
| 单页 ≤150 器件、不处理跨页 | `verify` 不跨页；`plan` 单页 |
| 全局电气 DRC 交给上游 | 报告 `limits` 明示不判电气；引脚未连接仅计软违规 |

## 目录

```
schopt/
  geometry.py   矩形/线段/裁剪/交叉/平行重叠/网格推断
  model.py      Manifest / Component / Pin / Wire / Label / Net（唯一契约）
  labels.py     标签文本度量与包围盒估算
  easyeda.py    专业版日志解析、符号变换、连通性、模块推断、stats
  rules.py      16 类规则（硬/软）+ 配置
  verify.py     指标、评分、报告、人读摘要
  render.py     SVG 预览（违规高亮）
  planner.py    规格 → 布局 / 标签 / 布线
  profile.py    指标分位数与阈值校准
  adapter.py    CLI 自检、写计划、脚本骨架
  cli.py        命令行
tests/          62 个用例（含真实工程回验与清单往返一致性）
examples/       buck_5v.json 规格样例
testdata/       真实工程样本（1.2MB）
out/            本机实测产物（清单/报告/预览）
```

## 限制（明确不假装能做的）

1. **坐标单位**按专业版约定 10 mil；如遇其它单位，改 `Manifest.unit_mils` 并在导入时换算。
2. **标签包围盒是估算**。压边 <25% 只算软违规，就是为了不因估算误差误判硬错。
3. **写入通道已在 `4.1.126` 实测**（见 [examples/eda](examples/eda/README.md)）：
   `open --headless` / `invoke --code-file` / `sch_SourcePrimitive{Component,Wire}.add` /
   `waitForPersistReady({projectId})` 全部跑通。限制是启动时必须能写
   `Documents\LCEDA-Pro\logs`（沙箱只读会 EPERM），因此写入步骤需要完全访问；
   `adapter.apply` 仍只产出写计划与脚本骨架，真正落图用 `examples/eda/` 的两段脚本。
4. **布局是启发式**：列/行分区 + 单调下推防重叠，不保证全局最优；复杂模块可能退化为标签。
5. **不处理跨页 / 层次化设计**、不做电气 DRC、不生成器件库。

## 测试

```bash
python -m unittest discover -s tests -t .
# Ran 62 tests ... OK
```

真实工程回验用例：`tests/test_easyeda.py::RealFileTest` 断言 `pin_on_wire_ratio > 0.8`——
坐标变换一旦写错（漏镜像、旋转方向反了），这个比例会立刻掉下来。
