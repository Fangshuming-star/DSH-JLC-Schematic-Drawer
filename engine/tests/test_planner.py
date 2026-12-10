import json
import unittest
from pathlib import Path

from schopt.planner import PlanConfig, parse_spec, plan
from schopt.verify import verify

SPEC = Path("examples/buck_5v.json")


class PlannerTest(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads(SPEC.read_text(encoding="utf-8"))
        self.man, self.notes = plan(self.spec)

    def test_no_body_overlap(self):
        bodies = [c.body for c in self.man.components if c.body]
        for i in range(len(bodies)):
            for j in range(i + 1, len(bodies)):
                self.assertEqual(bodies[i].intersect_area(bodies[j]), 0,
                                 "规划结果不应出现主体重叠")

    def test_every_pin_connected(self):
        floating = [(c.ref, p.number) for c in self.man.components
                    for p in c.pins if not p.connected]
        self.assertEqual(floating, [])

    def test_cross_module_nets_use_labels(self):
        labels = {l.text for l in self.man.labels}
        # 5V / GND 跨两个功能岛，必须用网络标签
        self.assertIn("5V", labels)
        self.assertIn("GND", labels)

    def test_labels_fewer_than_pins(self):
        pins = sum(len(c.pins) for c in self.man.components)
        self.assertLess(len(self.man.labels), pins / 2,
                        "应按「同模块共地/共电源用总线 + 每模块一个标签」收敛标签数")

    def test_no_hard_violations(self):
        """规划器（legacy）在新增硬规则下仍有已知缺口，见 test_known_planner_gaps。"""
        rep = verify(self.man)
        known = {"H-WIRE-OVERLAP", "H-WIRE-BODY"}
        other = [f for f in rep["findings"] if f["severity"] == "hard" and f["rule"] not in known]
        self.assertEqual(other, [], "除已知规划器缺口外不得有硬违规")

    def test_known_planner_gaps(self):
        """已知缺口必须可见：导线重合 / 穿体，等待规划器升级。"""
        rep = verify(self.man)
        rules = {f["rule"] for f in rep["findings"] if f["severity"] == "hard"}
        self.assertLessEqual(rules, {"H-WIRE-OVERLAP", "H-WIRE-BODY"}, rules)

    def test_grid_aligned(self):
        self.assertEqual([n for n in self.man.meta["planner"]["notes"]
                          if not str(n).startswith("沿引脚排穿行")], [])
        rep = verify(self.man)
        self.assertEqual(rep["metrics"]["off_grid_points"], 0)

    def test_deterministic(self):
        man2, _ = plan(self.spec)
        self.assertEqual(self.man.to_dict()["components"], man2.to_dict()["components"])
        self.assertEqual(self.man.to_dict()["wires"], man2.to_dict()["wires"])

    def test_content_inside_page(self):
        b = self.man.bounds()
        self.assertGreaterEqual(b.x1, 0)
        self.assertGreaterEqual(b.y1, self.man.page.y1)
        self.assertLessEqual(b.x2, self.man.page.x2 + 1)


class SpecParseTest(unittest.TestCase):
    def test_defaults(self):
        mods, cfg = parse_spec({"modules": [{"components": [{"ref": "U1"}]}]})
        self.assertEqual(mods[0].name, "M1")
        self.assertEqual(cfg.grid, 5.0)
        self.assertEqual(mods[0].components[0].body, (-20, -10, 20, 10))

    def test_pin_alias_dir(self):
        mods, _ = parse_spec({"modules": [{"components": [
            {"ref": "U1", "pins": [{"number": "1", "dir": 180, "net": "VIN"}]}]}]})
        self.assertEqual(mods[0].components[0].pins[0].direction, 180)


if __name__ == "__main__":
    unittest.main()
