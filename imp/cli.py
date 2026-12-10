"""命令行入口。

用法：
    python -m imp microstrip --w 0.3 --h 0.2 --t 0.035 --er 4.3
    python -m imp stripline  --w 0.2 --b 0.5 --t 0.035 --er 4.3
    python -m imp cpw  --w 0.35 --g 0.15 --er 4.3
    python -m imp cpwg --w 0.35 --g 0.15 --h 0.2 --er 4.3
    python -m imp solve --type microstrip --target 50 --h 0.2 --t 0.035 --er 4.3
    python -m imp stackup list
    python -m imp stackup show JLC04161H-7628
    python -m imp plan --target 50 --layers 4
    python -m imp plan --target 50 --report out/plan_50ohm.md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .cpw import cpw_z0, cpwg_z0
from .models import microstrip_z0_hammerstad, microstrip_z0_ipc2141, stripline_z0_ipc2141
from .plan import plan_single_ended, summarize
from .report import render_report
from .solve import solve_width_microstrip, solve_width_stripline
from .stackup import ALL_STACKUPS, find_stackup


def _print_json(payload) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# 正解
# ---------------------------------------------------------------------------


def _cmd_microstrip(args) -> int:
    hj = microstrip_z0_hammerstad(args.w, args.h, args.er, args.t)
    ipc = microstrip_z0_ipc2141(args.w, args.h, args.t, args.er)
    _print_json(
        {
            "input": {"w_mm": args.w, "h_mm": args.h, "t_mm": args.t, "er": args.er},
            "primary": hj.as_dict(),
            "cross_check": ipc.as_dict(),
            "model_delta_pct": round((ipc.z0 - hj.z0) / hj.z0 * 100.0, 2),
            "note": "主模型为 Hammerstad-Jensen（含铜厚修正）；IPC-2141A 仅作交叉对照。"
            "两者偏差 >5% 是 IPC 简化式在 W/H 偏离 1 时的已知现象。",
        }
    )
    return 0


def _cmd_stripline(args) -> int:
    res = stripline_z0_ipc2141(args.w, args.b, args.t, args.er)
    _print_json(
        {
            "input": {"w_mm": args.w, "b_mm": args.b, "t_mm": args.t, "er": args.er},
            "primary": res.as_dict(),
        }
    )
    return 0


def _cmd_cpw(args) -> int:
    res = cpw_z0(args.w, args.g, args.er)
    _print_json({"input": {"w_mm": args.w, "g_mm": args.g, "er": args.er}, "primary": res.as_dict()})
    return 0


def _cmd_cpwg(args) -> int:
    res = cpwg_z0(args.w, args.g, args.h, args.er)
    _print_json(
        {
            "input": {"w_mm": args.w, "g_mm": args.g, "h_mm": args.h, "er": args.er},
            "primary": res.as_dict(),
        }
    )
    return 0


# ---------------------------------------------------------------------------
# 反解
# ---------------------------------------------------------------------------


def _cmd_solve(args) -> int:
    if args.type == "microstrip":
        res = solve_width_microstrip(
            args.target, h=args.h, t=args.t, er=args.er,
            w_min=args.w_min, w_max=args.w_max, model=args.model,
        )
    else:
        res = solve_width_stripline(
            args.target, b=args.b, t=args.t, er=args.er,
            w_min=args.w_min, w_max=args.w_max,
        )
    _print_json(res.as_dict())
    return 0 if res.feasible else 2


# ---------------------------------------------------------------------------
# 场解器
# ---------------------------------------------------------------------------


def _cmd_field(args) -> int:
    from .field import cpw_field, diff_pair_field, microstrip_field, stripline_field

    if args.type == "microstrip":
        res = microstrip_field(args.w, args.h, args.t, args.er)
        payload = {"structure": "microstrip", "result": res.as_dict()}
    elif args.type == "stripline":
        res = stripline_field(args.w, args.b, args.t, args.er)
        payload = {"structure": "stripline", "result": res.as_dict()}
    elif args.type == "cpw":
        res = cpw_field(args.w, args.g, args.h, args.er, back_ground=not args.no_back_ground)
        payload = {"structure": "cpwg" if not args.no_back_ground else "cpw", "result": res.as_dict()}
    else:
        res = diff_pair_field(args.type.split("_diff")[0], args.w, args.s, args.dim, args.t, args.er)
        payload = {"structure": args.type, "result": res.as_dict()}

    payload["disclaimer"] = (
        "二维准静态有限差分解，默认网格下离散误差约 5-7%；"
        "与解析模型互相独立，可用于交叉验证，不替代场求解器商用工具。"
    )
    _print_json(payload)
    return 0


# ---------------------------------------------------------------------------
# 工程量化
# ---------------------------------------------------------------------------


def _cmd_tolerance(args) -> int:
    from .quant import tolerance_budget

    b = tolerance_budget(
        args.structure, args.w, args.dim, args.t, args.er,
        etch_tol_mm=args.etch, allowed_z_pct=args.z_tol, model=args.model,
    )
    _print_json(b.as_dict())
    return 0


def _cmd_si(args) -> int:
    from .quant import electrical_profile

    e = electrical_profile(args.structure, args.w, args.dim, args.t, args.er, args.freq)
    _print_json(e.as_dict())
    return 0


# ---------------------------------------------------------------------------
# 材料与损耗
# ---------------------------------------------------------------------------


def _cmd_materials(args) -> int:
    from .materials import CATEGORY_LABEL, MATERIALS, advise, by_category, get

    if args.show:
        m = get(args.show)
        payload = {"material": m.as_dict()}
        if args.freq:
            payload["advice"] = advise(args.show, args.freq).as_dict()
        _print_json(payload)
        return 0

    items = by_category(args.category) if args.category else list(MATERIALS)
    _print_json(
        {
            "count": len(items),
            "categories": CATEGORY_LABEL,
            "materials": [m.as_dict() for m in items],
        }
    )
    return 0


def _cmd_loss(args) -> int:
    from .loss import loss_breakdown

    b = loss_breakdown(
        args.z0, args.w, args.eeff, args.df, args.freq, args.roughness
    )
    payload = b.as_dict()
    if args.length:
        payload["at_length"] = b.at_length(args.length)
    _print_json(payload)
    return 0


# ---------------------------------------------------------------------------
# 叠层库
# ---------------------------------------------------------------------------


def _cmd_stackup(args) -> int:
    if args.action == "list":
        rows = [
            {
                "code": s.code,
                "layers": s.layer_count,
                "finished_thickness_mm": s.finished_thickness_mm,
                "computed_total_mm": round(s.total_thickness_mm, 3),
                "note": s.note,
            }
            for s in ALL_STACKUPS
        ]
        _print_json({"count": len(rows), "stackups": rows})
        return 0

    su = find_stackup(args.code)
    if su is None:
        print(f"未找到叠层 {args.code}。可用: {[s.code for s in ALL_STACKUPS]}", file=sys.stderr)
        return 1
    _print_json(
        {
            "code": su.code,
            "layers": su.layer_count,
            "finished_thickness_mm": su.finished_thickness_mm,
            "computed_total_mm": round(su.total_thickness_mm, 3),
            "source": su.source,
            "note": su.note,
            "stack": su.describe(),
        }
    )
    return 0


# ---------------------------------------------------------------------------
# 规划
# ---------------------------------------------------------------------------


def _cmd_plan(args) -> int:
    plans = plan_single_ended(
        args.target,
        layer_count=args.layers,
        structure=args.structure,
        w_min=args.w_min,
        w_max=args.w_max,
        top_n=args.top,
    )
    report = render_report(
        args.target, plans, args.w_min, args.w_max, args.layers, args.structure
    )
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report, encoding="utf-8")
        print(f"报告已写入 {out}")
    if args.json:
        _print_json({"summary": summarize(plans), "plans": [p.as_dict() for p in plans]})
    else:
        print(report)
    return 0 if any(p.feasible for p in plans) else 2


# ---------------------------------------------------------------------------
# EDA 联动
# ---------------------------------------------------------------------------


def _cmd_eda(args) -> int:
    from .eda import EdaBridge, EdaCallError, EdaUnavailable

    try:
        bridge = EdaBridge()
    except EdaUnavailable as exc:
        print(str(exc), file=sys.stderr)
        return 3

    try:
        if args.action == "health":
            _print_json(bridge.health())
            return 0

        if args.action == "projects":
            rows = bridge.list_projects()
            _print_json({"count": len(rows), "projects": rows})
            return 0

        if args.action == "profile":
            prof = bridge.profile()
            _print_json(prof.as_dict())
            return 0

        if args.action == "rules":
            from .eda_write import snapshot_net_rules

            path, rules = snapshot_net_rules(bridge, args.out or "out")
            _print_json(
                {
                    "snapshot": str(path),
                    "rule_count": len(rules),
                    "sample": rules[:3],
                }
            )
            return 0

        if args.action == "verify-write":
            from .eda_write import verify_write_channel

            chk = verify_write_channel(bridge, args.out or "out")
            _print_json(chk.as_dict())
            return 0 if chk.roundtrip_identical else 2

        # plan：用工程真实层数去匹配叠层库，而不是让用户手填
        prof = bridge.profile()
        if prof.copper_layer_count <= 0:
            print("当前工程读不到铜层，请先打开一个 PCB 文档。", file=sys.stderr)
            return 2
        plans = plan_single_ended(
            args.target,
            layer_count=prof.copper_layer_count,
            structure=args.structure,
            w_min=args.w_min,
            w_max=args.w_max,
            top_n=args.top,
        )
        report = render_report(
            args.target,
            plans,
            args.w_min,
            args.w_max,
            prof.copper_layer_count,
            args.structure,
            title=f"{prof.project_name or '未命名工程'} · {args.target:.0f}Ω 叠层规划",
        )
        header = [
            f"> 工程：**{prof.project_name or '未命名'}**",
            f"> 读到铜层：**{prof.copper_layer_count}** 层"
            f"（{', '.join(l['name'] for l in prof.copper_layers)}）",
            f"> 工程内物理叠层：**{'有' if prof.has_physical_stackup else '无'}**"
            + ("" if prof.has_physical_stackup else "（介质厚度/Er/铜厚不可得，改用内置叠层库）"),
            "",
        ]
        body = "\n".join(header) + "\n" + report
        if args.report:
            out = Path(args.report)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(body, encoding="utf-8")
            print(f"报告已写入 {out}")
        if args.json:
            _print_json(
                {
                    "project": prof.as_dict(),
                    "summary": summarize(plans),
                    "plans": [p.as_dict() for p in plans],
                }
            )
        else:
            print(body)
        return 0 if any(p.feasible for p in plans) else 2

    except EdaUnavailable as exc:
        print(str(exc), file=sys.stderr)
        return 3
    except EdaCallError as exc:
        print(f"EDA 内执行失败: {exc}", file=sys.stderr)
        return 1


# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="imp", description="叠层与受控阻抗计算（mm / Ω）")
    p.add_argument("--version", action="version", version=f"easyeda-impedance {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("microstrip", help="微带线正解：给几何，算阻抗")
    m.add_argument("--w", type=float, required=True, help="线宽 mm")
    m.add_argument("--h", type=float, required=True, help="介质厚度 mm")
    m.add_argument("--t", type=float, default=0.035, help="铜厚 mm，默认 1oz=0.035")
    m.add_argument("--er", type=float, required=True, help="介电常数")
    m.set_defaults(func=_cmd_microstrip)

    s = sub.add_parser("stripline", help="带状线正解")
    s.add_argument("--w", type=float, required=True, help="线宽 mm")
    s.add_argument("--b", type=float, required=True, help="两参考平面间距 mm")
    s.add_argument("--t", type=float, default=0.035, help="铜厚 mm")
    s.add_argument("--er", type=float, required=True, help="介电常数")
    s.set_defaults(func=_cmd_stripline)

    c = sub.add_parser("cpw", help="纯 CPW 正解（背面无地）")
    c.add_argument("--w", type=float, required=True)
    c.add_argument("--g", type=float, required=True, help="两侧间隙 mm")
    c.add_argument("--er", type=float, required=True)
    c.set_defaults(func=_cmd_cpw)

    cg = sub.add_parser("cpwg", help="CPWG 正解（带背面地）")
    cg.add_argument("--w", type=float, required=True)
    cg.add_argument("--g", type=float, required=True)
    cg.add_argument("--h", type=float, required=True)
    cg.add_argument("--er", type=float, required=True)
    cg.set_defaults(func=_cmd_cpwg)

    v = sub.add_parser("solve", help="反解：给目标阻抗，算线宽")
    v.add_argument("--type", choices=["microstrip", "stripline"], required=True)
    v.add_argument("--target", type=float, required=True, help="目标阻抗 Ω")
    v.add_argument("--h", type=float, help="微带线介质厚度 mm")
    v.add_argument("--b", type=float, help="带状线板层间距 mm")
    v.add_argument("--t", type=float, default=0.035, help="铜厚 mm")
    v.add_argument("--er", type=float, required=True)
    v.add_argument("--w-min", type=float, default=0.10, help="工艺最小线宽 mm")
    v.add_argument("--w-max", type=float, default=3.00, help="工艺最大线宽 mm")
    v.add_argument(
        "--model", choices=["hammerstad", "ipc2141"], default="hammerstad",
        help="微带线所用的正解模型",
    )
    v.set_defaults(func=_cmd_solve)

    fd = sub.add_parser("field", help="二维有限差分场解（独立于解析公式的交叉验证）")
    fd.add_argument(
        "--type",
        required=True,
        choices=["microstrip", "stripline", "cpw", "microstrip_diff", "stripline_diff"],
    )
    fd.add_argument("--w", type=float, required=True, help="线宽 mm")
    fd.add_argument("--h", type=float, help="介质厚度 mm")
    fd.add_argument("--b", type=float, help="板层间距 mm（带状线）")
    fd.add_argument("--g", type=float, help="CPW 间隙 mm")
    fd.add_argument("--s", type=float, default=0.2, help="差分间距 mm")
    fd.add_argument("--dim", type=float, help="差分用 h 或 b")
    fd.add_argument("--t", type=float, default=0.035, help="铜厚 mm")
    fd.add_argument("--er", type=float, required=True)
    fd.add_argument("--no-back-ground", action="store_true", help="CPW 不带背面地")
    fd.set_defaults(func=_cmd_field)

    tol = sub.add_parser("tolerance", help="阻抗公差预算：蚀刻公差 <-> 阻抗公差")
    tol.add_argument("--structure", choices=["microstrip", "stripline"], required=True)
    tol.add_argument("--w", type=float, required=True, help="线宽 mm")
    tol.add_argument("--dim", type=float, required=True, help="微带用 h，带状线用 b（mm）")
    tol.add_argument("--t", type=float, default=0.035)
    tol.add_argument("--er", type=float, required=True)
    tol.add_argument("--etch", type=float, default=0.02, help="板厂蚀刻公差 mm，默认 0.02")
    tol.add_argument("--z-tol", type=float, default=10.0, help="允许阻抗误差 %%，默认 10")
    tol.add_argument("--model", choices=["hammerstad", "ipc2141"], default="hammerstad")
    tol.set_defaults(func=_cmd_tolerance)

    si = sub.add_parser("si", help="传播延迟 / 四分之一波长 / 趋肤深度")
    si.add_argument("--structure", choices=["microstrip", "stripline"], required=True)
    si.add_argument("--w", type=float, required=True)
    si.add_argument("--dim", type=float, required=True)
    si.add_argument("--t", type=float, default=0.035)
    si.add_argument("--er", type=float, required=True)
    si.add_argument("--freq", type=float, default=1.0, help="频率 GHz，默认 1")
    si.set_defaults(func=_cmd_si)

    mat = sub.add_parser("materials", help="板材参数库：列出或查看某种材料")
    mat.add_argument("--show", help="材料 key，如 ro4350b")
    mat.add_argument("--category", choices=["fr4", "modified", "hydrocarbon", "ptfe", "bt"])
    mat.add_argument("--freq", type=float, help="给出该频率下的选材建议（GHz）")
    mat.set_defaults(func=_cmd_materials)

    ls = sub.add_parser("loss", help="损耗估算：导体 + 介质 + 粗糙度")
    ls.add_argument("--z0", type=float, required=True)
    ls.add_argument("--w", type=float, required=True, help="线宽 mm")
    ls.add_argument("--eeff", type=float, required=True, help="有效介电常数")
    ls.add_argument("--df", type=float, required=True, help="介质损耗角正切")
    ls.add_argument("--freq", type=float, default=1.0, help="频率 GHz")
    ls.add_argument("--roughness", default="std", help="std/vlp/hvlp/smooth 或 RMS μm")
    ls.add_argument("--length", type=float, help="走线长度 mm，附带总衰减")
    ls.set_defaults(func=_cmd_loss)

    st = sub.add_parser("stackup", help="叠层库：列出或查看结构")
    st.add_argument("action", choices=["list", "show"])
    st.add_argument("code", nargs="?", help="叠层编号，如 JLC04161H-7628")
    st.set_defaults(func=_cmd_stackup)

    pl = sub.add_parser("plan", help="规划：在可下单叠层里搜索达成目标阻抗的方案")
    pl.add_argument("--target", type=float, required=True, help="目标阻抗 Ω")
    pl.add_argument("--layers", type=int, help="限定层数（4 或 6）")
    pl.add_argument(
        "--structure", choices=["any", "microstrip", "stripline"], default="any"
    )
    pl.add_argument("--w-min", type=float, default=0.10, help="工艺最小线宽 mm")
    pl.add_argument("--w-max", type=float, default=3.00, help="工艺最大线宽 mm")
    pl.add_argument("--top", type=int, default=5, help="输出前 N 个方案")
    pl.add_argument("--report", help="把 Markdown 报告写到此路径")
    pl.add_argument("--json", action="store_true", help="输出 JSON 而非 Markdown")
    pl.set_defaults(func=_cmd_plan)

    ed = sub.add_parser("eda", help="直接读正在运行的嘉立创EDA 工程（需先启动桥接）")
    ed.add_argument("action", choices=["health", "projects", "profile", "rules", "verify-write", "plan"])
    ed.add_argument("--target", type=float, help="action=plan 时的目标阻抗 Ω")
    ed.add_argument("--structure", choices=["any", "microstrip", "stripline"], default="any")
    ed.add_argument("--w-min", type=float, default=0.10)
    ed.add_argument("--w-max", type=float, default=3.00)
    ed.add_argument("--top", type=int, default=5)
    ed.add_argument("--report", help="action=plan 时把报告写到此路径")
    ed.add_argument("--out", help="规则快照输出目录，默认 out")
    ed.add_argument("--json", action="store_true")
    ed.set_defaults(func=_cmd_eda)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, TypeError) as exc:
        print(f"参数错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
