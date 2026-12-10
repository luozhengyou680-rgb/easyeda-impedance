"""差分对处理。

这里刻意**不实现**一个"看起来精确"的差分阻抗公式。
原因：边缘耦合差分线的精确解需要解耦合传输线的偶模/奇模问题，
任何闭式近似（0.48·exp(-0.96s/h) 这类经验式）在不同线宽/介质配比下
误差都很大，而我们没有场求解器可以交叉验证。

所以本模块只做两件事，且都是恒等式级别的可靠计算：

1. 弱耦合上限：Zdiff_max = 2·Z0_single（间距趋大时的极限）
2. 给定耦合系数 k：Zdiff = 2·Z0_single·(1-k)

k 必须由使用者提供（来自板厂阻抗报告或场求解器）。我们不发明 k。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class DiffResult:
    target_zdiff: float
    k_assumed: float
    single_ended_target: float
    note: str


def suggest_single_ended_target(zdiff_target: float, k_assumed: float) -> DiffResult:
    """由差分目标与假设耦合系数，反推单端设计目标。

        Z0_single = Zdiff / (2·(1-k))

    k=0 时退化为最常用的 Z0 = Zdiff/2。
    """
    if zdiff_target <= 0:
        raise ValueError(f"zdiff_target 必须为正数，收到 {zdiff_target!r}")
    if not (0.0 <= k_assumed < 0.9):
        raise ValueError(f"k 应满足 0 <= k < 0.9，收到 {k_assumed!r}")
    se = zdiff_target / (2.0 * (1.0 - k_assumed))
    return DiffResult(
        target_zdiff=zdiff_target,
        k_assumed=k_assumed,
        single_ended_target=se,
        note=(
            f"按耦合系数 k={k_assumed:.2f} 反推，单端设计目标应为 {se:.2f}Ω。"
            "k 必须来自板厂阻抗报告或场求解器，本项目不自行假定其精确值。"
        ),
    )


def diff_sensitivity(se_z0: float, k_values: tuple[float, ...] = (0.0, 0.10, 0.20, 0.30)) -> list[dict]:
    """给定单端阻抗，列出不同耦合系数下的差分阻抗。

    给工程师看的是"不确定性的形状"，而不是一个假装确定的值。
    """
    out = []
    for k in k_values:
        out.append(
            {
                "k": round(k, 2),
                "zdiff_ohm": round(2.0 * se_z0 * (1.0 - k), 2),
                "coupling": "无耦合（间距很大）" if k == 0 else "",
            }
        )
    return out
