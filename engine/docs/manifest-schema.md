# 数据契约

四个 schema，全部是普通 JSON，可被上游 AI 或任何执行器消费。

## 1. `schopt/manifest/1` —— 布局布线的唯一事实源

```jsonc
{
  "schema": "schopt/manifest/1",
  "page": [x1, y1, x2, y2],      // 图页范围（y 向上，通常 y2=0）
  "unit_mils": 10,                // 坐标单位 = 10 mil
  "grid": 2.5,                    // 推断/指定的网格步长
  "source": {"kind": "easyeda", "path": "...", "page_index": 0},
  "meta": {
    "page_declared": "A4", "page_conflict": true,
    "stats": {"pin_on_wire_ratio": 0.832, "unconnected_pins": 14, ...},
    "planner": {"notes": [{"net": "FB", "issue": "routing-unreachable"}]}
  },
  "modules": [{"name": "M1", "rect": [...], "components": ["c1", "c2"]}],
  "components": [{
    "id": "c1", "ref": "U1", "part": "DRV8701ERGET",
    "x": 305, "y": -925, "rotation": 0, "mirror": false,
    "body": [x1, y1, x2, y2],     // 主体（绝对坐标，禁止穿越区）
    "module": "M1",
    "pins": [{"number": "1", "name": "VM", "at": [x, y], "direction": 180,
              "net": "N$1", "connected": true}]
  }],
  "wires": [{"id": "e737", "net": "N$1", "points": [[x, y], ...]}],
  "labels": [{"id": "c3", "text": "VCC", "net": "VCC", "x": 0, "y": 0,
              "rotation": 180, "kind": "global", "rect": [x1, y1, x2, y2]}],
  "nets": [{"name": "GND", "pins": [["c1", "4"]], "modules": ["M1"], "kind": "wire"}]
}
```

字段约定：

- `body` 是**轴线对齐**的绝对矩形（旋转后取 AABB）；`body_local` 可选，保留符号局部框；
- `pins[].at` 是引脚**连接点**绝对坐标，`direction` 是朝外角度（0 右 / 90 上 / 180 左 / 270 下）；
- `labels[].x/y` 是文本包围盒**左下角锚点**，`rect` 是估算框；
- 所有元素 `id` 在同一清单内唯一；`ref` 只用于人读，**不要拿 ref 当主键**。

## 2. `schopt/report/1` —— 给上游 AI 的结构化报错

```jsonc
{
  "schema": "schopt/report/1",
  "verdict": "pass|fail", "score": 55.8, "min_score": 75,
  "counts": {"findings": 35, "hard": 1, "soft": 34,
             "by_rule": {"S-CROSS": 12},
             "penalty_by_rule": {"S-CROSS": 12.0}},
  "metrics": {"components": 62, "crossings": 23, "bends_total": 61,
              "aligned_ratio": 0.85, "off_grid_points": 0, "label_density": 0.61},
  "findings": [{
    "rule": "H-WIRE-BODY", "severity": "hard",
    "message": "导线 e5108#2 穿过 SW1 的符号主体 5.5 单位",
    "elements": [{"kind": "wire", "id": "e5108#2", "net": "..."},
                 {"kind": "component", "id": "e...", "ref": "SW1", "bbox": [...]}],
    "geometry": {"segment": [...], "body": [...], "penetration": 5.5},
    "suggest": ["把该段导线沿 Y 轴移出 ...", "..."],
    "penalty": 0.0
  }],
  "limits": ["标签文本包围盒为估算 ...", "全局电气 DRC 由上游负责 ..."],
  "fingerprint": "9f2c1a7b3d4e5f60"
}
```

约定：`verdict=fail` 时 CLI 退出码 1；`fingerprint` 便于上游去重/比对是否同一版。

## 3. `schopt/spec/1` —— 规划输入

```jsonc
{
  "schema": "schopt/spec/1",
  "name": "buck-5v",
  "page": {"size": "A3", "margin": 40},
  "config": {"grid": 5, "col_gap": 45, "row_gap": 26, "module_gap": 70},
  "modules": [{
    "name": "buck5v",
    "components": [{
      "ref": "U1", "part": "TPS5430",
      "body": [-60, -50, 60, 50],           // 局部 body 框
      "pins": [{"number": "1", "name": "VIN", "at": [-80, 25], "dir": 180, "net": "VIN"}]
    }]
  }]
}
```

`at` 相对器件原点；`dir`/`direction` 同义。引脚 `net` 决定网络，缺失则该脚悬空。
`config` 字段与 `PlanConfig` 同名，可直接覆盖。

## 4. `schopt/writeplan/1` —— 执行层输入

```jsonc
{
  "schema": "schopt/writeplan/1",
  "project": "穿针引线主控板", "page": "P1",
  "unit_mils": 10, "grid": 5,
  "ops": [
    {"op": "place_component", "ref": "U1", "part": "TPS5430",
     "x": 210, "y": -100, "rotation": 0, "mirror": false,
     "expected_body": [...], "pins": [...]},
    {"op": "draw_wire", "id": "W0", "net": "VIN", "points": [[x, y], ...]},
    {"op": "place_net_label", "id": "L0", "net": "GND", "text": "GND",
     "x": 20, "y": -300, "rotation": 180, "kind": "global"}
  ],
  "counts": {"components": 11, "wires": 27, "labels": 6}
}
```

`expected_body` / `pins` 是**写后回读的对照值**：执行层写完应当能读回同样的几何，
否则就是「ok:true 但没画对」——这是本项目判定的第一原则。

## 5. `schopt/profile/1` —— 校准结果

```jsonc
{
  "schema": "schopt/profile/1", "count": 2,
  "metrics": {"crossings": {"p10": 3, "p50": 3, "p90": 23}},
  "rules": {"max_crossings": 28, "max_bends_per_net": 17}
}
```

`rules` 的键必须落在 `RulesConfig` 字段内，`profile_overrides()` 会过滤脏键。
`verify --profile` 会附 `report.profile.compared`，逐项给出 `in-range/below/above`。
