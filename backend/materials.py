"""Material presets for Traditional & Aluminum (GETO 6061-T6) formwork per TCVN 4453:1995.

Includes 35+ real-world Vietnamese joist sections:
- box_single:   Thép hộp đơn (30×60 → 60×120)
- box_double:   2 thanh thép hộp gộp đôi (2×40×40 → 2×50×100)
- steel_shape:  Thép hình I / U (I100, I120, I150, U80, U100, U120, 2×U100)
- timber:       Gỗ xẻ đơn & gộp đôi (50×50 → 100×100, 2×50×100)

Unit conventions:
- Dimensions: mm | Area (A): mm^2 | Inertia (I/J): mm^4 | Modulus (W): mm^3
- E, f/R, tau: MPa (N/mm^2) | Self-weight (g): kN/m^2 or kN/m | Capacity: kN
"""

from __future__ import annotations
import math
from typing import Dict, Any, List


def _box_section(b: float, h: float, t: float, bars: int = 1) -> Dict[str, float]:
    bi = b - 2.0 * t
    hi = h - 2.0 * t
    area = (b * h - bi * hi) * bars
    ix = ((b * (h ** 3) - bi * (hi ** 3)) / 12.0) * bars
    wx = (2.0 * ix / h)
    weight_kn_m = round(area * 7.85e-5, 4)
    return {
        "b": b,
        "h": h,
        "t": t,
        "bars": bars,
        "A": round(area, 2),
        "I": round(ix, 2),
        "W": round(wx, 2),
        "g_kn_m": weight_kn_m,
    }


def _solid_section(b: float, h: float, bars: int = 1, unit_weight_kn_m3: float = 6.5) -> Dict[str, float]:
    area = b * h * bars
    ix = (b * (h ** 3) / 12.0) * bars
    wx = (b * (h ** 2) / 6.0) * bars
    weight_kn_m = round(area * unit_weight_kn_m3 * 1e-6, 4)
    return {
        "b": b,
        "h": h,
        "t": 0.0,
        "bars": bars,
        "A": round(area, 2),
        "I": round(ix, 2),
        "W": round(wx, 2),
        "g_kn_m": weight_kn_m,
    }


def _pipe_section(d_out: float, t: float) -> Dict[str, float]:
    d_in = d_out - 2.0 * t
    area = math.pi / 4.0 * (d_out ** 2 - d_in ** 2)
    ix = math.pi / 64.0 * (d_out ** 4 - d_in ** 4)
    i_rad = math.sqrt(ix / area)
    return {
        "d_out": d_out,
        "t": t,
        "d_in": d_in,
        "A": round(area, 2),
        "I": round(ix, 2),
        "i_rad": round(i_rad, 2),
    }


# TCVN 5575:2012 Appendix D.8 buckling factor phi(lambda) for Q235 (f_y = 235 MPa)
_PHI_TABLE_Q235: List[tuple[float, float]] = [
    (0.0, 1.000), (10.0, 0.990), (20.0, 0.970), (30.0, 0.942), (40.0, 0.908),
    (50.0, 0.866), (60.0, 0.816), (70.0, 0.758), (80.0, 0.691), (90.0, 0.619),
    (100.0, 0.547), (110.0, 0.483), (120.0, 0.427), (123.64, 0.4065), (130.0, 0.371),
    (140.0, 0.324), (150.0, 0.283), (152.45, 0.274), (160.0, 0.249), (170.0, 0.220),
    (180.0, 0.196), (190.0, 0.176), (200.0, 0.158), (210.0, 0.144), (220.0, 0.131),
]


def phi_tcvn5575(lam: float) -> float:
    if lam <= 0:
        return 1.0
    if lam >= _PHI_TABLE_Q235[-1][0]:
        return _PHI_TABLE_Q235[-1][1]
    for idx in range(len(_PHI_TABLE_Q235) - 1):
        l0, p0 = _PHI_TABLE_Q235[idx]
        l1, p1 = _PHI_TABLE_Q235[idx + 1]
        if l0 <= lam <= l1:
            t = (lam - l0) / (l1 - l0)
            return round(p0 + t * (p1 - p0), 4)
    return 0.131


ALUMINUM_SPEC: Dict[str, Any] = {
    "system_name": "GETO Aluminium Formwork System (6061-T6)",
    "E": 70000.0,
    "f": 200.0,
    "g_vk": 0.20,
    "def_limit_mm": 3.0,
    "face": {"name": "Tấm mặt nhôm 6061-T6", "t": 4.0, "W": 2.67, "J": 5.33},
    "rib": {"name": "Sườn đứng nhôm 63.5×6", "b": 6.0, "h": 63.5, "W": 4032.25, "J": 128023.94},
    "frame": {"name": "Sườn khung nhôm 63.5×8", "b": 8.0, "h": 63.5, "W": 5376.33, "J": 170694.92},
}

PANELS: List[Dict[str, Any]] = [
    {"id": "ply_12", "name": "Ván ép phủ phim 12mm", "short": "Phủ phim 12", "t": 12.0, "E": 5500.0, "f": 18.0, "tau": 2.0, "g_kn_m2": 0.08, "is_wood": True},
    {"id": "ply_15", "name": "Ván ép phủ phim 15mm", "short": "Phủ phim 15", "t": 15.0, "E": 5500.0, "f": 18.0, "tau": 2.0, "g_kn_m2": 0.10, "is_wood": True},
    {"id": "ply_18", "name": "Ván ép phủ phim 18mm", "short": "Phủ phim 18", "t": 18.0, "E": 5500.0, "f": 18.0, "tau": 2.0, "g_kn_m2": 0.12, "is_wood": True},
    {"id": "ply_21", "name": "Ván ép phủ phim 21mm", "short": "Phủ phim 21", "t": 21.0, "E": 5500.0, "f": 18.0, "tau": 2.0, "g_kn_m2": 0.14, "is_wood": True},
    {"id": "timber_25", "name": "Ván gỗ nhóm IV dày 25mm", "short": "Gỗ 25mm", "t": 25.0, "E": 10000.0, "f": 13.0, "tau": 2.4, "g_kn_m2": 0.16, "is_wood": True},
    {"id": "timber_30", "name": "Ván gỗ nhóm IV dày 30mm", "short": "Gỗ 30mm", "t": 30.0, "E": 10000.0, "f": 13.0, "tau": 2.4, "g_kn_m2": 0.19, "is_wood": True},
]

# Tấm ván khuôn thép định hình có gân tăng cứng (đặc trưng quy đổi trên dải rộng 1 m)
STEEL_PANELS: List[Dict[str, Any]] = [
    {"id": "steel_300x55x2.0", "name": "Thép định hình 300×55×2.0", "short": "300×55×2.0", "t": 55.0, "E": 210000.0, "f": 210.0, "W_1m": 21667.0, "J_1m": 893000.0, "g_kn_m2": 0.35},
    {"id": "steel_300x55x2.5", "name": "Thép định hình 300×55×2.5", "short": "300×55×2.5", "t": 55.0, "E": 210000.0, "f": 210.0, "W_1m": 26500.0, "J_1m": 1090000.0, "g_kn_m2": 0.42},
    {"id": "steel_300x55x3.0", "name": "Thép định hình 300×55×3.0", "short": "300×55×3.0", "t": 55.0, "E": 210000.0, "f": 210.0, "W_1m": 31200.0, "J_1m": 1290000.0, "g_kn_m2": 0.49},
    {"id": "steel_250x55x2.0", "name": "Thép định hình 250×55×2.0", "short": "250×55×2.0", "t": 55.0, "E": 210000.0, "f": 210.0, "W_1m": 24200.0, "J_1m": 995000.0, "g_kn_m2": 0.38},
]

JOISTS: List[Dict[str, Any]] = [
    # --- Thép hộp đơn (box_single) ---
    {"id": "box_30x60x1.4", "name": "Thép hộp 30×60×1.4", "short": "30×60×1.4", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(30, 60, 1.4, 1)},
    {"id": "box_30x60x1.8", "name": "Thép hộp 30×60×1.8", "short": "30×60×1.8", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(30, 60, 1.8, 1)},
    {"id": "box_40x40x1.4", "name": "Thép hộp 40×40×1.4", "short": "40×40×1.4", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(40, 40, 1.4, 1)},
    {"id": "box_40x40x1.8", "name": "Thép hộp 40×40×1.8", "short": "40×40×1.8", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(40, 40, 1.8, 1)},
    {"id": "box_40x40x2.0", "name": "Thép hộp 40×40×2.0", "short": "40×40×2.0", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(40, 40, 2.0, 1)},
    {"id": "box_40x80x1.8", "name": "Thép hộp 40×80×1.8", "short": "40×80×1.8", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(40, 80, 1.8, 1)},
    {"id": "box_40x80x2.0", "name": "Thép hộp 40×80×2.0", "short": "40×80×2.0", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(40, 80, 2.0, 1)},
    {"id": "box_50x50x1.4", "name": "Thép hộp 50×50×1.4", "short": "50×50×1.4", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 50, 1.4, 1)},
    {"id": "box_50x50x1.8", "name": "Thép hộp 50×50×1.8", "short": "50×50×1.8", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 50, 1.8, 1)},
    {"id": "box_50x50x2.0", "name": "Thép hộp 50×50×2.0", "short": "50×50×2.0", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 50, 2.0, 1)},
    {"id": "box_50x50x2.5", "name": "Thép hộp 50×50×2.5", "short": "50×50×2.5", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 50, 2.5, 1)},
    {"id": "box_50x100x1.8", "name": "Thép hộp 50×100×1.8", "short": "50×100×1.8", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 100, 1.8, 1)},
    {"id": "box_50x100x2.0", "name": "Thép hộp 50×100×2.0", "short": "50×100×2.0", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 100, 2.0, 1)},
    {"id": "box_50x100x2.5", "name": "Thép hộp 50×100×2.5", "short": "50×100×2.5", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 100, 2.5, 1)},
    {"id": "box_50x100x3.0", "name": "Thép hộp 50×100×3.0", "short": "50×100×3.0", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 100, 3.0, 1)},
    {"id": "box_60x120x2.0", "name": "Thép hộp 60×120×2.0", "short": "60×120×2.0", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(60, 120, 2.0, 1)},
    {"id": "box_60x120x2.5", "name": "Thép hộp 60×120×2.5", "short": "60×120×2.5", "category": "box_single", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(60, 120, 2.5, 1)},

    # --- 2 thanh thép hộp gộp đôi (box_double, bars=2) ---
    {"id": "box2_40x40x1.8", "name": "2×Thép hộp 40×40×1.8", "short": "2×40×40×1.8", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(40, 40, 1.8, 2)},
    {"id": "box2_40x40x2.0", "name": "2×Thép hộp 40×40×2.0", "short": "2×40×40×2.0", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(40, 40, 2.0, 2)},
    {"id": "box2_40x80x1.8", "name": "2×Thép hộp 40×80×1.8", "short": "2×40×80×1.8", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(40, 80, 1.8, 2)},
    {"id": "box2_40x80x2.0", "name": "2×Thép hộp 40×80×2.0", "short": "2×40×80×2.0", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(40, 80, 2.0, 2)},
    {"id": "box2_50x50x1.8", "name": "2×Thép hộp 50×50×1.8", "short": "2×50×50×1.8", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 50, 1.8, 2)},
    {"id": "box2_50x50x2.0", "name": "2×Thép hộp 50×50×2.0", "short": "2×50×50×2.0", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 50, 2.0, 2)},
    {"id": "box2_50x50x2.5", "name": "2×Thép hộp 50×50×2.5", "short": "2×50×50×2.5", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 50, 2.5, 2)},
    {"id": "box2_50x100x1.8", "name": "2×Thép hộp 50×100×1.8", "short": "2×50×100×1.8", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 100, 1.8, 2)},
    {"id": "box2_50x100x2.0", "name": "2×Thép hộp 50×100×2.0", "short": "2×50×100×2.0", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 100, 2.0, 2)},
    {"id": "box2_50x100x2.5", "name": "2×Thép hộp 50×100×2.5", "short": "2×50×100×2.5", "category": "box_double", "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False, **_box_section(50, 100, 2.5, 2)},

    # --- Thép hình I / U (steel_shape) ---
    {"id": "steel_I100", "name": "Thép hình I100", "short": "I100", "category": "steel_shape", "b": 55.0, "h": 100.0, "t": 4.5, "bars": 1, "A": 1200.0, "I": 1.98e6, "W": 39.7e3, "g_kn_m": 0.094, "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False},
    {"id": "steel_I120", "name": "Thép hình I120", "short": "I120", "category": "steel_shape", "b": 64.0, "h": 120.0, "t": 4.8, "bars": 1, "A": 1470.0, "I": 3.50e6, "W": 58.4e3, "g_kn_m": 0.115, "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False},
    {"id": "steel_I150", "name": "Thép hình I150", "short": "I150", "category": "steel_shape", "b": 75.0, "h": 150.0, "t": 5.0, "bars": 1, "A": 1785.0, "I": 6.66e6, "W": 88.8e3, "g_kn_m": 0.140, "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False},
    {"id": "steel_U80", "name": "Thép hình U80", "short": "U80", "category": "steel_shape", "b": 40.0, "h": 80.0, "t": 4.5, "bars": 1, "A": 898.0, "I": 0.894e6, "W": 22.4e3, "g_kn_m": 0.071, "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False},
    {"id": "steel_U100", "name": "Thép hình U100", "short": "U100", "category": "steel_shape", "b": 46.0, "h": 100.0, "t": 4.5, "bars": 1, "A": 1090.0, "I": 1.74e6, "W": 34.8e3, "g_kn_m": 0.086, "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False},
    {"id": "steel_U120", "name": "Thép hình U120", "short": "U120", "category": "steel_shape", "b": 52.0, "h": 120.0, "t": 4.8, "bars": 1, "A": 1330.0, "I": 3.04e6, "W": 50.6e3, "g_kn_m": 0.104, "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False},
    {"id": "steel_2xU100", "name": "2×Thép hình U100", "short": "2×U100", "category": "steel_shape", "b": 46.0, "h": 100.0, "t": 4.5, "bars": 2, "A": 2180.0, "I": 3.48e6, "W": 69.6e3, "g_kn_m": 0.172, "E": 210000.0, "f": 210.0, "tau": 120.0, "is_wood": False},

    # --- Gỗ xẻ đơn & gộp đôi (timber) ---
    {"id": "timber_50x50", "name": "Gỗ xẻ 50×50", "short": "Gỗ 50×50", "category": "timber", "E": 10000.0, "f": 13.0, "tau": 2.4, "is_wood": True, **_solid_section(50, 50, 1)},
    {"id": "timber_50x100", "name": "Gỗ xẻ 50×100", "short": "Gỗ 50×100", "category": "timber", "E": 10000.0, "f": 13.0, "tau": 2.4, "is_wood": True, **_solid_section(50, 100, 1)},
    {"id": "timber_60x120", "name": "Gỗ xẻ 60×120", "short": "Gỗ 60×120", "category": "timber", "E": 10000.0, "f": 13.0, "tau": 2.4, "is_wood": True, **_solid_section(60, 120, 1)},
    {"id": "timber_80x120", "name": "Gỗ xẻ 80×120", "short": "Gỗ 80×120", "category": "timber", "E": 10000.0, "f": 13.0, "tau": 2.4, "is_wood": True, **_solid_section(80, 120, 1)},
    {"id": "timber_100x100", "name": "Gỗ xẻ 100×100", "short": "Gỗ 100×100", "category": "timber", "E": 10000.0, "f": 13.0, "tau": 2.4, "is_wood": True, **_solid_section(100, 100, 1)},
    {"id": "timber2_50x100", "name": "2×Gỗ xẻ 50×100", "short": "2×Gỗ 50×100", "category": "timber", "E": 10000.0, "f": 13.0, "tau": 2.4, "is_wood": True, **_solid_section(50, 100, 2)},
]

PROPS: List[Dict[str, Any]] = [
    {"id": "giao_nem_d49", "name": "Giáo nêm D49", "short": "Giáo nêm", "capacity_kn": 25.0, "note": "Thép ống D49×2.0"},
    {"id": "giao_pal", "name": "Giáo PAL (Chịu lực)", "short": "Giáo PAL", "capacity_kn": 35.0, "note": "Chịu tải lớn"},
    {"id": "giao_ringlock", "name": "Giáo Ringlock D48", "short": "Ringlock", "capacity_kn": 40.0, "note": "Thép ống D48×3.2"},
    {"id": "giao_khung_h", "name": "Giáo khung chữ H", "short": "Giáo H", "capacity_kn": 20.0, "note": "Thép ống D42×2.0"},
    {"id": "cay_chong_don", "name": "Cây chống đơn D49", "short": "Chống D49", "capacity_kn": 15.0, "note": "Tăng đơ tiêu chuẩn"},
    {"id": "cay_chong_d60", "name": "Cây chống nặng D60", "short": "Chống D60", "capacity_kn": 28.0, "note": "Tăng đơ tải nặng"},
]

STEEL_PROPS_Q235: List[Dict[str, Any]] = [
    {"id": "q235_d48x4", "name": "Cột chống GETO D48×4.0 (Q235)", "short": "D48×4.0", "fy": 235.0, "mu": 0.75, "head_h": 125.0, **_pipe_section(48.0, 4.0)},
    {"id": "q235_d48x3.2", "name": "Cột chống thép D48×3.2 (Q235)", "short": "D48×3.2", "fy": 235.0, "mu": 0.75, "head_h": 125.0, **_pipe_section(48.0, 3.2)},
    {"id": "q235_d60x3.2", "name": "Cột chống thép D60×3.2 (Q235)", "short": "D60×3.2", "fy": 235.0, "mu": 0.75, "head_h": 125.0, **_pipe_section(60.0, 3.2)},
    {"id": "q235_d60x4", "name": "Cột chống thép D60×4.0 (Q235)", "short": "D60×4.0", "fy": 235.0, "mu": 0.75, "head_h": 125.0, **_pipe_section(60.0, 4.0)},
]

FLAT_TIES: List[Dict[str, Any]] = [
    {"id": "la_18x2.5", "name": "Thanh la 18×2.5 (lỗ D9)", "short": "La 18×2.5", "b": 18.0, "t": 2.5, "d_hole": 9.0, "fy": 600.0, "gamma_m": 1.05},
    {"id": "la_20x3.0", "name": "Thanh la 20×3.0 (lỗ D9)", "short": "La 20×3.0", "b": 20.0, "t": 3.0, "d_hole": 9.0, "fy": 600.0, "gamma_m": 1.05},
    {"id": "la_25x3.0", "name": "Thanh la 25×3.0 (lỗ D9)", "short": "La 25×3.0", "b": 25.0, "t": 3.0, "d_hole": 9.0, "fy": 600.0, "gamma_m": 1.05},
]

TIE_RODS: List[Dict[str, Any]] = [
    {"id": "ty_d12", "name": "Ty ren D12", "short": "D12", "capacity_kn": 25.45, "diameter_mm": 12.0, "ft": 225.0},
    {"id": "ty_d14", "name": "Ty ren D14", "short": "D14", "capacity_kn": 34.64, "diameter_mm": 14.0, "ft": 225.0},
    {"id": "ty_d16", "name": "Ty ren D16", "short": "D16", "capacity_kn": 45.24, "diameter_mm": 16.0, "ft": 225.0},
    {"id": "ty_d17", "name": "Ty ren D17 (bát chuồn)", "short": "D17", "capacity_kn": 51.07, "diameter_mm": 17.0, "ft": 225.0},
    {"id": "ty_d20", "name": "Ty ren D20", "short": "D20", "capacity_kn": 70.69, "diameter_mm": 20.0, "ft": 225.0},
]

PANEL_MAP: Dict[str, Dict[str, Any]] = {p["id"]: p for p in PANELS}
STEEL_PANEL_MAP: Dict[str, Dict[str, Any]] = {p["id"]: p for p in STEEL_PANELS}
JOIST_MAP: Dict[str, Dict[str, Any]] = {j["id"]: j for j in JOISTS}
PROP_MAP: Dict[str, Dict[str, Any]] = {p["id"]: p for p in PROPS}
STEEL_PROP_MAP: Dict[str, Dict[str, Any]] = {p["id"]: p for p in STEEL_PROPS_Q235}
FLAT_TIE_MAP: Dict[str, Dict[str, Any]] = {f["id"]: f for f in FLAT_TIES}
TIE_ROD_MAP: Dict[str, Dict[str, Any]] = {t["id"]: t for t in TIE_RODS}

DEFAULT_INPUTS: Dict[str, Dict[str, Any]] = {
    "slab": {
        "system": "traditional", "h_s": 120, "span_b": 5000, "span_l": 6000, "g_vk": 0.40,
        "l1": 300, "l2": 900, "l3": 1200, "panel_id": "ply_18",
        "joist1_id": "box_50x50x1.8", "joist2_id": "box_50x100x2.0", "prop_id": "giao_nem_d49",
        "scheme": "continuous", "deflection_ratio": 400,
    },
    "beam": {
        "system": "traditional", "b_d": 300, "h_d": 600, "h_s": 120, "length_d": 6000, "g_vk": 0.40,
        "l1": 300, "l2": 900, "l_s": 300, "n_joists": 2, "n_props": 1,
        "panel_id": "ply_18", "joist_id": "box_50x100x2.0", "prop_id": "giao_nem_d49",
        "scheme": "continuous", "deflection_ratio": 400,
    },
    "column": {
        "system": "traditional", "b_c": 400, "h_c": 600, "H_c": 3600, "pour_speed": 1.5,
        "k1": 1.0, "k2": 1.0, "l_s": 200, "l_g": 500, "n_clamp_bars": 2,
        "panel_id": "ply_18", "rib_id": "box_50x50x1.8", "clamp_id": "box_50x100x2.0",
        "tie_id": "ty_d14", "scheme": "continuous", "deflection_ratio": 400,
    },
    "wall": {
        "system": "traditional", "t_w": 300, "H_w": 3600, "L_w": 6000, "pour_speed": 1.5,
        "k1": 1.0, "k2": 1.0, "l1": 250, "l2": 600, "l3": 600, "n_waler_bars": 2,
        "panel_id": "ply_18", "rib_id": "box_50x50x1.8", "waler_id": "box_50x100x2.0",
        "tie_id": "ty_d14", "scheme": "continuous", "deflection_ratio": 400,
    },
}

DEFAULT_INPUTS_STEEL: Dict[str, Dict[str, Any]] = {
    "slab": {
        "system": "steel", "h_s": 120, "span_b": 5000, "span_l": 6000, "g_vk": 0.35,
        "l1": 1000, "l2": 1200, "panel_id": "steel_300x55x2.0",
        "joist_id": "box_50x100x2.0", "prop_id": "giao_nem_d49",
        "scheme": "continuous", "deflection_ratio": 400,
    },
    "beam": {
        "system": "steel", "b_d": 300, "h_d": 600, "h_s": 120, "length_d": 6000, "g_vk": 0.35,
        "l1": 900, "l2": 1000, "l_s": 600, "n_joists": 2, "n_props": 1,
        "panel_id": "steel_300x55x2.0", "joist_id": "box_50x100x2.0", "prop_id": "giao_nem_d49",
        "scheme": "continuous", "deflection_ratio": 400,
    },
    "column": {
        "system": "steel", "b_c": 400, "h_c": 600, "H_c": 3600, "pour_speed": 1.5,
        "k1": 1.0, "k2": 1.0, "l_g": 600, "n_clamp_bars": 1,
        "panel_id": "steel_300x55x2.0", "clamp_id": "box2_50x50x2.0",
        "tie_id": "ty_d14", "scheme": "continuous", "deflection_ratio": 400,
    },
    "wall": {
        "system": "steel", "t_w": 300, "H_w": 3600, "L_w": 6000, "pour_speed": 1.5,
        "k1": 1.0, "k2": 1.0, "l1": 600, "l2": 600, "n_waler_bars": 1,
        "panel_id": "steel_300x55x2.0", "waler_id": "box2_50x50x2.0",
        "tie_id": "ty_d14", "scheme": "continuous", "deflection_ratio": 400,
    },
}

DEFAULT_INPUTS_ALUMINUM: Dict[str, Dict[str, Any]] = {
    "slab": {
        "system": "aluminum", "h_s": 200, "H_tang": 3500, "span_b": 5000, "span_l": 6000,
        "panel_w": 500, "panel_l": 1050, "l_rib": 210, "l_prop_x": 1200, "l_prop_y": 1200,
        "prop_steel_id": "q235_d48x4", "def_limit_mm": 3.0,
    },
    "beam": {
        "system": "aluminum", "b_d": 300, "h_d": 800, "h_s": 200, "H_tang": 3500, "length_d": 8000,
        "l_rib_bot": 225, "l_frame_bot": 900, "l_prop": 1050, "l_rib_side": 300, "l_frame_side": 600,
        "prop_steel_id": "q235_d48x4", "tie_type": "thanh_la", "flat_tie_id": "la_18x2.5", "tie_id": "ty_d12", "def_limit_mm": 3.0,
    },
    "column": {
        "system": "aluminum", "b_c": 300, "h_c": 300, "H_c": 6200, "pour_speed": 1.5,
        "k1": 1.2, "k2": 0.95, "panel_h": 2400, "l_rib": 230, "l_clamp": 800, "l_tie": 450,
        "clamp_id": "box2_50x50x2.0", "n_clamp_bars": 1, "tie_type": "ty_xuyen", "tie_id": "ty_d12", "flat_tie_id": "la_18x2.5", "def_limit_mm": 3.0,
    },
    "wall": {
        "system": "aluminum", "t_w": 400, "H_w": 3300, "L_w": 3000, "pour_speed": 1.5,
        "k1": 1.2, "k2": 0.95, "panel_w": 600, "panel_h": 2400, "l_rib": 230, "l_clamp": 600, "l_tie": 600,
        "clamp_id": "box2_50x50x2.0", "n_clamp_bars": 1, "tie_type": "ty_xuyen", "tie_id": "ty_d12", "flat_tie_id": "la_18x2.5", "def_limit_mm": 3.0,
    },
}


def get_presets_payload() -> Dict[str, Any]:
    return {
        "panels": PANELS,
        "steel_panels": STEEL_PANELS,
        "joists": JOISTS,
        "props": PROPS,
        "steel_props": STEEL_PROPS_Q235,
        "flat_ties": FLAT_TIES,
        "tie_rods": TIE_RODS,
        "aluminum_spec": ALUMINUM_SPEC,
        "defaults": DEFAULT_INPUTS,
        "defaults_steel": DEFAULT_INPUTS_STEEL,
        "defaults_aluminum": DEFAULT_INPUTS_ALUMINUM,
    }
