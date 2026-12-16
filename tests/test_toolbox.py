"""扩展工具箱 / 扩展 MCP 工具测试（秒级，全本地）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from imp import toolbox as tb
from imp.mcp_server import TOOLS, handle

PASS, FAIL = "  PASS", "  FAIL"
failures: list[str] = []
count = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global count
    count += 1
    print(f"{PASS if ok else FAIL}  {name}  {detail}")
    if not ok:
        failures.append(name)


def call(name: str, args: dict):
    r = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": name, "arguments": args}})
    res = r["result"]
    return res, res.get("isError", False)


def main() -> int:
    print("=" * 90)
    print("H1 / 阻抗扫描与结构对比")
    print("=" * 90)
    sw = tb.impedance_sweep("microstrip", [0.2, 0.3, 0.4], h=0.21, er=4.4)
    z = [r["z0_ohm"] for r in sw["rows"]]
    check("线宽增大阻抗单调下降", z[0] > z[1] > z[2], f"{z}")
    check("扫描端点与正解一致", abs(z[1] - 51.87) < 1.5, f"w=0.3 -> {z[1]}Ω")
    cmp_ = tb.structure_compare(0.25, 4.4)
    check("四种结构都有结果",
          set(cmp_["results"]) == {"microstrip", "stripline", "cpw", "cpwg"})
    check("所有结果为正", all(v["z0_ohm"] > 0 for v in cmp_["results"].values()))

    print("=" * 90)
    print("H2 / 叠层深查")
    print("=" * 90)
    check("4 层叠层数量 18", len(tb.search_stackups(layer_count=4)) == 18)
    check("关键字筛选命中", len(tb.search_stackups(keyword="7628")) >= 1)
    sm = tb.stackup_signal_map("JLC04161H-7628", 50)
    check("信号层 = 4（2 外层微带 + 2 内层带状）",
          [l["signal_layer"] for l in sm["signal_layers"]] == ["L1", "L2", "L3", "L4"])
    check("可达范围下限 < 上限",
          all(l["achievable_z0_ohm"][0] < l["achievable_z0_ohm"][1] for l in sm["signal_layers"]))
    check("L1 50Ω 可行且线宽≈0.336",
          sm["signal_layers"][0]["feasible"] and abs(sm["signal_layers"][0]["target_width_mm"] - 0.3362) < 0.01,
          str(sm["signal_layers"][0]["target_width_mm"]))
    audit = tb.stackup_audit("JLC04161H-7628")
    check("7628 上下对称", audit["is_symmetric"] is True)
    check("厚度合计≈标称成品厚", abs(audit["total_layers_mm"] - audit["finished_thickness_mm"]) < 0.05)
    check("铜厚换算 1oz", audit["copper"][0]["oz"] == 1.0, str(audit["copper"][0]))
    pl = tb.stackup_plan("JLC04161H-7628", 50)
    check("stackup_plan 有可行层", pl["feasible_count"] >= 1, f"{pl['feasible_count']}/4")
    cmp2 = tb.stackup_compare(["JLC04161H-7628", "JLC04161H-3313"], 50)
    check("stackup_compare 每套都有行", len(cmp2["comparison"]) == 2 and all("feasible" in r for r in cmp2["comparison"]))
    check("未知叠层报错", _raises(lambda: tb.stackup_signal_map("NOPE")))

    print("=" * 90)
    print("H3 / 材料对比")
    print("=" * 90)
    mc = tb.material_compare("fr4", "ro4350b", dim=0.21, target_z0=50, freq_ghz=5.0)
    fr4, ro = mc["rows"][0], mc["rows"][1]
    check("低 Dk 材料线宽更宽", ro["width_mm"] > fr4["width_mm"],
          f"{fr4['width_mm']} -> {ro['width_mm']}mm")
    check("低损耗材料损耗更低", ro["total_loss_db_per_in"] < fr4["total_loss_db_per_in"],
          f"{fr4['total_loss_db_per_in']} -> {ro['total_loss_db_per_in']} dB/in")
    check("FR-4 @8GHz 不推荐", tb.material_advice("fr4", 8)["verdict"] == "不推荐")
    check("RT5880 @20GHz 可用", tb.material_advice("rt5880", 20)["verdict"] == "可用")

    print("=" * 90)
    print("H4 / SI 换算")
    print("=" * 90)
    b = tb.bandwidth_from_risetime(risetime_ns=0.1)
    check("0.1ns -> 3.5GHz", abs(b["f_knee_ghz"] - 3.5) < 1e-9)
    check("带宽回转上升时间", abs(tb.bandwidth_from_risetime(bandwidth_ghz=3.5)["risetime_ns"] - 0.1) < 1e-9)

    r = tb.reflection_vswr(50, 75)
    check("50/75: Γ=0.2", abs(r["reflection_coefficient"] - 0.2) < 1e-9)
    check("50/75: VSWR=1.5", abs(r["vswr"] - 1.5) < 1e-9)
    check("50/75: RL≈13.98dB", abs(r["return_loss_db"] - 13.98) < 0.02)

    check("串联端接 50-25=25Ω", abs(tb.termination_advice(50, 25)["series_resistor_ohm"] - 25) < 1e-9)
    check("驱动内阻≥Z0 无需串阻", tb.termination_advice(50, 60)["series_resistor_ohm"] <= 0)
    th = tb.termination_advice(50, 10, topology="thevenin", vdd=3.3, vth=1.65)
    check("Thevenin 并联等效=Z0", abs(th["r_parallel_ohm"] - 50) < 0.05, f"{th['r_parallel_ohm']}")
    par = tb.termination_advice(50, 10, topology="parallel", zload=100)
    check("并联端接 R=Z0||Z/(Z-Z0)=100", abs(par["parallel_resistor_ohm"] - 100) < 1e-9)

    lm = tb.length_matching("microstrip", 0.3, 0.21, 0.035, 4.4, (10,))
    check("等长表条目数", len(lm["length_diff_table"]) == 1)
    check("长度差=偏斜/延迟", abs(lm["length_diff_table"][0]["length_mm"] - 10 / lm["delay_ps_per_mm"]) < 0.01)

    ldt = tb.layer_delay_table("JLC04161H-7628")
    check("逐层延迟表 4 行且延迟为正",
          len(ldt["layers"]) == 4 and all(l["delay_ps_per_mm"] and l["delay_ps_per_mm"] > 0 for l in ldt["layers"]))

    cc = tb.current_capacity(current_a=1.0, delta_t_c=10, copper_oz=1.0)
    check("1A/10°C/1oz 外层 ≈ 0.30mm", abs(cc["required_width_mm"] - 0.3004) < 0.01, f"{cc['required_width_mm']}mm")
    cci = tb.current_capacity(current_a=1.0, delta_t_c=10, copper_oz=1.0, internal=True)
    check("内层同条件需要更宽", cci["required_width_mm"] > cc["required_width_mm"])
    back = tb.current_capacity(width_mm=cc["required_width_mm"], copper_oz=1.0)
    check("正反算自洽：该宽约走 1A", abs(back["max_current_a_at_delta_t"] - 1.0) < 0.02,
          f"{back['max_current_a_at_delta_t']}A")

    print("=" * 90)
    print("H5 / DFM 换算")
    print("=" * 90)
    check("25.4mm = 1inch", abs(tb.unit_convert(25.4, "mm", "inch")["result"] - 1.0) < 1e-9)
    check("10mil = 0.254mm", abs(tb.unit_convert(10, "mil", "mm")["result"] - 0.254) < 1e-9)
    check("1oz = 35μm", tb.copper_thickness(1)["thickness_um"] == 35.0)
    ep = tb.etch_profile(0.30, 0.035, 2.5)
    check("底宽 = 顶宽 - 2×铜厚/EF", abs(ep["bottom_width_mm"] - (0.30 - 2 * 0.035 / 2.5)) < 1e-9,
          f"{ep['bottom_width_mm']}mm")
    check("平均宽 = 顶宽 - 铜厚/EF", abs(ep["effective_avg_width_mm"] - (0.30 - 0.035 / 2.5)) < 1e-9)
    check("过窄线宽给出蚀断警告", bool(tb.etch_profile(0.02, 0.035)["warnings"]))
    ar = tb.aspect_ratio(0.2, 1.6)
    check("AR=8 落在常规档", abs(ar["aspect_ratio"] - 8) < 1e-9 and "常规" in ar["process_band"])
    check("AR=12 提示高纵横比", "高纵横比" in tb.aspect_ratio(0.13, 1.6)["process_band"])

    print("=" * 90)
    print("H6 / MCP 扩展工具注册与分发")
    print("=" * 90)
    names = [t["name"] for t in TOOLS]
    check("工具总数 634（34 工具组 + 300 计算 + 300 操作）", len(TOOLS) == 634, f"{len(TOOLS)}")
    check("工具名唯一", len(names) == len(set(names)))
    check("所有工具都有描述与 inputSchema",
          all(t.get("description") and t["inputSchema"].get("type") == "object" for t in TOOLS))

    sample_calls = [
        ("impedance_sweep", {"structure": "stripline", "w_values": [0.2, 0.3], "b": 0.66, "er": 4.5}),
        ("impedance_structure_compare", {"w": 0.25, "er": 4.4}),
        ("stackup_search", {"layer_count": 4}),
        ("stackup_signal_map", {"code": "JLC04161H-7628"}),
        ("stackup_plan", {"code": "JLC04161H-7628", "target_z0": 50}),
        ("stackup_compare", {"codes": ["JLC04161H-7628", "JLC04161H-3313"], "target_z0": 50}),
        ("stackup_audit", {"code": "JLC04161H-7628"}),
        ("material_list", {}),
        ("material_show", {"key": "ro4350b"}),
        ("material_advice", {"key": "fr4", "freq_ghz": 8}),
        ("material_compare", {"key_a": "fr4", "key_b": "ro4350b"}),
        ("loss_estimate", {"z0": 50, "w": 0.3362, "eps_eff": 3.3313, "df": 0.02, "length_mm": 100}),
        ("bandwidth_risetime", {"risetime_ns": 0.1}),
        ("termination_advice", {"z0": 50, "driver_zout": 20}),
        ("reflection_vswr", {"z0": 50, "zload": 75}),
        ("length_matching", {"structure": "microstrip", "w": 0.3, "dim": 0.21, "er": 4.4}),
        ("layer_delay_table", {"code": "JLC04161H-7628"}),
        ("current_capacity", {"current_a": 2, "copper_oz": 1}),
        ("unit_convert", {"value": 0.3362, "from_unit": "mm", "to_unit": "mil"}),
        ("copper_thickness", {"oz": 1}),
        ("etch_profile", {"top_width_mm": 0.30}),
        ("aspect_ratio", {"drill_mm": 0.2, "thickness_mm": 1.6}),
        ("report_markdown", {"target_z0": 50, "layer_count": 4, "top_n": 2}),
    ]
    for nm, ag in sample_calls:
        res, err = call(nm, ag)
        txt = res["content"][0]["text"]
        check(f"tools/call {nm}", (not err) and len(txt) > 20, txt[:60].replace("\n", " "))
    res_md, err_md = call("report_markdown", {"target_z0": 50, "layer_count": 4, "top_n": 2})
    check("report_markdown 输出 Markdown 报告",
          (not err_md) and "## 结论" in res_md["content"][0]["text"] and "## 必须说明的局限" in res_md["content"][0]["text"])

    print()
    print("-" * 90)
    if failures:
        print(f"失败 {len(failures)}/{count}: {failures}")
        return 1
    print(f"全部通过 {count}/{count}")
    return 0


def _raises(fn) -> bool:
    try:
        fn()
    except Exception:
        return True
    return False


if __name__ == "__main__":
    raise SystemExit(main())
