"""射频/匹配/无源网络计算（注册前缀 rf_ / pass_）。"""

from __future__ import annotations

import math

from .calclib import an, n, reg

pi = math.pi
sqrt = math.sqrt
atan = math.atan
log10 = math.log10
exp = math.exp
log = math.log


# ---------------------------------------------------------------------------
# 反射 / VSWR / 回波损耗
# ---------------------------------------------------------------------------

reg("rf_vswr_to_gamma", "电压驻波比转反射系数模值：Γ=(VSWR−1)/(VSWR+1)。",
    lambda vswr: round((vswr - 1) / (vswr + 1), 5), n("驻波比 VSWR（≥1）"))


def _gamma_to_vswr(g):
    g = abs(g)
    if g >= 1:
        raise ValueError("反射系数模必须 < 1")
    return round((1 + g) / (1 - g), 4)


reg("rf_gamma_to_vswr", "反射系数模值转驻波比。", _gamma_to_vswr, n("反射系数模 |Γ|"))

reg("rf_return_loss_to_gamma", "回波损耗 dB 转反射系数模值：|Γ|=10^(−RL/20)。",
    lambda rl_db: round(10 ** (-rl_db / 20), 6), n("回波损耗 dB"))


def _gamma_to_rl(g):
    g = abs(g)
    if g <= 0:
        return {"return_loss_db": "inf"}
    return round(-20 * log10(g), 3)


reg("rf_gamma_to_return_loss", "反射系数模值转回波损耗 dB。", _gamma_to_rl, n("反射系数模 |Γ|"))

reg("rf_vswr_to_return_loss", "驻波比转回波损耗 dB。",
    lambda vswr: _gamma_to_rl((vswr - 1) / (vswr + 1)), n("驻波比 VSWR"))

reg("rf_return_loss_to_vswr", "回波损耗 dB 转驻波比。",
    lambda rl_db: _gamma_to_vswr(10 ** (-rl_db / 20)), n("回波损耗 dB"))

reg("rf_gamma_to_mismatch_loss", "反射系数模值转失配损耗 dB：−10·log10(1−|Γ|²)。",
    lambda g: round(-10 * log10(max(1e-15, 1 - abs(g) ** 2)), 4), n("反射系数模 |Γ|（<1）", 0.2))

reg("rf_vswr_to_mismatch_loss", "驻波比转失配损耗 dB。",
    lambda vswr: round(-10 * log10(max(1e-15, 1 - ((vswr - 1) / (vswr + 1)) ** 2)), 4),
    n("驻波比 VSWR", 1.5))


def _ml_to_vswr(ml_db):
    p = 1 - 10 ** (-ml_db / 10)
    if p <= 0 or p >= 1:
        raise ValueError("失配损耗超出 (0, ∞) 可换算区间")
    g = sqrt(p)
    return {"vswr": round((1 + g) / (1 - g), 4), "gamma": round(g, 5)}


reg("rf_mismatch_loss_to_vswr", "失配损耗 dB 转驻波比与 |Γ|。", _ml_to_vswr, n("失配损耗 dB"))

reg("rf_zload_to_gamma", "负载阻抗（纯阻）转反射系数：(ZL−Z0)/(ZL+Z0)。",
    lambda z0, zload: round((zload - z0) / (zload + z0), 5), n("系统阻抗 Z0 Ω"), n("负载阻抗 Ω"))


def _gamma_to_zload(z0, gamma):
    if abs(gamma) >= 1:
        raise ValueError("|Γ| 必须 < 1")
    return {"zload_ohm": round(z0 * (1 + gamma) / (1 - gamma), 3)}


reg("rf_gamma_to_zload", "反射系数（实数）与 Z0 反推负载阻抗。", _gamma_to_zload,
    n("系统阻抗 Z0 Ω", 50.0), n("反射系数 Γ", 0.2))

# ---------------------------------------------------------------------------
# 匹配网络 / 衰减器 / 变压器
# ---------------------------------------------------------------------------


def _l_match(r_high, r_low, f_hz, lowpass: bool):
    if r_high <= 0 or r_low <= 0 or f_hz <= 0:
        raise ValueError("电阻与频率必须为正")
    if r_high < r_low:
        raise ValueError("要求 r_high ≥ r_low（高阻侧接并联元件）")
    q = sqrt(max(0.0, r_high / r_low - 1))
    if lowpass:
        c_shunt = q / r_high / (2 * pi * f_hz)
        l_series = q * r_low / (2 * pi * f_hz)
        return {
            "topology": "高阻侧并联 C + 串联 L 到低阻侧（低通）",
            "q": round(q, 4),
            "shunt_c_pf": round(c_shunt * 1e12, 3),
            "series_l_nh": round(l_series * 1e9, 3),
        }
    l_shunt = r_high / (q * 2 * pi * f_hz) if q > 0 else float("inf")
    c_series = 1 / (q * r_low * 2 * pi * f_hz) if q > 0 else float("inf")
    return {
        "topology": "高阻侧并联 L + 串联 C 到低阻侧（高通）",
        "q": round(q, 4),
        "shunt_l_nh": "inf" if q == 0 else round(l_shunt * 1e9, 3),
        "series_c_pf": "inf" if q == 0 else round(c_series * 1e12, 3),
    }


reg("rf_l_match_lowpass", "L 型低通匹配（高阻→低阻）：给定 f 输出并联 C 与串联 L。",
    lambda r_high, r_low, f_hz: _l_match(r_high, r_low, f_hz, True),
    n("高阻侧电阻 Ω"), n("低阻侧电阻 Ω"), n("频率 Hz", 1e9))


def _pi_att(att_db, z0):
    if att_db <= 0 or z0 <= 0:
        raise ValueError("衰减量、Z0 必须为正")
    k = 10 ** (att_db / 20)
    return {
        "topology": "Pi：两端并联到地 + 中间串联",
        "shunt_ohm": round(z0 * (k + 1) / (k - 1), 3),
        "series_ohm": round(z0 * (k * k - 1) / (2 * k), 3),
        "k": round(k, 4),
    }


def _tee_att(att_db, z0):
    if att_db <= 0 or z0 <= 0:
        raise ValueError("衰减量、Z0 必须为正")
    k = 10 ** (att_db / 20)
    return {
        "topology": "T：两端串联 + 中间并联到地",
        "series_ohm": round(z0 * (k - 1) / (k + 1), 3),
        "shunt_ohm": round(2 * k * z0 / (k * k - 1), 3),
        "k": round(k, 4),
    }


reg("rf_pi_attenuator", "电阻 Pi 衰减器（匹配 50Ω/任意 Z0）：给衰减量 dB 求三只电阻。",
    _pi_att, n("衰减量 dB"), n("系统阻抗 Ω", 50.0))

reg("rf_tee_attenuator", "电阻 T 衰减器：给衰减量 dB 求三只电阻。",
    _tee_att, n("衰减量 dB"), n("系统阻抗 Ω", 50.0))

reg("rf_l_match_highpass", "L 型高通匹配（高阻→低阻）：输出并联 L 与串联 C。",
    lambda r_high, r_low, f_hz: _l_match(r_high, r_low, f_hz, False),
    n("高阻侧电阻 Ω"), n("低阻侧电阻 Ω"), n("频率 Hz", 1e9))

reg("rf_quarter_wave_transformer", "四分之一波长阻抗变换器特性阻抗：Zt=√(Z0·ZL)。",
    lambda z0, zl: round(sqrt(z0 * zl), 3), n("源阻抗 Ω", 50.0), n("负载阻抗 Ω", 75.0))

reg("rf_transformer_turns_ratio", "变压器匝比：Np/Ns=√(Zp/Zs)。",
    lambda zp, zs: round(sqrt(zp / zs), 4), n("初级阻抗 Ω"), n("次级阻抗 Ω"))


# ---------------------------------------------------------------------------
# 滤波器 / 谐振 / 电抗元件
# ---------------------------------------------------------------------------

reg("rf_rc_lowpass_cutoff", "一阶 RC 低通 −3dB 截止频率：f=1/(2πRC)。",
    lambda r, c: round(1 / (2 * pi * r * c), 2), n("电阻 Ω"), n("电容 F"))

reg("rf_rc_highpass_cutoff", "一阶 RC 高通 −3dB 截止频率（同式 1/(2πRC)）。",
    lambda r, c: round(1 / (2 * pi * r * c), 2), n("电阻 Ω"), n("电容 F"))

reg("rf_rl_cutoff", "一阶 RL 截止频率：f=R/(2πL)。",
    lambda r, l: round(r / (2 * pi * l), 2), n("电阻 Ω"), n("电感 H"))

reg("rf_rl_highpass_cutoff", "一阶 RL 高通截止频率（同式 R/(2πL)）。",
    lambda r, l: round(r / (2 * pi * l), 2), n("电阻 Ω"), n("电感 H"))

reg("rf_lc_resonance", "LC 谐振频率：f=1/(2π√(LC))。",
    lambda l, c: round(1 / (2 * pi * sqrt(l * c)), 2), n("电感 H"), n("电容 F"))

reg("rf_l_for_resonance", "给定谐振频率与电容求电感：L=1/((2πf)²C)。",
    lambda f_hz, c: 1 / ((2 * pi * f_hz) ** 2 * c), n("频率 Hz"), n("电容 F"))

reg("rf_c_for_resonance", "给定谐振频率与电感求电容：C=1/((2πf)²L)。",
    lambda f_hz, l: 1 / ((2 * pi * f_hz) ** 2 * l), n("频率 Hz"), n("电感 H"))

reg("rf_bandpass_bw", "谐振回路带宽：BW=f0/Q。",
    lambda f0_hz, q: round(f0_hz / q, 2), n("中心频率 Hz"), n("品质因数 Q"))
reg("rf_bandpass_q", "由中心频率与带宽反求 Q：Q=f0/BW。",
    lambda f0_hz, bw_hz: round(f0_hz / bw_hz, 3), n("中心频率 Hz"), n("带宽 Hz"))


def _butter_order(pass_hz, stop_hz, att_db):
    if pass_hz <= 0 or stop_hz <= pass_hz or att_db <= 0:
        raise ValueError("要求 0 < pass_hz < stop_hz 且 att_db > 0")
    n_real = log10(10 ** (att_db / 10) - 1) / (2 * log10(stop_hz / pass_hz))
    return {
        "order": math.ceil(n_real),
        "order_continuous": round(n_real, 3),
        "note": "Butterworth 幅度平方 1/(1+(f/fc)^{2n}) 反解，取整到下一阶",
    }


reg("rf_butterworth_order", "Butterworth 低通所需阶数：给定通带 fc 与阻带衰减。",
    _butter_order, n("通带截止 Hz"), n("阻带频率 Hz"), n("阻带衰减 dB"))


def _cheby_order(pass_hz, stop_hz, att_db, ripple_db):
    if pass_hz <= 0 or stop_hz <= pass_hz or att_db <= ripple_db or ripple_db <= 0:
        raise ValueError("要求 0<pass_hz<stop_hz 且 att_db > ripple_db > 0")
    eps2 = 10 ** (ripple_db / 10) - 1
    x = math.acosh(sqrt((10 ** (att_db / 10) - 1) / eps2)) / math.acosh(stop_hz / pass_hz)
    return {"order": math.ceil(x), "order_continuous": round(x, 3)}


reg("rf_chebyshev_order", "Chebyshev I 型低通阶数估算（给定波纹与阻带衰减）。",
    _cheby_order, n("通带截止 Hz"), n("阻带频率 Hz"), n("阻带衰减 dB"), n("通带波纹 dB", 0.5))

reg("rf_xl_inductor", "电感感抗：XL=2πfL。",
    lambda f_hz, l: round(2 * pi * f_hz * l, 4), n("频率 Hz"), n("电感 H"))

reg("rf_xc_capacitor", "电容容抗模值：XC=1/(2πfC)。",
    lambda f_hz, c: round(1 / (2 * pi * f_hz * c), 4), n("频率 Hz"), n("电容 F"))

reg("rf_inductance_from_xl", "由目标感抗反求电感：L=XL/(2πf)。",
    lambda f_hz, xl: xl / (2 * pi * f_hz), n("频率 Hz"), n("感抗 Ω"))
reg("rf_capacitance_from_xc", "由目标容抗反求电容：C=1/(2πf·XC)。",
    lambda f_hz, xc: 1 / (2 * pi * f_hz * xc), n("频率 Hz"), n("容抗 Ω"))

reg("rf_inductor_q", "电感品质因数：Q=2πfL/ESR。",
    lambda f_hz, l, esr: round(2 * pi * f_hz * l / esr, 2), n("频率 Hz"), n("电感 H"), n("ESR Ω"))

reg("rf_cap_esr_from_df", "由损耗角正切求电容 ESR：ESR=Df/(2πfC)。",
    lambda df, c, f_hz: round(df / (2 * pi * f_hz * c), 5), n("损耗角正切 Df"), n("电容 F"), n("频率 Hz"))

reg("rf_cap_srf", "电容自谐振频率：SRF=1/(2π√(ESL·C))。",
    lambda l_esl, c: round(1 / (2 * pi * sqrt(l_esl * c)), 2), n("ESL H"), n("电容 F"))


def _series_rlc(r, l, c, f_hz):
    if f_hz <= 0:
        raise ValueError("频率必须为正")
    w = 2 * pi * f_hz
    x = w * l - 1 / (w * c)
    return {
        "real_ohm": round(r, 4),
        "imag_ohm": round(x, 4),
        "magnitude_ohm": round(sqrt(r * r + x * x), 4),
        "phase_deg": round(math.degrees(atan(x / r)) if r else 90.0, 3),
    }


reg("rf_series_rlc_impedance", "串联 RLC 阻抗（实部/虚部/模/相位）。",
    _series_rlc, n("电阻 Ω"), n("电感 H"), n("电容 F"), n("频率 Hz"))


def _series_rl(r, l, f_hz):
    x = 2 * pi * f_hz * l
    return {"real_ohm": round(r, 4), "imag_ohm": round(x, 4),
            "magnitude_ohm": round(sqrt(r * r + x * x), 4),
            "phase_deg": round(math.degrees(atan(x / r)) if r else 90.0, 4)}


reg("rf_series_rl_impedance", "串联 RL 阻抗：Z=R+j2πfL。",
    _series_rl, n("电阻 Ω"), n("电感 H"), n("频率 Hz"))


def _series_rc(r, c, f_hz):
    x = -1 / (2 * pi * f_hz * c)
    return {"real_ohm": round(r, 4), "imag_ohm": round(x, 4),
            "magnitude_ohm": round(sqrt(r * r + x * x), 4),
            "phase_deg": round(math.degrees(atan(x / r)) if r else -90.0, 4)}


reg("rf_series_rc_impedance", "串联 RC 阻抗：Z=R−j/(2πfC)。",
    _series_rc, n("电阻 Ω"), n("电容 F"), n("频率 Hz"))


def _cap_branch(esr, l_esl, c, f_hz):
    w = 2 * pi * f_hz
    x = w * l_esl - 1 / (w * c)
    return {"real_ohm": round(esr, 5), "imag_ohm": round(x, 5),
            "magnitude_ohm": round(sqrt(esr * esr + x * x), 5)}


reg("rf_cap_branch_impedance", "电容实际支路阻抗（ESR + ESL + C 串联）：给 f 求 Z。",
    _cap_branch, n("ESR Ω"), n("ESL H"), n("电容 F"), n("频率 Hz"))

reg("rf_antenna_monopole_length", "四分之一波长单极子天线长度：L=λ·VF/4。",
    lambda f_hz, vf: round(299792458.0 / f_hz * vf / 4 * 1000, 2),
    n("频率 Hz"), n("速度因子（PCB 走线取约 0.5–0.8）", 1.0))

reg("rf_antenna_dipole_length", "半波偶极子天线长度：L=λ·VF/2。",
    lambda f_hz, vf: round(299792458.0 / f_hz * vf / 2 * 1000, 2),
    n("频率 Hz"), n("速度因子", 1.0))


# ---------------------------------------------------------------------------
# 无源组合与 RC / RL 暂态
# ---------------------------------------------------------------------------

reg("pass_series_resistance", "多个电阻串联：R=ΣR。",
    lambda r_values: round(sum(r_values), 4), an("电阻列表 Ω", [1.0, 2.0]))
reg("pass_parallel_resistance", "多个电阻并联：1/R=Σ1/Ri。",
    lambda r_values: round(1 / sum(1 / x for x in r_values), 4), an("电阻列表 Ω", [100.0, 100.0]))
reg("pass_series_capacitance", "多个电容串联：1/C=Σ1/Ci。",
    lambda c_values: 1 / sum(1 / x for x in c_values), an("电容列表 F", [1e-6, 1e-6]))
reg("pass_parallel_capacitance", "多个电容并联：C=ΣC。",
    lambda c_values: sum(c_values), an("电容列表 F", [1e-6, 1e-6]))
reg("pass_series_inductance", "多个电感串联（无互感）：L=ΣL。",
    lambda l_values: sum(l_values), an("电感列表 H", [1e-6, 1e-6]))
reg("pass_parallel_inductance", "多个电感并联（无互感）：1/L=Σ1/Li。",
    lambda l_values: 1 / sum(1 / x for x in l_values), an("电感列表 H", [1e-6, 1e-6]))

reg("pass_voltage_divider", "电阻分压：Vout=Vin·Rbot/(Rtop+Rbot)，并给出电流与总功耗。",
    lambda vin, r_top, r_bot: {
        "vout_v": round(vin * r_bot / (r_top + r_bot), 4),
        "current_ma": round(vin / (r_top + r_bot) * 1000, 4),
        "power_mw": round(vin * vin / (r_top + r_bot) * 1000, 4),
    }, n("输入电压 V"), n("上臂电阻 Ω"), n("下臂电阻 Ω"))

reg("pass_divider_r_bottom", "分压器：给定 Vin/Vout/Rtop 求 Rbottom。",
    lambda vin, vout, r_top: round(r_top * vout / (vin - vout), 3),
    n("输入电压 V"), n("目标输出电压 V"), n("上臂电阻 Ω"))

reg("pass_divider_r_top", "分压器：给定 Vin/Vout/Rbottom 求 Rtop。",
    lambda vin, vout, r_bottom: round(r_bottom * (vin - vout) / vout, 3),
    n("输入电压 V"), n("目标输出电压 V"), n("下臂电阻 Ω"))

reg("pass_current_sense_resistor", "电流采样电阻：R=Vsense/Imax。",
    lambda i_max, v_sense: round(v_sense / i_max, 5), n("最大电流 A"), n("满量程采样电压 V"))
reg("pass_sense_voltage", "采样电阻压降：V=I·R。",
    lambda r, i: round(r * i, 5), n("电阻 Ω"), n("电流 A"))

reg("pass_resistor_power_v", "电阻功率：P=V²/R。",
    lambda v, r: round(v * v / r, 5), n("电压 V"), n("电阻 Ω"))
reg("pass_resistor_power_i", "电阻功率：P=I²R。",
    lambda i, r: round(i * i * r, 5), n("电流 A"), n("电阻 Ω"))

reg("pass_rc_time_constant", "RC 时间常数：τ=RC。",
    lambda r, c: round(r * c, 9), n("电阻 Ω"), n("电容 F"))
reg("pass_rl_time_constant", "RL 时间常数：τ=L/R（秒）。",
    lambda r, l: round(l / r, 9), n("电阻 Ω"), n("电感 H"))

reg("pass_cap_charge_voltage", "电容充电：V(t)=Vs(1−e^(−t/RC))。",
    lambda vs, r, c, t: round(vs * (1 - exp(-t / (r * c))), 4),
    n("电源电压 V"), n("电阻 Ω"), n("电容 F"), n("时间 s"))
reg("pass_cap_discharge_voltage", "电容放电：V(t)=V0·e^(−t/RC)。",
    lambda v0, r, c, t: round(v0 * exp(-t / (r * c)), 4),
    n("初始电压 V"), n("电阻 Ω"), n("电容 F"), n("时间 s"))
reg("pass_cap_time_to_voltage", "电容充到目标电压所需时间：t=−RC·ln(1−Vt/Vs)。",
    lambda vs, r, c, target_v: round(-r * c * log(1 - target_v / vs), 6),
    n("电源电压 V"), n("电阻 Ω"), n("电容 F"), n("目标电压 V"))

reg("pass_rc_settling_time", "RC 充电到指定百分比所需时间：t=−RC·ln(1−p/100)。",
    lambda r, c, pct: round(-r * c * log(1 - pct / 100), 6),
    n("电阻 Ω"), n("电容 F"), n("目标百分比 %（如 95）"))
reg("pass_rl_settling_time", "RL 电流上升到指定百分比的时间：t=−(L/R)·ln(1−p/100)。",
    lambda r, l, pct: round(-l / r * log(1 - pct / 100), 6),
    n("电阻 Ω"), n("电感 H"), n("目标百分比 %（如 95）"))

reg("pass_rc_charged_pct", "RC 充电 t 秒后达到电源电压的百分比。",
    lambda r, c, t: round((1 - exp(-t / (r * c))) * 100, 3),
    n("电阻 Ω"), n("电容 F"), n("时间 s"))
reg("pass_rc_50pct_delay", "RC 充到 50% 的延迟：0.6931·RC。",
    lambda r, c: round(math.log(2) * r * c, 6), n("电阻 Ω"), n("电容 F"))
reg("pass_rc_10_90_delay", "RC 上升时间（10%→90%）：2.1972·RC。",
    lambda r, c: round(math.log(9) * r * c, 6), n("电阻 Ω"), n("电容 F"))
reg("pass_rl_50pct_delay", "RL 电流到 50% 的延迟：0.6931·L/R。",
    lambda r, l: round(math.log(2) * l / r, 6), n("电阻 Ω"), n("电感 H"))
reg("pass_rl_10_90_delay", "RL 电流上升时间（10%→90%）：2.1972·L/R。",
    lambda r, l: round(math.log(9) * l / r, 6), n("电阻 Ω"), n("电感 H"))
reg("pass_rc_phase_deg", "一阶 RC 低通相位（滞后，度）：−atan(2πfRC)。",
    lambda r, c, f_hz: round(-math.degrees(atan(2 * pi * f_hz * r * c)), 3),
    n("电阻 Ω"), n("电容 F"), n("频率 Hz"))
reg("pass_rl_phase_deg", "一阶 RL 阻抗相位（超前，度）：atan(2πfL/R)。",
    lambda r, l, f_hz: round(math.degrees(atan(2 * pi * f_hz * l / r)), 3),
    n("电阻 Ω"), n("电感 H"), n("频率 Hz"))

reg("pass_cap_energy", "电容储能：E=½CV²。",
    lambda c, v: round(0.5 * c * v * v, 8), n("电容 F"), n("电压 V"))
reg("pass_inductor_energy", "电感储能：E=½LI²。",
    lambda l, i: round(0.5 * l * i * i, 8), n("电感 H"), n("电流 A"))
reg("pass_inductor_voltage", "电感电压：V=L·di/dt。",
    lambda l, di_dt: round(l * di_dt, 5), n("电感 H"), n("电流变化率 A/s"))
reg("pass_cap_current", "电容电流：I=C·dv/dt。",
    lambda c, dv_dt: round(c * dv_dt, 8), n("电容 F"), n("电压变化率 V/s"))
reg("pass_cap_charge_from_current", "恒流充电压升：ΔV=I·t/C。",
    lambda c, i, t: round(i * t / c, 4), n("电容 F"), n("电流 A"), n("时间 s"))
reg("pass_inductor_current_ramp", "恒压加电感电流上升：ΔI=V·t/L。",
    lambda v, l, t: round(v * t / l, 4), n("电压 V"), n("电感 H"), n("时间 s"))

reg("pass_led_resistor", "LED 限流电阻：R=(Vs−Vf)/I，并给出电阻功耗。",
    lambda vs, vf, i_led: {
        "resistor_ohm": round((vs - vf) / i_led, 2),
        "resistor_power_mw": round((vs - vf) * i_led * 1000, 3),
    }, n("电源电压 V"), n("LED 正向压降 V"), n("LED 电流 A"))

reg("pass_zener_resistor", "稳压管限流电阻：R=(Vin−Vz)/(Iz+IL) 及功耗。",
    lambda vin, vz, iz, il: {
        "resistor_ohm": round((vin - vz) / (iz + il), 2),
        "resistor_power_mw": round((vin - vz) * (iz + il) * 1000, 3),
    }, n("输入电压 V"), n("稳压值 V"), n("稳压管最小电流 A"), n("负载电流 A"))

reg("pass_resistor_temp", "电阻温度修正：R=R25·(1+TCR·(T−25))。",
    lambda r0, temp_c, tcr_ppm: round(r0 * (1 + tcr_ppm * 1e-6 * (temp_c - 25)), 5),
    n("25°C 阻值 Ω"), n("温度 °C"), n("温度系数 ppm/°C", 100.0))

reg("pass_voltage_drop", "欧姆定律压降：V=I·R。",
    lambda r, i: round(r * i, 5), n("电阻 Ω"), n("电流 A"))
reg("pass_power_vi", "功率：P=V·I。",
    lambda v, i: round(v * i, 5), n("电压 V"), n("电流 A"))
reg("pass_current_from_power", "由功率与电压求电流：I=P/V。",
    lambda p, v: round(p / v, 5), n("功率 W"), n("电压 V"))


def _parallel_rc_z(r, c, f_hz):
    w = 2 * pi * f_hz
    mag = r / sqrt(1 + (w * r * c) ** 2)
    return {"magnitude_ohm": round(mag, 4),
            "phase_deg": round(-math.degrees(atan(w * r * c)), 3)}


reg("pass_parallel_rc_z", "并联 RC 阻抗模与相位。",
    _parallel_rc_z, n("电阻 Ω"), n("电容 F"), n("频率 Hz"))


def _series_lc_z(l, c, f_hz):
    w = 2 * pi * f_hz
    return {"reactance_ohm": round(w * l - 1 / (w * c), 4)}


def _parallel_lc_z(l, c, f_hz):
    w = 2 * pi * f_hz
    denom = 1 - w * w * l * c
    if abs(denom) < 1e-15:
        raise ValueError("处于并联谐振点，阻抗为无穷大")
    return {"reactance_ohm": round(w * l / denom, 4)}


reg("pass_series_lc_impedance", "串联 LC 净电抗：X=2πfL−1/(2πfC)。",
    _series_lc_z, n("电感 H"), n("电容 F"), n("频率 Hz"))
reg("pass_parallel_lc_impedance", "并联 LC 净电抗：X=ωL/(1−ω²LC)。",
    _parallel_lc_z, n("电感 H"), n("电容 F"), n("频率 Hz"))
