import json
import unittest
import tempfile
from pathlib import Path

from schopt.easyeda import (ImportConfig, build_manifest, chain_segments, load_project,
                            parse_log, probe)


def line(outer: dict, inner) -> str:
    o = json.dumps(outer, ensure_ascii=False)
    i = json.dumps(inner, ensure_ascii=False) if inner is not None else ""
    return f"{o}||{i}|"


def build_log() -> str:
    rows = []
    # 电阻符号：主体 20x10，引脚在 ±20
    rows.append(line({"type": "DOCHEAD", "ticket": 1},
                     {"docType": "SYMBOL", "uuid": "sym_r", "client": "c1"}))
    rows.append(line({"type": "PART", "ticket": 1, "id": "p1"},
                     {"BBOX": [-10, -5, 10, 5], "title": "RES-0603"}))
    rows.append(line({"type": "PIN", "ticket": 1, "id": "pin1"},
                     {"x": 20, "y": 0, "length": 10, "rotation": 180}))
    rows.append(line({"type": "PIN", "ticket": 1, "id": "pin2"},
                     {"x": -20, "y": 0, "length": 10, "rotation": 0}))
    rows.append(line({"type": "ATTR", "ticket": 1, "id": "pa1"},
                     {"parentId": "pin1", "key": "Pin Name", "value": "1"}))
    rows.append(line({"type": "ATTR", "ticket": 1, "id": "pa2"},
                     {"parentId": "pin1", "key": "Pin Number", "value": "1"}))
    rows.append(line({"type": "ATTR", "ticket": 1, "id": "pb1"},
                     {"parentId": "pin2", "key": "Pin Name", "value": "2"}))
    rows.append(line({"type": "ATTR", "ticket": 1, "id": "pb2"},
                     {"parentId": "pin2", "key": "Pin Number", "value": "2"}))
    # 器件库
    rows.append(line({"type": "DOCHEAD", "ticket": 1},
                     {"docType": "DEVICE", "uuid": "dev_r", "client": "c1"}))
    rows.append(line({"type": "META", "ticket": 1, "id": "m1"},
                     {"title": "RES-0603", "attributes": {"Symbol": "sym_r"}}))
    # 图页：两个电阻 + 一条导线 + 一个全局网络标签
    rows.append(line({"type": "DOCHEAD", "ticket": 1},
                     {"docType": "SCH_PAGE", "uuid": "pg1", "client": "c1"}))
    rows.append(line({"type": "META", "ticket": 1, "id": "meta1"}, {"title": "P1"}))
    rows.append(line({"type": "ATTR", "ticket": 1, "id": "ps1"},
                     {"parentId": "", "key": "Page Size", "value": "A4"}))
    for cid, x, ref in (("c1", 100, "R1"), ("c2", 300, "R2")):
        rows.append(line({"type": "COMPONENT", "ticket": 1, "id": cid},
                         {"x": x, "y": -100, "rotation": 0, "isMirror": False,
                          "partId": "RES-0603.1"}))
        rows.append(line({"type": "ATTR", "ticket": 1, "id": f"{cid}_ref"},
                         {"parentId": cid, "key": "Designator", "value": ref}))
        rows.append(line({"type": "ATTR", "ticket": 1, "id": f"{cid}_sym"},
                         {"parentId": cid, "key": "Symbol", "value": "sym_r"}))
        rows.append(line({"type": "ATTR", "ticket": 1, "id": f"{cid}_dev"},
                         {"parentId": cid, "key": "Device", "value": "dev_r"}))
    # 导线：R1 引脚 1 (120,-100) -> R2 引脚 1 (280,-100)，两段
    rows.append(line({"type": "WIRE", "ticket": 1, "id": "w1"}, {"zIndex": 5}))
    rows.append(line({"type": "LINE", "ticket": 1, "id": "ln1"},
                     {"lineGroup": "w1", "startX": 120, "startY": -100,
                      "endX": 200, "endY": -100}))
    rows.append(line({"type": "LINE", "ticket": 1, "id": "ln2"},
                     {"lineGroup": "w1", "startX": 200, "startY": -100,
                      "endX": 280, "endY": -100}))
    # 全局标签（无 Symbol 的 COMPONENT + Global Net Name）
    rows.append(line({"type": "COMPONENT", "ticket": 1, "id": "c3"},
                     {"x": 280, "y": -100, "rotation": 0, "isMirror": False,
                      "partId": "netlabel"}))
    rows.append(line({"type": "ATTR", "ticket": 1, "id": "c3_net"},
                     {"parentId": "c3", "key": "Global Net Name", "value": "VCC"}))
    return "\n".join(rows) + "\n"


class ParseTest(unittest.TestCase):
    def test_parse_docs(self):
        docs = parse_log(build_log())
        types = [d.doc_type for d in docs]
        self.assertEqual(types, ["SYMBOL", "DEVICE", "SCH_PAGE"])

    def test_chain_segments_forms_polyline(self):
        segs = [((0, 0), (10, 0)), ((10, 0), (10, 10))]
        paths = chain_segments(segs)
        self.assertEqual(len(paths), 1)
        self.assertEqual(len(paths[0]), 3)

    def test_chain_segments_splits_at_branch(self):
        segs = [((0, 0), (10, 0)), ((10, 0), (20, 0)), ((10, 0), (10, 10))]
        paths = chain_segments(segs)
        self.assertGreaterEqual(len(paths), 2)


class ImportTest(unittest.TestCase):
    def setUp(self):
        # 找一个可写目录：优先临时目录，退回 cwd/out，再不行就跳过（只读安装场景）
        self._dir = None
        for maker in (lambda: tempfile.mkdtemp(prefix="schopt-test-"), lambda: str(Path("out").absolute())):
            try:
                cand = Path(maker())
                cand.mkdir(parents=True, exist_ok=True)
                probe = cand / ".probe"
                probe.write_text("x", encoding="utf-8")
                probe.unlink()
                self._dir = str(cand)
                break
            except OSError:
                continue
        if self._dir is None:
            self.skipTest("no writable scratch directory in this install")
        self.tmp = Path(self._dir) / "_test_page.esch2"
        self.tmp.write_text(build_log(), encoding="utf-8")
        docs = load_project(self.tmp)
        from schopt.labels import FontMetrics
        self.man, self.stats = build_manifest(
            docs, 0, ImportConfig(font=FontMetrics(height=8.0)))

    def tearDown(self):
        self.tmp.unlink(missing_ok=True)

    def test_components_and_pins(self):
        self.assertEqual(len(self.man.components), 2)
        r1 = next(c for c in self.man.components if c.ref == "R1")
        self.assertEqual(len(r1.pins), 2)
        # 引脚在符号局部 (±20,0)，器件在 (100,-100) => 绝对坐标 120/-100 与 80/-100
        xs = sorted(p.at[0] for p in r1.pins)
        self.assertEqual(xs, [80.0, 120.0])

    def test_body_from_bbox(self):
        r1 = next(c for c in self.man.components if c.ref == "R1")
        self.assertEqual((r1.body.x1, r1.body.y2), (90.0, -95.0))

    def test_wire_chained_and_named(self):
        self.assertEqual(len(self.man.wires), 1)
        self.assertEqual(self.man.wires[0].points[0], (120.0, -100.0))
        self.assertEqual(self.man.wires[0].points[-1], (280.0, -100.0))

    def test_net_label_and_connectivity(self):
        self.assertEqual([l.text for l in self.man.labels], ["VCC"])
        r1 = next(c for c in self.man.components if c.ref == "R1")
        self.assertTrue(r1.pin("1").connected)
        names = {n.name for n in self.man.nets}
        self.assertIn("VCC", names)

    def test_stats_pin_on_wire(self):
        self.assertEqual(self.stats["components"], 2)
        self.assertEqual(self.stats["pins"], 4)
        self.assertGreaterEqual(self.stats["pin_on_wire_ratio"], 0.5)

    def test_probe(self):
        info = probe(self.tmp)
        self.assertEqual(info["summary"].get("SCH_PAGE"), 1)


REAL = Path("testdata/drv8701e.epru")


@unittest.skipUnless(REAL.exists(), "缺少真实工程样本 testdata/drv8701e.epru")
class RealFileTest(unittest.TestCase):
    """用真实工程验证坐标变换：引脚应大面积落在导线端点上。"""

    def test_pin_on_wire_ratio(self):
        docs = load_project(REAL)
        man, stats = build_manifest(docs, 0)
        self.assertGreater(stats["components"], 40)
        self.assertGreater(stats["pin_on_wire_ratio"], 0.8,
                           "坐标变换或引脚本体解析可能出错")
        self.assertEqual(stats["missing_symbol"], 0)
        self.assertGreater(len(man.labels), 0)
        self.assertGreater(len(man.nets), 10)

    def test_manifest_roundtrip_keeps_verdict(self):
        """清单存盘再读回，审核结论必须一致（role 等标记不能丢）。"""
        from schopt.model import Manifest
        from schopt.verify import verify
        docs = load_project(REAL)
        man, _ = build_manifest(docs, 0)
        before = verify(man)
        after = verify(Manifest.from_dict(man.to_dict()))
        self.assertEqual(before["verdict"], after["verdict"])
        self.assertEqual(before["score"], after["score"])
        self.assertEqual(before["counts"]["hard"], after["counts"]["hard"])
        self.assertEqual(before["counts"]["by_rule"], after["counts"]["by_rule"])


if __name__ == "__main__":
    unittest.main()
