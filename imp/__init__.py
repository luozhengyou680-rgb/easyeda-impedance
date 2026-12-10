"""easyeda-impedance: 叠层与受控阻抗计算内核。

设计原则
--------
1. 只用标准库，零依赖，任何机器 `python -m imp` 就能跑。
2. 每个模型都必须声明适用区间；超出区间只给警告，不静默给结论。
3. 两条微带模型并列（Hammerstad-Jensen 为主，IPC-2141 为对照），
   差异本身就是要展示给工程师看的信息，不是要被抹平的误差。
"""

from .models import (
    ModelResult,
    microstrip_z0_hammerstad,
    microstrip_z0_ipc2141,
    microstrip_eps_eff,
    stripline_z0_ipc2141,
)
from .solve import solve_width_microstrip, solve_width_stripline

__all__ = [
    "ModelResult",
    "microstrip_z0_hammerstad",
    "microstrip_z0_ipc2141",
    "microstrip_eps_eff",
    "stripline_z0_ipc2141",
    "solve_width_microstrip",
    "solve_width_stripline",
]
__version__ = "0.1.0"
