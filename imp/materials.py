"""板材参数库与选材建议。

为什么单独做一个库
------------------
阻抗只跟 Dk（介电常数）有关，但一个真实工程还要回答：

- 这块板子用 FR-4 够不够？还是要上 Rogers？
- 高速信号在 5GHz 的损耗差多少 dB？
- Dk 随频率漂移，1GHz 算出来的线宽到 10GHz 还准不准？

这些都要有材料参数。数据来源统一为**厂商公开数据手册的典型值**，
不是拟合出来的数。任何一条都能拿手册核对。

重要提醒
--------
Dk/Df 是**批次相关**的，同一牌号不同压合批次可以差 0.1 以上。
本库用于方案比较与初算，量产必须以板厂提供的实测报告为准。
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Material:
    """一种板材的介电参数。"""

    key: str
    name: str
    dk: float
    df: float
    category: str          # "fr4" | "modified" | "ptfe" | "hydrocarbon" | "bt"
    dk_freq_ghz: float     # 上述 Dk 对应的测试频率
    source: str
    note: str = ""

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "dk": self.dk,
            "df": self.df,
            "category": self.category,
            "dk_at_ghz": self.dk_freq_ghz,
            "source": self.source,
            "note": self.note,
        }


# ---------------------------------------------------------------------------
# 数据表
# ---------------------------------------------------------------------------

MATERIALS: tuple[Material, ...] = (
    Material(
        "fr4",
        "FR-4（通用）",
        4.3,
        0.020,
        "fr4",
        1.0,
        "行业通用范围 4.2–4.6，取中值",
        "成本最低；Dk/Df 随批次与频率漂移大，不适合 >5GHz 的严格阻抗控制",
    ),
    Material(
        "fr4-high-tg",
        "FR-4 高 Tg（Tg≥170）",
        4.4,
        0.020,
        "fr4",
        1.0,
        "高 Tg 板材常见典型值",
        "耐热更好，介电性能与普通 FR-4 同一量级；多层板多次压合首选",
    ),
    Material(
        "s1141",
        "生益 S1141",
        4.4,
        0.020,
        "fr4",
        1.0,
        "生益科技 S1141 系列典型值",
        "国内用量极大的中端 FR-4，嘉立创等板厂常备",
    ),
    Material(
        "it180",
        "IT-180A（ITEQ）",
        4.1,
        0.016,
        "modified",
        1.0,
        "ITEQ IT-180A 典型值",
        "改性环氧，Df 比普通 FR-4 低约 20%，性价比路线",
    ),
    Material(
        "fr408",
        "Isola FR408",
        3.66,
        0.012,
        "modified",
        1.0,
        "Isola FR408 数据手册典型值",
        "低损耗改性环氧，可撑到 10Gbps 级链路",
    ),
    Material(
        "ro4350b",
        "Rogers RO4350B",
        3.48,
        0.0037,
        "hydrocarbon",
        10.0,
        "Rogers RO4350B 数据手册（10GHz）",
        "碳氢树脂+陶瓷填料，高频主力；与 FR-4 混压可做局部高频区",
    ),
    Material(
        "ro4003c",
        "Rogers RO4003C",
        3.38,
        0.0027,
        "hydrocarbon",
        10.0,
        "Rogers RO4003C 数据手册（10GHz）",
        "Df 更低，适合 >10GHz；机械性能偏脆，厚板注意",
    ),
    Material(
        "ro3003",
        "Rogers RO3003",
        3.00,
        0.0013,
        "ptfe",
        10.0,
        "Rogers RO3003 数据手册（10GHz）",
        "PTFE 体系，低 Dk 低 Df；适合毫米波，成本高",
    ),
    Material(
        "rt5880",
        "Rogers RT/duroid 5880",
        2.20,
        0.0009,
        "ptfe",
        10.0,
        "Rogers RT/duroid 5880 数据手册（10GHz）",
        "极低 Dk，线宽会很宽（同阻抗下约 FR-4 的 1.8 倍），毫米波常用",
    ),
)

MATERIAL_INDEX: dict[str, Material] = {m.key: m for m in MATERIALS}

CATEGORY_LABEL = {
    "fr4": "普通/高 Tg FR-4",
    "modified": "改性环氧（低损耗）",
    "hydrocarbon": "碳氢树脂（高频）",
    "ptfe": "PTFE（微波/毫米波）",
    "bt": "BT 树脂",
}


def get(key: str) -> Material:
    try:
        return MATERIAL_INDEX[key]
    except KeyError as exc:
        keys = ", ".join(MATERIAL_INDEX)
        raise KeyError(f"未知材料 {key!r}，可选：{keys}") from exc


def by_category(category: str) -> list[Material]:
    return [m for m in MATERIALS if m.category == category]


# ---------------------------------------------------------------------------
# 频率漂移
# ---------------------------------------------------------------------------


def dk_at_freq(material: Material, freq_ghz: float) -> float:
    """把材料标称 Dk 折算到目标频率。

    用的是宽频 Debye 的一阶近似：Dk 随频率单调下降，高频趋于 Dk∞。
    这里不做严格色散建模（需要厂商提供的 Dk-f 曲线），只做**方向性折算**：

        Dk(f) ≈ Dk_ref − k·log10(f / f_ref)

    k 取 0.10（FR-4 类宽频实测在 1→10GHz 约降 0.1–0.2 的典型量级）。

    为什么不一上来就做严格模型：严格的宽频 Debye 需要 Dk∞、Dk_s、τ 三个参数，
    厂商手册一般只给单频点。用单点数据硬套三参数模型属于"看起来精确的编造"。
    """
    if freq_ghz <= 0:
        raise ValueError(f"频率必须为正，收到 {freq_ghz!r}")
    k = 0.10 if material.category in ("fr4", "modified") else 0.03
    ratio = freq_ghz / material.dk_freq_ghz
    return material.dk - k * math.log10(ratio)


# ---------------------------------------------------------------------------
# 选材建议
# ---------------------------------------------------------------------------


@dataclass
class SelectionAdvice:
    material: Material
    freq_ghz: float
    dk: float
    verdict: str
    reason: str
    alternative: str | None

    def as_dict(self) -> dict:
        return {
            "material": self.material.name,
            "dk_used": round(self.dk, 3),
            "df": self.material.df,
            "freq_ghz": self.freq_ghz,
            "verdict": self.verdict,
            "reason": self.reason,
            "alternative": self.alternative,
        }


def advise(material_key: str, freq_ghz: float) -> SelectionAdvice:
    """按目标频率给一条"够不够用"的判断。

    判断依据是损耗与阻抗控制的工程经验阈值，不是标准条文：

    - < 1GHz：普通 FR-4 足够
    - 1–5GHz：看链路预算，普通 FR-4 勉强，建议改性环氧
    - 5–10GHz：必须低损耗材料（Df ≤ 0.01）
    - > 10GHz：PTFE / 碳氢体系
    """
    m = get(material_key)
    dk = dk_at_freq(m, freq_ghz)

    if freq_ghz <= 1.0:
        need = "fr4"
        reason = "1GHz 以下，普通 FR-4 的损耗与 Dk 漂移都在可接受范围"
    elif freq_ghz <= 5.0:
        need = "modified"
        reason = "1–5GHz，普通 FR-4 的 Df 会明显吃掉链路预算，建议改性环氧"
    elif freq_ghz <= 10.0:
        need = "hydrocarbon"
        reason = "5–10GHz 需要 Df ≤ 0.01 的低损耗材料，否则损耗主导"
    else:
        need = "ptfe"
        reason = "10GHz 以上建议 PTFE 或超低损耗碳氢体系"

    rank = {"fr4": 0, "modified": 1, "hydrocarbon": 2, "ptfe": 3}
    ok = rank[m.category] >= rank[need]

    if ok:
        verdict = "可用"
        alt = None
    else:
        verdict = "不推荐"
        alt = {
            "modified": "fr408 或 it180",
            "hydrocarbon": "ro4350b（性价比）或 ro4003c（更低损耗）",
            "ptfe": "ro3003 或 rt5880",
        }[need]

    return SelectionAdvice(
        material=m,
        freq_ghz=freq_ghz,
        dk=dk,
        verdict=verdict,
        reason=reason,
        alternative=alt,
    )
