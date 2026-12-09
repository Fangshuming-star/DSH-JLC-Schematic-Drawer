"""SVG 渲染：把清单和违规项画成可直接看的图页预览。

用途：作为「证据」——审核结论必须能被人一眼核对，而不是只有 JSON。
注意：这是预览图，不是交付用的原理图；文字按估算框绘制。
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from xml.sax.saxutils import escape

from .geometry import Rect, polyline_segments
from .easyeda import _nonpart
from .model import Manifest

PALETTE = ["#1f6feb", "#2da44e", "#bf3989", "#8250df", "#bc4c00",
           "#0a7ea4", "#6e7781", "#953800", "#116329", "#5a3e8e"]


def _net_color(net: str | None) -> str:
    h = int(hashlib.sha1((net or "").encode("utf-8")).hexdigest()[:8], 16)
    return PALETTE[h % len(PALETTE)]


def render_svg(man: Manifest, report: dict, out_path: str | Path,
               title: str | None = None) -> Path:
    content = man.bounds().union(man.page)
    b = content.expanded(30)
    w, h = max(b.w, 10), max(b.h, 10)
    out: list[str] = []
    push = out.append

    push(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.1f} {h:.1f}" '
         f'width="{min(1800, w):.0f}" font-family="Segoe UI,Microsoft YaHei,sans-serif">')
    push('<style>'
         '.body{fill:#eef1f5;stroke:#5b6570;stroke-width:1.2}'
         '.pin{stroke:#5b6570;stroke-width:1}'
         '.wire{fill:none;stroke-width:1.6;stroke-linecap:round}'
         '.label{fill:#fff8d6;stroke:#b58900;stroke-width:1}'
         '.mod{fill:none;stroke:#9aa4ae;stroke-dasharray:6 6;stroke-width:1}'
         '.hard{fill:none;stroke:#d1242f;stroke-width:2.4}'
         '.hardf{fill:#d1242f;fill-opacity:.18;stroke:#d1242f;stroke-width:1.6}'
         '.soft{fill:none;stroke:#fb8500;stroke-width:1.6;stroke-dasharray:4 3}'
         '.t{fill:#24292f;font-size:13px}'
         '.ts{fill:#57606a;font-size:11px}'
         '.tag{fill:#d1242f;font-size:11px;font-weight:600}'
         '.tagsoft{fill:#b35c00;font-size:11px}'
         '</style>')
    # 背景
    push(f'<rect x="0" y="0" width="{w:.1f}" height="{h:.1f}" fill="#ffffff"/>')
    # 坐标变换：SVG y 向下，图纸 y 向上（负值即向下），统一取 sy = -y
    ox, oy = b.x1, -b.y2

    def X(x: float) -> float:
        return x - ox

    def Y(y: float) -> float:
        return -y - oy

    def rect(r: Rect, cls: str, extra: str = "") -> None:
        push(f'<rect x="{X(r.x1):.1f}" y="{Y(r.y2):.1f}" width="{r.w:.1f}" height="{r.h:.1f}" '
             f'class="{cls}" {extra}/>')

    def line(x1: float, y1: float, x2: float, y2: float, cls: str, extra: str = "") -> None:
        push(f'<line x1="{X(x1):.1f}" y1="{Y(y1):.1f}" x2="{X(x2):.1f}" y2="{Y(y2):.1f}" '
             f'class="{cls}" {extra}/>')

    # 图页边框
    rect(man.page, "mod", 'stroke="#24292f" stroke-dasharray="none" stroke-width="1.5"')

    # 功能岛
    for m in man.modules:
        if m.rect and len(m.component_ids) > 1:
            rect(m.rect.expanded(8), "mod")
            push(f'<text x="{X(m.rect.x1) - 6:.1f}" y="{Y(m.rect.y2) - 6:.1f}" class="ts">{escape(m.name)}</text>')

    # 器件主体 + 引脚 + 位号
    for c in man.components:
        if _nonpart(c):
            continue
        if c.body:
            is_hard = any(f["rule"] == "H-COMP-OVERLAP" and c.id in [e.get("id") for e in f["elements"]]
                          for f in report["findings"])
            rect(c.body, "hardf" if is_hard else "body")
            push(f'<text x="{X(c.body.cx):.1f}" y="{Y(c.body.cy):.1f}" class="t" '
                 f'text-anchor="middle" dominant-baseline="middle">{escape(c.ref)}</text>')
        for p in c.pins:
            import math
            inward = math.radians(p.direction + 180)
            L = p.length or 6.0
            line(p.at[0], p.at[1], p.at[0] + L * math.cos(inward), p.at[1] + L * math.sin(inward), "pin")

    # 导线
    for w in man.wires:
        color = _net_color(w.net)
        for a, bpt in polyline_segments(w.points):
            hit = any(f["rule"] == "H-WIRE-BODY" and w.id in [e.get("id") for e in f["elements"]]
                      for f in report["findings"])
            line(a[0], a[1], bpt[0], bpt[1], "wire",
                 f'stroke="{("#d1242f" if hit else color)}"')
        if w.net:
            mid = w.points[len(w.points) // 2]
            push(f'<text x="{X(mid[0]) + 3:.1f}" y="{Y(mid[1]) - 3:.1f}" class="ts" '
                 f'fill="{color}">{escape(w.net)}</text>')

    # 网络标签
    for l in man.labels:
        if not l.rect:
            continue
        rect(l.rect, "label")
        push(f'<text x="{X(l.rect.x1) + 2:.1f}" y="{Y(l.rect.y2) + 11:.1f}" class="ts">'
             f'{escape(l.text)}</text>')

    # 违规标注
    hard_i = 0
    soft_i = 0
    for f in report["findings"]:
        if f["severity"] == "hard":
            hard_i += 1
            for e in f["elements"]:
                if e.get("bbox"):
                    r = Rect.from_box(e["bbox"])
                    rect(r, "hard")
            g = f.get("geometry") or {}
            for key in ("label_rect", "a", "b", "rect"):
                box = g.get(key)
                if isinstance(box, list) and len(box) == 4:
                    rect(Rect.from_box(box), "hard")
            tag = f"H{hard_i} {f['rule']}"
            pos = _tag_pos(f, X, Y)
            push(f'<text x="{pos[0]:.1f}" y="{pos[1]:.1f}" class="tag">{escape(tag)}</text>')
        else:
            soft_i += 1
            if soft_i > 40:
                continue
            g = f.get("geometry") or {}
            for key in ("corridor",):
                box = g.get(key)
                if isinstance(box, list) and len(box) == 4:
                    rect(Rect.from_box(box), "soft")

    # 标题与图例
    c = report["counts"]
    head = title or report["page"].get("title") or Path(str(report["source"].get("path", ""))).stem
    push(f'<text x="12" y="22" class="t" font-size="16" font-weight="700">'
         f'{escape(str(head))}</text>')
    push(f'<text x="12" y="40" class="ts">判定 {report["verdict"].upper()} · 得分 {report["score"]} · '
         f'硬违规 {c["hard"]} · 软违规 {c["soft"]} · 器件 {report["metrics"]["components"]} · '
         f'导线 {report["metrics"]["segments"]} 段 · 标签 {report["metrics"]["labels"]}</text>')
    push(f'<text x="12" y="56" class="ts">红色=硬违规（必须修） 橙色虚线=软违规（扣分/可优化） '
         f'蓝线=网络导线（颜色随网络）</text>')
    push('</svg>')
    p = Path(out_path)
    p.write_text("\n".join(out), encoding="utf-8")
    return p


def _tag_pos(f: dict, X, Y) -> tuple[float, float]:
    g = f.get("geometry") or {}
    for key in ("a", "b", "label_rect", "rect", "body"):
        box = g.get(key)
        if isinstance(box, list) and len(box) == 4:
            r = Rect.from_box(box)
            return X(r.x1), Y(r.y2) - 4
    for e in f.get("elements", []):
        if e.get("bbox"):
            r = Rect.from_box(e["bbox"])
            return X(r.x1), Y(r.y2) - 4
    return 14.0, 70.0
