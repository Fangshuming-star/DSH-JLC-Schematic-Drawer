import math
import unittest

from schopt.geometry import (Rect, clip_segment_rect, infer_grid, parallel_overlap,
                             point_on_segment, polyline_bends, segment_rect_penetration,
                             segments_cross, simplify_polyline, snap, transform_local)


class RectTest(unittest.TestCase):
    def test_normalizes(self):
        r = Rect(10, 10, 0, 0)
        self.assertEqual((r.x1, r.y1, r.x2, r.y2), (0, 0, 10, 10))
        self.assertEqual(r.w, 10)
        self.assertEqual(r.area, 100)

    def test_intersect_area_and_gap(self):
        a, b = Rect(0, 0, 10, 10), Rect(5, 5, 15, 15)
        self.assertAlmostEqual(a.intersect_area(b), 25)
        self.assertAlmostEqual(Rect(0, 0, 1, 1).gap(Rect(4, 0, 5, 1)), 3)
        self.assertEqual(Rect(0, 0, 10, 10).gap(Rect(5, 5, 6, 6)), 0)

    def test_overlaps_is_edge_inclusive(self):
        # 线段包围盒是零面积的，intersects 会漏判，overlaps 必须可用
        a = Rect(0, 0, 10, 0)
        b = Rect(5, -5, 5, 5)
        self.assertFalse(a.intersects(b))
        self.assertTrue(a.overlaps(b))

    def test_inset_clamped(self):
        r = Rect(0, 0, 10, 10).inset(100)
        self.assertAlmostEqual(r.w, 0)
        self.assertAlmostEqual(r.h, 0)


class SegmentTest(unittest.TestCase):
    def test_penetration_detects_crossing_body(self):
        body = Rect(0, 0, 100, 50)
        seg = ((50, -10), (50, 60))
        self.assertGreater(segment_rect_penetration(seg, body), 40)

    def test_touching_edge_is_not_penetration(self):
        body = Rect(0, 0, 100, 50)
        seg = ((-10, 0), (0, 0))   # 只贴到边
        self.assertEqual(segment_rect_penetration(seg, body), 0.0)

    def test_clip_returns_inside_length(self):
        body = Rect(0, 0, 10, 10)
        self.assertAlmostEqual(clip_segment_rect(((-5, 5), (15, 5)), body), 10.0)

    def test_parallel_overlap(self):
        r = parallel_overlap(((0, 0), (100, 0)), ((20, 10), (80, 10)))
        self.assertIsNotNone(r)
        length, dist = r
        self.assertAlmostEqual(length, 60)
        self.assertAlmostEqual(dist, 10)
        self.assertIsNone(parallel_overlap(((0, 0), (100, 0)), ((-50, 10), (-10, 10))))

    def test_cross_detection_ignores_endpoints(self):
        self.assertIsNotNone(segments_cross(((0, 0), (10, 0)), ((5, -5), (5, 5))))
        self.assertIsNone(segments_cross(((0, 0), (10, 0)), ((10, 0), (10, 5))))


class PolylineTest(unittest.TestCase):
    def test_bends(self):
        self.assertEqual(polyline_bends([(0, 0), (10, 0)]), 0)
        self.assertEqual(polyline_bends([(0, 0), (10, 0), (10, 10)]), 1)
        self.assertEqual(polyline_bends([(0, 0), (10, 0), (10, 10), (20, 10)]), 2)

    def test_simplify_removes_collinear(self):
        pts = simplify_polyline([(0, 0), (5, 0), (10, 0), (10, 10)])
        self.assertEqual(pts, [(0, 0), (10, 0), (10, 10)])

    def test_point_on_segment(self):
        self.assertTrue(point_on_segment((5, 0), ((0, 0), (10, 0))))
        self.assertFalse(point_on_segment((5, 1), ((0, 0), (10, 0))))


class GridTest(unittest.TestCase):
    def test_infer_grid(self):
        self.assertEqual(infer_grid([0, 5, 10, 15, 20, 25]), 5.0)
        self.assertEqual(infer_grid([0, 10, 20, 30]), 10.0)
        self.assertEqual(infer_grid([]), 1.0)
        self.assertEqual(snap(12.4, 5), 10.0)


class TransformTest(unittest.TestCase):
    def test_rotation_ccw(self):
        x, y = transform_local((10, 0), (0, 0), 90, False)
        self.assertAlmostEqual(x, 0)
        self.assertAlmostEqual(y, 10)

    def test_mirror_then_rotate(self):
        # 镜像作用在局部 X，再逆时针旋转 90°
        x, y = transform_local((10, 0), (0, 0), 90, True)
        self.assertAlmostEqual(x, 0)
        self.assertAlmostEqual(y, -10)

    def test_translate_only(self):
        self.assertEqual(transform_local((1, 2), (10, -10), 0, False), (11, -8))


if __name__ == "__main__":
    unittest.main()
