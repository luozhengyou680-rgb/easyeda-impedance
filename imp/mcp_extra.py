"""MCP 扩展工具：叠层深查 / 材料 / SI / DFM / 报告。

单独一个模块是为了让 mcp_server.py 保持可读：基础 10 个工具留在主文件，
这里只登记"工程师追问时才会用到的工具"，每个都对应一个确定性计算。
"""

from __future__ import annotations

import json
from typing import Any

from . import toolbox as tb
from .loss import loss_breakdown, sweep_frequency
from .materials import CATEGORY_LABEL, MATERIALS, by_category, get as get_material
from .report import render_report
from .stackup import ALL_STACKUPS, find_stackup

DISCLAIMER = (
    "本工具输出为解析模型估算，不是场求解器结果。"
    "受控阻抗的最终确认请以板厂 TDR 实测为准。"
)


def _text(payload: Any) -> dict:
    return {
        "content": [
            {"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}
        ]
    }


def _err(msg: str) -> dict:
    return {"content": [{"type": "text", "text": msg}], "isError": True}


def _num(args: dict, key: str, default: float | None = None, *, required: bool = False):
    if key not in args or args[key] is None:
        if required:
            raise ValueError(f"缺少参数 {key}")
        return default
    return float(args[key])


# ---------------------------------------------------------------------------
# 工具 schema
# ---------------------------------------------------------------------------

EXTRA_TOOLS: list[dict[str, Any]] = [
    {
        "name": "impedance_sweep",
        "description": "线宽扫描：给定几何与一组线宽，输出每条线宽对应的阻抗（看线宽改多少会漂几欧）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "structure": {"type": "string", "enum": ["microstrip", "stripline", "cpw", "cpwg"]},
                "w_values": {"type": "array", "items": {"type": "number"}, "description": "线宽列表 mm"},
                "h": {"type": "number", "description": "微带/CPWG 介质厚 mm"},
                "b": {"type": "number", "description": "带状线两参考面间距 mm"},
                "g": {"type": "number", "description": "CPW/CPWG 间隙 mm"},
                "t": {"type": "number", "description": "铜厚 mm，默认 0.035"},
                "er": {"type": "number", "description": "介电常数"},
            },
            "required": ["structure", "w_values", "er"],
        },
    },
    {
        "name": "impedance_structure_compare",
        "description": "同一组几何下对比 microstrip / stripline / cpw / cpwg 四种结构的阻抗。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "w": {"type": "number"},
                "er": {"type": "number"},
                "h": {"type": "number", "description": "微带介质厚，默认 0.21"},
                "b": {"type": "number", "description": "带状线间距，默认 0.50"},
                "g": {"type": "number", "description": "CPW 间隙，默认 0.2×w"},
                "t": {"type": "number", "description": "铜厚，默认 0.035"},
            },
            "required": ["w", "er"],
        },
    },
    {
        "name": "stackup_search",
        "description": "按层数 / 成品板厚范围 / 关键字筛选内置叠层库。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "layer_count": {"type": "integer"},
                "thickness_min": {"type": "number"},
                "thickness_max": {"type": "number"},
                "keyword": {"type": "string"},
            },
        },
    },
    {
        "name": "stackup_signal_map",
        "description": "查看某叠层每一层作为信号层时的介质参数、可达阻抗范围、目标阻抗线宽。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "target_z0": {"type": "number", "description": "默认 50"},
                "w_min": {"type": "number", "description": "默认 0.10"},
                "w_max": {"type": "number", "description": "默认 3.00"},
            },
            "required": ["code"],
        },
    },
    {
        "name": "stackup_plan",
        "description": "只看某一套叠层：逐信号层给出目标阻抗的解法与偏差。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "target_z0": {"type": "number"},
                "w_min": {"type": "number"},
                "w_max": {"type": "number"},
                "structure": {"type": "string", "enum": ["any", "microstrip", "stripline"]},
            },
            "required": ["code", "target_z0"],
        },
    },
    {
        "name": "stackup_compare",
        "description": "多套叠层在同一目标阻抗下横向对比：哪套能达成、最优层与线宽。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "codes": {"type": "array", "items": {"type": "string"}},
                "target_z0": {"type": "number"},
                "w_min": {"type": "number"},
                "w_max": {"type": "number"},
            },
            "required": ["codes", "target_z0"],
        },
    },
    {
        "name": "stackup_audit",
        "description": "叠层结构审计：上下对称性、逐层厚度合计 vs 标称板厚、每层铜厚换算 oz。",
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string"}},
            "required": ["code"],
        },
    },
    {
        "name": "material_list",
        "description": "列出板材库（Dk、Df、类别、出处、使用提醒）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": ["fr4", "modified", "hydrocarbon", "ptfe", "bt"]}
            },
        },
    },
    {
        "name": "material_show",
        "description": "查看某种板材的参数与出处。",
        "inputSchema": {
            "type": "object",
            "properties": {"key": {"type": "string", "description": "如 ro4350b"}},
            "required": ["key"],
        },
    },
    {
        "name": "material_advice",
        "description": "按目标频率判断某板材够不够用，并给出替代方案。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "key": {"type": "string"},
                "freq_ghz": {"type": "number"},
            },
            "required": ["key", "freq_ghz"],
        },
    },
    {
        "name": "material_compare",
        "description": "两种板材在同介质厚度/同目标阻抗下的线宽、有效介电常数、损耗与延迟对比。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "key_a": {"type": "string"},
                "key_b": {"type": "string"},
                "structure": {"type": "string", "enum": ["microstrip", "stripline"], "description": "默认 microstrip"},
                "dim": {"type": "number", "description": "h 或 b，默认 0.21"},
                "target_z0": {"type": "number", "description": "默认 50"},
                "t": {"type": "number", "description": "默认 0.035"},
                "freq_ghz": {"type": "number", "description": "默认 1"},
            },
            "required": ["key_a", "key_b"],
        },
    },
    {
        "name": "loss_estimate",
        "description": "传输损耗估算：导体（含粗糙度修正）+ 介质损耗，dB/inch，可附带指定长度总衰减。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "z0": {"type": "number"},
                "w": {"type": "number", "description": "线宽 mm"},
                "eps_eff": {"type": "number"},
                "df": {"type": "number", "description": "介质损耗角正切"},
                "freq_ghz": {"type": "number", "description": "默认 1"},
                "roughness": {"type": "string", "description": "std/vlp/hvlp/smooth"},
                "length_mm": {"type": "number", "description": "给定时附带总衰减 dB"},
                "sweep_freqs": {"type": "array", "items": {"type": "number"}},
            },
            "required": ["z0", "w", "eps_eff", "df"],
        },
    },
    {
        "name": "bandwidth_risetime",
        "description": "上升时间与带宽互换（0.35 法则）：给 tr 求 f_knee，或给 bandwidth 求 tr。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "risetime_ns": {"type": "number"},
                "bandwidth_ghz": {"type": "number"},
            },
        },
    },
    {
        "name": "termination_advice",
        "description": "端接建议：series（串阻）/ parallel（终端并阻）/ thevenin（分压）三选一。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "z0": {"type": "number"},
                "driver_zout": {"type": "number"},
                "topology": {"type": "string", "enum": ["series", "parallel", "thevenin"]},
                "vdd": {"type": "number"},
                "vth": {"type": "number"},
                "zload": {"type": "number"},
            },
            "required": ["z0", "driver_zout"],
        },
    },
    {
        "name": "reflection_vswr",
        "description": "负载失配计算：反射系数、VSWR、回波损耗、失配损耗。",
        "inputSchema": {
            "type": "object",
            "properties": {"z0": {"type": "number"}, "zload": {"type": "number"}},
            "required": ["z0", "zload"],
        },
    },
    {
        "name": "length_matching",
        "description": "等长匹配换算：给定传输线结构，输出延迟 ps/mm 以及若干时间偏斜对应的长度差。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "structure": {"type": "string", "enum": ["microstrip", "stripline"]},
                "w": {"type": "number"},
                "dim": {"type": "number", "description": "微带 h / 带状线 b"},
                "t": {"type": "number"},
                "er": {"type": "number"},
                "skews_ps": {"type": "array", "items": {"type": "number"}},
            },
            "required": ["structure", "w", "dim", "er"],
        },
    },
    {
        "name": "layer_delay_table",
        "description": "某叠层每层在目标阻抗下的宽度、有效介电常数、延迟 ps/mm 与四分之一波长。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "target_z0": {"type": "number"},
                "freq_ghz": {"type": "number"},
            },
            "required": ["code"],
        },
    },
    {
        "name": "current_capacity",
        "description": "载流能力（IPC-2221 经验式）：给电流求最小线宽，或给线宽求最大电流。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "current_a": {"type": "number"},
                "width_mm": {"type": "number"},
                "delta_t_c": {"type": "number", "description": "允许温升，默认 10"},
                "copper_oz": {"type": "number", "description": "铜厚 oz，默认 1"},
                "internal": {"type": "boolean", "description": "是否内层，默认 false"},
            },
        },
    },
    {
        "name": "unit_convert",
        "description": "长度单位换算：mm / cm / m / um / mil / inch。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "value": {"type": "number"},
                "from_unit": {"type": "string"},
                "to_unit": {"type": "string"},
            },
            "required": ["value", "from_unit", "to_unit"],
        },
    },
    {
        "name": "copper_thickness",
        "description": "铜箔重量 oz 与厚度（μm / mm / mil）换算。",
        "inputSchema": {
            "type": "object",
            "properties": {"oz": {"type": "number"}},
            "required": ["oz"],
        },
    },
    {
        "name": "etch_profile",
        "description": "蚀刻梯形截面估算：顶宽→底宽/平均宽度，用于有效线宽与掩膜补偿。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "top_width_mm": {"type": "number"},
                "copper_t_mm": {"type": "number", "description": "默认 0.035"},
                "etch_factor": {"type": "number", "description": "默认 2.5"},
            },
            "required": ["top_width_mm"],
        },
    },
    {
        "name": "aspect_ratio",
        "description": "过孔纵横比（板厚/孔径）与工艺档位判断。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "drill_mm": {"type": "number"},
                "thickness_mm": {"type": "number"},
            },
            "required": ["drill_mm", "thickness_mm"],
        },
    },
    {
        "name": "report_markdown",
        "description": "生成可复核的 Markdown 叠层规划报告（推荐方案、对比表、推导依据、局限说明）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_z0": {"type": "number"},
                "layer_count": {"type": "integer"},
                "structure": {"type": "string", "enum": ["any", "microstrip", "stripline"]},
                "w_min": {"type": "number"},
                "w_max": {"type": "number"},
                "title": {"type": "string"},
                "top_n": {"type": "integer"},
            },
            "required": ["target_z0"],
        },
    },
    {
        "name": "eda_list_projects",
        "description": "列出当前运行的嘉立创EDA 中的工程（需要桥接服务在线）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


# ---------------------------------------------------------------------------
# 分发
# ---------------------------------------------------------------------------


def call_extra(name: str, args: dict) -> dict | None:
    """本模块不认识的工具返回 None，由主文件继续处理。"""
    if name == "impedance_sweep":
        out = tb.impedance_sweep(
            args["structure"], [float(x) for x in args["w_values"]],
            h=_num(args, "h"), b=_num(args, "b"), g=_num(args, "g"),
            t=_num(args, "t", 0.035), er=_num(args, "er", required=True),
        )
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "impedance_structure_compare":
        out = tb.structure_compare(
            _num(args, "w", required=True), _num(args, "er", required=True),
            h=_num(args, "h", 0.21), b=_num(args, "b", 0.50),
            g=_num(args, "g"), t=_num(args, "t", 0.035),
        )
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "stackup_search":
        rows = tb.search_stackups(
            layer_count=args.get("layer_count"),
            thickness_min=_num(args, "thickness_min"),
            thickness_max=_num(args, "thickness_max"),
            keyword=args.get("keyword"),
        )
        return _text({"count": len(rows), "stackups": rows})

    if name == "stackup_signal_map":
        return _text(
            tb.stackup_signal_map(
                args["code"],
                target_z0=_num(args, "target_z0", 50.0),
                w_min=_num(args, "w_min", 0.10),
                w_max=_num(args, "w_max", 3.00),
            )
        )

    if name == "stackup_plan":
        out = tb.stackup_plan(
            args["code"], _num(args, "target_z0", required=True),
            w_min=_num(args, "w_min", 0.10), w_max=_num(args, "w_max", 3.00),
            structure=args.get("structure", "any"),
        )
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "stackup_compare":
        codes = [str(c) for c in args["codes"]]
        out = tb.stackup_compare(
            codes, _num(args, "target_z0", required=True),
            w_min=_num(args, "w_min", 0.10), w_max=_num(args, "w_max", 3.00),
        )
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "stackup_audit":
        return _text(tb.stackup_audit(args["code"]))

    if name == "material_list":
        cat = args.get("category")
        items = by_category(cat) if cat else list(MATERIALS)
        return _text(
            {
                "count": len(items),
                "categories": CATEGORY_LABEL,
                "materials": [m.as_dict() for m in items],
            }
        )

    if name == "material_show":
        return _text({"material": get_material(args["key"]).as_dict()})

    if name == "material_advice":
        return _text(tb.material_advice(args["key"], _num(args, "freq_ghz", required=True)))

    if name == "material_compare":
        out = tb.material_compare(
            args["key_a"], args["key_b"],
            structure=args.get("structure", "microstrip"),
            dim=_num(args, "dim", 0.21), target_z0=_num(args, "target_z0", 50.0),
            t=_num(args, "t", 0.035), freq_ghz=_num(args, "freq_ghz", 1.0),
        )
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "loss_estimate":
        f = _num(args, "freq_ghz", 1.0)
        lb = loss_breakdown(
            _num(args, "z0", required=True), _num(args, "w", required=True),
            _num(args, "eps_eff", required=True), _num(args, "df", required=True),
            f, args.get("roughness", "std"),
        )
        out = lb.as_dict()
        if args.get("length_mm") is not None:
            out["at_length"] = lb.at_length(_num(args, "length_mm", required=True))
        if args.get("sweep_freqs"):
            out["frequency_sweep"] = sweep_frequency(
                _num(args, "z0", required=True), _num(args, "w", required=True),
                _num(args, "eps_eff", required=True), _num(args, "df", required=True),
                tuple(float(x) for x in args["sweep_freqs"]),
                args.get("roughness", "std"),
            )
        out["disclaimer"] = DISCLAIMER
        return _text(out)

    if name == "bandwidth_risetime":
        return _text(
            tb.bandwidth_from_risetime(
                risetime_ns=_num(args, "risetime_ns"),
                bandwidth_ghz=_num(args, "bandwidth_ghz"),
            )
        )

    if name == "termination_advice":
        return _text(
            tb.termination_advice(
                _num(args, "z0", required=True),
                _num(args, "driver_zout", required=True),
                topology=args.get("topology", "series"),
                vdd=_num(args, "vdd"), vth=_num(args, "vth"), zload=_num(args, "zload"),
            )
        )

    if name == "reflection_vswr":
        return _text(
            tb.reflection_vswr(_num(args, "z0", required=True), _num(args, "zload", required=True))
        )

    if name == "length_matching":
        skews = args.get("skews_ps") or [5, 10, 20, 25, 50]
        return _text(
            tb.length_matching(
                args["structure"], _num(args, "w", required=True),
                _num(args, "dim", required=True), _num(args, "t", 0.035),
                _num(args, "er", required=True), tuple(float(x) for x in skews),
            )
        )

    if name == "layer_delay_table":
        return _text(
            tb.layer_delay_table(
                args["code"], target_z0=_num(args, "target_z0", 50.0),
                freq_ghz=_num(args, "freq_ghz", 1.0),
            )
        )

    if name == "current_capacity":
        return _text(
            tb.current_capacity(
                current_a=_num(args, "current_a"), width_mm=_num(args, "width_mm"),
                delta_t_c=_num(args, "delta_t_c", 10.0),
                copper_oz=_num(args, "copper_oz", 1.0),
                internal=bool(args.get("internal", False)),
            )
        )

    if name == "unit_convert":
        return _text(
            tb.unit_convert(
                _num(args, "value", required=True), str(args["from_unit"]), str(args["to_unit"])
            )
        )

    if name == "copper_thickness":
        return _text(tb.copper_thickness(_num(args, "oz", required=True)))

    if name == "etch_profile":
        return _text(
            tb.etch_profile(
                _num(args, "top_width_mm", required=True),
                _num(args, "copper_t_mm", 0.035), _num(args, "etch_factor", 2.5),
            )
        )

    if name == "aspect_ratio":
        return _text(
            tb.aspect_ratio(_num(args, "drill_mm", required=True), _num(args, "thickness_mm", required=True))
        )

    if name == "report_markdown":
        from .plan import plan_single_ended

        target = _num(args, "target_z0", required=True)
        layer_count = args.get("layer_count")
        structure = args.get("structure", "any")
        w_min = _num(args, "w_min", 0.10)
        w_max = _num(args, "w_max", 3.00)
        plans = plan_single_ended(
            target, layer_count=layer_count, structure=structure,
            w_min=w_min, w_max=w_max, top_n=int(args.get("top_n", 5)),
        )
        md = render_report(
            target, plans, w_min, w_max, layer_filter=layer_count,
            structure_filter=structure, title=args.get("title"),
        )
        return {"content": [{"type": "text", "text": md}]}

    if name == "eda_list_projects":
        from .eda import EdaBridge, EdaUnavailable

        try:
            return _text({"projects": EdaBridge().list_projects()})
        except EdaUnavailable as exc:
            return _err(str(exc))

    return None
