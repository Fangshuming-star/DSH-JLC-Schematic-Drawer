"""清单数据模型：器件 / 引脚 / 导线 / 网络标签 / 模块 / 图纸。

这是 Python 引擎与执行层（嘉立创EDA 桥接、上游 AI）之间的唯一契约。
所有坐标均使用 `Manifest.unit_mils` 指定的单位（默认 10 mil）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .geometry import Rect, polyline_bends, polyline_length, simplify_polyline

MANIFEST_SCHEMA = "schopt/manifest/1"


@dataclass
class Pin:
    number: str
    name: str = ""
    at: tuple[float, float] = (0.0, 0.0)
    direction: float = 0.0          # 引脚朝外的角度，0=右 90=上 180=左 270=下
    length: float = 0.0
    local: tuple[float, float] | None = None
    connected: bool = False         # 由导入/布线阶段回填
    net: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"number": self.number, "at": _pt(self.at), "direction": self.direction}
        if self.name:
            d["name"] = self.name
        if self.length:
            d["length"] = self.length
        if self.net:
            d["net"] = self.net
        if self.connected:
            d["connected"] = True
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Pin":
        return cls(
            number=str(d.get("number", "")),
            name=d.get("name", "") or "",
            at=_pt_in(d.get("at", (0, 0))),
            direction=float(d.get("direction", 0) or 0),
            length=float(d.get("length", 0) or 0),
            net=d.get("net"),
            connected=bool(d.get("connected")),
        )


@dataclass
class Component:
    id: str
    ref: str
    part: str = ""
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0
    mirror: bool = False
    body: Rect | None = None        # 绝对坐标下的符号主体（禁止穿越区）
    body_local: Rect | None = None  # 符号局部坐标下的主体
    pins: list[Pin] = field(default_factory=list)
    module: str | None = None
    attrs: dict[str, Any] = field(default_factory=dict)
    z: float = 0.0

    @property
    def corridor(self) -> Rect | None:
        """引脚引出走廊的外界（主体外扩，仅用于软违规判定）。"""
        return self.body.expanded(self.attrs.get("_corridor", 6.0)) if self.body else None

    def pin(self, number: str) -> Pin | None:
        for p in self.pins:
            if p.number == str(number):
                return p
        return None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.id, "ref": self.ref, "part": self.part,
            "x": _r(self.x), "y": _r(self.y), "rotation": _r(self.rotation),
            "mirror": self.mirror,
            "pins": [p.to_dict() for p in self.pins],
        }
        if self.body:
            d["body"] = self.body.as_box()
        if self.module:
            d["module"] = self.module
        if self.attrs:
            d["attrs"] = {k: v for k, v in self.attrs.items() if not k.startswith("_")}
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Component":
        body = Rect.from_box(d["body"]) if d.get("body") else None
        return cls(
            id=str(d.get("id", "")), ref=str(d.get("ref", "")), part=d.get("part", "") or "",
            x=float(d.get("x", 0) or 0), y=float(d.get("y", 0) or 0),
            rotation=float(d.get("rotation", 0) or 0), mirror=bool(d.get("mirror", False)),
            body=body, body_local=Rect.from_box(d["body_local"]) if d.get("body_local") else None,
            pins=[Pin.from_dict(p) for p in d.get("pins", [])],
            module=d.get("module"), attrs=dict(d.get("attrs") or {}),
        )


@dataclass
class Wire:
    id: str
    points: list[tuple[float, float]]
    net: str | None = None
    attrs: dict[str, Any] = field(default_factory=dict)

    @property
    def bends(self) -> int:
        return polyline_bends(self.points)

    @property
    def length(self) -> float:
        return polyline_length(self.points)

    def normalized(self) -> "Wire":
        return Wire(self.id, simplify_polyline(self.points), self.net, dict(self.attrs))

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"id": self.id, "points": [_pt(p) for p in self.points]}
        if self.net:
            d["net"] = self.net
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Wire":
        return cls(id=str(d.get("id", "")), points=[_pt_in(p) for p in d.get("points", [])],
                   net=d.get("net"), attrs=dict(d.get("attrs") or {}))


@dataclass
class Label:
    id: str
    text: str
    net: str
    x: float
    y: float
    rotation: float = 0.0
    kind: str = "global"            # global | local
    rect: Rect | None = None
    attrs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"id": self.id, "text": self.text, "net": self.net,
                             "x": _r(self.x), "y": _r(self.y), "rotation": _r(self.rotation),
                             "kind": self.kind}
        if self.rect:
            d["rect"] = self.rect.as_box()
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Label":
        return cls(id=str(d.get("id", "")), text=d.get("text", "") or "", net=d.get("net", "") or "",
                   x=float(d.get("x", 0) or 0), y=float(d.get("y", 0) or 0),
                   rotation=float(d.get("rotation", 0) or 0), kind=d.get("kind", "global"),
                   rect=Rect.from_box(d["rect"]) if d.get("rect") else None)


@dataclass
class Net:
    name: str
    pins: list[tuple[str, str]] = field(default_factory=list)   # (component_id, pin_number)
    modules: list[str] = field(default_factory=list)
    kind: str = "auto"              # wire | label | auto
    attrs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "pins": [list(p) for p in self.pins],
                "modules": list(self.modules), "kind": self.kind}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Net":
        return cls(name=d.get("name", ""), pins=[tuple(p) for p in d.get("pins", [])],
                   modules=list(d.get("modules") or []), kind=d.get("kind", "auto"))


@dataclass
class Module:
    name: str
    rect: Rect | None = None
    component_ids: list[str] = field(default_factory=list)
    attrs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"name": self.name, "components": list(self.component_ids)}
        if self.rect:
            d["rect"] = self.rect.as_box()
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Module":
        return cls(name=d.get("name", ""),
                   rect=Rect.from_box(d["rect"]) if d.get("rect") else None,
                   component_ids=list(d.get("components") or []))


@dataclass
class Manifest:
    page: Rect
    components: list[Component] = field(default_factory=list)
    wires: list[Wire] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    nets: list[Net] = field(default_factory=list)
    modules: list[Module] = field(default_factory=list)
    unit_mils: float = 10.0
    grid: float = 1.0
    source: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    # ---- 索引 ----
    def comp(self, cid: str) -> Component | None:
        for c in self.components:
            if c.id == cid:
                return c
        return None

    @property
    def bodies(self) -> list[tuple[Component, Rect]]:
        return [(c, c.body) for c in self.components if c.body]

    def nets_by_name(self) -> dict[str, Net]:
        return {n.name: n for n in self.nets}

    def bounds(self) -> Rect:
        pts: list[tuple[float, float]] = []
        for c in self.components:
            if c.body:
                pts += c.body.corners()
        for w in self.wires:
            pts += w.points
        for l in self.labels:
            if l.rect:
                pts += l.rect.corners()
        return Rect.from_points(pts) if pts else Rect(0, 0, 0, 0)

    # ---- 序列化 ----
    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": MANIFEST_SCHEMA,
            "page": self.page.as_box(),
            "unit_mils": self.unit_mils,
            "grid": self.grid,
            "source": self.source,
            "meta": self.meta,
            "modules": [m.to_dict() for m in self.modules],
            "components": [c.to_dict() for c in self.components],
            "wires": [w.to_dict() for w in self.wires],
            "labels": [l.to_dict() for l in self.labels],
            "nets": [n.to_dict() for n in self.nets],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Manifest":
        return cls(
            page=Rect.from_box(d.get("page", (0, 0, 1000, 700))),
            components=[Component.from_dict(c) for c in d.get("components", [])],
            wires=[Wire.from_dict(w) for w in d.get("wires", [])],
            labels=[Label.from_dict(l) for l in d.get("labels", [])],
            nets=[Net.from_dict(n) for n in d.get("nets", [])],
            modules=[Module.from_dict(m) for m in d.get("modules", [])],
            unit_mils=float(d.get("unit_mils", 10) or 10),
            grid=float(d.get("grid", 1) or 1),
            source=dict(d.get("source") or {}),
            meta=dict(d.get("meta") or {}),
        )


# ---------------------------------------------------------------- 小工具

def _r(v: float, nd: int = 4) -> float:
    return round(float(v), nd)


def _pt(p: tuple[float, float]) -> list[float]:
    return [round(float(p[0]), 4), round(float(p[1]), 4)]


def _pt_in(p: Any) -> tuple[float, float]:
    if isinstance(p, dict):
        return (float(p.get("x", 0)), float(p.get("y", 0)))
    return (float(p[0]), float(p[1]))
