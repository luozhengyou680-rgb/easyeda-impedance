"""easyeda-impedance 的 MCP 服务器（stdio，JSON-RPC 2.0）。

为什么要自带一个 MCP
-------------------
赛事要求"多模型实测通过"，而不同客户端（Claude Code / Codex / Cursor / 自研）
接工具的方式不一样。MCP 是目前的公共接口：一次实现，各家 Agent 都能用，
不需要为每个客户端写一套适配。

启动：
    python -m imp.mcp_server

客户端配置（以 Claude Desktop 为例）：
    {
      "mcpServers": {
        "easyeda-impedance": {
          "command": "python",
          "args": ["-m", "imp.mcp_server"],
          "cwd": "<仓库根目录>"
        }
      }
    }

协议要点：stdio 上按行传 JSON-RPC；必须实现 initialize / tools/list / tools/call。
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import __version__
from .cpw import cpw_z0, cpwg_z0
from .eda import EdaBridge, EdaUnavailable
from .models import microstrip_z0_hammerstad, stripline_z0_ipc2141
from .plan import plan_single_ended
from .solve import solve_width_microstrip, solve_width_stripline
from .stackup import ALL_STACKUPS, find_stackup
from .mcp_extra import EXTRA_TOOLS, call_extra

# 原创计算工具箱：300 个确定性计算工具（导入即注册）
from . import calc_conv as _c1  # noqa: F401
from . import calc_rf as _c2    # noqa: F401
from . import calc_power as _c3  # noqa: F401
from . import calc_pcb as _c4   # noqa: F401
from .calclib import call_calc, mcp_tools as _calc_tools

# EDA 实际操作工具 300 个（act_*，通过桥接在编辑器内执行）
from . import ops_pcb as _o1    # noqa: F401
from . import ops_sch as _o2    # noqa: F401
from . import ops_doc as _o3    # noqa: F401
from .opslib import call_op as _call_op, mcp_tools as _op_tools

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "easyeda-impedance", "version": __version__}

DISCLAIMER = (
    "本工具输出为解析模型估算，不是场求解器结果。"
    "受控阻抗的最终确认请以板厂 TDR 实测为准。"
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "impedance_plan",
        "description": (
            "在嘉立创可下单叠层里搜索达成目标单端阻抗的方案，返回推荐叠层、信号层、"
            "线宽与达成阻抗。目标不可达时返回备选方案而不是硬凑一个线宽。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_z0": {"type": "number", "description": "目标单端阻抗 Ω"},
                "layer_count": {"type": "integer", "description": "限定层数，如 4 或 6"},
                "structure": {
                    "type": "string",
                    "enum": ["any", "microstrip", "stripline"],
                    "description": "限定传输线结构",
                },
                "w_min": {"type": "number", "description": "工艺最小线宽 mm，默认 0.10"},
                "w_max": {"type": "number", "description": "工艺最大线宽 mm，默认 3.00"},
                "top_n": {"type": "integer", "description": "返回方案数，默认 5"},
            },
            "required": ["target_z0"],
        },
    },
    {
        "name": "impedance_solve_width",
        "description": "给定目标阻抗与叠层参数，反解线宽。目标超出工艺可达区间时返回可行的备选方案。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_z0": {"type": "number"},
                "structure": {"type": "string", "enum": ["microstrip", "stripline"]},
                "h": {"type": "number", "description": "微带线介质厚度 mm"},
                "b": {"type": "number", "description": "带状线两参考平面间距 mm"},
                "t": {"type": "number", "description": "铜厚 mm，默认 0.035"},
                "er": {"type": "number", "description": "介电常数"},
                "w_min": {"type": "number"},
                "w_max": {"type": "number"},
            },
            "required": ["target_z0", "structure", "er"],
        },
    },
    {
        "name": "impedance_forward",
        "description": "正解：给定几何算阻抗。微带线返回含铜厚/零铜厚两个端点与中点，因为铜厚影响可达 5Ω。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "structure": {"type": "string", "enum": ["microstrip", "stripline", "cpw", "cpwg"]},
                "w": {"type": "number", "description": "线宽 mm"},
                "h": {"type": "number", "description": "介质厚度 mm（微带/CPWG 必填）"},
                "b": {"type": "number", "description": "板层间距 mm（带状线必填）"},
                "g": {"type": "number", "description": "CPW 两侧间隙 mm"},
                "t": {"type": "number", "description": "铜厚 mm"},
                "er": {"type": "number"},
            },
            "required": ["structure", "w", "er"],
        },
    },
    {
        "name": "impedance_field_solve",
        "description": (
            "二维有限差分准静态场解，独立于解析公式。用于交叉验证解析结果。"
            "默认网格离散误差约 5-7%，单次约 8 秒。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "structure": {"type": "string", "enum": ["microstrip", "stripline", "cpw"]},
                "w": {"type": "number"},
                "h": {"type": "number"},
                "b": {"type": "number"},
                "g": {"type": "number"},
                "t": {"type": "number"},
                "er": {"type": "number"},
                "back_ground": {"type": "boolean"},
            },
            "required": ["structure", "w", "er"],
        },
    },
    {
        "name": "impedance_diff_pair",
        "description": (
            "差分对阻抗：用奇模/偶模两次场解得到 Zdiff 与 Zcommon，"
            "不依赖任何经验耦合系数。约 15 秒。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "structure": {"type": "string", "enum": ["microstrip", "stripline"]},
                "w": {"type": "number"},
                "s": {"type": "number", "description": "两线间距 mm"},
                "dim": {"type": "number", "description": "h（微带）或 b（带状线）"},
                "t": {"type": "number"},
                "er": {"type": "number"},
            },
            "required": ["structure", "w", "s", "dim", "er"],
        },
    },
    {
        "name": "impedance_tolerance",
        "description": (
            "阻抗公差预算：由板厂蚀刻公差推算阻抗漂移，或由允许阻抗误差反推可接受的线宽公差。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "structure": {"type": "string", "enum": ["microstrip", "stripline"]},
                "w": {"type": "number"},
                "dim": {"type": "number", "description": "微带用 h，带状线用 b"},
                "t": {"type": "number"},
                "er": {"type": "number"},
                "etch_tol_mm": {"type": "number", "description": "蚀刻公差 mm，默认 0.02"},
                "allowed_z_pct": {"type": "number", "description": "允许阻抗误差 %，默认 10"},
            },
            "required": ["structure", "w", "dim", "er"],
        },
    },
    {
        "name": "si_profile",
        "description": "传播延迟、四分之一波长、趋肤深度（给定阻抗结构的电学画像）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "structure": {"type": "string", "enum": ["microstrip", "stripline"]},
                "w": {"type": "number"},
                "dim": {"type": "number"},
                "t": {"type": "number"},
                "er": {"type": "number"},
                "freq_ghz": {"type": "number", "description": "频率 GHz，默认 1"},
            },
            "required": ["structure", "w", "dim", "er"],
        },
    },
    {
        "name": "stackup_list",
        "description": "列出内置的嘉立创可下单叠层（编号、层数、成品板厚、备注）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "stackup_show",
        "description": "查看某套叠层的逐层结构（材料、厚度、介电常数）。",
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string", "description": "叠层编号，如 JLC04161H-7628"}},
            "required": ["code"],
        },
    },
    {
        "name": "eda_profile",
        "description": (
            "读取正在运行的嘉立创EDA 工程画像：工程名、铜层数、层拓扑，"
            "并明确报告工程内是否存在物理叠层（多数工程没有）。"
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
]

# 扩展工具（叠层深查 / 材料 / SI / DFM / 报告），见 mcp_extra.py
TOOLS.extend(EXTRA_TOOLS)
# 原创计算工具 300 个，见 imp/calc_*.py
TOOLS.extend(_calc_tools())
# 原创 EDA 实际操作 300 个（act_*），见 imp/ops_*.py
TOOLS.extend(_op_tools())


def _text(payload: Any) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}


def _call_tool(name: str, args: dict) -> dict:
    if name == "impedance_plan":
        plans = plan_single_ended(
            float(args["target_z0"]),
            layer_count=args.get("layer_count"),
            structure=args.get("structure", "any"),
            w_min=float(args.get("w_min", 0.10)),
            w_max=float(args.get("w_max", 3.00)),
            top_n=int(args.get("top_n", 5)),
        )
        return _text(
            {
                "plans": [p.as_dict() for p in plans],
                "feasible_count": sum(1 for p in plans if p.feasible),
                "disclaimer": DISCLAIMER,
            }
        )

    if name == "impedance_solve_width":
        structure = args["structure"]
        t = float(args.get("t", 0.035))
        er = float(args["er"])
        if structure == "microstrip":
            res = solve_width_microstrip(
                float(args["target_z0"]), h=float(args["h"]), t=t, er=er,
                w_min=float(args.get("w_min", 0.10)), w_max=float(args.get("w_max", 3.00)),
            )
        else:
            res = solve_width_stripline(
                float(args["target_z0"]), b=float(args["b"]), t=t, er=er,
                w_min=float(args.get("w_min", 0.10)), w_max=float(args.get("w_max", 3.00)),
            )
        out = res.as_dict()
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "impedance_forward":
        structure = args["structure"]
        w = float(args["w"])
        er = float(args["er"])
        t = float(args.get("t", 0.035))
        if structure == "microstrip":
            res = microstrip_z0_hammerstad(w, float(args["h"]), er, t).as_dict()
        elif structure == "stripline":
            res = stripline_z0_ipc2141(w, float(args["b"]), t, er).as_dict()
        elif structure == "cpw":
            res = cpw_z0(w, float(args["g"]), er).as_dict()
        else:
            res = cpwg_z0(w, float(args["g"]), float(args["h"]), er).as_dict()
        res["disclaimer"] = DISCLAIMER
        return _text(res)

    if name == "impedance_field_solve":
        from .field import cpw_field, microstrip_field, stripline_field

        st = args["structure"]
        w, er = float(args["w"]), float(args["er"])
        t = float(args.get("t", 0.035))
        if st == "microstrip":
            out = microstrip_field(w, float(args["h"]), t, er).as_dict()
        elif st == "stripline":
            out = stripline_field(w, float(args["b"]), t, er).as_dict()
        else:
            out = cpw_field(
                w, float(args["g"]), float(args["h"]), er,
                back_ground=bool(args.get("back_ground", True)),
            ).as_dict()
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "impedance_diff_pair":
        from .field import diff_pair_field

        out = diff_pair_field(
            args["structure"], float(args["w"]), float(args["s"]),
            float(args["dim"]), float(args.get("t", 0.035)), float(args["er"]),
        ).as_dict()
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "impedance_tolerance":
        from .quant import tolerance_budget

        out = tolerance_budget(
            args["structure"], float(args["w"]), float(args["dim"]),
            float(args.get("t", 0.035)), float(args["er"]),
            etch_tol_mm=float(args.get("etch_tol_mm", 0.02)),
            allowed_z_pct=float(args.get("allowed_z_pct", 10.0)),
        ).as_dict()
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "si_profile":
        from .quant import electrical_profile

        out = electrical_profile(
            args["structure"], float(args["w"]), float(args["dim"]),
            float(args.get("t", 0.035)), float(args["er"]),
            float(args.get("freq_ghz", 1.0)),
        ).as_dict()
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "stackup_list":
        return _text(
            [
                {
                    "code": s.code,
                    "layers": s.layer_count,
                    "finished_thickness_mm": s.finished_thickness_mm,
                    "note": s.note,
                }
                for s in ALL_STACKUPS
            ]
        )

    if name == "stackup_show":
        su = find_stackup(args["code"])
        if su is None:
            return {
                "content": [{"type": "text", "text": f"未找到叠层 {args['code']}"}],
                "isError": True,
            }
        return _text({"code": su.code, "stack": su.describe(), "source": su.source})

    if name == "eda_profile":
        try:
            bridge = EdaBridge()
            return _text(bridge.profile().as_dict())
        except EdaUnavailable as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}

    extra = call_extra(name, args)
    if extra is not None:
        return extra

    calc = call_calc(name, args)
    if calc is not None:
        return calc

    action = _call_op(name, args)
    if action is not None:
        return action

    return {"content": [{"type": "text", "text": f"未知工具: {name}"}], "isError": True}


def handle(msg: dict) -> dict | None:
    method = msg.get("method")
    msg_id = msg.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method in ("notifications/initialized", "initialized"):
        return None

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        params = msg.get("params") or {}
        try:
            result = _call_tool(params.get("name", ""), params.get("arguments") or {})
        except Exception as exc:  # noqa: BLE001 - 工具内部错误要回给客户端，不是让进程崩掉
            result = {"content": [{"type": "text", "text": f"调用失败: {exc}"}], "isError": True}
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    if msg_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
