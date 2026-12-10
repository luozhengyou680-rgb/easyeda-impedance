"""工程量化：阻抗公差预算、传播延迟、趋肤深度。

为什么这些值得单独做一个模块
----------------------------
"线宽 0.336mm 达成 50Ω" 只是半句话。工程师真正要回答的是：

- 板厂蚀刻公差 ±0.02mm，我的阻抗会漂多少？
- 如果我只要 50Ω±10%，允许线宽漂多少？
- 这条线跑 5GHz，四分之一波长多长？要不要考虑分布效应？
- 1oz 铜在 1GHz 的趋肤深度是多少，会不会已经比铜厚还薄？

这些都由确定性公式给出，不依赖任何模型拟合，可被第三方独立复核。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .models import microstrip_z0_hammerstad, stripline_z0_ipc2141

C_LIGHT = 299792458.0
MU0 = 4 * math.pi * 1e-7
CU_RESISTIVITY = 1.68e-8  # Ω·m，20°C 退火铜


# ---------------------------------------------------------------------------
# 阻抗公差预算
# ---------------------------------------------------------------------------


@dataclass
class ToleranceBudget:
    """线宽公差与阻抗公差的双向换算结果。"""

    structure: str
    nominal_width_mm: float
    nominal_z0: float
    sensitivity_ohm_per_mm: float   # dZ0/dW
    etch_tol_mm: float
    z0_spread_ohm: float            # 由蚀刻公差引起的阻抗漂移
    z0_spread_pct: float
    allowed_z_pct: float
    allowed_width_tol_mm: float     # 由允许阻抗误差反推的线宽公差

    def as_dict(self) -> dict:
        return {
            "structure": self.structure,
            "nominal_width_mm": round(self.nominal_width_mm, 4),
            "nominal_z0_ohm": round(self.nominal_z0, 2),
            "sensitivity_ohm_per_mm": round(self.sensitivity_ohm_per_mm, 2),
            "etch_tolerance_mm": round(self.etch_tol_mm, 4),
            "z0_spread_from_etch_ohm": round(self.z0_spread_ohm, 2),
            "z0_spread_from_etch_pct": round(self.z0_spread_pct, 2),
            "allowed_z_tolerance_pct": round(self.allowed_z_pct, 2),
            "allowed_width_tolerance_mm": round(self.allowed_width_tol_mm, 4),
            "verdict": (
                "板厂蚀刻公差可满足阻抗要求"
                if self.z0_spread_pct <= self.allowed_z_pct
                else "板厂蚀刻公差超出阻抗要求，需放宽阻抗公差或改用更宽线/更薄介质"
            ),
        }


def _z0_fn(structure: str, dim: float, t: float, er: float, model: str = "hammerstad"):
    if structure == "microstrip":
        fn = lambda w: microstrip_z0_hammerstad(w, dim, er, t).z0
        if model == "ipc2141":
            from .models import microstrip_z0_ipc2141

            fn = lambda w: microstrip_z0_ipc2141(w, dim, t, er).z0
        return fn
    return lambda w: stripline_z0_ipc2141(w, dim, t, er).z0


def tolerance_budget(
    structure: str,
    width_mm: float,
    dim: float,
    t: float,
    er: float,
    etch_tol_mm: float = 0.02,
    allowed_z_pct: float = 10.0,
    model: str = "hammerstad",
) -> ToleranceBudget:
    """算阻抗公差预算。

    structure: "microstrip"（dim=h）| "stripline"（dim=b）

    做法：
    1. 中心差分求 dZ0/dW（步长取线宽的 1%，足够小又不被数值噪声淹没）
    2. 蚀刻公差 × 灵敏度 = 阻抗漂移
    3. 允许阻抗误差 / 灵敏度 = 允许线宽公差
    """
    fn = _z0_fn(structure, dim, t, er, model)
    z_nom = fn(width_mm)

    dw = max(width_mm * 0.01, 1e-4)
    z_hi = fn(width_mm + dw)
    z_lo = fn(width_mm - dw)
    dz_dw = (z_hi - z_lo) / (2 * dw)   # 负值：线宽增大，阻抗下降

    spread = abs(dz_dw) * etch_tol_mm
    spread_pct = spread / z_nom * 100.0
    allowed_dw = (allowed_z_pct / 100.0) * z_nom / abs(dz_dw)

    return ToleranceBudget(
        structure=structure,
        nominal_width_mm=width_mm,
        nominal_z0=z_nom,
        sensitivity_ohm_per_mm=dz_dw,
        etch_tol_mm=etch_tol_mm,
        z0_spread_ohm=spread,
        z0_spread_pct=spread_pct,
        allowed_z_pct=allowed_z_pct,
        allowed_width_tol_mm=allowed_dw,
    )


# ---------------------------------------------------------------------------
# 传播特性
# ---------------------------------------------------------------------------


def propagation_delay_ps_per_mm(eps_eff: float) -> float:
    """传播延迟（ps/mm）。

        t_pd = √εeff / c = 3.3356·√εeff  ps/mm
    """
    if eps_eff <= 0:
        raise ValueError(f"eps_eff 必须为正，收到 {eps_eff!r}")
    return math.sqrt(eps_eff) / C_LIGHT * 1e12 / 1000.0


def quarter_wave_mm(freq_ghz: float, eps_eff: float) -> float:
    """四分之一波长（mm）。超过这个长度就该按传输线处理，而不是当导线。"""
    if freq_ghz <= 0:
        raise ValueError(f"频率必须为正，收到 {freq_ghz!r}")
    lam = C_LIGHT / (freq_ghz * 1e9) / math.sqrt(eps_eff)
    return lam / 4.0 * 1000.0  # m -> mm


def skin_depth_um(freq_ghz: float, resistivity: float = CU_RESISTIVITY) -> float:
    """趋肤深度（μm）。

        δ = √(ρ / (π·f·μ0))
    """
    if freq_ghz <= 0:
        raise ValueError(f"频率必须为正，收到 {freq_ghz!r}")
    f = freq_ghz * 1e9
    return math.sqrt(resistivity / (math.pi * f * MU0)) * 1e6


@dataclass
class ElectricalProfile:
    eps_eff: float
    z0: float
    delay_ps_per_mm: float
    freq_ghz: float
    quarter_wave_mm: float
    skin_depth_um: float
    copper_thickness_um: float
    skin_note: str

    def as_dict(self) -> dict:
        return {
            "eps_eff": round(self.eps_eff, 4),
            "z0_ohm": round(self.z0, 2),
            "delay_ps_per_mm": round(self.delay_ps_per_mm, 3),
            "freq_ghz": self.freq_ghz,
            "quarter_wave_mm": round(self.quarter_wave_mm, 2),
            "skin_depth_um": round(self.skin_depth_um, 3),
            "copper_thickness_um": self.copper_thickness_um,
            "skin_note": self.skin_note,
        }


def electrical_profile(
    structure: str,
    width_mm: float,
    dim: float,
    t: float,
    er: float,
    freq_ghz: float = 1.0,
) -> ElectricalProfile:
    """一次给出阻抗、延迟、四分之一波长与趋肤深度。"""
    if structure == "microstrip":
        r = microstrip_z0_hammerstad(width_mm, dim, er, t)
    else:
        r = stripline_z0_ipc2141(width_mm, dim, t, er)

    eps_eff = r.eps_eff
    delay = propagation_delay_ps_per_mm(eps_eff)
    qw = quarter_wave_mm(freq_ghz, eps_eff)
    sd = skin_depth_um(freq_ghz)
    t_um = t * 1000.0

    if sd < t_um:
        note = (
            f"趋肤深度 {sd:.2f}μm 小于铜厚 {t_um:.1f}μm，电流集中在表面，"
            "铜箔粗糙度会明显增加损耗，但阻抗基本不受影响"
        )
    else:
        note = (
            f"趋肤深度 {sd:.2f}μm 大于铜厚 {t_um:.1f}μm，电流充满整个铜层厚度，"
            "此频段属低频区"
        )

    return ElectricalProfile(
        eps_eff=eps_eff,
        z0=r.z0,
        delay_ps_per_mm=delay,
        freq_ghz=freq_ghz,
        quarter_wave_mm=qw,
        skin_depth_um=sd,
        copper_thickness_um=t_um,
        skin_note=note,
    )
