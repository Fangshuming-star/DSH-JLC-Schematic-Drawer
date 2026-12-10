"""draw dangling 与 S-PART-LABEL-ONLY 几何口径的回归用例。"""
import unittest

from schopt.draw import plan_dangling
from schopt.geometry import Rect
from schopt.model import Component, Label, Manifest, Net, Pin, Wire
from schopt.rules import run_rules

PAGE = Rect(0, -1000, 1400, 0)


def manifest(**kw) -> Manifest:
    base = dict(page=PAGE, components=[], wires=[], labels=[], nets=[], modules=[],
                grid=5.0, meta={})
    base.update(kw)
    return Manifest(**base)


class DanglingPlanTest(unittest.TestCase):
    def test_fully_free_wire_is_removable(self):
        man = manifest(wires=[Wire(id="w1", points=[(100, -100), (300, -100)])])
        plan = plan_dangling(man)
        self.assertEqual(len(plan["wires"]), 1)
        self.assertTrue(plan["wires"][0]["removable"])
        self.assertEqual(plan["ops"][0]["delete_wire"]["id"], "w1")

    def test_wire_attached_to_pin_is_not_removable(self):
        man = manifest(
            components=[Component(id="c1", ref="R1", body=Rect(90, -110, 130, -90),
                                  pins=[Pin(number="1", at=(100, -100))])],
            wires=[Wire(id="w1", points=[(100, -100), (300, -100)])],
        )
        plan = plan_dangling(man)
        self.assertEqual(len(plan["wires"]), 1)
        self.assertEqual(plan["wires"][0]["dangling"], [[300.0, -100.0]])
        self.assertFalse(plan["wires"][0]["removable"])

    def test_named_wire_is_never_auto_removed(self):
        man = manifest(wires=[Wire(id="w1", points=[(100, -100), (300, -100)], net="GND")])
        plan = plan_dangling(man)
        self.assertEqual(plan["ops"], [])


class PartLabelOnlyTest(unittest.TestCase):
    def test_labels_only_part_is_reported(self):
        man = manifest(
            components=[Component(id="c1", ref="R1", body=Rect(90, -10, 130, 10),
                                  pins=[Pin(number="1", at=(90, 0)), Pin(number="2", at=(130, 0))])],
            labels=[Label(id="l1", text="A", net="A", x=90, y=0, rect=Rect(80, -10, 100, 10),
                          rotation=0, kind="pin"),
                    Label(id="l2", text="B", net="B", x=130, y=0, rect=Rect(120, -10, 140, 10),
                          rotation=0, kind="pin")],
        )
        self.assertEqual(len([f for f in run_rules(man) if f.rule == "S-PART-LABEL-ONLY"]), 1)

    def test_part_with_real_wire_is_not_reported(self):
        man = manifest(
            components=[Component(id="c1", ref="R1", body=Rect(90, -10, 130, 10),
                                  pins=[Pin(number="1", at=(90, 0)), Pin(number="2", at=(130, 0))]),
                        Component(id="c2", ref="R2", body=Rect(180, -10, 220, 10),
                                  pins=[Pin(number="1", at=(180, 0))])],
            wires=[Wire(id="w1", points=[(130, 0), (180, 0)])],
            labels=[Label(id="l1", text="A", net="A", x=90, y=0, rect=Rect(80, -10, 100, 10),
                          rotation=0, kind="pin")],
        )
        self.assertEqual([f for f in run_rules(man) if f.rule == "S-PART-LABEL-ONLY"], [])


if __name__ == "__main__":
    unittest.main()
