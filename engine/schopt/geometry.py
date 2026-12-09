"""基础几何：矩形、线段、变换、网格推断。

内部坐标单位统一为「10 mil」(0.01 inch)，与嘉立创EDA专业版原理图文档一致；
如需其它单位，由 Manifest.units 记录并在导入时换算。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

EPS = 1e-6
Point = tuple[float, float]
Segment = tuple[Point, Point]


@dataclass(frozen=True)
class Rect:
    x1: float
    y1: float
    x2: float
    y2: float

    def __post_init__(self) -> None:
        x1, y1, x2, y2 = self.x1, self.y1, self.x2, self.y2
        if x1 > x2 or y1 > y2:
            object.__setattr__(self, "x1", min(x1, x2))
            object.__setattr__(self, "y1", min(y1, y2))
            object.__setattr__(self, "x2", max(x1, x2))
            object.__setattr__(self, "y2", max(y1, y2))

    # ---- 构造 ----
    @classmethod
    def from_points(cls, pts: Iterable[Point]) -> "Rect":
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if not xs:
            return cls(0, 0, 0, 0)
        return cls(min(xs), min(ys), max(xs), max(ys))

    @classmethod
    def from_box(cls, box: Sequence[float]) -> "Rect":
        x1, y1, x2, y2 = box
        return cls(x1, y1, x2, y2)

    # ---- 属性 ----
    @property
    def w(self) -> float:
        return self.x2 - self.x1

    @property
    def h(self) -> float:
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        return max(0.0, self.w) * max(0.0, self.h)

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) / 2.0

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) / 2.0

    def as_box(self) -> list[float]:
        return [round(self.x1, 4), round(self.y1, 4), round(self.x2, 4), round(self.y2, 4)]

    def corners(self) -> list[Point]:
        return [(self.x1, self.y1), (self.x2, self.y1), (self.x2, self.y2), (self.x1, self.y2)]

    # ---- 变形 ----
    def expanded(self, d: float) -> "Rect":
        return Rect(self.x1 - d, self.y1 - d, self.x2 + d, self.y2 + d)

    def inset(self, d: float) -> "Rect":
        dx = min(d, self.w / 2.0)
        dy = min(d, self.h / 2.0)
        return Rect(self.x1 + dx, self.y1 + dy, self.x2 - dx, self.y2 - dy)

    def union(self, other: "Rect") -> "Rect":
        return Rect(min(self.x1, other.x1), min(self.y1, other.y1),
                    max(self.x2, other.x2), max(self.y2, other.y2))

    # ---- 关系 ----
    def intersect_area(self, other: "Rect") -> float:
        w = min(self.x2, other.x2) - max(self.x1, other.x1)
        h = min(self.y2, other.y2) - max(self.y1, other.y1)
        if w <= 0 or h <= 0:
            return 0.0
        return w * h

    def intersects(self, other: "Rect") -> bool:
        return self.intersect_area(other) > EPS

    def overlaps(self, other: "Rect", pad: float = 0.0) -> bool:
        """边界包含的粗筛（用于线段包围盒这类零面积矩形）。"""
        return (self.x1 - pad <= other.x2 and other.x1 <= self.x2 + pad
                and self.y1 - pad <= other.y2 and other.y1 <= self.y2 + pad)

    def gap(self, other: "Rect") -> float:
        """两矩形间最短欧氏距离；相交为 0。"""
        dx = max(self.x1 - other.x2, other.x1 - self.x2, 0.0)
        dy = max(self.y1 - other.y2, other.y1 - self.y2, 0.0)
        return math.hypot(dx, dy)

    def contains_point(self, p: Point, tol: float = EPS) -> bool:
        return (self.x1 - tol <= p[0] <= self.x2 + tol
                and self.y1 - tol <= p[1] <= self.y2 + tol)

    def contains_rect(self, other: "Rect") -> bool:
        return (self.x1 - EPS <= other.x1 and other.x2 <= self.x2 + EPS
                and self.y1 - EPS <= other.y1 and other.y2 <= self.y2 + EPS)


# ---------------------------------------------------------------- 变换

def rotate_point(p: Point, deg: float) -> Point:
    """逆时针为正（与嘉立创EDA一致）。"""
    if abs(deg % 360.0) < EPS:
        return p
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def transform_local(local: Point, origin: Point, rotation: float, mirror: bool) -> Point:
    """符号局部坐标 -> 图纸绝对坐标。

    镜像先作用于局部 X，再旋转，最后平移。
    该顺序已用真实工程文件回验：97 个器件、225 个引脚中 211 个引脚坐标
    与导线端点精确重合（见 tests/test_easyeda_import.py）。
    """
    x, y = local
    if mirror:
        x = -x
    rx, ry = rotate_point((x, y), rotation)
    return (origin[0] + rx, origin[1] + ry)


def rotate_rect(local: Rect, origin: Point, rotation: float, mirror: bool) -> Rect:
    pts = [transform_local(p, origin, rotation, mirror) for p in local.corners()]
    return Rect.from_points(pts)


# ---------------------------------------------------------------- 线段

def point_on_segment(p: Point, seg: Segment, tol: float = 1e-3) -> bool:
    (x1, y1), (x2, y2) = seg
    cross = (x2 - x1) * (p[1] - y1) - (y2 - y1) * (p[0] - x1)
    if abs(cross) > tol * max(1.0, math.hypot(x2 - x1, y2 - y1)):
        return False
    return (min(x1, x2) - tol <= p[0] <= max(x1, x2) + tol
            and min(y1, y2) - tol <= p[1] <= max(y1, y2) + tol)


def clip_segment_rect(seg: Segment, rect: Rect) -> float:
    """Liang-Barsky 裁剪，返回线段落在矩形内的长度。"""
    (x1, y1), (x2, y2) = seg
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - rect.x1), (dx, rect.x2 - x1),
                 (-dy, y1 - rect.y1), (dy, rect.y2 - y1)):
        if abs(p) < EPS:
            if q < 0:
                return 0.0
            continue
        t = q / p
        if p < 0:
            if t > t1:
                return 0.0
            if t > t0:
                t0 = t
        else:
            if t < t0:
                return 0.0
            if t < t1:
                t1 = t
    if t1 <= t0:
        return 0.0
    return (t1 - t0) * math.hypot(dx, dy)


def segment_rect_penetration(seg: Segment, rect: Rect, tol: float = 0.5) -> float:
    """导线穿入矩形内部的长度（贴边不算）。rect 先用 tol 内缩。"""
    if rect.w <= 2 * tol or rect.h <= 2 * tol:
        return clip_segment_rect(seg, rect)
    return clip_segment_rect(seg, rect.inset(tol))


def segment_length(seg: Segment) -> float:
    return math.hypot(seg[1][0] - seg[0][0], seg[1][1] - seg[0][1])


def is_orthogonal(seg: Segment, tol: float = 1e-3) -> bool:
    (x1, y1), (x2, y2) = seg
    return abs(x1 - x2) <= tol or abs(y1 - y2) <= tol


def segments_cross(a: Segment, b: Segment, tol: float = 1e-3) -> Point | None:
    """返回两线段内部交点（端点相接不算交叉）。"""
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b
    den = (x2 - x1) * (y4 - y3) - (y2 - y1) * (x4 - x3)
    if abs(den) < 1e-9:
        return None
    t = ((x3 - x1) * (y4 - y3) - (y3 - y1) * (x4 - x3)) / den
    u = ((x3 - x1) * (y2 - y1) - (y3 - y1) * (x2 - x1)) / den
    if not (tol < t < 1 - tol and tol < u < 1 - tol):
        return None
    return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))


def parallel_overlap(a: Segment, b: Segment, tol: float = 0.5) -> tuple[float, float] | None:
    """两条同向轴对齐线段的重叠区间长度与垂直间距；不平行/不重叠返回 None。"""
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b
    a_h = abs(y1 - y2) <= tol
    b_h = abs(y3 - y4) <= tol
    a_v = abs(x1 - x2) <= tol
    b_v = abs(x3 - x4) <= tol
    if a_h and b_h:
        dist = abs(y1 - y3)
        lo, hi = max(min(x1, x2), min(x3, x4)), min(max(x1, x2), max(x3, x4))
        if hi - lo > tol and dist > tol:
            return (hi - lo, dist)
    elif a_v and b_v:
        dist = abs(x1 - x3)
        lo, hi = max(min(y1, y2), min(y3, y4)), min(max(y1, y2), max(y3, y4))
        if hi - lo > tol and dist > tol:
            return (hi - lo, dist)
    return None


def polyline_segments(points: Sequence[Point]) -> list[Segment]:
    return [(points[i], points[i + 1]) for i in range(len(points) - 1)]


def polyline_length(points: Sequence[Point]) -> float:
    return sum(segment_length(s) for s in polyline_segments(points))


def polyline_bends(points: Sequence[Point], tol: float = 1e-3) -> int:
    """拐点数 = 方向变化次数。"""
    if len(points) < 3:
        return 0
    dirs: list[tuple[int, int]] = []
    for (x1, y1), (x2, y2) in polyline_segments(points):
        dx, dy = x2 - x1, y2 - y1
        if abs(dx) <= tol and abs(dy) <= tol:
            continue
        if abs(dx) >= abs(dy):
            dirs.append((1 if dx > 0 else -1, 0))
        else:
            dirs.append((0, 1 if dy > 0 else -1))
    return sum(1 for i in range(1, len(dirs)) if dirs[i] != dirs[i - 1])


def simplify_polyline(points: Sequence[Point], tol: float = 1e-3) -> list[Point]:
    """去掉重复点与共线中间点。"""
    out: list[Point] = []
    for p in points:
        if out and abs(out[-1][0] - p[0]) <= tol and abs(out[-1][1] - p[1]) <= tol:
            continue
        out.append(p)
    i = 1
    while i < len(out) - 1:
        x1, y1 = out[i - 1]
        x2, y2 = out[i]
        x3, y3 = out[i + 1]
        cross = (x2 - x1) * (y3 - y1) - (y2 - y1) * (x3 - x1)
        if abs(cross) <= tol * max(1.0, math.hypot(x3 - x1, y3 - y1)):
            out.pop(i)
        else:
            i += 1
    return out


# ---------------------------------------------------------------- 网格

def infer_grid(values: Iterable[float], candidates: Sequence[float] = (0.5, 1, 2, 2.5, 5, 10),
               coverage: float = 0.95) -> float:
    """从坐标值推断网格步长：取覆盖率达到 coverage 的最大候选值。"""
    vals = [v for v in values if v is not None]
    if not vals:
        return 1.0
    best = candidates[0]
    for step in candidates:
        hits = sum(1 for v in vals if abs(round(v / step) * step - v) <= 0.05)
        if hits / len(vals) >= coverage:
            best = step
    return float(best)


def snap(v: float, grid: float) -> float:
    return round(v / grid) * grid if grid else v
