"""扩展工具箱：叠层深查、材料对比、SI/DFM 换算。

为什么单独成一个模块
--------------------
MCP 工具列表只有 10 个时，AI 每回答一个问题都要绕一大圈：
问"这叠层哪些层能走 50Ω"要自己拼 plan；问"1oz 铜走 1A 要多宽"根本没工具。
本模块把工程师会直接问的**具体问题**各做成一个确定性函数，MCP 逐个暴露。

纪律
----
每个函数都写清楚：用什么公式、适用前提、输出里该带什么提醒。
找不到可靠公式的（如边缘耦合差分解析式，实测对场解偏差可达 -17%），
就不放进工具箱——宁可少一个工具，不放一个会误导的数。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from .cpw import cpw_z0, cpwg_z0
from .loss import loss_breakdown
from .materials import Material, advise, dk_at_freq, get as get_material
from .models import microstrip_z0_hammerstad, stripline_z0_ipc2141
from .quant import propagation_delay_ps_per_mm, quarter_wave_mm, skin_depth_um
from .solve import solve_width_microstrip, solve_width_stripline
from .stackup import ALL_STACKUPS, Stackup, find_stackup, signal_path

C_LIGHT = 299792458.0


# ---------------------------------------------------------------------------
# 阻抗扫描 / 结构对比
# ---------------------------------------------------------------------------


def impedance_sweep(
    structure: str,
    w_values: Iterable[float],
    *,
    h: float | None = None,
    b: float | None = None,
    g: float | None = None,
    t: float = 0.035,
    er: float = 4.4,
) -> dict:
    """线宽扫描：给出每条线宽对应的阻抗。用于看"线宽改多少会漂几欧"。"""
    rows = []
    for w in w_values:
        w = float(w)
        if w <= 0:
            raise ValueError(f"线宽必须为正，收到 {w}")
        if structure == "microstrip":
            r = microstrip_z0_hammerstad(w, float(h), er, t)
        elif structure == "stripline":
            r = stripline_z0_ipc2141(w, float(b), t, er)
        elif structure == "cpw":
            r = cpw_z0(w, float(g), er)
        elif structure == "cpwg":
            r = cpwg_z0(w, float(g), float(h), er)
        else:
            raise ValueError(f"未知结构 {structure!r}")
        rows.append(
            {
                "w_mm": round(w, 4),
                "z0_ohm": round(r.z0, 2),
                "eps_eff": round(r.eps_eff, 4),
            }
        )
    if not rows:
        raise ValueError("w_values 不能为空")
    zs = [r["z0_ohm"] for r in rows]
    return {
        "structure": structure,
        "rows": rows,
        "z0_range_ohm": [min(zs), max(zs)],
        "note": "阻抗随线宽单调下降；表内为解析模型估算值。",
    }


def structure_compare(
    w: float,
    er: float,
    *,
    h: float = 0.21,
    b: float = 0.50,
    g: float | None = None,
    t: float = 0.035,
) -> dict:
    """同一组几何在不同传输线结构下的阻抗对照（微带 / 带状线 / CPW / CPWG）。"""
    g = 0.2 * w if g is None else g
    items = {
        "microstrip": microstrip_z0_hammerstad(w, h, er, t).as_dict(),
        "stripline": stripline_z0_ipc2141(w, b, t, er).as_dict(),
        "cpw": cpw_z0(w, g, er).as_dict(),
        "cpwg": cpwg_z0(w, g, h, er).as_dict(),
    }
    return {
        "geometry": {"w_mm": w, "h_mm": h, "b_mm": b, "g_mm": g, "t_mm": t, "er": er},
        "results": {k: {"z0_ohm": v["z0_ohm"], "eps_eff": v["eps_eff"],
                        "warnings": v.get("warnings", [])} for k, v in items.items()},
        "note": "微带 h 为介质厚、带状线 b 为两参考面间距、CPWG 以 h 为介质厚；不同结构几何含义不同，不能直接横向比大小。",
    }


# ---------------------------------------------------------------------------
# 叠层深查
# ---------------------------------------------------------------------------


def search_stackups(
    *,
    layer_count: int | None = None,
    thickness_min: float | None = None,
    thickness_max: float | None = None,
    keyword: str | None = None,
) -> list[dict]:
    """按层数 / 板厚 / 关键字筛选叠层库。"""
    out = []
    for s in ALL_STACKUPS:
        if layer_count is not None and s.layer_count != layer_count:
            continue
        if thickness_min is not None and s.finished_thickness_mm < thickness_min:
            continue
        if thickness_max is not None and s.finished_thickness_mm > thickness_max:
            continue
        if keyword:
            kw = keyword.lower()
            hay = (s.code + " " + s.note + " " + s.source).lower()
            if kw not in hay:
                continue
        out.append(
            {
                "code": s.code,
                "layers": s.layer_count,
                "finished_thickness_mm": s.finished_thickness_mm,
                "note": s.note,
            }
        )
    return out


def _z_at(structure: str, w: float, h, b, t: float, er: float) -> float:
    if structure == "microstrip":
        return microstrip_z0_hammerstad(w, h, er, t).z0
    return stripline_z0_ipc2141(w, b, t, er).z0


def _w_for(structure: str, target: float, h, b, t: float, er: float,
           w_min: float, w_max: float):
    if structure == "microstrip":
        return solve_width_microstrip(target, h=h, t=t, er=er, w_min=w_min, w_max=w_max)
    return solve_width_stripline(target, b=b, t=t, er=er, w_min=w_min, w_max=w_max)


def stackup_signal_map(
    code: str,
    target_z0: float = 50.0,
    w_min: float = 0.10,
    w_max: float = 3.00,
) -> dict:
    """某个叠层里，每一层作为信号层时的几何参数、可达阻抗范围、目标线宽。"""
    su = find_stackup(code)
    if su is None:
        raise KeyError(f"未找到叠层 {code}")
    layers = []
    for ordinal in range(1, su.layer_count + 1):
        sp = signal_path(su, ordinal)
        if sp.structure == "unknown":
            continue
        h_or_b = sp.h if sp.structure == "microstrip" else sp.b
        # 解析式有适用上限：带状线 w/b ≤ 1.2、微带 w/h ≤ 10；
        # 直接用 w_max=3.0 取"最低可达阻抗"会把公式外推成 0.4Ω 的假数。
        if sp.structure == "stripline":
            w_hi = min(w_max, 1.2 * sp.b)
        else:
            w_hi = min(w_max, 10.0 * sp.h)
        z_low = _z_at(sp.structure, w_hi, sp.h, sp.b, sp.t, sp.er)    # 宽线 → 低阻抗
        z_high = _z_at(sp.structure, w_min, sp.h, sp.b, sp.t, sp.er)   # 窄线 → 高阻抗
        res = _w_for(sp.structure, target_z0, sp.h, sp.b, sp.t, sp.er, w_min, w_max)
        layers.append(
            {
                "signal_layer": f"L{ordinal}",
                "structure": sp.structure,
                "h_or_b_mm": round(h_or_b, 4),
                "er": round(sp.er, 2),
                "t_mm": round(sp.t, 4),
                "achievable_z0_ohm": [round(z_low, 1), round(z_high, 1)],
                "range_eval_widths_mm": [round(w_min, 4), round(w_hi, 4)],
                "target_width_mm": None if res.width_mm is None else round(res.width_mm, 4),
                "feasible": res.feasible,
                "achieved_z0_ohm": None if res.achieved_z0 is None else round(res.achieved_z0, 2),
                "warnings": res.warnings or [],
            }
        )
    return {
        "code": su.code,
        "finished_thickness_mm": su.finished_thickness_mm,
        "target_z0_ohm": target_z0,
        "width_limits_mm": [w_min, w_max],
        "signal_layers": layers,
    }


def stackup_plan(
    code: str,
    target_z0: float,
    *,
    w_min: float = 0.10,
    w_max: float = 3.00,
    structure: str = "any",
) -> dict:
    """只看某一套叠层：逐信号层给出目标阻抗的解法与偏差。"""
    from .plan import plan_single_ended

    su = find_stackup(code)
    if su is None:
        raise KeyError(f"未找到叠层 {code}")
    all_lc = plan_single_ended(
        target_z0, layer_count=su.layer_count, structure=structure,
        w_min=w_min, w_max=w_max, top_n=500,
    )
    plans = [p for p in all_lc if p.stackup_code == su.code]
    return {
        "code": su.code,
        "target_z0_ohm": target_z0,
        "feasible_count": sum(1 for p in plans if p.feasible),
        "plans": [p.as_dict() for p in plans],
    }


def stackup_compare(
    codes: list[str],
    target_z0: float,
    *,
    w_min: float = 0.10,
    w_max: float = 3.00,
) -> dict:
    """多套叠层对照：各自达成目标的最优方案。"""
    rows = []
    for code in codes:
        r = stackup_plan(code, target_z0, w_min=w_min, w_max=w_max)
        feasible = [p for p in r["plans"] if p["feasible"]]
        if feasible:
            best = min(feasible, key=lambda p: (abs(p["delta_pct"] or 99), p["signal_layer"]))
            rows.append(
                {
                    "code": code,
                    "feasible": True,
                    "best_signal_layer": best["signal_layer"],
                    "structure": best["structure"],
                    "width_mm": best["width_mm"],
                    "achieved_z0_ohm": best["achieved_z0_ohm"],
                    "delta_pct": best["delta_pct"],
                    "feasible_layers": len(feasible),
                }
            )
        else:
            rows.append({"code": code, "feasible": False, "feasible_layers": 0})
    return {"target_z0_ohm": target_z0, "comparison": rows}


def _copper_oz(t_mm: float) -> float:
    # 1oz 铜 = 35μm
    return round(t_mm / 0.035, 2)


def stackup_audit(code: str) -> dict:
    """叠层结构审计：上下对称性、厚度合计、铜厚换算。"""
    su = find_stackup(code)
    if su is None:
        raise KeyError(f"未找到叠层 {code}")
    layers = su.layers
    n = len(layers)
    mismatches = []
    for i in range(n // 2):
        a, b = layers[i], layers[n - 1 - i]
        same_kind = a.is_copper == b.is_copper
        same_t = abs(a.thickness_mm - b.thickness_mm) <= 2e-4
        same_er = (a.er is None and b.er is None) or (
            a.er is not None and b.er is not None and abs(a.er - b.er) <= 0.05
        )
        if not (same_kind and same_t and same_er):
            mismatches.append(
                {
                    "pair": [i, n - 1 - i],
                    "top": f"{a.material} {a.thickness_mm:.4f}mm er={a.er}",
                    "bottom": f"{b.material} {b.thickness_mm:.4f}mm er={b.er}",
                }
            )
    total = round(su.total_thickness_mm, 4)
    copper = [
        {"layer": f"L{k + 1}", "thickness_mm": round(x.thickness_mm, 4),
         "oz": _copper_oz(x.thickness_mm)}
        for k, i in enumerate(su.copper_indices())
        for x in (layers[i],)
    ]
    warnings = []
    if mismatches:
        warnings.append(
            f"上下面不完全镜像（{len(mismatches)} 处厚度/材料差异），压合可能翘曲，阻抗参考面也需逐层核对"
        )
    if abs(total - su.finished_thickness_mm) > 0.05:
        warnings.append(
            f"逐层厚度合计 {total:.3f}mm 与标称成品厚 {su.finished_thickness_mm:.3f}mm 相差 "
            f"{total - su.finished_thickness_mm:+.3f}mm（含压合/阻焊/表面处理差异属正常，差距过大要复核）"
        )
    return {
        "code": su.code,
        "layers": n,
        "copper_count": su.layer_count,
        "is_symmetric": not mismatches,
        "mismatches": mismatches,
        "total_layers_mm": total,
        "finished_thickness_mm": su.finished_thickness_mm,
        "copper": copper,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 材料对比
# ---------------------------------------------------------------------------


def material_compare(
    key_a: str,
    key_b: str,
    *,
    structure: str = "microstrip",
    dim: float = 0.21,
    target_z0: float = 50.0,
    t: float = 0.035,
    freq_ghz: float = 1.0,
    w_min: float = 0.05,
    w_max: float = 6.0,
) -> dict:
    """两种板材在相同介质厚度/目标阻抗下的线宽与损耗对比。"""
    out = []
    for key in (key_a, key_b):
        m: Material = get_material(key)
        er = dk_at_freq(m, freq_ghz)
        res = _w_for(structure, target_z0, dim if structure == "microstrip" else None,
                     dim if structure == "stripline" else None, t, er, w_min, w_max)
        if not res.feasible or res.width_mm is None:
            out.append({"material": m.name, "key": m.key, "er_used": round(er, 3),
                        "feasible": False})
            continue
        w = res.width_mm
        if structure == "microstrip":
            eps_eff = microstrip_z0_hammerstad(w, dim, er, t).eps_eff
        else:
            eps_eff = stripline_z0_ipc2141(w, dim, t, er).eps_eff
        lb = loss_breakdown(target_z0, w, eps_eff, m.df, freq_ghz, "std")
        out.append(
            {
                "material": m.name,
                "key": m.key,
                "df": m.df,
                "er_used": round(er, 3),
                "feasible": True,
                "width_mm": round(w, 4),
                "eps_eff": round(eps_eff, 4),
                "total_loss_db_per_in": round(lb.total_db_per_in, 4),
                "delay_ps_per_mm": round(propagation_delay_ps_per_mm(eps_eff), 3),
            }
        )
    return {
        "structure": structure,
        "dim_mm": dim,
        "target_z0_ohm": target_z0,
        "freq_ghz": freq_ghz,
        "rows": out,
        "note": "Er 按频率做了方向性折算；线宽差异全部来自 Dk 差异。损耗含导体与介质，粗糙度按 std。",
    }


def material_advice(key: str, freq_ghz: float) -> dict:
    """某材料在目标频率下是否够用 + 替代方案。"""
    a = advise(key, freq_ghz)
    return a.as_dict()


# ---------------------------------------------------------------------------
# SI 换算
# ---------------------------------------------------------------------------


def bandwidth_from_risetime(risetime_ns: float | None = None,
                            bandwidth_ghz: float | None = None) -> dict:
    """上升时间 ↔ 带宽（0.35 法则）。"""
    if risetime_ns is None and bandwidth_ghz is None:
        raise ValueError("risetime_ns 与 bandwidth_ghz 至少给一个")
    if risetime_ns is not None:
        if risetime_ns <= 0:
            raise ValueError("risetime_ns 必须为正")
        return {
            "risetime_ns": risetime_ns,
            "f_knee_ghz": round(0.35 / risetime_ns, 3),
            "formula": "f_knee(GHz) = 0.35 / tr(ns)，10–90% 上升时间",
        }
    if bandwidth_ghz <= 0:
        raise ValueError("bandwidth_ghz 必须为正")
    return {
        "bandwidth_ghz": bandwidth_ghz,
        "risetime_ns": round(0.35 / bandwidth_ghz, 4),
        "formula": "tr(ns) = 0.35 / f_knee(GHz)",
    }


def reflection_vswr(z0: float, zload: float) -> dict:
    """负载失配：反射系数、VSWR、回波损耗、失配损耗。"""
    if z0 <= 0 or zload <= 0:
        raise ValueError("阻抗必须为正")
    gamma = (zload - z0) / (zload + z0)
    ag = abs(gamma)
    vswr = (1 + ag) / (1 - ag) if ag < 1 else float("inf")
    rl_db = -20 * math.log10(ag) if ag > 1e-12 else float("inf")
    mismatch_loss_db = -10 * math.log10(1 - ag * ag) if ag < 1 else float("inf")
    return {
        "z0_ohm": z0,
        "zload_ohm": zload,
        "reflection_coefficient": round(gamma, 4),
        "vswr": round(vswr, 3) if vswr != float("inf") else "inf",
        "return_loss_db": round(rl_db, 2) if rl_db != float("inf") else "inf",
        "mismatch_loss_db": round(mismatch_loss_db, 3) if mismatch_loss_db != float("inf") else "inf",
    }


def termination_advice(
    z0: float,
    driver_zout: float,
    *,
    topology: str = "series",
    vdd: float | None = None,
    vth: float | None = None,
    zload: float | None = None,
) -> dict:
    """端接建议：串联 / 并联 / Thevenin。"""
    if z0 <= 0:
        raise ValueError("z0 必须为正")
    if topology == "series":
        r = z0 - driver_zout
        return {
            "topology": "series（源端串联）",
            "z0_ohm": z0,
            "driver_zout_ohm": driver_zout,
            "series_resistor_ohm": round(r, 2),
            "advice": (
                "驱动器内阻已 ≥ Z0，无需串联电阻（串了会过分衰减）"
                if r <= 0 else
                f"在驱动器输出串 {r:.1f}Ω，使驱动内阻+串联电阻≈Z0；电阻靠近驱动端放置"
            ),
        }
    if topology == "parallel":
        if zload is None:
            raise ValueError("并联端接需要 zload（接收端输入阻抗）")
        if zload <= z0:
            return {
                "topology": "parallel（终端并联到地）",
                "feasible": False,
                "advice": f"接收端阻抗 {zload}Ω ≤ Z0，并联电阻无正解；改用串联或 Thevenin 端接",
            }
        r = z0 * zload / (zload - z0)
        return {
            "topology": "parallel（终端并联到地）",
            "z0_ohm": z0,
            "zload_ohm": zload,
            "parallel_resistor_ohm": round(r, 2),
            "advice": f"在接收端并联 {r:.1f}Ω 到地，等效负载回到 {z0:.1f}Ω；电阻靠近接收端放置",
        }
    if topology == "thevenin":
        if vdd is None or vth is None:
            raise ValueError("Thevenin 端接需要 vdd 与 vth（目标戴维南等效电压）")
        if not (0 < vth < vdd):
            raise ValueError("要求 0 < vth < vdd")
        r1 = z0 * vdd / vth
        r2 = z0 * vdd / (vdd - vth)
        return {
            "topology": "thevenin（上拉+下拉分压）",
            "r_pullup_ohm": round(r1, 2),
            "r_pulldown_ohm": round(r2, 2),
            "r_parallel_ohm": round(r1 * r2 / (r1 + r2), 2),
            "vth_v": vth,
            "advice": f"上拉 {r1:.1f}Ω 到 {vdd}V、下拉 {r2:.1f}Ω 到地；等效 {z0:.1f}Ω / Vth={vth:.2f}V",
        }
    raise ValueError(f"未知端接拓扑 {topology!r}，可选 series/parallel/thevenin")


def length_matching(
    structure: str,
    width_mm: float,
    dim: float,
    t: float,
    er: float,
    skus_ps: Iterable[float] = (5, 10, 20, 25, 50),
) -> dict:
    """等长匹配换算：各信号层延迟不同，给出目标偏斜对应的长度差。"""
    if structure == "microstrip":
        eps_eff = microstrip_z0_hammerstad(width_mm, dim, er, t).eps_eff
    else:
        eps_eff = stripline_z0_ipc2141(width_mm, dim, t, er).eps_eff
    delay = propagation_delay_ps_per_mm(eps_eff)
    pairs = []
    for ps in skus_ps:
        pairs.append(
            {
                "skew_ps": ps,
                "length_mm": round(ps / delay, 2),
            }
        )
    return {
        "structure": structure,
        "eps_eff": round(eps_eff, 4),
        "delay_ps_per_mm": round(delay, 3),
        "length_diff_table": pairs,
        "note": "同层内等长按此表换算；跨层等长必须先分别按各层延迟换算成时间，不能直接比长度。",
    }


def layer_delay_table(code: str, target_z0: float = 50.0, freq_ghz: float = 1.0) -> dict:
    """整个叠层每层在目标阻抗下的传输延迟、波长。"""
    su = find_stackup(code)
    if su is None:
        raise KeyError(f"未找到叠层 {code}")
    rows = []
    for ordinal in range(1, su.layer_count + 1):
        sp = signal_path(su, ordinal)
        if sp.structure == "unknown":
            continue
        res = _w_for(sp.structure, target_z0, sp.h, sp.b, sp.t, sp.er, 0.05, 8.0)
        w = res.width_mm if res.feasible and res.width_mm else None
        if w is not None:
            if sp.structure == "microstrip":
                eps_eff = microstrip_z0_hammerstad(w, sp.h, sp.er, sp.t).eps_eff
            else:
                eps_eff = stripline_z0_ipc2141(w, sp.b, sp.t, sp.er).eps_eff
            delay = propagation_delay_ps_per_mm(eps_eff)
            qw = quarter_wave_mm(freq_ghz, eps_eff)
        else:
            eps_eff = delay = qw = None
        rows.append(
            {
                "signal_layer": f"L{ordinal}",
                "structure": sp.structure,
                "width_mm": None if w is None else round(w, 4),
                "eps_eff": None if eps_eff is None else round(eps_eff, 4),
                "delay_ps_per_mm": None if delay is None else round(delay, 3),
                "quarter_wave_mm": None if qw is None else round(qw, 2),
            }
        )
    return {
        "code": su.code,
        "target_z0_ohm": target_z0,
        "freq_ghz": freq_ghz,
        "layers": rows,
        "note": "延迟随线宽变化（微带更明显）；表中按目标阻抗对应的线宽计算。",
    }


def current_capacity(
    *,
    current_a: float | None = None,
    delta_t_c: float = 10.0,
    width_mm: float | None = None,
    copper_oz: float = 1.0,
    internal: bool = False,
) -> dict:
    """载流能力（IPC-2221 经验式）。

        A(mil²) = (I / (k·ΔT^0.44))^(1/0.725)，k=0.048（外层）/ 0.024（内层）

    给 current_a 算最小线宽；给 width_mm 算温升。A = 线宽(mil) × 铜厚(mil)。
    """
    k = 0.024 if internal else 0.048
    t_mil = copper_oz * 1.378
    if current_a is not None:
        if current_a <= 0 or delta_t_c <= 0:
            raise ValueError("电流与温升必须为正")
        a_mil2 = (current_a / (k * delta_t_c ** 0.44)) ** (1.0 / 0.725)
        w_mil = a_mil2 / t_mil
        return {
            "model": "IPC-2221 经验式（非 IPC-2152）",
            "current_a": current_a,
            "delta_t_c": delta_t_c,
            "copper_oz": copper_oz,
            "layer": "内层" if internal else "外层",
            "required_area_mil2": round(a_mil2, 2),
            "required_width_mil": round(w_mil, 2),
            "required_width_mm": round(w_mil * 0.0254, 4),
            "note": "经验式未计散热过孔、铜皮面积、相邻层热耦合；关键电源线建议留 1.5–2 倍余量并实测温升。",
        }
    if width_mm is None:
        raise ValueError("current_a 与 width_mm 至少给一个")
    w_mil = width_mm / 0.0254
    a_mil2 = w_mil * t_mil
    i_max = k * a_mil2 ** 0.725 * delta_t_c ** 0.44
    return {
        "model": "IPC-2221 经验式（非 IPC-2152）",
        "width_mm": width_mm,
        "copper_oz": copper_oz,
        "layer": "内层" if internal else "外层",
        "area_mil2": round(a_mil2, 2),
        "max_current_a_at_delta_t": round(i_max, 3),
        "delta_t_c": delta_t_c,
        "note": "经验式未计散热过孔、铜皮面积、相邻层热耦合；关键电源线建议留 1.5–2 倍余量并实测温升。",
    }


# ---------------------------------------------------------------------------
# DFM 换算
# ---------------------------------------------------------------------------

_LEN_TO_MM = {
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "um": 0.001,
    "mil": 0.0254,
    "inch": 25.4,
    "in": 25.4,
}


def unit_convert(value: float, from_unit: str, to_unit: str) -> dict:
    """长度单位换算：mm / cm / m / um / mil / inch。"""
    f = from_unit.lower()
    t = to_unit.lower()
    if f not in _LEN_TO_MM or t not in _LEN_TO_MM:
        raise ValueError(f"支持的单位：{', '.join(sorted(set(_LEN_TO_MM)))}")
    mm = value * _LEN_TO_MM[f]
    out = mm / _LEN_TO_MM[t]
    return {
        "input": f"{value} {from_unit}",
        "result": round(out, 6),
        "result_unit": to_unit,
    }


def copper_thickness(oz: float) -> dict:
    """铜箔重量 ↔ 厚度换算。1oz = 35μm = 1.378mil。"""
    if oz <= 0:
        raise ValueError("oz 必须为正")
    um = oz * 35.0
    return {
        "oz": oz,
        "thickness_um": round(um, 1),
        "thickness_mm": round(um / 1000.0, 4),
        "thickness_mil": round(oz * 1.378, 3),
        "note": "外层电镀后会比基铜厚 0.5–1oz 左右；阻抗计算用的是最终成品铜厚。",
    }


def etch_profile(
    top_width_mm: float,
    copper_t_mm: float = 0.035,
    etch_factor: float = 2.5,
) -> dict:
    """蚀刻梯形截面估算：顶宽、底宽、平均宽度（用于阻抗取有效线宽）。

    定义：etch_factor = 铜厚 / 单侧侧蚀量。
    底宽 = 顶宽 − 2×铜厚/etch_factor。etch_factor 常见 2–3.5，默认 2.5。
    """
    if top_width_mm <= 0 or copper_t_mm <= 0 or etch_factor <= 0:
        raise ValueError("顶宽、铜厚、蚀刻因子必须为正")
    undercut = copper_t_mm / etch_factor
    bottom = top_width_mm - 2 * undercut
    avg = top_width_mm - undercut
    warnings = []
    if bottom <= 0:
        warnings.append(
            f"底宽 {bottom:.4f}mm ≤ 0：线宽小于两侧侧蚀之和，实际会蚀断；需加宽或换更薄铜"
        )
    return {
        "top_width_mm": round(top_width_mm, 4),
        "copper_t_mm": round(copper_t_mm, 4),
        "etch_factor": etch_factor,
        "undercut_per_side_mm": round(undercut, 4),
        "bottom_width_mm": round(bottom, 4),
        "effective_avg_width_mm": round(avg, 4),
        "warnings": warnings,
        "note": "侧蚀量按 etch_factor 估算，实际随药水/线宽/铜厚变化；阻抗计算建议用平均线宽。",
    }


def aspect_ratio(drill_mm: float, thickness_mm: float) -> dict:
    """过孔纵横比（板厚 / 钻孔直径）与工艺档位。"""
    if drill_mm <= 0 or thickness_mm <= 0:
        raise ValueError("钻孔与板厚必须为正")
    ar = thickness_mm / drill_mm
    if ar <= 8:
        band = "常规工艺可做（AR ≤ 8）"
    elif ar <= 10:
        band = "偏紧（8 < AR ≤ 10）：确认板厂能力与孔铜厚度"
    else:
        band = "高纵横比（AR > 10）：需 HDI/特殊沉铜工艺，普通厂不接"
    return {
        "drill_mm": drill_mm,
        "board_thickness_mm": thickness_mm,
        "aspect_ratio": round(ar, 2),
        "process_band": band,
        "note": "按通孔全板厚计算；盲埋孔按对应介质层厚算。",
    }
