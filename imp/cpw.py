"""共面波导（CPW）与共面带状波导（CPWG）模型。

两种结构必须分开：
- CPW：中心导带 + 两侧间隙 + 同面地，**背面没有地平面**（或地平面很远）
- CPWG：在 CPW 基础上，背面还有地平面

它们的阻抗差别很大，混为一谈是常见错误。本模块强制调用方明确选一种。
"""

from __future__ import annotations

import math

from .elliptic import ellip_ratio
from .models import ModelResult

# CPW 阻抗公式的常数项：30π
_THIRTY_PI = 30.0 * math.pi


def _k_from_geometry(w: float, g: float) -> float:
    """形状系数 k = w / (w + 2g)。CPW 的阻抗只由这个比值决定。"""
    return w / (w + 2.0 * g)


def cpw_z0(w: float, g: float, er: float) -> ModelResult:
    """纯 CPW（背面无地平面、介质视为无限厚）。

        k  = w/(w+2g)
        k' = sqrt(1-k^2)
        ee = (er+1)/2
        Z0 = 30π / sqrt(ee) * K(k')/K(k)

    重要特性：Z0 只取决于 w/(w+2g) 这个比值，不取决于绝对尺寸。
    把 w 和 g 同时放大一倍，阻抗不变。这是 CPW 区别于微带线的地方。
    """
    if w <= 0 or g <= 0 or er < 1:
        raise ValueError(f"参数非法: w={w}, g={g}, er={er}")
    k = _k_from_geometry(w, g)
    if not (0.0 < k < 1.0):
        raise ValueError(f"形状系数越界: k={k}")

    eps_eff = (er + 1.0) / 2.0
    z0 = _THIRTY_PI / math.sqrt(eps_eff) * ellip_ratio(k)

    warnings: list[str] = []
    if g < 0.1:
        warnings.append(
            f"间隙 g={g}mm 小于 0.10mm，多数板厂蚀刻精度难以保证，实际阻抗会偏低"
        )
    if w / g > 10:
        warnings.append("w/g 过大，两侧地的约束变弱，场分布已接近微带线，建议改用微带模型")

    return ModelResult(
        model="CPW 共面波导（背面无地）",
        z0=z0,
        eps_eff=eps_eff,
        params={"w_mm": w, "g_mm": g, "er": er, "k": round(k, 6)},
        warnings=warnings,
    )


def cpwg_z0(w: float, g: float, h: float, er: float) -> ModelResult:
    """CPWG（带背面地平面的共面波导），Ghione-Naldi 形式。

        a = w/2, b = w/2 + g
        k  = a/b                        （= w/(w+2g)，与纯 CPW 一致）
        k3 = tanh(πa/2h) / tanh(πb/2h)
        ee = 1 + (er-1)/2 * [K(k')/K(k)] * [K(k3)/K(k3')]
        Z0 = 30π / sqrt(ee) * K(k')/K(k)

    背面地会把场拉向基板，因此 ee 高于纯 CPW、Z0 低于纯 CPW。
    """
    if w <= 0 or g <= 0 or h <= 0 or er < 1:
        raise ValueError(f"参数非法: w={w}, g={g}, h={h}, er={er}")

    a = w / 2.0
    b = w / 2.0 + g
    k = a / b
    k3 = math.tanh(math.pi * a / (2.0 * h)) / math.tanh(math.pi * b / (2.0 * h))
    if not (0.0 < k3 < 1.0):
        raise ValueError(f"k3 越界: {k3}，请检查 h 与几何尺寸是否合理")

    ratio_k = ellip_ratio(k)
    ratio_k3 = ellip_ratio(k3)
    eps_eff = 1.0 + (er - 1.0) / 2.0 * ratio_k / ratio_k3
    z0 = _THIRTY_PI / math.sqrt(eps_eff) * ratio_k

    warnings: list[str] = []
    if h > 4.0 * (w + 2.0 * g):
        warnings.append(
            f"基板厚度 h={h}mm 远大于线宽，背面地影响很小，结果应接近纯 CPW"
        )
    if g < 0.1:
        warnings.append(f"间隙 g={g}mm 小于 0.10mm，蚀刻公差会明显影响实际阻抗")

    return ModelResult(
        model="CPWG 共面波导（带背面地）",
        z0=z0,
        eps_eff=eps_eff,
        params={
            "w_mm": w,
            "g_mm": g,
            "h_mm": h,
            "er": er,
            "k": round(k, 6),
            "k3": round(k3, 6),
        },
        warnings=warnings,
    )
