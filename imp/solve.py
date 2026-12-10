"""反解：给定目标阻抗，求线宽。

统一用二分法。Z0 对线宽严格单调递减，二分在小尺度上比牛顿法更稳，
不会因为导数接近 0 而发散。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import (
    ModelResult,
    microstrip_z0_hammerstad,
    microstrip_z0_ipc2141,
    stripline_z0_ipc2141,
)

# 二分收敛阈值：0.1 um。远小于任何板厂蚀刻精度。
_WIDTH_TOL_MM = 1e-4
_MAX_ITER = 200


@dataclass
class SolveResult:
    """反解结果。

    feasible=False 表示：在给定工艺上下限内无法达成目标阻抗。
    此时 `alternatives` 会给出可行域边界与建议动作，而不是硬返回一个
    不可制造的线宽。
    """

    target_z0: float
    width_mm: float | None
    achieved_z0: float | None
    model: str
    feasible: bool
    range_min_z0: float | None = None
    range_max_z0: float | None = None
    alternatives: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "target_z0_ohm": round(self.target_z0, 2),
            "feasible": self.feasible,
            "width_mm": None if self.width_mm is None else round(self.width_mm, 4),
            "achieved_z0_ohm": None
            if self.achieved_z0 is None
            else round(self.achieved_z0, 2),
            "model": self.model,
            "achievable_range_ohm": None
            if self.feasible is False and self.range_min_z0 is None
            else [
                None if self.range_min_z0 is None else round(self.range_min_z0, 2),
                None if self.range_max_z0 is None else round(self.range_max_z0, 2),
            ],
            "alternatives": self.alternatives,
            "warnings": self.warnings,
        }


def _bisect(
    f,
    lo: float,
    hi: float,
    target: float,
    tol: float = _WIDTH_TOL_MM,
    max_iter: int = _MAX_ITER,
) -> float:
    """f(w) 在 [lo, hi] 上单调递减，求 f(w) = target 的 w。"""
    for _ in range(max_iter):
        mid = (lo + hi) / 2.0
        if hi - lo < tol:
            return mid
        if f(mid) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def solve_width_microstrip(
    target_z0: float,
    h: float,
    t: float,
    er: float,
    w_min: float = 0.10,
    w_max: float = 3.00,
    model: str = "hammerstad",
) -> SolveResult:
    """反解微带线线宽。

    w_min / w_max 为该板厂的工艺线宽上下限（mm）。默认值取常见能力：
    最小 0.10mm（4mil）、最大 3.00mm，使用时应当按实际板厂参数传入。
    """
    if target_z0 <= 0:
        raise ValueError(f"target_z0 必须为正数，收到 {target_z0!r}")
    if not (0 < w_min < w_max):
        raise ValueError(f"要求 0 < w_min < w_max，收到 w_min={w_min}, w_max={w_max}")

    if model == "hammerstad":
        calc = lambda w: microstrip_z0_hammerstad(w, h, er, t).z0
        label = "Hammerstad-Jensen 微带线"
    elif model == "ipc2141":
        calc = lambda w: microstrip_z0_ipc2141(w, h, t, er).z0
        label = "IPC-2141A 微带线"
    else:
        raise ValueError(f"未知 model: {model}（可选 hammerstad / ipc2141）")

    z_at_wmin = calc(w_min)  # 最细线 -> 最高阻抗
    z_at_wmax = calc(w_max)  # 最粗线 -> 最低阻抗

    if not (z_at_wmax <= target_z0 <= z_at_wmin):
        alts = [
            f"当前叠层在工艺线宽 [{w_min}, {w_max}] mm 内可实现的阻抗区间为 "
            f"[{z_at_wmax:.2f}, {z_at_wmin:.2f}] Ω，目标 {target_z0:.2f} Ω 落在区间外。",
            "可选方案 A：改叠层——增大介质厚度 h 以提高可达阻抗，或减小 h 以降低可达阻抗。",
            f"可选方案 B：放宽工艺——若板厂支持 <{w_min} mm 线宽，可使阻抗上探至 {z_at_wmin:.2f} Ω 以上。",
            "可选方案 C：改用带状线/共面波导结构，在同等叠层下获得不同的阻抗区间。",
        ]
        return SolveResult(
            target_z0=target_z0,
            width_mm=None,
            achieved_z0=None,
            model=label,
            feasible=False,
            range_min_z0=z_at_wmax,
            range_max_z0=z_at_wmin,
            alternatives=alts,
        )

    w = _bisect(calc, w_min, w_max, target_z0)
    achieved = calc(w)
    warnings: list[str] = []
    if abs(achieved - target_z0) / target_z0 > 0.01:
        warnings.append(
            f"反解回代后偏差 {(achieved - target_z0) / target_z0 * 100:+.2f}%，"
            "可能是模型在边界附近不连续所致，请复核"
        )
    return SolveResult(
        target_z0=target_z0,
        width_mm=w,
        achieved_z0=achieved,
        model=label,
        feasible=True,
        range_min_z0=z_at_wmax,
        range_max_z0=z_at_wmin,
        warnings=warnings,
    )


def solve_width_stripline(
    target_z0: float,
    b: float,
    t: float,
    er: float,
    w_min: float = 0.10,
    w_max: float = 3.00,
) -> SolveResult:
    """反解带状线线宽。b 为两块参考平面之间的总介质厚度（mm）。"""
    if target_z0 <= 0:
        raise ValueError(f"target_z0 必须为正数，收到 {target_z0!r}")
    if not (0 < w_min < w_max):
        raise ValueError(f"要求 0 < w_min < w_max，收到 w_min={w_min}, w_max={w_max}")

    calc = lambda w: stripline_z0_ipc2141(w, b, t, er).z0
    label = "IPC-2141A 带状线"

    z_at_wmin = calc(w_min)
    z_at_wmax = calc(w_max)

    if not (z_at_wmax <= target_z0 <= z_at_wmin):
        alts = [
            f"当前叠层在工艺线宽 [{w_min}, {w_max}] mm 内可实现的阻抗区间为 "
            f"[{z_at_wmax:.2f}, {z_at_wmin:.2f}] Ω，目标 {target_z0:.2f} Ω 落在区间外。",
            f"可选方案 A：减小板层间距 b（当前 {b} mm）以降低阻抗，注意会同时抬高成本与压合难度。",
            f"可选方案 B：增大 b 或增加层数以抬高阻抗。",
            "可选方案 C：将关键网络改为微带线（外层），可在同一板厚下获得更高的可达阻抗。",
        ]
        return SolveResult(
            target_z0=target_z0,
            width_mm=None,
            achieved_z0=None,
            model=label,
            feasible=False,
            range_min_z0=z_at_wmax,
            range_max_z0=z_at_wmin,
            alternatives=alts,
        )

    w = _bisect(calc, w_min, w_max, target_z0)
    achieved = calc(w)

    # 反解出线宽后必须回头检查带状线公式自身的适用范围
    warnings: list[str] = []
    detail = stripline_z0_ipc2141(w, b, t, er)
    warnings.extend(detail.warnings)
    if abs(achieved - target_z0) / target_z0 > 0.01:
        warnings.append(
            f"反解回代后偏差 {(achieved - target_z0) / target_z0 * 100:+.2f}%"
        )
    return SolveResult(
        target_z0=target_z0,
        width_mm=w,
        achieved_z0=achieved,
        model=label,
        feasible=True,
        range_min_z0=z_at_wmax,
        range_max_z0=z_at_wmin,
        warnings=warnings,
    )
