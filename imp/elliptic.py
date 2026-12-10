"""完全椭圆积分 K(k)，用算术几何平均（AGM）实现。

为什么自己写而不依赖 scipy：
1. 本项目宣称零依赖，任何机器 clone 下来就能跑；
2. AGM 收敛极快（20 次内到双精度），实现只有十几行，比引入 numpy/scipy 更划算。

验证锚点（外部来源见 docs/参考值.md）：
    K(k')/K(k) 在 k=0.5 时应为 1.2793
"""

from __future__ import annotations

import math

_EPS = 1e-15
_MAX_ITER = 60


def ellip_k(k: float) -> float:
    """第一类完全椭圆积分 K(k)。

    K(k) = ∫₀^{π/2} dθ / sqrt(1 - k²sin²θ) = π / (2·AGM(1, k'))
    其中 k' = sqrt(1 - k²) 为互补模数。
    """
    if not (0.0 <= k < 1.0):
        raise ValueError(f"椭圆积分要求 0 <= k < 1，收到 {k!r}")
    a = 1.0
    b = math.sqrt(1.0 - k * k)
    for _ in range(_MAX_ITER):
        if abs(a - b) < _EPS:
            break
        a, b = (a + b) / 2.0, math.sqrt(a * b)
    return math.pi / (2.0 * a)


def ellip_ratio(k: float) -> float:
    """返回 K(k') / K(k)。

    CPW 阻抗公式里反复用到这个比值，单独抽出来便于加测试。
    """
    kp = math.sqrt(1.0 - k * k)
    return ellip_k(kp) / ellip_k(k)
