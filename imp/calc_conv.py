"""电平/单位/波形基础换算（39 个工具，注册前缀 conv_）。"""

from __future__ import annotations

import math

from .calclib import n, reg

log10 = math.log10
sqrt = math.sqrt


# ---- dBm / mW / W / dBW ----

reg("conv_dbm_to_mw", "dBm 转毫瓦：P(mW)=10^(dBm/10)。",
    lambda dbm: round(10 ** (dbm / 10), 6), n("功率 dBm"))

reg("conv_mw_to_dbm", "毫瓦转 dBm：10·log10(mW)。",
    lambda mw: round(10 * log10(mw), 6), n("功率 mW"))

reg("conv_dbm_to_watt", "dBm 转瓦：10^((dBm-30)/10)。",
    lambda dbm: round(10 ** ((dbm - 30) / 10), 9), n("功率 dBm"))

reg("conv_watt_to_dbm", "瓦转 dBm：10·log10(W)+30。",
    lambda watt: round(10 * log10(watt) + 30, 6), n("功率 W"))

reg("conv_dbw_to_dbm", "dBW 转 dBm：+30。",
    lambda dbw: round(dbw + 30, 6), n("功率 dBW"))

reg("conv_dbm_to_dbw", "dBm 转 dBW：−30。",
    lambda dbm: round(dbm - 30, 6), n("功率 dBm"))

# ---- dBμV / dBmV（要参考阻抗） ----


def _v_rms_from_dbm(dbm: float, z: float) -> float:
    return sqrt(z * 10 ** ((dbm - 30) / 10))


reg("conv_dbm_to_dbuv",
    "dBm 转 dBμV（给定参考阻抗，Vrms=√(Z·10^{(dBm−30)/10})）。",
    lambda dbm, z: round(20 * log10(_v_rms_from_dbm(dbm, z) / 1e-6), 4),
    n("功率 dBm"), n("参考阻抗 Ω", 50.0))

reg("conv_dbuv_to_dbm", "dBμV 转 dBm（给定参考阻抗）。",
    lambda dbuv, z: round(10 * log10((10 ** (dbuv / 20) * 1e-6) ** 2 / z * 1000), 4),
    n("电平 dBμV"), n("参考阻抗 Ω", 50.0))

reg("conv_dbm_to_dbmv", "dBm 转 dBmV（dBmV = dBμV − 60）。",
    lambda dbm, z: round(20 * log10(_v_rms_from_dbm(dbm, z) / 1e-3), 4),
    n("功率 dBm"), n("参考阻抗 Ω", 50.0))

reg("conv_dbmv_to_dbm", "dBmV 转 dBm（给定参考阻抗）。",
    lambda dbmv, z: round(10 * log10((10 ** (dbmv / 20) * 1e-3) ** 2 / z * 1000), 4),
    n("电平 dBmV"), n("参考阻抗 Ω", 50.0))

reg("conv_voltage_to_dbuv", "电压 Vrms 转 dBμV：20·log10(V/1μV)。",
    lambda v_rms: round(20 * log10(v_rms / 1e-6), 4), n("电压有效值 V"))

reg("conv_dbuv_to_voltage", "dBμV 转 Vrms。",
    lambda dbuv: 10 ** (dbuv / 20) * 1e-6, n("电平 dBμV"))

reg("conv_voltage_to_dbv", "电压 V 转 dBV：20·log10(V/1V)。",
    lambda v: round(20 * log10(v), 4), n("电压 V"))

reg("conv_dbv_to_voltage", "dBV 转电压 V。",
    lambda dbv: 10 ** (dbv / 20), n("电平 dBV"))

# ---- 比值 / 分贝 / 奈培 ----

reg("conv_db_to_power_ratio", "功率 dB 转倍数：10^(dB/10)。",
    lambda db: 10 ** (db / 10), n("分贝 dB"))

reg("conv_power_ratio_to_db", "功率倍数转 dB：10·log10(ratio)。",
    lambda ratio: round(10 * log10(ratio), 4), n("功率倍数"))

reg("conv_db_to_voltage_ratio", "电压/幅度 dB 转倍数：10^(dB/20)。",
    lambda db: 10 ** (db / 20), n("分贝 dB"))

reg("conv_voltage_ratio_to_db", "电压/幅度倍数转 dB：20·log10(ratio)。",
    lambda ratio: round(20 * log10(ratio), 4), n("电压倍数"))

reg("conv_neper_to_db", "奈培转 dB：1 Np = 8.6858896 dB。",
    lambda np_: round(np_ * 8.685889638, 4), n("衰减 Np"))

reg("conv_db_to_neper", "dB 转奈培。",
    lambda db: round(db / 8.685889638, 5), n("分贝 dB"))

reg("conv_db_per_octave_to_db_per_decade", "滤波器斜率 dB/oct 转 dB/dec（×3.3219）。",
    lambda db_oct: round(db_oct * 3.321928, 4), n("斜率 dB/oct"))

reg("conv_db_per_decade_to_db_per_octave", "滤波器斜率 dB/dec 转 dB/oct。",
    lambda db_dec: round(db_dec / 3.321928, 4), n("斜率 dB/dec"))

# ---- 正弦波幅度换算 ----

reg("conv_vrms_to_vpp_sine", "正弦有效值 → 峰峰值：2√2·Vrms。",
    lambda vrms: round(2 * sqrt(2) * vrms, 5), n("有效值 Vrms"))

reg("conv_vpp_to_vrms_sine", "正弦峰峰值 → 有效值：Vpp/(2√2)。",
    lambda vpp: round(vpp / (2 * sqrt(2)), 5), n("峰峰值 Vpp"))

reg("conv_vrms_to_vpeak", "正弦有效值 → 峰值：√2·Vrms。",
    lambda vrms: round(sqrt(2) * vrms, 5), n("有效值 Vrms"))

reg("conv_vpeak_to_vrms", "正弦峰值 → 有效值：Vp/√2。",
    lambda vp: round(vp / sqrt(2), 5), n("峰值 Vp"))

reg("conv_vrms_to_vavg_fullwave", "正弦有效值 → 全波整流平均：0.9003·Vrms。",
    lambda vrms: round(2 * sqrt(2) * vrms / math.pi, 5), n("有效值 Vrms"))


# ---- 温度 ----

reg("conv_c_to_f", "摄氏转华氏：F = C×9/5+32。",
    lambda c: round(c * 9 / 5 + 32, 3), n("温度 °C"))
reg("conv_f_to_c", "华氏转摄氏：C = (F−32)×5/9。",
    lambda f: round((f - 32) * 5 / 9, 3), n("温度 °F"))
reg("conv_c_to_k", "摄氏转开尔文：K = C+273.15。",
    lambda c: round(c + 273.15, 2), n("温度 °C"))
reg("conv_k_to_c", "开尔文转摄氏：C = K−273.15。",
    lambda k: round(k - 273.15, 2), n("温度 K"))

# ---- 长度 / 面积 / 频差 ----

reg("conv_mm_to_mil", "mm 转 mil（÷0.0254）。",
    lambda mm: round(mm / 0.0254, 4), n("长度 mm"))
reg("conv_mil_to_mm", "mil 转 mm（×0.0254）。",
    lambda mil: round(mil * 0.0254, 5), n("长度 mil"))
reg("conv_um_to_mil", "μm 转 mil。",
    lambda um: round(um / 25.4, 5), n("长度 μm"))
reg("conv_mil_to_um", "mil 转 μm。",
    lambda mil: round(mil * 25.4, 3), n("长度 mil"))
reg("conv_inch_to_mm", "inch 转 mm。",
    lambda inch: round(inch * 25.4, 4), n("长度 inch"))
reg("conv_mm_to_inch", "mm 转 inch。",
    lambda mm: round(mm / 25.4, 6), n("长度 mm"))
reg("conv_mm2_to_mil2", "mm² 转 mil²。",
    lambda mm2: round(mm2 / 0.0254 ** 2, 2), n("面积 mm²"))
reg("conv_mil2_to_mm2", "mil² 转 mm²。",
    lambda mil2: round(mil2 * 0.0254 ** 2, 6), n("面积 mil²"))
reg("conv_ppm_to_pct", "ppm 转百分比（÷10000）。",
    lambda ppm: round(ppm / 10000, 6), n("浓度 ppm"))
reg("conv_pct_to_ppm", "百分比转 ppm（×10000）。",
    lambda pct: round(pct * 10000, 4), n("百分比 %"))
