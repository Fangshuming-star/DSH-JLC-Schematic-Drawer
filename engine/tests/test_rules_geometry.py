"""三条新规则的回归用例：S-WIRE-DANGLING / H-CONTENT-OVERFLOW / S-NET-ORPHAN。

每个规则三类：命中 / 不命中 / 边界。断言绑定真实几何（坐标、尺寸、容差），
不只断言条数——这样规则改判据时测试会明确失败。
"""
import unittest

from schopt.geometry import Rect
from schopt.model import Component, Label, Manifest, Net, Pin, Wire
from schopt.rules import RulesConfig, run_rules

PAGE = Rect(0, -1000, 1400, 0)


def manifest(**kw) -> Manifest:
    base = dict(page=PAGE, components=[], wires=[], labels=[], nets=[], modules=[],
                grid=5.0, meta={})
    base.update(kw)
    return Manifest(**base)


def comp(ident, ref, box, pins=()) -> Component:
    return Component(id=ident, ref=ref, body=Rect(*box),
                     pins=[Pin(number=str(i), at=pt) for i, pt in enumerate(pins)])


def rules_of(findings):
    return [f.rule for f in findings]


def found(findings, rule):
    return [f for f in findings if f.rule == rule]


class WireDanglingTest(unittest.TestCase):
    """S-WIRE-DANGLING：端点不接引脚、不接其它导线、也没有标签才算悬空。"""

    def test_hit_reports_both_endpoints_with_coordinates(self):
        man = manifest(wires=[Wire(id="w1", points=[(100, 0), (200, 0)])])
        hits = found(run_rules(man), "S-WIRE-DANGLING")
        self.assertEqual(len(hits), 2)
        self.assertEqual({tuple(f.geometry["point"]) for f in hits},
                         {(100.0, 0.0), (200.0, 0.0)})
        self.assertTrue(all(f.elements[0]["id"] == "w1" for f in hits))

    def test_pin_to_pin_wire_not_dangling(self):
        man = manifest(
            components=[comp("a", "R1", (90, -10, 110, 10), pins=[(110, 0)]),
                        comp("b", "R2", (190, -10, 210, 10), pins=[(190, 0)])],
            wires=[Wire(id="w1", points=[(110, 0), (190, 0)])],
        )
        self.assertEqual(found(run_rules(man), "S-WIRE-DANGLING"), [])

    def test_boundary_label_offset_depends_on_named_wire(self):
        # 无名导线：标签必须贴住端点（≤0.6 单位）；7 单位外仍判悬空
        unnamed = manifest(
            wires=[Wire(id="w1", points=[(100, 0), (200, 0)])],
            labels=[Label(id="l", text="VIN", net="VIN", x=200, y=7)],
        )
        self.assertEqual(len(found(run_rules(unnamed), "S-WIRE-DANGLING")), 2)
        # 有名导线：网标锚点允许 8 单位偏移，7 单位内不算悬空，只剩 (100,0) 端
        named = manifest(
            wires=[Wire(id="w1", points=[(100, 0), (200, 0)], net="VIN")],
            labels=[Label(id="l", text="VIN", net="VIN", x=200, y=7)],
        )
        hits = found(run_rules(named), "S-WIRE-DANGLING")
        self.assertEqual(len(hits), 1)
        self.assertEqual(tuple(hits[0].geometry["point"]), (100.0, 0.0))


class ContentOverflowTest(unittest.TestCase):
    """H-CONTENT-OVERFLOW：内容尺寸超出声明图框 2% 容差才判硬。"""

    def test_hit_reports_content_and_over(self):
        man = manifest(components=[comp("u", "U1", (0, 0, 1300, 50))],
                       meta={"page_declared": [1000.0, 800.0]})
        hits = found(run_rules(man), "H-CONTENT-OVERFLOW")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].severity, "hard")
        self.assertEqual(hits[0].geometry["content"], [1300.0, 50.0])
        self.assertEqual(hits[0].geometry["declared"], [1000.0, 800.0])
        self.assertEqual(hits[0].geometry["over"], [300.0, 0.0])
        self.assertIn("1300x50", hits[0].message)

    def test_content_inside_page_not_flagged(self):
        man = manifest(components=[comp("u", "U1", (0, 0, 900, 600))],
                       meta={"page_declared": [1000.0, 800.0]})
        self.assertEqual(found(run_rules(man), "H-CONTENT-OVERFLOW"), [])

    def test_boundary_two_percent_tolerance(self):
        # 声明 1000 宽 -> 容差 20：正好 1020 不报，1020.1 才报
        at_limit = manifest(wires=[Wire(id="w", points=[(0, 0), (1020.0, 0)])],
                            meta={"page_declared": [1000.0, 800.0]})
        self.assertEqual(found(run_rules(at_limit), "H-CONTENT-OVERFLOW"), [])
        past = manifest(wires=[Wire(id="w", points=[(0, 0), (1020.1, 0)])],
                        meta={"page_declared": [1000.0, 800.0]})
        hits = found(run_rules(past), "H-CONTENT-OVERFLOW")
        self.assertEqual(len(hits), 1)
        self.assertAlmostEqual(hits[0].geometry["over"][0], 20.1, places=3)
        self.assertEqual(hits[0].geometry["tolerance"], [20.0, 16.0])


class NetOrphanTest(unittest.TestCase):
    """S-NET-ORPHAN：只有 1 个引脚、没有标签、且名字是 N$ / 无名 的网。"""

    def test_hit_single_pin_auto_net(self):
        man = manifest(nets=[Net(name="N$1", pins=[("U1", "7")])])
        hits = found(run_rules(man), "S-NET-ORPHAN")
        self.assertEqual(len(hits), 1)
        self.assertIn("U1", hits[0].message)
        self.assertIn("7", hits[0].message)
        self.assertEqual(hits[0].elements[0]["id"], "N$1")

    def test_labeled_or_multi_pin_net_not_orphan(self):
        man = manifest(nets=[Net(name="N$1", pins=[("U1", "7")]),
                             Net(name="N$2", pins=[("U2", "1"), ("U3", "2")])],
                       labels=[Label(id="l", text="N$1", net="N$1", x=0, y=0)])
        self.assertEqual(found(run_rules(man), "S-NET-ORPHAN"), [])

    def test_boundary_named_single_pin_not_orphan_but_unnamed_is(self):
        # 自定义名（VIN）的单引脚网不算孤网；无名网要报，并标出 (无名)
        named = manifest(nets=[Net(name="VIN", pins=[("J1", "1")])])
        self.assertEqual(found(run_rules(named), "S-NET-ORPHAN"), [])
        unnamed = manifest(nets=[Net(name="", pins=[("J1", "1")])])
        hits = found(run_rules(unnamed), "S-NET-ORPHAN")
        self.assertEqual(len(hits), 1)
        self.assertIn("(无名)", hits[0].message)


class PageUnboundRuleTest(unittest.TestCase):
    """S-PAGE-UNBOUND：默认关闭；只有明确 bound=False 才报，None 表示未知不报。"""

    def test_default_off_even_when_unbound(self):
        man = manifest(meta={"bound": False, "page_title": "P1"})
        self.assertEqual(found(run_rules(man), "S-PAGE-UNBOUND"), [])

    def test_enabled_reports_unbound_with_reason(self):
        man = manifest(meta={"bound": False, "page_title": "P1",
                             "binding_reason": "schematic_unbound",
                             "project_id": "Proj"})
        hits = found(run_rules(man, RulesConfig(check_page_unbound=True)), "S-PAGE-UNBOUND")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].severity, "soft")
        self.assertIn("schematic_unbound", hits[0].message)

    def test_enabled_ignores_unknown_or_bound(self):
        cfg = RulesConfig(check_page_unbound=True)
        unknown = manifest(meta={"bound": None})
        bound = manifest(meta={"bound": True})
        self.assertEqual(found(run_rules(unknown, cfg), "S-PAGE-UNBOUND"), [])
        self.assertEqual(found(run_rules(bound, cfg), "S-PAGE-UNBOUND"), [])


if __name__ == "__main__":
    unittest.main()
