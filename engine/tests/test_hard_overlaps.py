"""科目覆盖与「所有重叠都是硬错」的回归用例。"""
import re
import unittest
from pathlib import Path

from schopt.geometry import Rect
from schopt.model import Component, Label, Manifest, Pin, Wire
from schopt.rules import RulesConfig, run_rules
from schopt.verify import SUBJECTS

SRC = Path(__file__).resolve().parent.parent / "schopt"
PAGE = Rect(0, -1000, 1400, 0)


def manifest(**kw) -> Manifest:
    base = dict(page=PAGE, components=[], wires=[], labels=[], nets=[], modules=[],
                grid=5.0, meta={})
    base.update(kw)
    return Manifest(**base)


def rules_emitted() -> set[str]:
    out = set()
    for path in SRC.glob("*.py"):
        for m in re.finditer(r'rule\s*=\s*"([A-Z]-[A-Z0-9-]+)"', path.read_text(encoding="utf-8")):
            out.add(m.group(1))
        for m in re.finditer(r'"(H-[A-Z0-9-]+)"\s*if', path.read_text(encoding="utf-8")):
            out.add(m.group(1))
    return out


class SubjectCoverageTest(unittest.TestCase):
    def test_every_rule_maps_to_exactly_one_subject(self):
        emitted = rules_emitted()
        mapped: dict[str, str] = {}
        for subject, rules in SUBJECTS.items():
            for r in rules:
                if r in mapped:
                    self.fail(f"{r} 同时属于 {mapped[r]} 与 {subject}")
                mapped[r] = subject
        missing = sorted(emitted - set(mapped))
        self.assertEqual(missing, [], f"这些规则没有科目：{missing}")


class HardOverlapTest(unittest.TestCase):
    def test_label_label_overlap_is_hard(self):
        man = manifest(labels=[
            Label(id="l1", text="A", net="A", x=100, y=0, rect=Rect(90, -10, 130, 10), rotation=0, kind="pin"),
            Label(id="l2", text="B", net="B", x=110, y=0, rect=Rect(110, -10, 150, 10), rotation=0, kind="pin"),
        ])
        hits = [f for f in run_rules(man) if "LABEL-LABEL" in f.rule]
        self.assertTrue(hits)
        self.assertTrue(all(f.severity == "hard" for f in hits))

    def test_wire_through_pin_row_is_hard(self):
        pins = [Pin(number=str(i), at=(100 + i * 20, 0)) for i in range(4)]
        man = manifest(
            components=[Component(id="c1", ref="J1", body=Rect(90, -40, 190, 40), pins=pins)],
            wires=[Wire(id="w1", points=[(100, 0), (180, 0)])],
        )
        hits = [f for f in run_rules(man) if f.rule == "H-WIRE-PIN-ROW"]
        self.assertTrue(hits, "沿引脚排的导线必须报硬违规")

    def test_short_wire_between_two_pins_not_pin_row(self):
        pins = [Pin(number="1", at=(100, 0)), Pin(number="2", at=(120, 0))]
        man = manifest(
            components=[Component(id="c1", ref="J1", body=Rect(90, -40, 130, 40), pins=pins)],
            wires=[Wire(id="w1", points=[(100, 0), (120, 0)])],
        )
        self.assertEqual([f for f in run_rules(man) if f.rule == "H-WIRE-PIN-ROW"], [])

    def test_two_pin_part_connected_only_by_labels(self):
        man = manifest(
            components=[Component(id="c1", ref="R1", body=Rect(90, -10, 130, 10),
                                  pins=[Pin(number="1", at=(90, 0)), Pin(number="2", at=(130, 0))])],
            labels=[Label(id="l1", text="A", net="A", x=90, y=0, rect=Rect(80, -10, 100, 10),
                          rotation=0, kind="pin"),
                    Label(id="l2", text="B", net="B", x=130, y=0, rect=Rect(120, -10, 140, 10),
                          rotation=0, kind="pin")],
        )
        hits = [f for f in run_rules(man) if f.rule == "S-PART-LABEL-ONLY"]
        self.assertEqual(len(hits), 1)


if __name__ == "__main__":
    unittest.main()
