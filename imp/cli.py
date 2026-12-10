"""命令行入口。

用法：
    python -m imp microstrip --w 0.3 --h 0.2 --t 0.035 --er 4.3
    python -m imp stripline  --w 0.2 --b 0.5 --t 0.035 --er 4.3
    python -m imp solve --type microstrip --target 50 --h 0.2 --t 0.035 --er 4.3
    python -m imp solve --type stripline  --target 50 --b 0.5 --t 0.035 --er 4.3
"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .models import microstrip_z0_hammerstad, microstrip_z0_ipc2141, stripline_z0_ipc2141
from .solve import solve_width_microstrip, solve_width_stripline


def _print_json(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _cmd_microstrip(args) -> int:
    hj = microstrip_z0_hammerstad(args.w, args.h, args.er, args.t)
    ipc = microstrip_z0_ipc2141(args.w, args.h, args.t, args.er)
    delta = (ipc.z0 - hj.z0) / hj.z0 * 100.0
    _print_json(
        {
            "input": {"w_mm": args.w, "h_mm": args.h, "t_mm": args.t, "er": args.er},
            "primary": hj.as_dict(),
            "cross_check": ipc.as_dict(),
            "model_delta_pct": round(delta, 2),
            "note": "以 Hammerstad-Jensen 为主模型；IPC-2141A 仅作交叉对照，"
            "两者偏差 >5% 属于 IPC 简化式在 W/H 偏离 1 时的已知现象。",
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


def _cmd_solve(args) -> int:
    if args.type == "microstrip":
        res = solve_width_microstrip(
            args.target,
            h=args.h,
            t=args.t,
            er=args.er,
            w_min=args.w_min,
            w_max=args.w_max,
            model=args.model,
        )
    else:
        res = solve_width_stripline(
            args.target,
            b=args.b,
            t=args.t,
            er=args.er,
            w_min=args.w_min,
            w_max=args.w_max,
        )
    _print_json(res.as_dict())
    return 0 if res.feasible else 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="imp", description="叠层与受控阻抗计算（mm / Ω）"
    )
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
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd in ("microstrip", "stripline") and not hasattr(args, "w"):
        return 1
    try:
        return args.func(args)
    except ValueError as exc:
        print(f"参数错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
