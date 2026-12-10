"""BOM 对账：xlsx 内联字符串读取、位号列自动探测、坐标噪声过滤、CSV 兼容。"""
import html
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from schopt.bom import (BomError, BomTable, read_bom, reconcile, _index_to_col)


def _cell(addr: str, value: str) -> str:
    return (f'<c r="{addr}" t="inlineStr"><is><t>{html.escape(value)}</t></is></c>')


def write_xlsx(path: Path, sheets: dict[str, list[list[str]]]) -> None:
    """写一个最小可读的 xlsx（内联字符串，无共享字符串表）。"""
    names = list(sheets)
    workbook = ['<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
                ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                "<sheets>"]
    rels = ['<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    for i, name in enumerate(names, 1):
        workbook.append(f'<sheet name="{html.escape(name)}" sheetId="{i}" r:id="rId{i}"/>')
        rels.append(f'<Relationship Id="rId{i}" '
                    f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                    f'Target="worksheets/sheet{i}.xml"/>')
    workbook.append("</sheets></workbook>")
    rels.append("</Relationships>")

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", "".join(workbook))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rels))
        for i, name in enumerate(names, 1):
            rows = []
            for r, row in enumerate(sheets[name], 1):
                cells = "".join(_cell(f"{_index_to_col(c)}{r}", v)
                                for c, v in enumerate(row) if v != "")
                rows.append(f'<row r="{r}">{cells}</row>')
            xml = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   f'<sheetData>{"".join(rows)}</sheetData></worksheet>')
            z.writestr(f"xl/worksheets/sheet{i}.xml", xml)


class BomTestBase(unittest.TestCase):
    """临时目录优先；只读安装/沙箱拒绝时退回工作区 out/（与 test_easyeda 一致）。

    注意：某些沙箱只允许在已存在目录里建文件、不允许往「新建子目录」里写，
    所以这里直接在可写目录下用唯一文件名，不另建目录。
    """

    def setUp(self):
        self.base = None
        self._files: list[Path] = []
        self._seq = 0
        for base in (Path(tempfile.gettempdir()), Path("out").absolute()):
            try:
                probe = base / f"_test_bom_probe_{os.getpid()}.txt"
                probe.write_text("x", encoding="utf-8")
                probe.unlink()
                self.base = base
                break
            except OSError:
                continue
        if self.base is None:
            self.skipTest("no writable scratch directory in this install")

    def tearDown(self):
        for p in self._files:
            try:
                p.unlink()
            except OSError:
                pass

    def _new(self, suffix: str) -> Path:
        self._seq += 1
        path = self.base / f"_test_bom_{os.getpid()}_{self._seq}{suffix}"
        self._files.append(path)
        return path

    def xlsx(self, sheets: dict[str, list[list[str]]]) -> Path:
        path = self._new(".xlsx")
        write_xlsx(path, sheets)
        return path

    def csv(self, text: str) -> Path:
        path = self._new(".csv")
        path.write_text(text, encoding="utf-8-sig")
        return path


class XlsxReadTest(BomTestBase):
    def test_inline_strings_and_header_bonus(self):
        path = self.xlsx({"元件表": [
            ["模块", "位号", "参数"],
            ["主控", "U1", "8051"],
            ["主控", "C41", "10uF"],
            ["电源", "R1", "10k"],
        ]})
        table = read_bom(path)
        self.assertEqual(table.fmt, "xlsx")
        self.assertEqual(table.sheet, "元件表")
        self.assertEqual(table.column, "B")
        self.assertEqual(table.header, "位号")
        self.assertEqual(table.refs, ["C41", "R1", "U1"])
        self.assertEqual(table.coordinate_filtered, 0)

    def test_cell_coordinates_never_become_refs(self):
        # B 列的值恰好等于自身单元格地址（B2 在 B2……）：整列判坐标噪声丢弃
        path = self.xlsx({"坐标噪声": [
            ["位号", "坐标"],
            ["U1", "B2"],
            ["C2", "B3"],
            ["R3", "B4"],
            ["U4", "B5"],
        ]})
        table = read_bom(path)
        self.assertEqual(table.column, "A")
        self.assertEqual(table.refs, ["C2", "R3", "U1", "U4"])
        noise = [c for c in table.uncertain_columns if c["column"] == "B"]
        self.assertEqual(len(noise), 1)
        self.assertEqual(noise[0]["status"], "coordinates")
        self.assertNotIn("B2", table.refs)
        self.assertNotIn("A1", table.refs)

    def test_mixed_ref_name_column_fallback(self):
        # 没有纯位号列时，从「位号/名称」列抽首个位号词（U1 IC -> U1）
        path = self.xlsx({"元件表": [
            ["模块", "位号/名称", "参数/型号"],
            ["主控", "U1 IC", "AI8051U"],
            ["驱动", "U2 DRV", "DRV8243HQRXYRQ1"],
            ["电源", "R1 电阻", "10k"],
        ]})
        table = read_bom(path)
        self.assertEqual(table.column, "B")
        self.assertEqual(table.header, "位号/名称")
        self.assertEqual(table.refs, ["R1", "U1", "U2"])

    def test_unknown_column_raises(self):
        path = self.xlsx({"说明": [
            ["模块", "参数"],
            ["主控", "8051"],
            ["驱动", "DRV"],
        ]})
        with self.assertRaises(BomError):
            read_bom(path)


class CsvCompatTest(BomTestBase):
    def test_explicit_ref_header_keeps_multi_ref_split(self):
        # 旧行为：位号列里的 "R2, C3" 按逗号拆成两个位号
        table = read_bom(self.csv('位号,参数\nR1,10k\n"R2, C3",10k\n'))
        self.assertEqual(table.fmt, "csv")
        self.assertTrue(table.explicit_header)
        self.assertEqual(table.refs, ["C3", "R1", "R2"])

    def test_auto_detect_without_ref_header(self):
        table = read_bom(self.csv("模块,器件\n主控,U1\n驱动,U2\n"))
        self.assertEqual(table.column, "B")
        self.assertEqual(table.refs, ["U1", "U2"])

    def test_missing_ref_column_raises(self):
        with self.assertRaises(BomError):
            read_bom(self.csv("模块,参数\n主控,8051\n驱动,DRV\n"))

    def test_reconcile_semantics(self):
        table = BomTable(path="x", fmt="csv", sheet="s", column="A", header="位号",
                         refs=["R1", "R2"])
        out = reconcile(table, {"R2", "R3"})
        self.assertEqual(out["missing_on_page"], ["R1"])
        self.assertEqual(out["extra_on_page"], ["R3"])
        self.assertEqual(out["uncertain_columns"], [])


if __name__ == "__main__":
    unittest.main()
