#!/usr/bin/env python
"""把一个多页原理图目录切成多 Agent 任务清单（C：强制分片的配套工具）。

用法：
    python tools/teamplan.py <页目录> --workers 4 [--out teamplan.json]

输出：
  - 每页一条任务（绝对路径 + 目标 + verify 命令 + 禁止项）
  - Markdown 表格，可直接贴进 AgentTeams 的任务描述
只读，不改任何文件。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

TEMPLATE = (
    "目标：{page} 修到 jlc_schematic_verify 返回 hard=0、score>=94、subjects 全过、gate.ok=true。\n"
    "页路径：{path}\n"
    "验收命令：jlc_schematic_verify(\"{path}\")\n"
    "约束：不得改阈值/规则/权重/NC/引擎；写 EDA 前 mkdir {lock}，落图后 rmdir；"
    "每改一处立即复验，只认本次报告；本页通过才交回汇总口。"
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default="")
    ap.add_argument("--lock", default="")
    ap.add_argument("--verify", default="jlc_schematic_verify")
    args = ap.parse_args()

    root = Path(args.dir)
    pages = sorted(p for p in root.glob("*.esch2"))
    if not pages:
        print(f"目录里没有 .esch2：{root}")
        return 2

    lock = args.lock or str(root.parent / ".sch.lock")
    chunks = [[] for _ in range(max(1, args.workers))]
    for i, p in enumerate(pages):
        chunks[i % len(chunks)].append(p)

    tasks = []
    for w, chunk in enumerate(chunks, 1):
        for p in chunk:
            tasks.append({
                "worker": f"worker-{w}",
                "page": p.stem,
                "path": str(p.resolve()),
                "prompt": TEMPLATE.format(page=p.stem, path=p.resolve(), lock=lock),
            })

    print(f"页数 {len(pages)} → {len(chunks)} 个 worker")
    for w, chunk in enumerate(chunks, 1):
        print(f"  worker-{w}: " + ", ".join(p.stem for p in chunk))
    print()
    print("| worker | 页 |")
    print("| --- | --- |")
    for w, chunk in enumerate(chunks, 1):
        print(f"| worker-{w} | " + ", ".join(p.stem for p in chunk) + " |")

    if args.out:
        Path(args.out).write_text(json.dumps(tasks, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n任务 JSON 已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
