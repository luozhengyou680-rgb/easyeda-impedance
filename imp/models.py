"""传输线特性阻抗正解模型。

所有长度单位统一为 **毫米**，阻抗单位为 **欧姆**。

关于"一个数还是区间"
------------------
微带线阻抗对铜厚敏感。零铜厚假设会把阻抗算高，全厚度修正会算低，
真实值落在两者之间。本模块同时给出两个端点与中点，而不是挑一个
数字假装精确——这个选择有实测依据，见 docs/参考值.md「锚点 3」。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# 自由空间波阻抗 (Ω)
ETA0 = 376.730313668

# Hammerstad-Jensen 微带模型的建议适用区间（W/H）
HJ_U_MIN = 0.1
HJ_U_MAX = 10.0

# IPC-2141A 微带模型的建议适用区间（W/H）
IPC_U_MIN = 0.1
IPC_U_MAX = 3.0

# IPC-2141A 带状线模型的两个硬门槛
STRIPLINE_W_OVER_BT_MAX = 0.35   # W/(B-T)
STRIPLINE_T_OVER_B_MAX = 0.25    # T/B


@dataclass
class ModelResult:
    """单次计算的完整结果。

    刻意不提供"合格/不合格"字段：解析模型只能给估算，
    是否合格要由工程师对照板厂工艺判定。
    """

    model: str
    z0: float
    eps_eff: float
    params: dict
    warnings: list[str] = field(default_factory=list)
    z0_low: float | None = None
    z0_high: float | None = None

    def as_dict(self) -> dict:
        d = {
            "model": self.model,
            "z0_ohm": round(self.z0, 2),
            "eps_eff": round(self.eps_eff, 4),
            "params": self.params,
            "warnings": self.warnings,
        }
        if self.z0_low is not None and self.z0_high is not None:
            d["z0_band_ohm"] = [round(self.z0_low, 2), round(self.z0_high, 2)]
        return d


def _require_positive(**kw: float) -> None:
    for name, value in kw.items():
        if value is None or value <= 0:
            raise ValueError(f"{name} 必须为正数，收到 {value!r}")


# ---------------------------------------------------------------------------
# 微带线
# ---------------------------------------------------------------------------


def microstrip_eps_eff(w: float, h: float, er: float) -> float:
    """微带线有效介电常数（Hammerstad 简化式）。"""
    _require_positive(w=w, h=h, er=er)
    u = w / h
    return (er + 1.0) / 2.0 + (er - 1.0) / 2.0 * (1.0 + 12.0 / u) ** -0.5


def _delta_w_over_h(u: float, t_over_h: float) -> float:
    """Hammerstad 的铜厚等效加宽修正 ΔW/h。

    铜不是零厚度的线，而是有厚度的导体，等效上比标称线宽更宽，
    所以修正后阻抗会降低。
    """
    if t_over_h <= 0:
        return 0.0
    coth_term = 1.0 / math.tanh(math.sqrt(6.517 * u)) ** 2
    inner = 1.0 + 4.0 * math.e / (t_over_h**2 * coth_term)
    return (t_over_h / math.pi) * math.log(inner)


def _hj_core(u: float, er: float) -> tuple[float, float]:
    """在给定 u=W/h 下算 (Z0, eps_eff)，零铜厚。"""
    a = (
        1.0
        + 1.0 / 49.0 * math.log((u**4 + (u / 52.0) ** 2) / (u**4 + 0.432))
        + 1.0 / 18.7 * math.log(1.0 + (u / 18.1) ** 3)
    )
    b = 0.564 * ((er - 0.9) / (er + 3.0)) ** 0.053
    eps_eff = (er + 1.0) / 2.0 + (er - 1.0) / 2.0 * (1.0 + 10.0 / u) ** (-a * b)
    big_f = 6.0 + (2.0 * math.pi - 6.0) * math.exp(-((30.666 / u) ** 0.7528))
    z01 = (ETA0 / (2.0 * math.pi)) * math.log(big_f / u + math.sqrt(1.0 + (2.0 / u) ** 2))
    return z01 / math.sqrt(eps_eff), eps_eff


def microstrip_z0_hammerstad(
    w: float, h: float, er: float, t: float = 0.0
) -> ModelResult:
    """Hammerstad-Jensen (1980) 微带线特性阻抗，本项目主模型。

        Z0(零铜厚) = (η0/2π)·ln(F/u + sqrt(1+(2/u)²)) / sqrt(εeff)
        Δu         = (t/h)/π · ln(1 + 4e / ((t/h)²·coth²(sqrt(6.517u))))
        Z0(含铜厚) = 用 u+Δu 重算

    与精确准静态解相比，u<=1 时误差 <0.01%，u<=10 时 <0.03%。

    返回值里 z0 取**含铜厚修正**的值，z0_low/z0_high 给出
    [含铜厚, 零铜厚] 区间，中点写在 params["z0_band_mid_ohm"]。

    注意：不含阻焊层影响。阻焊通常再使阻抗降低 1-3%。
    """
    _require_positive(w=w, h=h, er=er)
    if er < 1.0:
        raise ValueError(f"er 必须 >= 1，收到 {er!r}")

    u = w / h
    warnings: list[str] = []
    if not (HJ_U_MIN <= u <= HJ_U_MAX):
        warnings.append(
            f"W/H={u:.3f} 超出 Hammerstad-Jensen 建议区间 [{HJ_U_MIN}, {HJ_U_MAX}]，结果仅作参考"
        )
    if t > 0 and t / h > 0.25:
        warnings.append(f"t/h={t / h:.3f} 过大，铜厚修正可能失真，建议改用场求解器")

    z0_zero, eps_eff_zero = _hj_core(u, er)

    if t > 0:
        du = _delta_w_over_h(u, t / h)
        z0_corr, eps_eff_corr = _hj_core(u + du, er)
        mid = (z0_zero + z0_corr) / 2.0
    else:
        z0_corr, eps_eff_corr, mid = z0_zero, eps_eff_zero, z0_zero

    params = {
        "w_mm": w,
        "h_mm": h,
        "t_mm": t,
        "er": er,
        "w_over_h": round(u, 4),
        "z0_zero_thickness_ohm": round(z0_zero, 2),
        "z0_with_thickness_ohm": round(z0_corr, 2),
        "z0_band_mid_ohm": round(mid, 2),
    }

    return ModelResult(
        model="Hammerstad-Jensen 微带线（含铜厚修正）",
        z0=z0_corr,
        eps_eff=eps_eff_corr,
        params=params,
        warnings=warnings,
        z0_low=min(z0_corr, z0_zero),
        z0_high=max(z0_corr, z0_zero),
    )


def microstrip_z0_ipc2141(w: float, h: float, t: float, er: float) -> ModelResult:
    """IPC-2141A 微带线特性阻抗。

        Z0 = 87 / sqrt(er + 1.41) * ln(5.98*h / (0.8*w + t))

    行业最常见的简化式，各家计算器结果一致，方便对账；
    精度有限，W/H 偏离 1 时偏差可达 10%。
    """
    _require_positive(w=w, h=h, t=t, er=er)
    warnings: list[str] = []
    u = w / h
    if not (IPC_U_MIN <= u <= IPC_U_MAX):
        warnings.append(
            f"W/H={u:.3f} 超出 IPC-2141A 建议区间 [{IPC_U_MIN}, {IPC_U_MAX}]，结果仅作参考"
        )
    z0 = (87.0 / math.sqrt(er + 1.41)) * math.log(5.98 * h / (0.8 * w + t))
    return ModelResult(
        model="IPC-2141A 微带线",
        z0=z0,
        eps_eff=microstrip_eps_eff(w, h, er),
        params={"w_mm": w, "h_mm": h, "t_mm": t, "er": er, "w_over_h": round(u, 4)},
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 带状线
# ---------------------------------------------------------------------------


def stripline_z0_ipc2141(w: float, b: float, t: float, er: float) -> ModelResult:
    """IPC-2141A 对称带状线特性阻抗（走线居中于两块参考平面之间）。

        Z0 = 60/sqrt(er) * ln(4*b / (0.67*pi*(0.8*w + t)))

    适用：W/(b-t) < 0.35 且 t/b < 0.25（均为严格小于）。
    带状线完全埋在介质中，eps_eff 直接等于 er。
    """
    _require_positive(w=w, b=b, t=t, er=er)
    if b <= t:
        raise ValueError(f"板层间距 b({b}) 必须大于铜厚 t({t})")

    warnings: list[str] = []
    ratio = w / (b - t)
    if ratio >= STRIPLINE_W_OVER_BT_MAX:
        warnings.append(
            f"W/(b-t)={ratio:.3f} >= {STRIPLINE_W_OVER_BT_MAX}，超出 IPC-2141A 适用范围，"
            "线过宽，实际阻抗会偏离估算值"
        )
    if t / b >= STRIPLINE_T_OVER_B_MAX:
        warnings.append(
            f"t/b={t / b:.3f} >= {STRIPLINE_T_OVER_B_MAX}，铜厚占比过大，结果仅供参考"
        )

    z0 = (60.0 / math.sqrt(er)) * math.log(4.0 * b / (0.67 * math.pi * (0.8 * w + t)))
    return ModelResult(
        model="IPC-2141A 带状线",
        z0=z0,
        eps_eff=er,
        params={
            "w_mm": w,
            "b_mm": b,
            "t_mm": t,
            "er": er,
            "w_over_b_minus_t": round(ratio, 4),
        },
        warnings=warnings,
    )
