"""审核规则集。

设计原则（与方案一致）：
  * 本模块只「发现并报错」，不做自动修正；修正责任在上游 AI。
  * 双层几何：器件主体 body 为硬禁止区；主体外扩 corridor 为软惩戒区，
    引脚引出线允许穿过走廊。
  * 硬违规 = 必须修；软违规 = 扣分项，汇总成「可优化项」。
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict
from typing import Any, Iterable

from .geometry import (Rect, point_on_segment, polyline_bends, polyline_segments,
                       segment_rect_penetration, segments_cross, parallel_overlap)
from .model import Component, Label, Manifest, Wire
from .easyeda import _nonpart

HARD = "hard"
SOFT = "soft"


@dataclass
class RulesConfig:
    corridor: float = 4.0
    min_comp_gap: float = 12.0
    min_overlap_area: float = 1.0
    wire_body_tolerance: float = 2.0
    label_overlap_tolerance: float = 0.5
    label_hard_ratio: float = 0.25
    max_bends_per_wire: int = 4
    max_bends_per_net: int = 8
    parallel_spacing: float = 8.0
    grid_tolerance: float = 0.05
    align_tolerance: float = 2.0
    page_margin: float = 10.0
    max_crossings: int = 40
    pin_float_severity: str = SOFT
    overlap_tolerance: float = 1.0          # 导线共线重合判定（长度）
    min_stub_len: float = 8.0
    label_rot_penalty_on: bool = False  # EDA 渲染会自动保持文字方向，默认关闭，避免误判
    # 跨页信号网白名单（通配符）：命中则允许保留 1 个标签，其余按本地网算 0 个
    global_nets: list[str] = field(default_factory=list)
    # 同工程其它页出现过的网络名（由调用方注入），命中即视为跨页网，允许保留 1 个标签
    other_nets: list[str] = field(default_factory=list)
    # 标签共用半径：同网两个锚点在此距离内才认为"可以共用标签/短导线"
    share_radius: float = 80.0
    # 电源/地网络的标签罚分折扣（0.5 = 只罚一半，鼓励但不强制压缩）
    power_excess_factor: float = 0.5       # 标签文字倒置检查
    # 有意悬空（NC）的引脚模式，如 J1.3、J*.4；命中则不计未连接
    nc_patterns: list[str] = field(default_factory=list)
    check_off_page: bool = True
    # 页未绑定任何 board：默认关闭。RevE 实测 17/17 页未绑定，自由图是常态，
    # 强行报警只会制造噪声；需要时在 config 里设 check_page_unbound=true 开启。
    check_page_unbound: bool = False
    weight: dict[str, float] = field(default_factory=lambda: {
        "S-COMP-TIGHT": 2.0,
        "S-WIRE-CORRIDOR": 1.0,
        "S-LABEL-COMP": 1.5,
        "S-LABEL-LABEL": 1.5,
        "S-BENDS": 1.5,
        "S-PARALLEL": 1.5,
        "S-CROSS": 1.0,
        "S-GRID": 1.0,
        "S-LABEL-WIRE": 2.0,
        "S-PIN-FLOAT": 1.0,
        "S-MISALIGNED": 0.5,
        "S-LABEL-HEAVY": 1.0,
        "S-LABEL-REDUNDANT": 1.0,
        "S-PLACEMENT-GAIN": 0.5,
        "S-MODULE-SPARSE": 0.5,
        "H-DIAGONAL": 0.0,
        "H-WIRE-OVERLAP": 0.0,
        "S-WIRE-DUP": 1.0,
        "S-LABEL-ROT": 1.0,
        "S-NET-LABEL-EXCESS": 1.5,
        "S-LABEL-ONLY-PIN": 1.2,
        "S-WHITESPACE": 1.0,
        "S-MODULE-GAP": 1.0,
        "S-WIRE-DANGLING": 2.0,
        "S-NET-ORPHAN": 2.0,
        "S-PART-LABEL-ONLY": 2.0,
        "S-TRUNK-MISSING": 3.0,
        "S-STUB-SHORT": 1.0,
        "S-CAP-HORIZ": 1.0,
        "S-RAIL-SIDE": 1.0,
        "S-LABEL-ONLY-PAGE": 2.0,
        "S-PAGE-UNBOUND": 1.0,
    })

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("weight", None)
        return d

    @classmethod
    def from_dict(cls, d: dict | None) -> "RulesConfig":
        d = d or {}
        known = {f for f in cls.__dataclass_fields__ if f != "weight"}
        kw = {k: v for k, v in d.items() if k in known}
        cfg = cls(**kw)
        w = d.get("weight")
        if isinstance(w, dict):
            for k, v in w.items():
                if k in cfg.weight:
                    try:
                        cfg.weight[k] = float(v)
                    except (TypeError, ValueError):
                        pass
        return cfg


@dataclass
class Finding:
    rule: str
    severity: str
    message: str
    elements: list[dict[str, Any]] = field(default_factory=list)
    geometry: dict[str, Any] = field(default_factory=dict)
    suggest: list[str] = field(default_factory=list)
    penalty: float = 0.0

    def key(self) -> tuple:
        ids = tuple(sorted(str(e.get("id", "")) for e in self.elements))
        return (self.rule, ids, self.message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule, "severity": self.severity, "message": self.message,
            "elements": self.elements, "geometry": self.geometry,
            "suggest": self.suggest, "penalty": round(self.penalty, 2),
        }


# ---------------------------------------------------------------- 元素无关的辅助

def _el(kind: str, ident: str, **kw) -> dict[str, Any]:
    d = {"kind": kind, "id": ident}
    d.update({k: v for k, v in kw.items() if v is not None})
    return d


def _box(r: Rect) -> list[float]:
    return r.as_box()


def _mtv_with_sign(a: Rect, b: Rect) -> tuple[str, float]:
    """返回把 a 沿轴移动多少（带方向符号）可脱离 b。"""
    options: list[tuple[str, float]] = [
        ("X", b.x1 - a.x2), ("X", b.x2 - a.x1),
        ("Y", b.y1 - a.y2), ("Y", b.y2 - a.y1),
    ]
    axis, delta = min(options, key=lambda t: abs(t[1]))
    return axis, delta


def _comp_el(c: Component) -> dict[str, Any]:
    return _el("component", c.id, ref=c.ref, part=c.part,
               bbox=_box(c.body) if c.body else None,
               x=round(c.x, 2), y=round(c.y, 2), module=c.module)


# ---------------------------------------------------------------- 各规则

def check_component_overlap(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    items = [(c, c.body) for c in man.components if c.body and not _nonpart(c)]
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, ra = items[i]
            b, rb = items[j]
            area = ra.intersect_area(rb)
            if area <= cfg.min_overlap_area:
                continue
            axis, delta = _mtv_with_sign(ra, rb)
            out.append(Finding(
                rule="H-COMP-OVERLAP", severity=HARD,
                message=f"器件 {a.ref} 与 {b.ref} 的符号主体重叠 {area:.1f} 单位²",
                elements=[_comp_el(a), _comp_el(b)],
                geometry={"axis": axis, "min_translate": round(abs(delta), 2),
                          "overlap_area": round(area, 2), "a": _box(ra), "b": _box(rb)},
                suggest=[f"将 {a.ref} 沿 {axis} 轴平移 {abs(delta):.1f} 单位"
                         f"（{abs(delta) * man.unit_mils:.0f} mil）可完全分开",
                         f"若 {a.ref} 与 {b.ref} 属不同功能岛，应先拉开分区列间距"],
            ))
    return out


def check_component_tight(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """同一功能岛内器件贴得过近（软）。"""
    out: list[Finding] = []
    items = [(c, c.body) for c in man.components
             if c.body and not _nonpart(c) and len(c.pins) > 1]
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, ra = items[i]
            b, rb = items[j]
            if a.module and b.module and a.module != b.module:
                continue
            g = ra.gap(rb)
            if g <= 0 or g >= cfg.min_comp_gap:
                continue
            out.append(Finding(
                rule="S-COMP-TIGHT", severity=SOFT,
                message=f"{a.ref} 与 {b.ref} 间距 {g:.1f} 单位，小于 {cfg.min_comp_gap:.0f}",
                elements=[_comp_el(a), _comp_el(b)],
                geometry={"gap": round(g, 2)},
                suggest=[f"拉开 {cfg.min_comp_gap - g:.1f} 单位以上，便于画出引线与标号"],
                penalty=cfg.weight["S-COMP-TIGHT"],
            ))
    return out


def _wire_owner_ids(man: Manifest) -> dict[str, set[str]]:
    """每条导线所连的器件 id。

    引脚落在导线顶点上即算相连（EDA 布线在交汇处会打断导线，顶点足够覆盖）；
    用坐标哈希索引，150 器件规模下毫秒级完成。
    """
    owner: dict[str, set[str]] = defaultdict(set)
    index: dict[tuple[int, int], list[tuple[str, tuple[float, float]]]] = defaultdict(list)
    cell = 1.0
    for c in man.components:
        for p in c.pins:
            index[(int(p.at[0] // cell), int(p.at[1] // cell))].append((c.id, p.at))
    for w in man.wires:
        for x, y in w.points:
            cx, cy = int(x // cell), int(y // cell)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for cid, at in index.get((cx + dx, cy + dy), ()):
                        if abs(at[0] - x) <= 0.6 and abs(at[1] - y) <= 0.6:
                            owner[w.id].add(cid)
        # 引脚落在导线中间（T 接 / 总线穿过引脚）同样算"自己的"器件，
        # 否则会把正常引出线判成贴体。
        segs = polyline_segments(w.points)
        for c in man.components:
            for p in c.pins:
                if any(point_on_segment(p.at, seg, 0.6) for seg in segs):
                    owner[w.id].add(c.id)
                    break
    return owner


def check_wire_body(man: Manifest, cfg: RulesConfig, owners: dict[str, set[str]]) -> list[Finding]:
    out: list[Finding] = []
    bodies = [(c, c.body) for c in man.components if c.body and not _nonpart(c)]
    for w in man.wires:
        for seg_i, seg in enumerate(polyline_segments(w.points)):
            for c, r in bodies:
                pen = segment_rect_penetration(seg, r, tol=0.5)
                if pen <= cfg.wire_body_tolerance:
                    continue
                out.append(Finding(
                    rule="H-WIRE-BODY", severity=HARD,
                    message=f"导线 {w.id} 穿过 {c.ref} 的符号主体 {pen:.1f} 单位",
                    elements=[_el("wire", w.id, net=w.net), _comp_el(c)],
                    geometry={"segment": _box(Rect.from_points(seg)),
                              "body": _box(r), "penetration": round(pen, 2),
                              "segment_index": seg_i},
                    suggest=[f"把该段导线沿 {_escape_axis(seg)} 轴移出 {c.ref} 主体范围 "
                             f"{_box(r)}，或改在主体外侧走线",
                             "若两端引出方向相反，优先在器件上方/下方加一条绕行段"],
                ))
    return out


def _escape_axis(seg) -> str:
    (x1, y1), (x2, y2) = seg
    return "Y" if abs(y1 - y2) <= 1e-3 else "X"


def check_wire_corridor(man: Manifest, cfg: RulesConfig, owners: dict[str, set[str]]) -> list[Finding]:
    out: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    bodies = [(c, c.body) for c in man.components if c.body and not _nonpart(c)]
    for w in man.wires:
        skip = owners.get(w.id, set())
        for seg in polyline_segments(w.points):
            for c, r in bodies:
                if c.id in skip or (w.id, c.id) in seen:
                    continue
                corridor = r.expanded(cfg.corridor)
                pen = segment_rect_penetration(seg, corridor, tol=0.2)
                inside_body = segment_rect_penetration(seg, r, tol=0.2) > 0.2
                if pen > 0.2 and not inside_body:
                    seen.add((w.id, c.id))
                    out.append(Finding(
                        rule="S-WIRE-CORRIDOR", severity=SOFT,
                        message=f"导线 {w.id} 贴近 {c.ref} 主体（走廊 {cfg.corridor:.0f} 单位内）",
                        elements=[_el("wire", w.id, net=w.net), _comp_el(c)],
                        geometry={"body": _box(r), "corridor": _box(corridor)},
                        suggest=[f"把该段导线外移至少 {cfg.corridor:.0f} 单位，避免与器件视觉粘连"],
                        penalty=cfg.weight["S-WIRE-CORRIDOR"],
                    ))
    return out


def check_label_overlap(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    labels = [(l, l.rect) for l in man.labels if l.rect]
    bodies = [(c, c.body) for c in man.components if c.body and not _nonpart(c)]
    for l, rl in labels:
        for c, rb in bodies:
            area = rl.intersect_area(rb)
            if area <= cfg.label_overlap_tolerance:
                continue
            ratio = area / max(rl.area, 1e-6)
            # 用户口径：标签「全部或一大半」被主体包住才是硬错；轻微压边按估算误差处理
            # 导线网名文本是 EDA 自动摆放的，只计软违规
            severity = HARD   # 用户口径：任何重叠都是硬错
            axis, delta = _mtv_with_sign(rl, rb)
            out.append(Finding(
                rule="H-LABEL-COMP" if severity == HARD else "S-LABEL-COMP",
                severity=severity,
                message=f"网络标签 {l.text} 与 {c.ref} 的符号主体重叠 {area:.1f} 单位²"
                        f"（占标签 {ratio:.0%}）",
                elements=[_el("label", l.id, text=l.text, net=l.net), _comp_el(c)],
                geometry={"label_rect": _box(rl), "body": _box(rb),
                          "axis": axis, "min_translate": round(abs(delta), 2),
                          "overlap_ratio": round(ratio, 3)},
                suggest=[f"标签改朝 {_opposite_dir(l.rotation)} 方向，或沿 {axis} 轴平移 "
                         f"{abs(delta):.1f} 单位",
                         "若该引脚已接导线，可把标签挂到导线末端而不是引脚原点"],
                penalty=cfg.weight["S-LABEL-WIRE"] if severity == SOFT else 0.0,
            ))
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            a, ra = labels[i]
            b, rb = labels[j]
            area = ra.intersect_area(rb)
            if area <= cfg.label_overlap_tolerance:
                continue
            ratio = area / max(min(ra.area, rb.area), 1e-6)
            severity = HARD   # 用户口径：任何重叠都是硬错
            axis, delta = _mtv_with_sign(ra, rb)
            out.append(Finding(
                rule="H-LABEL-LABEL" if severity == HARD else "S-LABEL-LABEL",
                severity=severity,
                message=f"网络标签 {a.text} 与 {b.text} 的文本矩形重叠 {area:.1f} 单位²"
                        f"（占较小者 {ratio:.0%}）",
                elements=[_el("label", a.id, text=a.text), _el("label", b.id, text=b.text)],
                geometry={"a": _box(ra), "b": _box(rb), "axis": axis,
                          "min_translate": round(abs(delta), 2),
                          "overlap_ratio": round(ratio, 3)},
                suggest=[f"把 {a.text} 沿 {axis} 轴平移 {abs(delta):.1f} 单位，或改朝另一方向",
                         "同名标签通常可合并到同一处标注，减少标签总数"],
                penalty=cfg.weight["S-LABEL-WIRE"] if severity == SOFT else 0.0,
            ))
    return out


def _opposite_dir(rotation: float) -> str:
    deg = (rotation + 180) % 360
    names = {0: "右", 90: "上", 180: "左", 270: "下"}
    return names.get(int(round(deg / 90.0) * 90) % 360, "右")


def check_label_wire(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    seg_all = [(w.id, s) for w in man.wires for s in polyline_segments(w.points)]
    for l in man.labels:
        if not l.rect or l.kind == "wire_name":
            continue
        for wid, seg in seg_all:
            pen = segment_rect_penetration(seg, l.rect, tol=0.5)
            if pen <= 1.0:
                continue
            out.append(Finding(
                rule="S-LABEL-WIRE", severity=SOFT,
                message=f"网络标签 {l.text} 压在导线 {wid} 上 {pen:.1f} 单位",
                elements=[_el("label", l.id, text=l.text), _el("wire", wid, net=l.net)],
                geometry={"label_rect": _box(l.rect), "segment": _box(Rect.from_points(seg))},
                suggest=["把标签沿其文本方向外移，避开导线本体"],
                penalty=cfg.weight["S-LABEL-WIRE"],
            ))
    return out


def check_bends(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    for w in man.wires:
        b = polyline_bends(w.points)
        if b > cfg.max_bends_per_wire:
            out.append(Finding(
                rule="S-BENDS", severity=SOFT,
                message=f"导线 {w.id} 有 {b} 个拐角，超过 {cfg.max_bends_per_wire}",
                elements=[_el("wire", w.id, net=w.net)],
                geometry={"bends": b, "length": round(w.length, 2),
                          "points": len(w.points)},
                suggest=[f"合并同向共线引脚：把该网络同一侧引脚对齐后用一条直线串联，"
                         f"可把拐角从 {b} 降到 2 以内"],
                penalty=cfg.weight["S-BENDS"],
            ))
    per_net: dict[str, int] = defaultdict(int)
    for w in man.wires:
        if w.net:
            per_net[w.net] += polyline_bends(w.points)
    for net, b in per_net.items():
        if b > cfg.max_bends_per_net:
            out.append(Finding(
                rule="S-BENDS", severity=SOFT,
                message=f"网络 {net} 共 {b} 个拐角，超过 {cfg.max_bends_per_net}",
                elements=[_el("net", net)],
                geometry={"bends": b},
                suggest=["考虑改用网络标签代替长距离绕线，或调整引脚顺序使走线共线"],
                penalty=cfg.weight["S-BENDS"] * 0.5,
            ))
    return out


def _seg_box(seg) -> Rect:
    return Rect.from_points(seg)


def check_parallel(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    segs = [(w, s, _seg_box(s)) for w in man.wires for s in polyline_segments(w.points)]
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            wa, sa, ba = segs[i]
            wb, sb, bb = segs[j]
            if wa.id == wb.id or not ba.expanded(cfg.parallel_spacing).overlaps(bb):
                continue
            r = parallel_overlap(sa, sb)
            if not r:
                continue
            length, dist = r
            if dist >= cfg.parallel_spacing or length < 10:
                continue
            out.append(Finding(
                rule="S-PARALLEL", severity=SOFT,
                message=f"导线 {wa.id} 与 {wb.id} 平行且间距仅 {dist:.1f} 单位",
                elements=[_el("wire", wa.id, net=wa.net), _el("wire", wb.id, net=wb.net)],
                geometry={"overlap_length": round(length, 2), "spacing": round(dist, 2)},
                suggest=[f"把两条导线间距拉开到 {cfg.parallel_spacing:.0f} 单位以上",
                         "若两网络含义相近，可先合并成一条干线再分支"],
                penalty=cfg.weight["S-PARALLEL"],
            ))
    return out


def check_crossings(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    segs = [(w, s, _seg_box(s)) for w in man.wires for s in polyline_segments(w.points)]
    out: list[Finding] = []
    count = 0
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            wa, sa, ba = segs[i]
            wb, sb, bb = segs[j]
            if wa.id == wb.id or not ba.overlaps(bb):
                continue
            p = segments_cross(sa, sb)
            if p:
                count += 1
                if count <= 12:
                    out.append(Finding(
                        rule="S-CROSS", severity=SOFT,
                        message=f"导线 {wa.id} 与 {wb.id} 在 ({p[0]:.0f},{p[1]:.0f}) 交叉",
                        elements=[_el("wire", wa.id, net=wa.net), _el("wire", wb.id, net=wb.net)],
                        geometry={"at": [round(p[0], 2), round(p[1], 2)]},
                        suggest=["调整其中一条的走线通道，或改用网络标签避免交叉"],
                        penalty=cfg.weight["S-CROSS"],
                    ))
    if count > cfg.max_crossings:
        out.append(Finding(
            rule="S-CROSS", severity=SOFT,
            message=f"整页导线交叉共 {count} 处，超过 {cfg.max_crossings}",
            geometry={"crossings": count},
            suggest=["把跨网络的连接改为网络标签，或重新划分功能岛减少跨区走线"],
            penalty=cfg.weight["S-CROSS"] * 3,
        ))
    return out


def _pin_point_index(man: Manifest) -> dict[tuple[int, int], list[tuple[float, float]]]:
    idx: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
    for c in man.components:
        for p in c.pins:
            idx[(int(p.at[0] // 2.0), int(p.at[1] // 2.0))].append(p.at)
    return idx


def _on_pin(idx: dict, pt: tuple[float, float], tol: float = 0.75) -> bool:
    cx, cy = int(pt[0] // 2.0), int(pt[1] // 2.0)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for at in idx.get((cx + dx, cy + dy), ()):
                if abs(at[0] - pt[0]) <= tol and abs(at[1] - pt[1]) <= tol:
                    return True
    return False


def check_grid(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    if not man.grid:
        return out
    pin_idx = _pin_point_index(man)
    off = 0
    samples = []
    for w in man.wires:
        for p in w.points:
            if _on_pin(pin_idx, p):
                continue          # 引脚上的端点不能吸网格，不算违规
            if abs(round(p[0] / man.grid) * man.grid - p[0]) > cfg.grid_tolerance \
                    or abs(round(p[1] / man.grid) * man.grid - p[1]) > cfg.grid_tolerance:
                off += 1
                if len(samples) < 10:
                    samples.append({"wire": w.id, "point": [round(p[0], 2), round(p[1], 2)]})
    if off:
        out.append(Finding(
            rule="S-GRID", severity=SOFT,
            message=f"{off} 个导线端点不在 {man.grid:g} 单位网格上",
            elements=[_el("wire", s["wire"]) for s in samples],
            geometry={"off_grid_points": off, "grid": man.grid, "samples": samples},
            suggest=["把端点吸附到网格（对坐标取整到网格整数倍）后重画该段"],
            penalty=cfg.weight["S-GRID"] * min(3.0, off / 10.0),
        ))
    return out


def check_off_page(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    if not cfg.check_off_page or man.meta.get("page_conflict"):
        return out
    page = man.page.expanded(-cfg.page_margin)
    for c in man.components:
        if not c.body or _nonpart(c):
            continue
        if not page.contains_rect(c.body):
            out.append(Finding(
                rule="H-OFF-PAGE", severity=HARD,
                message=f"器件 {c.ref} 超出图页可用区域",
                elements=[_comp_el(c)],
                geometry={"body": _box(c.body), "page": _box(page)},
                suggest=["把器件移回图框内，或换更大图幅"],
            ))
    for l in man.labels:
        if l.rect and not page.contains_rect(l.rect):
            out.append(Finding(
                rule="H-OFF-PAGE", severity=HARD,
                message=f"网络标签 {l.text} 超出图页可用区域",
                elements=[_el("label", l.id, text=l.text)],
                geometry={"rect": _box(l.rect), "page": _box(page)},
                suggest=["把标签移回图框内"],
            ))
    return out


def _is_nc_pin(ref: str, pin: str, patterns: list[str]) -> bool:
    if not patterns:
        return False
    import fnmatch
    target = f"{ref}.{pin}"
    return any(fnmatch.fnmatchcase(target, pat.strip()) for pat in patterns if pat.strip())


def check_pin_float(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    for c in man.components:
        for p in c.pins:
            if p.connected:
                continue
            if _is_nc_pin(c.ref, p.number, cfg.nc_patterns):
                continue
            out.append(Finding(
                rule="S-PIN-FLOAT", severity=cfg.pin_float_severity,
                message=f"{c.ref} 的 {p.number} 脚（{p.name or '未命名'}）未连接",
                elements=[_c_el(c, p)],
                geometry={"pin_at": [round(p.at[0], 2), round(p.at[1], 2)]},
                suggest=["若为有意悬空，加 NO_CONNECT 标记；否则补导线或网络标签",
                         "全局电气 DRC 由上游 AI 复核，此项仅提示未闭环"],
                penalty=cfg.weight["S-PIN-FLOAT"],
            ))
    return out


def _c_el(c: Component, p) -> dict[str, Any]:
    return _el("pin", f"{c.id}:{p.number}", ref=c.ref, pin=p.number,
               name=p.name, net=p.net, at=[round(p.at[0], 2), round(p.at[1], 2)])


def _split_unit(part_id: str) -> tuple[str, str]:
    base, _, suffix = part_id.rpartition(".")
    if base and suffix.isdigit():
        return base, suffix
    return part_id, ""


def check_duplicate_ref(man: Manifest, _cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    groups: dict[str, list] = defaultdict(list)
    for c in man.components:
        if c.ref and not c.ref.startswith(("?", "G")):
            groups[c.ref].append(c)
    for ref, comps in groups.items():
        n = len(comps)
        if n > 1:
            parts = [_split_unit(str(c.attrs.get("part_id") or "")) for c in comps]
            bases = {b for b, _ in parts}
            suffixes = [s for _, s in parts]
            # 多单元器件：同一器件基名 + 单元后缀互不相同（U2.1/U2.2/U2.3/U2.4）
            if len(bases) == 1 and all(suffixes) and len(set(suffixes)) == n:
                continue
            ids = [c.id for c in comps]
            out.append(Finding(
                rule="H-DUP-REF", severity=HARD,
                message=f"位号 {ref} 重复 {n} 次",
                elements=[_el("component", i, ref=ref) for i in ids],
                suggest=["给重复位号重新编号（保持位号唯一）"],
            ))
    return out


def check_alignment(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """同一功能岛内，器件中心既不与任何器件同列也不同排 → 视觉散乱（软）。"""
    out: list[Finding] = []
    by_mod: dict[str, list[Component]] = defaultdict(list)
    for c in man.components:
        if c.body and not _nonpart(c) and c.module:
            by_mod[c.module].append(c)
    for mod, comps in by_mod.items():
        if len(comps) < 3:
            continue
        for c in comps:
            if not c.body:
                continue
            cx, cy = c.body.cx, c.body.cy
            others = [o for o in comps if o is not c and o.body]
            t = cfg.align_tolerance
            aligned_x = any(abs(cx - o.body.cx) <= t or abs(c.body.x1 - o.body.x1) <= t  # type: ignore[union-attr]
                            or abs(c.body.x2 - o.body.x2) <= t for o in others)  # type: ignore[union-attr]
            aligned_y = any(abs(cy - o.body.cy) <= t or abs(c.body.y1 - o.body.y1) <= t  # type: ignore[union-attr]
                            or abs(c.body.y2 - o.body.y2) <= t for o in others)  # type: ignore[union-attr]
            if not aligned_x and not aligned_y:
                out.append(Finding(
                    rule="S-MISALIGNED", severity=SOFT,
                    message=f"{c.ref} 既不与同岛器件同列也不同排",
                    elements=[_comp_el(c)],
                    geometry={"center": [round(cx, 2), round(cy, 2)], "module": mod},
                    suggest=["把该器件与其他器件按 X 或 Y 中心对齐，视觉上更整齐"],
                    penalty=cfg.weight["S-MISALIGNED"],
                ))
    return out


def check_label_heavy(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    per_net: dict[str, int] = Counter(l.text for l in man.labels)
    for net, n in per_net.items():
        if n >= 4:
            out.append(Finding(
                rule="S-LABEL-HEAVY", severity=SOFT,
                message=f"网络 {net} 有 {n} 个标签",
                elements=[_el("net", net)],
                geometry={"labels": n},
                suggest=["同一网络多处标注通常可用一条干线或一个标签替代，减少标签密度"],
                penalty=cfg.weight["S-LABEL-HEAVY"],
            ))
    return out


def check_label_redundant(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """同一网络近距离内出现多个显式标签 —— 用户反馈的「标签过多、多余」。"""
    out: list[Finding] = []
    explicit = [l for l in man.labels if l.kind != "wire_name"]
    for i in range(len(explicit)):
        for j in range(i + 1, len(explicit)):
            a, b = explicit[i], explicit[j]
            if a.net != b.net:
                continue
            if math.hypot(a.x - b.x, a.y - b.y) > 60:
                continue
            out.append(Finding(
                rule="S-LABEL-REDUNDANT", severity=SOFT,
                message=f"网络 {a.net} 在 {math.hypot(a.x - b.x, a.y - b.y):.0f} 单位内有两个标签",
                elements=[_el("label", a.id, text=a.text), _el("label", b.id, text=b.text)],
                geometry={"a": [round(a.x, 2), round(a.y, 2)],
                          "b": [round(b.x, 2), round(b.y, 2)]},
                suggest=["同一网络的相邻标签可删掉一个，靠导线连通即可"],
                penalty=cfg.weight.get("S-LABEL-REDUNDANT", 1.0),
            ))
    return out


def _rot_about(p: tuple[float, float], o: tuple[float, float], deg: int) -> tuple[float, float]:
    dx, dy = p[0] - o[0], p[1] - o[1]
    if deg == 90:
        return (o[0] - dy, o[1] + dx)
    if deg == 180:
        return (o[0] - dx, o[1] - dy)
    if deg == 270:
        return (o[0] + dy, o[1] - dx)
    return (p[0], p[1])


def _ideal_bends(a: tuple[float, float], b: tuple[float, float]) -> int:
    """两点之间理想正交布线的最少拐角：共线 0，否则 1（不考虑避障）。"""
    if abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6:
        return 0
    return 1


def check_placement_gain(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """可优化的摆放：旋转或平移某个两脚器件，能直接减少相邻走线的拐角。

    这不是违规，而是"本可以少绕几个弯"的可优化项：
    对每个两脚器件，把它两个引脚各自所连导线的远端当作目标点，
    试 90/180/270 旋转与 ±10..±60 平移，取理想拐角最少的方案，
    只有比现状更少、且新位置不与其它器件本体相撞时才报告。
    """
    out: list[Finding] = []
    def _is_part(x) -> bool:
        return x.attrs.get("role", "part") == "part"

    others = [c for c in man.components if _is_part(c) and c.body]
    for c in man.components:
        if not _is_part(c) or c.body is None:
            continue
        if len(c.pins) != 2:
            continue
        anchor = (c.body.cx, c.body.cy)
        attached: list[tuple[Wire, tuple[float, float], int, int]] = []  # wire, far, pin_index, bends
        for idx, pin in enumerate(c.pins):
            for w in man.wires:
                if len(w.points) < 2:
                    continue
                ends = (w.points[0], w.points[-1])
                for k, e in enumerate(ends):
                    if abs(e[0] - pin.at[0]) > 0.6 or abs(e[1] - pin.at[1]) > 0.6:
                        continue
                    far = ends[1 - k]
                    attached.append((w, far, idx, polyline_bends(w.points)))
                    break
        if len(attached) < 2:
            continue
        before = sum(a[3] for a in attached)
        def _hits(p1, p2, boxes_) -> bool:  # noqa: D401 - 局部辅助
            return any(segment_rect_penetration((p1, p2), b, 2.0) > 0 for b in boxes_)

        after_now = sum(_ideal_bends(c.pins[a[2]].at, a[1]) for a in attached)
        if before <= after_now:
            continue  # 现状已经是最省拐的形态，没有可优化空间

        boxes = [o.body for o in others if o.id != c.id]

        def _path_bends(a, b) -> int:
            """移动后这条线最少要几个拐角：直线 0；单拐（两种 L）1；绕障两拐 2；都过不去返回 99。"""
            if abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6:
                return 0 if not _hits(a, b, boxes) else 99
            for corner in ((b[0], a[1]), (a[0], b[1])):
                if not _hits(a, corner, boxes) and not _hits(corner, b, boxes):
                    return 1
            for off in (20, -20, 40, -40):
                mid1 = (a[0], a[1] + off)
                mid2 = (b[0], a[1] + off)
                if (not _hits(a, mid1, boxes) and not _hits(mid1, mid2, boxes)
                        and not _hits(mid2, b, boxes)):
                    return 2
            return 99

        best = None  # (ideal, desc, geometry, news)
        candidates: list[tuple[int, float, float]] = []
        for deg in (0, 90, 180, 270):
            candidates.append((deg, 0, 0))
        for d in (10, -10, 20, -20, 30, -30, 40, -40, 50, -50, 60, -60):
            candidates.append((0, d, 0))
            candidates.append((0, 0, d))
        for deg, dx, dy in candidates:
            if deg == 0 and dx == 0 and dy == 0:
                continue
            newp = [_rot_about(p.at, anchor, deg) for p in c.pins]
            newp = [(x + dx, y + dy) for x, y in newp]
            ideal = sum(_path_bends(newp[a[2]], a[1]) for a in attached)
            if ideal >= before or (best is not None and ideal >= best[0]):
                continue
            # 旋转 90/270 时本体长宽互换，用中心点做粗筛，避免推到别的器件身上
            w0 = c.body.w if deg in (0, 180) else c.body.h
            h0 = c.body.h if deg in (0, 180) else c.body.w
            new_body = Rect(anchor[0] - w0 / 2 + dx, anchor[1] - h0 / 2 + dy,
                            anchor[0] + w0 / 2 + dx, anchor[1] + h0 / 2 + dy)
            if any(new_body.expanded(2).intersects(o.body) for o in others if o.id != c.id):
                continue
            best = (ideal, deg, dx, dy, newp)
        if best is None:
            continue
        ideal, deg, dx, dy, newp = best
        parts = []
        if deg:
            parts.append(f"旋转 {deg}°")
        if dx:
            parts.append(f"沿 X 轴{'右' if dx > 0 else '左'}移 {abs(dx):.0f}")
        if dy:
            parts.append(f"沿 Y 轴{'上' if dy > 0 else '下'}移 {abs(dy):.0f}")
        what = "并".join(parts) or "微调位置"
        gain = before - ideal
        out.append(Finding(
            rule="S-PLACEMENT-GAIN", severity=SOFT,
            message=(f"{c.ref} 换一种摆法可少 {gain} 个拐角：{what}"
                     f"（相关走线拐角 {before} → 约 {ideal}）"),
            elements=[_el("component", c.id, ref=c.ref)] +
                     [_el("wire", a[0].id, net=a[0].net) for a in attached],
            geometry={"move": {"rotate": deg, "dx": dx, "dy": dy},
                      "bends_before": before, "bends_ideal": ideal,
                      "anchor": [round(anchor[0], 2), round(anchor[1], 2)]},
            suggest=[f"{what}，让 {c.ref} 的两个引脚与所连走线共线，理论可省 {gain} 个拐角（未计避障）"],
            penalty=cfg.weight["S-PLACEMENT-GAIN"],
        ))
    return out


def check_module_sparse(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    out: list[Finding] = []
    for m in man.modules:
        if not m.rect or m.rect.area <= 0 or len(m.component_ids) < 4:
            continue
        area = 0.0
        for cid in m.component_ids:
            c = man.comp(cid)
            if c and c.body:
                area += c.body.area
        ratio = area / m.rect.area
        if ratio < 0.03:
            out.append(Finding(
                rule="S-MODULE-SPARSE", severity=SOFT,
                message=f"功能岛 {m.name} 主体填充率 {ratio:.1%}，器件过于分散",
                elements=[_el("module", m.name)],
                geometry={"fill": round(ratio, 4), "rect": _box(m.rect)},
                suggest=["收紧该功能岛列间距，把相关无源器件靠近主 IC 放置"],
                penalty=cfg.weight["S-MODULE-SPARSE"],
            ))
    return out


ALL_CHECKS = (
    check_duplicate_ref,
    check_component_overlap,
    check_off_page,
    check_label_overlap,
    check_wire_body,
    check_component_tight,
    check_wire_corridor,
    check_label_wire,
    check_bends,
    check_parallel,
    check_crossings,
    check_grid,
    check_pin_float,
    check_alignment,
    check_label_heavy,
    check_label_redundant,
    check_placement_gain,
    check_module_sparse,
)




_POWER_NET = ("GND", "AGND", "DGND", "VCC", "VDD", "VBAT", "VBUS", "VIN", "VOUT", "VM", "VSYS",
              "VPH", "AVDD", "DVDD", "VDDIO", "3V3", "5V", "1V8", "2V5", "3V3A", "3V3D")


def _is_power_net(name: str) -> bool:
    up = (name or "").upper()
    return up.startswith(("+", "-")) or any(k in up for k in _POWER_NET)


def check_diagonal(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """斜线：布线只允许水平/垂直。"""
    out: list[Finding] = []
    for w in man.wires:
        for i, seg in enumerate(polyline_segments(w.points)):
            (x1, y1), (x2, y2) = seg
            if abs(x1 - x2) > 0.6 and abs(y1 - y2) > 0.6:
                out.append(Finding(
                    rule="H-DIAGONAL", severity=HARD,
                    message=f"导线 {w.id} 第 {i + 1} 段是斜线 {seg}，只允许水平或垂直",
                    elements=[_el("wire", w.id, net=w.net)],
                    geometry={"segment": _box(Rect.from_points(seg))},
                    suggest=["改成两段正交折线（先横后竖或先竖后横）",
                             "或把该端改为网络标签，避免斜向连线"],
                ))
    return out


def _collinear_overlap(a, b, tol: float) -> float:
    import math as _m
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b
    if abs(y1 - y2) <= 0.6 and abs(y3 - y4) <= 0.6 and abs(y1 - y3) <= 0.6:
        lo = max(min(x1, x2), min(x3, x4))
        hi = min(max(x1, x2), max(x3, x4))
        return max(0.0, hi - lo)
    if abs(x1 - x2) <= 0.6 and abs(x3 - x4) <= 0.6 and abs(x1 - x3) <= 0.6:
        lo = max(min(y1, y2), min(y3, y4))
        hi = min(max(y1, y2), max(y3, y4))
        return max(0.0, hi - lo)
    return 0.0


def check_wire_overlap(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """导线共线重合：不同网 = 硬违规（等于并网），同网 = 重复走线。"""
    segs = [(w, i, seg) for w in man.wires for i, seg in enumerate(polyline_segments(w.points))]
    out: list[Finding] = []
    for a in range(len(segs)):
        wa, ia, sa = segs[a]
        for b in range(a + 1, len(segs)):
            wb, ib, sb = segs[b]
            if wa.id == wb.id:
                continue
            ov = _collinear_overlap(sa, sb, cfg.overlap_tolerance)
            if ov <= cfg.overlap_tolerance:
                continue
            same = bool(wa.net) and wa.net == wb.net
            rule = "S-WIRE-DUP" if same else "H-WIRE-OVERLAP"
            out.append(Finding(
                rule=rule, severity=SOFT if same else HARD,
                message=(f"导线 {wa.id} 第 {ia + 1} 段与 {wb.id} 第 {ib + 1} 段共线重合 {ov:.1f} 单位"
                         + ("（同一网络，重复走线）" if same else "（不同网络，可能短路）")),
                elements=[_el("wire", wa.id, net=wa.net), _el("wire", wb.id, net=wb.net)],
                geometry={"segment": _box(Rect.from_points(sa))},
                suggest=["删掉重复段，只保留一条", "不同网重合必须断开并重排路径"],
            ))
    return out


def check_label_orientation(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """标签文字倒置：按 EDA 渲染习惯，180°（以及带镜像的写法）会出现倒字。"""
    if not cfg.label_rot_penalty_on:
        return []
    out: list[Finding] = []
    for l in man.labels:
        rot = int(round(l.rotation)) % 360
        if rot not in (180, 270):
            continue
        out.append(Finding(
            rule="S-LABEL-ROT", severity=SOFT,
            message=f"网络标签 {l.net or l.id} 的旋转 {rot}° 会让文字倒置或反向",
            elements=[_el("label", l.id, net=l.net)],
            suggest=["把标签旋转改回 0°（右）或 90°（上）", "确需左侧放置时用 0° + 短桩，不要用 180°"],
        ))
    return out


def check_label_excess(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """标签应减到最少：本地网络可减到 0（实线连通即可命名），电源/跨页网络最少留 1。

    不设固定上限——按「还能减几个」计罚，减得越多分越高。
    """
    out: list[Finding] = []
    counts = Counter(l.net for l in man.labels if l.net)
    for net, n in counts.items():
        import fnmatch
        is_global = any(fnmatch.fnmatchcase(net, pat) for pat in (cfg.global_nets or []))
        if not is_global and net in set(cfg.other_nets or []):
            is_global = True
        pins = next((n for n in man.nets if n.name == net), None)
        pin_count = len(pins.pins) if pins else 0
        # 同一页里跨 datasheet（多个功能岛）的网络，必须有 1 个标签
        if pins is not None and len(set(pins.modules or [])) >= 2:
            is_global = True
        # 电源/地、或本页 ≥3 脚的干线：保留 1 个标签；纯本地网络目标 0 个
        need = 1 if (is_global or _is_power_net(net) or pin_count >= 3) else 0
        # 只罚"可共用却没共用"的标签：同网锚点两两距离 <= share_radius 才算可合并
        anchors = [(l.x, l.y) for l in man.labels if l.net == net]
        pins_xy = []
        for c in man.components:
            for p in c.pins:
                if p.net == net:
                    pins_xy.append(p.at)
        pts = anchors + pins_xy
        mergeable = 0
        for i in range(len(anchors)):
            for j in range(len(pts)):
                if i == 0 and j == 0:
                    continue
                ax, ay = anchors[i]
                bx, by = pts[j]
                if abs(ax - bx) + abs(ay - by) <= cfg.share_radius and (ax, ay) != (bx, by):
                    mergeable += 1
                    break
        excess = max(0, min(n - need, mergeable)) if mergeable else 0
        if _is_power_net(net):
            excess *= cfg.power_excess_factor
        if excess <= 0:
            continue
        out.append(Finding(
            rule="S-NET-LABEL-EXCESS", severity=SOFT,
            message=(f"网络 {net} 有 {n} 个标签；附近可共用的有 {mergeable} 处，"
                     f"建议再减 {excess:.1f} 个（远距离的标签应保留）"),
            elements=[_el("net", net)],
            penalty=float(min(excess, 6)),
            suggest=["每删掉一个标签，就用一条正交实线把该引脚接到同网另一引脚",
                     "减到只剩 1 个（电源/跨页）或 0 个（完全页内连通）为止",
                     "每减一处立即 verify，确认没有新增悬空或穿体"],
        ))
    return out




def check_label_only_pin(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """引脚上只挂了网络标签、没有导线经过：等于用标签代替实线连接。"""
    segs = [seg for w in man.wires for seg in polyline_segments(w.points)]
    out: list[Finding] = []
    for c in man.components:
        if _nonpart(c):
            continue
        for p in c.pins:
            if any(point_on_segment(p.at, seg, 0.6) for seg in segs):
                continue
            # 引脚附近有同名标签即视为“标签代替导线”
            near = [l for l in man.labels
                    if l.net and abs(l.x - p.at[0]) <= 12 and abs(l.y - p.at[1]) <= 12]
            if not near:
                continue
            out.append(Finding(
                rule="S-LABEL-ONLY-PIN", severity=SOFT,
                message=(f"{c.ref} 的 {p.number} 脚（{p.name or '—'}）只挂了标签 "
                         f"{near[0].net}，没有导线连接"),
                elements=[_comp_el(c), _el("label", near[0].id, net=near[0].net)],
                suggest=["页内连接改成实线：从该脚拉一条正交导线接到同网另一脚",
                         "标签只保留跨页/电源处，页内尽量不用"],
            ))
    return out


def check_whitespace(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """留白：器件之间、器件与模块边界的间距过小。"""
    gap_min = max(2.0, cfg.min_comp_gap * 0.35)
    parts = [c for c in man.components if c.body and not _nonpart(c)]
    out: list[Finding] = []
    for i in range(len(parts)):
        for j in range(i + 1, len(parts)):
            a, b = parts[i], parts[j]
            ra, rb = a.body, b.body
            dx = max(ra.x1 - rb.x2, rb.x1 - ra.x2, 0.0)
            dy = max(ra.y1 - rb.y2, rb.y1 - ra.y2, 0.0)
            gap = max(dx, dy)
            if gap >= gap_min:
                continue
            out.append(Finding(
                rule="S-WHITESPACE", severity=SOFT,
                message=f"{a.ref} 与 {b.ref} 间距仅 {gap:.1f} 单位（建议 ≥ {gap_min:.0f}）",
                elements=[_comp_el(a), _comp_el(b)],
                suggest=["拉开器件间距，避免引脚与标签挤在一起",
                         "给功能岛外框留 ≥10 单位空白"],
            ))
    return out


def check_underdrawn(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """导线过少：器件不少但几乎不画实线，疑似全靠标签堆连接。"""
    parts = [c for c in man.components if not _nonpart(c)]
    if len(parts) < 6:
        return []
    if len(man.wires) >= len(parts) * 0.6:
        return []
    return [Finding(
        rule="S-LABEL-ONLY-PAGE", severity=SOFT,
        message=(f"本页 {len(parts)} 个器件但只有 {len(man.wires)} 条导线，"
                 f"疑似主要用网络标签代替实线连接"),
        elements=[],
        suggest=["页内网络改用正交实线连接", "每删一个标签就用导线补上连接"],
    )]



def check_module_gap(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """同一页里多个 datasheet（功能岛）之间要有留白，不能贴在一起。"""
    gap_min = max(10.0, cfg.min_comp_gap)
    mods = [m for m in man.modules if m.rect]
    out: list[Finding] = []
    for i in range(len(mods)):
        for j in range(i + 1, len(mods)):
            a, b = mods[i].rect, mods[j].rect
            dx = max(a.x1 - b.x2, b.x1 - a.x2, 0.0)
            dy = max(a.y1 - b.y2, b.y1 - a.y2, 0.0)
            gap = max(dx, dy)
            if gap >= gap_min:
                continue
            out.append(Finding(
                rule="S-MODULE-GAP", severity=SOFT,
                message=f"功能岛 {mods[i].name} 与 {mods[j].name} 间距仅 {gap:.1f} 单位（建议 ≥ {gap_min:.0f}）",
                elements=[_el("module", mods[i].name), _el("module", mods[j].name)],
                suggest=["多个 datasheet 合到一页时，模块之间留 ≥10 单位空白",
                         "按模块边界框整体平移，不要压到相邻模块"],
            ))
    return out



def check_wire_dangling(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """悬空导线：某端点既不接引脚、也不接其它导线、也没有标签锚点。"""
    tol = 0.6
    label_tol = 8.0   # 网标文本锚点相对导线常有 5~7 单位偏移，按 8 计
    pins = [p.at for c in man.components if not _nonpart(c) for p in c.pins]
    labels = [(l.x, l.y) for l in man.labels]
    segs = [(w, i, seg) for w in man.wires for i, seg in enumerate(polyline_segments(w.points))]

    def near(pt, other):
        return abs(pt[0] - other[0]) <= tol and abs(pt[1] - other[1]) <= tol

    out: list[Finding] = []
    for w, i, seg in segs:
        named = bool(w.net)
        for end in seg:
            if any(near(end, p) for p in pins):
                continue
            lt = label_tol if named else 0.6   # 无名导线的标签必须贴住端点
            if any(abs(end[0] - l[0]) <= lt and abs(end[1] - l[1]) <= lt for l in labels):
                continue
            touched = False
            for w2, j, seg2 in segs:
                if w2.id == w.id and j == i:
                    continue
                if point_on_segment(end, seg2, tol):
                    touched = True
                    break
            if touched:
                continue
            out.append(Finding(
                rule="S-WIRE-DANGLING", severity=SOFT,
                message=f"导线 {w.id} 的端点 {end} 悬空：没接引脚、没接其它导线、也没有标签",
                elements=[_el("wire", w.id, net=w.net)],
                geometry={"point": list(end)},
                suggest=["把该端接到目标引脚，或拉到同名标签锚点", "确认不是画废的线，直接删掉"],
            ))
    return out




def check_page_overflow(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """内容超出声明图框：page_conflict 时 H-OFF-PAGE 被跳过，这里单独判硬。"""
    dec = man.meta.get("page_declared")
    if not dec:
        return []
    sizes = {"A4": (1169.0, 826.0), "A3": (1654.0, 1169.0), "A2": (2339.0, 1654.0),
             "A5": (826.0, 584.0)}
    if isinstance(dec, str) and dec.upper() in sizes:
        dw, dh = sizes[dec.upper()]
    else:
        try:
            dw, dh = float(dec[0]), float(dec[1])
        except Exception:
            return []
    xs, ys = [], []
    for c in man.components:
        if c.body:
            xs += [c.body.x1, c.body.x2]; ys += [c.body.y1, c.body.y2]
    for l in man.labels:
        xs.append(l.x); ys.append(l.y)
    for w in man.wires:
        for x, y in w.points:
            xs.append(x); ys.append(y)
    if not xs:
        return []
    over_w = max(xs) - min(xs) - dw
    over_h = max(ys) - min(ys) - dh
    if over_w <= dw * 0.02 and over_h <= dh * 0.02:
        return []
    return [Finding(
        rule="H-CONTENT-OVERFLOW", severity=HARD,
        message=(f"内容尺寸 {max(xs)-min(xs):.0f}x{max(ys)-min(ys):.0f} 超出声明图框 "
                 f"{dw:.0f}x{dh:.0f}（宽超 {max(0,over_w):.0f}，高超 {max(0,over_h):.0f}）"),
        elements=[],
        geometry={
            "content": [round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)],
            "declared": [dw, dh],
            "over": [round(max(0.0, over_w), 2), round(max(0.0, over_h), 2)],
            "tolerance": [round(dw * 0.02, 2), round(dh * 0.02, 2)],
        },
        suggest=["压回原图框：按网重排、缩小间距", "或换更大的图框并同步声明尺寸"],
    )]


def check_page_unbound(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """页未绑定任何 board（软规则，默认关闭）：原理图游离在工程树之外。

    绑定关系来自 `.eprj3` 的 profile 索引；meta.bound 为 None 表示没有工程上下文，
    此时不报（不能把「不知道」当成「未绑定」）。
    """
    if not cfg.check_page_unbound:
        return []
    bound = man.meta.get("bound")
    if bound is None or bound:      # 未知工程上下文 / 已绑定，都不报
        return []
    title = man.meta.get("page_title") or man.meta.get("doc_uuid") or "(未命名页)"
    reason = man.meta.get("binding_reason") or "unbound"
    return [Finding(
        rule="S-PAGE-UNBOUND", severity=SOFT,
        message=f"图页「{title}」未绑定任何 board（{reason}），游离在工程树之外",
        elements=[_el("page", str(man.meta.get("doc_uuid") or ""),
                      project=man.meta.get("project_id") or "",
                      schematic=man.meta.get("schematic_uuid") or "")],
        geometry={"project_index": man.meta.get("project_index") or "",
                  "binding_reason": reason},
        suggest=["在嘉立创EDA里把该原理图挂到目标 board 下再导出",
                 "若是有意创建的自由图，可在 config 里保持 check_page_unbound=false"],
        penalty=cfg.weight.get("S-PAGE-UNBOUND", 1.0),
    )]


def check_net_orphan(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """孤网：只有一个引脚、且没有任何标签的网，通常是断线留下的 N$。"""
    out: list[Finding] = []
    labels = {l.net for l in man.labels if l.net}
    for n in man.nets:
        if len(n.pins) != 1:
            continue
        if n.name in labels:
            continue
        if (n.name or "").startswith("N$") or not n.name:
            ref, num = n.pins[0]
            out.append(Finding(
                rule="S-NET-ORPHAN", severity=SOFT,
                message=f"网络 {n.name or '(无名)'} 只连着 {ref} 的 {num} 脚，没有标签，疑似断线",
                elements=[_el("net", n.name or "N$")],
                suggest=["补线把它接到目标网络", "或补同名标签；确认是废网络就删线"],
            ))
    return out



def check_wire_pin_row(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """导线沿一排引脚穿过：一段导线同时压过 >=3 个引脚即为硬错（ESP12S/排针那种）。"""
    from .geometry import point_on_segment, polyline_segments
    pins = [(c.ref, p.number, p.at) for c in man.components if not _nonpart(c) for p in c.pins]
    out: list[Finding] = []
    for w in man.wires:
        for seg in polyline_segments(w.points):
            hit = [x for x in pins if point_on_segment(x[2], seg, 0.6)]
            if len(hit) < 3:
                continue
            out.append(Finding(
                rule="H-WIRE-PIN-ROW", severity=HARD,
                message=(f"导线 {w.id} 沿一排引脚穿过，压过 {len(hit)} 个引脚"
                         f"（{hit[0][0]}.{hit[0][1]} … {hit[-1][0]}.{hit[-1][1]}）"),
                elements=[_el("wire", w.id, net=w.net)],
                geometry={"points": [list(p) for p in seg], "pins": len(hit)},
                suggest=["把整排引脚的导线拆成每脚一段短桩", "改用网络标签，避免沿引脚排走线"],
            ))
    return out


def check_part_label_only(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """电阻/电容这类两端器件：两脚都只挂标签、一根导线都没有 → 软违规。"""
    out: list[Finding] = []
    labels = [(l.x, l.y) for l in man.labels]
    for c in man.components:
        if _nonpart(c) or len(c.pins) < 2:
            continue
        physically_wired = False
        for p in c.pins:
            for w in man.wires:
                for seg in polyline_segments(w.points):
                    if point_on_segment(p.at, seg, 0.6):
                        physically_wired = True
                        break
                if physically_wired:
                    break
            if physically_wired:
                break
        if physically_wired:
            continue
        covered = sum(1 for p in c.pins
                      if any(abs(p.at[0] - lx) <= 8.0 and abs(p.at[1] - ly) <= 8.0 for lx, ly in labels))
        if covered < len(c.pins):
            continue
        out.append(Finding(
            rule="S-PART-LABEL-ONLY", severity=SOFT,
            message=f"{c.ref} 的 {len(c.pins)} 个引脚全靠标签连接，没有任何导线",
            elements=[_comp_el(c)],
            suggest=["至少一端用导线连到相邻器件或电源网络",
                     "两个元件并排时优先用导线短接，标签留给跨模块网络"],
            penalty=cfg.weight["S-PART-LABEL-ONLY"],
        ))
    return out


POWER_RE = ("+", "VCC", "VDD", "VBAT", "VIN", "V5", "V3V3")


def _is_power(name: str) -> bool:
    n = (name or "").upper()
    return n.startswith("+") or any(k in n for k in ("VCC", "VDD", "VBAT", "VIN"))


def check_trunk_missing(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """同页同网 >=3 个引脚却没有一条共用导线（全靠标签连）→ 应该用干线。"""
    from .geometry import point_on_segment, polyline_segments
    out: list[Finding] = []
    segs_by_net: dict[str, list] = {}
    for w in man.wires:
        segs_by_net.setdefault(w.net or "", []).extend(polyline_segments(w.points))
    pins = {c.id: c for c in man.components if not _nonpart(c)}
    labels_by_net: dict[str, int] = {}
    for l in man.labels:
        labels_by_net[l.net or ""] = labels_by_net.get(l.net or "", 0) + 1
    for net in man.nets:
        if len(net.pins) < 3 or _is_power(net.name):
            continue
        on_wire = 0
        for (cid, num) in net.pins:
            c = pins.get(cid)
            if not c:
                continue
            for pin in c.pins:
                if str(pin.number) == str(num):
                    if any(point_on_segment(pin.at, seg, 0.6)
                           for seg in segs_by_net.get(net.name, [])):
                        on_wire += 1
                    break
        if on_wire >= 2 or labels_by_net.get(net.name, 0) < 2:
            continue
        out.append(Finding(
            rule="S-TRUNK-MISSING", severity=SOFT,
            message=(f"网络 {net.name} 有 {len(net.pins)} 个引脚，但只有 {on_wire} 个落在导线上，"
                     f"却用了 {labels_by_net.get(net.name, 0)} 个同名标签——应当用一条干线连起来"),
            elements=[_el("net", net.name or "")],
            suggest=["同页同网的多个脚用一条公共导线串起来（干线）",
                     "标签只留给跨页或跨模块的长距离连接"],
            penalty=cfg.weight["S-TRUNK-MISSING"],
        ))
    return out


def check_stub_short(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """从引脚引出的第一段太短（<8 单位）→ 会压引脚名/贴本体。"""
    from .geometry import polyline_segments
    out: list[Finding] = []
    pins = [p.at for c in man.components if not _nonpart(c) for p in c.pins]
    for w in man.wires:
        pts = list(w.points)
        if len(pts) < 2:
            continue
        for idx in (0, len(pts) - 2):
            a, b = pts[idx], pts[idx + 1]
            if not any(abs(a[0] - p[0]) <= 0.6 and abs(a[1] - p[1]) <= 0.6 for p in pins):
                continue
            length = abs(a[0] - b[0]) + abs(a[1] - b[1])
            if length >= cfg.min_stub_len:
                continue
            out.append(Finding(
                rule="S-STUB-SHORT", severity=SOFT,
                message=f"导线 {w.id} 从引脚只引出 {length:.0f} 单位（<{cfg.min_stub_len:.0f}），拐角会贴住引脚名",
                elements=[_el("wire", w.id, net=w.net)],
                geometry={"point": list(a), "length": round(length, 1)},
                suggest=[f"从引脚先垂直引出 ≥{cfg.min_stub_len:.0f} 单位，再拐弯"],
                penalty=cfg.weight["S-STUB-SHORT"],
            ))
    return out


def check_cap_orientation(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """跨电源/地的电容应竖放（90/270），横放会让极性和走线难读。"""
    out: list[Finding] = []
    net_of_pin = {}
    for net in man.nets:
        for (cid, num) in net.pins:
            net_of_pin[(cid, str(num))] = net.name
    for c in man.components:
        if _nonpart(c) or not str(c.ref).upper().startswith("C") or len(c.pins) != 2:
            continue
        names = [net_of_pin.get((c.id, str(p.number)), "") for p in c.pins]
        if not (any(_is_power(n) for n in names) and any(("GND" in (n or "").upper()) for n in names)):
            continue
        if abs(float(c.rotation or 0) % 180.0) < 45.0:
            out.append(Finding(
                rule="S-CAP-HORIZ", severity=SOFT,
                message=f"{c.ref} 跨在电源与地之间却横放（rotation={c.rotation:g}），极性与走线方向都难读",
                elements=[_comp_el(c)],
                suggest=["跨 +V/GND 的电容统一竖放（90°），上端接 +V 干线、下端接 GND 干线"],
                penalty=cfg.weight["S-CAP-HORIZ"],
            ))
    return out


def check_rail_side(man: Manifest, cfg: RulesConfig) -> list[Finding]:
    """电源标签应在页面上半、GND 标签在下半，符合自上而下的读图习惯。"""
    out: list[Finding] = []
    if not man.labels:
        return out
    ys = [l.y for l in man.labels]
    mid = (min(ys) + max(ys)) / 2.0
    for l in man.labels:
        name = (l.net or l.text or "").upper()
        if _is_power(name) and l.y < mid - 1:
            out.append(Finding(
                rule="S-RAIL-SIDE", severity=SOFT,
                message=f"电源标签 {l.text or l.net} 位于页面下半（y={l.y:g}），与「电源在上」的读图习惯相反",
                elements=[_el("label", l.id, text=l.text, net=l.net)],
                suggest=["把 +V 干线/标签移到页面上方，GND 移到下方"],
                penalty=cfg.weight["S-RAIL-SIDE"],
            ))
        elif "GND" in name and l.y > mid + 1:
            out.append(Finding(
                rule="S-RAIL-SIDE", severity=SOFT,
                message=f"GND 标签位于页面上半（y={l.y:g}），与「GND 在下」的读图习惯相反",
                elements=[_el("label", l.id, text=l.text, net=l.net)],
                suggest=["把 GND 干线/标签移到页面下方"],
                penalty=cfg.weight["S-RAIL-SIDE"],
            ))
    return out

ALL_CHECKS = ALL_CHECKS + (check_diagonal, check_wire_overlap,
                           check_label_orientation, check_label_excess,
                           check_label_only_pin, check_whitespace, check_underdrawn, check_module_gap,
                           check_wire_dangling, check_page_overflow, check_net_orphan,
                           check_page_unbound, check_wire_pin_row, check_part_label_only,
                           check_trunk_missing, check_stub_short,
                           check_cap_orientation, check_rail_side)


def run_rules(man: Manifest, cfg: RulesConfig | None = None) -> list[Finding]:
    cfg = cfg or RulesConfig()
    owners = _wire_owner_ids(man)
    findings: list[Finding] = []
    for check in ALL_CHECKS:
        if check.__name__ in ("check_wire_body", "check_wire_corridor"):
            findings.extend(check(man, cfg, owners))  # type: ignore[call-arg]
        else:
            findings.extend(check(man, cfg))  # type: ignore[call-arg]
    # 去重 + 排序：硬违规在前，其次按规则名
    seen: set[tuple] = set()
    uniq: list[Finding] = []
    for f in findings:
        k = f.key()
        if k in seen:
            continue
        seen.add(k)
        uniq.append(f)
    uniq.sort(key=lambda f: (f.severity != HARD, f.rule, f.message))
    return uniq
