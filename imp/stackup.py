"""嘉立创可下单叠层库。

设计原则
--------
**每一条数据都要能追溯到出处。** 没有出处的不进这张表，宁可不支持也不能编。

本文件中的数值来源：
- 层结构与厚度：JLCPCB「具有阻抗控制的多层高精度 PCB」页面
  https://jlcpcb.com/hk/impedance/  抓取日期 2026-12-10
- 半固化片介电常数：同页面「预浸材料介电常数」表
- 芯板介电常数：同页面「磁芯介电常数 = 4.6」
- 成品板厚公差与通用性：嘉立创层压结构工具 tools.jlc.com 抓取日期 2026-12-10

使用注意
--------
叠层库给的是**标称值**。板厂实际压合后的介质厚度会落在公差带内，
所以本库的定位是"规划用"，不是"验收用"。
"""

from __future__ import annotations

from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# 材料参数（出处见模块 docstring）
# ---------------------------------------------------------------------------

# 半固化片（Prepreg）介电常数
PREPREG_ER = {
    "7628": 4.40,
    "3313": 4.10,
    "1080": 3.91,
    "2116": 4.16,
}

# 芯板（Core）介电常数
CORE_ER = 4.60

# 阻焊层介电常数（本版本尚未把阻焊计入计算，仅记录备用）
SOLDER_MASK_ER = 3.80


@dataclass(frozen=True)
class Layer:
    """叠层中的一层。

    kind: "copper" | "prepreg" | "core"
    er: 铜层为 None；介质层为该材料的介电常数
    """

    kind: str
    material: str
    thickness_mm: float
    er: float | None = None

    @property
    def is_copper(self) -> bool:
        return self.kind == "copper"


@dataclass(frozen=True)
class Stackup:
    """一套完整的叠层结构。"""

    code: str
    layers: tuple[Layer, ...]
    finished_thickness_mm: float
    note: str = ""
    source: str = "jlcpcb.com/hk/impedance (2026-12-10)"

    @property
    def layer_count(self) -> int:
        return sum(1 for x in self.layers if x.is_copper)

    @property
    def total_thickness_mm(self) -> float:
        return sum(x.thickness_mm for x in self.layers)

    def copper_indices(self) -> list[int]:
        """返回铜层在 layers 中的下标，按从上到下顺序。"""
        return [i for i, x in enumerate(self.layers) if x.is_copper]

    def describe(self) -> list[str]:
        out = []
        n = 0
        for i in self.layers:
            if i.is_copper:
                n += 1
                out.append(f"L{n}  {i.material:<16} {i.thickness_mm:.4f} mm")
            else:
                er = "" if i.er is None else f"  εr={i.er:.2f}"
                out.append(f"    {i.material:<16} {i.thickness_mm:.5f} mm{er}")
        return out


# ---------------------------------------------------------------------------
# 四层板（JLC04161H 系列）
# ---------------------------------------------------------------------------

_C = lambda t=0.035, m="1oz 铜": Layer("copper", m, t)  # noqa: E731
_C_INNER = lambda t=0.0152: Layer("copper", "0.5oz 内层铜", t)  # noqa: E731


def _four_layer(pp_mat: str, pp_t: float, core_t: float, code: str, note: str = "") -> Stackup:
    """按嘉立创四层板通用串法生成叠层：C / PP / C / Core / C / PP / C。"""
    layers = (
        _C(),
        Layer("prepreg", f"PP {pp_mat}", pp_t, PREPREG_ER[pp_mat]),
        _C_INNER(),
        Layer("core", "芯板 H/HOZ", core_t, CORE_ER),
        _C_INNER(),
        Layer("prepreg", f"PP {pp_mat}", pp_t, PREPREG_ER[pp_mat]),
        _C(),
    )
    finished = sum(x.thickness_mm for x in layers)
    return Stackup(code=code, layers=layers, finished_thickness_mm=round(finished, 3), note=note)


def _from_spec(code: str, top_pp: list[tuple[str, float]], core_t: float,
               bot_pp: list[tuple[str, float]] | None = None,
               note: str = "") -> Stackup:
    """按嘉立创原表的串法生成四层叠层。

    原表里有些方案上下不对称（如 JLC04161H-7628A：上面 7628+1080，下面 1080+7628），
    所以不能用一个"对称"生成器糊过去，必须显式列出上下半固化片顺序。
    bot_pp 为 None 时表示与 top_pp 对称。
    """
    bot = bot_pp if bot_pp is not None else list(reversed(top_pp))
    layers: list[Layer] = [_C()]
    for mat, th in top_pp:
        layers.append(Layer("prepreg", f"PP {mat}", th, PREPREG_ER[mat]))
    layers.append(_C_INNER())
    layers.append(Layer("core", "芯板 H/HOZ", core_t, CORE_ER))
    layers.append(_C_INNER())
    for mat, th in bot:
        layers.append(Layer("prepreg", f"PP {mat}", th, PREPREG_ER[mat]))
    layers.append(_C())
    total = sum(x.thickness_mm for x in layers)
    return Stackup(code=code, layers=tuple(layers), finished_thickness_mm=round(total, 3), note=note)


# 四层板：逐条对应 JLCPCB 阻抗叠层页上的编号（抓取日期 2026-12-10）
STACKUPS_4L: tuple[Stackup, ...] = (
    _from_spec("JLC04161H-7628", [("7628", 0.21040)], 1.065, note="通用推荐，1.6mm 四层首选"),
    _from_spec("JLC04161H-3313", [("3313", 0.09940)], 1.265, note="介质更薄，适合低阻抗或细线"),
    _from_spec("JLC04161H-1080", [("1080", 0.07640)], 1.265, note="介质最薄，阻抗偏低"),
    _from_spec("JLC04161H-2116", [("2116", 0.11640)], 1.265, note="介质厚度介于 3313 与 7628 之间"),
    _from_spec("JLC04161H-7628A",
               [("7628", 0.218), ("1080", 0.07640)], 0.865,
               note="上下不对称：外层厚 7628 + 内层 1080"),
    _from_spec("JLC04161H-3313A",
               [("3313", 0.107), ("3313", 0.09940)], 1.065,
               note="双 3313，总厚约 1.56mm"),
    _from_spec("JLC04161H-1080A",
               [("1080", 0.084), ("1080", 0.07640)], 1.065,
               note="双 1080，最薄介质组合"),
    _from_spec("JLC04161H-2116A",
               [("2116", 0.124), ("7628", 0.218), ("2116", 0.11640)], 0.6,
               note="三层半固化片，芯板薄，适合高阻抗"),
    _from_spec("JLC04161H-2116B",
               [("2116", 0.124), ("7628", 0.21040)], 0.865,
               note="2116 + 7628 组合"),
    _from_spec("JLC04161H-2116C",
               [("2116", 0.124), ("1080", 0.07640)], 1.065,
               note="2116 + 1080 组合"),
    _from_spec("JLC04161H-2116D",
               [("2116", 0.124), ("7628", 0.21040)], 0.7,
               note="芯板 0.7mm，中等厚度"),
    _from_spec("JLC04161H-2116E",
               [("2116", 0.124), ("2116", 0.11640)], 0.865,
               note="双 2116"),
    _from_spec("JLC04161H-7628B",
               [("7628", 0.218), ("7628", 0.218), ("2116", 0.11640)], 0.4,
               note="芯板 0.4mm + 三层半固化片，总厚约 1.6mm"),
    _from_spec("JLC04161H-7628C",
               [("7628", 0.218), ("7628", 0.218), ("7628", 0.21040)], 0.15,
               note="芯板极薄 0.15mm，靠半固化片堆厚度"),
    _from_spec("JLC04161H-7628E",
               [("7628", 0.218), ("7628", 0.21040)], 0.6,
               note="双 7628 + 0.6mm 芯板"),
    _from_spec("JLC04161H-7628F",
               [("7628", 0.218), ("7628", 0.218), ("7628", 0.21040)], 0.25,
               note="芯板 0.25mm"),
    _from_spec("JLC04161H-7628G",
               [("7628", 0.218), ("7628", 0.218), ("1080", 0.07640)], 0.5,
               note="7628×2 + 1080 + 0.5mm 芯板"),
    _from_spec("JLC04161H-1080B",
               [("1080", 0.084), ("1080", 0.084), ("1080", 0.07640)], 1.065,
               note="三层 1080，介质最薄且芯板厚"),
)


def _six(code: str, outer: list[tuple[str, float]], core_t: float,
         mid: list[tuple[str, float]], note: str = "") -> Stackup:
    """六层板：C / outerPP / C / Core / C / midPP / C / Core / C / outerPP / C。"""
    layers: list[Layer] = [_C()]
    for mat, th in outer:
        layers.append(Layer("prepreg", f"PP {mat}", th, PREPREG_ER[mat]))
    layers.append(_C_INNER())
    layers.append(Layer("core", "芯板 H/HOZ", core_t, CORE_ER))
    layers.append(_C_INNER())
    for mat, th in mid:
        layers.append(Layer("prepreg", f"PP {mat}", th, PREPREG_ER[mat]))
    layers.append(_C_INNER())
    layers.append(Layer("core", "芯板 H/HOZ", core_t, CORE_ER))
    layers.append(_C_INNER())
    for mat, th in reversed(outer):
        layers.append(Layer("prepreg", f"PP {mat}", th, PREPREG_ER[mat]))
    layers.append(_C())
    total = sum(x.thickness_mm for x in layers)
    return Stackup(code=code, layers=tuple(layers), finished_thickness_mm=round(total, 3), note=note)


STACKUPS_6L: tuple[Stackup, ...] = (
    _six("JLC06161H-3313", [("3313", 0.09940)], 0.55, [("2116", 0.1088)], "六层通用，介质较薄"),
    _six("JLC06161H-7628", [("7628", 0.21040)], 0.40, [("7628", 0.2028)], "外层介质厚，外层阻抗偏高"),
    _six("JLC06161H-1080", [("1080", 0.07640)], 0.55, [("7628", 0.21040)], "外层最薄，内层厚"),
    _six("JLC06161H-7628D", [("7628", 0.218), ("7628", 0.21040)], 0.20,
         [("7628", 0.20280)], "芯板极薄 0.2mm，外层双层半固化片"),
    _six("JLC06161H-2116A", [("2116", 0.11640)], 0.13,
         [("2116", 0.11640)], "芯板 0.13mm，适合高阻抗与薄板"),
)


ALL_STACKUPS: tuple[Stackup, ...] = STACKUPS_4L + STACKUPS_6L


# ---------------------------------------------------------------------------
# 从叠层推导传输线参数
# ---------------------------------------------------------------------------


@dataclass
class SignalPath:
    """某一铜层作为信号层时的传输线参数。

    structure: "microstrip"（外层微带）| "stripline"（内层带状线）| "unknown"
    h: 微带到参考层的介质厚度（mm），仅 microstrip 有效
    b: 两参考平面之间的总间距（mm，含信号层铜厚），仅 stripline 有效
    er: 等效介电常数。微带取该介质常数；带状线按厚度加权平均（近似）
    detail: 人读的推导说明，报告里会原样展示
    """

    stackup_code: str
    layer_index: int          # 铜层次序（1 起）
    structure: str
    h: float | None = None
    b: float | None = None
    t: float = 0.035
    er: float = 4.4
    detail: str = ""


def signal_path(stackup: Stackup, copper_ordinal: int) -> SignalPath:
    """给定叠层与铜层次序（1 = 顶层），推导该层作为信号层时的传输线参数。

    规则：
    - 上下都紧邻介质 -> 带状线，b = 上方介质 + 本层铜 + 下方介质
    - 只有一侧紧邻介质（另一侧是板外表面）-> 微带线，h = 该侧介质厚度
    """
    idxs = stackup.copper_indices()
    if not (1 <= copper_ordinal <= len(idxs)):
        raise ValueError(f"铜层次序越界: {copper_ordinal}，本叠层共 {len(idxs)} 层铜")

    pos = idxs[copper_ordinal - 1]
    copper = stackup.layers[pos]

    above: list[Layer] = []
    for i in range(pos - 1, -1, -1):
        if stackup.layers[i].is_copper:
            break
        above.append(stackup.layers[i])

    below: list[Layer] = []
    for i in range(pos + 1, len(stackup.layers)):
        if stackup.layers[i].is_copper:
            break
        below.append(stackup.layers[i])

    def weighted_er(layers: list[Layer]) -> tuple[float, float]:
        total = sum(x.thickness_mm for x in layers)
        acc = sum(x.thickness_mm * (x.er or 1.0) for x in layers)
        return total, (acc / total if total > 0 else 4.5)

    t = copper.thickness_mm

    if above and below:
        d_above, er_above = weighted_er(above)
        d_below, er_below = weighted_er(below)
        b = d_above + t + d_below
        er = (er_above * d_above + er_below * d_below) / (d_above + d_below)
        return SignalPath(
            stackup_code=stackup.code,
            layer_index=copper_ordinal,
            structure="stripline",
            b=b,
            t=t,
            er=er,
            detail=(
                f"L{copper_ordinal} 上下均有参考平面：上介质 {d_above:.4f}mm(εr≈{er_above:.2f}) "
                f"+ 本层铜 {t:.4f}mm + 下介质 {d_below:.4f}mm(εr≈{er_below:.2f}) "
                f"→ b={b:.4f}mm, εr≈{er:.2f}"
            ),
        )

    if below:
        d_below, er_below = weighted_er(below)
        return SignalPath(
            stackup_code=stackup.code,
            layer_index=copper_ordinal,
            structure="microstrip",
            h=d_below,
            t=t,
            er=er_below,
            detail=(
                f"L{copper_ordinal} 为外层，下方参考层介质 {d_below:.4f}mm(εr≈{er_below:.2f}) "
                f"→ h={d_below:.4f}mm, εr≈{er_below:.2f}"
            ),
        )

    if above:
        d_above, er_above = weighted_er(above)
        return SignalPath(
            stackup_code=stackup.code,
            layer_index=copper_ordinal,
            structure="microstrip",
            h=d_above,
            t=t,
            er=er_above,
            detail=(
                f"L{copper_ordinal} 为底层，上方参考层介质 {d_above:.4f}mm(εr≈{er_above:.2f}) "
                f"→ h={d_above:.4f}mm, εr≈{er_above:.2f}"
            ),
        )

    return SignalPath(
        stackup_code=stackup.code,
        layer_index=copper_ordinal,
        structure="unknown",
        detail=f"L{copper_ordinal} 上下均无介质，无法推导",
    )


def find_stackup(code: str) -> Stackup | None:
    for s in ALL_STACKUPS:
        if s.code.lower() == code.lower():
            return s
    return None
