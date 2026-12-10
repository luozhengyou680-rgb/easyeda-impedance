"""二维准静态场求解器（有限差分，解拉普拉斯方程）。

为什么自己写
------------
解析公式（Hammerstad、IPC-2141）都有适用区间，差分对的耦合系数更是各家
经验式互相打架。与其在公式之间挑一个"看起来对"的，不如直接解场：

    对横截面解 ∇·(ε∇φ) = 0  →  求单位长度电容 C  →  Z0 = 1/(c·√(C·C0))

其中 C0 是把所有介质换成空气（εr=1）再解一次得到的电容。这是准静态 TEM
假设下的标准做法，不依赖任何经验系数。

副产品：差分对用奇模/偶模两次求解直接得到 Zdiff 与 Zcommon，
不需要猜耦合系数。

数值方法
--------
红黑排序的 SOR（逐次超松弛）。之所以不用"Jacobi + 过松弛"：
那个组合在 ω>1 时不稳定，实测会数值溢出。红黑排序本质是 Gauss-Seidel，
ω 可到 2，收敛也快得多。

局限（必须写清楚）
------------------
- 准静态：忽略色散与辐射。PCB 走线在 10GHz 以下基本成立。
- 二维：忽略走线方向的变化、过孔、参考平面开槽。
- 理想导体：不计铜箔粗糙度与表面阻抗。
- 截断边界：四周 Neumann，需把计算域放大，仍有小幅系统偏差。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

EPS0 = 8.8541878128e-12
C0_LIGHT = 299792458.0


@dataclass
class FieldResult:
    z0: float
    c_per_m: float
    c0_per_m: float
    eps_eff: float
    grid: tuple[int, int]
    iterations: int
    converged: bool
    note: str = ""

    def as_dict(self) -> dict:
        return {
            "model": "二维有限差分准静态场解",
            "z0_ohm": round(self.z0, 2),
            "eps_eff": round(self.eps_eff, 4),
            "grid": f"{self.grid[0]}x{self.grid[1]}",
            "iterations": self.iterations,
            "converged": self.converged,
            "note": self.note,
        }


@dataclass
class DiffFieldResult:
    z_diff: float
    z_common: float
    z0_odd: float
    z0_even: float
    eps_eff_odd: float
    iterations: int
    converged: bool
    grid: tuple[int, int] = (0, 0)

    def as_dict(self) -> dict:
        return {
            "model": "二维有限差分准静态场解（差分奇偶模）",
            "z_diff_ohm": round(self.z_diff, 2),
            "z_common_ohm": round(self.z_common, 2),
            "z0_odd_ohm": round(self.z0_odd, 2),
            "z0_even_ohm": round(self.z0_even, 2),
            "eps_eff_odd": round(self.eps_eff_odd, 4),
            "grid": f"{self.grid[0]}x{self.grid[1]}",
            "iterations": self.iterations,
            "converged": self.converged,
        }


# ---------------------------------------------------------------------------
# 求解内核
# ---------------------------------------------------------------------------


def _links(eps: np.ndarray):
    """四个方向的链接介电常数（用 edge padding，天然实现 Neumann 边界）。"""
    ex = 0.5 * (eps[:, :-1] + eps[:, 1:])
    ey = 0.5 * (eps[:-1, :] + eps[1:, :])
    wex = np.pad(ex, ((0, 0), (0, 1)), mode="edge")
    wwx = np.pad(ex, ((0, 0), (1, 0)), mode="edge")
    wey = np.pad(ey, ((0, 1), (0, 0)), mode="edge")
    wwy = np.pad(ey, ((1, 0), (0, 0)), mode="edge")
    return wex, wwx, wey, wwy


def _neighbors(p: np.ndarray):
    right = np.pad(p, ((0, 0), (0, 1)), mode="edge")[:, 1:]
    left = np.pad(p, ((0, 0), (1, 0)), mode="edge")[:, :-1]
    down = np.pad(p, ((0, 1), (0, 0)), mode="edge")[1:, :]
    up = np.pad(p, ((1, 0), (0, 0)), mode="edge")[:-1, :]
    return right, left, down, up


def _solve_laplace(
    eps: np.ndarray,
    fixed: np.ndarray,
    phi: np.ndarray,
    omega: float = 1.85,
    max_iter: int = 6000,
    tol: float = 1e-5,
) -> tuple[np.ndarray, int, bool]:
    """红黑排序 SOR 解 ∇·(ε∇φ)=0。"""
    ny, nx = eps.shape
    wex, wwx, wey, wwy = _links(eps)
    denom = wex + wwx + wey + wwy

    ii, jj = np.indices((ny, nx))
    free_mask = ~fixed
    parity = (ii + jj) % 2
    red = (parity == 0) & ~fixed
    black = (parity == 1) & ~fixed

    phi = phi.copy()
    converged = False
    it = 0

    for it in range(1, max_iter + 1):
        for sel in (red, black):
            right, left, down, up = _neighbors(phi)
            new = (wex * right + wwx * left + wey * down + wwy * up) / denom
            phi[sel] += omega * (new[sel] - phi[sel])

        if it % 50 == 0:
            right, left, down, up = _neighbors(phi)
            res = np.abs(
                denom * phi - (wex * right + wwx * left + wey * down + wwy * up)
            )
            scale = np.maximum(denom, 1e-12)
            ratio = np.where(free_mask, res / scale, 0.0)
            err = float(np.max(ratio))
            if err < tol:
                converged = True
                break

    return phi, it, converged


def _capacitance_energy(phi: np.ndarray, eps: np.ndarray, d: float, v: float = 1.0) -> float:
    """由场能量求单位长度电容：C = 2W/V²。

    W = 0.5·ε0·Σ εr·|∇φ|²·d²   （每个网格代表 d×d 的面积，取单位深度）
    """
    gx = (phi[:, 1:] - phi[:, :-1]) / d
    gy = (phi[1:, :] - phi[:-1, :]) / d
    ex_cell = 0.5 * (eps[:, :-1] + eps[:, 1:])
    ey_cell = 0.5 * (eps[:-1, :] + eps[1:, :])
    w = 0.5 * EPS0 * (np.sum(ex_cell * gx**2) + np.sum(ey_cell * gy**2)) * d * d
    return 2.0 * w / (v * v)


def _charge_on(phi: np.ndarray, eps: np.ndarray, mask: np.ndarray, v: float = 1.0) -> float:
    """导体电荷（V=1 时即该导体对地电容，单位 F/m）。

    每个与导体相邻的链接贡献 ε0·εr·Δφ（因为通量 = ε0εr·(Δφ/d)·(d·1)）。
    能量法在差分对里拿到的是两条线之和，所以要单独算 P 线的电荷。
    """
    phip = np.pad(phi, 1, mode="edge")
    epsp = np.pad(eps, 1, mode="edge")
    mkp = np.pad(mask, 1, mode="constant", constant_values=False)
    ny, nx = phi.shape
    total = 0.0
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        nb_phi = phip[1 + dy : 1 + dy + ny, 1 + dx : 1 + dx + nx]
        nb_eps = epsp[1 + dy : 1 + dy + ny, 1 + dx : 1 + dx + nx]
        nb_mask = mkp[1 + dy : 1 + dy + ny, 1 + dx : 1 + dx + nx]
        boundary = mask & ~nb_mask
        if not boundary.any():
            continue
        eps_link = 0.5 * (eps + nb_eps)
        total += float(np.sum(eps_link[boundary] * (phi[boundary] - nb_phi[boundary])))
    return EPS0 * total / v


# ---------------------------------------------------------------------------
# 几何
# ---------------------------------------------------------------------------


class Geometry:
    """一个横截面：节点介电常数 + 导体掩码 + 各导体电位。"""

    def __init__(self, eps: np.ndarray, d: float, conductors: dict[str, np.ndarray],
                 volts: dict[str, float]):
        self.eps = eps
        self.d = d
        self.conductors = conductors
        self.volts = volts

    @property
    def shape(self) -> tuple[int, int]:
        return self.eps.shape

    def fixed_mask(self) -> np.ndarray:
        mask = np.zeros_like(self.eps, dtype=bool)
        for m in self.conductors.values():
            mask |= m
        return mask

    def phi0(self) -> np.ndarray:
        phi = np.zeros_like(self.eps)
        for name, m in self.conductors.items():
            phi[m] = self.volts.get(name, 0.0)
        return phi


MAX_CELLS = 45000


def _dims(width: float, height: float, needs: list[tuple[float, int]]):
    """按"每个特征至少几个格子"选步长。

    needs 里每项是 (特征尺寸 mm, 该方向最少格子数)。步长取所有约束里最严的那个。

    为什么不是简单取最小特征/常数：介质厚度和线宽对精度的敏感度不同。
    基板厚度如果只有 3-4 格，有效介电常数会被明显低估（实测偏低 12%），
    所以给厚度单独设更严的格子数要求。
    """
    d = min(v / n for v, n in needs if v > 0)
    nx, ny = int(round(width / d)), int(round(height / d))
    if nx * ny > MAX_CELLS:
        scale = (nx * ny / MAX_CELLS) ** 0.5
        d *= scale
        nx, ny = int(round(width / d)), int(round(height / d))
    return d, max(nx, 8), max(ny, 8)


def _put(mask: np.ndarray, d: float, x0: float, x1: float, y0: float, y1: float) -> np.ndarray:
    ny, nx = mask.shape
    i0 = max(0, min(ny - 1, int(round(y0 / d))))
    i1 = max(i0 + 1, min(ny, int(round(y1 / d))))
    j0 = max(0, min(nx - 1, int(round(x0 / d))))
    j1 = max(j0 + 1, min(nx, int(round(x1 / d))))
    m = np.zeros((ny, nx), dtype=bool)
    m[i0:i1, j0:j1] = True
    return m


def _base(nx: int, ny: int, er: float, air_thickness: float, d: float) -> np.ndarray:
    eps = np.full((ny, nx), er, dtype=float)
    rows_air = int(round(air_thickness / d))
    if rows_air > 0:
        eps[: min(rows_air, ny), :] = 1.0
    return eps


def build_microstrip(w: float, h: float, t: float, er: float) -> Geometry:
    margin = max(6.0 * h, 4.0 * w)
    width = w + 2 * margin
    air = max(6.0 * h, 2.0 * t + 1.0)
    height = air + h
    d, nx, ny = _dims(width, height, [(w, 8), (h, 10)])
    t = max(t, 1.5 * d)
    eps = _base(nx, ny, er, air, d)
    cx = width / 2
    trace = _put(np.zeros((ny, nx), bool), d, cx - w / 2, cx + w / 2, air - t, air)
    ground = _put(np.zeros((ny, nx), bool), d, 0, width, height - d, height)
    return Geometry(eps, d, {"signal": trace, "ground": ground},
                    {"signal": 1.0, "ground": 0.0})


def build_stripline(w: float, b: float, t: float, er: float) -> Geometry:
    margin = max(4.0 * b, 4.0 * w)
    width = w + 2 * margin
    height = b
    d, nx, ny = _dims(width, height, [(w, 8), (b / 2.0, 10)])
    t = max(t, 1.5 * d)
    eps = np.full((ny, nx), er, dtype=float)
    cx, cy = width / 2, height / 2
    trace = _put(np.zeros((ny, nx), bool), d, cx - w / 2, cx + w / 2, cy - t / 2, cy + t / 2)
    gt = _put(np.zeros((ny, nx), bool), d, 0, width, 0, d)
    gb = _put(np.zeros((ny, nx), bool), d, 0, width, height - d, height)
    return Geometry(eps, d, {"signal": trace, "ground_top": gt, "ground_bottom": gb},
                    {"signal": 1.0, "ground_top": 0.0, "ground_bottom": 0.0})


def build_diff_pair(structure: str, w: float, s: float, dim: float, t: float,
                    er: float) -> Geometry:
    margin = max(4.0 * dim, 4.0 * (w + s))
    width = 2 * w + s + 2 * margin

    if structure == "microstrip":
        h = dim
        air = max(6.0 * h, 2.0 * t + 1.0)
        height = air + h
        d, nx, ny = _dims(width, height, [(w, 8), (s, 5), (h, 10)])
        t = max(t, 1.5 * d)
        eps = _base(nx, ny, er, air, d)
        cx = width / 2
        p = _put(np.zeros((ny, nx), bool), d, cx - s / 2 - w, cx - s / 2, air - t, air)
        n = _put(np.zeros((ny, nx), bool), d, cx + s / 2, cx + s / 2 + w, air - t, air)
        gnd = _put(np.zeros((ny, nx), bool), d, 0, width, height - d, height)
        return Geometry(eps, d, {"p": p, "n": n, "ground": gnd}, {"p": 1.0, "n": -1.0, "ground": 0.0})

    b = dim
    height = b
    d, nx, ny = _dims(width, height, [(w, 8), (s, 5), (b / 2.0, 10)])
    t = max(t, 1.5 * d)
    eps = np.full((ny, nx), er, dtype=float)
    cx, cy = width / 2, height / 2
    p = _put(np.zeros((ny, nx), bool), d, cx - s / 2 - w, cx - s / 2, cy - t / 2, cy + t / 2)
    n = _put(np.zeros((ny, nx), bool), d, cx + s / 2, cx + s / 2 + w, cy - t / 2, cy + t / 2)
    gt = _put(np.zeros((ny, nx), bool), d, 0, width, 0, d)
    gb = _put(np.zeros((ny, nx), bool), d, 0, width, height - d, height)
    return Geometry(eps, d, {"p": p, "n": n, "ground_top": gt, "ground_bottom": gb},
                    {"p": 1.0, "n": -1.0, "ground_top": 0.0, "ground_bottom": 0.0})


def build_cpw(w: float, g: float, h: float, er: float, back_ground: bool = True) -> Geometry:
    margin = max(6.0 * h, 4.0 * (w + 2 * g))
    width = w + 2 * g + 2 * margin
    air = max(6.0 * h, 1.0)
    height = air + h
    d, nx, ny = _dims(width, height, [(w, 8), (g, 6), (h, 10)])
    t = max(0.001, 1.5 * d)
    eps = _base(nx, ny, er, air, d)
    cx = width / 2
    y1, y0 = air, air - t

    trace = _put(np.zeros((ny, nx), bool), d, cx - w / 2, cx + w / 2, y0, y1)
    gl = _put(np.zeros((ny, nx), bool), d, 0, cx - w / 2 - g, y0, y1)
    gr = _put(np.zeros((ny, nx), bool), d, cx + w / 2 + g, width, y0, y1)
    conds = {"signal": trace, "ground_left": gl, "ground_right": gr}
    volts = {"signal": 1.0, "ground_left": 0.0, "ground_right": 0.0}
    if back_ground:
        conds["ground_back"] = _put(np.zeros((ny, nx), bool), d, 0, width, height - d, height)
        volts["ground_back"] = 0.0
    return Geometry(eps, d, conds, volts)


# ---------------------------------------------------------------------------
# 对外接口
# ---------------------------------------------------------------------------


def solve_geometry(geo: Geometry, max_iter: int = 6000, tol: float = 2e-7) -> FieldResult:
    fixed = geo.fixed_mask()

    phi, it, conv = _solve_laplace(geo.eps, fixed, geo.phi0(), max_iter=max_iter, tol=tol)
    c = _capacitance_energy(phi, geo.eps, geo.d)

    eps_air = np.ones_like(geo.eps)
    phi0, it0, conv0 = _solve_laplace(eps_air, fixed, geo.phi0(), max_iter=max_iter, tol=tol)
    c0 = _capacitance_energy(phi0, eps_air, geo.d)

    if c <= 0 or c0 <= 0:
        raise RuntimeError("求解得到非正电容，几何或网格设置有误")

    return FieldResult(
        z0=1.0 / (C0_LIGHT * math.sqrt(c * c0)),
        c_per_m=c,
        c0_per_m=c0,
        eps_eff=c / c0,
        grid=geo.shape,
        iterations=max(it, it0),
        converged=conv and conv0,
        note="准静态 TEM；理想导体；四周 Neumann 截断",
    )


def solve_diff_pair(geo: Geometry, max_iter: int = 6000, tol: float = 2e-7) -> DiffFieldResult:
    fixed = geo.fixed_mask()
    p_mask = geo.conductors["p"]
    n_mask = geo.conductors["n"]
    gnd = np.zeros_like(p_mask)
    for k, m in geo.conductors.items():
        if k not in ("p", "n"):
            gnd |= m

    def run(pv: float, nv: float, eps: np.ndarray) -> tuple[float, int, bool]:
        phi = np.zeros_like(eps)
        phi[p_mask] = pv
        phi[n_mask] = nv
        phi[gnd] = 0.0
        out, it, conv = _solve_laplace(eps, fixed, phi, max_iter=max_iter, tol=tol)
        return _charge_on(out, eps, p_mask, v=pv), it, conv

    c_odd, it1, c1 = run(1.0, -1.0, geo.eps)
    c0_odd, it2, c2 = run(1.0, -1.0, np.ones_like(geo.eps))
    c_even, it3, c3 = run(1.0, 1.0, geo.eps)
    c0_even, it4, c4 = run(1.0, 1.0, np.ones_like(geo.eps))

    c_odd, c0_odd = abs(c_odd), abs(c0_odd)
    c_even, c0_even = abs(c_even), abs(c0_even)

    z0_odd = 1.0 / (C0_LIGHT * math.sqrt(max(c_odd * c0_odd, 1e-30)))
    z0_even = 1.0 / (C0_LIGHT * math.sqrt(max(c_even * c0_even, 1e-30)))

    return DiffFieldResult(
        z_diff=2.0 * z0_odd,
        z_common=z0_even / 2.0,
        z0_odd=z0_odd,
        z0_even=z0_even,
        eps_eff_odd=abs(c_odd / c0_odd),
        iterations=max(it1, it2, it3, it4),
        converged=all([c1, c2, c3, c4]),
        grid=geo.shape,
    )


def microstrip_field(w: float, h: float, t: float, er: float) -> FieldResult:
    return solve_geometry(build_microstrip(w, h, t, er))


def stripline_field(w: float, b: float, t: float, er: float) -> FieldResult:
    return solve_geometry(build_stripline(w, b, t, er))


def cpw_field(w: float, g: float, h: float, er: float, back_ground: bool = True) -> FieldResult:
    return solve_geometry(build_cpw(w, g, h, er, back_ground=back_ground))


def diff_pair_field(structure: str, w: float, s: float, dim: float, t: float,
                    er: float) -> DiffFieldResult:
    return solve_diff_pair(build_diff_pair(structure, w, s, dim, t, er))
