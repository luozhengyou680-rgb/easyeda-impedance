"""叠层规划器：把所有可下单叠层跑一遍，挑出能达成目标阻抗的方案。

这是本项目"规划"能力所在——不是算一个数，而是在真实工艺约束下
搜索可行解，并把每个解的代价摆出来让工程师选。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import microstrip_z0_hammerstad, stripline_z0_ipc2141
from .solve import solve_width_microstrip, solve_width_stripline
from .stackup import ALL_STACKUPS, Stackup, signal_path


@dataclass
class Plan:
    stackup_code: str
    layer_count: int
    finished_thickness_mm: float
    layer_ordinal: int
    structure: str
    target_z0: float
    feasible: bool
    width_mm: float | None = None
    achieved_z0: float | None = None
    delta_pct: float | None = None
    h_or_b_mm: float | None = None
    er: float | None = None
    t_mm: float = 0.035
    detail: str = ""
    warnings: list[str] = field(default_factory=list)
    cost_rank: int = 0

    def as_dict(self) -> dict:
        return {
            "stackup": self.stackup_code,
            "layers": self.layer_count,
            "finished_thickness_mm": self.finished_thickness_mm,
            "signal_layer": f"L{self.layer_ordinal}",
            "structure": self.structure,
            "target_z0_ohm": round(self.target_z0, 2),
            "feasible": self.feasible,
            "width_mm": None if self.width_mm is None else round(self.width_mm, 4),
            "achieved_z0_ohm": None if self.achieved_z0 is None else round(self.achieved_z0, 2),
            "delta_pct": None if self.delta_pct is None else round(self.delta_pct, 2),
            "h_or_b_mm": None if self.h_or_b_mm is None else round(self.h_or_b_mm, 4),
            "er": None if self.er is None else round(self.er, 2),
            "warnings": self.warnings,
            "derivation": self.detail,
        }


def _cost_rank(layer_count: int) -> int:
    """成本粗排：层数越少越便宜。四层=1，六层=2，更多层递减性价比。"""
    return max(1, (layer_count - 2) // 2)


def plan_single_ended(
    target_z0: float,
    layer_count: int | None = None,
    structure: str = "any",
    w_min: float = 0.10,
    w_max: float = 3.00,
    thickness_min: float | None = None,
    thickness_max: float | None = None,
    top_n: int = 5,
) -> list[Plan]:
    """搜索所有叠层与信号层，返回按匹配度排序的方案。

    structure: "any" | "microstrip" | "stripline"
    """
    if target_z0 <= 0:
        raise ValueError(f"target_z0 必须为正数，收到 {target_z0!r}")

    plans: list[Plan] = []

    for su in ALL_STACKUPS:
        if layer_count is not None and su.layer_count != layer_count:
            continue
        if thickness_min is not None and su.finished_thickness_mm < thickness_min:
            continue
        if thickness_max is not None and su.finished_thickness_mm > thickness_max:
            continue

        for ordinal in range(1, su.layer_count + 1):
            sp = signal_path(su, ordinal)
            if sp.structure == "unknown":
                continue
            if structure != "any" and sp.structure != structure:
                continue

            if sp.structure == "microstrip":
                res = solve_width_microstrip(
                    target_z0, h=sp.h, t=sp.t, er=sp.er, w_min=w_min, w_max=w_max
                )
                h_or_b = sp.h
            else:
                res = solve_width_stripline(
                    target_z0, b=sp.b, t=sp.t, er=sp.er, w_min=w_min, w_max=w_max
                )
                h_or_b = sp.b

            delta = None
            if res.feasible and res.achieved_z0 is not None:
                delta = (res.achieved_z0 - target_z0) / target_z0 * 100.0

            warnings = list(res.warnings or [])
            # 反解结果若超出 IPC-2141 适用范围，把警告带上来
            if res.feasible and sp.structure == "stripline" and res.width_mm is not None:
                chk = stripline_z0_ipc2141(res.width_mm, sp.b, sp.t, sp.er)
                warnings.extend(chk.warnings)
            if res.feasible and sp.structure == "microstrip" and res.width_mm is not None:
                chk = microstrip_z0_hammerstad(res.width_mm, sp.h, sp.er, sp.t)
                warnings.extend(chk.warnings)
            # 去重，保持出现顺序
            warnings = list(dict.fromkeys(warnings))

            # 四层板把内层当带状线用，意味着两块外层必须做地平面，
            # 不能同时走信号。这是真实代价，必须写进方案里。
            if su.layer_count == 4 and sp.structure == "stripline":
                warnings.append(
                    f"{su.code} 是 4 层板：L{ordinal} 做带状线，要求 L1 与 "
                    f"L{3 if ordinal == 2 else 1} 全部铺地，不能再走信号，可用布线层减少"
                )

            plans.append(
                Plan(
                    stackup_code=su.code,
                    layer_count=su.layer_count,
                    finished_thickness_mm=su.finished_thickness_mm,
                    layer_ordinal=ordinal,
                    structure=sp.structure,
                    target_z0=target_z0,
                    feasible=res.feasible,
                    width_mm=res.width_mm,
                    achieved_z0=res.achieved_z0,
                    delta_pct=delta,
                    h_or_b_mm=h_or_b,
                    er=sp.er,
                    t_mm=sp.t,
                    detail=sp.detail,
                    warnings=warnings,
                    cost_rank=_cost_rank(su.layer_count),
                )
            )

    plans.sort(
        key=lambda p: (
            0 if p.feasible else 1,          # 可行的排前面
            len(p.warnings),                 # 无警告的优先于"能做但超出模型适用范围"的
            abs(p.delta_pct) if p.delta_pct is not None else 999.0,
            p.cost_rank,                     # 同精度里选便宜的
            p.layer_ordinal,
        )
    )
    return plans[:top_n]


def summarize(plans: list[Plan]) -> str:
    """一段人读的摘要，用于 CLI 输出与报告开头。"""
    if not plans:
        return "没有任何叠层/信号层组合满足给定约束。建议放宽层数、板厚或工艺线宽限制。"

    feasible = [p for p in plans if p.feasible]
    if not feasible:
        best = plans[0]
        return (
            f"在所有候选中共 {len(plans)} 条路径都不满足目标，最接近的是 "
            f"{best.stackup_code} L{best.layer_ordinal}。需要调整目标或改用其他结构。"
        )

    best = feasible[0]
    return (
        f"最推荐：{best.stackup_code}（{best.layer_count} 层，成品厚 {best.finished_thickness_mm}mm）"
        f"的 L{best.layer_ordinal} 走 {best.structure}，线宽 {best.width_mm:.3f}mm，"
        f"达成 {best.achieved_z0:.2f}Ω。共找到 {len(feasible)} 个可行方案。"
    )
