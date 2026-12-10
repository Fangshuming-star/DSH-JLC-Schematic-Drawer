"""绘图基元：relabel（删冗余标签 + 用正交实线接回同网）。

只做计划，不写 EDA。输出 ops 供 EDA CLI 执行。
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from .geometry import point_on_segment, polyline_segments, segment_rect_penetration
from .model import Manifest
from .easyeda import _nonpart


def _seg_bad(seg, bodies, owner_ids, existing) -> str | None:
    (x1, y1), (x2, y2) = seg
    if abs(x1 - x2) > 0.6 and abs(y1 - y2) > 0.6:
        return "斜线"
    for c, r in bodies:
        if c.id in owner_ids:
            continue
        if segment_rect_penetration(seg, r, tol=0.5) > 0.5:
            return f"穿 {c.ref}"
    for s in existing:
        (a1, b1), (a2, b2) = s
        if abs(y1 - y2) <= 0.6 and abs(a1 - b1) <= 0.6 and abs(y1 - a1) <= 0.6:
            lo = max(min(x1, x2), min(a1, b1))
            hi = min(max(x1, x2), max(a1, b1))
            if hi - lo > 1:
                return "与已有线重合"
        elif abs(x1 - x2) <= 0.6 and abs(a1 - b1) <= 0.6 and abs(x1 - a1) <= 0.6:
            lo = max(min(y1, y2), min(a1, b1))
            hi = min(max(y1, y2), max(a1, b1))
            if hi - lo > 1:
                return "与已有线重合"
    return None


def _orth(src, dst, first_horizontal: bool):
    (x1, y1), (x2, y2) = src, dst
    if abs(x1 - x2) < 0.6 or abs(y1 - y2) < 0.6:
        return [src, dst]
    mid = (x2, y1) if first_horizontal else (x1, y2)
    return [src, mid, dst]


def plan_relabel(man: Manifest, keep_per_net: int = 1, limit: int = 40) -> dict[str, Any]:
    by_net: dict[str, list] = defaultdict(list)
    for l in man.labels:
        if l.net:
            by_net[l.net].append(l)
    pins_by_net: dict[str, list] = defaultdict(list)
    for c in man.components:
        if _nonpart(c):
            continue
        for p in c.pins:
            if p.net:
                pins_by_net[p.net].append((c, p))

    bodies = [(c, c.body) for c in man.components if c.body and not _nonpart(c)]
    existing = [s for w in man.wires for s in polyline_segments(w.points)]
    ops: list[dict] = []
    skipped: list[dict] = []

    for net, labels in by_net.items():
        if len(labels) <= keep_per_net:
            continue
        keep = labels[0]
        pins = pins_by_net.get(net, [])
        targets = [p.at for _, p in pins if not (abs(p.at[0] - keep.x) < 0.6 and abs(p.at[1] - keep.y) < 0.6)]
        if not targets:
            continue
        for l in labels[keep_per_net:]:
            if len(ops) >= limit:
                break
            src = (l.x, l.y)
            # 标签通常挂在导线上：只要锚点落在同网导线或引脚上，删掉后补线即可保持连通
            on_pin = any(abs(p.at[0] - src[0]) <= 1.5 and abs(p.at[1] - src[1]) <= 1.5 for _, p in pins)
            on_wire = any(w.net == net and any(point_on_segment(src, seg, 0.6) for seg in polyline_segments(w.points))
                          for w in man.wires)
            # 锚点与目标若已在同一条同网导线上，删标补线只是重复走线，跳过
            same_wire = False
            for w in man.wires:
                if w.net != net:
                    continue
                segs_w = list(polyline_segments(w.points))
                on_src = any(point_on_segment(src, seg, 0.6) for seg in segs_w)
                if not on_src:
                    continue
                for t in targets:
                    if any(point_on_segment(t, seg, 0.6) for seg in segs_w):
                        same_wire = True
                        break
                if same_wire:
                    break
            if same_wire:
                skipped.append({"net": net, "label": l.id, "at": src,
                                "reason": "锚点与目标已同线，补线属重复"})
                continue
            if not (on_pin or on_wire):
                skipped.append({"net": net, "label": l.id, "at": src,
                                "reason": "标签锚点不在同网导线或引脚上，删掉会断网"})
                continue
            owner = set()
            order = sorted(targets, key=lambda t: abs(t[0] - src[0]) + abs(t[1] - src[1]))
            chosen = None
            for t in order[:5]:
                for first_h in (True, False):
                    pts = _orth(src, t, first_h)
                    bad = None
                    for a, b in zip(pts, pts[1:]):
                        bad = _seg_bad((a, b), bodies, owner, existing)
                        if bad:
                            break
                    if not bad:
                        chosen = (pts, t)
                        break
                if chosen:
                    break
            if not chosen:
                skipped.append({"net": net, "label": l.id, "at": src, "reason": "找不到不穿体、不重合的正交路径"})
                continue
            pts, t = chosen
            ops.append({
                "net": net,
                "delete_label": {"id": l.id, "at": src},
                "wire": [list(p) for p in pts],
                "connect_to": list(t),"wire_named": False,
                "note": "先画 wire，再删该标签；改完立刻 verify 确认无新增悬空/穿体",
            })
            existing.extend([(a, b) for a, b in zip(pts, pts[1:])])

    return {"ok": True, "action": "relabel", "ops": ops, "skipped": skipped,
            "summary": f"可减标签 {len(ops)} 个，跳过 {len(skipped)} 个"}


def plan_bus(man: Manifest, radius: float = 80.0, limit: int = 6) -> dict[str, Any]:
    """把同网、彼此较近的标签合并成母线；按 y 聚簇，每簇一条母线。"""
    bodies = [(c, c.body) for c in man.components if c.body and not _nonpart(c)]
    existing = [s for w in man.wires for s in polyline_segments(w.points)]
    by_net: dict[str, list] = defaultdict(list)
    for l in man.labels:
        if l.net:
            by_net[l.net].append(l)
    ops: list[dict] = []
    skipped: list[dict] = []

    for net, labels in by_net.items():
        if len(labels) < 2 or len(ops) >= limit:
            continue
        def cluster_by(axis_key, gap):
            ordered = sorted(labels, key=axis_key)
            groups: list[list] = []
            for l in ordered:
                if groups and abs(axis_key(l) - axis_key(groups[-1][-1])) <= gap:
                    groups[-1].append(l)
                else:
                    groups.append([l])
            return [g for g in groups if len(g) >= 2]

        h_groups = cluster_by(lambda l: l.y, radius)
        v_groups = cluster_by(lambda l: l.x, radius)
        clusters: list[list] = h_groups if len(h_groups) >= len(v_groups) else v_groups
        force_vertical = clusters is v_groups
        made = 0
        for group in clusters:
            if len(group) < 2 or len(ops) >= limit:
                continue
            xs = [l.x for l in group]
            ys = [l.y for l in group]
            horizontal = not force_vertical
            spine_at = (sorted(ys)[len(ys) // 2] if horizontal else sorted(xs)[len(xs) // 2])
            drops = []
            ok = True
            for l in group:
                if horizontal:
                    if abs(l.y - spine_at) < 0.6:
                        continue
                    if abs(l.y - spine_at) > radius:
                        ok = False
                        break
                    seg = ((l.x, l.y), (l.x, spine_at))
                    drop = [[l.x, l.y], [l.x, spine_at]]
                else:
                    if abs(l.x - spine_at) < 0.6:
                        continue
                    if abs(l.x - spine_at) > radius:
                        ok = False
                        break
                    seg = ((l.x, l.y), (spine_at, l.y))
                    drop = [[l.x, l.y], [spine_at, l.y]]
                bad = _seg_bad(seg, bodies, set(), existing)
                if bad:
                    skipped.append({"net": net, "label": l.id, "reason": f"支线受阻：{bad}"})
                    ok = False
                    break
                drops.append(drop)
            if not ok:
                continue
            if horizontal:
                lo, hi = min(xs), max(xs)
                if hi - lo < 1:
                    continue
                spine = [[lo, spine_at], [hi, spine_at]]
            else:
                lo, hi = min(ys), max(ys)
                if hi - lo < 1:
                    continue
                spine = [[spine_at, lo], [spine_at, hi]]
            if _seg_bad((tuple(spine[0]), tuple(spine[1])), bodies, set(), existing):
                skipped.append({"net": net, "reason": "母线本体受阻"})
                continue
            ops.append({
                "net": net, "spine": spine, "drops": drops,
                "keep_label": {"id": group[0].id, "at": [group[0].x, group[0].y]},
                "delete_labels": [{"id": l.id, "at": [l.x, l.y]} for l in group[1:]],
                "note": "先画母线+支线，再删其余标签；保留 keep_label；改完立刻 verify",
            })
            existing.append((tuple(spine[0]), tuple(spine[1])))
            made += 1
        if made == 0 and len(labels) >= 2:
            skipped.append({"net": net, "reason": "无可用聚类（间距过大或受阻），建议保留标签"})

    return {"ok": True, "action": "bus", "ops": ops, "skipped": skipped,
            "summary": f"可合并母线 {len(ops)} 条，跳过 {len(skipped)} 处"}


def simulate(page: str, plan: dict[str, Any], min_score: float = 94.0) -> dict[str, Any]:
    """把 ops 预演到 manifest 上，离线预测改完后的分数（不写 EDA）。"""
    from .cli import _manifest_from_any
    from .easyeda import ImportConfig, _link_nets
    from .model import Wire
    from .verify import verify

    man, _ = _manifest_from_any(page, 0, 8.0)
    before = verify(man, None, min_score)

    wires = list(man.wires)
    labels = list(man.labels)
    wire_net = {w.id: (w.net or "") for w in wires if w.net}
    added = 0
    removed = 0
    idx = 0
    for op in plan.get("ops", []):
        segs = op.get("wire") or op.get("drops") or []
        if op.get("wire"):
            segs = [op["wire"]]
        if op.get("spine"):
            segs = [op["spine"]] + list(op.get("drops") or [])
        net = op.get("net") or ""
        for pts in segs:
            if not pts or len(pts) < 2:
                continue
            idx += 1
            w = Wire(id=f"plan{idx}", points=[(float(x), float(y)) for x, y in pts], net=net)
            wires.append(w)
            wire_net[w.id] = net
            added += 1
        dels = list(op.get("delete_labels") or [])
        if op.get("delete_label"):
            dels.append(op["delete_label"])
        for d in dels:
            before_n = len(labels)
            labels = [l for l in labels if l.id != d["id"]]
            if len(labels) != before_n:
                removed += 1

    man.wires = wires
    man.labels = labels
    man.nets = _link_nets(man.components, wires, labels, wire_net, ImportConfig())
    after = verify(man, None, min_score)
    return {
        "ok": True, "action": "simulate", "page": page,
        "before": {"score": before["score"], "hard": before["counts"]["hard"], "soft": before["counts"]["soft"]},
        "after": {"score": after["score"], "hard": after["counts"]["hard"], "soft": after["counts"]["soft"]},
        "delta": round(after["score"] - before["score"], 1),
        "wires_added": added, "labels_removed": removed,
        "verdict_after": after["verdict"],
        "note": "离线预演，不等于 EDA 实际结果；落图后必须再 verify",
    }


def plan_dedup(man: Manifest, limit: int = 60) -> dict[str, Any]:
    """同网共线重复导线：整条被另一条覆盖的，计划删除重复的那条。"""
    from .geometry import point_on_segment
    segs = [(w, seg) for w in man.wires for seg in polyline_segments(w.points)]
    ops: list[dict] = []
    skipped: list[dict] = []
    for i in range(len(segs)):
        wa, sa = segs[i]
        if len(ops) >= limit:
            break
        for j in range(i + 1, len(segs)):
            wb, sb = segs[j]
            if wa.id == wb.id:
                continue
            if not wa.net or wa.net != wb.net:
                continue
            a1 = point_on_segment(sa[0], sb, 1.0) and point_on_segment(sa[1], sb, 1.0)
            b1 = point_on_segment(sb[0], sa, 1.0) and point_on_segment(sb[1], sa, 1.0)
            if not (a1 or b1):
                continue
            drop = wa if b1 else wb
            keep = wb if drop is wa else wa
            ops.append({
                "delete_wire": {"id": drop.id, "net": drop.net, "points": [list(p) for p in drop.points]},
                "kept_wire": {"id": keep.id, "points": [list(p) for p in keep.points]},
                "note": "重复段被同网另一条完全覆盖；删掉它，改完立刻 verify",
            })
            break
    return {"ok": True, "action": "dedup", "ops": ops, "skipped": skipped,
            "summary": f"可删重复导线 {len(ops)} 条"}


def nc_candidates(page: str, cfg=None) -> dict[str, Any]:
    """收集未连接引脚，给出 ncPins 候选（名字为 NC 的优先）。"""
    from .cli import _manifest_from_any
    man, _ = _manifest_from_any(page, 0, 8.0)
    rows = []
    for c in man.components:
        if _nonpart(c):
            continue
        for p in c.pins:
            if p.connected:
                continue
            rows.append({
                "pin": f"{c.ref}.{p.number}",
                "ref": c.ref,
                "number": p.number,
                "name": p.name or "",
                "at": list(p.at),
                "likely_nc": (p.name or "").strip().upper() in ("NC", "N/C", "DNC", "NO CONNECT"),
            })
    cands = [r["pin"] for r in rows if r["likely_nc"]]
    return {"ok": True, "page": page, "unconnected": rows,
            "nc_suggestions": cands,
            "note": "只给候选，写不写进 ncPins 由用户决定"}


PAGE_SIZES = {"A4": (1169.0, 826.0), "A3": (1654.0, 1169.0),
              "A2": (2339.0, 1654.0), "A5": (826.0, 584.0)}


def plan_relayout(man: Manifest, page_size: str = "A4", gap: float = 20.0,
                  cols: int = 0, margin: float = 20.0) -> dict[str, Any]:
    """把器件按网聚类后压紧排布进图框：治 H-CONTENT-OVERFLOW 与 S-MODULE-SPARSE。"""
    comps = [c for c in man.components if not _nonpart(c) and c.body]
    if not comps:
        return {"ok": False, "error": "no components"}
    # 按共享网聚类（并查集）
    parent = {c.ref: c.ref for c in comps}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_ref = {c.ref: c for c in comps}
    for net in man.nets:
        refs = [r for (r, _n) in net.pins if r in by_ref]
        for r in refs[1:]:
            union(refs[0], r)
    clusters: dict[str, list] = {}
    for c in comps:
        clusters.setdefault(find(c.ref), []).append(c)
    order = sorted(clusters.values(), key=lambda g: -len(g))
    flat = [c for g in order for c in g]

    dw, dh = PAGE_SIZES.get(str(page_size).upper(), PAGE_SIZES["A4"])
    n = len(flat)
    if cols <= 0:
        cols = max(1, min(n, int((dw - 2 * margin) // 160) or 1))
    rows = (n + cols - 1) // cols
    cell_w = (dw - 2 * margin) / cols
    cell_h = min((dh - 2 * margin) / rows, 220.0)

    ops: list[dict] = []
    bbox = [None, None, None, None]
    for i, c in enumerate(flat):
        r, col = divmod(i, cols)
        b = c.body
        w, h = b.x2 - b.x1, b.y2 - b.y1
        cx = margin + cell_w * (col + 0.5)
        cy = -(margin + cell_h * (r + 0.5))
        nx1, ny1 = cx - w / 2, cy - h / 2
        dx, dy = nx1 - b.x1, ny1 - b.y1
        ops.append({"move_component": {"ref": c.ref, "dx": round(dx, 1), "dy": round(dy, 1)},
                    "to": [round(nx1, 1), round(ny1, 1), round(nx1 + w, 1), round(ny1 + h, 1)]})
        if bbox[0] is None:
            bbox = [nx1, ny1, nx1 + w, ny1 + h]
        else:
            bbox = [min(bbox[0], nx1), min(bbox[1], ny1),
                    max(bbox[2], nx1 + w), max(bbox[3], ny1 + h)]

    # 现状包围盒
    bx1 = min(c.body.x1 for c in comps); by1 = min(c.body.y1 for c in comps)
    bx2 = max(c.body.x2 for c in comps); by2 = max(c.body.y2 for c in comps)
    now_w, now_h = bx2 - bx1, by2 - by1
    new_w, new_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    fits = new_w <= dw and new_h <= dh

    # 位移后的引脚坐标表：供重建连线用（器件动了，旧线全作废）
    mov = {op["move_component"]["ref"]: (op["move_component"]["dx"], op["move_component"]["dy"]) for op in ops}
    by_id = {c.id: c for c in comps}
    connect_plan = []
    for net in man.nets:
        pts = []
        for (cid, num) in net.pins:          # net.pins 存的是 (器件 id, 脚号)
            c = by_id.get(cid)
            if not c:
                continue
            dx, dy = mov.get(c.ref, (0.0, 0.0))
            for pin in c.pins:
                if str(pin.number) == str(num):
                    pts.append({"ref": c.ref, "pin": num, "at": [round(pin.at[0] + dx, 1),
                                                               round(pin.at[1] + dy, 1)]})
                    break
        if len(pts) >= 2:
            connect_plan.append({"net": net.name, "pins": pts})
    area = sum((c.body.x2 - c.body.x1) * (c.body.y2 - c.body.y1) for c in comps)
    density = area / (new_w * new_h) if new_w > 0 and new_h > 0 else 0.0
    predicted = {
        "H-CONTENT-OVERFLOW": "resolved" if fits else "still_over",
        "S-MODULE-SPARSE": "resolved" if density >= 0.03 else "still_sparse",
        "island_density": round(density, 3),
        "note": "连线/标签类罚分必须重建连线后重算，本预测只覆盖布局类",
    }
    return {
        "connect_plan": connect_plan, "predicted": predicted,
        "ok": True, "action": "relayout", "page_size": page_size.upper(),
        "page": [dw, dh], "gap": gap, "cols": cols, "rows": rows,
        "clusters": [{"size": len(g), "refs": [c.ref for c in g]} for g in order],
        "before_bbox": [bx1, by1, bx2, by2], "before_size": [now_w, now_h],
        "after_bbox": [round(v, 1) for v in bbox], "after_size": [round(new_w, 1), round(new_h, 1)],
        "fits": fits,
        "summary": (f"从 {now_w:.0f}x{now_h:.0f} 压到 {new_w:.0f}x{new_h:.0f}"
                    f"（图框 {dw:.0f}x{dh:.0f}，{'可放入' if fits else '仍超出'}）"),
        "ops": ops,
        "note": "移动器件后必须重连导线与标签：先落位移，再按新引脚坐标重建该页连线，最后 verify。",
    }


def plan_dangling(man: Manifest) -> dict[str, Any]:
    """列出悬空导线（只看整条线的首尾端点），两端都悬空且无网名的可整条删除。"""
    from .geometry import point_on_segment, polyline_segments
    pins = [p.at for c in man.components if not _nonpart(c) for p in c.pins]
    labels = [(l.x, l.y, l.kind) for l in man.labels]
    others = [(w.id, seg) for w in man.wires for seg in polyline_segments(w.points)]

    def covered(pt, own_id):
        for p in pins:
            if abs(pt[0] - p[0]) <= 0.6 and abs(pt[1] - p[1]) <= 0.6:
                return True
        for lx, ly, kind in labels:
            tol = 0.6 if kind == "wire_name" else 8.0
            if abs(pt[0] - lx) <= tol and abs(pt[1] - ly) <= tol:
                return True
        for wid, seg in others:
            if wid == own_id:
                continue
            if point_on_segment(pt, seg, 0.6):
                return True
        return False

    report = []
    ops = []
    for w in man.wires:
        if not w.points:
            continue
        ends = [w.points[0], w.points[-1]]
        bad = [list(e) for e in ends if not covered(e, w.id)]
        if not bad:
            continue
        removable = len(bad) >= 2 and not (w.net or "")
        report.append({"wire": w.id, "net": w.net or "", "dangling": bad,
                       "points": [list(p) for p in w.points], "removable": bool(removable)})
        if removable:
            ops.append({"delete_wire": {"id": w.id, "net": w.net or "",
                                        "points": [list(p) for p in w.points]},
                        "note": "两端都悬空且无网名，可整条删除"})
    return {"ok": True, "action": "dangling", "wires": report, "ops": ops,
            "summary": f"悬空导线 {len(report)} 条，其中可整条删除 {len(ops)} 条"}
