#!/usr/bin/env python
"""看门狗：读插件状态，判断还有没有未达标的页。

用途：给「AI 自己停下来」兜底。外部调度器（Windows 任务计划 / DSH 定时任务）定期跑它：
  - 退出码 0：全部页 hard=0 且分数 ≥ 阈值（同时存在 gate.done 标记）→ 可以停止调度；
  - 退出码 1：仍有未达标页 → 把 stdout 里的提示词投给会话，让它继续。

只读，不改任何状态。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

HOME = Path(os.environ.get("DSH_HOME") or (Path.home() / ".dsh"))
WORK = HOME / "jlc-schematic-drawer"
STATE = WORK / "state.json"
DONE = WORK / "gate.done"
LOCK = WORK / "gate.lock"


def main() -> int:
    match = ""
    if "--match" in sys.argv:
        try:
            match = sys.argv[sys.argv.index("--match") + 1]
        except IndexError:
            match = ""
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"读不到状态文件：{STATE}（{exc}）")
        return 2

    threshold = int(state.get("threshold", 95))
    history = state.get("history") or []
    # 当前判据指纹：与插件同算法——优先读 lock 文件里记录的 hash
    gate_hash = ""
    try:
        gate_hash = LOCK.read_text(encoding="utf-8").strip().split()[0]
    except Exception:  # noqa: BLE001
        gate_hash = str(state.get("judgeHash") or "")
    claims = state.get("claims") or {}
    latest: dict[str, dict] = {}
    for h in history:
        path = h.get("path") or ""
        if match and match.lower() not in path.lower():
            continue
        if path and (path not in latest or h.get("at", "") > latest[path].get("at", "")):
            latest[path] = h

    rows = []
    for path, h in latest.items():
        ok = (h.get("hard") or 0) == 0 and (h.get("score") or 0) >= threshold
        rows.append({
            "file": h.get("file") or path,
            "path": path,
            "score": h.get("score"),
            "hard": h.get("hard"),
            "at": h.get("at"),
            "passed": ok,
        })
    rows.sort(key=lambda r: (r["passed"], r["file"]))
    remaining = [r for r in rows if not r["passed"]]
    done_marker = DONE.exists()
    lock = None
    try:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        lock = None

    scope = f"（过滤：{match}）" if match else ""
    print(f"判据：阈值 {threshold} · 锁定 {'有' if lock else '无'} · 完成标记 {'有' if done_marker else '无'}{scope}")
    print(f"进度：{len(rows) - len(remaining)}/{len(rows)} 页达标")
    for r in rows:
        flag = "PASS" if r["passed"] else "FAIL"
        print(f"  [{flag}] {r['score']:.1f} 硬{r['hard']}  {r['file']}")

    if not remaining and done_marker:
        print("全部达标，可以停止调度。")
        return 0

    print("\n--- 给会话的提示词（原样投递） ---")
    print("继续修 RevE 原理图，未达标前不得结束回合。")
    print(f"阈值 {threshold}，硬违规必须为 0；当前未达标 {len(remaining)} 页：")
    for r in remaining[:20]:
        print(f"- {r['file']}（{r['score']:.1f}）")
    print("不得修改引擎、规则、阈值或 NC 配置；改完每页必须重新 verify。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
