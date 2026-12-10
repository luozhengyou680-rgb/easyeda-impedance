"""传输线特性阻抗正解模型。

所有长度单位统一为 **毫米**，阻抗单位为 **欧姆**。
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
    """单次计算的完整结果，包含模型名、数值与所有警告。

    不提供"合格/不合格"这个字段，是刻意的设计：
    解析模型只能给出估算值，是否合格要由工程师对照板厂工艺判定。
    """

    model: str
    z0: float
    eps_eff: float
    params: dict
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "model": self.model,
            "z0_ohm": round(self.z0, 2),
            "eps_eff": round(self.eps_eff, 4),
            "params": self.params,
            "warnings": self.warnings,
        }


def _require_positive(**kw: float) -> None:
    for name, value in kw.items():
        if value is None or value <= 0:
            raise ValueError(f"{name} 必须为正数，收到 {value!r}")


# ---------------------------------------------------------------------------
# 微带线
# ---------------------------------------------------------------------------


def microstrip_eps_eff(w: float, h: float, er: float) -> float:
    """微带线有效介电常数（Hammerstad 简化式）。

    这是 IPC-2141 系列工具普遍采用的近似，与 Hammerstad-Jensen 的
    a/b 系数修正版有 <2% 差异。这里显式选简化式，是为了和公开计算器
    的 eps_eff 输出可直接对比。
    """
    _require_positive(w=w, h=h, er=er)
    u = w / h
    return (er + 1.0) / 2.0 + (er - 1.0) / 2.0 * (1.0 + 12.0 / u) ** -0.5


def microstrip_z0_ipc2141(w: float, h: float, t: float, er: float) -> ModelResult:
    """IPC-2141A 微带线特性阻抗。

        Z0 = 87 / sqrt(er + 1.41) * ln(5.98*h / (0.8*w + t))

    这是行业最常见的简化式，优点是各家计算器结果一致，方便对账；
    缺点是精度有限（W/H 偏离 1 附近时偏差可达 10%）。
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


def microstrip_z0_hammerstad(
    w: float, h: float, er: float, t: float = 0.0
) -> ModelResult:
    """Hammerstad-Jensen (1980) 微带线特性阻抗，本项目的主模型。

        u  = w/h
        a  = 1 + 1/49*ln((u^4 + (u/52)^2) / (u^4 + 0.432)) + 1/18.7*ln(1 + (u/18.1)^3)
        b  = 0.564*((er - 0.9)/(er + 3))^0.053
        ee = (er+1)/2 + (er-1)/2*(1 + 10/u)^(-a*b)
        F  = 6 + (2*pi - 6)*exp(-(30.666/u)^0.7528)
        Z0 = (eta0/(2*pi)) * ln(F/u + sqrt(1 + (2/u)^2)) / sqrt(ee)

    与精确准静态解相比，u<=1 时误差 <0.01%，u<=10 时 <0.03%。
    铜厚 t 在本模型中未修正（零厚度假设），故当 t/h 较大时给出警告。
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
    if t > 0 and t / h > 0.1:
        warnings.append(
            f"t/h={t / h:.3f} 偏大，本模型按零铜厚计算，实际阻抗会略低（约 1-3%）"
        )

    a = (
        1.0
        + 1.0 / 49.0 * math.log((u**4 + (u / 52.0) ** 2) / (u**4 + 0.432))
        + 1.0 / 18.7 * math.log(1.0 + (u / 18.1) ** 3)
    )
    b = 0.564 * ((er - 0.9) / (er + 3.0)) ** 0.053
    eps_eff = (er + 1.0) / 2.0 + (er - 1.0) / 2.0 * (1.0 + 10.0 / u) ** (-a * b)
    big_f = 6.0 + (2.0 * math.pi - 6.0) * math.exp(-((30.666 / u) ** 0.7528))
    z01 = (ETA0 / (2.0 * math.pi)) * math.log(big_f / u + math.sqrt(1.0 + (2.0 / u) ** 2))
    z0 = z01 / math.sqrt(eps_eff)

    return ModelResult(
        model="Hammerstad-Jensen 微带线",
        z0=z0,
        eps_eff=eps_eff,
        params={"w_mm": w, "h_mm": h, "t_mm": t, "er": er, "w_over_h": round(u, 4)},
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 带状线
# ---------------------------------------------------------------------------


def stripline_z0_ipc2141(w: float, b: float, t: float, er: float) -> ModelResult:
    """IPC-2141A 对称带状线特性阻抗（走线居中于两块参考平面之间）。

        Z0 = 60/sqrt(er) * ln(4*b / (0.67*pi*(0.8*w + t)))

    适用：W/(b-t) < 0.35 且 t/b < 0.25（两个条件均为严格小于）。
    带状线完全埋在介质中，故 eps_eff 直接等于 er。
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
