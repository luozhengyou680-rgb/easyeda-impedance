"""MCP 服务器协议测试（离线，零依赖）。

真正起一个子进程，走 stdio 完成 initialize → tools/list → tools/call 的握手，
验证返回结构符合 MCP 约定，而不是只测函数调用。
运行： python tests/test_mcp.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PASS, FAIL = "  PASS", "  FAIL"
failures: list[str] = []
count = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global count
    count += 1
    print(f"{PASS if ok else FAIL}  {name}  {detail}")
    if not ok:
        failures.append(name)


class Client:
    """极简 MCP 客户端：逐行发 JSON-RPC，读一行回包。"""

    def __init__(self) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "imp.mcp_server"],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self.next_id = 1

    def send(self, method: str, params: dict | None = None, notify: bool = False) -> dict | None:
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            msg["id"] = self.next_id
            self.next_id += 1
        self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        if notify:
            return None
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("服务器没有返回任何内容（可能崩溃了）")
        return json.loads(line)

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


def main() -> int:
    c = Client()
    try:
        r = c.send(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        )
        res = (r or {}).get("result", {})
        check(
            "initialize 返回 protocolVersion 与 serverInfo",
            res.get("protocolVersion") and res.get("serverInfo", {}).get("name") == "easyeda-impedance",
            f"protocol={res.get('protocolVersion')} server={res.get('serverInfo', {}).get('name')}",
        )
        check(
            "initialize 声明 tools 能力",
            "tools" in (res.get("capabilities") or {}),
            f"capabilities={list((res.get('capabilities') or {}).keys())}",
        )

        c.send("notifications/initialized", None, notify=True)

        r = c.send("tools/list")
        tools = (r or {}).get("result", {}).get("tools", [])
        names = {t["name"] for t in tools}
        from imp.mcp_server import TOOLS as ALL_TOOLS
        check(
            f"tools/list 工具总数与实际注册一致（{len(ALL_TOOLS)}）",
            len(tools) == len(ALL_TOOLS),
            f"实际 {len(tools)}",
        )
        expected = {
            "impedance_plan",
            "impedance_solve_width",
            "impedance_forward",
            "stackup_list",
            "stackup_show",
            "eda_profile",
        }
        check(
            f"tools/list 返回 {len(tools)} 个工具且名称齐全",
            expected.issubset(names),
            f"缺失: {sorted(expected - names)}" if not expected.issubset(names) else "",
        )
        check(
            "每个工具都有 inputSchema",
            all("inputSchema" in t for t in tools),
            "",
        )

        r = c.send("tools/call", {"name": "stackup_list", "arguments": {}})
        text = r["result"]["content"][0]["text"]
        data = json.loads(text)
        from imp.stackup import ALL_STACKUPS

        check(
            "stackup_list 返回全部叠层（与库内数量一致）",
            len(data) == len(ALL_STACKUPS),
            f"count={len(data)} 首项={data[0]['code'] if data else 'n/a'}",
        )

        r = c.send(
            "tools/call",
            {"name": "impedance_plan", "arguments": {"target_z0": 50, "layer_count": 4}},
        )
        data = json.loads(r["result"]["content"][0]["text"])
        first = data["plans"][0] if data.get("plans") else {}
        check(
            "impedance_plan(50Ω,4层) 返回可行方案",
            data.get("feasible_count", 0) > 0 and abs(first.get("achieved_z0_ohm", 0) - 50) < 1,
            f"首选 {first.get('stackup')} L{first.get('signal_layer')} "
            f"W={first.get('width_mm')}mm -> {first.get('achieved_z0_ohm')}Ω",
        )
        check(
            "返回里带免责声明",
            "免责" in data.get("disclaimer", "") or "TDR" in data.get("disclaimer", ""),
            data.get("disclaimer", "")[:40] + "...",
        )

        r = c.send(
            "tools/call",
            {
                "name": "impedance_forward",
                "arguments": {"structure": "microstrip", "w": 0.37, "h": 0.2104, "t": 0.035, "er": 4.4},
            },
        )
        data = json.loads(r["result"]["content"][0]["text"])
        check(
            "impedance_forward 返回阻抗区间（真实工程锚点 50.19Ω）",
            "z0_band_ohm" in data and abs(data["params"]["z0_band_mid_ohm"] - 50.19) < 1.0,
            f"区间={data.get('z0_band_ohm')} 中点={data['params'].get('z0_band_mid_ohm')}",
        )

        r = c.send("tools/call", {"name": "no_such_tool", "arguments": {}})
        check("未知工具返回 isError", r["result"].get("isError") is True, "")

        r = c.send("bogus/method")
        check(
            "未知方法返回 -32601",
            r.get("error", {}).get("code") == -32601,
            f"error={r.get('error')}",
        )
    finally:
        c.close()

    print("-" * 70)
    if failures:
        print(f"失败 {len(failures)}/{count}: {failures}")
        return 1
    print(f"全部通过 {count}/{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
