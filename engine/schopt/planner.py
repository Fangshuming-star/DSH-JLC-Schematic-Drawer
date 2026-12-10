"""从模块规格生成清单：布局 → 网络分类 → 标签 → 正交布线。

这是「一次画对」的路径；对已经画好的图，用 easyeda 导入 + verify 审核。
规格示例见 examples/buck_5v.json。

布局思路（与方案一致，先分区再碰撞）：
  1. 每个模块取引脚最多的器件为锚点；
  2. 其余器件按「与锚点共享网络的引脚朝向」分到 左/右/上/下 四组，
     并让该引脚与锚点引脚同高（同列）/同列（同行）——这样连线天然是直线；
  3. 组内按理想位置排序后推开，保证主体不相交；
  4. 各模块自上而下排布。

布线：每个「导线网络」按 MST 连接引脚，正交折线绕开其他器件主体；
避不开时降级为网络标签（满足「以更少标签为目标」但允许降级）。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .easyeda import PAGE_SIZES
from .geometry import (Rect, parallel_overlap, polyline_bends, polyline_segments,
                       segment_rect_penetration, segments_cross, snap)
from .labels import FontMetrics, label_rect
from .model import Component, Label, Manifest, Module, Net, Pin, Wire

SPEC_SCHEMA = "schopt/spec/1"


@dataclass
class PinSpec:
    number: str
    name: str = ""
    at: tuple[float, float] = (0.0, 0.0)
    direction: float = 0.0
    net: str = ""


@dataclass
class CompSpec:
    ref: str
    part: str = ""
    body: tuple[float, float, float, float] = (-20, -10, 20, 10)
    pins: list[PinSpec] = field(default_factory=list)
    rotation: float = 0.0
    mirror: bool = False

    @property
    def w(self) -> float:
        return abs(self.body[2] - self.body[0])

    @property
    def h(self) -> float:
        return abs(self.body[3] - self.body[1])

    @property
    def bc(self) -> tuple[float, float]:
        return ((self.body[0] + self.body[2]) / 2, (self.body[1] + self.body[3]) / 2)


@dataclass
class ModuleSpec:
    name: str
    components: list[CompSpec]


@dataclass
class PlanConfig:
    grid: float = 5.0
    col_gap: float = 40.0
    row_gap: float = 26.0
    module_gap: float = 60.0
    margin: float = 40.0
    font: FontMetrics = field(default_factory=FontMetrics)
    max_wire_pins: int = 10
    dogleg: int = 5


def parse_spec(spec: dict) -> tuple[list[ModuleSpec], PlanConfig]:
    cfg = PlanConfig()
    for k, v in (spec.get("config") or {}).items():
        if hasattr(cfg, k):
            setattr(cfg, k, v)
    if spec.get("font"):
        cfg.font = FontMetrics.from_dict(spec["font"])
    modules: list[ModuleSpec] = []
    for m in spec.get("modules", []):
        comps: list[CompSpec] = []
        for c in m.get("components", []):
            body = tuple(float(v) for v in c.get("body", (-20, -10, 20, 10)))
            pins = [PinSpec(number=str(p.get("number", "")), name=p.get("name", "") or "",
                            at=(float(p.get("at", (0, 0))[0]), float(p.get("at", (0, 0))[1])),
                            direction=float(p.get("direction", p.get("dir", 0)) or 0),
                            net=str(p.get("net", "") or ""))
                    for p in c.get("pins", [])]
            comps.append(CompSpec(ref=str(c["ref"]), part=str(c.get("part", "")),
                                  body=body, pins=pins,
                                  rotation=float(c.get("rotation", 0) or 0),
                                  mirror=bool(c.get("mirror"))))
        modules.append(ModuleSpec(name=str(m.get("name", f"M{len(modules) + 1}")), components=comps))
    return modules, cfg


# ---------------------------------------------------------------- 布局

def _side(direction: float) -> str:
    a = direction % 360
    if 135 <= a < 225:
        return "L"
    if 45 <= a < 135:
        return "T"
    if 225 <= a < 315:
        return "B"
    return "R"


def _place_module(mod: ModuleSpec, cfg: PlanConfig) -> dict[str, Component]:
    if not mod.components:
        return {}
    anchor = max(mod.components, key=lambda c: (len(c.pins), c.w * c.h))
    a_pin_by_net: dict[str, PinSpec] = {}
    for p in anchor.pins:
        if p.net:
            a_pin_by_net.setdefault(p.net, p)

    groups: dict[str, list[tuple[CompSpec, PinSpec, PinSpec]]] = {"L": [], "R": [], "T": [], "B": [], "X": []}
    for c in mod.components:
        if c is anchor:
            continue
        best = None
        for p in c.pins:
            ap = a_pin_by_net.get(p.net or "")
            if ap is None:
                continue
            best = (_side(ap.direction), p, ap)
            break
        if best is None:
            groups["X"].append((c, PinSpec(""), PinSpec("")))
        else:
            groups[best[0]].append((c, best[1], best[2]))

    centers: dict[str, tuple[float, float]] = {anchor.ref: (0.0, 0.0)}
    abc = anchor.bc
    edge_gap = max(12.0, cfg.grid * 3)

    def anchor_pin_abs(ap: PinSpec) -> tuple[float, float]:
        return (0.0 - abc[0] + ap.at[0], 0.0 - abc[1] + ap.at[1])

    # 左右两侧：同一网络的器件并排成一行，行与行上下错开
    for side, sign in (("L", -1), ("R", 1)):
        items = groups[side]
        if not items:
            continue
        rows: dict[str, list[tuple[CompSpec, PinSpec, PinSpec]]] = {}
        for c, p, ap in items:
            rows.setdefault(ap.net or f"_{c.ref}", []).append((c, p, ap))
        row_list = []
        for net, row in rows.items():
            ys = [anchor_pin_abs(ap)[1] - p.at[1] + c.bc[1] for c, p, ap in row]
            row_list.append((sum(ys) / len(ys), row))
        row_list.sort(key=lambda t: -t[0])
        prev = None
        for ideal_y, row in row_list:
            row_h = max(c.h for c, _, _ in row)
            row_y = ideal_y
            if prev is not None:
                row_y = min(row_y, prev[0] - (prev[1] / 2 + cfg.row_gap + row_h / 2))
            prev = (row_y, row_h)
            x0 = anchor_pin_abs(row[0][2])[0]
            max_w = max(c.w for c, _, _ in row)
            for idx, (c, p, ap) in enumerate(row):
                cx = x0 + sign * (cfg.col_gap + idx * (max_w + edge_gap) + c.w / 2)
                centers[c.ref] = (cx, row_y)

    # 上下两侧：同一网络的器件纵向排成一列，列与列左右错开
    for side, sign in (("T", 1), ("B", -1)):
        items = groups[side]
        if not items:
            continue
        cols: dict[str, list[tuple[CompSpec, PinSpec, PinSpec]]] = {}
        for c, p, ap in items:
            cols.setdefault(ap.net or f"_{c.ref}", []).append((c, p, ap))
        col_list = []
        for net, col in cols.items():
            xs = [anchor_pin_abs(ap)[0] - p.at[0] + c.bc[0] for c, p, ap in col]
            col_list.append((sum(xs) / len(xs), col))
        col_list.sort(key=lambda t: t[0])
        prev = None
        for ideal_x, col in col_list:
            col_w = max(c.w for c, _, _ in col)
            col_x = ideal_x
            if prev is not None:
                col_x = max(col_x, prev[0] + (prev[1] / 2 + cfg.row_gap + col_w / 2))
            prev = (col_x, col_w)
            y0 = anchor_pin_abs(col[0][2])[1]
            max_h = max(c.h for c, _, _ in col)
            for idx, (c, p, ap) in enumerate(col):
                cy = y0 + sign * (cfg.row_gap + idx * (max_h + edge_gap) + c.h / 2)
                centers[c.ref] = (col_x, cy)

    comps: dict[str, Component] = {}
    for c in mod.components:
        center = centers.get(c.ref, (0.0, 0.0))
        comps[c.ref] = _make_component(c, center, cfg)

    # 未连接到锚点的器件：整体放到最右列，按顺序往下排
    if groups["X"]:
        right = max((c.body.x2 for c in comps.values() if c.body), default=0.0)
        y = max((c.body.y2 for c in comps.values() if c.body), default=0.0)
        for c, _, _ in groups["X"]:
            cx = right + cfg.col_gap + c.w / 2
            cy = y - c.h / 2
            comps[c.ref] = _make_component(c, (cx, cy), cfg)
            y = cy - c.h / 2 - cfg.row_gap
    _separate(comps, cfg.row_gap, grid=cfg.grid)
    return comps


def _make_component(s: CompSpec, center: tuple[float, float], cfg: PlanConfig) -> Component:
    center = (round(center[0] / cfg.grid) * cfg.grid, round(center[1] / cfg.grid) * cfg.grid)
    x1, y1, x2, y2 = s.body
    cx = center[0] - (x1 + x2) / 2.0
    cy = center[1] - (y1 + y2) / 2.0
    body = Rect(cx + x1, cy + y1, cx + x2, cy + y2)
    pins = [Pin(number=p.number, name=p.name,
                at=(round(cx + p.at[0], 3), round(cy + p.at[1], 3)),
                direction=p.direction, net=p.net or None)
            for p in s.pins]
    return Component(id=s.ref, ref=s.ref, part=s.part, x=cx, y=cy,
                     rotation=s.rotation, mirror=s.mirror, body=body,
                     body_local=Rect(x1, y1, x2, y2), pins=pins)


def _shift(c: Component, dx: float, dy: float) -> None:
    c.x += dx
    c.y += dy
    if c.body:
        c.body = Rect(c.body.x1 + dx, c.body.y1 + dy, c.body.x2 + dx, c.body.y2 + dy)
    for p in c.pins:
        p.at = (p.at[0] + dx, p.at[1] + dy)


def _separate(comps: dict[str, Component], gap: float, iterations: int = 200,
              grid: float = 1.0) -> None:
    """兜底：把仍然相交的器件向下推开，保证主体永不重叠。

    只允许「下方器件继续下移」——单调方向保证收敛，避免上下互推造成振荡。
    """
    items = [c for c in comps.values() if c.body]
    for _ in range(iterations):
        moved = False
        items.sort(key=lambda c: -c.body.cy)  # type: ignore[union-attr]
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                if not a.body or not b.body:
                    continue
                need_x = (a.body.w + b.body.w) / 2 + gap
                need_y = (a.body.h + b.body.h) / 2 + gap
                dx = abs(a.body.cx - b.body.cx)
                dy = a.body.cy - b.body.cy
                if dx >= need_x or dy >= need_y:
                    continue
                upper, lower = (a, b) if dy >= 0 else (b, a)
                push = need_y - abs(dy)
                push = math.ceil(push / grid) * grid
                _shift(lower, 0.0, -push)
                moved = True
        if not moved:
            break


def _translate(comps: dict[str, Component], dx: float, dy: float, grid: float = 5.0) -> None:
    dx = round(dx / grid) * grid
    dy = round(dy / grid) * grid
    for c in comps.values():
        c.x += dx
        c.y += dy
        if c.body:
            c.body = Rect(c.body.x1 + dx, c.body.y1 + dy, c.body.x2 + dx, c.body.y2 + dy)
        for p in c.pins:
            p.at = (p.at[0] + dx, p.at[1] + dy)


# ---------------------------------------------------------------- 网络分类

def _classify(components: list[Component], modules: list[Module], cfg: PlanConfig) -> dict[str, dict]:
    comp_mod = {cid: m.name for m in modules for cid in m.component_ids}
    nets: dict[str, dict] = {}
    for c in components:
        for p in c.pins:
            if not p.net:
                continue
            d = nets.setdefault(p.net, {"pins": [], "modules": set()})
            d["pins"].append((c.id, p.number, c, p))
            d["modules"].add(comp_mod.get(c.id, ""))
    for d in nets.values():
        d["kind"] = ("label" if len(d["modules"]) > 1 or len(d["pins"]) < 2
                        or len(d["pins"]) > cfg.max_wire_pins else "wire")
    return nets


# ---------------------------------------------------------------- 布线

def _route(a, b, grid: float, obstacles: list[Rect],
           segs: list[tuple[str, tuple, tuple]], net: str, cfg: PlanConfig):
    ax, ay = a
    bx, by = b
    cands: list[list[tuple[float, float]]] = []
    if abs(ay - by) < 1e-6 or abs(ax - bx) < 1e-6:
        cands.append([(ax, ay), (bx, by)])
    else:
        cands.append([(ax, ay), (bx, ay), (bx, by)])
        cands.append([(ax, ay), (ax, by), (bx, by)])
        for k in range(1, cfg.dogleg + 1):
            for sgn in (1, -1):
                my = snap(ay + sgn * k * grid * 2, grid)
                cands.append([(ax, ay), (ax, my), (bx, my), (bx, by)])
                mx = snap(ax + sgn * k * grid * 2, grid)
                cands.append([(ax, ay), (mx, ay), (mx, by), (bx, by)])

    best = None
    for path in cands:
        segs_path = polyline_segments(path)
        cost = polyline_bends(path) * 8.0 + sum(
            math.hypot(p2[0] - p1[0], p2[1] - p1[1]) for p1, p2 in segs_path) * 0.05
        bad = 0.0
        for seg in segs_path:
            for ob in obstacles:
                pen = segment_rect_penetration(seg, ob, tol=0.5)
                if pen > 0:
                    bad += 1000 + pen * 10
            for other_net, o1, o2 in segs:
                if other_net == net:
                    continue
                if parallel_overlap(seg, (o1, o2)):
                    bad += 60
                if segments_cross(seg, (o1, o2)):
                    bad += 25
        total = cost + bad
        if best is None or total < best[1]:
            best = (path, total)
    return (best[0], best[1]) if best else (None, 1e9)


def _mst_edges(points: list[tuple[float, float]]) -> list[tuple[int, int]]:
    n = len(points)
    if n < 2:
        return []
    used = {0}
    edges: list[tuple[int, int]] = []
    while len(used) < n:
        best = None
        for i in used:
            for j in range(n):
                if j in used:
                    continue
                d = abs(points[i][0] - points[j][0]) + abs(points[i][1] - points[j][1])
                if best is None or d < best[0]:
                    best = (d, i, j)
        assert best
        _, i, j = best
        edges.append((i, j))
        used.add(j)
    return edges


def _place_label(pin: Pin, text: str, bodies: list[Rect], labels: list[Rect],
                 cfg: PlanConfig) -> tuple[Rect, tuple[float, float]] | None:
    base = pin.at
    dirs = [pin.direction, (pin.direction + 90) % 360, (pin.direction + 270) % 360,
            (pin.direction + 180) % 360]
    for step in range(5):
        for d in dirs:
            off = step * cfg.grid * 4
            rad = math.radians(d)
            anchor = (base[0] + off * math.cos(rad), base[1] + off * math.sin(rad))
            r = label_rect(anchor, d, text, cfg.font)
            if any(r.intersect_area(b) > 0.5 for b in bodies):
                continue
            if any(r.intersect_area(l) > 0.5 for l in labels):
                continue
            return r, anchor
    return None


def _route_bus(items: list[tuple[Component, Pin]], bodies: list[Rect],
               cfg: PlanConfig) -> tuple[Wire, list[Wire], tuple[float, float]] | None:
    """把同一模块内同一网络的多个引脚用一条总线 + 垂直引下连线接起来。

    比逐引脚打标签省标签，也比 MST 绕线整齐（用户要求：同网络多个引脚对齐后一条直线）。
    """
    if len(items) < 2:
        return None
    ys = [p.at[1] for _, p in items]
    down = sum(1 for _, p in items if _side(p.direction) == "B")
    up = sum(1 for _, p in items if _side(p.direction) == "T")
    below = down >= up
    rail_y = (min(ys) - cfg.grid * 4) if below else (max(ys) + cfg.grid * 4)
    xs = [p.at[0] for _, p in items]
    x_lo, x_hi = min(xs) - cfg.grid * 4, max(xs) + cfg.grid * 4

    rail = Rect(x_lo, rail_y - 1, x_hi, rail_y + 1)
    for _ in range(40):
        if not any(rail.intersect_area(b) > 0.5 for b in bodies):
            break
        rail_y += (-cfg.grid * 2) if below else (cfg.grid * 2)
        rail = Rect(x_lo, rail_y - 1, x_hi, rail_y + 1)
    else:
        return None

    drops: list[Wire] = []
    for comp, p in items:
        path = _drop_path(p.at, rail_y, comp.body, bodies, cfg)
        if path is None:
            return None
        if len(path) == 2:
            drops.append(Wire(id="", points=path))
        else:
            drops.append(Wire(id="", points=path))

    rail_wire = Wire(id="", points=[(x_lo, rail_y), (x_hi, rail_y)])
    return rail_wire, drops, (x_lo, rail_y)


def _seg_clear(seg, own_body: Rect | None, bodies: list[Rect]) -> bool:
    for b in bodies:
        if own_body is not None and b is own_body:
            continue
        if segment_rect_penetration(seg, b, tol=0.5) > 0:
            return False
    return True


def _drop_path(pin_at, rail_y: float, own_body: Rect | None,
               bodies: list[Rect], cfg: PlanConfig) -> list[tuple[float, float]] | None:
    """引脚到总线的引下线：优先直下，被别的器件挡住时先横移再下。"""
    if abs(pin_at[1] - rail_y) < 1e-6:
        return [(pin_at[0], rail_y)]
    seg = ((pin_at[0], pin_at[1]), (pin_at[0], rail_y))
    if _seg_clear(seg, own_body, bodies):
        return [seg[0], seg[1]]
    for k in range(1, 14):
        for sgn in (1, -1):
            x = pin_at[0] + sgn * k * cfg.grid * 2
            h = ((pin_at[0], pin_at[1]), (x, pin_at[1]))
            v = ((x, pin_at[1]), (x, rail_y))
            if _seg_clear(h, own_body, bodies) and _seg_clear(v, own_body, bodies):
                return [h[0], h[1], v[1]]
    return None


# ---------------------------------------------------------------- 主流程

def plan(spec: dict) -> tuple[Manifest, dict]:
    modules_spec, cfg = parse_spec(spec)
    page_spec = spec.get("page") or {}
    size_name = str(page_spec.get("size", "A3")).upper()
    pw, ph = PAGE_SIZES.get(size_name, PAGE_SIZES["A3"])
    margin = float(page_spec.get("margin", cfg.margin))
    page = Rect(0, -ph, pw, 0)
    grid = cfg.grid

    components: list[Component] = []
    modules: list[Module] = []
    notes: list[dict] = []
    y_cursor = -margin - 60

    for ms in modules_spec:
        placed = _place_module(ms, cfg)
        if not placed:
            continue
        union = None
        for c in placed.values():
            union = c.body if union is None else union.union(c.body)  # type: ignore[arg-type]
        assert union
        dx = margin - union.x1
        dy = y_cursor - union.y2
        _translate(placed, dx, dy, grid)
        # 对齐到网格：只对齐原点，避免破坏引脚相对关系
        ids = list(placed)
        rect = None
        for c in placed.values():
            rect = c.body if rect is None else rect.union(c.body)  # type: ignore[arg-type]
        modules.append(Module(name=ms.name, rect=rect, component_ids=ids))
        components.extend(placed.values())
        if rect:
            y_cursor = rect.y1 - cfg.module_gap

    for c in components:
        c.module = next((m.name for m in modules if c.id in m.component_ids), None)

    nets_info = _classify(components, modules, cfg)
    bodies = [c.body for c in components if c.body]
    label_rects: list[Rect] = []
    labels: list[Label] = []
    wires: list[Wire] = []
    seg_index: list[tuple[str, tuple, tuple]] = []

    for name, info in nets_info.items():
        pins = info["pins"]
        if info["kind"] == "label":
            by_mod: dict[str, list[tuple[Component, Pin]]] = {}
            for cid, pnum, c, p in pins:
                by_mod.setdefault(c.module or "", []).append((c, p))
            for mod_name, items in by_mod.items():
                bus = _route_bus(items, bodies, cfg) if len(items) >= 2 else None
                if bus:
                    rail, drops, anchor = bus
                    for w in [rail] + drops:
                        w.id = f"W{len(wires)}"
                        wires.append(w)
                        for s in polyline_segments(w.points):
                            seg_index.append((name, s[0], s[1]))
                    r = label_rect(anchor, 180, name, cfg.font)
                    label_rects.append(r)
                    labels.append(Label(id=f"L{len(labels)}", text=name, net=name,
                                        x=anchor[0], y=anchor[1], rotation=180.0,
                                        kind="global", rect=r))
                    continue

                # 总线放不下：退而用导线把同模块内的引脚连起来，只留一个标签
                wired = _wire_group(items, components, seg_index, name, cfg, grid)
                if wired:
                    for w in wired:
                        wires.append(w)
                        for s in polyline_segments(w.points):
                            seg_index.append((name, s[0], s[1]))
                    mod_rect = next((m.rect for m in modules if m.name == mod_name and m.rect), None)
                    pick = items[-1]
                    if mod_rect:
                        pick = max(items, key=lambda it: math.hypot(
                            it[1].at[0] - mod_rect.cx, it[1].at[1] - mod_rect.cy))
                    res = _place_label(pick[1], name, bodies, label_rects, cfg)
                    if res:
                        r, anchor = res
                        label_rects.append(r)
                        labels.append(Label(id=f"L{len(labels)}", text=name, net=name,
                                            x=anchor[0], y=anchor[1],
                                            rotation=pick[1].direction, kind="global", rect=r))
                    continue

                for c, p in items:
                    res = _place_label(p, name, bodies, label_rects, cfg)
                    if res is None:
                        notes.append({"net": name, "pin": f"{c.ref}.{p.number}",
                                      "issue": "label-no-space"})
                        continue
                    r, anchor = res
                    label_rects.append(r)
                    labels.append(Label(id=f"L{len(labels)}", text=name, net=name,
                                        x=anchor[0], y=anchor[1], rotation=p.direction,
                                        kind="global", rect=r))
            continue

        pts = [(p.at[0], p.at[1]) for _, _, _, p in pins]
        degraded = False
        for i, j in _mst_edges(pts):
            a, b = pts[i], pts[j]
            others = [c.body for c in components
                      if c.body and c.id not in (pins[i][0], pins[j][0])]
            path, cost = _route(a, b, grid, others, seg_index, name, cfg)
            if path is None or cost >= 900:
                degraded = True
                break
            wires.append(Wire(id=f"W{len(wires)}", points=path, net=name))
            for s in polyline_segments(path):
                seg_index.append((name, s[0], s[1]))

        if degraded:
            for cid, pnum, c, p in pins:
                res = _place_label(p, name, bodies, label_rects, cfg)
                if res is None:
                    continue
                r, anchor = res
                label_rects.append(r)
                labels.append(Label(id=f"L{len(labels)}", text=name, net=name,
                                    x=anchor[0], y=anchor[1], rotation=p.direction,
                                    kind="global", rect=r))
            notes.append({"net": name, "issue": "routing-unreachable", "degraded_to_label": True})

    _mark_connected(components, wires, labels)

    # 整体归位：保证所有内容落在图框内的安全边距里
    pts: list[tuple[float, float]] = []
    for c in components:
        if c.body:
            pts += c.body.corners()
    for w in wires:
        pts += w.points
    for l in labels:
        if l.rect:
            pts += l.rect.corners()
    if pts:
        b = Rect.from_points(pts)
        dx = round((margin - b.x1) / grid) * grid
        dy = round((-margin - b.y2) / grid) * grid
        if abs(dx) > 0.01 or abs(dy) > 0.01:
            for c in components:
                _shift(c, dx, dy)
            for w in wires:
                w.points = [(x + dx, y + dy) for x, y in w.points]
            for l in labels:
                l.x += dx
                l.y += dy
                if l.rect:
                    l.rect = Rect(l.rect.x1 + dx, l.rect.y1 + dy,
                                  l.rect.x2 + dx, l.rect.y2 + dy)
    for m in modules:
        rs = [c.body for c in components if c.id in m.component_ids and c.body]
        if rs:
            u = rs[0]
            for r in rs[1:]:
                u = u.union(r)
            m.rect = u

    nets: list[Net] = []
    label_names = {l.text for l in labels}
    for name, info in nets_info.items():
        nets.append(Net(
            name=name,
            pins=[(cid, pnum) for cid, pnum, _, _ in info["pins"]],
            modules=[m.name for m in modules
                     if any(cid in m.component_ids for cid, _, _, _ in info["pins"])],
            kind="label" if name in label_names else "wire"))

    fixed = _avoid_pin_rows(components, wires)
    if fixed:
        notes.append(f"沿引脚排穿行的线段已折线让位 {fixed} 段")

    manifest = Manifest(page=page, components=components, wires=wires, labels=labels,
                        nets=nets, modules=modules, unit_mils=10.0, grid=grid,
                        source={"kind": "spec", "path": "", "name": spec.get("name", "")},
                        meta={"planner": {"notes": notes, "size": size_name,
                                          "modules": len(modules)}})
    return manifest, {"notes": notes}




def _avoid_pin_rows(components, wires, *, offset: float = 10.0, tol: float = 0.6) -> int:
    """把「沿引脚排穿行」的线段改成先垂直引出、再平行走的折线。

    返回改动过的线段数。只动触发该问题的线段，不动端点。
    """
    from .geometry import point_on_segment, polyline_segments
    pins = [p.at for c in components if c.body for p in c.pins]
    bodies = [c.body for c in components if c.body]
    fixed = 0
    for w in wires:
        pts = list(w.points)
        out: list[tuple[float, float]] = [pts[0]] if pts else []
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            hit = [q for q in pins if point_on_segment(q, (a, b), tol)]
            if len(hit) < 3:
                out.append(b)
                continue
            # 水平段向上/向下让位，竖直段向左/右让位；选不撞器件的一侧
            vertical = abs(a[0] - b[0]) < 1e-6
            for sign in (1, -1):
                if vertical:
                    m1 = (a[0] + sign * offset, a[1]); m2 = (b[0] + sign * offset, b[1])
                else:
                    m1 = (a[0], a[1] + sign * offset); m2 = (b[0], b[1] + sign * offset)
                segs = [(a, m1), (m1, m2), (m2, b)]
                if any(any(point_on_segment(p, seg, tol) for seg in segs) for p in pins if p not in (a, b)):
                    continue
                if any(r.x1 <= m[0] <= r.x2 and r.y1 <= m[1] <= r.y2 for r in bodies for m in (m1, m2)):
                    continue
                out.extend([m1, m2, b])
                fixed += 1
                break
            else:
                out.append(b)      # 两侧都不行就保持原样，让判据暴露
        if len(out) >= 2:
            w.points = out
    return fixed

def _wire_group(items: list[tuple[Component, Pin]], components: list[Component],
                seg_index: list[tuple[str, tuple, tuple]], net: str,
                cfg: PlanConfig, grid: float) -> list[Wire] | None:
    """把同一模块内同一网络的引脚用 MST 导线连起来；有引脚布不通就返回 None。"""
    pts = [p.at for _, p in items]
    wires: list[Wire] = []
    local = list(seg_index)
    for i, j in _mst_edges(pts):
        a, b = pts[i], pts[j]
        others = [c.body for c in components
                  if c.body and c.id not in (items[i][0].id, items[j][0].id)]
        path, cost = _route(a, b, grid, others, local, net, cfg)
        if path is None or cost >= 900:
            return None
        w = Wire(id="", points=path, net=net)
        wires.append(w)
        for s in polyline_segments(path):
            local.append((net, s[0], s[1]))
    return wires if wires else None


def _mark_connected(components: list[Component], wires: list[Wire], labels: list[Label]) -> None:
    points = [(x, y) for w in wires for x, y in w.points]
    anchors = [(l.x, l.y) for l in labels]
    tol = 0.75
    for c in components:
        for p in c.pins:
            hit = any(abs(p.at[0] - x) <= tol and abs(p.at[1] - y) <= tol
                      for x, y in points) or \
                  any(abs(p.at[0] - x) <= tol and abs(p.at[1] - y) <= tol
                      for x, y in anchors)
            p.connected = hit
