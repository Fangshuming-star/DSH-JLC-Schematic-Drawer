"""命令行入口：probe / import / verify / plan / render / calibrate / apply / env。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .easyeda import EasyEDAError, build_manifest, load_project, probe
from .model import Manifest
from .planner import plan as plan_spec
from .profile import calibrate, compare, load_profile, profile_overrides
from .render import render_svg
from .rules import RulesConfig
from .verify import summary_text, verify


def _load_manifest(path: str) -> Manifest:
    return Manifest.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def _manifest_from_any(path: str, page: int, corridor: float) -> tuple[Manifest, dict]:
    p = Path(path)
    if p.suffix.lower() == ".json":
        return _load_manifest(path), {}
    docs = load_project(p)
    man, stats = build_manifest(docs, page, source={"kind": "easyeda", "path": str(p), "page_index": page})
    return man, stats


def _save_json(path: str, data) -> None:
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_probe(args) -> int:
    info = probe(args.path)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return 0
    print(f"文件：{info['path']}")
    print(f"文档数：{len(info['docs'])}  类型：" +
          ", ".join(f"{k}×{v}" for k, v in info["summary"].items()))
    for d in info["docs"]:
        if d["docType"] in ("SCH_PAGE", "SCH", "SYMBOL", "DEVICE") or args.all:
            print(f"  - {d['docType']:<10} {d['uuid'][:16]:<18} 记录 {d['records']}")
            if args.all:
                print("      " + json.dumps(d["types"], ensure_ascii=False))
    return 0


def cmd_import(args) -> int:
    man, stats = _manifest_from_any(args.path, args.page, args.corridor)
    if args.out:
        _save_json(args.out, man.to_dict())
    print(json.dumps({"ok": True, "out": args.out, "stats": stats,
                      "page": man.page.as_box(), "grid": man.grid,
                      "page_conflict": man.meta.get("page_conflict")}, ensure_ascii=False, indent=1))
    return 0


def _cfg_from_args(args) -> RulesConfig:
    cfg = RulesConfig()
    if getattr(args, "config", None):
        cfg = RulesConfig.from_dict(json.loads(Path(args.config).read_text(encoding="utf-8")))
    for k, v in (("corridor", getattr(args, "corridor", None)),
                 ("min_comp_gap", getattr(args, "min_gap", None)),
                 ("parallel_spacing", getattr(args, "parallel", None))):
        if v is not None:
            setattr(cfg, k, float(v))
    return cfg


def cmd_verify(args) -> int:
    if getattr(args, "json", False):
        man, _ = _manifest_from_any(args.input, args.page, 8.0)
        rep = verify(man, _cfg_from_args(args), args.min_score)
        print(json.dumps({
            "ok": True, "verdict": rep["verdict"], "score": rep["score"],
            "hard": rep["counts"]["hard"], "soft": rep["counts"]["soft"],
            "subjects_pass": rep.get("subjects_pass"),
            "by_rule": rep["counts"]["by_rule"],
            "top": [f["rule"] for f in rep["findings"][:5]],
        }, ensure_ascii=False))
        return 0 if rep["verdict"] == "pass" else 1
    man, _ = _manifest_from_any(args.input, args.page, 8.0)
    cfg = _cfg_from_args(args)
    profile = load_profile(args.profile) if getattr(args, "profile", None) else None
    if profile:
        for k, v in profile_overrides(profile).items():
            setattr(cfg, k, v)
    report = verify(man, cfg, min_score=args.min_score)
    if profile:
        report["profile"] = {"source": args.profile, "compared": compare(man, profile, cfg)}
    if args.out:
        _save_json(args.out, report)
    if args.svg:
        render_svg(man, report, args.svg, title=args.title)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(summary_text(report, limit=args.limit))
        if args.out:
            print(f"\n报告：{args.out}")
        if args.svg:
            print(f"预览：{args.svg}")
    return 0 if report["verdict"] == "pass" else 1


def cmd_plan(args) -> int:
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    man, notes = plan_spec(spec)
    if args.out:
        _save_json(args.out, man.to_dict())
    report = verify(man, min_score=args.min_score)
    if args.svg:
        render_svg(man, report, args.svg, title=spec.get("name"))
    if args.json:
        print(json.dumps({"notes": notes, "report": report}, ensure_ascii=False, indent=1))
    else:
        print(f"规划完成：{args.out or '(未保存)'}")
        for n in notes["notes"][:10]:
            print(f"  - 注意：{n}")
        print()
        print(summary_text(report, limit=args.limit))
    return 0 if report["verdict"] == "pass" else 1


def cmd_render(args) -> int:
    man = _load_manifest(args.input)
    report_path = Path(args.report) if args.report else None
    if report_path and report_path.exists():
        report = json.loads(report_path.read_text(encoding="utf-8"))
    else:
        report = verify(man)
    p = render_svg(man, report, args.out, title=args.title)
    print(f"已生成 {p}（{p.stat().st_size} 字节）")
    return 0


def cmd_calibrate(args) -> int:
    samples = []
    for path in args.paths:
        try:
            man, _ = _manifest_from_any(path, 0, 8.0)
            samples.append((Path(path).name, man))
        except Exception as exc:  # noqa: BLE001
            print(f"跳过 {path}：{exc}", file=sys.stderr)
    if not samples:
        print("没有可用样本", file=sys.stderr)
        return 2
    prof = calibrate(samples)
    if args.out:
        _save_json(args.out, prof)
    print(f"校准样本 {prof['count']} 个 → {args.out or '(未保存)'}")
    for k, v in prof["metrics"].items():
        print(f"  {k:<22} p10={v['p10']:<8} p50={v['p50']:<8} p90={v['p90']}")
    print("  建议阈值：" + json.dumps(prof["rules"], ensure_ascii=False))
    return 0


def cmd_apply(args) -> int:
    from .adapter import check_env, emit_js, write_plan
    man = _load_manifest(args.input)
    plan = write_plan(man, project=args.project or "", page=args.page or "")
    if args.out:
        _save_json(args.out, plan)
    print(f"写计划：{plan['counts']}")
    if args.emit_js:
        Path(args.emit_js).write_text(emit_js(plan, session=args.session or ""), encoding="utf-8")
        print(f"脚本骨架：{args.emit_js}（API 名称需按 lceda-pro doc 确认后填入）")
    if args.env:
        info = check_env()
        print(json.dumps(info.to_dict(), ensure_ascii=False, indent=1))
    return 0


def cmd_env(args) -> int:
    from .adapter import check_env
    info = check_env()
    print(json.dumps(info.to_dict(), ensure_ascii=False, indent=1))
    return 0 if info.found else 3


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="schopt",
        description="原理图绘制反复核查器：导入嘉立创EDA专业版原理图 → 几何审核 → 结构化报告/预览；"
                    "也能从模块规格直接规划布局、标签与布线。")
    p.add_argument("--version", action="version", version=f"schopt {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("probe", help="查看文件结构（未知格式先跑这个）")
    sp.add_argument("path")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--all", action="store_true", help="打印每个文档的记录类型统计")
    sp.set_defaults(func=cmd_probe)

    sp = sub.add_parser("import", help="导入原理图为 manifest.json")
    sp.add_argument("path")
    sp.add_argument("--page", type=int, default=0)
    sp.add_argument("--out", "-o")
    sp.add_argument("--corridor", type=float, default=8.0)
    sp.set_defaults(func=cmd_import)

    sp = sub.add_parser("verify", help="审核 manifest 或工程文件")
    sp.add_argument("input")
    sp.add_argument("--page", type=int, default=0)
    sp.add_argument("--out", "-o", help="写 report.json")
    sp.add_argument("--svg", help="写预览 SVG")
    sp.add_argument("--json", action="store_true", help="直接打印报告 JSON")
    sp.add_argument("--limit", type=int, default=12)
    sp.add_argument("--min-score", type=float, default=75.0)
    sp.add_argument("--config", help="规则配置文件（JSON）")
    sp.add_argument("--profile", help="校准后的 profile.json")
    sp.add_argument("--corridor", type=float)
    sp.add_argument("--min-gap", type=float)
    sp.add_argument("--parallel", type=float)
    sp.add_argument("--title", default=None)
    sp.set_defaults(func=cmd_verify)

    sp = sub.add_parser("plan", help="从模块规格生成布局/标签/布线清单")
    sp.add_argument("spec")
    sp.add_argument("--out", "-o")
    sp.add_argument("--svg")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--limit", type=int, default=10)
    sp.add_argument("--min-score", type=float, default=75.0)
    sp.set_defaults(func=cmd_plan)

    sp = sub.add_parser("render", help="按 manifest 输出 SVG 预览")
    sp.add_argument("input")
    sp.add_argument("--out", "-o", required=True)
    sp.add_argument("--report", help="已有 report.json；省略则现算")
    sp.add_argument("--title", default=None)
    sp.set_defaults(func=cmd_render)

    sp = sub.add_parser("calibrate", help="用一批真实工程校准指标阈值")
    sp.add_argument("paths", nargs="+")
    sp.add_argument("--out", "-o", required=True)
    sp.set_defaults(func=cmd_calibrate)

    sp = sub.add_parser("apply", help="生成与执行器无关的写计划 / 编辑器脚本骨架")
    sp.add_argument("input", help="manifest.json")
    sp.add_argument("--project")
    sp.add_argument("--page")
    sp.add_argument("--session", help="已打开的编辑器会话 id")
    sp.add_argument("--out", "-o")
    sp.add_argument("--emit-js")
    sp.add_argument("--env", action="store_true", help="同时自检 CLI 环境")
    sp.set_defaults(func=cmd_apply)

    sp = sub.add_parser("env", help="自检嘉立创EDA CLI 环境")
    sp.set_defaults(func=cmd_env)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except EasyEDAError as exc:
        print(f"输入错误：{exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"文件不存在：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
