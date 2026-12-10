"""参考值对照测试（零依赖，可直接 python 运行）。

每个断言都对应 docs/参考值.md 里的一条外部来源记录。
运行： python tests/test_reference.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imp.cpw import cpw_z0, cpwg_z0
from imp.diff import suggest_single_ended_target
from imp.elliptic import ellip_ratio
from imp.models import microstrip_z0_hammerstad, microstrip_z0_ipc2141, stripline_z0_ipc2141
from imp.plan import plan_single_ended
from imp.solve import solve_width_microstrip, solve_width_stripline
from imp.quant import (
    electrical_profile,
    propagation_delay_ps_per_mm,
    quarter_wave_mm,
    skin_depth_um,
    tolerance_budget,
)
from imp.stackup import ALL_STACKUPS, signal_path

PASS, FAIL = "  PASS", "  FAIL"
failures: list[str] = []
count = 0


def check(name: str, ok: bool, detail: str) -> None:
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
    section("A1 / 椭圆积分 K(k)：k=0.5 时 K(k')/K(k) 应为 1.2793（来源 cyberdev.space）")
    r = ellip_ratio(0.5)
    check("K(k')/K(k) @ k=0.5", abs(r - 1.2793) <= 1e-4, f"本实现 {r:.6f} | 参考 1.2793")
    z = 30 * 3.141592653589793 * r
    check("εeff=1, k=0.5 时 Z0 应为 120.6Ω", abs(z - 120.6) <= 0.05, f"本实现 {z:.2f} | 参考 120.6")

    section("A2 / 微带线 IPC-2141A 对照（来源 pcbeditor.com，2026-12-10）")
    m = microstrip_z0_ipc2141(w=0.3, h=0.2, t=0.035, er=4.3)
    check(
        "W=0.3 H=0.2 T=0.035 er=4.3 -> 53.52",
        abs(m.z0 - 53.52) <= 0.05,
        f"本实现 {m.z0:.2f} | 参考 53.52 | 偏差 {m.z0 - 53.52:+.3f}",
    )

    section("A3 / 带状线 IPC-2141A 对照（来源 pcbeditor.com，2026-12-10）")
    s = stripline_z0_ipc2141(w=0.2, b=0.5, t=0.035, er=4.3)
    check(
        "W=0.2 B=0.5 T=0.035 er=4.3 -> 45.82",
        abs(s.z0 - 45.82) <= 0.05,
        f"本实现 {s.z0:.2f} | 参考 45.82 | 偏差 {s.z0 - 45.82:+.3f}",
    )

    section("A4 / 纯 CPW 对照（来源 eetool.com.cn，2026-12-10，容差 3%）")
    c = cpw_z0(0.35, 0.15, 4.3)
    err = abs(c.z0 - 71.71) / 71.71 * 100
    check(
        "CPW W=0.35 G=0.15 er=4.3 -> 71.71（容差 3%）",
        err <= 3.0,
        f"本实现 {c.z0:.2f} | 参考 71.71 | 偏差 {err:.2f}%（该站 εeff=2.587 采厚基板近似，"
        f"本实现 εeff={c.eps_eff:.3f}）",
    )

    section("A5 / 真实工程案例：7628 叠层 0.37mm 微带（来源 fuwu.jlc.com 公开工程，2026-12-10）")
    real = microstrip_z0_hammerstad(0.37, 0.2104, 4.4, 0.035)
    mid = real.params["z0_band_mid_ohm"]
    err_real = abs(mid - 50.19) / 50.19 * 100
    check(
        "区间的中点应与该工程闭式值 50.19Ω 相差 <1%",
        err_real <= 1.0,
        f"零铜厚 {real.params['z0_zero_thickness_ohm']}Ω / 含铜厚 "
        f"{real.params['z0_with_thickness_ohm']}Ω / 中点 {mid}Ω | 工程 50.19Ω / 场解 49.95Ω | "
        f"偏差 {err_real:.2f}%",
    )

    section("A6 / 反解收敛：反解线宽回代后偏差 <= 1%")
    for target in (40.0, 50.0, 60.0, 75.0):
        sol = solve_width_microstrip(target, h=0.2, t=0.035, er=4.3)
        if not sol.feasible:
            check(f"微带反解 {target}Ω", False, "判定不可行，但该目标应在可达区间内")
            continue
        err = abs(sol.achieved_z0 - target) / target * 100
        check(
            f"微带反解 {target}Ω -> W={sol.width_mm:.4f}mm",
            err <= 1.0,
            f"回代 {sol.achieved_z0:.2f}Ω | 偏差 {err:.4f}%",
        )

    section("A7 / 单调性：线宽增大，阻抗必须单调下降")
    widths = [0.1, 0.15, 0.2, 0.3, 0.5, 0.8, 1.2, 2.0]
    zs = [microstrip_z0_hammerstad(w, 0.2, 4.3, 0.035).z0 for w in widths]
    check(
        "Hammerstad 单调性",
        all(zs[i] > zs[i + 1] for i in range(len(zs) - 1)),
        f"Z0={[round(z, 1) for z in zs]}",
    )

    section("B1 / 叠层库自洽：逐层厚度之和必须等于标称成品厚度（容差 10%，含公差带）")
    for su in ALL_STACKUPS:
        total = su.total_thickness_mm
        dev = abs(total - su.finished_thickness_mm) / su.finished_thickness_mm * 100
        check(
            f"{su.code} 自洽",
            dev <= 1.0,
            f"逐层合计 {total:.4f}mm | 标称 {su.finished_thickness_mm}mm | 偏差 {dev:.2f}%",
        )

    section("B2 / 叠层推导：7628 四层板的 L1 必须是 h=0.2104 的微带，L2 必须是带状线")
    su7628 = next(x for x in ALL_STACKUPS if x.code == "JLC04161H-7628")
    l1 = signal_path(su7628, 1)
    l2 = signal_path(su7628, 2)
    check(
        "L1 -> microstrip, h=0.2104",
        l1.structure == "microstrip" and abs(l1.h - 0.2104) < 1e-9,
        f"{l1.structure}, h={l1.h}",
    )
    check(
        "L2 -> stripline, b 应含上下介质与自身铜厚",
        l2.structure == "stripline" and abs(l2.b - (0.2104 + 0.0152 + 1.065)) < 1e-9,
        f"{l2.structure}, b={l2.b:.4f}",
    )

    section("B3 / 冲突识别（案例 T3）：目标超出工艺可达区间必须报不可行并给备选")
    bad = solve_width_microstrip(120.0, h=0.2, t=0.035, er=4.3, w_min=0.10, w_max=3.00)
    check(
        "目标 120Ω / h=0.2 / 线宽 0.10-3.00mm 应判不可行",
        (not bad.feasible) and len(bad.alternatives) >= 2,
        f"feasible={bad.feasible} | 可达 [{bad.range_min_z0:.1f}, {bad.range_max_z0:.1f}]Ω "
        f"| 备选 {len(bad.alternatives)} 条",
    )

    section("B4 / 案例 T1：四层板 50Ω 单端微带，必须能规划出方案")
    t1 = plan_single_ended(50.0, layer_count=4, structure="microstrip")
    check(
        "四层 50Ω 微带存在可行方案",
        bool(t1) and t1[0].feasible,
        f"首选 {t1[0].stackup_code} L{t1[0].layer_ordinal} W={t1[0].width_mm:.3f}mm "
        f"-> {t1[0].achieved_z0:.2f}Ω" if t1 else "无结果",
    )
    check(
        "首选方案线宽应落在 0.2-0.5mm 的常识区间",
        bool(t1) and 0.2 <= t1[0].width_mm <= 0.5,
        f"W={t1[0].width_mm:.3f}mm（真实工程 7628 叠层用 0.37mm）" if t1 else "无结果",
    )

    section(
        "B4b / 与嘉立创官方推荐线宽对照：7628 叠层 50Ω 外层推荐 0.3493mm"
        "（来源 lceda 叠层表 PDF，2026-12-10）"
    )
    jlc_w = 0.3493
    # 锚点只对 7628 这套叠层成立，因此直接按该叠层参数反解，
    # 不能拿"排名第一的方案"去比（排名会随叠层库扩充而变）。
    ours = solve_width_microstrip(50.0, h=0.2104, t=0.035, er=4.4).width_mm
    if ours:
        dev = (ours - jlc_w) / jlc_w * 100
        check(
            "规划线宽与官方推荐相差 <10%",
            abs(dev) <= 10.0,
            f"本实现 {ours:.4f}mm | 官方 {jlc_w}mm | 偏差 {dev:+.2f}%",
        )
        check(
            "本实现应比官方**更窄**（因未计入阻焊层）",
            dev < 0,
            f"偏差 {dev:+.2f}%：阻焊会使阻抗下降，厂商用更宽的线补偿，"
            f"本实现未建模阻焊，故线宽偏窄，方向符合物理预期",
        )
    else:
        check("规划结果存在", False, "t1 为空")

    section("B5 / 案例 T2：六层板 100Ω 差分的单端目标换算 + 带状线可规划")
    d = suggest_single_ended_target(100.0, 0.0)
    check(
        "100Ω 差分（k=0）-> 单端 50Ω",
        abs(d.single_ended_target - 50.0) < 1e-9,
        f"单端目标 {d.single_ended_target:.2f}Ω",
    )
    t2 = plan_single_ended(50.0, layer_count=6, structure="stripline")
    check(
        "六层 50Ω 带状线存在可行方案",
        bool(t2) and t2[0].feasible,
        f"首选 {t2[0].stackup_code} L{t2[0].layer_ordinal} W={t2[0].width_mm:.3f}mm "
        f"-> {t2[0].achieved_z0:.2f}Ω" if t2 else "无结果",
    )

    section("B6 / 警告不得重复：同一方案里同一条警告只出现一次")
    dup = [p for p in t1 if len(p.warnings) != len(dict.fromkeys(p.warnings))]
    check("警告去重", not dup, f"存在重复警告的方案数 {len(dup)}")

    section("C1 / CPWG 与纯 CPW 的差别必须体现出来（背面地会降低阻抗）")
    pure = cpw_z0(0.35, 0.15, 4.3)
    gnd = cpwg_z0(0.35, 0.15, 0.2, 4.3)
    check(
        "带背面地后阻抗应低于纯 CPW",
        gnd.z0 < pure.z0,
        f"CPWG {gnd.z0:.2f}Ω < CPW {pure.z0:.2f}Ω（εeff {gnd.eps_eff:.2f} > {pure.eps_eff:.2f}）",
    )

    section("E1 / 趋肤深度：1oz 铜在 1GHz 应为 2.06μm（教材约 2.1μm，容差 3%）")
    sd = skin_depth_um(1.0)
    check(
        "1GHz 铜的趋肤深度",
        abs(sd - 2.06) / 2.06 <= 0.03,
        f"本实现 {sd:.3f}μm | 参考 2.06μm",
    )
    check(
        "趋肤深度按 1/√f 缩放",
        abs(skin_depth_um(4.0) - sd / 2.0) < 1e-6,
        f"4GHz {skin_depth_um(4.0):.3f}μm = 1GHz/2",
    )

    section("E2 / 传播延迟：εeff=3.2 时应约 5.97 ps/mm（教材 6 ps/mm 量级，容差 2%）")
    d = propagation_delay_ps_per_mm(3.2)
    check("εeff=3.2 的传播延迟", abs(d - 5.967) / 5.967 <= 0.02, f"本实现 {d:.3f} ps/mm")
    qw = quarter_wave_mm(1.0, 4.0)
    check(
        "1GHz、εeff=4 的四分之一波长 ≈37.5mm",
        abs(qw - 37.47) < 0.1,
        f"本实现 {qw:.2f}mm",
    )

    section("E3 / 公差预算自洽：反推线宽公差 × 灵敏度 = 允许阻抗误差")
    b = tolerance_budget("microstrip", 0.3362, 0.2104, 0.035, 4.4, etch_tol_mm=0.02, allowed_z_pct=10)
    back = abs(b.sensitivity_ohm_per_mm) * b.allowed_width_tol_mm / b.nominal_z0 * 100
    check(
        "反推一致性",
        abs(back - 10.0) < 0.01,
        f"线宽公差 {b.allowed_width_tol_mm:.4f}mm × 灵敏度 {abs(b.sensitivity_ohm_per_mm):.2f}Ω/mm "
        f"-> {back:.4f}%（应为 10%）",
    )
    check(
        "灵敏度必须为负（线宽增大，阻抗下降）",
        b.sensitivity_ohm_per_mm < 0,
        f"{b.sensitivity_ohm_per_mm:.2f} Ω/mm",
    )
    check(
        "蚀刻 ±0.02mm 引起的阻抗漂移应为 ±3% 量级",
        2.0 <= b.z0_spread_pct <= 4.0,
        f"±{b.z0_spread_pct:.2f}%（{b.z0_spread_ohm:.2f}Ω）",
    )

    section("E4 / 电学画像：同一结构的延迟应与 EPS_eff 自洽")
    e = electrical_profile("microstrip", 0.3362, 0.2104, 0.035, 4.4, 5.0)
    expect = propagation_delay_ps_per_mm(e.eps_eff)
    check(
        "画像中的延迟与公式自洽",
        abs(e.delay_ps_per_mm - expect) < 1e-9,
        f"{e.delay_ps_per_mm:.3f} ps/mm",
    )
    check(
        "5GHz 时趋肤深度已小于 1oz 铜厚",
        e.skin_depth_um < e.copper_thickness_um,
        f"{e.skin_depth_um:.3f}μm < {e.copper_thickness_um:.1f}μm",
    )

    print()
    print("-" * 90)
    if failures:
        print(f"失败 {len(failures)}/{count}:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"全部通过 {count}/{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
