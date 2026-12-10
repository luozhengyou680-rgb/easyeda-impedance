"""材料库与损耗模型测试（纯公式，秒级）。

这些是**公式级**断言：只要公式实现对，必须精确成立。
不依赖任何外部数据，因此可以放进每次自检。
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imp.loss import (
    INCH,
    ROUGHNESS_TABLE,
    loss_breakdown,
    roughness_factor,
    skin_depth_um,
    surface_resistance,
    sweep_frequency,
)
from imp.materials import MATERIALS, advise, by_category, dk_at_freq, get

PASS, FAIL = "  PASS", "  FAIL"
failures: list[str] = []
count = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global count
    count += 1
    print(f"{PASS if ok else FAIL}  {name}  {detail}")
    if not ok:
        failures.append(name)


def section(title: str) -> None:
    print()
    print("=" * 90)
    print(title)
    print("=" * 90)


def main() -> int:
    section("G1 / 材料库：数据完整性与单调性")
    check("材料数量", len(MATERIALS) >= 9, f"{len(MATERIALS)} 种")
    check(
        "每个 key 唯一且可反查",
        all(get(m.key) is m for m in MATERIALS),
        "9/9 命中",
    )
    check(
        "Df 必须为正且 < Dk（物理约束）",
        all(0 < m.df < m.dk for m in MATERIALS),
        f"最小 Df={min(m.df for m in MATERIALS)}",
    )
    check(
        "按类别分组可查",
        len(by_category("fr4")) >= 2 and len(by_category("ptfe")) >= 2,
        f"fr4={len(by_category('fr4'))} ptfe={len(by_category('ptfe'))}",
    )
    lo, hi = dk_at_freq(get("fr4"), 1.0), dk_at_freq(get("fr4"), 10.0)
    check("Dk 随频率单调下降", hi < lo, f"1GHz {lo:.3f} -> 10GHz {hi:.3f}")

    section("G2 / 选材判定：分档边界必须一致")
    cases = [(0.5, "可用"), (1.0, "可用"), (3.0, "不推荐"), (20.0, "不推荐")]
    for f, want in cases:
        a = advise("fr4", f)
        check(f"FR-4 @{f}GHz -> {want}", a.verdict == want, f"实得 {a.verdict}")
    check(
        "高频下 FR-4 必须给出替代方案",
        advise("fr4", 12.0).alternative is not None,
        advise("fr4", 12.0).alternative or "",
    )
    check(
        "PTFE 材料在毫米波频段可用",
        advise("rt5880", 20.0).verdict == "可用",
        advise("rt5880", 20.0).verdict,
    )

    section("G3 / 表面电阻与趋肤深度：标准公式锚点")
    rs = surface_resistance(1.0)
    check(
        "1GHz 铜的表面电阻 ≈ 8.14 mΩ/□",
        abs(rs - 8.14e-3) / 8.14e-3 < 0.01,
        f"{rs*1000:.3f} mΩ",
    )
    sd = skin_depth_um(1.0)
    check("1GHz 趋肤深度 ≈ 2.06μm", abs(sd - 2.06) / 2.06 < 0.02, f"{sd:.3f}μm")
    check(
        "趋肤深度 ∝ 1/√f",
        abs(skin_depth_um(4.0) - sd / 2) < 1e-6,
        f"4GHz {skin_depth_um(4.0):.3f}μm",
    )

    section("G4 / 介质损耗：2.7·f·Df·√εeff 自洽")
    b = loss_breakdown(50, 0.3362, 3.3313, 0.02, 1.0, "smooth")
    expect = 2.7 * 1.0 * 0.02 * math.sqrt(3.3313)
    check(
        "1GHz、Df=0.02、εeff=3.33 的介质损耗",
        abs(b.dielectric_db_per_in - expect) < 1e-9,
        f"{b.dielectric_db_per_in:.4f} dB/in（公式 {expect:.4f}）",
    )
    check(
        "介质损耗 ∝ 频率",
        abs(loss_breakdown(50, .3362, 3.3313, .02, 5, "smooth").dielectric_db_per_in
            - 5 * b.dielectric_db_per_in) < 1e-9,
        "5GHz 恰为 1GHz 的 5 倍",
    )

    section("G5 / 导体损耗：√f 关系与粗糙度单调性")
    c1 = loss_breakdown(50, .3362, 3.3313, .02, 1, "smooth").conductor_db_per_in
    c4 = loss_breakdown(50, .3362, 3.3313, .02, 4, "smooth").conductor_db_per_in
    ratio = c4 / c1
    check(
        "光滑铜时导体损耗 ∝ √f（4GHz/1GHz ≈ 2）",
        abs(ratio - 2.0) < 0.05,
        f"实测比值 {ratio:.3f}",
    )
    kr_smooth = roughness_factor(10.0, ROUGHNESS_TABLE["smooth"][0])
    kr_std = roughness_factor(10.0, ROUGHNESS_TABLE["std"][0])
    # 10GHz 时趋肤深度 0.65μm，即使 0.1μm 粗糙面也有约 2% 修正，
    # 所以阈值放到 5%，并额外验证"1GHz 时几乎无影响"
    check("光滑面在 10GHz 的粗糙度系数接近 1（<5%）", abs(kr_smooth - 1.0) < 0.05, f"{kr_smooth:.4f}")
    kr_1g = roughness_factor(1.0, ROUGHNESS_TABLE["smooth"][0])
    check("光滑面在 1GHz 几乎无修正（<0.5%）", abs(kr_1g - 1.0) < 0.005, f"{kr_1g:.5f}")
    check("标准铜箔粗糙度系数 >1", kr_std > 1.0, f"10GHz 时 {kr_std:.3f}")
    check(
        "粗糙度越大，导体损耗越高（单调）",
        loss_breakdown(50, .3362, 3.3313, .02, 10, "std").conductor_db_per_in
        > loss_breakdown(50, .3362, 3.3313, .02, 10, "hvlp").conductor_db_per_in
        > loss_breakdown(50, .3362, 3.3313, .02, 10, "smooth").conductor_db_per_in,
        "std > hvlp > smooth",
    )

    section("G6 / 总损耗与长度换算自洽")
    b5 = loss_breakdown(50, .3362, 3.3313, .02, 5.0, "std")
    check(
        "total = conductor + dielectric",
        abs(b5.total_db_per_in - (b5.conductor_db_per_in + b5.dielectric_db_per_in)) < 1e-12,
        f"{b5.total_db_per_in:.4f} = {b5.conductor_db_per_in:.4f} + {b5.dielectric_db_per_in:.4f}",
    )
    seg = b5.at_length(100)
    expect_db = b5.total_db_per_in * (100 / 1000.0 / INCH)
    check(
        "100mm 衰减换算正确（输出保留 3 位小数）",
        abs(seg["attenuation_db"] - expect_db) < 1e-3,
        f"{seg['attenuation_db']:.3f} dB（10^{{-{seg['attenuation_db']}/20}}={seg['amplitude_ratio']:.4f}）",
    )
    check(
        "幅度比与 dB 自洽",
        abs(seg["amplitude_ratio"] - 10 ** (-seg["attenuation_db"] / 20)) < 1e-3,
        "一致性检查",
    )

    section("G7 / 频扫表：单调递增且列齐全")
    rows = sweep_frequency(50, .3362, 3.3313, .02, (1, 2.5, 5, 10))
    check("频扫返回 4 行", len(rows) == 4, f"{len(rows)} 行")
    check(
        "总损耗随频率单调递增",
        all(rows[i]["total_db_per_in"] < rows[i + 1]["total_db_per_in"] for i in range(3)),
        " -> ".join(f"{r['total_db_per_in']:.3f}" for r in rows),
    )
    check(
        "10GHz 的 FR-4 总损耗落在 1.0–1.8 dB/in 的常识区间",
        1.0 <= rows[-1]["total_db_per_in"] <= 1.8,
        f"{rows[-1]['total_db_per_in']:.3f} dB/in",
    )

    print()
    print("-" * 90)
    if failures:
        print(f"失败 {len(failures)}/{count}: {failures}")
        return 1
    print(f"全部通过 {count}/{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
