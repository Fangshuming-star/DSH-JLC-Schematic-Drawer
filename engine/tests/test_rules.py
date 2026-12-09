import unittest

from schopt.geometry import Rect
from schopt.model import Component, Label, Manifest, Net, Pin, Wire
from schopt.rules import RulesConfig, run_rules
from schopt.verify import score, verify

PAGE = Rect(0, -1000, 1400, 0)


def manifest(**kw) -> Manifest:
    base = dict(page=PAGE, components=[], wires=[], labels=[], nets=[], modules=[],
                grid=5.0, meta={})
    base.update(kw)
    return Manifest(**base)


def comp(ident, ref, box, pins=(), **kw) -> Component:
    return Component(id=ident, ref=ref, body=Rect(*box),
                     pins=[Pin(number=str(i), at=pt) for i, pt in enumerate(pins)], **kw)


def rules_of(findings):
    return [f.rule for f in findings]


class OverlapTest(unittest.TestCase):
    def test_component_overlap_is_hard(self):
        man = manifest(components=[comp("a", "R1", (0, 0, 40, 20)),
                                   comp("b", "R2", (10, 0, 50, 20))])
        found = run_rules(man)
        hard = [f for f in found if f.rule == "H-COMP-OVERLAP"]
        self.assertEqual(len(hard), 1)
        self.assertEqual(hard[0].severity, "hard")
        self.assertIn("平移", hard[0].suggest[0])

    def test_touching_edges_not_overlap(self):
        man = manifest(components=[comp("a", "R1", (0, 0, 40, 20)),
                                   comp("b", "R2", (40, 0, 80, 20))])
        self.assertNotIn("H-COMP-OVERLAP", rules_of(run_rules(man)))

    def test_single_pin_flags_are_not_tight(self):
        man = manifest(components=[comp("cap", "C1", (0, 0, 20, 10), pins=[(10, 20)]),
                                   comp("gnd", "GND1", (0, 0, 10, 10), pins=[(10, 20)])])
        self.assertNotIn("S-COMP-TIGHT", rules_of(run_rules(man)))


class WireBodyTest(unittest.TestCase):
    def test_wire_through_body_is_hard(self):
        man = manifest(
            components=[comp("u", "U1", (100, 0, 200, 50), pins=[(100, 25)])],
            wires=[Wire(id="w1", points=[(150, -20), (150, 70)])],
        )
        hard = [f for f in run_rules(man) if f.rule == "H-WIRE-BODY"]
        self.assertEqual(len(hard), 1)
        self.assertGreater(hard[0].geometry["penetration"], 1)

    def test_wire_from_own_pin_not_flagged(self):
        # 引脚在主体左边，导线从引脚向左引出：不能算穿体
        man = manifest(
            components=[comp("u", "U1", (100, 0, 200, 50), pins=[(100, 25)])],
            wires=[Wire(id="w1", points=[(100, 25), (40, 25)])],
        )
        self.assertNotIn("H-WIRE-BODY", rules_of(run_rules(man)))


class NcPinTest(unittest.TestCase):
    """明确标记为 NC 的引脚不计未连接。"""

    def test_nc_pattern_skips_float(self):
        man = manifest(components=[comp("j1", "J1", (0, 0, 40, 40), pins=[(10, 10), (30, 30)])])
        cfg = RulesConfig(nc_patterns=["J1.0"])
        found = [f for f in run_rules(man, cfg) if f.rule == "S-PIN-FLOAT"]
        self.assertEqual([f.message for f in found], ["J1 的 1 脚（未命名）未连接"])

    def test_no_pattern_reports_both(self):
        man = manifest(components=[comp("j1", "J1", (0, 0, 40, 40), pins=[(10, 10), (30, 30)])])
        found = [f for f in run_rules(man) if f.rule == "S-PIN-FLOAT"]
        self.assertEqual(len(found), 2)


class PlacementGainTest(unittest.TestCase):
    """可优化项：旋转/平移两脚器件能减少拐角时应当报出来（不是违规，是提示）。"""

    def _two_pin(self, pins):
        return comp("r1", "R1", (190, 80, 210, 120), pins=pins)

    def test_move_down_aligns_both_wires(self):
        man = manifest(
            components=[self._two_pin([(200, 80), (200, 120)])],
            wires=[
                Wire(id="w1", points=[(200, 80), (250, 80), (250, 90), (300, 90)]),
                Wire(id="w2", points=[(200, 120), (250, 120), (250, 130), (300, 130)]),
            ],
        )
        found = [f for f in run_rules(man) if f.rule == "S-PLACEMENT-GAIN"]
        self.assertEqual(len(found), 1)
        self.assertIn("10", found[0].message)
        self.assertEqual(found[0].geometry["bends_before"], 4)
        self.assertEqual(found[0].geometry["bends_ideal"], 0)

    def test_already_aligned_no_hint(self):
        man = manifest(
            components=[self._two_pin([(200, 80), (200, 120)])],
            wires=[
                Wire(id="w1", points=[(200, 80), (300, 80)]),
                Wire(id="w2", points=[(200, 120), (300, 120)]),
            ],
        )
        self.assertNotIn("S-PLACEMENT-GAIN", rules_of(run_rules(man)))


class CorridorOwnershipTest(unittest.TestCase):
    def test_pin_on_wire_mid_segment_is_not_corridor(self):
        """导线从自己引脚上穿过（总线穿过引脚）不算贴体。"""
        man = manifest(
            components=[comp("l", "L1", (190, -245, 210, -225), pins=[(200, -240)])],
            wires=[Wire(id="w1", points=[(150, -240), (250, -240)])],
        )
        self.assertNotIn("S-WIRE-CORRIDOR", rules_of(run_rules(man)))


class LabelTest(unittest.TestCase):
    def test_label_fully_inside_body_is_hard(self):
        man = manifest(
            components=[comp("u", "U1", (100, 0, 200, 50))],
            labels=[Label(id="l", text="VIN", net="VIN", x=110, y=20,
                          rect=Rect(110, 10, 150, 20))],
        )
        found = [f for f in run_rules(man) if f.rule.startswith(("H-LABEL", "S-LABEL"))]
        self.assertTrue(found)
        self.assertEqual(found[0].rule, "H-LABEL-COMP")
        self.assertEqual(found[0].severity, "hard")

    def test_label_small_overlap_is_soft(self):
        # 标签 1000 单位²，与主体只压了 100 单位²（10%）
        man = manifest(
            components=[comp("u", "U1", (100, 0, 110, 10))],
            labels=[Label(id="l", text="VIN", net="VIN", x=90, y=10,
                          rect=Rect(90, 0, 190, 10))],
        )
        found = [f for f in run_rules(man) if f.rule.startswith(("H-LABEL", "S-LABEL"))]
        self.assertTrue(found)
        self.assertEqual(found[0].rule, "S-LABEL-COMP")
        self.assertEqual(found[0].severity, "soft")

    def test_label_label_overlap(self):
        man = manifest(labels=[
            Label(id="a", text="VIN", net="VIN", x=0, y=0, rect=Rect(0, -10, 40, 0)),
            Label(id="b", text="5V", net="5V", x=10, y=0, rect=Rect(10, -10, 50, 0)),
        ])
        found = [f for f in run_rules(man) if f.rule.startswith(("H-LABEL", "S-LABEL"))]
        self.assertTrue(any(f.rule in ("H-LABEL-LABEL", "S-LABEL-LABEL") for f in found))


class OtherRulesTest(unittest.TestCase):
    def test_multi_part_units_are_not_duplicates(self):
        """同一颗多单元器件（U2.1~U2.4）位号相同是合法的。"""
        comps = [Component(id=f"u{i}", ref="U2", body=Rect(i * 100, 0, i * 100 + 10, 10),
                           attrs={"part_id": f"TSV774IYPT.{i}"})
                 for i in range(1, 5)]
        man = manifest(components=comps)
        self.assertNotIn("H-DUP-REF", rules_of(run_rules(man)))

    def test_duplicate_ref(self):
        man = manifest(components=[comp("a", "R1", (0, 0, 10, 10)),
                                   comp("b", "R1", (50, 0, 60, 10))])
        self.assertIn("H-DUP-REF", rules_of(run_rules(man)))

    def test_pin_float(self):
        man = manifest(components=[comp("a", "U1", (0, 0, 40, 40), pins=[(0, 20)])])
        found = [f for f in run_rules(man) if f.rule == "S-PIN-FLOAT"]
        self.assertEqual(len(found), 1)

    def test_off_page(self):
        man = manifest(components=[comp("a", "R1", (1350, 0, 1400, 20))])
        self.assertIn("H-OFF-PAGE", rules_of(run_rules(man)))

    def test_off_page_skipped_when_page_conflict(self):
        man = manifest(components=[comp("a", "R1", (1350, 0, 1400, 20))],
                       meta={"page_conflict": True})
        self.assertNotIn("H-OFF-PAGE", rules_of(run_rules(man)))

    def test_grid_off_point(self):
        man = manifest(wires=[Wire(id="w", points=[(0, 0), (13, 0)])])
        self.assertIn("S-GRID", rules_of(run_rules(man)))

    def test_bends(self):
        man = manifest(wires=[Wire(id="w", points=[(0, 0), (10, 0), (10, 10), (20, 10),
                                                   (20, 20), (30, 20), (30, 30)])])
        self.assertIn("S-BENDS", rules_of(run_rules(man)))

    def test_parallel_wires(self):
        man = manifest(wires=[Wire(id="a", points=[(0, 0), (200, 0)]),
                              Wire(id="b", points=[(0, 3), (200, 3)])])
        self.assertIn("S-PARALLEL", rules_of(run_rules(man)))


class ScoreTest(unittest.TestCase):
    def test_hard_forces_fail(self):
        man = manifest(components=[comp("a", "R1", (0, 0, 40, 20)),
                                   comp("b", "R2", (10, 0, 50, 20))])
        rep = verify(man)
        self.assertEqual(rep["verdict"], "fail")
        self.assertGreater(rep["counts"]["hard"], 0)
        self.assertLess(rep["score"], 100)

    def test_clean_manifest_passes(self):
        man = manifest(components=[comp("a", "R1", (100, -100, 120, -90), pins=[(110, -90)]),
                                   comp("b", "R2", (200, -100, 220, -90), pins=[(210, -90)])],
                       wires=[Wire(id="w", points=[(110, -90), (210, -90)], net="N1")],
                       nets=[Net(name="N1", pins=[("a", "0"), ("b", "0")])])
        for c in man.components:
            for p in c.pins:
                p.connected = True
        rep = verify(man)
        self.assertEqual(rep["counts"]["hard"], 0)
        self.assertEqual(rep["verdict"], "pass", rep["counts"])

    def test_per_rule_penalty_cap(self):
        from schopt.rules import Finding
        many = [Finding(rule="S-CROSS", severity="soft", message=f"m{i}", penalty=2.0)
                for i in range(20)]
        value, verdict, by_rule = score(many, min_score=75)
        self.assertEqual(verdict, "pass")
        self.assertEqual(value, 88.0)   # 100 - min(40, 12)
        self.assertAlmostEqual(by_rule["S-CROSS"], 40.0)


if __name__ == "__main__":
    unittest.main()
