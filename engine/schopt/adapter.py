"""嘉立创EDA专业版执行层适配：写计划（write plan）与 CLI 自检。

本模块刻意不猜 API 签名：CLI 与扩展 API 仍在演进，官方要求「以安装版本的
--help / doc 输出为准」。已在本机 JLCEDA Pro 4.1.126 实测的可写路径见
examples/eda/（open --headless → invoke → sch_SourcePrimitive* → waitForPersistReady）。
本模块自身只做三件事：

  1. `check_env()`  找到可执行文件并尝试读取帮助，报告版本与可用命令；
  2. `write_plan()` 把清单翻译成与执行器无关的写操作序列（可被任何脚本消费）；
  3. `emit_js()`    生成一段带 TODO 锚点的编辑器脚本骨架，API 名称待 `doc` 确认后填入。

这样审核/规划部分可以完全离线跑通，写入部分不会因为猜错签名而静默失败。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .easyeda import _nonpart
from .model import Manifest

EXE_CANDIDATES = ("easyeda-pro", "lceda-pro")


class AdapterError(RuntimeError):
    pass


@dataclass
class EnvInfo:
    found: bool
    exe: str | None = None
    version: str | None = None
    commands: list[str] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"found": self.found, "exe": self.exe, "version": self.version,
                "commands": self.commands, "note": self.note}


def check_env(timeout: float = 6.0) -> EnvInfo:
    exe = None
    for name in EXE_CANDIDATES:
        p = shutil.which(name)
        if p:
            exe = p
            break
    if not exe:
        for guess in (r"D:/Program Files/Jia_Li_Chuang/lceda-pro/lceda-pro.exe",
                      r"C:/Program Files/Jia_Li_Chuang/lceda-pro/easyeda-pro.exe"):
            if Path(guess).exists():
                exe = guess
                break
    if not exe:
        return EnvInfo(False, note="未找到 easyeda-pro / lceda-pro；请安装专业版客户端（v4.1.70+）并加入 PATH")
    try:
        out = subprocess.run([exe, "--help"], capture_output=True, text=True,
                             timeout=timeout, encoding="utf-8", errors="replace")
        text = (out.stdout or "") + (out.stderr or "")
    except Exception as exc:  # noqa: BLE001
        kind = "超时（可能启动了 GUI）" if "timeout" in str(exc).lower() else str(exc)
        return EnvInfo(True, exe, note=f"已找到 {exe}，但执行 --help 未返回：{kind}；"
                                      "请确认客户端版本 ≥4.1.70 且命令行组件可用")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    version = next((ln for ln in lines if any(ch.isdigit() for ch in ln) and "." in ln
                    and any(k in ln.lower() for k in ("easyeda", "lceda", "v4", "v5"))), None)
    commands = [ln.split()[0] for ln in lines
                if ln and not ln.startswith("-") and " " in ln and len(ln.split()) == 2]
    note = "" if text else (
        "可执行文件存在但无输出：常见原因是启动时无法写 "
        "Documents\\LCEDA-Pro\\logs（会弹「文件权限不足 EPERM」），"
        "或版本 <4.1.70 未带 CLI；另外 Windows 上 PowerShell 捕获不到它的 stdout，"
        "请用重定向到文件或 bash 管道")
    return EnvInfo(True, exe, version, commands, note)


def write_plan(man: Manifest, project: str = "", page: str = "") -> dict[str, Any]:
    """把清单翻译成写操作序列（与具体 API 无关）。"""
    ops: list[dict[str, Any]] = []
    for c in sorted(man.components, key=lambda c: c.z):
        if _nonpart(c):
            continue
        ops.append({
            "op": "place_component", "ref": c.ref, "part": c.part,
            "x": round(c.x, 3), "y": round(c.y, 3),
            "rotation": round(c.rotation, 3), "mirror": c.mirror,
            "expected_body": c.body.as_box() if c.body else None,
            "pins": [{"number": p.number, "name": p.name,
                      "at": [round(p.at[0], 3), round(p.at[1], 3)]} for p in c.pins],
        })
    for w in man.wires:
        ops.append({"op": "draw_wire", "id": w.id, "net": w.net,
                    "points": [[round(x, 3), round(y, 3)] for x, y in w.points]})
    for l in man.labels:
        ops.append({"op": "place_net_label", "id": l.id, "net": l.net, "text": l.text,
                    "x": round(l.x, 3), "y": round(l.y, 3), "rotation": round(l.rotation, 3),
                    "kind": l.kind})
    return {
        "schema": "schopt/writeplan/1",
        "project": project,
        "page": page or man.meta.get("page_title", ""),
        "unit_mils": man.unit_mils,
        "grid": man.grid,
        "ops": ops,
        "counts": {"components": sum(1 for o in ops if o["op"] == "place_component"),
                   "wires": sum(1 for o in ops if o["op"] == "draw_wire"),
                   "labels": sum(1 for o in ops if o["op"] == "place_net_label")},
    }


def emit_js(plan: dict[str, Any], session: str = "") -> str:
    payload = json.dumps(plan, ensure_ascii=False, separators=(",", ":"))
    return f"""// schopt 生成的编辑器脚本骨架（勿直接用于生产：API 名称必须按本机帮助确认）
//
// 1) 先确认命令与签名（官方要求「以安装版本为准」）：
//      lceda-pro --help
//      lceda-pro doc --help
//      lceda-pro doc <类名> --help
// 2) 把下面的 TODO 换成 doc 里查到的真实方法名，再通过：
//      lceda-pro invoke {session or '<session>'} --script place.js
// 3) 检查返回 JSON 的 ok 字段；失败读 error，不要当成功继续。

const WRITE_PLAN = {payload};

function placeComponent(op) {{
  // TODO: 例如 eda.sch_PrimitiveComponent.create(...)，参数以 doc 输出为准
  throw new Error("TODO: placeComponent 未实现");
}}

function drawWire(op) {{
  // TODO: 例如 eda.sch_PrimitiveWire.create(...)
  throw new Error("TODO: drawWire 未实现");
}}

function placeNetLabel(op) {{
  // TODO: 例如 eda.sch_PrimitiveLabel / 网络端口相关 API
  throw new Error("TODO: placeNetLabel 未实现");
}}

(async () => {{
  const done = [];
  for (const op of WRITE_PLAN.ops) {{
    if (op.op === "place_component") placeComponent(op);
    else if (op.op === "draw_wire") drawWire(op);
    else if (op.op === "place_net_label") placeNetLabel(op);
    done.push(op.op);
  }}
  return {{ ok: true, applied: done.length }};
}})();
"""


def invoke(exe: str, session: str, script_path: str, timeout: float = 120.0) -> dict[str, Any]:
    """按文档化契约调用：`<exe> invoke <session> --script <file>`，返回 JSON 信封。"""
    cmd = [exe, "invoke", session, "--script", str(script_path)]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                             encoding="utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        raise AdapterError(f"invoke 执行失败：{exc}") from exc
    text = (out.stdout or "").strip()
    if not text:
        raise AdapterError("invoke 无输出；请先用 --help 确认子命令与参数（不同版本可能不同）")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AdapterError(f"invoke 返回不是 JSON：{text[:200]}") from exc
    if not data.get("ok"):
        raise AdapterError(f"编辑器返回失败：{data.get('error') or data}")
    return data
