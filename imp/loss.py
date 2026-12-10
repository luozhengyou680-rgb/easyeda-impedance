"""传输损耗估算：导体损耗 + 介质损耗 + 粗糙度修正。

用途
----
阻抗对了不等于能跑通。一条 50Ω 线在 5GHz 衰减多少 dB，决定了链路预算
够不够、要不要上 Retimer。这个模块给的是**量级正确的估算**，
用于方案比较与预算初筛，不替代矢量网络分析仪实测。

公式与出处
----------
导体损耗（宽线近似）：

    Rs  = √(π·f·μ0·ρ)              表面电阻
    α_c = Rs / (2·Z0·W)             Np/m
    K_r = 1 + (2/π)·atan(1.4·(Δ/δ)²)  粗糙度修正（Hammerstad）

介质损耗（工程通用式）：

    α_d (dB/inch) = 2.7 · f(GHz) · Df · √εeff

总损耗：α = α_c·K_r + α_d

已知近似
--------
- α_c 的 1/(2·Z0·W) 是"电流均匀铺满线宽"的宽线近似。线宽接近介质厚度时，
  电流会往边缘挤，实际损耗比此式高 10–30%。这里不做边缘修正，
  在结果里给出提醒。
- 未计入辐射损耗与表面波损耗（<10GHz 通常可忽略，毫米波不可忽略）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MU0 = 4 * math.pi * 1e-7
C_LIGHT = 299792458.0
CU_RESISTIVITY = 1.68e-8   # Ω·m，20°C
INCH = 0.0254

# 常见铜箔粗糙度（RMS，μm）
ROUGHNESS_TABLE = {
    "std": (1.5, "标准电解铜箔（未处理面，Rz≈5μm，RMS≈1.5μm）"),
    "vlp": (1.0, "VLP 低轮廓铜箔（RMS≈1.0μm）"),
    "hvlp": (0.5, "HVLP 超低轮廓铜箔（RMS≈0.5μm）"),
    "smooth": (0.1, "近似光滑（理论对照用）"),
}


@dataclass
class LossBreakdown:
    """一条线的损耗分解。"""

    freq_ghz: float
    z0: float
    width_mm: float
    eps_eff: float
    df: float
    roughness_key: str
    roughness_um: float

    conductor_db_per_in: float
    dielectric_db_per_in: float
    total_db_per_in: float

    conductor_db_per_m: float
    dielectric_db_per_in_raw: float
    roughness_factor: float
    skin_depth_um: float
    notes: list[str]

    def at_length(self, length_mm: float) -> dict:
        """给定走线长度（mm），算总衰减 dB。"""
        db = self.total_db_per_in * (length_mm / 1000.0 / INCH)
        return {
            "length_mm": round(length_mm, 2),
            "attenuation_db": round(db, 3),
            "amplitude_ratio": round(10 ** (-db / 20.0), 4),
        }

    def as_dict(self) -> dict:
        return {
            "freq_ghz": self.freq_ghz,
            "z0_ohm": round(self.z0, 2),
            "width_mm": round(self.width_mm, 4),
            "eps_eff": round(self.eps_eff, 4),
            "df": self.df,
            "conductor_db_per_in": round(self.conductor_db_per_in, 4),
            "dielectric_db_per_in": round(self.dielectric_db_per_in, 4),
            "total_db_per_in": round(self.total_db_per_in, 4),
            "conductor_db_per_m": round(self.conductor_db_per_m, 3),
            "roughness_factor": round(self.roughness_factor, 3),
            "roughness_um": self.roughness_um,
            "skin_depth_um": round(self.skin_depth_um, 3),
            "notes": self.notes,
        }


def surface_resistance(freq_ghz: float, resistivity: float = CU_RESISTIVITY) -> float:
    """表面电阻 Rs = √(π·f·μ0·ρ)，单位 Ω/□。"""
    if freq_ghz <= 0:
        raise ValueError(f"频率必须为正，收到 {freq_ghz!r}")
    return math.sqrt(math.pi * freq_ghz * 1e9 * MU0 * resistivity)


def skin_depth_um(freq_ghz: float, resistivity: float = CU_RESISTIVITY) -> float:
    """趋肤深度 δ = √(ρ/(π·f·μ0))，单位 μm。"""
    if freq_ghz <= 0:
        raise ValueError(f"频率必须为正，收到 {freq_ghz!r}")
    return math.sqrt(resistivity / (math.pi * freq_ghz * 1e9 * MU0)) * 1e6


def roughness_factor(freq_ghz: float, roughness_um: float,
                     resistivity: float = CU_RESISTIVITY) -> float:
    """Hammerstad 粗糙度修正系数。

    当趋肤深度大于粗糙度时，K_r 接近 1（电流还没"感知"到粗糙面）；
    当趋肤深度小于粗糙度，K_r 快速上升。
    """
    delta = skin_depth_um(freq_ghz, resistivity)
    if delta <= 0:
        return 1.0
    return 1.0 + (2.0 / math.pi) * math.atan(1.4 * (roughness_um / delta) ** 2)


def loss_breakdown(
    z0: float,
    width_mm: float,
    eps_eff: float,
    df: float,
    freq_ghz: float = 1.0,
    roughness: str = "std",
    resistivity: float = CU_RESISTIVITY,
) -> LossBreakdown:
    """算一条线的损耗分解。

    roughness: "std" | "vlp" | "hvlp" | "smooth"，或直接给 RMS μm 的 float
    """
    if isinstance(roughness, (int, float)):
        rough_um = float(roughness)
        rough_key = f"{roughness}um"
    else:
        try:
            rough_um, _desc = ROUGHNESS_TABLE[roughness]
        except KeyError as exc:
            raise KeyError(f"未知粗糙度档位 {roughness!r}，可选 {list(ROUGHNESS_TABLE)}") from exc
        rough_key = roughness

    rs = surface_resistance(freq_ghz, resistivity)
    w_m = width_mm / 1000.0
    alpha_c_np_m = rs / (2.0 * z0 * w_m)
    alpha_c_db_m = alpha_c_np_m * 8.686

    kr = roughness_factor(freq_ghz, rough_um, resistivity)
    alpha_c_corr = alpha_c_db_m * kr
    alpha_c_db_in = alpha_c_corr * INCH

    alpha_d_db_in = 2.7 * freq_ghz * df * math.sqrt(eps_eff)
    alpha_d_db_m = alpha_d_db_in / INCH

    notes = []
    if width_mm > 0:
        ratio = width_mm
        if ratio < 0.15:
            notes.append("线宽 <0.15mm，宽线近似偏乐观，实际导体损耗可能高 10–30%")
    if freq_ghz >= 10.0:
        notes.append("≥10GHz 时辐射与表面波损耗不可忽略，本模型未计入")
    if kr > 1.3:
        notes.append(
            f"粗糙度修正已放大导体损耗 {kr:.2f} 倍；换 HVLP 铜箔可明显改善"
        )

    return LossBreakdown(
        freq_ghz=freq_ghz,
        z0=z0,
        width_mm=width_mm,
        eps_eff=eps_eff,
        df=df,
        roughness_key=rough_key,
        roughness_um=rough_um,
        conductor_db_per_in=alpha_c_db_in,
        dielectric_db_per_in=alpha_d_db_in,
        total_db_per_in=alpha_c_db_in + alpha_d_db_in,
        conductor_db_per_m=alpha_c_corr,
        dielectric_db_per_in_raw=alpha_d_db_m,
        roughness_factor=kr,
        skin_depth_um=skin_depth_um(freq_ghz, resistivity),
        notes=notes,
    )


def sweep_frequency(
    z0: float,
    width_mm: float,
    eps_eff: float,
    df: float,
    freqs_ghz: tuple[float, ...] = (1.0, 2.5, 5.0, 10.0),
    roughness: str = "std",
) -> list[dict]:
    """扫一组频点，输出损耗对比表（做报告/画图用）。"""
    rows = []
    for f in freqs_ghz:
        b = loss_breakdown(z0, width_mm, eps_eff, df, f, roughness)
        rows.append(
            {
                "freq_ghz": f,
                "conductor_db_per_in": round(b.conductor_db_per_in, 4),
                "dielectric_db_per_in": round(b.dielectric_db_per_in, 4),
                "total_db_per_in": round(b.total_db_per_in, 4),
            }
        )
    return rows
