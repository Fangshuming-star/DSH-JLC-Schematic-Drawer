import unittest

from schopt.labels import FontMetrics, label_rect, text_width
from schopt.model import Component, Label, Manifest, Net, Pin, Wire
from schopt.geometry import Rect


class LabelMetricsTest(unittest.TestCase):
    def setUp(self):
        self.m = FontMetrics(height=10.0)

    def test_fullwidth_wider_than_ascii(self):
        self.assertGreater(text_width("中文", self.m), text_width("ab", self.m))

    def test_digit_narrower_than_letter(self):
        self.assertLess(text_width("1111", self.m), text_width("WWWW", self.m))

    def test_multiline_uses_longest_line(self):
        single = text_width("ABCD", self.m)
        multi = text_width("ABCD\nAB", self.m)
        self.assertAlmostEqual(single, multi)

    def test_label_rect_right(self):
        r = label_rect((100.0, -50.0), 0.0, "VIN", self.m)
        self.assertAlmostEqual(r.x1, 100.0)
        self.assertGreater(r.x2, 100.0)
        self.assertLessEqual(r.y2, -50.0)

    def test_label_rect_left(self):
        r = label_rect((100.0, -50.0), 180.0, "VIN", self.m)
        self.assertAlmostEqual(r.x2, 100.0)
        self.assertLess(r.x1, 100.0)

    def test_area_positive(self):
        r = label_rect((0, 0), 90, "GND", self.m)
        self.assertGreater(r.area, 0)


def make_manifest(**kw) -> Manifest:
    base = dict(page=Rect(0, -1000, 1400, 0), components=[], wires=[], labels=[], nets=[],
                modules=[], grid=5.0)
    base.update(kw)
    return Manifest(**base)


class ModelRoundtripTest(unittest.TestCase):
    def test_pin_connected_survives_roundtrip(self):
        c = Component(id="c1", ref="U1", x=0, y=0, body=Rect(0, 0, 10, 10),
                      pins=[Pin(number="1", at=(10, 5), net="VCC", connected=True),
                            Pin(number="2", at=(10, 6), net=None, connected=False)])
        man = make_manifest(components=[c], wires=[Wire(id="w1", points=[(0, 0), (10, 0)])],
                            labels=[Label(id="l1", text="VCC", net="VCC", x=10, y=5,
                                          rect=Rect(10, 5, 20, 10))],
                            nets=[Net(name="VCC", pins=[("c1", "1")])])
        restored = Manifest.from_dict(man.to_dict())
        self.assertTrue(restored.components[0].pins[0].connected)
        self.assertFalse(restored.components[0].pins[1].connected)
        self.assertEqual(restored.wires[0].points, [(0.0, 0.0), (10.0, 0.0)])
        self.assertEqual(restored.labels[0].text, "VCC")
        self.assertEqual(restored.grid, 5.0)


if __name__ == "__main__":
    unittest.main()
