"""美观度指标校准：用一批真实工程统计「优质区间」，反过来约束审核阈值。

这不是训练模型（与用户确认一致）：只做可量化指标的分布统计，
把中位数/分位数写进 profile，供 verify 覆盖阈值并给出偏离提示。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from .model import Manifest
from .rules import RulesConfig
from .verify import compute_metrics

PROFILE_SCHEMA = "schopt/profile/1"

TRACKED = ("bends_mean", "bends_max_per_net", "crossings", "aligned_ratio",
           "label_density", "body_fill_page", "off_grid_ratio", "max_labels_per_net")


def _percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {"p10": 0.0, "p50": 0.0, "p90": 0.0}
    v = sorted(values)

    def pick(q: float) -> float:
        idx = min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))
        return round(v[idx], 4)

    return {"p10": pick(0.1), "p50": pick(0.5), "p90": pick(0.9)}


def calibrate(samples: Iterable[tuple[str, Manifest]],
              base: RulesConfig | None = None) -> dict[str, Any]:
    base = base or RulesConfig()
    rows: list[dict[str, Any]] = []
    for name, man in samples:
        m = compute_metrics(man, base)
        rows.append({"name": name,
                     "components": m["components"],
                     "segments": m["segments"],
                     **{k: m.get(k, 0) for k in TRACKED}})
    metrics = {k: _percentiles([float(r[k]) for r in rows]) for k in TRACKED}

    rules: dict[str, Any] = {
        "max_bends_per_net": max(4, int(round(metrics["bends_max_per_net"]["p90"])) + 1),
        "max_bends_per_wire": max(3, int(round(metrics["bends_mean"]["p90"] * 3)) + 1),
        "max_crossings": max(10, int(round(metrics["crossings"]["p90"])) + 5),
        "max_labels_per_net": max(4, int(round(metrics["max_labels_per_net"]["p90"]))),
    }
    return {
        "schema": PROFILE_SCHEMA,
        "samples": [r["name"] for r in rows],
        "count": len(rows),
        "metrics": metrics,
        "rules": rules,
        "rows": rows,
        "note": "指标来自样本统计；样本越接近你自己的风格，阈值越有意义。",
    }


def load_profile(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def profile_overrides(profile: dict[str, Any]) -> dict[str, Any]:
    rules = dict(profile.get("rules") or {})
    # 只接受 RulesConfig 里存在的字段，避免脏数据把配置打穿
    known = {f for f in RulesConfig.__dataclass_fields__ if f != "weight"}
    return {k: v for k, v in rules.items() if k in known}


def compare(man: Manifest, profile: dict[str, Any], base: RulesConfig) -> list[dict[str, Any]]:
    m = compute_metrics(man, base)
    out: list[dict[str, Any]] = []
    for key, rng in (profile.get("metrics") or {}).items():
        if key not in m:
            continue
        val = float(m[key])
        p10, p50, p90 = float(rng.get("p10", 0)), float(rng.get("p50", 0)), float(rng.get("p90", 0))
        status = "in-range" if p10 <= val <= p90 else ("below" if val < p10 else "above")
        out.append({"metric": key, "value": round(val, 4), "p10": p10, "p50": p50,
                    "p90": p90, "status": status})
    return out
