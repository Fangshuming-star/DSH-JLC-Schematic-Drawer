"""工程树绑定：读 .eprj3 索引，判断图页是否挂在 board 下（缺字段一律留空）。"""
import json
import os
import unittest
from pathlib import Path

from schopt.easyeda import (Doc, build_manifest, find_project_index, parse_log,
                            project_binding, read_project_index)

PAGE_UUID = "sheet1"


def line(outer: dict, inner) -> str:
    o = json.dumps(outer, ensure_ascii=False)
    i = json.dumps(inner, ensure_ascii=False) if inner is not None else ""
    return f"{o}||{i}|"


def page_docs(uuid: str = PAGE_UUID, title: str = "SCH01") -> list[Doc]:
    text = "\n".join([
        line({"type": "DOCHEAD", "ticket": 1},
             {"docType": "SCH_PAGE", "uuid": uuid, "client": "c1"}),
        line({"type": "META", "ticket": 1, "id": "m1"}, {"title": title}),
        line({"type": "ATTR", "ticket": 1, "id": "ps"},
             {"parentId": "", "key": "Page Size", "value": "A4"}),
    ]) + "\n"
    return parse_log(text)


def index_dict(*, board_uuid: str, sch_uuid: str = "sch1",
               sheet_uuid: str = PAGE_UUID, title: str = "SCH01") -> dict:
    return {
        "name": "Demo",
        "profile": {
            "boards": {board_uuid: {"uuid": board_uuid, "title": "主控板"}} if board_uuid else {},
            "schematics": {sch_uuid: {"uuid": sch_uuid, "name": "原理图",
                                      "board": board_uuid}},
            "sheets": {sheet_uuid: {"uuid": sheet_uuid, "title": title,
                                    "schematic_uuid": sch_uuid}},
        },
    }


class BindingTestBase(unittest.TestCase):
    def setUp(self):
        self.base = Path("out").absolute()
        self.roots: list[Path] = []
        probe = self.base / f"_tbind_probe_{os.getpid()}.txt"
        try:
            probe.write_text("x", encoding="utf-8")
            probe.unlink()
        except OSError:
            self.skipTest("out/ 不可写，跳过工程树测试")

    def tearDown(self):
        for root in reversed(self.roots):
            for p in sorted(root.rglob("*"), reverse=True):
                try:
                    p.unlink() if p.is_file() else p.rmdir()
                except OSError:
                    pass
            try:
                root.rmdir()
            except OSError:
                pass

    def make_project(self, name: str, index: dict, page_name: str = "SCH01") -> tuple[Path, Path, Path]:
        root = self.base / f"_tbind_{os.getpid()}_{name}"
        root.mkdir()
        self.roots.append(root)
        idx = root / f"{name}.eprj3"
        idx.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
        page = root / "sch" / "原理图" / f"{page_name}.esch2"
        page.parent.mkdir(parents=True)
        page.write_text("", encoding="utf-8")
        return root, idx, page


class FindIndexTest(BindingTestBase):
    def test_find_index_walks_up_from_page(self):
        root, idx, page = self.make_project("projA", index_dict(board_uuid="b1"))
        self.assertEqual(find_project_index(page), idx)
        self.assertEqual(read_project_index(idx)["name"], "Demo")
        # 页目录 / sch / 工程根 都能找到同一份索引
        self.assertEqual(find_project_index(page.parent), idx)
        self.assertEqual(find_project_index(root), idx)


class ProjectBindingTest(unittest.TestCase):
    def test_bound_page(self):
        binding = project_binding(index_dict(board_uuid="b1"), PAGE_UUID)
        self.assertTrue(binding["bound"])
        self.assertEqual(binding["board_name"], "主控板")
        self.assertEqual(binding["board_uuid"], "b1")
        self.assertEqual(binding["schematic_uuid"], "sch1")
        self.assertEqual(binding["binding_reason"], "bound")

    def test_unbound_schematic(self):
        binding = project_binding(index_dict(board_uuid=""), PAGE_UUID)
        self.assertFalse(binding["bound"])
        self.assertEqual(binding["board_name"], "")
        self.assertEqual(binding["binding_reason"], "schematic_unbound")

    def test_page_not_indexed_and_title_fallback(self):
        # 页面 uuid 对不上，但标题能匹配到 sheet -> 仍能解析出 board
        binding = project_binding(index_dict(board_uuid="b1"), "unknown-uuid", "SCH01")
        self.assertTrue(binding["bound"])
        self.assertIn("matched_by_title", binding["binding_reason"])
        # 标题也对不上 -> 未索引
        missing = project_binding(index_dict(board_uuid="b1"), "unknown-uuid", "别的页")
        self.assertFalse(missing["bound"])
        self.assertEqual(missing["binding_reason"], "page_not_indexed")


class ManifestMetaTest(BindingTestBase):
    def test_manifest_gets_project_and_board(self):
        root, idx, page = self.make_project("projB", index_dict(board_uuid="b1"))
        man, _ = build_manifest(page_docs(), 0, source={"kind": "easyeda", "path": str(page)})
        self.assertEqual(man.meta["project_id"], root.name)
        self.assertEqual(man.meta["project_name"], "Demo")
        self.assertEqual(man.meta["board_name"], "主控板")
        self.assertIs(man.meta["bound"], True)
        self.assertEqual(man.meta["sch_dir"], "原理图")
        self.assertIs(man.meta["sch_dir_match"], True)

    def test_manifest_without_project_leaves_fields_empty(self):
        man, _ = build_manifest(page_docs(), 0, source={"kind": "easyeda", "path": ""})
        self.assertEqual(man.meta["project_id"], "")
        self.assertEqual(man.meta["board_name"], "")
        self.assertIsNone(man.meta["bound"])

    def test_manifest_unbound_page(self):
        _, _, page = self.make_project("projC", index_dict(board_uuid=""))
        man, _ = build_manifest(page_docs(), 0, source={"kind": "easyeda", "path": str(page)})
        self.assertIs(man.meta["bound"], False)
        self.assertEqual(man.meta["binding_reason"], "schematic_unbound")


if __name__ == "__main__":
    unittest.main()
