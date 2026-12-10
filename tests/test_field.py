"""场解器测试（较慢，单次求解约 5–10 秒）。

检验的不是"数值对不对到小数点"，而是三条必要性质：
1. 纯空气几何下，场解与解析解吻合（校正几何与边界实现）
2. 均匀介质（带状线）下，有效介电常数必须精确等于 εr（介质逻辑的不变量）
3. 网格加密时结果单调收敛向解析值（若发散或停滞，说明模型有结构性错误）

运行： python tests/test_field.py        （约 40 秒）
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import imp.field as F
from imp.models import microstrip_z0_hammerstad, stripline_z0_ipc2141

PASS, FAIL = "  PASS", "  FAIL"
failures: list[str] = []
count = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global count
    count += 1
    print(f"{PASS if ok else FAIL}  {name}  {detail}")
    if not ok:
        failures.append(name)


def main() -> int:
    print("=" * 84)
    print("F1 / 纯空气几何：εr=1 时场解应与解析解吻合（偏差 <3%）")
    print("=" * 84)
    f = F.microstrip_field(0.3, 0.2, 0.035, 1.0)
    a = microstrip_z0_hammerstad(0.3, 0.2, 1.0, 0.035)
    ref = a.params["z0_zero_thickness_ohm"]
    dev = (f.z0 - ref) / ref * 100
    check(
        "εr=1 微带场解 vs 解析",
        abs(dev) < 3.0,
        f"场解 {f.z0:.2f}Ω | 解析 {ref:.2f}Ω | 偏差 {dev:+.2f}% | eps_eff={f.eps_eff:.4f}（应为 1.0）",
    )
    check("εr=1 时 eps_eff 必须为 1", abs(f.eps_eff - 1.0) < 1e-9, f"{f.eps_eff:.6f}")

    print()
    print("=" * 84)
    print("F2 / 均匀介质不变量：带状线的 eps_eff 必须精确等于 εr")
    print("=" * 84)
    for er in (4.3, 10.0):
        s = F.stripline_field(0.2, 0.5, 0.035, er)
        check(
            f"带状线 εr={er} 时 eps_eff == εr",
            abs(s.eps_eff - er) < 1e-6,
            f"场解 eps_eff={s.eps_eff:.6f} | Z0={s.z0:.2f}Ω | 网格 {s.grid}",
        )

    print()
    print("=" * 84)
    print("F3 / 收敛性：基板网格从 10 格加密到 20 格，eps_eff 应向解析值单调上升")
    print("=" * 84)
    orig_dims = F._dims

    def dims_with(n_h: int):
        def fn(width, height, needs):
            needs2 = [(v, n_h if i == 1 else n) for i, (v, n) in enumerate(needs)]
            return orig_dims(width, height, needs2)

        return fn

    F._dims = dims_with(10)
    coarse = F.microstrip_field(0.3, 0.2, 0.035, 4.3)
    F._dims = dims_with(20)
    fine = F.microstrip_field(0.3, 0.2, 0.035, 4.3)
    F._dims = orig_dims

    ref_mid = microstrip_z0_hammerstad(0.3, 0.2, 4.3, 0.035)
    target = ref_mid.eps_eff
    check(
        "加密后 eps_eff 上升且更接近解析值",
        fine.eps_eff > coarse.eps_eff and abs(fine.eps_eff - target) < abs(coarse.eps_eff - target),
        f"10格 {coarse.eps_eff:.3f} -> 20格 {fine.eps_eff:.3f} | 解析 {target:.3f}",
    )
    check(
        "加密后阻抗下降（向解析区间靠拢）",
        fine.z0 < coarse.z0,
        f"{coarse.z0:.2f}Ω -> {fine.z0:.2f}Ω | 解析区间 [{ref_mid.z0_low:.1f}, {ref_mid.z0_high:.1f}]",
    )

    print()
    print("=" * 84)
    print("F4 / 一致性：默认网格的场解与解析区间方向一致（同侧偏差 <20%）")
    print("=" * 84)
    base = F.microstrip_field(0.3, 0.2, 0.035, 4.3)
    band_low, band_high = ref_mid.z0_low, ref_mid.z0_high
    dev_low = (base.z0 - band_low) / band_low * 100
    check(
        "场解高于解析区间且差距 <20%（离散误差为单向偏高）",
        0.0 <= dev_low <= 20.0,
        f"场解 {base.z0:.2f}Ω | 解析区间 [{band_low:.2f}, {band_high:.2f}] | "
        f"相对下沿 {dev_low:+.2f}%；加密后会收窄（见 F3），故定位为交叉验证而非定标",
    )

    print()
    print("=" * 84)
    print("F5 / 带状线交叉验证：场解与 IPC-2141A 相差 <10%")
    print("=" * 84)
    st = F.stripline_field(0.2, 0.5, 0.035, 4.3)
    ipc = stripline_z0_ipc2141(0.2, 0.5, 0.035, 4.3)
    dev2 = (st.z0 - ipc.z0) / ipc.z0 * 100
    check(
        "带状线场解 vs IPC-2141A",
        abs(dev2) < 10.0,
        f"场解 {st.z0:.2f}Ω | IPC {ipc.z0:.2f}Ω | 偏差 {dev2:+.1f}%（IPC 含铜厚修正，场解按离散厚度）",
    )

    print()
    print("-" * 84)
    if failures:
        print(f"失败 {len(failures)}/{count}: {failures}")
        return 1
    print(f"全部通过 {count}/{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
