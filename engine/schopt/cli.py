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
    if getattr(args, "other_nets", None):
        cfg.other_nets = json.loads(Path(args.other_nets).read_text(encoding="utf-8"))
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


def cmd_draw(args) -> int:
    """绘图基元。当前实现：stub（补短桩 + 落标签的计划）；bus/relabel 未实现。"""
    if args.action == "stub":
        return _draw_stub(args)
    if args.action == "emit":
        return _draw_emit(args)
    if args.action == "apply":
        from .draw import simulate
        if not args.page or not getattr(args, "ops_file", None):
            print("用法：schopt draw apply --page 页.esch2 --ops ops.json [--min-score 94]", file=sys.stderr)
            return 2
        plan = json.loads(Path(args.ops_file).read_text(encoding="utf-8"))
        out = simulate(args.page, plan, float(getattr(args, "min_score", 94.0) or 94.0))
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    if args.action == "dangling":
        from .draw import plan_dangling
        if not args.page:
            print("用法：schopt draw dangling --page 页.esch2 [--out plan.json]", file=sys.stderr)
            return 2
        man, _ = _manifest_from_any(args.page, 0, 8.0)
        plan = plan_dangling(man)
        if getattr(args, "out", None):
            _save_json(args.out, plan)
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0 if not plan["wires"] else 1
    if args.action == "relayout":
        from .draw import plan_relayout
        if not args.page:
            print("用法：schopt draw relayout --page 页.esch2 [--page-size A4] [--gap 20] [--cols 0] [--out plan.json]", file=sys.stderr)
            return 2
        man, _ = _manifest_from_any(args.page, 0, 8.0)
        plan = plan_relayout(man, page_size=getattr(args, "page_size", None) or "A4",
                             gap=float(getattr(args, "gap", 20.0) or 20.0),
                             cols=int(getattr(args, "cols", 0) or 0))
        if getattr(args, "out", None):
            _save_json(args.out, plan)
        print(json.dumps({k: v for k, v in plan.items() if k != "ops"}, ensure_ascii=False, indent=1))
        print(f"ops: {len(plan.get('ops', []))}", file=sys.stderr)
        return 0 if plan.get("fits") else 1
    if args.action == "dedup":
        from .draw import plan_dedup
        if not args.page:
            print("用法：schopt draw dedup --page 页.esch2 [--out plan.json]", file=sys.stderr)
            return 2
        man, _ = _manifest_from_any(args.page, 0, 8.0)
        plan = plan_dedup(man)
        if getattr(args, "out", None):
            _save_json(args.out, plan)
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0 if plan["ops"] else 1
    if args.action == "merge":
        from .draw import plan_merge
        if not getattr(args, "pages", None):
            print("用法：schopt draw merge --page-size 1170x825 --pages A.esch2,B.esch2 [--gap 20] [--cols 2]", file=sys.stderr)
            return 2
        try:
            w, h = [float(x) for x in args.page_size.lower().split("x")]
        except Exception:
            print("--page-size 形如 1170x825", file=sys.stderr)
            return 2
        plan = plan_merge([p.strip() for p in args.pages.split(",") if p.strip()],
                          w, h, gap=float(getattr(args, "gap", 20.0) or 20.0),
                          cols=int(getattr(args, "cols", 2) or 2))
        if getattr(args, "out", None):
            _save_json(args.out, plan)
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0 if plan.get("ok") else 1
    if args.action == "bus":
        from .draw import plan_bus
        if not args.page:
            print("用法：schopt draw bus --page 页.esch2 [--radius 80] [--out ops.json]", file=sys.stderr)
            return 2
        man, _ = _manifest_from_any(args.page, 0, 8.0)
        plan = plan_bus(man, radius=float(getattr(args, "radius", 80.0) or 80.0))
        if getattr(args, "out", None):
            _save_json(args.out, plan)
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0 if plan["ops"] else 1
    if args.action == "relabel":
        from .draw import plan_relabel
        if not args.page:
            print("用法：schopt draw relabel --page 页.esch2 [--keep 1] [--out ops.json]", file=sys.stderr)
            return 2
        man, _ = _manifest_from_any(args.page, 0, 8.0)
        plan = plan_relabel(man, keep_per_net=int(getattr(args, "keep", 1) or 1))
        if getattr(args, "out", None):
            _save_json(args.out, plan)
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0 if plan["ops"] else 1
    print(json.dumps({
        "ok": False, "action": args.action, "status": "not_implemented",
        "design": "docs/roadmap-ace.md（stub 已实现；relabel → bus 待做）",
    }, ensure_ascii=False))
    return 2


def _draw_emit(args) -> int:
    """把 ops 计划编译成嘉立创 EDA CLI 可执行的 JS（不执行）。"""
    if not getattr(args, "ops_file", None) or not args.project:
        print("用法：schopt draw emit --ops plan.json --project <uuid> --schematic <名> "
              "--page-name <名> --out apply.js", file=sys.stderr)
        return 2
    plan = json.loads(Path(args.ops_file).read_text(encoding="utf-8"))
    ops = plan.get("ops", [])
    head = {"projectId": args.project, "schematicName": args.schematic,
            "pageName": args.page_name}
    lines = [
        "// 由 schopt draw emit 生成：按 ops 落图。执行前确认工程/图页名正确。",
        f"const H = {json.dumps(head, ensure_ascii=False)};",
        "// 自定位：工程 uuid 每次打开可能变化，优先按名字从当前工程解析",
        "try {",
        "  const info = await eda.dmt_Project.getCurrentProjectInfo();",
        "  if (info && info.uuid) {",
        "    H.projectId = info.uuid;",
        "    for (const board of (info.data || [])) {",
        "      const sch = board.schematic;",
        "      if (!sch || sch.name !== H.schematicName) continue;",
        "      H.schematicUuid = sch.uuid;",
        "      for (const pg of (sch.page || [])) {",
        "        if (pg.name === H.pageName) { H.pageUuid = pg.uuid; break; }",
        "      }",
        "    }",
        "  }",
        "} catch (e) { /* 解析失败则用传入值 */ }",
        "const out = { wires: 0, wiresRemoved: 0, labelsAdded: 0, labelsRemoved: 0, errors: [] };",
        "function segs(op) {",
        "  if (op.wire) return [op.wire];",
        "  const r = [];",
        "  if (op.spine) r.push(op.spine);",
        "  for (const d of (op.drops || [])) r.push(d);",
        "  return r;",
        "}",
        "async function main() {",
        "  for (const op of OPS) {",
        "    for (const pts of segs(op)) {",
        "      if (!pts || pts.length < 2) continue;",
        "      const r = await eda.sch_SourcePrimitiveWire.add({ ...H, net: op.wire_named ? (op.net || '') : '', line: pts.flat() });",
        "      if (r && r.ok) out.wires += 1; else out.errors.push({ op, api: 'wire.add', r });",
        "    }",
        "    if (op.delete_wire && op.delete_wire.id) {",
        "      const r = await eda.sch_SourcePrimitiveWire.remove({ ...H, primitiveId: String(op.delete_wire.id) });",
        "      if (r && r.ok) out.wiresRemoved = (out.wiresRemoved || 0) + 1; else out.errors.push({ op, api: 'wire.remove', r });",
        "    }",
        "    for (const d of [].concat(op.delete_labels || [], op.delete_label ? [op.delete_label] : [])) {",
        "      const id = String(d.id || '').replace(/^nl:/, '');",
        "      const r = await eda.sch_SourcePrimitiveAttribute.removeNetLabel({ ...H, primitiveId: id });",
        "      if (r && r.ok) out.labelsRemoved += 1; else out.errors.push({ d, api: 'removeNetLabel', r });",
        "    }",
        "    if (op.label) {",
        "      const r = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...H, net: op.label.net, x: op.label.x, y: op.label.y });",
        "      if (r && r.ok) out.labelsAdded += 1; else out.errors.push({ op, api: 'addNetLabel', r });",
        "    }",
        "  }",
        "  await eda.sch_SourceDocument.waitForPersistReady(H);",
        "  return out;",
        "}",
        f"const OPS = {json.dumps(ops, ensure_ascii=False)};",
        "main().then((o) => { console.log(JSON.stringify(o)); }).catch((e) => { console.log(JSON.stringify({ fatal: String(e) })); });",
    ]
    text = "\n".join(lines)
    if getattr(args, "out", None):
        Path(args.out).write_text(text, encoding="utf-8")
        print(json.dumps({"ok": True, "out": args.out, "ops": len(ops)}, ensure_ascii=False))
    else:
        print(text)
    return 0


def _draw_stub(args) -> int:
    import math
    if not args.page or not args.pins:
        print("用法：schopt draw stub --page 页.esch2 --pins U1.1,U2.3 [--length 20]", file=sys.stderr)
        return 2
    man, _ = _manifest_from_any(args.page, 0, 8.0)
    by_ref = {c.ref: c for c in man.components}
    ops = []
    for item in args.pins.split(","):
        ref, _, num = item.strip().partition(".")
        comp = by_ref.get(ref)
        pin = next((p for p in comp.pins if p.number == num), None) if comp else None
        if not pin:
            ops.append({"pin": item, "ok": False, "reason": "找不到该引脚"})
            continue
        if not pin.net:
            ops.append({"pin": item, "ok": False, "reason": "该脚没有网络，不需要标签"})
            continue
        ang = math.radians(pin.direction)
        ex = round(pin.at[0] + args.length * math.cos(ang), 3)
        ey = round(pin.at[1] + args.length * math.sin(ang), 3)
        ops.append({
            "pin": item, "ok": True, "net": pin.net,
            "wire": [list(pin.at), [ex, ey]],
            "label": {"net": pin.net, "x": ex, "y": ey},
            "note": "先画 wire，再把同名标签放到末端；改完立刻 verify",
        })
    dry = getattr(args, "dry_run", True)
    print(json.dumps({"ok": True, "action": "stub", "page": args.page,
                      "dry_run": dry, "ops": ops,
                      "apply": "本命令只出计划；落图请用 EDA CLI 按 ops 执行"}, ensure_ascii=False, indent=1))
    return 0


def cmd_nc(args) -> int:
    from .draw import nc_candidates
    out = nc_candidates(args.page)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def cmd_bom(args) -> int:
    from .bom import BomError, read_bom, reconcile
    man, _ = _manifest_from_any(args.page, 0, 8.0)
    page_refs = {c.ref for c in man.components if c.ref and not c.ref.startswith("Symbol_")}
    try:
        table = read_bom(args.bom)
    except BomError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    out = reconcile(table, page_refs)
    missing, extra = out["missing_on_page"], out["extra_on_page"]
    print(json.dumps({
        "ok": True, "page": args.page, "bom": args.bom,
        "format": table.fmt, "sheet": table.sheet,
        "ref_column": table.column, "ref_header": table.header,
        "ref_column_explicit": table.explicit_header,
        "coordinate_filtered": table.coordinate_filtered,
        "page_count": len(page_refs), "bom_count": len(table.refs),
        "missing_on_page": missing, "extra_on_page": extra,
        "uncertain_columns": out["uncertain_columns"],
        "verdict": "match" if not missing and not extra else "mismatch",
    }, ensure_ascii=False, indent=1))
    return 0 if not missing and not extra else 1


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
    sp.add_argument("--other-nets", help="同工程其它页的网络名（JSON 数组文件），命中视为跨页网")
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

    sp = sub.add_parser("nc", help="列出未连接引脚并给 ncPins 候选")
    sp.add_argument("--page", required=True)
    sp.set_defaults(func=cmd_nc)

    sp = sub.add_parser("bom", help="BOM 对账：CSV/XLSX 位号 vs 页面器件，发现缺件/多件")
    sp.add_argument("--page", required=True, help="页 .esch2")
    sp.add_argument("--bom", required=True,
                    help="BOM .xlsx/.xlsm/.csv/.tsv（位号列自动探测，表头只作加分）")
    sp.set_defaults(func=cmd_bom)

    sp = sub.add_parser("draw", help="[骨架] 绘图基元：stub / bus / relabel（详见 docs/roadmap-ace.md）")
    sp.add_argument("action", choices=["stub", "bus", "relabel", "merge", "apply", "emit", "dedup", "relayout", "dangling"])
    sp.add_argument("--page", help="目标页 .esch2")
    sp.add_argument("--pins", help="引脚列表，如 U1.1,U2.3")
    sp.add_argument("--length", type=float, default=20.0, help="短桩长度（默认 20 单位）")
    sp.add_argument("--keep", type=int, default=1, help="每个网络保留几个标签（默认 1）")
    sp.add_argument("--radius", type=float, default=80.0, help="母线可合并半径（默认 80 单位）")
    sp.add_argument("--out", help="把计划 JSON / JS 写到文件")
    sp.add_argument("--project", help="工程 UUID（emit 用）")
    sp.add_argument("--schematic", help="原理图名（emit 用）")
    sp.add_argument("--page-name", dest="page_name", help="图页名（emit 用）")
    sp.add_argument("--ops", dest="ops_file", help="apply 用：计划 JSON")
    sp.add_argument("--min-score", type=float, default=94.0, help="apply 预演用的通过分")
    sp.add_argument("--pages", help="merge 用：逗号分隔的多页 .esch2")
    sp.add_argument("--page-size", default="1170x825", help="合并目标页尺寸（默认 A4 1170x825）")
    sp.add_argument("--gap", type=float, default=20.0, help="模块间距")
    sp.add_argument("--cols", type=int, default=2, help="每行摆几个 datasheet")
    sp.add_argument("--dry-run", action="store_true", help="只打印将执行的改动，不落盘")
    sp.set_defaults(func=cmd_draw)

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
