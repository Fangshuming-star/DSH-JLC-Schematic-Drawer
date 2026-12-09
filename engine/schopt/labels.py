"""网络标签文本度量与包围盒估算。

标签锚点位于文本包围盒的「最左下角」（用户确认），因此矩形由锚点沿文本方向
外推：局部框 (0,-h)..(w,0)，再按标签旋转角旋转后取 AABB。

字符宽度系数是「逻辑估算」而非实测：ASCII 0.60、数字/小数点 0.55、全角 1.00，
之后由 `schopt calibrate` 用真实工程校准（用户确认先估算后校准）。
"""
from __future__ import annotations

from dataclasses import dataclass

from .geometry import Rect, rotate_point

# 全角字符区间（含中文、中文标点、全角符号）
_FULLWIDTH_RANGES = (
    (0x1100, 0x115F), (0x2E80, 0x303E), (0x3041, 0x33FF),
    (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xA000, 0xA4CF),
    (0xAC00, 0xD7A3), (0xF900, 0xFAFF), (0xFE30, 0xFE4F),
    (0xFF00, 0xFF60), (0xFFE0, 0xFFE6),
)


@dataclass
class FontMetrics:
    height: float = 6.0        # 字高（与坐标单位一致）
    ascii_ratio: float = 0.60
    digit_ratio: float = 0.55
    full_ratio: float = 1.00
    line_gap: float = 0.0      # 多行文本行距，0 表示按 1.2*height
    pad: float = 1.0           # 文本两侧留白

    def to_dict(self) -> dict:
        return {
            "height": self.height, "ascii_ratio": self.ascii_ratio,
            "digit_ratio": self.digit_ratio, "full_ratio": self.full_ratio,
            "pad": self.pad,
        }

    @classmethod
    def from_dict(cls, d: dict | None) -> "FontMetrics":
        d = d or {}
        return cls(
            height=float(d.get("height", 6.0)),
            ascii_ratio=float(d.get("ascii_ratio", 0.60)),
            digit_ratio=float(d.get("digit_ratio", 0.55)),
            full_ratio=float(d.get("full_ratio", 1.00)),
            pad=float(d.get("pad", 1.0)),
        )


def is_fullwidth(ch: str) -> bool:
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _FULLWIDTH_RANGES)


def char_units(ch: str, m: FontMetrics) -> float:
    if ch in " \t":
        return m.ascii_ratio * 0.5
    if is_fullwidth(ch):
        return m.full_ratio
    if ch.isdigit() or ch in ".,:+-":
        return m.digit_ratio
    return m.ascii_ratio


def text_width(text: str, m: FontMetrics) -> float:
    lines = (text or "").split("\n")
    longest = max(lines, key=lambda s: sum(char_units(c, m) for c in s)) if lines else ""
    return sum(char_units(c, m) for c in longest) * m.height


def text_height(text: str, m: FontMetrics) -> float:
    n = max(1, len((text or "").split("\n")))
    gap = m.line_gap or (m.height * 1.2)
    return n * gap


def label_rect(anchor: tuple[float, float], rotation: float, text: str,
               m: FontMetrics) -> Rect:
    """锚点在左下角，文本沿 rotation 方向延伸。"""
    w = text_width(text, m) + 2 * m.pad
    h = text_height(text, m)
    local = [(0.0, 0.0), (w, 0.0), (w, -h), (0.0, -h)]
    pts = []
    for lx, ly in local:
        rx, ry = rotate_point((lx, ly), rotation)
        pts.append((anchor[0] + rx, anchor[1] + ry))
    return Rect.from_points(pts)
