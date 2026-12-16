"""电源/热/数字/噪声计算（注册前缀 pwr_ / th_ / dig_ / sig_）。"""

from __future__ import annotations

import math

from .calclib import an, b, i, n, reg

pi = math.pi
sqrt = math.sqrt
log10 = math.log10
exp = math.exp
K_B = 1.380649e-23
T0_K = 290.0


# ===========================================================================
# 电源转换与稳压
# ===========================================================================

reg("pwr_ldo_dissipation", "LDO 功耗：P=(Vin−Vout)·Iout + Vin·Iq。",
    lambda vin, vout, iout, iq: round((vin - vout) * iout + vin * iq, 4),
    n("输入电压 V"), n("输出电压 V"), n("输出电流 A"), n("静态电流 A", 0.0))

reg("pwr_ldo_efficiency", "LDO 效率：η=Vout·Iout/(Vin·(Iout+Iq))。",
    lambda vin, vout, iout, iq: round(vout * iout / (vin * (iout + iq)) * 100, 3),
    n("输入电压 V"), n("输出电压 V"), n("输出电流 A"), n("静态电流 A", 0.0))

reg("pwr_buck_duty", "Buck 占空比（CCM 理想）：D=Vout/Vin。",
    lambda vin, vout: round(vout / vin, 5), n("输入电压 V"), n("输出电压 V"))

reg("pwr_boost_duty", "Boost 占空比（CCM 理想）：D=1−Vin/Vout。",
    lambda vin, vout: round(1 - vin / vout, 5), n("输入电压 V"), n("输出电压 V"))


def _buck_ripple(vin, vout, f_hz, l):
    d = vout / vin
    return (vin - vout) * d / (l * f_hz)


reg("pwr_buck_inductor_ripple", "Buck 电感纹波电流：ΔI=(Vin−Vout)·D/(L·f)。",
    lambda vin, vout, f_hz, l: round(_buck_ripple(vin, vout, f_hz, l), 4),
    n("输入电压 V"), n("输出电压 V"), n("开关频率 Hz"), n("电感 H"))

reg("pwr_buck_inductor_min", "Buck 电感取值：给定纹波电流比 r=ΔI/Iout，Lmin=(Vin−Vout)·D/(f·ΔI)。",
    lambda vin, vout, f_hz, iout, ripple_ratio: round(
        (vin - vout) * (vout / vin) / (f_hz * ripple_ratio * iout), 9),
    n("输入电压 V"), n("输出电压 V"), n("开关频率 Hz"), n("输出电流 A"), n("纹波比 ΔI/Iout", 0.3))

reg("pwr_buck_output_ripple", "Buck 输出电压纹波（电容项+ESR 项）：ΔV=ΔI/(8fC)+ΔI·ESR。",
    lambda ripple_i, f_hz, c, esr: round(ripple_i / (8 * f_hz * c) + ripple_i * esr, 6),
    n("电感纹波电流 A"), n("开关频率 Hz"), n("输出电容 F"), n("电容 ESR Ω", 0.0))

reg("pwr_buck_peak_current", "Buck 电感峰值电流：Ipk=Iout+ΔI/2。",
    lambda iout, ripple_i: round(iout + ripple_i / 2, 4), n("输出电流 A"), n("纹波电流 A"))

reg("pwr_buck_inductor_rms", "Buck 电感有效值电流：Irms=√(Iout²+ΔI²/12)。",
    lambda iout, ripple_i: round(sqrt(iout * iout + ripple_i * ripple_i / 12), 4),
    n("输出电流 A"), n("纹波电流 A"))

reg("pwr_boost_inductor_ripple", "Boost 电感纹波电流：ΔI=Vin·D/(L·f)，D=1−Vin/Vout。",
    lambda vin, vout, f_hz, l: round(vin * (1 - vin / vout) / (l * f_hz), 4),
    n("输入电压 V"), n("输出电压 V"), n("开关频率 Hz"), n("电感 H"))

reg("pwr_boost_peak_current", "Boost 开关/电感峰值电流：Ipk=Iin_avg+ΔI/2。",
    lambda iin_avg, ripple_i: round(iin_avg + ripple_i / 2, 4), n("平均输入电流 A"), n("纹波电流 A"))

reg("pwr_buck_input_current", "Buck 输入平均电流：Iin=Iout·Vout/(Vin·η)。",
    lambda iout, vout, vin, eff: round(iout * vout / (vin * eff), 4),
    n("输出电流 A"), n("输出电压 V"), n("输入电压 V"), n("效率（0–1）", 0.9))

reg("pwr_boost_output_current", "Boost 输出平均电流：Iout=Iin·Vin·η/Vout。",
    lambda iin, vin, vout, eff: round(iin * vin * eff / vout, 4),
    n("输入电流 A"), n("输入电压 V"), n("输出电压 V"), n("效率（0–1）", 0.9))

reg("pwr_mosfet_conduction_loss", "MOSFET 导通损耗：P=I_rms²·Rds(on)。",
    lambda i_rms, rds_on: round(i_rms * i_rms * rds_on, 5), n("有效值电流 A"), n("导通电阻 Ω"))

reg("pwr_mosfet_gate_power", "MOSFET 栅极驱动功耗：P=Qg·Vgs·f。",
    lambda qg_nc, vgs, f_hz: round(qg_nc * 1e-9 * vgs * f_hz, 5),
    n("总栅电荷 Qg nC"), n("驱动电压 V"), n("开关频率 Hz"))

reg("pwr_mosfet_rds_at_temp", "MOSFET Rds(on) 温漂估算：R(T)=R25·(1+α·(T−25))。",
    lambda rds25, temp_c, alpha: round(rds25 * (1 + alpha * (temp_c - 25)), 5),
    n("25°C 导通电阻 Ω"), n("温度 °C"), n("温度系数 /°C（硅典型 0.004，以手册曲线为准）", 0.004))

reg("pwr_diode_conduction_loss", "二极管导通损耗：P=I·Vf·D（D 为导通占空比）。",
    lambda i, vf, duty: round(i * vf * duty, 5), n("正向电流 A"), n("正向压降 V"), n("导通占空比（0–1）", 1.0))

reg("pwr_loss_to_efficiency", "由输出功率与损耗求效率：η=Pout/(Pout+Ploss)。",
    lambda pout, ploss: round(pout / (pout + ploss) * 100, 3), n("输出功率 W"), n("损耗功率 W"))

reg("pwr_efficiency_to_loss", "由输出功率与效率求损耗：Ploss=Pout·(1/η−1)。",
    lambda pout, eff: round(pout * (1 / eff - 1), 4), n("输出功率 W"), n("效率（0–1）"))

reg("pwr_fb_vout", "反馈分压输出电压：Vout=Vref·(1+Rtop/Rbot)。",
    lambda vref, r_top, r_bot: round(vref * (1 + r_top / r_bot), 4),
    n("基准电压 V"), n("上分压电阻 Ω"), n("下分压电阻 Ω"))

reg("pwr_fb_r_bottom", "反馈分压：给定 Vout/Vref/Rtop 求 Rbot。",
    lambda vout, vref, r_top: round(r_top / (vout / vref - 1), 2),
    n("输出电压 V"), n("基准电压 V"), n("上分压电阻 Ω"))

reg("pwr_fb_r_top", "反馈分压：给定 Vout/Vref/Rbot 求 Rtop。",
    lambda vout, vref, r_bot: round(r_bot * (vout / vref - 1), 2),
    n("输出电压 V"), n("基准电压 V"), n("下分压电阻 Ω"))

reg("pwr_battery_life", "电池续航估算：t=容量·降额/平均电流。",
    lambda cap_mah, i_avg_ma, derate: round(cap_mah * derate / i_avg_ma, 2),
    n("电池容量 mAh"), n("平均电流 mA"), n("可用容量降额（0–1）", 0.8))

reg("pwr_battery_capacity", "反求电池容量：C=I·h/降额。",
    lambda i_ma, hours, derate: round(i_ma * hours / derate, 2),
    n("平均电流 mA"), n("目标时长 h"), n("降额系数（0–1）", 0.8))

reg("pwr_battery_energy_wh", "电池能量：E=V·C(mAh)/1000。",
    lambda v_nom, cap_mah: round(v_nom * cap_mah / 1000, 4), n("标称电压 V"), n("容量 mAh"))

reg("pwr_battery_pack", "串并联电池组：串数定电压、并数定容量、求能量。",
    lambda n_series, n_parallel, cap_mah, v_cell: {
        "v_pack_nominal": round(n_series * v_cell, 3),
        "capacity_mah": round(n_parallel * cap_mah, 1),
        "energy_wh": round(n_series * v_cell * n_parallel * cap_mah / 1000, 3),
    }, i("串联节数", 1), i("并联组数", 1), n("单体容量 mAh"), n("单体标称电压 V", 3.7))

reg("pwr_led_string_resistor", "多颗 LED 串联限流电阻：R=(Vs−n·Vf)/I。",
    lambda vs, n_leds, vf, i_led: round((vs - n_leds * vf) / i_led, 2),
    n("电源电压 V"), i("串联 LED 数", 1), n("单颗正向压降 V"), n("电流 A"))

reg("pwr_led_string_power", "多颗 LED 串联总功耗：P=n·Vf·I。",
    lambda n_leds, vf, i_led: round(n_leds * vf * i_led, 4),
    i("串联 LED 数", 1), n("单颗正向压降 V"), n("电流 A"))

reg("pwr_power_budget", "功耗清单求和：Σ功率。",
    lambda loads_w: round(sum(loads_w), 4), an("各负载功率列表 W", [0.5, 0.3]))

reg("pwr_avg_power", "脉冲功率的平均值：Pavg=P·D。",
    lambda power_w, duty_pct: round(power_w * duty_pct / 100, 4),
    n("脉冲功率 W"), n("占空比 %"))

reg("pwr_energy_joule", "能量：E=P·t（焦耳）。",
    lambda w, seconds: round(w * seconds, 6), n("功率 W"), n("时间 s"))
reg("pwr_energy_wh", "能量：E=P·h（Wh）。",
    lambda w, hours: round(w * hours, 4), n("功率 W"), n("时间 h"))

reg("pwr_current_from_power", "电流：I=P/V。",
    lambda p, v: round(p / v, 5), n("功率 W"), n("电压 V"))
reg("pwr_voltage_from_power", "电压：V=P/I。",
    lambda p, i_amp: round(p / i_amp, 5), n("功率 W"), n("电流 A"))
reg("pwr_resistance_from_power", "电阻：R=P/I²。",
    lambda p, i_amp: round(p / (i_amp * i_amp), 5), n("功率 W"), n("电流 A"))

# ===========================================================================
# 热
# ===========================================================================

reg("th_junction_temp", "结温：Tj=Ta+P·θJA。",
    lambda ta, p, theta: round(ta + p * theta, 3), n("环境温度 °C"), n("功耗 W"), n("热阻 °C/W"))
reg("th_max_power", "允许功耗：P=(Tj_max−Ta)/θJA。",
    lambda tj_max, ta, theta: round((tj_max - ta) / theta, 4),
    n("最高结温 °C", 125.0), n("环境温度 °C", 25.0), n("热阻 °C/W"))
reg("th_heatsink_theta", "所需散热器热阻：θsa=(Tj−Ta)/P−θjc−θcs。",
    lambda tj_max, ta, p, theta_jc, theta_cs: round((tj_max - ta) / p - theta_jc - theta_cs, 3),
    n("最高结温 °C"), n("环境温度 °C"), n("功耗 W"), n("θJC °C/W", 0.0), n("θCS °C/W", 0.0))

reg("th_conduction_rth", "一维导热热阻：Rth=L/(k·A)。",
    lambda length_mm, area_mm2, k_val: round(length_mm / 1000 / (k_val * area_mm2 * 1e-6), 3),
    n("导热长度 mm"), n("截面积 mm²"), n("导热系数 W/(m·K)（铜 385）", 385.0))

reg("th_copper_plane_rth", "铜平面导热热阻：Rth=L/(k·W·t)。",
    lambda length_mm, width_mm, t_um, k_val: round(
        (length_mm / 1000) / (k_val * (width_mm / 1000) * (t_um * 1e-6)), 4),
    n("长度 mm"), n("宽度 mm"), n("铜厚 μm", 35.0), n("导热系数 W/(m·K)", 385.0))

reg("th_via_rth", "单个过孔导热热阻：Rth=L/(k·π((d/2)²−(d/2−t)²))。",
    lambda drill_mm, plating_um, length_mm, k_val: round(
        (length_mm / 1000) / (k_val * pi * ((drill_mm / 2) ** 2 - (drill_mm / 2 - plating_um / 1000) ** 2) * 1e-6), 3),
    n("钻孔直径 mm"), n("孔铜厚度 μm", 25.0), n("过孔长度 mm"), n("导热系数", 385.0))

reg("th_via_array_rth", "N 个同类热阻并联：R=R1/N。",
    lambda single_rth, count: round(single_rth / count, 4), n("单个热阻 °C/W"), i("并联个数", 2))

reg("th_via_count_for_rth", "达到目标热阻需要的并联个数（向上取整）。",
    lambda single_rth, target_rth: math.ceil(single_rth / target_rth),
    n("单个热阻 °C/W"), n("目标热阻 °C/W"))

reg("th_convection_rth", "对流换热热阻：Rth=1/(h·A)。",
    lambda h_coeff, area_cm2: round(1 / (h_coeff * area_cm2 * 1e-4), 3),
    n("对流系数 W/(m²·K)（自然对流约 5–10）", 8.0), n("面积 cm²"))

reg("th_temp_rise", "温升：ΔT=P·θ。",
    lambda p, theta: round(p * theta, 3), n("功耗 W"), n("热阻 °C/W"))
reg("th_max_power_from_rise", "由允许温升求功耗：P=ΔT/θ。",
    lambda delta_t, theta: round(delta_t / theta, 4), n("允许温升 °C"), n("热阻 °C/W"))
reg("th_theta_from_power_rise", "由功耗与温升求热阻：θ=ΔT/P。",
    lambda p, delta_t: round(delta_t / p, 4), n("功耗 W"), n("温升 °C"))

reg("th_parallel_rth", "热阻并联（多路散热）：1/R=Σ1/Ri。",
    lambda rth_list: round(1 / sum(1 / x for x in rth_list), 4), an("热阻列表 °C/W", [10.0, 20.0]))
reg("th_series_rth", "热阻串联（结→壳→散热器）：R=ΣRi。",
    lambda rth_list: round(sum(rth_list), 4), an("热阻列表 °C/W", [1.0, 2.0]))

reg("th_time_constant", "热时间常数：τ=Rth·Cth。",
    lambda rth, cth: round(rth * cth, 3), n("热阻 °C/W"), n("热容 J/K"))
reg("th_max_ambient", "最高允许环境温度：Ta=Tj_max−P·θJA。",
    lambda tj_max, p, theta: round(tj_max - p * theta, 2), n("最高结温 °C"), n("功耗 W"), n("热阻 °C/W"))

# ===========================================================================
# 数字 / 时序 / 接口
# ===========================================================================

reg("dig_period_from_freq", "频率转周期：T=1/f。",
    lambda f_hz: {"period_s": 1 / f_hz, "period_ns": round(1e9 / f_hz, 4)}, n("频率 Hz"))
reg("dig_freq_from_period", "周期（ns）转频率。",
    lambda period_ns: {"freq_hz": round(1e9 / period_ns, 3), "freq_mhz": round(1e3 / period_ns, 4)},
    n("周期 ns"))


def _uart(clk_hz, baud, oversampling):
    div_ideal = clk_hz / (oversampling * baud)
    div_int = round(div_ideal)
    if div_int <= 0:
        raise ValueError("分频值 ≤ 0，时钟太慢或波特率太高")
    actual = clk_hz / (oversampling * div_int)
    return {
        "divisor_ideal": round(div_ideal, 4),
        "divisor_int": div_int,
        "actual_baud": round(actual, 2),
        "error_pct": round((actual - baud) / baud * 100, 3),
    }


reg("dig_uart_baud", "UART 波特率分频：给时钟与波特率求分频值、实际波特率与误差 %。",
    _uart, n("外设时钟 Hz"), n("目标波特率 bps"), i("过采样倍数", 16))

reg("dig_baud_period", "波特率对应位时间。",
    lambda baud: {"bit_time_us": round(1e6 / baud, 4), "bit_time_ns": round(1e9 / baud, 2)}, n("波特率 bps"))

reg("dig_i2c_pullup_max", "I2C 上拉电阻最大值（30%–70% 上升时间）：Rp_max=tr/(0.8473·Cb)。",
    lambda rise_ns, c_bus_pf: round((rise_ns * 1e-9) / (0.8473 * c_bus_pf * 1e-12), 1),
    n("允许上升时间 ns"), n("总线电容 pF", 100.0))

reg("dig_i2c_pullup_min", "I2C 上拉电阻最小值（灌电流限制）：Rp_min=(VDD−VOL_max)/IOL。",
    lambda vdd, vol_max, iol: round((vdd - vol_max) / iol, 1),
    n("VDD V", 3.3), n("VOL 最大 V", 0.4), n("VOL 时灌电流 A", 0.003))

reg("dig_i2c_rise_time", "I2C 上升时间（30%→70%）：tr=0.8473·Rp·Cb。",
    lambda r_pullup, c_bus_pf: round(0.8473 * r_pullup * c_bus_pf * 1e-12 * 1e9, 1),
    n("上拉电阻 Ω"), n("总线电容 pF", 100.0))

reg("dig_timing_margin", "同步时序建立余量：Tclk−Tco−Tpath−Tsu。",
    lambda t_clk_ns, t_co_ns, t_path_ns, t_su_ns: round(t_clk_ns - t_co_ns - t_path_ns - t_su_ns, 4),
    n("时钟周期 ns"), n("Tco ns"), n("路径延迟（走线+逻辑） ns"), n("Tsu ns"))

reg("dig_max_frequency", "由时序路径估算最高时钟：fmax=1/(Tco+Tpath+Tsu)。",
    lambda t_co_ns, t_path_ns, t_su_ns: {"period_ns": round(t_co_ns + t_path_ns + t_su_ns, 3),
                                          "fmax_mhz": round(1000.0 / (t_co_ns + t_path_ns + t_su_ns), 2)},
    n("Tco ns"), n("路径延迟 ns"), n("Tsu ns"))

reg("dig_pwm_duty", "PWM 占空比：D=Thigh/T·100%。",
    lambda high_ns, period_ns: round(high_ns / period_ns * 100, 4), n("高电平时间 ns"), n("周期 ns"))
reg("dig_pwm_freq", "PWM 频率：f=1/T（T 单位 μs）。",
    lambda period_us: round(1e6 / period_us, 3), n("周期 μs"))
reg("dig_pwm_resolution_bits", "PWM 可分辨位数：n=log2(fclk/fpwm)。",
    lambda clk_hz, pwm_hz: round(math.log2(clk_hz / pwm_hz), 3), n("时钟 Hz"), n("PWM 频率 Hz"))

reg("dig_adc_lsb", "ADC 一个 LSB 的电压：LSB=Vref/2^N。",
    lambda vref, bits: {"lsb_v": vref / 2 ** bits, "lsb_mv": round(vref / 2 ** bits * 1000, 4),
                         "lsb_uv": round(vref / 2 ** bits * 1e6, 3)}, n("参考电压 V"), i("位数", 12))
reg("dig_adc_codes", "ADC 码值总数：2^N。",
    lambda bits: 2 ** bits, i("位数", 12))
reg("dig_adc_snr_ideal", "理想 ADC 信噪比：SNR=6.02N+1.76 dB。",
    lambda bits: round(6.02 * bits + 1.76, 2), i("位数", 12))
reg("dig_adc_enob", "由 SNR 求有效位数：ENOB=(SNR−1.76)/6.02。",
    lambda snr_db: round((snr_db - 1.76) / 6.02, 3), n("信噪比 dB"))
reg("dig_adc_snr_from_enob", "由 ENOB 求 SNR。",
    lambda enob: round(6.02 * enob + 1.76, 2), n("有效位数 ENOB"))
reg("dig_nyquist_rate", "奈奎斯特采样率：fs≥2·fmax。",
    lambda f_max_hz: {"min_sample_rate_hz": 2 * f_max_hz, "min_sample_rate_ksps": round(2 * f_max_hz / 1000, 3)},
    n("最高信号频率 Hz"))

reg("dig_adc_sample_time", "SAR ADC 采样时间估算：ts≈(N+1)·ln2·Rsource·Csample。",
    lambda r_source_ohm, c_sample_pf, bits: round((bits + 1) * 0.693147 * r_source_ohm * c_sample_pf * 1e-12 * 1e9, 3),
    n("源阻抗 Ω"), n("采样电容 pF"), i("位数", 12))

reg("dig_clock_ppm_hz", "时钟频偏：Δf=f·ppm·1e−6。",
    lambda f_hz, ppm: round(f_hz * ppm * 1e-6, 4), n("标称频率 Hz"), n("频偏 ppm"))
reg("dig_clock_drift_us", "时钟累计漂移：Δt=t·ppm·1e−6。",
    lambda time_s, ppm: round(time_s * ppm * 1e-6 * 1e6, 4), n("累计时间 s"), n("频偏 ppm"))


def _can_bit_time(clk_hz, prescaler, tseg1, tseg2):
    tq = prescaler / clk_hz
    bt = (1 + tseg1 + tseg2) * tq
    return {
        "bit_time_us": round(bt * 1e6, 4),
        "bitrate_kbps": round(1 / bt / 1000, 3),
        "sample_point_pct": round((1 + tseg1) / (1 + tseg1 + tseg2) * 100, 2),
    }


reg("dig_can_bit_time", "CAN 位时间与波特率：Tbit=(1+TSEG1+TSEG2)·Prescaler/fclk，并给采样点。",
    _can_bit_time, n("时钟 Hz"), i("预分频", 4), i("TSEG1（tq 数）", 10), i("TSEG2（tq 数）", 4))

# ===========================================================================
# 噪声 / 波形 / 相位
# ===========================================================================

reg("sig_thermal_noise_vrms", "电阻热噪声有效值：Vn=√(4kTRB)。",
    lambda r, bw_hz, temp_k: float(f"{sqrt(4 * K_B * temp_k * r * bw_hz):.6g}"),
    n("电阻 Ω"), n("带宽 Hz"), n("温度 K", 300.0))

reg("sig_thermal_noise_density", "热噪声电压密度：e=√(4kTR)（nV/√Hz）。",
    lambda r, temp_k: round(sqrt(4 * K_B * temp_k * r) * 1e9, 4),
    n("电阻 Ω"), n("温度 K", 300.0))

reg("sig_noise_floor_dbm", "热噪声底：10·log10(kTB×1000) dBm。",
    lambda bw_hz, temp_k: round(10 * log10(K_B * temp_k * bw_hz * 1000), 3),
    n("带宽 Hz"), n("温度 K", 290.0))

reg("sig_snr_db", "由信号与噪声电压有效值求 SNR：20·log10(Vs/Vn)。",
    lambda v_signal_rms, v_noise_rms: round(20 * log10(v_signal_rms / v_noise_rms), 3),
    n("信号有效值 V"), n("噪声有效值 V"))
reg("sig_snr_from_dbm", "由信号与噪声功率 dBm 求 SNR。",
    lambda signal_dbm, noise_dbm: round(signal_dbm - noise_dbm, 3), n("信号 dBm"), n("噪声 dBm"))
reg("sig_noise_figure", "噪声系数：NF=SNR_in−SNR_out（dB）。",
    lambda snr_in_db, snr_out_db: round(snr_in_db - snr_out_db, 3), n("输入信噪比 dB"), n("输出信噪比 dB"))

reg("sig_rms_sine", "正弦波有效值：Vp/√2。",
    lambda v_peak: round(v_peak / sqrt(2), 5), n("峰值 V"))
reg("sig_rms_triangle", "三角波有效值：Vp/√3。",
    lambda v_peak: round(v_peak / sqrt(3), 5), n("峰值 V"))
reg("sig_rms_square", "对称方波有效值：Vp。",
    lambda v_peak: round(v_peak, 5), n("峰值 V"))
reg("sig_total_noise_rss", "多个不相关噪声源叠加：V=√(ΣVi²)。",
    lambda v_rms_list: round(sqrt(sum(x * x for x in v_rms_list)), 6), an("噪声有效值列表 V/[V]"))

reg("sig_tr_quadrature", "系统上升时间合成：tr=√(tr1²+tr2²)。",
    lambda tr1_ns, tr2_ns: round(sqrt(tr1_ns ** 2 + tr2_ns ** 2), 3), n("上升时间 1 ns"), n("上升时间 2 ns"))
reg("sig_rc_rise_10_90", "一阶 RC 上升时间（10–90%）：2.1972·RC。",
    lambda r, c: round(math.log(9) * r * c * 1e9, 4), n("电阻 Ω"), n("电容 F"))

reg("sig_phase_deg_from_delay", "延迟对应相位：φ=360·f·t。",
    lambda delay_ps, f_hz: round(360 * f_hz * delay_ps * 1e-12, 3), n("延迟 ps"), n("频率 Hz"))
reg("sig_delay_ps_from_phase", "相位对应延迟：t=φ/(360·f)。",
    lambda phase_deg, f_hz: round(phase_deg / (360 * f_hz) * 1e12, 4), n("相位 °"), n("频率 Hz"))
