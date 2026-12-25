"""Automatic formwork optimizer (Pro feature).

Evaluates curated, construction-realistic combinations of panels, ribs/joists,
clamps/walers, props, tie rods/flat ties, and standard spacings using
`backend.engine.calculate()` directly (single source of truth per TCVN 4453:1995
and ACI 347R-14).
"""

from __future__ import annotations
import copy
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend.engine import calculate
from backend.materials import (
    DEFAULT_INPUTS,
    DEFAULT_INPUTS_ALUMINUM,
    DEFAULT_INPUTS_STEEL,
    FLAT_TIE_MAP,
    JOIST_MAP,
    PANEL_MAP,
    PROP_MAP,
    STEEL_PANEL_MAP,
    STEEL_PROP_MAP,
    TIE_ROD_MAP,
)

# Relative unit cost / weight scores (economical -> heavy)
PANEL_COST: Dict[str, float] = {
    "ply_12": 0.90,
    "ply_15": 1.00,
    "ply_18": 1.15,
    "ply_21": 1.35,
    "timber_25": 1.25,
    "timber_30": 1.45,
}
STEEL_PANEL_COST: Dict[str, float] = {
    "steel_300x55x2.0": 1.00,
    "steel_250x55x2.0": 1.08,
    "steel_300x55x2.5": 1.20,
    "steel_300x55x3.0": 1.42,
}
JOIST_COST: Dict[str, float] = {
    "box_40x40x1.8": 0.85,
    "box_50x50x1.8": 1.00,
    "box_50x50x2.0": 1.12,
    "box_50x100x2.0": 1.55,
    "box2_40x40x1.8": 1.65,
    "box2_50x50x1.8": 1.95,
    "box2_50x50x2.0": 2.15,
    "steel_I100": 2.35,
    "steel_I120": 2.85,
    "box2_50x100x2.0": 3.05,
    "steel_2xU100": 3.45,
    "box2_50x100x2.5": 3.70,
    "steel_I150": 4.10,
}
PROP_COST: Dict[str, float] = {
    "cay_chong_don": 0.85,
    "giao_khung_h": 1.00,
    "giao_nem_d49": 1.15,
    "cay_chong_d60": 1.35,
    "giao_pal": 1.65,
    "giao_ringlock": 1.85,
}
STEEL_PROP_COST: Dict[str, float] = {
    "q235_d48x3.2": 1.00,
    "q235_d48x4": 1.18,
    "q235_d60x3.2": 1.35,
    "q235_d60x4": 1.55,
}
TIE_COST: Dict[str, float] = {
    "ty_d12": 1.00,
    "ty_d14": 1.25,
    "ty_d16": 1.55,
    "ty_d17": 1.70,
    "ty_d20": 2.20,
}
FLAT_TIE_COST: Dict[str, float] = {
    "la_18x2.5": 1.00,
    "la_20x3.0": 1.25,
    "la_25x3.0": 1.55,
}

# Ordered catalogs (economical -> heavy)
PLY_PANELS = ["ply_15", "ply_18", "ply_21"]
STL_PANELS = ["steel_300x55x2.0", "steel_300x55x2.5", "steel_300x55x3.0"]
RIB_SECTIONS = ["box_40x40x1.8", "box_50x50x1.8", "box_50x50x2.0", "box_50x100x2.0", "box2_50x50x2.0"]
PRIMARY_SECTIONS = [
    "box_50x100x2.0",
    "box2_40x40x1.8",
    "box2_50x50x1.8",
    "box2_50x50x2.0",
    "steel_I100",
    "steel_I120",
    "box2_50x100x2.0",
    "steel_2xU100",
    "box2_50x100x2.5",
    "steel_I150",
]
CLAMP_SECTIONS = [
    "box2_40x40x1.8",
    "box2_50x50x1.8",
    "box2_50x50x2.0",
    "box2_50x100x2.0",
    "box2_50x100x2.5",
    "steel_2xU100",
]
PROP_SECTIONS = ["giao_khung_h", "giao_nem_d49", "cay_chong_d60", "giao_pal", "giao_ringlock"]
Q235_PROPS = ["q235_d48x3.2", "q235_d48x4", "q235_d60x3.2", "q235_d60x4"]
TIE_SECTIONS = ["ty_d12", "ty_d14", "ty_d16", "ty_d17", "ty_d20"]
FLAT_TIE_SECTIONS = ["la_18x2.5", "la_20x3.0", "la_25x3.0"]

PRESERVE_KEYS: Dict[str, List[str]] = {
    "slab": ["h_s", "span_b", "span_l", "H_tang", "panel_w", "panel_l", "g_vk", "scheme", "deflection_ratio", "def_limit_mm"],
    "beam": ["b_d", "h_d", "h_s", "length_d", "H_tang", "g_vk", "scheme", "deflection_ratio", "def_limit_mm", "tie_type"],
    "column": ["b_c", "h_c", "H_c", "panel_h", "pour_speed", "k1", "k2", "scheme", "deflection_ratio", "def_limit_mm", "tie_type"],
    "wall": ["t_w", "H_w", "L_w", "panel_h", "pour_speed", "k1", "k2", "scheme", "deflection_ratio", "def_limit_mm", "tie_type"],
}


def _aluminum_clamp_spacings(panel_h: Any) -> List[float]:
    """Return descending exact divisors of 1 aluminum panel height in [240, 900] mm
    so both ends (joints) of the representative panel always sit on clamps/walers."""
    try:
        ph = float(panel_h)
    except (TypeError, ValueError):
        ph = 2400.0
    if ph <= 0:
        ph = 2400.0
    ph_int = int(round(ph))
    divs = [float(ph_int // k) for k in range(2, 20) if ph_int % k == 0 and 240 <= (ph_int // k) <= 900]
    divs = sorted(set(divs), reverse=True)
    if not divs:
        divs = sorted({round(ph / k, 1) for k in range(2, 16) if 240 <= (ph / k) <= 900}, reverse=True)
    return divs or [600.0, 400.0, 300.0]


def _normalize_system(raw: Any) -> str:
    sys_name = str(raw or "plywood").lower().strip()
    if sys_name == "aluminum":
        return "aluminum"
    if sys_name == "steel":
        return "steel"
    return "plywood"


def _base_inputs(system: str, element: str, user_inputs: Dict[str, Any]) -> Dict[str, Any]:
    if system == "aluminum":
        src = DEFAULT_INPUTS_ALUMINUM
    elif system == "steel":
        src = DEFAULT_INPUTS_STEEL
    else:
        src = DEFAULT_INPUTS
    if element not in src:
        raise ValueError(f"Cấu kiện không hợp lệ: '{element}'. Chọn: slab, beam, column, wall.")
    base = copy.deepcopy(src[element])
    base["system"] = system
    for k in PRESERVE_KEYS[element]:
        if k in user_inputs and user_inputs[k] is not None and user_inputs[k] != "":
            base[k] = user_inputs[k]
    return base


def _max_ratio(res: Dict[str, Any]) -> float:
    mx = 0.0
    for grp in res.get("groups", []):
        for chk in grp.get("checks", []):
            val = float(chk.get("ratio_pct", 0.0))
            if val > mx:
                mx = val
    return round(mx, 1)


def _group_pass(res: Dict[str, Any], idx: int) -> bool:
    groups = res.get("groups", [])
    if idx >= len(groups):
        return True
    return all(bool(c.get("passed")) for c in groups[idx].get("checks", []))


def _group_max_ratio(res: Dict[str, Any], idx: int) -> float:
    groups = res.get("groups", [])
    if idx >= len(groups):
        return 0.0
    return max((float(c.get("ratio_pct", 0.0)) for c in groups[idx].get("checks", [])), default=0.0)


def _fmt_int(val: Any) -> str:
    try:
        return f"{float(val):.0f}"
    except Exception:
        return str(val)


def _joist_label(jid: str, bars: int = 1) -> str:
    j = JOIST_MAP.get(jid)
    if not j:
        return jid
    name = j["name"]
    if bars >= 2 and int(j.get("bars", 1)) == 1:
        return f"{bars}× {name}"
    return name


def _util_penalty(max_ratio: float) -> float:
    """Reward sweet spot 60%–90%; penalize gross over-design or ultra-tight margins."""
    if max_ratio > 95.0:
        return 6.0 + (max_ratio - 95.0) * 1.5
    if max_ratio > 90.0:
        return (max_ratio - 90.0) * 0.22
    if max_ratio < 50.0:
        return (50.0 - max_ratio) * 0.08
    if max_ratio < 60.0:
        return (60.0 - max_ratio) * 0.025
    return 0.0


def _score_candidate(cand: Dict[str, Any], res: Dict[str, Any], element: str, system: str) -> float:
    max_r = _max_ratio(res)
    score = _util_penalty(max_r)

    if system == "plywood":
        if element == "slab":
            score += PANEL_COST.get(cand["panel_id"], 1.2) * 3.0
            score += JOIST_COST.get(cand["joist1_id"], 1.2) * (1000.0 / max(float(cand["l1"]), 100.0)) * 0.85
            score += JOIST_COST.get(cand["joist2_id"], 2.0) * (1000.0 / max(float(cand["l2"]), 200.0)) * 1.15
            score += PROP_COST.get(cand["prop_id"], 1.2) * (1.2e6 / max(float(cand["l2"]) * float(cand["l3"]), 1e5)) * 1.05
        elif element == "beam":
            score += PANEL_COST.get(cand["panel_id"], 1.2) * 2.5
            score += JOIST_COST.get(cand["joist_id"], 1.8) * float(cand.get("n_joists", 2)) * 1.1
            score += (1000.0 / max(float(cand["l1"]), 100.0)) * 0.65
            score += (1000.0 / max(float(cand["l_s"]), 100.0)) * 0.55
            score += PROP_COST.get(cand["prop_id"], 1.2) * float(cand.get("n_props", 1)) * (1000.0 / max(float(cand["l2"]), 200.0)) * 1.45
        elif element == "column":
            score += PANEL_COST.get(cand["panel_id"], 1.2) * 2.2
            score += JOIST_COST.get(cand["rib_id"], 1.2) * (1000.0 / max(float(cand["l_s"]), 100.0)) * 0.55
            score += JOIST_COST.get(cand["clamp_id"], 2.0) * (1000.0 / max(float(cand["l_g"]), 200.0)) * 1.15
            score += TIE_COST.get(cand["tie_id"], 1.2) * (1000.0 / max(float(cand["l_g"]), 200.0)) * 0.65
        else:  # wall
            score += PANEL_COST.get(cand["panel_id"], 1.2) * 2.2
            score += JOIST_COST.get(cand["rib_id"], 1.2) * (1000.0 / max(float(cand["l1"]), 100.0)) * 0.55
            score += JOIST_COST.get(cand["waler_id"], 2.0) * (1000.0 / max(float(cand["l2"]), 200.0)) * 1.05
            score += TIE_COST.get(cand["tie_id"], 1.2) * (1.0e6 / max(float(cand["l2"]) * float(cand["l3"]), 1e5)) * 0.65
    elif system == "steel":
        if element == "slab":
            score += STEEL_PANEL_COST.get(cand["panel_id"], 1.2) * 3.0
            score += JOIST_COST.get(cand["joist_id"], 1.8) * (1000.0 / max(float(cand["l1"]), 200.0)) * 1.15
            score += PROP_COST.get(cand["prop_id"], 1.2) * (1.2e6 / max(float(cand["l1"]) * float(cand["l2"]), 1e5)) * 1.15
        elif element == "beam":
            score += STEEL_PANEL_COST.get(cand["panel_id"], 1.2) * 2.5
            score += JOIST_COST.get(cand["joist_id"], 1.8) * float(cand.get("n_joists", 2)) * 1.15
            score += (1000.0 / max(float(cand["l1"]), 200.0)) * 0.6
            score += (1000.0 / max(float(cand["l_s"]), 200.0)) * 0.5
            score += PROP_COST.get(cand["prop_id"], 1.2) * float(cand.get("n_props", 1)) * (1000.0 / max(float(cand["l2"]), 200.0)) * 1.45
        elif element == "column":
            score += STEEL_PANEL_COST.get(cand["panel_id"], 1.2) * 2.4
            score += JOIST_COST.get(cand["clamp_id"], 2.0) * (1000.0 / max(float(cand["l_g"]), 200.0)) * 1.25
            score += TIE_COST.get(cand["tie_id"], 1.2) * (1000.0 / max(float(cand["l_g"]), 200.0)) * 0.70
        else:  # wall
            score += STEEL_PANEL_COST.get(cand["panel_id"], 1.2) * 2.4
            score += JOIST_COST.get(cand["waler_id"], 2.0) * (1000.0 / max(float(cand["l1"]), 200.0)) * 1.15
            score += TIE_COST.get(cand["tie_id"], 1.2) * (1.0e6 / max(float(cand["l1"]) * float(cand["l2"]), 1e5)) * 0.75
    else:  # aluminum
        if element == "slab":
            score += (1000.0 / max(float(cand["l_rib"]), 100.0)) * 0.65
            score += STEEL_PROP_COST.get(cand["prop_steel_id"], 1.1) * (1.44e6 / max(float(cand["l_prop_x"]) * float(cand["l_prop_y"]), 1e5)) * 1.55
        elif element == "beam":
            score += (1000.0 / max(float(cand["l_rib_bot"]), 100.0)) * 0.45
            score += (1000.0 / max(float(cand["l_frame_bot"]), 200.0)) * 0.50
            score += (1000.0 / max(float(cand["l_rib_side"]), 100.0)) * 0.35
            score += (1000.0 / max(float(cand["l_frame_side"]), 200.0)) * 0.45
            score += STEEL_PROP_COST.get(cand["prop_steel_id"], 1.1) * (1000.0 / max(float(cand["l_prop"]), 200.0)) * 1.50
            if cand.get("tie_type") == "thanh_la":
                score += FLAT_TIE_COST.get(cand.get("flat_tie_id", "la_18x2.5"), 1.1) * (1000.0 / max(float(cand["l_frame_side"]), 200.0)) * 0.60
            else:
                score += TIE_COST.get(cand.get("tie_id", "ty_d12"), 1.0) * (1000.0 / max(float(cand["l_frame_side"]), 200.0)) * 0.60
        elif element == "column":
            score += (1000.0 / max(float(cand["l_rib"]), 100.0)) * 0.45
            score += JOIST_COST.get(cand["clamp_id"], 2.0) * (1000.0 / max(float(cand["l_clamp"]), 200.0)) * 1.25
            if cand.get("tie_type") == "thanh_la":
                score += FLAT_TIE_COST.get(cand.get("flat_tie_id", "la_18x2.5"), 1.1) * (1.0e6 / max(float(cand["l_clamp"]) * float(cand["l_tie"]), 1e5)) * 0.70
            else:
                score += TIE_COST.get(cand.get("tie_id", "ty_d12"), 1.0) * (1.0e6 / max(float(cand["l_clamp"]) * float(cand["l_tie"]), 1e5)) * 0.70
        else:  # wall
            score += (1000.0 / max(float(cand["l_rib"]), 100.0)) * 0.45
            score += JOIST_COST.get(cand["clamp_id"], 2.0) * (1000.0 / max(float(cand["l_clamp"]), 200.0)) * 1.20
            if cand.get("tie_type") == "thanh_la":
                score += FLAT_TIE_COST.get(cand.get("flat_tie_id", "la_18x2.5"), 1.1) * (1.0e6 / max(float(cand["l_clamp"]) * float(cand["l_tie"]), 1e5)) * 0.75
            else:
                score += TIE_COST.get(cand.get("tie_id", "ty_d12"), 1.0) * (1.0e6 / max(float(cand["l_clamp"]) * float(cand["l_tie"]), 1e5)) * 0.75

    return round(score, 4)


def _summary_lines(cand: Dict[str, Any], element: str, system: str, max_ratio: float) -> List[Dict[str, str]]:
    lines: List[Dict[str, str]] = []
    if system == "plywood":
        p_name = PANEL_MAP.get(cand["panel_id"], {}).get("name", cand["panel_id"])
        if element == "slab":
            lines.extend([
                {"label": "Ván mặt khuôn", "value": p_name},
                {"label": "Xà gồ phụ (lớp 1)", "value": f"{_joist_label(cand['joist1_id'])} @ {_fmt_int(cand['l1'])} mm"},
                {"label": "Xà gồ chính (lớp 2)", "value": f"{_joist_label(cand['joist2_id'])} @ {_fmt_int(cand['l2'])} mm"},
                {"label": "Hệ cột chống", "value": f"{PROP_MAP[cand['prop_id']]['name']} @ {_fmt_int(cand['l2'])}×{_fmt_int(cand['l3'])} mm"},
            ])
        elif element == "beam":
            lines.extend([
                {"label": "Ván đáy & thành", "value": f"{p_name} (sườn đáy @{_fmt_int(cand['l1'])}, thành @{_fmt_int(cand['l_s'])} mm)"},
                {"label": "Xà gồ dọc đáy", "value": f"{cand['n_joists']} cụm {_joist_label(cand['joist_id'])}"},
                {"label": "Hệ cột chống", "value": f"{cand['n_props']} chân {PROP_MAP[cand['prop_id']]['name']} @ {_fmt_int(cand['l2'])} mm"},
            ])
        elif element == "column":
            lines.extend([
                {"label": "Ván mặt cột", "value": p_name},
                {"label": "Sườn đứng cột", "value": f"{_joist_label(cand['rib_id'])} @ {_fmt_int(cand['l_s'])} mm"},
                {"label": "Gông cột", "value": f"{_joist_label(cand['clamp_id'], int(cand.get('n_clamp_bars', 1)))} @ {_fmt_int(cand['l_g'])} mm"},
                {"label": "Ty ren liên kết", "value": f"{TIE_ROD_MAP[cand['tie_id']]['name']}"},
            ])
        else:
            lines.extend([
                {"label": "Ván mặt vách", "value": p_name},
                {"label": "Sườn đứng (lớp 1)", "value": f"{_joist_label(cand['rib_id'])} @ {_fmt_int(cand['l1'])} mm"},
                {"label": "Sườn ngang (lớp 2)", "value": f"{_joist_label(cand['waler_id'], int(cand.get('n_waler_bars', 1)))} @ {_fmt_int(cand['l2'])} mm"},
                {"label": "Ty ren xuyên vách", "value": f"{TIE_ROD_MAP[cand['tie_id']]['name']} (bước {_fmt_int(cand['l3'])} mm)"},
            ])
    elif system == "steel":
        p_name = STEEL_PANEL_MAP.get(cand["panel_id"], {}).get("name", cand["panel_id"])
        if element == "slab":
            lines.extend([
                {"label": "Tấm thép định hình", "value": p_name},
                {"label": "Xà gồ đỡ (1 lớp)", "value": f"{_joist_label(cand['joist_id'])} @ {_fmt_int(cand['l1'])} mm"},
                {"label": "Hệ cột chống", "value": f"{PROP_MAP[cand['prop_id']]['name']} @ {_fmt_int(cand['l1'])}×{_fmt_int(cand['l2'])} mm"},
            ])
        elif element == "beam":
            lines.extend([
                {"label": "Tấm thép định hình", "value": f"{p_name} (đáy @{_fmt_int(cand['l1'])}, thành @{_fmt_int(cand['l_s'])} mm)"},
                {"label": "Xà gồ dọc đáy", "value": f"{cand['n_joists']} cụm {_joist_label(cand['joist_id'])}"},
                {"label": "Hệ cột chống", "value": f"{cand['n_props']} chân {PROP_MAP[cand['prop_id']]['name']} @ {_fmt_int(cand['l2'])} mm"},
            ])
        elif element == "column":
            lines.extend([
                {"label": "Tấm thép định hình", "value": p_name},
                {"label": "Gông cột (1 lớp)", "value": f"{_joist_label(cand['clamp_id'], int(cand.get('n_clamp_bars', 1)))} @ {_fmt_int(cand['l_g'])} mm"},
                {"label": "Ty ren liên kết", "value": f"{TIE_ROD_MAP[cand['tie_id']]['name']}"},
            ])
        else:
            lines.extend([
                {"label": "Tấm thép định hình", "value": p_name},
                {"label": "Gông ngang (1 lớp)", "value": f"{_joist_label(cand['waler_id'], int(cand.get('n_waler_bars', 1)))} @ {_fmt_int(cand['l1'])} mm"},
                {"label": "Ty ren xuyên vách", "value": f"{TIE_ROD_MAP[cand['tie_id']]['name']} (bước {_fmt_int(cand['l2'])} mm)"},
            ])
    else:  # aluminum
        if element == "slab":
            lines.extend([
                {"label": "Hệ tấm nhôm", "value": f"6061-T6 — bước sườn {_fmt_int(cand['l_rib'])} mm"},
                {"label": "Cột chống thép Q235", "value": f"{STEEL_PROP_MAP[cand['prop_steel_id']]['name']}"},
                {"label": "Lưới cột chống", "value": f"{_fmt_int(cand['l_prop_x'])} × {_fmt_int(cand['l_prop_y'])} mm"},
            ])
        else:
            tie_lbl = (
                f"Thanh la {FLAT_TIE_MAP[cand['flat_tie_id']]['short']}"
                if cand.get("tie_type") == "thanh_la"
                else f"Ty xuyên {TIE_ROD_MAP[cand['tie_id']]['short']}"
            )
            if element == "beam":
                lines.extend([
                    {"label": "Sườn / Khung đáy", "value": f"sườn @{_fmt_int(cand['l_rib_bot'])} / khung @{_fmt_int(cand['l_frame_bot'])} mm"},
                    {"label": "Sườn / Khung thành", "value": f"sườn @{_fmt_int(cand['l_rib_side'])} / khung @{_fmt_int(cand['l_frame_side'])} mm"},
                    {"label": "Cột chống Q235", "value": f"{STEEL_PROP_MAP[cand['prop_steel_id']]['name']} @ {_fmt_int(cand['l_prop'])} mm"},
                    {"label": "Liên kết thành dầm", "value": tie_lbl},
                ])
            elif element == "column":
                ph_val = float(cand.get("panel_h", 2400))
                lc_val = float(cand["l_clamp"])
                n_sp = max(1, int(round(ph_val / lc_val))) if lc_val > 0 else 1
                is_div = abs(ph_val - n_sp * lc_val) < 1e-3
                sp_note = f" (chia đều {_fmt_int(ph_val)}/{_fmt_int(lc_val)} = {n_sp} nhịp, 2 đầu tấm có gông)" if is_div else ""
                lines.extend([
                    {"label": "Tấm nhôm 6061-T6", "value": f"H_tấm = {_fmt_int(ph_val)} mm — bước sườn l_s = {_fmt_int(cand['l_rib'])} mm"},
                    {"label": "Gông thép ngoài", "value": f"{_joist_label(cand['clamp_id'], 1)} @ {_fmt_int(lc_val)} mm{sp_note}"},
                    {"label": "Liên kết chịu kéo", "value": f"{tie_lbl} (bước {_fmt_int(cand['l_tie'])} mm)"},
                ])
            else:
                ph_val = float(cand.get("panel_h", 2400))
                lc_val = float(cand["l_clamp"])
                n_sp = max(1, int(round(ph_val / lc_val))) if lc_val > 0 else 1
                is_div = abs(ph_val - n_sp * lc_val) < 1e-3
                sp_note = f" (chia đều {_fmt_int(ph_val)}/{_fmt_int(lc_val)} = {n_sp} nhịp, 2 đầu tấm có gông)" if is_div else ""
                lines.extend([
                    {"label": "Tấm nhôm 6061-T6", "value": f"H_tấm = {_fmt_int(ph_val)} mm — bước sườn l_s = {_fmt_int(cand['l_rib'])} mm"},
                    {"label": "Gông thép ngang", "value": f"{_joist_label(cand['clamp_id'], 1)} @ {_fmt_int(lc_val)} mm{sp_note}"},
                    {"label": "Liên kết chịu kéo", "value": f"{tie_lbl} (bước {_fmt_int(cand['l_tie'])} mm)"},
                ])

    lines.append({"label": "Hệ số làm việc lớn nhất", "value": f"{max_ratio:.1f}% (Đạt 100%)"})
    return lines


def _material_signature(cand: Dict[str, Any]) -> Tuple[Any, ...]:
    keys = [
        "panel_id", "rib_id", "joist_id", "joist1_id", "joist2_id",
        "clamp_id", "waler_id", "prop_id", "prop_steel_id", "tie_id", "flat_tie_id",
        "l1", "l2", "l3", "l_s", "l_g", "l_rib", "l_clamp", "l_tie",
        "l_prop", "l_prop_x", "l_prop_y", "l_rib_bot", "l_frame_bot", "l_rib_side", "l_frame_side",
        "n_joists", "n_props",
    ]
    return tuple(cand.get(k) for k in keys)


def _format_option(
    opt_id: str,
    label: str,
    badge: str,
    reason: str,
    cand: Dict[str, Any],
    res: Dict[str, Any],
    element: str,
    system: str,
    score: float,
) -> Dict[str, Any]:
    max_r = _max_ratio(res)
    return {
        "id": opt_id,
        "label": label,
        "badge": badge,
        "reason": reason,
        "max_ratio_pct": max_r,
        "cost_score": score,
        "summary_lines": _summary_lines(cand, element, system, max_r),
        "inputs": cand,
        "result": res,
    }


def _search_plywood(element: str, base: Dict[str, Any], eval_fn: Callable[[Dict[str, Any]], Dict[str, Any]]) -> List[Tuple[float, Dict[str, Any], Dict[str, Any]]]:
    passed: List[Tuple[float, Dict[str, Any], Dict[str, Any]]] = []

    if element == "column":
        # Stage 1: panel + l_s (largest passing spacing per panel)
        stage1: List[Tuple[str, float]] = []
        for pid in PLY_PANELS:
            for ls in (300, 250, 200, 150, 125):
                c = dict(base, panel_id=pid, l_s=ls, rib_id="box2_50x50x2.0", clamp_id="box2_50x100x2.5", n_clamp_bars=1, tie_id="ty_d20", l_g=300)
                r = eval_fn(c)
                if _group_pass(r, 0):
                    stage1.append((pid, ls))
                    break
        # Stage 2: rib + l_g for each feasible (panel, l_s)
        stage2: List[Tuple[str, float, str, float]] = []
        for pid, ls in stage1:
            for rid in RIB_SECTIONS:
                for lg in (800, 700, 600, 500, 450, 400, 350, 300, 250):
                    c = dict(base, panel_id=pid, l_s=ls, rib_id=rid, clamp_id="box2_50x100x2.5", n_clamp_bars=1, tie_id="ty_d20", l_g=lg)
                    r = eval_fn(c)
                    if _group_pass(r, 0) and _group_pass(r, 1):
                        stage2.append((pid, ls, rid, lg))
                        if len(stage2) >= 12:
                            break
                if len(stage2) >= 12:
                    break
        # Stage 3: clamp + tie (pick lightest passing clamp & tie per pair)
        for pid, ls, rid, lg in stage2:
            c_found = False
            for cid in CLAMP_SECTIONS:
                for tid in TIE_SECTIONS:
                    c = dict(base, panel_id=pid, l_s=ls, rib_id=rid, clamp_id=cid, n_clamp_bars=1, tie_id=tid, l_g=lg)
                    r = eval_fn(c)
                    if r["overall_pass"]:
                        passed.append((_score_candidate(c, r, element, "plywood"), c, r))
                        c_found = True
                        if _max_ratio(r) <= 74.0:
                            break
                if c_found and len(passed) >= 24:
                    break

    elif element == "wall":
        # Stage 1: panel + l1
        stage1 = []
        for pid in PLY_PANELS:
            for l1 in (300, 250, 200, 150, 125):
                c = dict(base, panel_id=pid, l1=l1, rib_id="box2_50x50x2.0", waler_id="box2_50x100x2.5", n_waler_bars=1, tie_id="ty_d20", l2=300, l3=300)
                r = eval_fn(c)
                if _group_pass(r, 0):
                    stage1.append((pid, l1))
                    break
        # Stage 2: rib + l2
        stage2 = []
        for pid, l1 in stage1:
            for rid in RIB_SECTIONS:
                for l2 in (800, 700, 600, 500, 450, 400, 350, 300):
                    c = dict(base, panel_id=pid, l1=l1, rib_id=rid, waler_id="box2_50x100x2.5", n_waler_bars=1, tie_id="ty_d20", l2=l2, l3=300)
                    r = eval_fn(c)
                    if _group_pass(r, 0) and _group_pass(r, 1):
                        stage2.append((pid, l1, rid, l2))
                        if len(stage2) >= 10:
                            break
                if len(stage2) >= 10:
                    break
        # Stage 3: waler + l3 + tie
        for pid, l1, rid, l2 in stage2:
            for wid in CLAMP_SECTIONS:
                for l3 in (800, 700, 600, 500, 400, 300):
                    c_probe = dict(base, panel_id=pid, l1=l1, rib_id=rid, waler_id=wid, n_waler_bars=1, tie_id="ty_d20", l2=l2, l3=l3)
                    r_probe = eval_fn(c_probe)
                    if _group_pass(r_probe, 2):
                        for tid in TIE_SECTIONS:
                            c = dict(c_probe, tie_id=tid)
                            r = eval_fn(c)
                            if r["overall_pass"]:
                                passed.append((_score_candidate(c, r, element, "plywood"), c, r))
                                break
                        break

    elif element == "slab":
        # Stage 1: panel + l1
        stage1 = []
        for pid in PLY_PANELS:
            for l1 in (400, 350, 300, 250, 200, 150):
                c = dict(base, panel_id=pid, l1=l1, joist1_id="box2_50x50x2.0", joist2_id="steel_I150", l2=400, l3=600, prop_id="giao_ringlock")
                r = eval_fn(c)
                if _group_pass(r, 0):
                    stage1.append((pid, l1))
                    break
        # Stage 2: joist1 + l2
        stage2 = []
        for pid, l1 in stage1:
            for j1 in RIB_SECTIONS:
                for l2 in (1200, 1000, 900, 800, 700, 600, 500):
                    c = dict(base, panel_id=pid, l1=l1, joist1_id=j1, joist2_id="steel_I150", l2=l2, l3=600, prop_id="giao_ringlock")
                    r = eval_fn(c)
                    if _group_pass(r, 0) and _group_pass(r, 1):
                        stage2.append((pid, l1, j1, l2))
                        break
        # Stage 3: joist2 + l3 + prop
        for pid, l1, j1, l2 in stage2:
            for j2 in PRIMARY_SECTIONS:
                for l3 in (1200, 1100, 1000, 900, 800, 600):
                    c_probe = dict(base, panel_id=pid, l1=l1, joist1_id=j1, joist2_id=j2, l2=l2, l3=l3, prop_id="giao_ringlock")
                    r_probe = eval_fn(c_probe)
                    if _group_pass(r_probe, 2):
                        for pr in PROP_SECTIONS:
                            c = dict(c_probe, prop_id=pr)
                            r = eval_fn(c)
                            if r["overall_pass"]:
                                passed.append((_score_candidate(c, r, element, "plywood"), c, r))
                                break
                        break

    else:  # beam
        for pid in PLY_PANELS:
            for l1 in (350, 300, 250, 200, 150):
                for l_s in (350, 300, 250, 200, 150):
                    c_probe = dict(base, panel_id=pid, l1=l1, l_s=l_s, joist_id="steel_I150", n_joists=2, l2=400, n_props=2, prop_id="giao_ringlock")
                    r_probe = eval_fn(c_probe)
                    if _group_pass(r_probe, 0) and _group_pass(r_probe, 1):
                        for n_j in (2, 3):
                            for jid in ("box_50x100x2.0", "box2_50x50x2.0", "box2_50x100x2.0", "steel_I100", "steel_I150"):
                                for l2 in (1200, 1000, 900, 800, 700, 600, 500, 400):
                                    c_j = dict(base, panel_id=pid, l1=l1, l_s=l_s, joist_id=jid, n_joists=n_j, l2=l2, n_props=2, prop_id="giao_ringlock")
                                    r_j = eval_fn(c_j)
                                    if _group_pass(r_j, 2):
                                        for n_p in (1, 2):
                                            for pr in PROP_SECTIONS:
                                                c = dict(c_j, n_props=n_p, prop_id=pr)
                                                r = eval_fn(c)
                                                if r["overall_pass"]:
                                                    passed.append((_score_candidate(c, r, element, "plywood"), c, r))
                                                    break
                                        break
                        break
                else:
                    continue
                break
            if len(passed) >= 24:
                break

    return passed


def _search_steel(element: str, base: Dict[str, Any], eval_fn: Callable[[Dict[str, Any]], Dict[str, Any]]) -> List[Tuple[float, Dict[str, Any], Dict[str, Any]]]:
    passed: List[Tuple[float, Dict[str, Any], Dict[str, Any]]] = []

    if element == "column":
        for pid in STL_PANELS:
            for lg in (900, 800, 700, 600, 500, 450, 400, 350, 300, 250):
                c_probe = dict(base, panel_id=pid, l_g=lg, clamp_id="box2_50x100x2.5", n_clamp_bars=1, tie_id="ty_d20")
                r_probe = eval_fn(c_probe)
                if not _group_pass(r_probe, 0):
                    continue
                for cid in CLAMP_SECTIONS:
                    c_c = dict(c_probe, clamp_id=cid)
                    r_c = eval_fn(c_c)
                    if _group_pass(r_c, 1):
                        for tid in TIE_SECTIONS:
                            c = dict(c_c, tie_id=tid)
                            r = eval_fn(c)
                            if r["overall_pass"]:
                                passed.append((_score_candidate(c, r, element, "steel"), c, r))
                                break
                        break
                if len(passed) >= 18:
                    break

    elif element == "wall":
        for pid in STL_PANELS:
            for l1 in (900, 800, 700, 600, 500, 450, 400, 350, 300):
                c_probe = dict(base, panel_id=pid, l1=l1, waler_id="box2_50x100x2.5", n_waler_bars=1, tie_id="ty_d20", l2=300)
                r_probe = eval_fn(c_probe)
                if not _group_pass(r_probe, 0):
                    continue
                for wid in CLAMP_SECTIONS:
                    for l2 in (900, 800, 700, 600, 500, 400, 300):
                        c_w = dict(base, panel_id=pid, l1=l1, waler_id=wid, n_waler_bars=1, l2=l2, tie_id="ty_d20")
                        r_w = eval_fn(c_w)
                        if _group_pass(r_w, 1):
                            for tid in TIE_SECTIONS:
                                c = dict(c_w, tie_id=tid)
                                r = eval_fn(c)
                                if r["overall_pass"]:
                                    passed.append((_score_candidate(c, r, element, "steel"), c, r))
                                    break
                            break
                if len(passed) >= 20:
                    break

    elif element == "slab":
        for pid in STL_PANELS:
            for l1 in (1200, 1100, 1000, 900, 800, 700, 600):
                c_probe = dict(base, panel_id=pid, l1=l1, joist_id="steel_I150", l2=600, prop_id="giao_ringlock")
                r_probe = eval_fn(c_probe)
                if not _group_pass(r_probe, 0):
                    continue
                for jid in PRIMARY_SECTIONS:
                    for l2 in (1200, 1100, 1000, 900, 800, 600):
                        c_j = dict(base, panel_id=pid, l1=l1, joist_id=jid, l2=l2, prop_id="giao_ringlock")
                        r_j = eval_fn(c_j)
                        if _group_pass(r_j, 1):
                            for pr in PROP_SECTIONS:
                                c = dict(c_j, prop_id=pr)
                                r = eval_fn(c)
                                if r["overall_pass"]:
                                    passed.append((_score_candidate(c, r, element, "steel"), c, r))
                                    break
                            break
                if len(passed) >= 20:
                    break

    else:  # beam
        for pid in STL_PANELS:
            for l1 in (1000, 900, 800, 700, 600, 500):
                for l_s in (800, 700, 600, 500, 400):
                    c_probe = dict(base, panel_id=pid, l1=l1, l_s=l_s, joist_id="steel_I150", n_joists=2, l2=500, n_props=2, prop_id="giao_ringlock")
                    r_probe = eval_fn(c_probe)
                    if _group_pass(r_probe, 0) and _group_pass(r_probe, 1):
                        for n_j in (2, 3):
                            for jid in ("box_50x100x2.0", "box2_50x50x2.0", "box2_50x100x2.0", "steel_I100", "steel_I150"):
                                for l2 in (1200, 1000, 900, 800, 700, 600, 500):
                                    c_j = dict(base, panel_id=pid, l1=l1, l_s=l_s, joist_id=jid, n_joists=n_j, l2=l2, n_props=2, prop_id="giao_ringlock")
                                    r_j = eval_fn(c_j)
                                    if _group_pass(r_j, 2):
                                        for n_p in (1, 2):
                                            for pr in PROP_SECTIONS:
                                                c = dict(c_j, n_props=n_p, prop_id=pr)
                                                r = eval_fn(c)
                                                if r["overall_pass"]:
                                                    passed.append((_score_candidate(c, r, element, "steel"), c, r))
                                                    break
                                        break
                        break
                else:
                    continue
                break
            if len(passed) >= 24:
                break

    return passed


def _search_aluminum(element: str, base: Dict[str, Any], eval_fn: Callable[[Dict[str, Any]], Dict[str, Any]]) -> List[Tuple[float, Dict[str, Any], Dict[str, Any]]]:
    passed: List[Tuple[float, Dict[str, Any], Dict[str, Any]]] = []
    tie_type = base.get("tie_type", "ty_xuyen")

    if element == "column":
        clamp_spacings = _aluminum_clamp_spacings(base.get("panel_h", 2400))
        probe_lc = min(clamp_spacings)
        l_rib_best = None
        for lr in (250, 230, 210, 200, 180, 160, 140, 120):
            c_p = dict(base, l_rib=lr, l_clamp=probe_lc, l_tie=250, clamp_id="box2_50x100x2.5", n_clamp_bars=1, tie_id="ty_d20", flat_tie_id="la_25x3.0")
            r_p = eval_fn(c_p)
            if _group_pass(r_p, 0) and _group_pass(r_p, 1):
                l_rib_best = lr
                break
        if l_rib_best is not None:
            for lc in clamp_spacings:
                c_p = dict(base, l_rib=l_rib_best, l_clamp=lc, l_tie=250, clamp_id="box2_50x100x2.5", n_clamp_bars=1, tie_id="ty_d20", flat_tie_id="la_25x3.0")
                r_p = eval_fn(c_p)
                if not (_group_pass(r_p, 0) and _group_pass(r_p, 1)):
                    continue
                for cid in CLAMP_SECTIONS:
                    for lt in (600, 500, 450, 400, 350, 300, 250, 200):
                        if tie_type == "thanh_la":
                            for fid in FLAT_TIE_SECTIONS:
                                c = dict(base, l_rib=l_rib_best, l_clamp=lc, l_tie=lt, clamp_id=cid, n_clamp_bars=1, flat_tie_id=fid)
                                r = eval_fn(c)
                                if r["overall_pass"]:
                                    passed.append((_score_candidate(c, r, element, "aluminum"), c, r))
                                    break
                        else:
                            for tid in TIE_SECTIONS:
                                c = dict(base, l_rib=l_rib_best, l_clamp=lc, l_tie=lt, clamp_id=cid, n_clamp_bars=1, tie_id=tid)
                                r = eval_fn(c)
                                if r["overall_pass"]:
                                    passed.append((_score_candidate(c, r, element, "aluminum"), c, r))
                                    break
                        if len(passed) >= 24:
                            break
                    if len(passed) >= 24:
                        break
                if len(passed) >= 24:
                    break

    elif element == "wall":
        clamp_spacings = _aluminum_clamp_spacings(base.get("panel_h", 2400))
        probe_lc = min(clamp_spacings)
        l_rib_best = None
        for lr in (250, 230, 210, 200, 180, 160, 140, 120):
            c_p = dict(base, l_rib=lr, l_clamp=probe_lc, l_tie=250, clamp_id="box2_50x100x2.5", n_clamp_bars=1, tie_id="ty_d20", flat_tie_id="la_25x3.0")
            r_p = eval_fn(c_p)
            if _group_pass(r_p, 0) and _group_pass(r_p, 1):
                l_rib_best = lr
                break
        if l_rib_best is not None:
            for lc in clamp_spacings:
                c_p = dict(base, l_rib=l_rib_best, l_clamp=lc, l_tie=250, clamp_id="box2_50x100x2.5", n_clamp_bars=1, tie_id="ty_d20", flat_tie_id="la_25x3.0")
                r_p = eval_fn(c_p)
                if not (_group_pass(r_p, 0) and _group_pass(r_p, 1)):
                    continue
                for cid in CLAMP_SECTIONS:
                    for lt in (800, 700, 600, 500, 450, 400, 350, 300, 250, 200):
                        if tie_type == "thanh_la":
                            for fid in FLAT_TIE_SECTIONS:
                                c = dict(base, l_rib=l_rib_best, l_clamp=lc, l_tie=lt, clamp_id=cid, n_clamp_bars=1, flat_tie_id=fid)
                                r = eval_fn(c)
                                if r["overall_pass"]:
                                    passed.append((_score_candidate(c, r, element, "aluminum"), c, r))
                                    break
                        else:
                            for tid in TIE_SECTIONS:
                                c = dict(base, l_rib=l_rib_best, l_clamp=lc, l_tie=lt, clamp_id=cid, n_clamp_bars=1, tie_id=tid)
                                r = eval_fn(c)
                                if r["overall_pass"]:
                                    passed.append((_score_candidate(c, r, element, "aluminum"), c, r))
                                    break
                        if len(passed) >= 24:
                            break
                    if len(passed) >= 24:
                        break
                if len(passed) >= 24:
                    break

    elif element == "slab":
        for lr in (250, 230, 210, 200, 180, 150):
            c_p = dict(base, l_rib=lr, l_prop_x=600, l_prop_y=600, prop_steel_id="q235_d60x4")
            r_p = eval_fn(c_p)
            if not _group_pass(r_p, 0):
                continue
            for lp in (1350, 1200, 1100, 1050, 1000, 900, 800, 700, 600):
                for pr in Q235_PROPS:
                    c = dict(base, l_rib=lr, l_prop_x=lp, l_prop_y=lp, prop_steel_id=pr)
                    r = eval_fn(c)
                    if r["overall_pass"]:
                        passed.append((_score_candidate(c, r, element, "aluminum"), c, r))
                        break
            if len(passed) >= 16:
                break

    else:  # beam
        l_rb_best = None
        for lrb in (250, 225, 200, 180, 150):
            c_p = dict(base, l_rib_bot=lrb, l_frame_bot=600, l_rib_side=200, l_frame_side=400, l_prop=600, prop_steel_id="q235_d60x4")
            r_p = eval_fn(c_p)
            if _group_pass(r_p, 0):
                l_rb_best = lrb
                break
        if l_rb_best is None:
            l_rb_best = float(base.get("l_rib_bot", 225))
        for lfb in (1050, 900, 800, 700, 600):
            for lrs in (300, 250, 200, 150):
                for lfs in (700, 600, 500, 400, 300):
                    for lp in (1200, 1050, 900, 800, 700, 600):
                        if tie_type == "thanh_la":
                            ties = FLAT_TIE_SECTIONS
                            tie_key = "flat_tie_id"
                        else:
                            ties = TIE_SECTIONS
                            tie_key = "tie_id"
                        c_probe = dict(base, l_rib_bot=l_rb_best, l_frame_bot=lfb, l_rib_side=lrs, l_frame_side=lfs, l_prop=lp, prop_steel_id="q235_d60x4", **{tie_key: ties[-1]})
                        r_probe = eval_fn(c_probe)
                        if not r_probe["overall_pass"]:
                            continue
                        for pr in Q235_PROPS:
                            for t_id in ties:
                                c = dict(c_probe, prop_steel_id=pr, **{tie_key: t_id})
                                r = eval_fn(c)
                                if r["overall_pass"]:
                                    passed.append((_score_candidate(c, r, element, "aluminum"), c, r))
                                    break
                        if len(passed) >= 20:
                            break
                    if len(passed) >= 20:
                        break
                if len(passed) >= 20:
                    break
            if len(passed) >= 20:
                break

    return passed


def optimize_formwork(element: str, user_inputs: Dict[str, Any]) -> Dict[str, Any]:
    """Find the most economical, 100%-passing formwork configuration for the given geometry."""
    system = _normalize_system(user_inputs.get("system", "plywood"))
    base = _base_inputs(system, element, user_inputs)

    evaluated = 0

    def _eval(cand: Dict[str, Any]) -> Dict[str, Any]:
        nonlocal evaluated
        evaluated += 1
        return calculate(element, cand)

    if system == "aluminum":
        candidates = _search_aluminum(element, base, _eval)
    elif system == "steel":
        candidates = _search_steel(element, base, _eval)
    else:
        candidates = _search_plywood(element, base, _eval)

    if not candidates:
        hint = (
            " Hãy thử chuyển từ Thanh la sang Ty xuyên hoặc giảm tốc độ đổ V."
            if system == "aluminum" and base.get("tie_type") == "thanh_la"
            else " Hãy giảm tốc độ đổ V hoặc chia đợt đổ nhỏ hơn."
        )
        raise ValueError(
            "Kích thước vượt quá giới hạn danh mục vật liệu hiện có." + hint
        )

    candidates.sort(key=lambda item: item[0])

    # Best option: lowest cost score with max utilization <= 95% if available
    preferred = [it for it in candidates if _max_ratio(it[2]) <= 95.0]
    best_score, best_cand, best_res = preferred[0] if preferred else candidates[0]
    best_sig = _material_signature(best_cand)
    best_ratio = _max_ratio(best_res)

    best_opt = _format_option(
        opt_id="optimal",
        label="Phương án tối ưu (Kinh tế & An toàn)",
        badge="Khuyên dùng",
        reason=(
            f"Đạt 100% điều kiện với hệ số làm việc lớn nhất {best_ratio:.1f}% — "
            f"cân bằng tối ưu giữa chi phí vật tư và dự trữ an toàn."
        ),
        cand=best_cand,
        res=best_res,
        element=element,
        system=system,
        score=best_score,
    )

    alternatives: List[Dict[str, Any]] = []
    # 2nd option: safest materially-different option with max ratio <= 75%
    safe_pool = [
        it for it in candidates
        if _max_ratio(it[2]) <= 75.0 and _material_signature(it[1]) != best_sig
    ]
    if safe_pool:
        s_score, s_cand, s_res = safe_pool[0]
        s_ratio = _max_ratio(s_res)
        alternatives.append(
            _format_option(
                opt_id="safe",
                label="Phương án an toàn dư tải",
                badge="Dự trữ cao",
                reason=(
                    f"Hệ số làm việc tối đa chỉ {s_ratio:.1f}% — phù hợp khi muốn "
                    f"độ cứng cao hơn hoặc thi công ở điều kiện tải trọng biến thiên."
                ),
                cand=s_cand,
                res=s_res,
                element=element,
                system=system,
                score=s_score,
            )
        )

    return {
        "element": element,
        "system": system,
        "evaluated_count": evaluated,
        "best": best_opt,
        "alternatives": alternatives,
    }
