"""审核编排、指标计算与评分。"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from .geometry import polyline_bends, polyline_segments, segments_cross
from .easyeda import _nonpart
from .model import Manifest
from .rules import (HARD, SOFT, Finding, RulesConfig, _is_nc_pin, _on_pin,
                    _pin_point_index, run_rules)

REPORT_SCHEMA = "schopt/report/1"


def compute_metrics(man: Manifest, cfg: RulesConfig) -> dict[str, Any]:
    segs = [(w, s) for w in man.wires for s in polyline_segments(w.points)]
    bends = [polyline_bends(w.points) for w in man.wires]
    per_net: dict[str, int] = defaultdict(int)
    for w in man.wires:
        if w.net:
            per_net[w.net] += polyline_bends(w.points)

    crossings = 0
    for i in range(len(segs)):
        wa, sa = segs[i]
        for j in range(i + 1, len(segs)):
            wb, sb = segs[j]
            if wa.id == wb.id:
                continue
            if segments_cross(sa, sb):
                crossings += 1

    aligned = 0
    total = 0
    by_mod: dict[str, list] = defaultdict(list)
    for c in man.components:
        if c.body and not _nonpart(c) and c.module:
            by_mod[c.module].append(c)
            total += 1
    t = cfg.align_tolerance
    for comps in by_mod.values():
        for c in comps:
            others = [o for o in comps if o is not c and o.body]
            ax = any(abs(c.body.cx - o.body.cx) <= t or abs(c.body.x1 - o.body.x1) <= t
                     or abs(c.body.x2 - o.body.x2) <= t for o in others)
            ay = any(abs(c.body.cy - o.body.cy) <= t or abs(c.body.y1 - o.body.y1) <= t
                     or abs(c.body.y2 - o.body.y2) <= t for o in others)
            if ax or ay:
                aligned += 1

    off_grid = 0
    pts = 0
    pin_idx = _pin_point_index(man)
    if man.grid:
        for w in man.wires:
            for p in w.points:
                if _on_pin(pin_idx, p):
                    continue
                pts += 1
                if abs(round(p[0] / man.grid) * man.grid - p[0]) > cfg.grid_tolerance or \
                   abs(round(p[1] / man.grid) * man.grid - p[1]) > cfg.grid_tolerance:
                    off_grid += 1

    body_area = sum(c.body.area for c in man.components if c.body and not _nonpart(c))
    page_area = man.page.area or 1.0
    module_fill = []
    for m in man.modules:
        if m.rect and m.rect.area > 0:
            a = sum((man.comp(cid).body.area if man.comp(cid) and man.comp(cid).body else 0.0)
                    for cid in m.component_ids)
            module_fill.append(round(a / m.rect.area, 4))

    labels_per_net = Counter(l.text for l in man.labels)
    cross_module_nets = [n.name for n in man.nets if len(n.modules) > 1]

    return {
        "components": len(man.components),
        "graphic_components": sum(1 for c in man.components if _nonpart(c)),
        "pins": sum(len(c.pins) for c in man.components),
        # 与 S-PIN-FLOAT 同一口径：显式 NC 的引脚不算未连接
        "unconnected_pins": sum(
            1 for c in man.components for p in c.pins
            if not p.connected and not _is_nc_pin(c.ref, p.number, cfg.nc_patterns)
        ),
        "wires": len(man.wires),
        "segments": len(segs),
        "labels": len(man.labels),
        "labels_explicit": sum(1 for l in man.labels if l.kind != "wire_name"),
        "labels_wire_name": sum(1 for l in man.labels if l.kind == "wire_name"),
        "nets": len(man.nets),
        "modules": len(man.modules),
        "cross_module_nets": len(cross_module_nets),
        "wire_length": round(sum(w.length for w in man.wires), 1),
        "bends_total": sum(bends),
        "bends_mean": round(sum(bends) / len(bends), 2) if bends else 0.0,
        "bends_max": max(bends) if bends else 0,
        "bends_max_per_net": max(per_net.values()) if per_net else 0,
        "crossings": crossings,
        "aligned_ratio": round(aligned / total, 4) if total else 0.0,
        "off_grid_points": off_grid,
        "off_grid_ratio": round(off_grid / pts, 4) if pts else 0.0,
        "body_fill_page": round(body_area / page_area, 4),
        "module_fill": module_fill,
        "label_density": round(len(man.labels) / max(1, len(man.nets)), 3),
        "max_labels_per_net": max(labels_per_net.values()) if labels_per_net else 0,
        "grid": man.grid,
        "page": man.page.as_box(),
        "unit_mils": man.unit_mils,
    }


def score(findings: list[Finding], min_score: float = 75.0,
          per_rule_cap: float = 12.0) -> tuple[float, str, dict[str, float]]:
    hard = sum(1 for f in findings if f.severity == HARD)
    by_rule: dict[str, float] = defaultdict(float)
    for f in findings:
        if f.severity == SOFT:
            by_rule[f.rule] += f.penalty
    soft_pen = sum(min(v, per_rule_cap) for v in by_rule.values())
    value = max(0.0, min(100.0, 100.0 - 12.0 * hard - soft_pen))
    verdict = "pass" if hard == 0 and value >= min_score else "fail"
    return round(value, 1), verdict, {k: round(v, 2) for k, v in by_rule.items()}


# 每条规则必须恰好落在一个科目里（tests/test_subject_coverage.py 会校验不重不漏）
SUBJECTS: dict[str, set[str]] = {
    "connectivity": {"S-PIN-FLOAT", "S-WIRE-DANGLING", "S-NET-ORPHAN",
                     "S-LABEL-ONLY-PIN", "S-LABEL-ONLY-PAGE", "S-PART-LABEL-ONLY"},
    "orthogonal": {"H-DIAGONAL", "S-BENDS", "S-GRID"},
    "penetration": {"H-WIRE-BODY", "H-COMP-OVERLAP", "H-LABEL-COMP", "H-LABEL-LABEL",
                    "H-WIRE-OVERLAP", "H-WIRE-PIN-ROW", "S-COMP-TIGHT"},
    "labels": {"S-LABEL-COMP", "S-LABEL-LABEL", "S-LABEL-HEAVY", "S-LABEL-REDUNDANT",
               "S-LABEL-WIRE", "S-NET-LABEL-EXCESS", "S-LABEL-ROT", "H-DUP-REF"},
    "routing": {"S-WIRE-DUP", "S-CROSS", "S-PARALLEL", "S-WIRE-CORRIDOR",
                "S-TRUNK-MISSING", "S-STUB-SHORT"},
    "layout": {"H-OFF-PAGE", "H-CONTENT-OVERFLOW", "S-MODULE-SPARSE", "S-PLACEMENT-GAIN",
               "S-MISALIGNED", "S-WHITESPACE", "S-MODULE-GAP", "S-PAGE-UNBOUND",
               "S-CAP-HORIZ", "S-RAIL-SIDE"},
}

SUBJECT_LABEL = {
    "connectivity": "连通", "orthogonal": "正交布线", "penetration": "穿体压叠",
    "labels": "标签规范", "routing": "走线质量", "layout": "布局密度",
}


def compute_subjects(findings, penalty_by_rule: dict[str, float], min_subject: float = 60.0) -> dict:
    out: dict[str, dict] = {}
    for name, rules in SUBJECTS.items():
        hard = sum(1 for f in findings if f.rule in rules and f.severity == HARD)
        soft = sum(1 for f in findings if f.rule in rules and f.severity == SOFT)
        penalty = sum(penalty_by_rule.get(r, 0.0) for r in rules)
        score = max(0.0, round(100.0 - 25.0 * hard - 6.0 * penalty, 1))
        out[name] = {
            "label": SUBJECT_LABEL[name], "hard": hard, "soft": soft,
            "penalty": round(penalty, 2), "score": score,
            "pass": hard == 0 and score >= min_subject,
        }
    return out


def verify(man: Manifest, cfg: RulesConfig | None = None,
           min_score: float = 75.0) -> dict[str, Any]:
    cfg = cfg or RulesConfig()
    findings = run_rules(man, cfg)
    metrics = compute_metrics(man, cfg)
    value, verdict, penalty_by_rule = score(findings, min_score)
    subjects = compute_subjects(findings, penalty_by_rule)
    by_rule = Counter(f.rule for f in findings)
    hard = [f for f in findings if f.severity == HARD]
    soft = [f for f in findings if f.severity == SOFT]

    limits: list[str] = []
    if man.meta.get("page_conflict"):
        limits.append("图页声明尺寸与实际内容不一致，已跳过「越界」硬规则（page_conflict=true）")
    if man.meta.get("missing_symbol"):
        limits.append(f"{man.meta['missing_symbol']} 个器件缺少符号几何，未参与重叠判定")
    limits.append("标签文本包围盒为按字宽系数估算（ASCII 0.60 / 数字 0.55 / 全角 1.00），"
                  "可用 schopt calibrate 后用真实工程校准")
    limits.append("全局电气 DRC（网络名冲突、电源短路等）由上游方案 AI 负责，本报告不含电气判定")

    report = {
        "schema": REPORT_SCHEMA,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "source": man.source,
        "page": {"title": man.meta.get("page_title", ""), "page": man.page.as_box(),
                 "declared": man.meta.get("page_declared"),
                 "conflict": bool(man.meta.get("page_conflict"))},
        "verdict": verdict,
        "subjects": subjects,
        "subjects_pass": all(v["pass"] for v in subjects.values()),
        "score": value,
        "min_score": min_score,
        "counts": {
            "findings": len(findings),
            "hard": len(hard),
            "soft": len(soft),
            "by_rule": dict(by_rule.most_common()),
            "penalty_by_rule": dict(sorted(penalty_by_rule.items(), key=lambda kv: -kv[1])),
        },
        "metrics": metrics,
        "stats": man.meta.get("stats", {}),
        "findings": [f.to_dict() for f in findings],
        "limits": limits,
        "config": cfg.to_dict(),
    }
    if not report["subjects_pass"] and report["verdict"] == "pass":
        report["verdict"] = "fail"
        report["subjects_note"] = "存在未达标科目（分科目未通过），总分达标也不判通过"
    report["fingerprint"] = _fingerprint(report)
    return report


def _fingerprint(report: dict[str, Any]) -> str:
    payload = f"{report['source']}|{report['verdict']}|{report['score']}|{report['counts']['hard']}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def summary_text(report: dict[str, Any], limit: int = 12) -> str:
    c = report["counts"]
    m = report["metrics"]
    lines = []
    title = report["page"].get("title") or ""
    lines.append(f"原理图审核：{title or '未命名图页'}")
    lines.append(f"判定：{report['verdict'].upper()}  得分 {report['score']}  （硬违规 {c['hard']}，软违规 {c['soft']}）")
    lines.append(
        f"规模：器件 {m['components']}，引脚 {m['pins']}（未连接 {m['unconnected_pins']}），"
        f"导线 {m['wires']}（{m['segments']} 段），标签 {m['labels']}，网络 {m['nets']}，功能岛 {m['modules']}"
    )
    lines.append(
        f"几何：拐角 {m['bends_total']}（均 {m['bends_mean']}，单网最多 {m['bends_max_per_net']}），"
        f"交叉 {m['crossings']}，对齐率 {m['aligned_ratio']:.0%}，离网格点 {m['off_grid_points']}"
    )
    if report["findings"]:
        lines.append("")
        lines.append("问题清单：")
        for i, f in enumerate(report["findings"][:limit], 1):
            tag = "硬" if f["severity"] == "hard" else "软"
            lines.append(f"  {i:>2}. [{tag}] {f['rule']}  {f['message']}")
            for s in f["suggest"][:2]:
                lines.append(f"      → {s}")
        rest = len(report["findings"]) - limit
        if rest > 0:
            lines.append(f"  ... 其余 {rest} 条见 report.json")
    if report["limits"]:
        lines.append("")
        lines.append("未覆盖 / 需人工确认：")
        for s in report["limits"]:
            lines.append(f"  - {s}")
    return "\n".join(lines)
