"""draw relayout 的回归用例：按网聚类压紧进图框。

断言绑定真实几何（包围盒尺寸、图框、ops 位移），不只断言条数。
"""
import unittest

from schopt.draw import PAGE_SIZES, plan_relayout
from schopt.geometry import Rect
from schopt.model import Component, Manifest, Net, Pin, Wire

PAGE = Rect(0, -1000, 2400, 0)


def comp(ident, ref, box) -> Component:
    return Component(id=ident, ref=ref, body=Rect(*box), pins=[Pin(number="1", at=(box[0], box[1]))])


def manifest(components, nets=()) -> Manifest:
    return Manifest(page=PAGE, components=list(components), wires=[], labels=[],
                    nets=list(nets), modules=[], grid=5.0, meta={})


class RelayoutTest(unittest.TestCase):
    def test_wide_layout_is_compacted_into_a4(self):
        # 六个器件横向铺开 1380 单位，A4 只有 1169，必须压紧
        comps = [comp(f"c{i}", f"R{i}", (100 + i * 240, -100, 160 + i * 240, -60)) for i in range(6)]
        plan = plan_relayout(manifest(comps), page_size="A4", cols=0)
        self.assertTrue(plan["ok"])
        self.assertGreater(plan["before_size"][0], PAGE_SIZES["A4"][0])
        self.assertTrue(plan["fits"], plan["summary"])
        self.assertLessEqual(plan["after_size"][0], PAGE_SIZES["A4"][0])
        self.assertEqual(len(plan["ops"]), 6)

    def test_net_cluster_keeps_members_adjacent(self):
        # R1/R2 同网，应被并进同一簇且排在前面
        comps = [comp("a", "C1", (3000, -100, 3060, -60)),
                 comp("b", "R1", (100, -100, 160, -60)),
                 comp("c", "R2", (400, -100, 460, -60))]
        net = Net(name="NET1", pins=[("R1", "1"), ("R2", "1")])
        plan = plan_relayout(manifest(comps, [net]), page_size="A4")
        first = plan["clusters"][0]
        self.assertEqual(sorted(first["refs"]), ["R1", "R2"])
        self.assertTrue(plan["fits"])

    def test_empty_manifest_reports_error(self):
        plan = plan_relayout(manifest([]), page_size="A4")
        self.assertFalse(plan["ok"])
        self.assertIn("error", plan)

    def test_ops_carry_delta_and_target_box(self):
        comps = [comp("a", "R1", (1000, -100, 1100, -40))]
        plan = plan_relayout(manifest(comps), page_size="A4")
        op = plan["ops"][0]["move_component"]
        self.assertEqual(op["ref"], "R1")
        self.assertIsInstance(op["dx"], float)
        self.assertIsInstance(op["dy"], float)
        box = plan["ops"][0]["to"]
        self.assertAlmostEqual(box[2] - box[0], 100.0, places=1)


if __name__ == "__main__":
    unittest.main()
