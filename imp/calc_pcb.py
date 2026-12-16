"""元件编码 / 叠层派生 / DFM / 传输线派生 / 机械（注册前缀 comp_ / dfm_ / tl_ / stack_ / mech_）。"""

from __future__ import annotations

import math
from typing import Any

from .calclib import b, i, n, reg, s
from .materials import dk_at_freq, get as get_material, advise
from .models import microstrip_z0_hammerstad, stripline_z0_ipc2141
from .stackup import ALL_STACKUPS, find_stackup

pi = math.pi
sqrt = math.sqrt
log10 = math.log10
exp = math.exp
EPS0 = 8.8541878128e-12
C0 = 299792458.0
T25_K = 298.15


# ===========================================================================
# E 系列标准阻值
# ===========================================================================

_E6 = [1.0, 1.5, 2.2, 3.3, 4.7, 6.8]
_E12 = [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2]
_E24 = [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1]
_E48 = [1.00, 1.05, 1.10, 1.15, 1.21, 1.27, 1.33, 1.40, 1.47, 1.54, 1.62, 1.69, 1.78, 1.87, 1.96,
        2.05, 2.15, 2.21, 2.32, 2.43, 2.55, 2.67, 2.80, 2.94, 3.01, 3.09, 3.24, 3.40, 3.57, 3.74,
        3.92, 4.12, 4.32, 4.53, 4.75, 4.99, 5.23, 5.49, 5.76, 6.04, 6.34, 6.65, 6.98, 7.32, 7.68,
        8.06, 8.45, 8.87]
_E96 = [1.00, 1.02, 1.05, 1.07, 1.10, 1.13, 1.15, 1.18, 1.21, 1.24, 1.27, 1.30, 1.33, 1.37, 1.40,
        1.43, 1.47, 1.50, 1.54, 1.58, 1.62, 1.65, 1.69, 1.74, 1.78, 1.82, 1.87, 1.91, 1.96, 2.00,
        2.05, 2.10, 2.15, 2.21, 2.26, 2.32, 2.37, 2.43, 2.49, 2.55, 2.61, 2.67, 2.74, 2.80, 2.87,
        2.94, 3.01, 3.09, 3.16, 3.24, 3.32, 3.40, 3.48, 3.57, 3.65, 3.74, 3.83, 3.92, 4.02, 4.12,
        4.22, 4.32, 4.42, 4.53, 4.64, 4.75, 4.87, 4.99, 5.11, 5.23, 5.36, 5.49, 5.62, 5.76, 5.90,
        6.04, 6.19, 6.34, 6.49, 6.65, 6.81, 6.98, 7.15, 7.32, 7.50, 7.68, 7.87, 8.06, 8.25, 8.45,
        8.66, 8.87, 9.09, 9.31, 9.53, 9.76]

for _name, _series in (("e6", _E6), ("e12", _E12), ("e24", _E24), ("e48", _E48), ("e96", _E96)):
    reg(f"comp_{_name}_values", f"{_name.upper()} 标准基准值（1.0–9.76，实际阻值=基准×10^n）。",
        (lambda ser: lambda: {"values": ser})(_series))


def _nearest(series: list[float], value: float) -> float:
    if value <= 0:
        raise ValueError("标称值必须为正")
    decade = math.floor(log10(value))
    base = 10.0 ** decade
    cands = [x * base for x in series] + [10.0 * base]
    best = min(cands, key=lambda x: abs(math.log(x / value)))
    return float(f"{best:.6g}")


for _name, _series in (("e6", _E6), ("e12", _E12), ("e24", _E24), ("e48", _E48), ("e96", _E96)):
    reg(f"comp_nearest_{_name}", f"在 {_name.upper()} 系列里找最接近的标准阻值。",
        (lambda ser: lambda value: {"nearest_ohm": _nearest(ser, value)})(_series),
        n("目标阻值 Ω", 1000.0))

# ---------------------------------------------------------------------------
# 编码解码
# ---------------------------------------------------------------------------

_COLOR_DIGIT = {"black": 0, "brown": 1, "red": 2, "orange": 3, "yellow": 4, "green": 5,
                "blue": 6, "violet": 7, "grey": 8, "gray": 8, "white": 9}
_COLOR_MULT = {"black": 0, "brown": 1, "red": 2, "orange": 3, "yellow": 4, "green": 5,
               "blue": 6, "violet": 7, "grey": 8, "gray": 8, "white": 9, "gold": -1, "silver": -2}
_COLOR_TOL = {"brown": 1.0, "red": 2.0, "green": 0.5, "blue": 0.25, "violet": 0.1,
              "grey": 0.05, "gray": 0.05, "gold": 5.0, "silver": 10.0}


def _color_decode(code: str) -> dict:
    import re

    parts = [p for p in re.split(r"[\s,\-/]+", code.strip().lower()) if p]
    if len(parts) not in (3, 4, 5):
        raise ValueError("色环数量应为 3/4/5（如 'brown black red gold'）")
    for p in parts:
        if p not in _COLOR_DIGIT and p not in _COLOR_MULT:
            raise ValueError(f"未知色环 {p!r}")
    if len(parts) == 3:
        digit_cols, mult_col, tol = parts, parts[2], None
        digit_cols = parts[:2]
    elif len(parts) == 4:
        digit_cols, mult_col, tol = parts[:2], parts[2], parts[3]
    else:
        digit_cols, mult_col, tol = parts[:3], parts[3], parts[4]
    for p in digit_cols:
        if p not in _COLOR_DIGIT:
            raise ValueError(f"{p!r} 不是有效数字色环")
    if mult_col not in _COLOR_MULT:
        raise ValueError(f"{mult_col!r} 不是有效倍率色环")
    digits = int("".join(str(_COLOR_DIGIT[c]) for c in digit_cols))
    value = digits * (10.0 ** _COLOR_MULT[mult_col])
    tol_pct = _COLOR_TOL.get(tol) if tol else None
    return {"resistance_ohm": float(f"{value:.6g}"),
            "tolerance_pct": tol_pct if tol_pct is not None else "未标注",
            "bands": len(parts)}


reg("comp_resistor_color_decode", "四/五色环电阻解码（颜色名用空格分隔，如 brown black red gold）。",
    _color_decode, s("色环序列", "brown black red gold"))


def _smd_code(code: str) -> float:
    c = code.strip().upper().replace(" ", "")
    if "R" in c:
        c = c.replace("R", ".")
        return float(c)
    if "K" in c or "M" in c:
        raise ValueError("仅支持数字/R 记法（如 103、1002、R47）")
    if len(c) == 3:
        return float(int(c[:2]) * 10 ** int(c[2]))
    if len(c) == 4:
        return float(int(c[:3]) * 10 ** int(c[3]))
    raise ValueError("SMD 码应为 3 或 4 位（如 103/1002/R47）")


reg("comp_resistor_smd_code_decode", "贴片电阻丝印码解码：103→10kΩ、1002→100kΩ、R47→0.47Ω。",
    lambda code: {"resistance_ohm": _smd_code(code), "code": code}, s("丝印码", "103"))


def _cap_code(code: str) -> dict:
    c = code.strip().upper().replace(" ", "")
    letters = [ch for ch in c if ch.isalpha() and ch != "R"]
    digits = "".join(ch for ch in c if ch.isdigit() or ch == "R")
    if "R" in digits:
        pf = float(digits.replace("R", "."))
    elif len(digits) == 3:
        pf = float(int(digits[:2]) * 10 ** int(digits[2]))
    else:
        raise ValueError("电容码应为 3 位（104）或 R 记法（4R7）")
    return {"capacitance_pf": pf, "capacitance_nf": float(f"{pf / 1000:.6g}"),
            "capacitance_uf": float(f"{pf / 1e6:.6g}"),
            "suffix_letters": "".join(letters) or None}


reg("comp_capacitor_code_decode", "贴片电容三位码解码：104→100nF（单位 pF）。",
    _cap_code, s("丝印码", "104"))

reg("comp_inductor_code_decode", "贴片电感丝印码解码（单位 μH）：100→10μH、R47→0.47μH。",
    lambda code: {"inductance_uh": _smd_code(code), "inductance_nh": _smd_code(code) * 1000,
                  "code": code}, s("丝印码", "100"))

# ---------------------------------------------------------------------------
# 线规 / 封装 / 晶体 / 热敏
# ---------------------------------------------------------------------------


def _awg_d(gauge: float) -> float:
    return 0.127 * 92 ** ((36 - gauge) / 39)


reg("comp_awg_diameter", "AWG 线规到铜线直径：d=0.127·92^((36−n)/39) mm。",
    lambda gauge: {"diameter_mm": round(_awg_d(gauge), 4), "gauge": gauge}, n("AWG 号数（00 记作 −1，000 记作 −2）", 24.0))
reg("comp_awg_area", "AWG 线规到截面积（mm²）。",
    lambda gauge: {"area_mm2": round(pi / 4 * _awg_d(gauge) ** 2, 5)}, n("AWG 号数", 24.0))


def _awg_r(gauge: float, temp_c: float) -> float:
    d = _awg_d(gauge) / 1000.0
    area = pi / 4 * d * d
    rho = 1.68e-8 * (1 + 0.00393 * (temp_c - 20.0))
    return rho / area


reg("comp_awg_resistance_per_m", "AWG 铜线直流电阻（Ω/m，含温度修正）。",
    lambda gauge, temp_c: {"ohm_per_m": round(_awg_r(gauge, temp_c), 5),
                           "ohm_per_ft": round(_awg_r(gauge, temp_c) * 0.3048, 5)},
    n("AWG 号数", 24.0), n("温度 °C", 20.0))

reg("comp_awg_from_diameter", "由铜线直径（mm）反推 AWG 号数。",
    lambda diameter_mm: {"gauge": round(36 - 39 * log10(diameter_mm / 0.127) / log10(92), 3)},
    n("直径 mm", 0.511))

_SMD_CHIPS = {
    "0201": {"imperial": "0201", "metric": "0603", "l_mm": 0.6, "w_mm": 0.3, "power_w": 0.05},
    "0402": {"imperial": "0402", "metric": "1005", "l_mm": 1.0, "w_mm": 0.5, "power_w": 0.0625},
    "0603": {"imperial": "0603", "metric": "1608", "l_mm": 1.6, "w_mm": 0.8, "power_w": 0.1},
    "0805": {"imperial": "0805", "metric": "2012", "l_mm": 2.0, "w_mm": 1.25, "power_w": 0.125},
    "1206": {"imperial": "1206", "metric": "3216", "l_mm": 3.2, "w_mm": 1.6, "power_w": 0.25},
    "1210": {"imperial": "1210", "metric": "3225", "l_mm": 3.2, "w_mm": 2.5, "power_w": 0.5},
    "1812": {"imperial": "1812", "metric": "4532", "l_mm": 4.5, "w_mm": 3.2, "power_w": 0.5},
    "2010": {"imperial": "2010", "metric": "5025", "l_mm": 5.0, "w_mm": 2.5, "power_w": 0.75},
    "2512": {"imperial": "2512", "metric": "6332", "l_mm": 6.3, "w_mm": 3.2, "power_w": 1.0},
}


def _chip(code: str) -> dict:
    key = code.strip().upper()
    if key not in _SMD_CHIPS:
        raise ValueError(f"未收录封装 {key!r}，可选：{', '.join(_SMD_CHIPS)}")
    d = dict(_SMD_CHIPS[key])
    d["note"] = "英制码为常见叫法；典型尺寸与功率为通用值，具体以器件手册为准"
    return d


reg("comp_smd_chip_size", "贴片阻容英制封装（0201–2512）到尺寸与典型功率。",
    _chip, s("封装英制码", "0603", enum=list(_SMD_CHIPS)))

reg("comp_crystal_load_caps", "晶体负载电容匹配：C1=C2=2·(CL−Cstray) pF。",
    lambda cl_pf, c_stray_pf: {"c1_pf": round(2 * (cl_pf - c_stray_pf), 2),
                               "c2_pf": round(2 * (cl_pf - c_stray_pf), 2)},
    n("标称负载电容 CL pF", 12.0), n("杂散电容 Cstray pF", 2.0))

reg("comp_crystal_ppm_hz", "晶体频偏 ppm 转 Hz：Δf=f·ppm·1e−6。",
    lambda f_nom_hz, ppm: round(f_nom_hz * ppm * 1e-6, 4), n("标称频率 Hz", 25e6), n("频偏 ppm", 20.0))

reg("comp_ntc_r_at_t", "NTC 热敏电阻在温度 T 的阻值：R=R25·exp(B(1/T−1/298.15))。",
    lambda r25, b_const, temp_c: round(r25 * exp(b_const * (1 / (temp_c + 273.15) - 1 / T25_K)), 2),
    n("25°C 阻值 Ω", 10000.0), n("B 值 K", 3950.0), n("温度 °C", 25.0))


def _ntc_temp(r25, b_const, r):
    inv_t = 1 / T25_K + math.log(r / r25) / b_const
    return round(1 / inv_t - 273.15, 2)


reg("comp_ntc_temp_from_r", "NTC 由当前阻值反推温度（°C）。",
    _ntc_temp, n("25°C 阻值 Ω", 10000.0), n("B 值 K", 3950.0), n("当前阻值 Ω", 10000.0))
reg("comp_ntc_beta", "由两点阻值-温度求 B 值：B=ln(R1/R2)/(1/T1−1/T2)。",
    lambda r1, t1_c, r2, t2_c: round(
        math.log(r1 / r2) / (1 / (t1_c + 273.15) - 1 / (t2_c + 273.15)), 1),
    n("R1 Ω", 10000.0), n("T1 °C", 25.0), n("R2 Ω", 3600.0), n("T2 °C", 50.0))

reg("comp_awg_bundle_area", "多根并绕/并线总截面积：n·A。",
    lambda gauge, n_parallel: {"area_mm2": round(n_parallel * pi / 4 * _awg_d(gauge) ** 2, 4)},
    n("AWG 号数", 24.0), i("并根数", 2))

_IFACE = {
    "usb2_hs": {"diff_ohm": 90, "diff_tol_pct": 15, "se_ohm": 45, "note": "USB 2.0 高速 D+/D−"},
    "usb3_gen1": {"diff_ohm": 90, "diff_tol_pct": 10, "se_ohm": 45, "note": "USB 3.x Gen1 SuperSpeed 对"},
    "usb3_gen2": {"diff_ohm": 90, "diff_tol_pct": 10, "se_ohm": 45, "note": "USB 3.2 Gen2 10Gbps 对"},
    "hdmi": {"diff_ohm": 100, "diff_tol_pct": 15, "se_ohm": 50, "note": "HDMI TMDS 差分对"},
    "pcie": {"diff_ohm": 85, "diff_tol_pct": 15, "se_ohm": 42.5, "note": "PCIe 常用 85Ω 差分（部分规范/板厂用 100Ω）"},
    "sata": {"diff_ohm": 100, "diff_tol_pct": 15, "se_ohm": 50, "note": "SATA 差分对"},
    "ethernet_mdi": {"diff_ohm": 100, "diff_tol_pct": 15, "se_ohm": 50, "note": "100/1000BASE-T MDI 差分对"},
    "lvds": {"diff_ohm": 100, "diff_tol_pct": 10, "se_ohm": 50, "note": "LVDS 常见 100Ω"},
    "mipi_dphy": {"diff_ohm": 100, "diff_tol_pct": 10, "se_ohm": 50, "note": "MIPI D-PHY 差分（HS 对常见 100Ω）"},
    "can": {"diff_ohm": 120, "diff_tol_pct": 10, "se_ohm": 60, "note": "CAN 总线特征阻抗约 120Ω，两端各接 120Ω 终端"},
    "rs485": {"diff_ohm": 120, "diff_tol_pct": 10, "se_ohm": 60, "note": "RS-485 双绞线约 120Ω，终端电阻 120Ω"},
    "video_75": {"diff_ohm": None, "se_ohm": 75, "note": "模拟视频/同轴 75Ω 单端"},
    "rf_50": {"diff_ohm": None, "se_ohm": 50, "note": "通用 RF 50Ω 单端"},
}


def _iface(interface: str) -> dict:
    k = interface.strip().lower()
    if k not in _IFACE:
        raise ValueError(f"未收录接口 {interface!r}，可选：{', '.join(_IFACE)}")
    d = dict(_IFACE[k])
    d["interface"] = k
    d["disclaimer"] = "接口目标阻抗为常见设计目标，最终以对应协议规范与板厂/芯片原厂要求为准"
    return d


reg("comp_iface_spec", "常见高速接口的阻抗设计目标（差分/单端/容差）。",
    _iface, s("接口名", "usb2_hs", enum=list(_IFACE)))

# ===========================================================================
# DFM / 拼板 / 钢网 / 环宽
# ===========================================================================


def _panel_fit(board_w, board_h, panel_w, panel_h, margin, gutter, allow_rotate):
    if min(board_w, board_h, panel_w, panel_h) <= 0:
        raise ValueError("尺寸必须为正")
    if margin < 0 or gutter < 0:
        raise ValueError("margin/gutter 不能为负")

    def place(bw, bh):
        usable_w = panel_w - 2 * margin
        usable_h = panel_h - 2 * margin
        nw = int((usable_w + gutter) // (bw + gutter)) if usable_w >= bw else 0
        nh = int((usable_h + gutter) // (bh + gutter)) if usable_h >= bh else 0
        return max(nw, 0), max(nh, 0)

    nw, nh = place(board_w, board_h)
    best = (nw * nh, "0°", nw, nh)
    if allow_rotate:
        nw2, nh2 = place(board_h, board_w)
        if nw2 * nh2 > best[0]:
            best = (nw2 * nh2, "90°", nw2, nh2)
    count, orient, cw, ch = best
    util = count * board_w * board_h / (panel_w * panel_h) * 100 if count else 0.0
    return {
        "count": count,
        "orientation": orient,
        "boards_per_row": cw,
        "boards_per_col": ch,
        "panel_utilization_pct": round(util, 2),
        "note": "规则矩形阵列；未计工艺边、V-Cut/邮票孔间距、异形板和装配留边",
    }


reg("dfm_panel_fit", "拼板排布：给定板尺寸/面板尺寸/边距/间距，最多能拼几块及利用率。",
    _panel_fit,
    n("单板宽 mm", 50.0), n("单板高 mm", 40.0), n("面板宽 mm", 300.0), n("面板高 mm", 200.0),
    n("边距 mm", 10.0), n("板间距 gutters mm", 3.0), b("允许旋转 90°", True))

reg("dfm_panel_utilization", "拼板面积利用率：n×板面积/面板面积。",
    lambda board_w, board_h, count, panel_w, panel_h: round(
        count * board_w * board_h / (panel_w * panel_h) * 100, 2),
    n("单板宽 mm", 50.0), n("单板高 mm", 40.0), i("拼板数量", 12), n("面板宽 mm", 300.0), n("面板高 mm", 200.0))

reg("dfm_panel_row_count", "单方向每行可放板数：floor((可用长+gutter)/(板长+gutter))。",
    lambda board_w, panel_w, margin, gutter: int((panel_w - 2 * margin + gutter) // (board_w + gutter)),
    n("板长 mm", 50.0), n("面板长 mm", 300.0), n("边距 mm", 10.0), n("间距 mm", 3.0))

reg("dfm_board_area", "单板面积（cm² / in²）。",
    lambda board_w, board_h: {
        "area_cm2": round(board_w * board_h / 100, 3),
        "area_in2": round(board_w * board_h / 645.16, 4),
    }, n("板宽 mm", 50.0), n("板高 mm", 40.0))

reg("dfm_annular_ring", "过孔环宽：Ring=(焊盘直径−钻孔直径)/2，并对照最小环宽（默认 0.13mm 仅供参考）。",
    lambda pad_mm, drill_mm, min_ring_mm: {
        "annular_ring_mm": round((pad_mm - drill_mm) / 2, 4),
        "ok": (pad_mm - drill_mm) / 2 >= min_ring_mm,
        "min_ring_mm": min_ring_mm,
    }, n("焊盘直径 mm", 0.6), n("钻孔直径 mm", 0.3), n("最小环宽要求 mm", 0.13))

reg("dfm_min_pad", "满足最小环宽的最小焊盘直径：P=drill+2·ring。",
    lambda drill_mm, min_ring_mm: round(drill_mm + 2 * min_ring_mm, 4),
    n("钻孔直径 mm", 0.3), n("最小环宽 mm", 0.13))

reg("dfm_hole_to_hole_gap", "孔到孔边缘间距：gap=中心距−(d1+d2)/2，并判断是否 ≥ 下限。",
    lambda center_mm, d1_mm, d2_mm, min_gap_mm: {
        "edge_gap_mm": round(center_mm - (d1_mm + d2_mm) / 2, 4),
        "ok": center_mm - (d1_mm + d2_mm) / 2 >= min_gap_mm,
    }, n("两孔中心距 mm", 0.8), n("孔径1 mm", 0.3), n("孔径2 mm", 0.3), n("最小孔边间距 mm", 0.254))

reg("dfm_hole_to_board_edge", "孔中心到板边距离 → 孔边到板边净距。",
    lambda center_to_edge_mm, hole_d_mm: round(center_to_edge_mm - hole_d_mm / 2, 4),
    n("孔中心到板边 mm", 1.0), n("孔径 mm", 0.3))

reg("dfm_solder_mask_dam", "焊盘间阻焊桥宽度：pitch−pad−2·expansion，并判断 ≥ 下限。",
    lambda pitch_mm, pad_w_mm, expansion_mm, min_dam_mm: {
        "dam_width_mm": round(pitch_mm - pad_w_mm - 2 * expansion_mm, 4),
        "ok": pitch_mm - pad_w_mm - 2 * expansion_mm >= min_dam_mm,
        "note": "阻焊桥过窄时板厂常会去除（NSMD 连桥）",
    }, n("引脚中心距 pitch mm", 0.5), n("焊盘宽 mm", 0.3), n("阻焊开窗单边外扩 mm", 0.05), n("最小阻焊桥 mm", 0.1))

reg("dfm_pad_gap", "相邻焊盘边缘间距：gap=pitch−pad_width。",
    lambda pitch_mm, pad_w_mm: round(pitch_mm - pad_w_mm, 4), n("中心距 mm", 0.5), n("焊盘宽 mm", 0.3))

reg("dfm_stencil_area_ratio", "钢网矩形开孔面积比：AR=W·L/(2(W+L)·t)，工艺经验下限约 0.66。",
    lambda aperture_w_mm, aperture_l_mm, stencil_t_mm: {
        "area_ratio": round(aperture_w_mm * aperture_l_mm / (2 * (aperture_w_mm + aperture_l_mm) * stencil_t_mm), 4),
        "rule_of_thumb_ok": aperture_w_mm * aperture_l_mm / (2 * (aperture_w_mm + aperture_l_mm) * stencil_t_mm) >= 0.66,
    }, n("开孔宽 mm", 0.3), n("开孔长 mm", 0.8), n("钢网厚 mm", 0.12))

reg("dfm_stencil_area_ratio_circle", "钢网圆形开孔面积比：AR=d/(4t)。",
    lambda dia_mm, stencil_t_mm: round(dia_mm / (4 * stencil_t_mm), 4),
    n("开孔直径 mm", 0.3), n("钢网厚 mm", 0.12))

reg("dfm_stencil_aperture_width", "反求达到目标面积比的最小开孔宽度：W=2R·L·t/(L−2R·t)。",
    lambda min_ratio, aperture_l_mm, stencil_t_mm: round(
        2 * min_ratio * aperture_l_mm * stencil_t_mm / (aperture_l_mm - 2 * min_ratio * stencil_t_mm), 4),
    n("目标面积比", 0.66), n("开孔长 mm", 0.8), n("钢网厚 mm", 0.12))

reg("dfm_solder_paste_volume", "钢网开孔锡膏体积估算：V=W·L·t·释放系数。",
    lambda aperture_w_mm, aperture_l_mm, stencil_t_mm, release: round(
        aperture_w_mm * aperture_l_mm * stencil_t_mm * release, 6),
    n("开孔宽 mm", 0.3), n("开孔长 mm", 0.8), n("钢网厚 mm", 0.12), n("释放系数（0–1）", 0.8))

reg("dfm_min_drill_for_ar", "满足最大纵横比的最小钻孔：d=板厚/ARmax。",
    lambda thickness_mm, max_ar: round(thickness_mm / max_ar, 4),
    n("板厚 mm", 1.6), n("允许最大纵横比", 8.0))

reg("dfm_max_thickness_for_ar", "给定钻孔允许的最大板厚：T=d·ARmax。",
    lambda drill_mm, max_ar: round(drill_mm * max_ar, 4),
    n("钻孔直径 mm", 0.3), n("允许最大纵横比", 8.0))

reg("dfm_via_count_for_current", "按单孔载流估算所需过孔数（向上取整）。",
    lambda total_a, per_via_a: math.ceil(total_a / per_via_a),
    n("总电流 A", 2.0), n("单孔允许电流 A（按工艺/温升取值）", 1.0))

reg("dfm_board_aspect", "板长宽比：长边/短边（细长板影响加工与翘曲）。",
    lambda l_mm, w_mm: round(max(l_mm, w_mm) / min(l_mm, w_mm), 3),
    n("长 mm", 100.0), n("宽 mm", 50.0))

reg("dfm_silk_gap_ok", "丝印到焊盘间距判断（默认下限 0.15mm 仅作参考）。",
    lambda clearance_mm, min_mm: {"ok": clearance_mm >= min_mm, "margin_mm": round(clearance_mm - min_mm, 4)},
    n("实测间距 mm", 0.2), n("工艺下限 mm", 0.15))

reg("dfm_copper_edge_gap_ok", "铜到板边距离判断（默认下限 0.3mm 仅作参考）。",
    lambda clearance_mm, min_mm: {"ok": clearance_mm >= min_mm, "margin_mm": round(clearance_mm - min_mm, 4)},
    n("铜到板边 mm", 0.4), n("工艺下限 mm", 0.3))

reg("mech_board_weight", "PCB 重量估算：面积(cm²)×厚(cm)×密度(FR-4 约 1.85 g/cm³)。",
    lambda area_cm2, thickness_mm, density_g_cm3: round(
        area_cm2 * (thickness_mm / 10) * density_g_cm3, 3),
    n("板面积 cm²", 100.0), n("板厚 mm", 1.6), n("密度 g/cm³", 1.85))

_SCREW_CLEAR = {"M2": (2.2, 2.4), "M2.5": (2.7, 2.9), "M3": (3.2, 3.4),
                "M4": (4.3, 4.5), "M5": (5.3, 5.5), "M6": (6.4, 6.6)}


def _screw(size: str) -> dict:
    k = size.strip().upper()
    if k not in _SCREW_CLEAR:
        raise ValueError(f"未收录螺钉 {size!r}，可选：{', '.join(_SCREW_CLEAR)}")
    tight, loose = _SCREW_CLEAR[k]
    return {"screw": k, "clearance_tight_mm": tight, "clearance_loose_mm": loose,
            "note": "安装孔直径需大于螺钉公称直径；tight 为精密配合，loose 便于装配"}


reg("mech_screw_clearance", "公制螺钉对应的 PCB 过孔直径参考（M2–M6，紧配/松配）。",
    _screw, s("螺钉规格", "M3", enum=list(_SCREW_CLEAR)))

# ===========================================================================
# 传输线派生
# ===========================================================================


def _z_micro(w, h, t, er):
    return microstrip_z0_hammerstad(w, h, er, t).z0


def _z_strip(w, b, t, er):
    return stripline_z0_ipc2141(w, b, t, er).z0


def _central(f, x, ratio=0.01):
    dx = x * ratio
    return (f(x + dx) - f(x - dx)) / (2 * dx)


reg("tl_lc_per_length", "由 Z0 与延迟求单位长度 L/C：L=Z0·td，C=td/Z0。",
    lambda z0, delay_ps_per_mm: {
        "l_nh_per_mm": round(z0 * delay_ps_per_mm * 1e-3, 5),
        "c_pf_per_mm": round(delay_ps_per_mm / z0, 5),
    }, n("特征阻抗 Ω", 50.0), n("单位长度延迟 ps/mm", 6.1))

reg("tl_z0_from_lc", "由单位长度 L/C 求特征阻抗：Z0=√(L/C)。",
    lambda l_nh_per_mm, c_pf_per_mm: round(sqrt(l_nh_per_mm / c_pf_per_mm * 1000), 3),
    n("L nH/mm", 0.305), n("C pF/mm", 0.122))

reg("tl_delay_from_lc", "由单位长度 L/C 求延迟：td=√(LC)（ps/mm）。",
    lambda l_nh_per_mm, c_pf_per_mm: round(
        sqrt(l_nh_per_mm * 1e-6 * c_pf_per_mm * 1e-9) * 1e9, 5),
    n("L nH/mm", 0.305), n("C pF/mm", 0.122))

reg("tl_eps_from_delay", "由延迟（ps/mm）反求有效介电常数：εeff=(c·td)²。",
    lambda delay_ps_per_mm: round((0.299792458 * delay_ps_per_mm) ** 2, 4),
    n("延迟 ps/mm", 6.1))

reg("tl_delay_from_eps", "由有效介电常数求延迟：td=√εeff/c（ps/mm）。",
    lambda eps_eff: round(3.335640952 * sqrt(eps_eff), 4), n("有效介电常数", 3.4))

reg("tl_velocity_factor", "速度因子 VF=1/√εeff。",
    lambda eps_eff: round(1 / sqrt(eps_eff), 4), n("有效介电常数", 3.4))

reg("tl_propagation_speed", "传播速度：v=c/√εeff（m/s 与 mm/ps）。",
    lambda eps_eff: {"m_per_s": round(C0 / sqrt(eps_eff), 1),
                     "mm_per_ps": round(0.299792458 / sqrt(eps_eff), 5)},
    n("有效介电常数", 3.4))

reg("tl_wavelength_mm", "线内波长：λ=c/(f·√εeff)。",
    lambda f_hz, eps_eff: round(C0 / (f_hz * sqrt(eps_eff)) * 1000, 3),
    n("频率 Hz", 1e9), n("有效介电常数", 3.4))

reg("tl_quarter_wave_mm", "四分之一波长线长：λ/4。",
    lambda f_hz, eps_eff: round(C0 / (f_hz * sqrt(eps_eff)) * 1000 / 4, 3),
    n("频率 Hz", 1e9), n("有效介电常数", 3.4))

reg("tl_length_for_delay", "达到指定延迟所需长度：L=td·c/√εeff。",
    lambda delay_ps, eps_eff: round(delay_ps / (3.335640952 * sqrt(eps_eff)), 3),
    n("延迟 ps", 100.0), n("有效介电常数", 3.4))

reg("tl_delay_for_length", "给定长度与 εeff 的传播延迟（ps）。",
    lambda length_mm, eps_eff: round(length_mm * 3.335640952 * sqrt(eps_eff), 3),
    n("长度 mm", 100.0), n("有效介电常数", 3.4))

reg("tl_dk_from_vf", "由速度因子反求 Dk：Dk=1/VF²。",
    lambda vf: round(1 / (vf * vf), 4), n("速度因子（0–1）", 0.5))

reg("tl_zdiff_from_zse_k", "差分阻抗（弱耦合近似）：Zdiff=2·Zse·(1−k)。",
    lambda z_se, k: round(2 * z_se * (1 - k), 3), n("单端阻抗 Ω", 50.0), n("耦合系数 k（0–1）", 0.1))

reg("tl_zse_from_zdiff_k", "由差分目标与耦合系数反推单端：Zse=Zdiff/(2(1−k))。",
    lambda zdiff, k: round(zdiff / (2 * (1 - k)), 3), n("差分阻抗 Ω", 100.0), n("耦合系数 k（<1）", 0.1))

reg("tl_coupling_k", "由奇偶模阻抗求耦合系数：k=(Zeven−Zodd)/(Zeven+Zodd)。",
    lambda zodd, zeven: round((zeven - zodd) / (zeven + zodd), 4),
    n("奇模阻抗 Ω", 42.0), n("偶模阻抗 Ω", 55.0))

reg("tl_step_gamma", "阻抗阶跃反射系数：Γ=(Z2−Z1)/(Z2+Z1)。",
    lambda z1, z2: round((z2 - z1) / (z2 + z1), 4), n("前段阻抗 Ω", 50.0), n("后段阻抗 Ω", 75.0))

reg("tl_step_tau", "阻抗阶跃透射系数：τ=2Z2/(Z1+Z2)。",
    lambda z1, z2: round(2 * z2 / (z1 + z2), 4), n("前段阻抗 Ω", 50.0), n("后段阻抗 Ω", 75.0))


def _ms_dz_dh(w, h, t, er):
    return round(_central(lambda hh: _z_micro(w, hh, t, er), h), 3)


reg("tl_microstrip_dz_dh", "微带阻抗对介质厚的灵敏度 dZ/dh（Ω/mm，中心差分 1%）。",
    _ms_dz_dh, n("线宽 mm", 0.3), n("介质厚 mm", 0.2), n("铜厚 mm", 0.035), n("Er", 4.4))


def _ms_dz_dw(w, h, t, er):
    return round(_central(lambda ww: _z_micro(ww, h, t, er), w), 3)


reg("tl_microstrip_dz_dw", "微带阻抗对线宽的灵敏度 dZ/dw（Ω/mm）。",
    _ms_dz_dw, n("线宽 mm", 0.3), n("介质厚 mm", 0.2), n("铜厚 mm", 0.035), n("Er", 4.4))


def _ms_dz_der(w, h, t, er):
    return round(_central(lambda ee: _z_micro(w, h, t, ee), er), 3)


reg("tl_microstrip_dz_der", "微带阻抗对 Er 的灵敏度 dZ/dEr（Ω per 1Er）。",
    _ms_dz_der, n("线宽 mm", 0.3), n("介质厚 mm", 0.2), n("铜厚 mm", 0.035), n("Er", 4.4))


def _sl_dz_db(w, b, t, er):
    return round(_central(lambda bb: _z_strip(w, bb, t, er), b), 3)


reg("tl_stripline_dz_db", "带状线阻抗对参考面间距的灵敏度 dZ/db（Ω/mm）。",
    _sl_dz_db, n("线宽 mm", 0.25), n("间距 b mm", 1.0), n("铜厚 mm", 0.035), n("Er", 4.4))


def _sl_dz_dw(w, b, t, er):
    return round(_central(lambda ww: _z_strip(ww, b, t, er), w), 3)


reg("tl_stripline_dz_dw", "带状线阻抗对线宽的灵敏度 dZ/dw（Ω/mm）。",
    _sl_dz_dw, n("线宽 mm", 0.25), n("间距 b mm", 1.0), n("铜厚 mm", 0.035), n("Er", 4.4))


def _sl_dz_der(w, b, t, er):
    return round(_central(lambda ee: _z_strip(w, b, t, ee), er), 3)


reg("tl_stripline_dz_der", "带状线阻抗对 Er 的灵敏度 dZ/dEr。",
    _sl_dz_der, n("线宽 mm", 0.25), n("间距 b mm", 1.0), n("铜厚 mm", 0.035), n("Er", 4.4))


def _ms_sens(w, h, t, er):
    z0 = _z_micro(w, h, t, er)
    out = {}
    for key, fn in (("w", lambda s: _z_micro(w * s, h, t, er)),
                    ("h", lambda s: _z_micro(w, h * s, t, er)),
                    ("t", lambda s: _z_micro(w, h, t * s, er)),
                    ("er", lambda s: _z_micro(w, h, t, er * s))):
        out[key] = round((fn(1.01) - fn(0.99)) / (0.02 * z0) * 100, 4)
    return {"pct_z_per_pct_param": out, "z0_ohm": round(z0, 3)}


reg("tl_microstrip_sensitivity", "微带线参数 ±1% 各自引起的阻抗 % 变化（w/h/t/er）。",
    _ms_sens, n("线宽 mm", 0.3), n("介质厚 mm", 0.2), n("铜厚 mm", 0.035), n("Er", 4.4))


def _sl_sens(w, b, t, er):
    z0 = _z_strip(w, b, t, er)
    out = {}
    for key, fn in (("w", lambda s: _z_strip(w * s, b, t, er)),
                    ("b", lambda s: _z_strip(w, b * s, t, er)),
                    ("t", lambda s: _z_strip(w, b, t * s, er)),
                    ("er", lambda s: _z_strip(w, b, t, er * s))):
        out[key] = round((fn(1.01) - fn(0.99)) / (0.02 * z0) * 100, 4)
    return {"pct_z_per_pct_param": out, "z0_ohm": round(z0, 3)}


reg("tl_stripline_sensitivity", "带状线参数 ±1% 各自引起的阻抗 % 变化（w/b/t/er）。",
    _sl_sens, n("线宽 mm", 0.25), n("间距 b mm", 1.0), n("铜厚 mm", 0.035), n("Er", 4.4))


def _ms_corners(w, h, t, er, tol_pct):
    f = tol_pct / 100.0
    zs = []
    for sw in (-1, 1):
        for sh in (-1, 1):
            for st in (-1, 1):
                for se in (-1, 1):
                    zs.append(_z_micro(w * (1 + sw * f), h * (1 + sh * f), t * (1 + st * f), er * (1 + se * f)))
    nom = _z_micro(w, h, t, er)
    return {"z0_nominal": round(nom, 3), "z0_min": round(min(zs), 3), "z0_max": round(max(zs), 3),
            "spread_pct": round((max(zs) - min(zs)) / nom * 100, 2),
            "note": "16 个极值角（w/h/t/er 各自 ±tol% 全组合），未计相关性"}


reg("tl_microstrip_corners", "微带线工艺角最坏情况：w/h/t/er 各 ±tol% 的 16 组合阻抗范围。",
    _ms_corners, n("线宽 mm", 0.3), n("介质厚 mm", 0.2), n("铜厚 mm", 0.035), n("Er", 4.4),
    n("各参数公差 ±%", 5.0))


def _sl_corners(w, b, t, er, tol_pct):
    f = tol_pct / 100.0
    zs = []
    for sw in (-1, 1):
        for sb in (-1, 1):
            for st in (-1, 1):
                for se in (-1, 1):
                    zs.append(_z_strip(w * (1 + sw * f), b * (1 + sb * f), t * (1 + st * f), er * (1 + se * f)))
    nom = _z_strip(w, b, t, er)
    return {"z0_nominal": round(nom, 3), "z0_min": round(min(zs), 3), "z0_max": round(max(zs), 3),
            "spread_pct": round((max(zs) - min(zs)) / nom * 100, 2)}


reg("tl_stripline_corners", "带状线工艺角最坏情况：w/b/t/er 各 ±tol% 的 16 组合阻抗范围。",
    _sl_corners, n("线宽 mm", 0.25), n("间距 b mm", 1.0), n("铜厚 mm", 0.035), n("Er", 4.4),
    n("各参数公差 ±%", 5.0))

reg("tl_microstrip_eps_eff", "微带线有效介电常数（Hammerstad-Jensen，含铜厚）。",
    lambda w, h, t, er: round(microstrip_z0_hammerstad(w, h, er, t).eps_eff, 4),
    n("线宽 mm", 0.3), n("介质厚 mm", 0.2), n("铜厚 mm", 0.035), n("Er", 4.4))

reg("tl_plane_capacitance", "平行板/电源地平面电容：C=ε0·εr·A/d（pF）。",
    lambda er, d_mm, area_cm2: round(
        EPS0 * er * (area_cm2 * 1e-4) / (d_mm / 1000) * 1e12, 3),
    n("介电常数 Er", 4.4), n("介质厚度 mm", 0.2), n("面积 cm²", 100.0))


reg("tl_cpw_eps_eff", "CPW 有效介电常数（半无限厚基板近似）：(εr+1)/2。",
    lambda er: round((er + 1) / 2, 4), n("Er", 4.4))

# ===========================================================================
# 叠层派生统计
# ===========================================================================


def _need(code: str):
    su = find_stackup(code)
    if su is None:
        raise ValueError(f"未找到叠层 {code}")
    return su


reg("stack_total_copper", "某叠层铜层总厚度及占标称板厚比例。",
    lambda code: _stack_copper(code), s("叠层编号", "JLC04161H-7628"))


def _stack_copper(code):  # placeholder replaced below (defined after use is fine)
    su = _need(code)
    cu = sum(l.thickness_mm for l in su.layers if l.is_copper)
    return {"code": su.code, "copper_total_mm": round(cu, 4),
            "share_of_total_pct": round(cu / su.total_thickness_mm * 100, 2)}


def _stack_diel(code):
    su = _need(code)
    d = sum(l.thickness_mm for l in su.layers if not l.is_copper)
    return {"code": su.code, "dielectric_total_mm": round(d, 4),
            "share_of_total_pct": round(d / su.total_thickness_mm * 100, 2)}


reg("stack_total_dielectric", "某叠层介质层总厚度及占比。", _stack_diel, s("叠层编号", "JLC04161H-7628"))


def _stack_oz(code):
    su = _need(code)
    return {"code": su.code,
            "copper_oz": [round(l.thickness_mm / 0.035, 2) for l in su.layers if l.is_copper]}


reg("stack_copper_oz_list", "某叠层各铜层折算 oz 列表（自上而下）。", _stack_oz,
    s("叠层编号", "JLC04161H-7628"))


def _stack_sym(code):
    su = _need(code)
    n_l = len(su.layers)
    bad = []
    for idx in range(n_l // 2):
        a, c = su.layers[idx], su.layers[n_l - 1 - idx]
        if (a.is_copper != c.is_copper or abs(a.thickness_mm - c.thickness_mm) > 2e-4
                or (a.er is None) != (c.er is None)
                or (a.er is not None and abs(a.er - c.er) > 0.05)):
            bad.append([idx, n_l - 1 - idx])
    return {"code": su.code, "is_symmetric": not bad, "mismatched_pairs": bad}


reg("stack_is_symmetric", "某叠层上下是否镜像对称（厚度/材料/Er 逐对比较）。", _stack_sym,
    s("叠层编号", "JLC04161H-7628"))


def _stack_diel_extreme(code, pick):
    su = _need(code)
    diel = [l for l in su.layers if not l.is_copper]
    if not diel:
        raise ValueError("该叠层没有介质层")
    layer = pick(diel, key=lambda x: x.thickness_mm)
    return {"code": su.code, "thickness_mm": round(layer.thickness_mm, 5),
            "material": layer.material, "er": layer.er}


reg("stack_thinnest_dielectric", "某叠层最薄的介质层厚度与材料。",
    lambda code: _stack_diel_extreme(code, min), s("叠层编号", "JLC04161H-7628"))
reg("stack_thickest_dielectric", "某叠层最厚的介质层厚度与材料。",
    lambda code: _stack_diel_extreme(code, max), s("叠层编号", "JLC04161H-7628"))

reg("stack_count_by_layers", "叠层库里指定层数（4 或 6 等）的套数。",
    lambda layer_count: sum(1 for st in ALL_STACKUPS if st.layer_count == layer_count),
    i("层数", 4))


def _stack_extremes():
    thin = min(ALL_STACKUPS, key=lambda st: st.finished_thickness_mm)
    thick = max(ALL_STACKUPS, key=lambda st: st.finished_thickness_mm)
    return {"thinnest": {"code": thin.code, "finished_mm": thin.finished_thickness_mm, "layers": thin.layer_count},
            "thickest": {"code": thick.code, "finished_mm": thick.finished_thickness_mm, "layers": thick.layer_count},
            "count": len(ALL_STACKUPS)}


reg("stack_extremes", "叠层库中成品最薄/最厚的叠层及总套数。", _stack_extremes)


def _stack_ratio(code):
    su = _need(code)
    c = _stack_copper(code)["copper_total_mm"]
    return {"code": su.code,
            "dielectric_to_copper": round((su.total_thickness_mm - c) / c, 3)}


reg("stack_dielectric_to_copper_ratio", "某叠层介质总厚与铜总厚之比。", _stack_ratio,
    s("叠层编号", "JLC04161H-7628"))


def _stack_cmp(a, b):
    sa, sb = _need(a), _need(b)
    return {"a": sa.code, "b": sb.code,
            "finished_mm_a": sa.finished_thickness_mm, "finished_mm_b": sb.finished_thickness_mm,
            "diff_mm": round(sb.finished_thickness_mm - sa.finished_thickness_mm, 4)}




def _stack_codes():
    groups: dict[int, list[str]] = {}
    for st in ALL_STACKUPS:
        groups.setdefault(st.layer_count, []).append(st.code)
    return {str(k): v for k, v in sorted(groups.items())}


reg("stack_codes_grouped", "叠层库全部编号按层数分组。", _stack_codes)


def _mat_dk(key, freq_ghz):
    m = get_material(key)
    return {"material": m.name, "key": m.key, "dk_at_freq": round(dk_at_freq(m, freq_ghz), 4),
            "freq_ghz": freq_ghz, "note": "按方向性频率折算，不是厂商实测曲线"}


reg("mat_dk_at_freq", "某材料的 Dk 在指定频率下的折算值。", _mat_dk,
    s("材料 key", "fr4"), n("频率 GHz", 1.0))


def _mat_advice(key, freq_ghz):
    a = advise(key, freq_ghz)
    return {"material": a.material.name, "freq_ghz": freq_ghz, "verdict": a.verdict,
            "reason": a.reason, "alternative": a.alternative}


