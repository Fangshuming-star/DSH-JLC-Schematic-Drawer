"""BOM 对账：读 CSV / XLSX，自动探测位号列，与图页器件集合比对。

只用标准库：`zipfile` + `re` + `csv` + `html`，不依赖 openpyxl / pandas。

实现要点
--------
1. xlsx 直接读包内 `xl/worksheets/sheet*.xml`，单元格值来自
   `<is><t>…</t></is>`（内联字符串）、`<v>`（共享字符串索引或数值）。
   **绝不拿单元格的 `r="A1"` 属性当位号**——那正是要过滤的坐标噪声。
2. 位号列按列自动探测：统计该列数据行里「整值形如 ``^[A-Z]{1,3}[0-9]+$``」
   的占比，取最高且 >30% 的列；表头命中「位号 / REF / Reference /
   Designator / 编号」只作加分（+0.25），不单独决定。
3. 没有纯位号列时退化到「首位像位号的词」——例如「位号/名称」列里的
   ``U1 IC``、``C41 电容`` 仍能抽出 U1 / C41。
4. 过滤纯单元格坐标噪声：整列的值都等于自身单元格地址（A1 在 A1、B1 在
   B1……）判为坐标列直接丢弃；选中列里当「值 == 自身地址」且该列已有坐标
   倾向时，逐格剔除并在 ``coordinate_filtered`` 记账。
5. 对外返回 ``{missing_on_page, extra_on_page, uncertain_columns}``——
   缺件（BOM 有、页面没画）与多件（页面有、BOM 没有），外加可疑列清单。
"""
from __future__ import annotations

import csv
import html
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# 位号：1~3 个大写字母 + 数字
REF_RE = re.compile(r"^[A-Z]{1,3}[0-9]+$")
# 从混排文本里找位号词元
TOKEN_RE = re.compile(r"[A-Z]{1,3}[0-9]+")
# 单元格地址（列字母 + 行号）
CELL_RE = re.compile(r"^([A-Z]{1,3})([0-9]+)$")
# 位号列表里的分隔符
SPLIT_RE = re.compile(r"[,，;；、/|\\\s]+")

REF_HEADERS = {"位号", "位号/名称", "REF", "REFS", "REFERENCE", "REFERENCES",
               "DESIGNATOR", "DESIGNATORS", "编号", "元件位号", "元件编号"}
REF_HEADER_HINTS = ("位号", "REF", "DESIGNATOR", "编号")

XLSX_SUFFIXES = {".xlsx", ".xlsm"}


class BomError(ValueError):
    """BOM 读不出位号列 / 格式不支持。"""


# ---------------------------------------------------------------- 数据结构

@dataclass
class Sheet:
    """一张工作表：行号 -> {列字母: 单元格值}。"""
    name: str
    rows: dict[int, dict[str, str]] = field(default_factory=dict)

    def by_column(self) -> dict[str, list[tuple[int, str, str]]]:
        cols: dict[str, list[tuple[int, str, str]]] = {}
        for r in sorted(self.rows):
            for c, v in self.rows[r].items():
                cols.setdefault(c, []).append((r, f"{c}{r}", v))
        for c in cols:
            cols[c].sort(key=lambda t: t[0])
        return cols


@dataclass
class Column:
    """一列位号候选的探测结果。"""
    sheet: str
    column: str
    header: str
    header_bonus: bool
    values: list[tuple[int, str, str]]      # (行号, 单元格地址, 值)，已去掉表头行
    strict_rate: float                      # 整值命中位号正则的占比
    token_rate: float                       # 值里含位号词的占比
    unique: list[str]                       # 该列能抽出的位号（去重、升序）
    coord_ratio: float = 0.0                # 命中值中「值==自身地址」的占比
    coordinate_column: bool = False         # 整列都是自身地址 -> 坐标列

    @property
    def eligible(self) -> bool:
        if self.coordinate_column or len(self.unique) < 2:
            return False
        return self.strict_rate >= 0.30 or (self.strict_rate == 0 and self.token_rate >= 0.60)

    @property
    def score(self) -> float:
        """位号占比 + 表头加分（0.25，只作加分） + 词元覆盖（0.05，弱先验）。"""
        return (self.strict_rate + (0.25 if self.header_bonus else 0.0)
                + 0.05 * self.token_rate)

    def rank(self) -> tuple:
        return (self.score, self.strict_rate, self.token_rate, len(self.unique))

    def to_dict(self) -> dict[str, Any]:
        return {
            "sheet": self.sheet, "column": self.column, "header": self.header,
            "ref_rate": round(self.strict_rate, 3),
            "token_rate": round(self.token_rate, 3),
            "unique_refs": len(self.unique),
            "coordinate_ratio": round(self.coord_ratio, 3),
        }


@dataclass
class BomTable:
    path: str
    fmt: str                                # "xlsx" | "csv"
    sheet: str
    column: str
    header: str
    refs: list[str]
    uncertain_columns: list[dict[str, Any]] = field(default_factory=list)
    coordinate_filtered: int = 0
    explicit_header: bool = False
    sheets_seen: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- xlsx 读取

def _unescape(text: str) -> str:
    return html.unescape(text or "")


def _tag_text(body: str) -> str:
    parts = re.findall(r"<t\b[^>]*>(.*?)</t>", body or "", re.S)
    return _unescape("".join(parts)).strip()


def _first_v(body: str) -> str:
    m = re.search(r"<v\b[^>]*>(.*?)</v>", body or "", re.S)
    return _unescape(m.group(1)).strip() if m else ""


def _attr(attrs: str, name: str) -> str | None:
    m = re.search(rf'\b{re.escape(name)}="([^"]*)"', attrs or "")
    return m.group(1) if m else None


def _index_to_col(index: int) -> str:
    n = int(index) + 1
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _shared_strings(z: zipfile.ZipFile) -> list[str]:
    try:
        raw = z.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    text = raw.decode("utf-8", "replace")
    return [_tag_text(m.group(1)) for m in re.finditer(r"<si\b[^>]*>(.*?)</si>", text, re.S)]


def _sheet_targets(z: zipfile.ZipFile) -> list[tuple[str, str]]:
    """返回 [(显示名, zip 内路径)]，按 workbook 里的顺序；缺清单时按文件名兜底。"""
    names = z.namelist()
    paths = {n for n in names if re.match(r"xl/worksheets/[^/]+\.xml$", n)}

    rels: dict[str, str] = {}
    try:
        rel_root = z.read("xl/_rels/workbook.xml.rels").decode("utf-8", "replace")
        for m in re.finditer(r"<Relationship\b([^>]*)/?>", rel_root):
            rid = _attr(m.group(1), "Id")
            target = _attr(m.group(1), "Target")
            if rid and target:
                target = target.lstrip("/")
                rels[rid] = target if target.startswith("xl/") else f"xl/{target}"
    except KeyError:
        pass

    out: list[tuple[str, str]] = []
    try:
        wb = z.read("xl/workbook.xml").decode("utf-8", "replace")
        for m in re.finditer(r"<sheet\b([^>]*)/?>", wb):
            attrs = m.group(1)
            title = _unescape(_attr(attrs, "name") or "")
            rid = _attr(attrs, "r:id")
            path = rels.get(rid or "", "")
            if not path:
                # 有些导出器把 r:id 写成 id / sheetId，退回同名推断
                path = next((p for p in sorted(paths) if f"sheet{len(out) + 1}.xml" in p), "")
            if path in paths:
                out.append((title or Path(path).stem, path))
    except KeyError:
        pass

    if not out:
        for p in sorted(paths, key=lambda s: int(re.sub(r"\D", "", Path(s).stem) or 0)):
            out.append((Path(p).stem, p))
    return out


def _parse_sheet_xml(text: str, shared: list[str]) -> dict[int, dict[str, str]]:
    rows: dict[int, dict[str, str]] = {}
    for rm in re.finditer(r"<row\b([^>]*?)(?:/>|>(.*?)</row>)", text, re.S):
        r_attr = _attr(rm.group(1), "r")
        if not r_attr or not r_attr.isdigit():
            continue
        row_no = int(r_attr)
        body = rm.group(2) or ""
        cols: dict[str, str] = {}
        for cm in re.finditer(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", body, re.S):
            attrs = cm.group(1)
            cell_body = cm.group(2) or ""
            ref = _attr(attrs, "r") or ""
            m = CELL_RE.match(ref.upper())
            if not m:
                continue
            col = m.group(1)
            ctype = _attr(attrs, "t") or ""
            if ctype == "inlineStr":
                value = _tag_text(cell_body)
            elif ctype == "s":
                try:
                    value = shared[int(_first_v(cell_body))]
                except (ValueError, IndexError):
                    value = ""
            elif ctype == "str":
                value = _first_v(cell_body)
            elif ctype == "b":
                value = "TRUE" if _first_v(cell_body) == "1" else "FALSE"
            elif "<t" in cell_body:
                value = _tag_text(cell_body)
            else:
                value = _first_v(cell_body)
            value = (value or "").strip()
            if value:
                cols[col] = value
        if cols:
            rows[row_no] = cols
    return rows


def read_xlsx(path: str | Path) -> list[Sheet]:
    p = Path(path)
    try:
        z = zipfile.ZipFile(p)
    except zipfile.BadZipFile as exc:
        raise BomError(f"不是有效的 xlsx（zip 解包失败）：{p}") from exc
    with z:
        shared = _shared_strings(z)
        sheets: list[Sheet] = []
        for title, target in _sheet_targets(z):
            try:
                text = z.read(target).decode("utf-8", "replace")
            except KeyError:
                continue
            sheets.append(Sheet(name=title, rows=_parse_sheet_xml(text, shared)))
    if not sheets:
        raise BomError(f"xlsx 里没找到工作表：{p}")
    return sheets


# ---------------------------------------------------------------- CSV 读取

def read_csv(path: str | Path) -> list[Sheet]:
    p = Path(path)
    raw = p.read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", "replace")
    lines = text.splitlines()
    if not lines:
        raise BomError(f"CSV 是空的：{p}")
    dialect = "excel-tab" if p.suffix.lower() in (".tsv", ".tab") else "excel"
    try:
        rows_raw = list(csv.reader(lines, dialect=dialect))
    except csv.Error as exc:
        raise BomError(f"CSV 解析失败：{p}（{exc}）") from exc
    width = max(len(r) for r in rows_raw) if rows_raw else 0
    rows: dict[int, dict[str, str]] = {}
    for i, src in enumerate(rows_raw, 1):
        row = {_index_to_col(j): str(v).strip() for j, v in enumerate(src) if str(v).strip()}
        if row:
            rows[i] = row
    if not rows or not width:
        raise BomError(f"CSV 没有可读内容：{p}")
    return [Sheet(name=p.name, rows=rows)]


# ---------------------------------------------------------------- 位号提取

def _refs_in_value(value: str, strict: bool) -> list[str]:
    """从一个单元格值里抽位号；strict=True 表示该列整列都是纯位号。"""
    v = (value or "").strip()
    if not v:
        return []
    upper = v.upper()
    if strict:
        return [m.group(0) for m in TOKEN_RE.finditer(upper)]
    # 混排列：按分隔符切，收所有整段像位号的（"C3, C4" -> C3/C4，"U1 IC" -> U1）；
    # 整段都不像时才退回「文本里第一个位号词」的弱匹配。
    hits = [part for part in (p.strip() for p in SPLIT_RE.split(upper)) if REF_RE.match(part)]
    if hits:
        return hits
    m = TOKEN_RE.search(upper)
    return [m.group(0)] if m else []


def _header_bonus(header: str) -> bool:
    h = re.sub(r"\s+", "", (header or "")).upper()
    if not h:
        return False
    if h in REF_HEADERS:
        return True
    return any(hint.upper() in h for hint in REF_HEADER_HINTS)


def _detect_columns(sheet: Sheet) -> list[Column]:
    out: list[Column] = []
    for col, cells in sheet.by_column().items():
        header_row, _, header_val = cells[0]
        data = [c for c in cells if c[0] != header_row]
        nonempty = [c for c in data if c[2].strip()]
        if not nonempty:
            continue
        strict_hits = [c for c in nonempty if REF_RE.match(c[2].strip().upper())]
        token_hits = [c for c in nonempty if TOKEN_RE.search(c[2].upper())]
        strict_rate = len(strict_hits) / len(nonempty)
        token_rate = len(token_hits) / len(nonempty)
        coord_eq = sum(1 for _, ref, v in strict_hits if v.strip().upper() == ref)
        coord_ratio = coord_eq / len(strict_hits) if strict_hits else 0.0
        coordinate_column = coord_ratio >= 0.9 and len(strict_hits) >= 3
        unique = _unique_refs(strict_hits + token_hits, strict=strict_rate >= 0.9)
        out.append(Column(
            sheet=sheet.name, column=col, header=header_val,
            header_bonus=_header_bonus(header_val), values=nonempty,
            strict_rate=strict_rate, token_rate=token_rate, unique=unique,
            coord_ratio=coord_ratio, coordinate_column=coordinate_column,
        ))
    return out


def _unique_refs(cells: Iterable[tuple[int, str, str]], strict: bool) -> list[str]:
    seen: list[str] = []
    for _, ref, value in cells:
        if value.strip().upper() == ref:
            continue
        for tok in _refs_in_value(value, strict):
            if tok not in seen:
                seen.append(tok)
    return sorted(seen)


def detect_ref_column(sheets: list[Sheet]) -> tuple[Column | None, list[dict[str, Any]]]:
    """跨工作表挑位号列；返回 (选中列, 可疑列清单)。"""
    candidates: list[Column] = []
    for sheet in sheets:
        candidates.extend(_detect_columns(sheet))
    eligible = [c for c in candidates if c.eligible]
    best = max(eligible, key=lambda c: c.rank()) if eligible else None

    uncertain: list[dict[str, Any]] = []
    for c in candidates:
        if best is not None and c is best:
            continue
        if c.coordinate_column:
            item = c.to_dict()
            item["status"] = "coordinates"
            uncertain.append(item)
        elif c.strict_rate > 0.05 or c.token_rate > 0.30 or c.header_bonus:
            item = c.to_dict()
            item["status"] = "candidate"
            uncertain.append(item)
    uncertain.sort(key=lambda d: (-d["ref_rate"], -d["unique_refs"]))
    return best, uncertain[:8]


# ---------------------------------------------------------------- 入口

def _table_from_sheets(path: Path, sheets: list[Sheet], fmt: str,
                       explicit: tuple[Sheet, Column] | None = None) -> BomTable:
    if explicit is not None:
        sheet, column = explicit
        strict = column.strict_rate >= 0.9
        refs: list[str] = []
        seen: set[str] = set()
        filtered = 0
        for _, cellref, value in column.values:
            v = value.strip()
            if not v:
                continue
            if v.upper() == cellref and column.coord_ratio >= 0.5:
                filtered += 1
                continue
            toks = _refs_in_value(v, strict) or ([v.upper()] if fmt == "csv" else [])
            for tok in toks:
                if tok not in seen:
                    seen.add(tok)
                    refs.append(tok)
        return BomTable(
            path=str(path), fmt=fmt, sheet=sheet.name, column=column.column,
            header=column.header, refs=sorted(refs),
            uncertain_columns=[], coordinate_filtered=filtered,
            explicit_header=True, sheets_seen=[s.name for s in sheets],
        )

    best, uncertain = detect_ref_column(sheets)
    if best is None:
        raise BomError(
            "BOM 里找不到位号列：没有哪一列的位号占比 >30%（表头 位号/REF/Reference 也没命中）")
    strict = best.strict_rate >= 0.9
    refs: list[str] = []
    seen: set[str] = set()
    filtered = 0
    for _, cellref, value in best.values:
        v = value.strip()
        if not v:
            continue
        if v.upper() == cellref and best.coord_ratio >= 0.5:
            filtered += 1
            continue
        for tok in _refs_in_value(v, strict):
            if tok not in seen:
                seen.add(tok)
                refs.append(tok)
    return BomTable(
        path=str(path), fmt=fmt, sheet=best.sheet, column=best.column,
        header=best.header, refs=sorted(refs), uncertain_columns=uncertain,
        coordinate_filtered=filtered, explicit_header=False,
        sheets_seen=[s.name for s in sheets],
    )


def _explicit_csv_column(sheet: Sheet) -> tuple[Sheet, Column] | None:
    """CSV 保留旧行为：表头命中 位号/REF/Reference 就直接用该列。"""
    cols = sheet.by_column()
    for col, cells in cols.items():
        if not cells:
            continue
        header = cells[0][2]
        if _header_bonus(header):
            data = [c for c in cells[1:] if c[2].strip()]
            if not data:
                continue
            strict_hits = [c for c in data if REF_RE.match(c[2].strip().upper())]
            column = Column(
                sheet=sheet.name, column=col, header=header, header_bonus=True,
                values=data,
                strict_rate=len(strict_hits) / len(data),
                token_rate=sum(1 for c in data if TOKEN_RE.search(c[2].upper())) / len(data),
                unique=_unique_refs(data, strict=len(strict_hits) / len(data) >= 0.9),
                coord_ratio=0.0,
            )
            return sheet, column
    return None


def read_bom(path: str | Path) -> BomTable:
    """读 BOM（.xlsx/.xlsm/.csv/.tsv），自动定位位号列并返回位号集合。"""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(str(p))
    suffix = p.suffix.lower()
    if suffix in XLSX_SUFFIXES:
        sheets = read_xlsx(p)
        return _table_from_sheets(p, sheets, "xlsx")
    if suffix in (".csv", ".txt", ".tsv", ".tab"):
        sheets = read_csv(p)
        explicit = _explicit_csv_column(sheets[0])
        return _table_from_sheets(p, sheets, "csv", explicit)
    if suffix in (".xls", ".et"):
        raise BomError(f"旧版 {suffix} 二进制表格不支持；请在 Excel 里另存为 .xlsx 或 .csv")
    raise BomError(f"不支持的 BOM 格式：{suffix or '(无扩展名)'}；请用 .xlsx / .csv")


def reconcile(table: BomTable, page_refs: Iterable[str]) -> dict[str, Any]:
    """对账结果：BOM 有页面没画 = missing_on_page；页面多出 = extra_on_page。"""
    page = {str(r) for r in page_refs if r}
    bom = set(table.refs)
    return {
        "missing_on_page": sorted(bom - page),
        "extra_on_page": sorted(page - bom),
        "uncertain_columns": table.uncertain_columns,
    }
