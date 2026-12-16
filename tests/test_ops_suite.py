"""EDA 实际操作工具（act_*）测试：300 个操作 + 方法名对真实 API 快照校验 + 模拟桥接端到端。

不依赖真实 EDA 在运行时：
- 生成阶段校验：每个 op 都能用默认参数拼出 JS、引用到的方法名全部出现在
  docs/eda_api_method_names.txt（从 easyeda-api references 抽取的真实方法快照）。
- 执行阶段校验：起一个本地 HTTP 假桥接，验证 call_op 走 /execute 并正确包装返回。
"""

from __future__ import annotations

import json
import re
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import imp.ops_doc  # noqa: F401
import imp.ops_pcb  # noqa: F401
import imp.ops_sch  # noqa: F401
from imp.eda import EdaBridge
from imp.mcp_server import TOOLS, handle
from imp.opslib import OPS, call_op, mcp_tools, resolve_args

PASS, FAIL = "  PASS", "  FAIL"
failures: list[str] = []
count = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global count
    count += 1
    print(f"{PASS if ok else FAIL}  {name}  {detail}")
    if not ok:
        failures.append(name)


SNAPSHOT = ROOT / "docs" / "eda_api_method_names.txt"


def main() -> int:
    print("=" * 90)
    print("J1 / 计数与 schema")
    print("=" * 90)
    check("操作工具恰好 300 个", len(OPS) == 300, f"{len(OPS)}")
    check("MCP 工具总数 634（34 工具组 + 300 计算器 + 300 操作）", len(TOOLS) == 634, f"{len(TOOLS)}")
    names = [t["name"] for t in TOOLS]
    check("全部名称唯一", len(names) == len(set(names)))
    check("操作工具前缀都是 act_", all(n.startswith("act_") for n in OPS))
    check("每个操作都有描述和 object schema",
          all(o.desc and o.schema["type"] == "object" for o in OPS.values()))
    check("mcp_tools 数量一致", len(mcp_tools()) == 300)
    # 分类齐全
    cats = {n.split("_")[1] for n in OPS}
    check("覆盖 pcb/sch/doc/proj/editor/lib/sys/flow 八类",
          {"pcb", "sch", "doc", "proj", "editor", "lib", "sys", "flow"} <= cats, str(sorted(cats)))

    print("=" * 90)
    print("J2 / 300 个操作全部能生成 JS，且引用的方法名真实存在")
    print("=" * 90)
    known = set(SNAPSHOT.read_text(encoding="utf-8").split())
    check("方法快照已提交且非空", len(known) > 500, f"{len(known)} 个真实方法")
    build_fail, unknown, no_eda = [], {}, []
    for name, o in OPS.items():
        try:
            js = o.fn(resolve_args(o.schema, {}))
        except Exception as exc:  # noqa: BLE001
            build_fail.append((name, f"{type(exc).__name__}: {exc}"))
            continue
        if "eda." not in js:
            no_eda.append(name)
        for c in re.findall(r"eda\.\w+\.(\w+)\(", js):
            if c not in known:
                unknown.setdefault(c, []).append(name)
        for m in re.findall(r"\.(getState_\w+|setState_\w+|toAsync|done)\(", js):
            if m not in known:
                unknown.setdefault(m, []).append(name)
    check("300/300 用默认参数都能生成 JS", not build_fail, str(build_fail[:2]))
    check("300 个 JS 都通过 eda.* 调用", not no_eda, str(no_eda[:3]))
    check("所有 eda 方法/getState/setState 名都在真实 API 快照里",
          not unknown, str({k: v[:1] for k, v in list(unknown.items())[:4]}))

    print("=" * 90)
    print("J3 / 关键操作 JS 语义抽查")
    print("=" * 90)
    a = resolve_args(OPS["act_pcb_add_line"].schema, {"net": "GND", "layer": "TOP", "x1": 0, "y1": 0, "x2": 100, "y2": 0, "width": 8})
    js = OPS["act_pcb_add_line"].fn(a)
    check("add_line 用 EPCB_LayerId.TOP 且参数正确注入",
          "EPCB_LayerId.TOP" in js and "eda.pcb_PrimitiveLine.create(" in js and '"GND"' in js and ", 8," in js, js[:90])
    try:
        OPS["act_pcb_add_line"].fn(dict(a, layer="WEIRD"))
        bad_layer_rejected = False
    except ValueError:
        bad_layer_rejected = True
    check("未知图层名被拒绝（不猜枚举）", bad_layer_rejected)
    js = OPS["act_pcb_via_set_hole_diameter"].fn(resolve_args(OPS["act_pcb_via_set_hole_diameter"].schema, {"id": "V1", "value": 14.0}))
    check("via 修改走 pcb_PrimitiveVia.modify(id,{holeDiameter:14})",
          'pcb_PrimitiveVia.modify(id, { holeDiameter: 14.0 })' in js, js)
    js = OPS["act_sch_component_set_designator"].fn(resolve_args(OPS["act_sch_component_set_designator"].schema, {"id": "C1", "value": "R7"}))
    check("原理图器件异步改属性用 toAsync + setState_Designator + done",
          "toAsync()" in js and "setState_Designator(" in js and "done()" in js, js[-120:])
    for nm in ("act_flow_align_selected_left", "act_flow_align_selected_center_x", "act_flow_place_grid",
               "act_flow_move_component", "act_pcb_drc_create_diff_pair", "act_sch_add_wire"):
        js = OPS[nm].fn(resolve_args(OPS[nm].schema, {}))
        check(f"{nm} 生成非空 JS", isinstance(js, str) and len(js) > 40 and "return" in js, f"{len(js)} chars")

    print("=" * 90)
    print("J4 / 模拟桥接端到端（call_op → HTTP /execute → 包装结果）")
    print("=" * 90)
    captured: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            captured.append(body.get("code", ""))
            out = json.dumps({"success": True, "result": {"echo": True, "len": len(body.get("code", ""))}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_GET(self):  # noqa: N802
            out = json.dumps({"service": "easyeda-bridge", "edaConnected": True}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    res = call_op("act_pcb_add_via", {"net": "GND", "x": 10, "y": 20, "hole": 12, "dia": 24}, bridge=EdaBridge(port=port))
    payload = json.loads(res["content"][0]["text"])
    check("call_op 返回 ok:true", payload.get("ok") is True and payload.get("action") == "act_pcb_add_via")
    check("桥接收到真实 JS 并含 create 调用",
          len(captured) == 1 and "eda.pcb_PrimitiveVia.create(" in captured[0], captured[0][:80] if captured else "")
    res2 = call_op("act_pcb_drc_check", {"strict": True, "ui": False}, bridge=EdaBridge(port=port))
    p2 = json.loads(res2["content"][0]["text"])
    check("drc_check 映射严格布尔 true/false",
          p2.get("ok") and "pcb_Drc.check(true, false)" in (captured[-1] if len(captured) > 1 else ""),
          captured[-1][:90] if captured else "")
    httpd.shutdown()

    # 未监听端口 → isError + 中文提示
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    dead_port = s.getsockname()[1]
    s.close()
    res3 = call_op("act_pcb_save", {}, bridge=EdaBridge(port=dead_port, timeout=1.0))
    check("桥不可用时 isError", bool(res3.get("isError")) and "无法执行" in res3["content"][0]["text"],
          res3["content"][0]["text"][:60])
    check("未知 act_ 名称返回 None", call_op("act_not_exist", {}) is None)

    print()
    print("-" * 90)
    if failures:
        print(f"失败 {len(failures)}/{count}: {failures}")
        return 1
    print(f"全部通过 {count}/{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
