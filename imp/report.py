"""把规划结果输出成一份给人看的 Markdown 报告。

报告的目标不是好看，是**可复核**：每个数字后面都要能追到叠层推导和工艺约束。
"""

from __future__ import annotations

from datetime import date

from .plan import Plan


def _fmt(v, digits=3, unit="") -> str:
    if v is None:
        return "—"
    return f"{v:.{digits}f}{unit}"


def render_report(
    target_z0: float,
    plans: list[Plan],
    w_min: float,
    w_max: float,
    layer_filter: int | None = None,
    structure_filter: str = "any",
    title: str | None = None,
) -> str:
    lines: list[str] = []
    head = title or f"{target_z0:.0f}Ω 单端阻抗叠层规划报告"
    lines.append(f"# {head}")
    lines.append("")
    lines.append(f"- 生成日期：{date.today().isoformat()}")
    lines.append(f"- 目标阻抗：**{target_z0:.2f} Ω**（单端）")
    lines.append(f"- 工艺线宽约束：{w_min:.3f} – {w_max:.3f} mm")
    lines.append(
        f"- 筛选条件：层数={'不限' if layer_filter is None else layer_filter}，"
        f"结构={'不限' if structure_filter == 'any' else structure_filter}"
    )
    lines.append("")

    feasible = [p for p in plans if p.feasible]
    if not plans:
        lines.append("## 结论")
        lines.append("")
        lines.append("在给定约束下**没有任何**叠层/信号层组合可行。建议放宽层数、板厚或线宽限制。")
        return "\n".join(lines) + "\n"

    lines.append("## 结论")
    lines.append("")
    if feasible:
        best = feasible[0]
        lines.append(
            f"推荐 **{best.stackup_code}**（{best.layer_count} 层，成品厚 "
            f"{best.finished_thickness_mm:.2f}mm）的 **L{best.layer_ordinal}** 走 "
            f"{best.structure}，线宽 **{best.width_mm:.3f} mm**，"
            f"达成 **{best.achieved_z0:.2f} Ω**。"
        )
        lines.append("")
        lines.append(f"共找到 {len(feasible)} 个可行方案，按匹配度与成本排序如下。")
    else:
        lines.append("**没有可行方案。** 所有候选都超出工艺可达范围，请看文末的不可行清单与备选建议。")
    lines.append("")

    lines.append("## 方案对比")
    lines.append("")
    lines.append("| # | 叠层 | 层数 | 信号层 | 结构 | 线宽 (mm) | 达成 (Ω) | 偏差 | 依据 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for i, p in enumerate(plans, 1):
        flag = "" if p.feasible else " ⚠️不可行"
        lines.append(
            f"| {i} | {p.stackup_code} | {p.layer_count} | L{p.layer_ordinal} | "
            f"{p.structure} | {_fmt(p.width_mm, 3)} | {_fmt(p.achieved_z0, 2)}{flag} | "
            f"{_fmt(p.delta_pct, 2, '%')} | h/b={_fmt(p.h_or_b_mm, 4)}mm, εr={_fmt(p.er, 2)} |"
        )
    lines.append("")

    lines.append("## 推导依据")
    lines.append("")
    for i, p in enumerate(plans, 1):
        lines.append(f"{i}. **{p.stackup_code} L{p.layer_ordinal}**（{p.structure}）：{p.detail}")
    lines.append("")

    warned = [p for p in plans if p.warnings]
    if warned:
        lines.append("## 需要注意的警告")
        lines.append("")
        for p in warned:
            for wmsg in p.warnings:
                lines.append(f"- {p.stackup_code} L{p.layer_ordinal}：{wmsg}")
        lines.append("")

    lines.append("## 必须说明的局限")
    lines.append("")
    lines.append("1. 本报告用**解析模型**估算，不是场求解器。微带线用 Hammerstad-Jensen，带状线用 IPC-2141A。")
    lines.append("2. 叠层厚度是**标称值**。板厂压合后介质厚度落在公差带内，实际阻抗会随之偏移。")
    lines.append("3. 未计入**阻焊层**与**铜箔粗糙度**。两者通常使实际阻抗比估算低 1–4%。")
    lines.append("4. 结论应作为**投板前规划**使用。受控阻抗的最终确认请以板厂 TDR 实测或场求解器结果为准。")
    lines.append("")
    return "\n".join(lines) + "\n"
