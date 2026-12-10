"""嘉立创EDA专业版原理图读取与清单构建。

支持的输入：
  * `.epru`   —— 工程归档内的日志文档（每行 `{outer}||{inner}|`）
  * `.epro2`  —— 工程归档 zip，自动取出其中的 `.epru`
  * `.eprj3/` —— 目录形式工程，逐文件读取
  * `.esch2`  —— 单页原理图日志文件

格式要点（已用真实工程回验）：
  * 每个文档以 DOCHEAD 开头，`docType` 标识类型（SYMBOL/DEVICE/SCH_PAGE...）；
  * 增删改都是追加记录，同 (type,id) 取 ticket 最大者，内层为空字符串表示删除；
  * 原理图坐标单位为 10 mil；旋转逆时针为正；
  * 符号主体几何在 SYMBOL 文档的 PART.BBOX，引脚在 PIN 记录，引脚名/号在
    parentId 指向该引脚的 ATTR 里；
  * 导线为 WIRE 记录 + 若干 LINE（`lineGroup` = WIRE 的 id）；
  * 全局网络标签是特殊 COMPONENT（无 Symbol/Device），文本在
    ATTR `Global Net Name` 中。
"""
from __future__ import annotations

import json
import math
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .geometry import Rect, infer_grid, point_on_segment, polyline_segments, rotate_rect, transform_local
from .labels import FontMetrics, label_rect
from .model import Component, Label, Manifest, Net, Pin, Wire, Module

TEXT_SUFFIXES = {".epru", ".esch2", ".esch", ".jsonl", ".log"}
PAGE_SIZES = {  # 单位 10 mil，横向
    "A4": (1169.0, 826.0), "A3": (1651.0, 1169.0), "A2": (2339.0, 1654.0),
    "A1": (3307.0, 2339.0), "A0": (4677.0, 3307.0), "Letter": (1100.0, 850.0),
}
DELETE_TYPES = {"DELETE_DOC"}


# ---------------------------------------------------------------- 解析

@dataclass
class Record:
    type: str
    id: str | None
    ticket: int
    data: dict[str, Any]
    z: int = 0


@dataclass
class Doc:
    doc_type: str
    uuid: str
    records: list[Record] = field(default_factory=list)

    def by_type(self, t: str) -> list[Record]:
        return [r for r in self.records if r.type == t]


class EasyEDAError(RuntimeError):
    pass


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def parse_log(text: str) -> list[Doc]:
    docs: list[Doc] = []
    cur: Doc | None = None
    z = 0
    for lineno, line in enumerate(text.split("\n"), 1):
        line = line.strip()
        if not line or "||" not in line:
            continue
        outer_s, inner_s = line.split("||", 1)
        if inner_s.endswith("|"):
            inner_s = inner_s[:-1]
        try:
            outer = json.loads(outer_s)
        except json.JSONDecodeError:
            continue
        try:
            inner = json.loads(inner_s) if inner_s else None
        except json.JSONDecodeError:
            continue
        rtype = outer.get("type")
        rid = outer.get("id")
        ticket = int(outer.get("ticket") or 0)
        if rtype == "DOCHEAD":
            inner = inner or {}
            cur = Doc(doc_type=inner.get("docType", "UNKNOWN"), uuid=str(inner.get("uuid", "")))
            docs.append(cur)
            z = 0
            continue
        if cur is None:
            cur = Doc(doc_type="UNKNOWN", uuid="")
            docs.append(cur)
        if rtype in DELETE_TYPES:
            cur.records.append(Record(str(rtype), rid, ticket, {}, z))
            continue
        if inner == "" or inner is None:
            continue  # 已删除
        z += 1
        cur.records.append(Record(str(rtype), None if rid is None else str(rid), ticket,
                                  inner if isinstance(inner, dict) else {}, z))
    for d in docs:
        d.records = dedupe(d.records)
    return docs


def dedupe(records: list[Record]) -> list[Record]:
    """同 (type,id) 保留 ticket 最大的一条，保持首次出现顺序。"""
    best: dict[tuple[str, str], Record] = {}
    order: list[tuple[str, str]] = []
    passthrough: list[Record] = []
    for r in records:
        if r.id is None:
            passthrough.append(r)
            continue
        key = (r.type, r.id)
        if key not in best:
            best[key] = r
            order.append(key)
        elif r.ticket >= best[key].ticket:
            best[key] = r
    out = [best[k] for k in order] + passthrough
    return out


def load_project(path: str | Path) -> list[Doc]:
    p = Path(path)
    if not p.exists():
        raise EasyEDAError(f"路径不存在：{p}")
    if p.is_dir():
        docs: list[Doc] = []
        for f in sorted(p.rglob("*")):
            if f.is_file() and f.suffix.lower() in TEXT_SUFFIXES:
                docs.extend(parse_log(read_text(f)))
        if not docs:
            raise EasyEDAError(f"目录中没有可识别的日志文档：{p}")
        return docs
    if p.suffix.lower() == ".epro2":
        docs = []
        with zipfile.ZipFile(p) as z:
            names = [n for n in z.namelist() if Path(n).suffix.lower() in TEXT_SUFFIXES]
            if not names:
                names = [n for n in z.namelist() if not n.endswith("/") and z.getinfo(n).file_size < 40_000_000]
            for n in names:
                raw = z.read(n)
                for enc in ("utf-8", "gb18030"):
                    try:
                        docs.extend(parse_log(raw.decode(enc)))
                        break
                    except UnicodeDecodeError:
                        continue
        if not docs:
            raise EasyEDAError(f"压缩包内没有可识别的日志文档：{p}")
        return docs
    if p.suffix.lower() in (".eprj2", ".eprj", ".db", ".sqlite"):
        raise EasyEDAError(
            f"{p.suffix} 为 SQLite 工程库，不能直接读写。"
            "请在嘉立创EDA客户端中另存/导出为 .epro2 或 .eprj3 后再导入。")
    return parse_log(read_text(p))


def probe(path: str | Path) -> dict[str, Any]:
    docs = load_project(path)
    return {
        "path": str(path),
        "docs": [{"docType": d.doc_type, "uuid": d.uuid, "records": len(d.records),
                  "types": dict(Counter(r.type for r in d.records).most_common(40))}
                 for d in docs],
        "summary": dict(Counter(d.doc_type for d in docs)),
    }


# ---------------------------------------------------------------- 工程绑定（board↔sheet）

def find_project_index(path: str | Path) -> Path | None:
    """从页文件 / 工程目录向上找 `.eprj3` 项目索引（工程树的权威来源）。"""
    p = Path(path)
    if not p.exists():
        return None
    base = p if p.is_dir() else p.parent
    for d in (base, *base.parents):
        cands = sorted(x for x in d.glob("*.eprj3") if x.is_file())
        if not cands:
            continue
        same_name = [c for c in cands if c.stem == d.name]
        return same_name[0] if same_name else cands[0]
    return None


def read_project_index(path: str | Path) -> dict[str, Any]:
    """读 `.eprj3`（目录形式工程的 JSON 索引）。"""
    return json.loads(read_text(Path(path)))


def project_binding(index: dict, page_uuid: str, page_title: str = "") -> dict[str, Any]:
    """判断页挂在哪个 board 下。缺失的字段一律留空，`bound=None` 表示无工程上下文。

    权威链路（RevE 实测确认）：
      SCH_PAGE uuid == profile.sheets[].uuid
      -> sheets[].schematic_uuid -> profile.schematics[].board -> profile.boards[]
    页面 uuid 对不上时退回按页标题匹配 sheet 标题（老工程/复制页）。
    """
    profile = index.get("profile") or {}
    sheets = profile.get("sheets") or {}
    schematics = profile.get("schematics") or {}
    boards = profile.get("boards") or {}
    sheet = sheets.get(page_uuid) if page_uuid else None
    matched_by_title = False
    if not sheet and page_title:
        sheet = next((s for s in sheets.values()
                      if str(s.get("title") or "") == page_title), None)
        matched_by_title = sheet is not None
    if not sheet:
        return {
            "bound": False if sheets else None,
            "board_uuid": "", "board_name": "",
            "schematic_uuid": "", "schematic_name": "", "sheet_uuid": "",
            "binding_reason": "no_sheet_index" if not sheets else "page_not_indexed",
        }
    sch_uuid = str(sheet.get("schematic_uuid") or "")
    sch = schematics.get(sch_uuid) or {}
    board_uuid = str(sch.get("board") or "")
    board = boards.get(board_uuid) or {}
    if not board_uuid:
        reason = "schematic_unbound"
    elif board_uuid not in boards:
        reason = "board_missing"
    else:
        reason = "bound"
    if matched_by_title:
        reason += "+matched_by_title"
    return {
        "bound": bool(board_uuid and board_uuid in boards),
        "board_uuid": board_uuid,
        "board_name": str(board.get("title") or ""),
        "schematic_uuid": sch_uuid,
        "schematic_name": str(sch.get("name") or ""),
        "sheet_uuid": str(sheet.get("uuid") or page_uuid),
        "binding_reason": reason,
    }


def _sch_dir_name(source_path: str | Path | None) -> str:
    """页文件所在 `sch/<原理图名>/` 的目录名；不是目录形式工程时返回空。"""
    if not source_path:
        return ""
    p = Path(source_path)
    try:
        parts = p.resolve().parts
    except OSError:
        return ""
    if "sch" not in parts:
        return ""
    i = len(parts) - 1 - parts[::-1].index("sch")
    if i + 2 != len(parts) - 1:
        return ""
    return parts[i + 1]


def _project_meta(page: Doc, page_title: str, source: dict | None) -> dict[str, Any]:
    """manifest.meta 的工程绑定字段；没有 `.eprj3` 时字段留空、bound=None。"""
    meta: dict[str, Any] = {
        "project_id": "", "project_name": "", "project_index": "",
        "board_name": "", "board_uuid": "", "bound": None,
        "schematic_uuid": "", "schematic_name": "", "sheet_uuid": "",
        "binding_reason": "", "sch_dir": "", "sch_dir_match": None,
    }
    src = str((source or {}).get("path") or "")
    index_path = find_project_index(src) if src else None
    if index_path is None:
        return meta
    try:
        index = read_project_index(index_path)
    except (OSError, ValueError):
        return meta
    binding = project_binding(index, page.uuid, page_title)
    meta.update(binding)
    meta["project_id"] = index_path.parent.name
    meta["project_name"] = str(index.get("name") or "")
    meta["project_index"] = str(index_path)
    meta["sch_dir"] = _sch_dir_name(src)
    if meta["sch_dir"] and meta["schematic_name"]:
        meta["sch_dir_match"] = meta["sch_dir"] == meta["schematic_name"]
    return meta


# ---------------------------------------------------------------- 连通性

class UnionFind:
    def __init__(self) -> None:
        self.parent: dict[Any, Any] = {}

    def find(self, x: Any) -> Any:
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a: Any, b: Any) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


class PointClusters:
    """把浮点坐标按容差聚成节点，避免 0.1 mil 级浮点误差断网。"""

    def __init__(self, tol: float = 0.6) -> None:
        self.tol = tol
        self.cells: dict[tuple[int, int], list[int]] = defaultdict(list)
        self.points: list[tuple[float, float]] = []

    def get(self, x: float, y: float) -> int:
        cx, cy = int(x // self.tol), int(y // self.tol)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for idx in self.cells.get((cx + dx, cy + dy), ()):
                    px, py = self.points[idx]
                    if abs(px - x) <= self.tol and abs(py - y) <= self.tol:
                        return idx
        idx = len(self.points)
        self.points.append((x, y))
        self.cells[(cx, cy)].append(idx)
        return idx


def chain_segments(segs: list[tuple[tuple[float, float], tuple[float, float]]],
                   tol: float = 1e-3) -> list[list[tuple[float, float]]]:
    """把共享端点的线段接成折线（可处理 T 形分叉：分叉点处断开）。"""
    def key(p: tuple[float, float]) -> tuple[float, float]:
        return (round(p[0], 3), round(p[1], 3))

    adj: dict[tuple[float, float], list[int]] = defaultdict(list)
    ends: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for i, (a, b) in enumerate(segs):
        ends.append((key(a), key(b)))
        adj[key(a)].append(i)
        adj[key(b)].append(i)

    used = [False] * len(segs)
    out: list[list[tuple[float, float]]] = []

    def walk(start: tuple[float, float], first_edge: int) -> list[tuple[float, float]]:
        path = [start]
        cur, edge = start, first_edge
        while True:
            used[edge] = True
            a, b = ends[edge]
            nxt = b if a == cur else a
            path.append(nxt)
            # 分叉点（度>2）或死端（度1）处结束
            cand = [e for e in adj[nxt] if not used[e]]
            if len(adj[nxt]) != 2 or not cand:
                break
            cur, edge = nxt, cand[0]
        return path

    # 先从未被用过的边出发，优先从度为 1 的点开始
    for i in range(len(segs)):
        if used[i]:
            continue
        a, b = ends[i]
        start = a if len(adj[a]) != 2 else (b if len(adj[b]) != 2 else a)
        out.append(walk(start, i))
    return out


# ---------------------------------------------------------------- 导入

@dataclass
class ImportConfig:
    corridor: float = 8.0
    font: FontMetrics = field(default_factory=FontMetrics)
    tol: float = 0.6
    min_overlap: float = 1.0

    def to_dict(self) -> dict:
        return {"corridor": self.corridor, "font": self.font.to_dict(),
                "tol": self.tol, "min_overlap": self.min_overlap}


def build_manifest(docs: list[Doc], page_index: int = 0,
                   cfg: ImportConfig | None = None,
                   source: dict | None = None) -> tuple[Manifest, dict]:
    cfg = cfg or ImportConfig()
    pages = [d for d in docs if d.doc_type == "SCH_PAGE"]
    if not pages:
        raise EasyEDAError("没有 SCH_PAGE 文档，无法导入原理图")
    if page_index >= len(pages):
        raise EasyEDAError(f"图页序号越界：{page_index}（共 {len(pages)} 页）")
    page = pages[page_index]

    symbols = _symbols(docs)
    devices = _devices(docs)
    attrs = _attrs_by_parent(page)
    by_id = {r.id: r for r in page.records if r.id}

    components: list[Component] = []
    labels: list[Label] = []
    missing_symbol: list[str] = []

    for comp_rec in page.by_type("COMPONENT"):
        cid = comp_rec.id or ""
        d = comp_rec.data
        a = attrs.get(cid, {})
        rot = float(d.get("rotation", 0) or 0)
        x, y = float(d.get("x", 0) or 0), float(d.get("y", 0) or 0)
        sym = _resolve_symbol(a, d, devices, symbols)
        dev = devices.get(str(a.get("Device") or ""), {})
        part_title = str(dev.get("title") or (sym or {}).get("title") or "").strip()

        # 网络端口（Netport-IN/OUT）在文件里是「器件」，语义是全局网络标签
        if "netport" in part_title.lower():
            text = str(a.get("Designator") or a.get("Name") or "").strip()
            if text:
                labels.append(Label(id=cid, text=text, net=text, x=x, y=y, rotation=rot,
                                    kind="global", rect=label_rect((x, y), rot, text, cfg.font)))
                continue

        if "Global Net Name" in a or "Local Net Name" in a:
            text = str(a.get("Global Net Name") or a.get("Local Net Name") or "").strip()
            if not text:
                continue
            kind = "global" if "Global Net Name" in a else "local"
            labels.append(Label(id=cid, text=text, net=text, x=x, y=y, rotation=rot,
                                kind=kind, rect=label_rect((x, y), rot, text, cfg.font)))
            continue

        if sym is None:
            missing_symbol.append(cid)
        mirror = bool(d.get("isMirror"))
        body = rotate_rect(sym["bbox"], (x, y), rot, mirror) if sym and sym.get("bbox") else None
        pins: list[Pin] = []
        if sym:
            for p in sym["pins"]:
                pa = sym["pin_attrs"].get(p["id"], {})
                num = str(pa.get("Pin Number") or pa.get("Pin Name") or p["id"] or "")
                name = str(pa.get("Pin Name") or "")
                pins.append(Pin(
                    number=num, name=name,
                    at=transform_local((p["x"], p["y"]), (x, y), rot, mirror),
                    direction=_pin_direction(float(p.get("rotation", 0) or 0), rot, mirror),
                    length=float(p.get("length", 0) or 0),
                    local=(p["x"], p["y"]),
                ))
        dev = devices.get(str(a.get("Device") or ""), {})
        part = (part_title or a.get("Name") or d.get("partId") or "")
        ref = str(a.get("Designator") or "")
        if not ref or ref.endswith("?"):
            stub = part.split("-")[-1].strip() or "SYM"
            ref = f"{stub}{len(components) + 1}"
        role = "graphic"
        if pins and body is not None and body.area > 0 and not _is_power_symbol(part_title):
            role = "part"
        elif pins and _is_power_symbol(part_title):
            role = "power"
        components.append(Component(
            id=cid, ref=ref, part=str(part),
            x=x, y=y, rotation=rot, mirror=mirror, body=body,
            body_local=sym["bbox"] if sym else None,
            pins=pins, z=comp_rec.z,
            attrs={"role": role, "part_id": str(d.get("partId") or "")},
        ))
    components.sort(key=lambda c: c.z)

    wires, wire_net_attrs = _wires(page, attrs, cfg)
    # 零长度导线（网络端口自带的占位图元）不承载几何信息，剔除以免污染指标
    wires = [w for w in wires if len(w.points) >= 2 and w.length >= 0.5]
    _orient_labels(components, wires, labels, cfg)

    # 网络标签（addNetLabel）：ATTR key=NET、带坐标、且父对象不是导线。
    # 父对象是导线的 NET 属性只是导线的网络名标注，不能当独立标签参与重叠判定。
    wire_ids = {w.id.split("#")[0] for w in wires}
    for r in page.by_type("ATTR"):
        d = r.data
        if str(d.get("key")) != "NET" or not str(d.get("value") or "").strip():
            continue
        if d.get("x") is None or d.get("y") is None:
            continue
        is_wire_name = str(d.get("parentId") or "") in wire_ids
        nx, ny = float(d["x"]), float(d["y"])
        nrot = float(d.get("rotation") or 0)
        text = str(d["value"]).strip()
        labels.append(Label(id=f"nl:{r.id}", text=text, net=text, x=nx, y=ny,
                            rotation=nrot,
                            kind="wire_name" if is_wire_name else "local",
                            rect=label_rect((nx, ny), nrot, text, cfg.font)))
    nets = _link_nets(components, wires, labels, wire_net_attrs, cfg)

    # ---- 图页 ----
    declared = _page_size(page)
    content = _content_bounds([c for c in components if c.attrs.get("role") != "graphic"],
                              wires, labels)
    page_rect, page_conflict = _make_page(declared, content)

    grid_vals: list[float] = []
    for w in wires:
        grid_vals += [p[0] for p in w.points] + [p[1] for p in w.points]
    grid_vals += [c.x for c in components] + [c.y for c in components]
    grid = infer_grid(grid_vals)

    page_title = _page_title(page)
    meta: dict[str, Any] = {
        "page_declared": declared, "page_conflict": page_conflict,
        "page_title": page_title, "doc_uuid": page.uuid,
        "documents": dict(Counter(d.doc_type for d in docs)),
        "missing_symbol": missing_symbol,
    }
    # 工程树绑定：project_id / board_name / bound（没有 .eprj3 时留空、bound=None）
    meta.update(_project_meta(page, page_title, source))

    manifest = Manifest(
        page=page_rect, components=components, wires=wires, labels=labels,
        nets=nets, modules=[], unit_mils=10.0, grid=grid,
        source=source or {"kind": "easyeda", "path": "", "page_index": page_index},
        meta=meta,
    )
    _group_modules(manifest)
    stats = _stats(manifest, cfg)
    manifest.meta["stats"] = stats
    return manifest, stats


# ---------------------------------------------------------------- 内部

def _orient_labels(components: list[Component], wires: list[Wire],
                   labels: list[Label], cfg: ImportConfig) -> None:
    """让标签文本朝「外侧」延伸，避免估算框压进器件主体造成误报。

    优先级：
      1. 锚点与某条导线端点重合 -> 朝导线反方向（标签在线的自由端）；
      2. 锚点与某器件引脚重合   -> 朝器件主体外侧；
      3. 都没有                 -> 保留文件中的 rotation。
    文件里 rotation 表示文本朝向，但不同图元锚点语义不一致，直接采用会产生误报。
    """
    if not labels:
        return
    pin_idx: dict[tuple[int, int], list[tuple[Component, tuple[float, float]]]] = defaultdict(list)
    for c in components:
        for p in c.pins:
            pin_idx[(int(p.at[0] // 1.0), int(p.at[1] // 1.0))].append((c, p.at))

    wire_idx: dict[tuple[int, int], list[tuple[Wire, int]]] = defaultdict(list)
    for w in wires:
        for i, p in enumerate(w.points):
            wire_idx[(int(p[0] // 1.0), int(p[1] // 1.0))].append((w, i))

    def near(cell, table):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for item in table.get((cell[0] + dx, cell[1] + dy), ()):
                    yield item

    def snap_dir(vx: float, vy: float) -> float:
        if abs(vx) >= abs(vy):
            return 0.0 if vx >= 0 else 180.0
        return 90.0 if vy >= 0 else 270.0

    for l in labels:
        anchor = (l.x, l.y)
        cell = (int(anchor[0] // 1.0), int(anchor[1] // 1.0))
        direction: float | None = None

        for w, i in near(cell, wire_idx):
            p = w.points[i]
            if abs(p[0] - anchor[0]) > 0.6 or abs(p[1] - anchor[1]) > 0.6:
                continue
            refs = [w.points[j] for j in (i - 1, i + 1) if 0 <= j < len(w.points)]
            for ref in refs:
                if abs(ref[0] - anchor[0]) > 0.6 or abs(ref[1] - anchor[1]) > 0.6:
                    direction = snap_dir(anchor[0] - ref[0], anchor[1] - ref[1])
                    break
            if direction is not None:
                break

        if direction is None:
            for c, at in near(cell, pin_idx):
                if abs(at[0] - anchor[0]) <= 0.6 and abs(at[1] - anchor[1]) <= 0.6:
                    if c.body and c.body.area > 0:
                        direction = snap_dir(anchor[0] - c.body.cx, anchor[1] - c.body.cy)
                    break

        if direction is None:
            # 自由标签：朝最近器件主体的反方向，避免文本指进器件
            best = None
            for c in components:
                if not c.body or c.body.area <= 0 or _nonpart(c):
                    continue
                d = c.body.gap(Rect(anchor[0], anchor[1], anchor[0], anchor[1]))
                if d <= 45 and (best is None or d < best[0]):
                    best = (d, c)
            if best:
                c = best[1]
                direction = snap_dir(anchor[0] - c.body.cx, anchor[1] - c.body.cy)

        if direction is not None:
            l.rotation = direction
        l.rect = label_rect(anchor, l.rotation, l.text, cfg.font)


POWER_PREFIXES = ("ground-", "power-", "gnd-", "vcc-", "vdd-", "vss-", "netport-")


def _is_power_symbol(part_title: str) -> bool:
    """电源/地/网络端口这类「贴在引脚上的标志」：位置天然与人重叠，不参与几何判定。"""
    return part_title.strip().lower().startswith(POWER_PREFIXES)


def _nonpart(c: Component) -> bool:
    return c.attrs.get("role") in ("graphic", "power")


def _pin_direction(pin_rotation: float, comp_rotation: float, mirror: bool) -> float:
    """引脚朝外方向：引脚 rot 指向符号内部，故取反 180°；再叠加镜像与器件旋转。"""
    deg = pin_rotation + 180.0
    vx, vy = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    if mirror:
        vx = -vx
    r = math.radians(comp_rotation)
    dx = vx * math.cos(r) - vy * math.sin(r)
    dy = vx * math.sin(r) + vy * math.cos(r)
    return round(math.degrees(math.atan2(dy, dx)) % 360.0, 3)


def _symbols(docs: list[Doc]) -> dict[str, dict]:
    """符号几何，按「符号 uuid + 子部件名」建索引。

    多单元器件（如 TSV774 四运放）在同一个 SYMBOL 文档里有多个 PART，
    每个 PART 的引脚用 partId 区分；只取整个文档的引脚会把别的单元也算进来。
    """
    out: dict[str, dict] = {}
    for d in docs:
        if d.doc_type != "SYMBOL":
            continue
        parts: dict[str, dict] = {}
        pins_by_part: dict[str, list[dict]] = defaultdict(list)
        all_pins: list[dict] = []
        for r in d.records:
            if r.type == "PART" and isinstance(r.data.get("BBOX"), list) and len(r.data["BBOX"]) == 4:
                title = str(r.data.get("title") or "")
                parts[title] = {"bbox": Rect.from_box(r.data["BBOX"]), "title": title}
            elif r.type == "PIN" and r.id:
                part = str(r.data.get("partId") or "")
                pin = {
                    "id": r.id,
                    "x": float(r.data.get("x", 0) or 0),
                    "y": float(r.data.get("y", 0) or 0),
                    "length": float(r.data.get("length", 0) or 0),
                    "rotation": float(r.data.get("rotation", 0) or 0),
                }
                pins_by_part[part].append(pin)
                all_pins.append(pin)
        pin_attrs: dict[str, dict[str, Any]] = defaultdict(dict)
        for r in d.records:
            if r.type == "ATTR" and r.data.get("parentId"):
                pin_attrs[str(r.data["parentId"])][str(r.data.get("key"))] = r.data.get("value")
        if not parts:
            continue
        first_title = next(iter(parts))
        for title, info in parts.items():
            pins = pins_by_part.get(title)
            if not pins and len(parts) == 1:
                pins = all_pins  # 单部件符号的 PIN 没有 partId
            out[f"{d.uuid}::{title}"] = {
                "bbox": info["bbox"], "pins": pins or [],
                "pin_attrs": dict(pin_attrs), "title": title,
            }
        # 单部件符号没有 partId 时也能命中
        out.setdefault(f"{d.uuid}::", out[f"{d.uuid}::{first_title}"])
    return out


def _devices(docs: list[Doc]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for d in docs:
        if d.doc_type != "DEVICE":
            continue
        for r in d.records:
            if r.type == "META":
                out[d.uuid] = {"title": str(r.data.get("title") or ""),
                               "attributes": dict(r.data.get("attributes") or {})}
    return out


def _attrs_by_parent(page: Doc) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = defaultdict(dict)
    for r in page.by_type("ATTR"):
        pid = r.data.get("parentId")
        key = r.data.get("key")
        if pid is None or key is None:
            continue
        out[str(pid)][str(key)] = r.data.get("value")
    return dict(out)


def _resolve_symbol(comp_attrs: dict, comp_data: dict, devices: dict, symbols: dict) -> dict | None:
    uuid = comp_attrs.get("Symbol")
    if not uuid:
        dev = comp_attrs.get("Device")
        if dev and dev in devices:
            uuid = devices[dev].get("attributes", {}).get("Symbol")
    if not uuid:
        return None
    part_id = str(comp_data.get("partId") or "")
    for key in (f"{uuid}::{part_id}", f"{uuid}::"):
        if key in symbols:
            return symbols[key]
    return None


def _wires(page: Doc, attrs: dict[str, dict], cfg: ImportConfig) -> tuple[list[Wire], dict[str, str]]:
    groups: dict[str, list[tuple[tuple[float, float], tuple[float, float]]]] = defaultdict(list)
    for r in page.by_type("LINE"):
        g = r.data.get("lineGroup")
        if not g:
            continue
        try:
            a = (float(r.data["startX"]), float(r.data["startY"]))
            b = (float(r.data["endX"]), float(r.data["endY"]))
        except (KeyError, TypeError, ValueError):
            continue
        groups[str(g)].append((a, b))

    # WIRE 记录上的 NET 属性即该段导线所属网络名
    wire_net: dict[str, str] = {}
    for wid, a in attrs.items():
        if "NET" in a and str(a.get("NET") or "").strip():
            wire_net[wid] = str(a["NET"]).strip()

    wires: list[Wire] = []
    for wid, segs in groups.items():
        for i, path in enumerate(chain_segments(segs)):
            wires.append(Wire(id=wid if i == 0 else f"{wid}#{i}", points=path,
                              net=wire_net.get(wid)))
    return wires, wire_net


def _link_nets(components: list[Component], wires: list[Wire], labels: list[Label],
               wire_net: dict[str, str], cfg: ImportConfig) -> list[Net]:
    uf = UnionFind()
    pc = PointClusters(cfg.tol)

    wire_nodes: list[tuple[Wire, list[int]]] = []
    for w in wires:
        nodes = [pc.get(x, y) for x, y in w.points]
        for a, b in zip(nodes, nodes[1:]):
            uf.union(a, b)
        wire_nodes.append((w, nodes))

    # 引脚落在某段导线中间（T 接）时，把该引脚并入这条导线
    pin_points = [(c, p) for c in components for p in c.pins]
    for w in wires:
        segs = polyline_segments(w.points)
        for c, p in pin_points:
            if any(point_on_segment(p.at, s, 0.6) for s in segs):
                uf.union(pc.get(p.at[0], p.at[1]), pc.get(*w.points[0]))

    # 导线端点落在另一条导线中间（导线 T 接）同样要并网，
    # 否则从主线上分出的短桩会被算成独立网络。
    all_segs = [(w, s) for w in wires for s in polyline_segments(w.points)]
    for w in wires:
        for x, y in (w.points[0], w.points[-1]):
            for w2, s in all_segs:
                if w2 is w:
                    continue
                if point_on_segment((x, y), s, 0.6):
                    uf.union(pc.get(x, y), pc.get(*w2.points[0]))
                    break

    pin_nodes: list[tuple[Component, Pin, int]] = []
    for c in components:
        for p in c.pins:
            pin_nodes.append((c, p, pc.get(p.at[0], p.at[1])))

    label_nodes: list[tuple[Label, int]] = []
    for l in labels:
        label_nodes.append((l, pc.get(l.x, l.y)))

    # 按根聚合
    groups: dict[int, dict[str, Any]] = defaultdict(lambda: {"pins": [], "wires": [], "labels": []})
    for c, p, n in pin_nodes:
        groups[uf.find(n)]["pins"].append((c, p))
    for w, nodes in wire_nodes:
        groups[uf.find(nodes[0])]["wires"].append(w)
    for l, n in label_nodes:
        groups[uf.find(n)]["labels"].append(l)

    nets: dict[str, Net] = {}
    orphan = 0
    for root, g in groups.items():
        if not g["pins"] and not g["labels"] and not g["wires"]:
            continue
        name = ""
        if g["labels"]:
            name = max((l.text for l in g["labels"]), key=len)
        elif g["wires"]:
            for w in g["wires"]:
                if w.net:
                    name = w.net
                    break
        if not name:
            orphan += 1
            name = f"N${orphan}"
        connected = bool(g["wires"] or g["labels"] or len(g["pins"]) > 1)
        pins = []
        for c, p in g["pins"]:
            p.connected = connected
            p.net = name
            pins.append((c.id, p.number))
        if name in nets:
            nets[name].pins.extend(pins)
        else:
            nets[name] = Net(name=name, pins=pins, kind="wire" if g["wires"] else "label")
        for w in g["wires"]:
            w.net = name
    for l in labels:
        l.net = l.text

    # 同名标签跨模块合并
    merged: dict[str, Net] = {}
    for n in nets.values():
        if n.name in merged:
            m = merged[n.name]
            seen = set(m.pins)
            m.pins.extend(p for p in n.pins if p not in seen)
            if n.kind == "label":
                m.kind = "label"
        else:
            merged[n.name] = n

    return [merged[k] for k in sorted(merged)]


def _group_modules(manifest: Manifest) -> None:
    uf = UnionFind()
    for c in manifest.components:
        uf.find(c.id)
    comp_by_id = {c.id: c for c in manifest.components}
    for net in manifest.nets:
        if net.kind != "wire":
            continue
        ids = [cid for cid, _ in net.pins if cid in comp_by_id]
        for a, b in zip(ids, ids[1:]):
            uf.union(a, b)
    buckets: dict[Any, list[Any]] = defaultdict(list)
    for c in manifest.components:
        if _nonpart(c):
            continue
        buckets[uf.find(c.id)].append(c)

    modules: list[Module] = []
    for i, (root, comps) in enumerate(sorted(buckets.items(), key=lambda kv: -len(kv[1])), 1):
        name = f"M{i}"
        rect = _union([c.body for c in comps if c.body])
        for c in comps:
            c.module = name
        modules.append(Module(name=name, rect=rect, component_ids=[c.id for c in comps],
                              attrs={"size": len(comps)}))
    manifest.modules = modules
    for net in manifest.nets:
        net.modules = sorted({c.module for cid, _ in net.pins
                              if (c := comp_by_id.get(cid)) and c.module})


def _union(rects: Iterable[Rect]) -> Rect | None:
    out = None
    for r in rects:
        out = r if out is None else out.union(r)
    return out


def _content_bounds(components: list[Component], wires: list[Wire], labels: list[Label]) -> Rect:
    pts: list[tuple[float, float]] = []
    for c in components:
        if c.body:
            pts += c.body.corners()
        for p in c.pins:
            pts.append(p.at)
    for w in wires:
        pts += w.points
    for l in labels:
        if l.rect:
            pts += l.rect.corners()
    return Rect.from_points(pts) if pts else Rect(0, 0, 0, 0)


def _page_size(page: Doc) -> str | None:
    for r in page.by_type("ATTR"):
        if r.data.get("key") in ("Page Size", "Size"):
            v = r.data.get("value")
            if v:
                return str(v).strip()
    return None


def _page_title(page: Doc) -> str:
    for r in page.by_type("META"):
        if r.data.get("title"):
            return str(r.data["title"])
    return ""


def _make_page(declared: str | None, content: Rect) -> tuple[Rect, bool]:
    size = PAGE_SIZES.get((declared or "").upper())
    if size:
        page = Rect(0, -size[1], size[0], 0)
        pad = 20.0
        if (content.x1 >= -pad and content.y1 >= page.y1 - pad
                and content.x2 <= page.x2 + pad and content.y2 <= pad):
            return page, False
        grown = content.expanded(40.0).union(page)
        return grown, True
    return content.expanded(40.0), True


def _stats(manifest: Manifest, cfg: ImportConfig) -> dict[str, Any]:
    pts = []
    for w in manifest.wires:
        pts += w.points
    pin_on_wire = 0
    total_pins = 0
    for c in manifest.components:
        for p in c.pins:
            total_pins += 1
            if any(abs(p.at[0] - x) <= cfg.tol and abs(p.at[1] - y) <= cfg.tol for x, y in pts):
                pin_on_wire += 1
    return {
        "components": len(manifest.components),
        "pins": total_pins,
        "pin_on_wire": pin_on_wire,
        "pin_on_wire_ratio": round(pin_on_wire / total_pins, 4) if total_pins else 0.0,
        "wires": len(manifest.wires),
        "segments": sum(max(0, len(w.points) - 1) for w in manifest.wires),
        "labels": len(manifest.labels),
        "nets": len(manifest.nets),
        "modules": len(manifest.modules),
        "unconnected_pins": sum(1 for c in manifest.components for p in c.pins if not p.connected),
        "missing_symbol": len(manifest.meta.get("missing_symbol") or []),
    }
