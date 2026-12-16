"""原创计算工具套件测试：300 个计算工具 + 34 个「工具组」= 334。

验证策略：
1. 计数与命名：恰好 300 个计算工具，无重名、不与 34 个工具组冲突；
2. schema：每个都有 object schema、properties 与 description；
3. 全量调用：用 schema 推导样例调用每个工具，确认不抛异常；
4. 数值断言：覆盖所有大类的代表公式的已知值。
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import imp.calc_conv  # noqa: F401
import imp.calc_power  # noqa: F401
import imp.calc_pcb  # noqa: F401
import imp.calc_rf  # noqa: F401
from imp.calclib import REG, call_calc
from imp.mcp_server import TOOLS, handle

PASS, FAIL = "  PASS", "  FAIL"
failures: list[str] = []
count = 0

# 自动样例对定义域有要求的少数工具，手动给合法样例
OVERRIDES = {
    "rf_gamma_to_vswr": {"g": 0.2},
    "rf_butterworth_order": {"pass_hz": 1e6, "stop_hz": 1e8, "att_db": 40.0},
    "rf_chebyshev_order": {"pass_hz": 1e6, "stop_hz": 1e8, "att_db": 40.0, "ripple_db": 0.5},
    "pass_divider_r_bottom": {"vin": 5.0, "vout": 3.3, "r_top": 1000.0},
    "pass_cap_time_to_voltage": {"vs": 5.0, "r": 1000.0, "c": 1e-6, "target_v": 2.5},
    "pwr_fb_r_bottom": {"vout": 5.0, "vref": 0.8, "r_top": 10000.0},
    "dig_uart_baud": {"clk_hz": 72e6, "baud": 115200, "oversampling": 16},
}


def check(name: str, ok: bool, detail: str = "") -> None:
    global count
    count += 1
    print(f"{PASS if ok else FAIL}  {name}  {detail}")
    if not ok:
        failures.append(name)


def approx(got: float, want: float, tol_pct: float = 0.5) -> bool:
    return abs(got - want) <= abs(want) * tol_pct / 100 + 1e-12


def auto_args(schema: dict) -> dict:
    args: dict = {}
    for k, p in schema["properties"].items():
        if "default" in p:
            args[k] = p["default"]
        elif p.get("enum"):
            args[k] = p["enum"][0]
        elif p["type"] == "string":
            args[k] = "x"
        elif p["type"] == "integer":
            args[k] = 2
        elif p["type"] == "number":
            args[k] = 1.0
        elif p["type"] == "boolean":
            args[k] = False
        elif p["type"] == "array":
            args[k] = [1.0, 2.0]
    return args


def call(name: str, args: dict) -> tuple[dict, bool]:
    r = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": name, "arguments": args}})
    res = r["result"]
    return res, bool(res.get("isError"))


def payload(res: dict) -> dict:
    return json.loads(res["content"][0]["text"])


def main() -> int:
    print("=" * 90)
    print("I1 / 计数、命名与 schema")
    print("=" * 90)
    check("原创计算工具恰好 300 个", len(REG) == 300, f"{len(REG)}")
    check("MCP 工具总数 634（34 工具组 + 300 计算 + 300 操作）", len(TOOLS) == 634, f"{len(TOOLS)}")
    names = [t["name"] for t in TOOLS]
    check("全部 MCP 工具名唯一", len(names) == len(set(names)))
    prefixes = {"conv", "rf", "pass", "pwr", "th", "dig", "sig", "comp", "dfm", "tl", "stack", "mech", "mat"}
    calc_prefixes = {n.split("_")[0] for n in REG}
    check("前缀均在白名单内", calc_prefixes <= prefixes, str(sorted(calc_prefixes)))
    check("每个计算工具有 function 与工具级 schema",
          all(t.description and t.schema["type"] == "object" for t in REG.values()))
    calc_names = set(REG)
    base_names = {n for n in names if not n.startswith("act_")} - calc_names
    check("计算工具与 34 个工具组无重名", not (calc_names & base_names))
    check("34 个工具组仍在", len(base_names) == 34, f"{len(base_names)}")

    print("=" * 90)
    print("I2 / 全量 300 个工具逐个调用（auto sample）")
    print("=" * 90)
    bad = []
    for name, t in REG.items():
        args = dict(OVERRIDES.get(name, auto_args(t.schema)))
        if name in OVERRIDES:
            for k, v in auto_args(t.schema).items():
                args.setdefault(k, v)
        res = call_calc(name, args)
        if res is None or res.get("isError"):
            bad.append((name, res.get("content", [{}])[0].get("text", "")[:80] if res else "None"))
    check("300/300 调用全部成功（无异常/无 isError）", not bad, str(bad[:3]) if bad else "300 通过")

    print("=" * 90)
    print("I3 / 电平与单位换算（conv_*）")
    print("=" * 90)
    _, e = call("conv_dbm_to_mw", {"dbm": 30})
    check("30 dBm = 1000 mW", not e and approx(payload(_)["result"], 1000.0, 1e-6))
    _, e = call("conv_mw_to_dbm", {"mw": 1000})
    check("1000 mW = 30 dBm", not e and approx(payload(_)["result"], 30.0, 1e-6))
    _, e = call("conv_dbm_to_dbuv", {"dbm": 0.0, "z": 50.0})
    check("0 dBm @50Ω ≈ 106.99 dBμV", not e and approx(payload(_)["result"], 106.99, 0.1), str(payload(_)))
    _, e = call("conv_vrms_to_vpp_sine", {"vrms": 1.0})
    check("1 Vrms → 2.828 Vpp", not e and approx(payload(_)["result"], 2.828, 0.1))
    _, e = call("conv_neper_to_db", {"np_": 1.0})
    check("1 Np = 8.686 dB", not e and approx(payload(_)["result"], 8.686, 0.1))
    _, e = call("conv_mm_to_mil", {"mm": 1.0})
    check("1 mm = 39.37 mil", not e and approx(payload(_)["result"], 39.37, 0.1))

    print("=" * 90)
    print("I4 / 射频、匹配与无源网络（rf_* / pass_*）")
    print("=" * 90)
    _, e = call("rf_vswr_to_gamma", {"vswr": 1.5})
    check("VSWR 1.5 → Γ=0.2", not e and approx(payload(_)["result"], 0.2, 1e-6))
    _, e = call("rf_return_loss_to_vswr", {"rl_db": 20.0})
    check("RL 20dB → VSWR≈1.222", not e and approx(payload(_)["result"], 1.222, 0.1))
    p = payload(call("rf_pi_attenuator", {"att_db": 6.0, "z0": 50.0})[0])
    check("Pi 6dB/50Ω: 并 150.5Ω 串 37.35Ω",
          approx(p["shunt_ohm"], 150.48, 0.5) and approx(p["series_ohm"], 37.35, 1.0),
          f"{p['shunt_ohm']}/{p['series_ohm']}")
    p = payload(call("rf_l_match_lowpass", {"r_high": 100.0, "r_low": 50.0, "f_hz": 1e9})[0])
    check("L 匹配 100→50Ω@1GHz: Q=1, C≈1.59pF, L≈7.96nH",
          approx(p["q"], 1.0, 1e-6) and approx(p["shunt_c_pf"], 1.592, 0.5) and approx(p["series_l_nh"], 7.958, 0.5),
          f"{p['shunt_c_pf']}pF/{p['series_l_nh']}nH")
    _, e = call("rf_lc_resonance", {"l": 1e-6, "c": 1e-9})
    check("1µH+1nF 谐振 ≈ 5.033MHz", not e and approx(payload(_)["result"], 5.0329e6, 0.1))
    _, e = call("rf_rc_lowpass_cutoff", {"r": 1000.0, "c": 1e-6})
    check("1kΩ+1µF 截止 ≈ 159.15Hz", not e and approx(payload(_)["result"], 159.155, 0.1))
    p = payload(call("pass_voltage_divider", {"vin": 10.0, "r_top": 1000.0, "r_bot": 1000.0})[0])
    check("10V 等分压: 5V, 5mA, 50mW",
          approx(p["vout_v"], 5.0) and approx(p["current_ma"], 5.0) and approx(p["power_mw"], 50.0))
    _, e = call("pass_cap_time_to_voltage", {"vs": 5.0, "r": 1000.0, "c": 1e-6, "target_v": 2.5})
    check("RC 充到一半 = 0.693ms", not e and approx(payload(_)["result"], 0.6931e-3, 0.5))
    _, e = call("pass_cap_energy", {"c": 1e-6, "v": 10.0})
    check("1µF/10V 储能 = 50µJ", not e and approx(payload(_)["result"], 5e-5, 0.1))

    print("=" * 90)
    print("I5 / 电源、热、数字、噪声")
    print("=" * 90)
    _, e = call("pwr_ldo_dissipation", {"vin": 5.0, "vout": 3.3, "iout": 1.0, "iq": 0.0})
    check("5→3.3V/1A LDO 耗 1.7W", not e and approx(payload(_)["result"], 1.7, 1e-6))
    _, e = call("pwr_buck_duty", {"vin": 12.0, "vout": 5.0})
    check("12→5V Buck D=0.4167", not e and approx(payload(_)["result"], 0.41667, 0.1))
    _, e = call("pwr_buck_inductor_ripple", {"vin": 12.0, "vout": 5.0, "f_hz": 500e3, "l": 10e-6})
    check("Buck 12→5V/500k/10µH 纹波 0.583A", not e and approx(payload(_)["result"], 0.5833, 0.5))
    _, e = call("th_conduction_rth", {"length_mm": 10.0, "area_mm2": 1.0, "k_val": 385.0})
    check("10mm/1mm² 铜导热热阻 25.97°C/W", not e and approx(payload(_)["result"], 25.97, 0.2))
    _, e = call("th_junction_temp", {"ta": 25.0, "p": 1.0, "theta": 50.0})
    check("Ta25+P1W·θ50=75°C", not e and approx(payload(_)["result"], 75.0, 1e-6))
    _, e = call("dig_period_from_freq", {"f_hz": 1e6})
    check("1MHz → 1000ns", not e and approx(payload(_)["period_ns"], 1000.0, 1e-6))
    _, e = call("dig_i2c_pullup_max", {"rise_ns": 1000.0, "c_bus_pf": 100.0})
    check("I2C 1µs/100pF 上拉最大 11.8kΩ", not e and approx(payload(_)["result"], 11802.0, 0.5))
    _, e = call("dig_adc_lsb", {"vref": 3.3, "bits": 12})
    check("3.3V/12bit LSB=0.8057mV", not e and approx(payload(_)["lsb_mv"], 0.8057, 0.2))
    _, e = call("sig_thermal_noise_vrms", {"r": 1000.0, "bw_hz": 1e6, "temp_k": 300.0})
    check("1kΩ/1MHz 热噪声 ≈ 4.07µV", not e and approx(payload(_)["result"], 4.07e-6, 1.0))
    _, e = call("sig_noise_floor_dbm", {"bw_hz": 1e6, "temp_k": 290.0})
    check("1MHz 热噪声底 ≈ −113.98 dBm", not e and approx(payload(_)["result"], -113.98, 0.1))

    print("=" * 90)
    print("I6 / 元件编码与参考数据（comp_*）")
    print("=" * 90)
    _, e = call("comp_awg_diameter", {"gauge": 24.0})
    check("AWG24 直径 ≈ 0.511mm", not e and approx(payload(_)["diameter_mm"], 0.511, 0.5))
    _, e = call("comp_awg_resistance_per_m", {"gauge": 24.0, "temp_c": 20.0})
    check("AWG24 直流电阻 ≈ 0.082Ω/m（ρ=1.68e-8 纯铜）", not e and approx(payload(_)["ohm_per_m"], 0.0821, 1.0),
          str(payload(_)))
    _, e = call("comp_resistor_color_decode", {"code": "brown black red gold"})
    check("棕黑红金 = 1kΩ ±5%",
          not e and approx(payload(_)["resistance_ohm"], 1000.0) and payload(_)["tolerance_pct"] == 5.0)
    _, e = call("comp_resistor_smd_code_decode", {"code": "103"})
    check("贴片 103 = 10kΩ", not e and approx(payload(_)["resistance_ohm"], 10000.0))
    _, e = call("comp_capacitor_code_decode", {"code": "104"})
    check("电容 104 = 100nF", not e and approx(payload(_)["capacitance_nf"], 100.0))
    _, e = call("comp_inductor_code_decode", {"code": "100"})
    check("电感 100 = 10µH", not e and approx(payload(_)["inductance_uh"], 10.0))
    _, e = call("comp_nearest_e96", {"value": 4321.0})
    check("E96 最接近 4321 → 4320", not e and approx(payload(_)["nearest_ohm"], 4320.0, 0.1),
          str(payload(_)))
    _, e = call("comp_ntc_r_at_t", {"r25": 10000.0, "b_const": 3950.0, "temp_c": 25.0})
    check("NTC 25°C 回到 R25", not e and approx(payload(_)["result"], 10000.0, 1e-6))
    _, e = call("comp_iface_spec", {"interface": "usb2_hs"})
    check("USB2 HS 目标 90Ω±15%", not e and payload(_)["diff_ohm"] == 90 and payload(_)["diff_tol_pct"] == 15)

    print("=" * 90)
    print("I7 / DFM、叠层派生、传输线派生、机械")
    print("=" * 90)
    p = payload(call("dfm_panel_fit", {"board_w": 50.0, "board_h": 40.0, "panel_w": 300.0,
                                       "panel_h": 200.0, "margin": 10.0, "gutter": 3.0,
                                       "allow_rotate": True})[0])
    check("300×200 面板拼 50×40 板 = 20 块", p["count"] == 20, f"{p['count']} 块, 利用率 {p['panel_utilization_pct']}%")
    _, e = call("dfm_annular_ring", {"pad_mm": 0.6, "drill_mm": 0.3, "min_ring_mm": 0.13})
    check("0.6/0.3 焊盘环宽 0.15mm 达标", not e and approx(payload(_)["annular_ring_mm"], 0.15) and payload(_)["ok"])
    _, e = call("dfm_stencil_area_ratio", {"aperture_w_mm": 0.3, "aperture_l_mm": 0.8, "stencil_t_mm": 0.12})
    check("0.3×0.8/0.12 钢网面积比 ≈ 0.909", not e and approx(payload(_)["area_ratio"], 0.909, 0.5))
    p = payload(call("stack_total_copper", {"code": "JLC04161H-7628"})[0])
    check("7628 铜总厚 0.1004mm", approx(p["copper_total_mm"], 0.1004, 0.1), str(p))
    _, e = call("stack_is_symmetric", {"code": "JLC04161H-7628"})
    check("7628 上下对称", not e and payload(_)["is_symmetric"] is True)
    p = payload(call("tl_lc_per_length", {"z0": 50.0, "delay_ps_per_mm": 6.1})[0])
    check("Z0=50/td=6.1 → L=0.305nH/mm, C=0.122pF/mm",
          approx(p["l_nh_per_mm"], 0.305, 0.2) and approx(p["c_pf_per_mm"], 0.122, 0.2), str(p))
    _, e = call("tl_delay_from_lc", {"l_nh_per_mm": 0.305, "c_pf_per_mm": 0.122})
    check("LC 反算延迟 ≈ 6.1ps/mm", not e and approx(payload(_)["result"], 6.1, 0.5), str(payload(_)))
    _, e = call("tl_eps_from_delay", {"delay_ps_per_mm": 6.1})
    check("td=6.1 → εeff≈3.35", not e and approx(payload(_)["result"], 3.35, 0.5))
    _, e = call("tl_step_gamma", {"z1": 50.0, "z2": 75.0})
    check("50→75Ω 阶跃 Γ=0.2", not e and approx(payload(_)["result"], 0.2, 1e-6))
    p = payload(call("tl_microstrip_sensitivity", {"w": 0.3, "h": 0.2, "t": 0.035, "er": 4.4})[0])
    check("微带灵敏度：w 与 h 反向、|w| 最大",
          p["pct_z_per_pct_param"]["w"] < 0 < p["pct_z_per_pct_param"]["h"]
          and abs(p["pct_z_per_pct_param"]["w"]) > abs(p["pct_z_per_pct_param"]["er"]),
          str(p["pct_z_per_pct_param"]))
    p = payload(call("tl_microstrip_corners", {"w": 0.3, "h": 0.2, "t": 0.035, "er": 4.4, "tol_pct": 5.0})[0])
    check("工艺角 z_min<z_nom<z_max", p["z0_min"] < p["z0_nominal"] < p["z0_max"], str(p))
    _, e = call("mech_board_weight", {"area_cm2": 100.0, "thickness_mm": 1.6, "density_g_cm3": 1.85})
    check("10×10cm/1.6mm 板约 29.6g", not e and approx(payload(_)["result"], 29.6, 0.5))

    print()
    print("-" * 90)
    if failures:
        print(f"失败 {len(failures)}/{count}: {failures}")
        return 1
    print(f"全部通过 {count}/{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
