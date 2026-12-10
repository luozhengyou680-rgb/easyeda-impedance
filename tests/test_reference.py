"""参考值对照测试（零依赖，可直接 python 运行）。

每个断言都对应 docs/参考值.md 里的一条外部来源记录。
运行： python tests/test_reference.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imp.models import microstrip_z0_hammerstad, microstrip_z0_ipc2141, stripline_z0_ipc2141
from imp.solve import solve_width_microstrip, solve_width_stripline

PASS, FAIL = "  PASS", "  FAIL"
failures: list[str] = []
count = 0


def check(name: str, ok: bool, detail: str) -> None:
    global count
    count += 1
    print(f"{PASS if ok else FAIL}  {name}  {detail}")
    if not ok:
        failures.append(name)


def main() -> int:
    print("=" * 78)
    print("A1 / 微带线 IPC-2141A 对照（来源: pcbeditor.com 计算器，2026-12-10）")
    print("=" * 78)
    r = microstrip_z0_ipc2141(w=0.3, h=0.2, t=0.035, er=4.3)
    check(
        "IPC-2141A 微带 W=0.3 H=0.2 T=0.035 er=4.3 -> 53.52",
        abs(r.z0 - 53.52) <= 0.05,
        f"本实现 {r.z0:.2f} | 参考 53.52 | 偏差 {r.z0 - 53.52:+.3f}",
    )

    print()
    print("=" * 78)
    print("A2 / 带状线 IPC-2141A 对照（来源: pcbeditor.com 计算器，2026-12-10）")
    print("=" * 78)
    s = stripline_z0_ipc2141(w=0.2, b=0.5, t=0.035, er=4.3)
    check(
        "IPC-2141A 带状线 W=0.2 B=0.5 T=0.035 er=4.3 -> 45.82",
        abs(s.z0 - 45.82) <= 0.05,
        f"本实现 {s.z0:.2f} | 参考 45.82 | 偏差 {s.z0 - 45.82:+.3f}",
    )

    print()
    print("=" * 78)
    print("A4 / 反解收敛：反解出的线宽回代后偏差 <= 1%")
    print("=" * 78)
    for target in (40.0, 50.0, 60.0, 75.0):
        sol = solve_width_microstrip(target, h=0.2, t=0.035, er=4.3)
        if not sol.feasible:
            check(f"微带 反解 {target}Ω", False, "判定为不可行，但该目标应在可达区间内")
            continue
        err = abs(sol.achieved_z0 - target) / target * 100
        check(
            f"微带 反解 {target}Ω -> W={sol.width_mm:.4f}mm",
            err <= 1.0,
            f"回代 {sol.achieved_z0:.2f}Ω | 偏差 {err:.4f}%",
        )

    print()
    print("=" * 78)
    print("A5 / 模型单调性：线宽增大，阻抗必须单调下降")
    print("=" * 78)
    widths = [0.1, 0.15, 0.2, 0.3, 0.5, 0.8, 1.2, 2.0]
    zs = [microstrip_z0_hammerstad(w, 0.2, 4.3, 0.035).z0 for w in widths]
    mono = all(zs[i] > zs[i + 1] for i in range(len(zs) - 1))
    check("Hammerstad 单调性", mono, f"W={widths} -> Z0={[round(z, 1) for z in zs]}")

    print()
    print("=" * 78)
    print("B3 / 冲突识别（案例 T3）：目标超出工艺可达区间时必须报不可行")
    print("=" * 78)
    bad = solve_width_microstrip(120.0, h=0.2, t=0.035, er=4.3, w_min=0.10, w_max=3.00)
    check(
        "目标 120Ω / h=0.2 线宽 0.10-3.00mm 应判不可行",
        not bad.feasible and len(bad.alternatives) >= 2,
        f"feasible={bad.feasible} | 可达区间 [{bad.range_min_z0:.1f}, {bad.range_max_z0:.1f}]Ω "
        f"| 备选方案 {len(bad.alternatives)} 条",
    )

    wide = solve_width_stripline(20.0, b=0.2, t=0.035, er=4.3, w_min=0.10, w_max=3.00)
    check(
        "带状线目标 20Ω / b=0.2 应判不可行或给出警告",
        (not wide.feasible) or bool(wide.warnings),
        f"feasible={wide.feasible} | warnings={len(wide.warnings)}",
    )

    print()
    print("-" * 78)
    if failures:
        print(f"失败 {len(failures)}/{count}: {failures}")
        return 1
    print(f"全部通过 {count}/{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
