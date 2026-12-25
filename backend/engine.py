"""TCVN 4453:1995 Formwork Calculation Engine.

Supports BOTH formwork systems:
1. traditional: Ván khuôn Gỗ phủ phim / Thép định hình + Xà gồ + Giáo nêm/PAL
2. aluminum:    Ván khuôn Nhôm GETO 6061-T6 (theo form thuyết minh PBL9)

And 4 structural elements: slab, beam, column, wall.

Internal units strictly: N, mm, MPa (N/mm^2).
Notation tokens use `_sub` and `^sup` (e.g. q_tc, q_tt, M_max, σ_max, mm^3, mm^4)
so BOTH the web UI (`fmtMathHtml`) and Word exporter (`_add_math_runs`) render
genuine subscripts & superscripts with ZERO ugly underscores.
"""

from __future__ import annotations
import math
from typing import Any, Dict, List, Tuple

from backend.materials import (
    ALUMINUM_SPEC,
    FLAT_TIE_MAP,
    JOIST_MAP,
    PANEL_MAP,
    PROP_MAP,
    STEEL_PANEL_MAP,
    STEEL_PROP_MAP,
    TIE_ROD_MAP,
    phi_tcvn5575,
)


def _get_scheme_coeffs(scheme: str) -> Tuple[float, float, float, str, str, str, str, str]:
    """Return (k_M, k_Q, k_f, label, note, kM_str, kQ_str, kf_str).
    - simple (1 nhịp):      M = ql^2/8, Q = 0.5ql,   f = 5ql^4/(384EJ)
    - two_span (2 nhịp):    M = ql^2/8, Q = 0.625ql, f = ql^4/(185EJ)
    - continuous (≥3 nhịp): M = ql^2/9, Q = 0.6ql,   f = ql^4/(128EJ)
    """
    if scheme == "simple":
        return (1.0 / 8.0, 0.5, 5.0 / 384.0, "Dầm đơn giản 1 nhịp", "k_M = 1/8, k_Q = 0.5, k_f = 5/384", "1/8", "0.5", "5/384")
    if scheme == "two_span":
        return (1.0 / 8.0, 0.625, 1.0 / 185.0, "Dầm liên tục 2 nhịp", "k_M = 1/8, k_Q = 0.625, k_f = 1/185", "1/8", "0.625", "1/185")
    return (1.0 / 9.0, 0.6, 1.0 / 128.0, "Dầm liên tục (≥ 3 nhịp)", "k_M = 1/9, k_Q = 0.6, k_f = 1/128", "1/9", "0.6", "1/128")


def _make_check(
    name: str,
    formula: str,
    substitution: str,
    value: float,
    limit: float,
    unit: str,
    kind: str = "strength",
    eq: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    ratio = (value / limit * 100.0) if limit > 0 else 999.9
    passed = value <= limit + 1e-9
    out = {
        "name": name,
        "formula": formula,
        "substitution": substitution,
        "value": round(value, 3),
        "limit": round(limit, 3),
        "unit": unit,
        "ratio_pct": round(ratio, 1),
        "passed": passed,
        "kind": kind,
    }
    if eq is not None:
        out["eq"] = eq
    return out


def _build_bending_checks(
    label_prefix: str,
    q_tt_n_mm: float,
    q_tc_n_mm: float,
    span_mm: float,
    W_mm3: float,
    I_mm4: float,
    E_mpa: float,
    f_mpa: float,
    scheme: str,
    deflection_ratio: float | None = 400.0,
    def_limit_mm: float | None = None,
    shear_params: Dict[str, float] | None = None,
    custom_kM: float | None = None,
    custom_kM_str: str | None = None,
) -> List[Dict[str, Any]]:
    kM, kQ, kf, _, _, kM_str, kQ_str, kf_str = _get_scheme_coeffs(scheme)
    if custom_kM is not None:
        kM = custom_kM
        kM_str = custom_kM_str or f"{kM:.3g}"

    M = kM * q_tt_n_mm * (span_mm ** 2)
    sigma = M / W_mm3
    checks = [
        _make_check(
            name=f"Cường độ uốn ({label_prefix})",
            formula=f"σ_max = M_max / W = ({kM_str}·q_tt·l^2) / W ≤ [f]",
            substitution=(
                f"M_max = ({kM_str}) × {q_tt_n_mm:.4f} × {span_mm:.0f}^2 = {M:,.1f} N·mm; "
                f"σ_max = {M:,.1f} / {W_mm3:,.2f} = {sigma:.2f} MPa ≤ [f] = {f_mpa:.1f} MPa"
            ),
            value=sigma,
            limit=f_mpa,
            unit="MPa",
            kind="strength",
            eq={
                "kind": "bending",
                "kM_str": kM_str,
                "q_tt": q_tt_n_mm,
                "l": span_mm,
                "M": M,
                "W": W_mm3,
                "value": sigma,
                "limit": f_mpa,
            },
        )
    ]

    if shear_params is not None:
        b_mm = shear_params["b"]
        t_mm = shear_params["t"]
        tau_allow = shear_params["tau"]
        Q = kQ * q_tt_n_mm * span_mm
        tau = 1.5 * Q / (b_mm * t_mm)
        checks.append(
            _make_check(
                name=f"Cường độ cắt ({label_prefix})",
                formula=f"τ_max = 1.5·Q_max / (b·t) = 1.5·({kQ_str}·q_tt·l) / (b·t) ≤ [τ]",
                substitution=(
                    f"Q_max = {kQ_str} × {q_tt_n_mm:.4f} × {span_mm:.0f} = {Q:,.1f} N; "
                    f"τ_max = 1.5 × {Q:,.1f} / ({b_mm:.0f} × {t_mm:.0f}) = {tau:.3f} MPa ≤ [τ] = {tau_allow:.2f} MPa"
                ),
                value=tau,
                limit=tau_allow,
                unit="MPa",
                kind="strength",
                eq={
                    "kind": "shear",
                    "kQ_str": kQ_str,
                    "q_tt": q_tt_n_mm,
                    "l": span_mm,
                    "Q": Q,
                    "b": b_mm,
                    "t": t_mm,
                    "value": tau,
                    "limit": tau_allow,
                },
            )
        )

    f_val = kf * q_tc_n_mm * (span_mm ** 4) / (E_mpa * I_mm4)
    if def_limit_mm is not None:
        f_lim = def_limit_mm
        lim_formula = f"[f] = {f_lim:.2f} mm (ACI 347R-14)"
    else:
        dr = deflection_ratio or 400.0
        f_lim = span_mm / dr
        lim_formula = f"[f] = l/{dr:.0f}"

    checks.append(
        _make_check(
            name=f"Độ võng ({label_prefix})",
            formula=f"f_max = {kf_str}·q_tc·l^4 / (E·J) ≤ {lim_formula}",
            substitution=(
                f"f_max = ({kf_str}) × {q_tc_n_mm:.4f} × {span_mm:.0f}^4 / "
                f"({E_mpa:,.0f} × {I_mm4:,.2f}) = {f_val:.3f} mm ≤ [f] = {f_lim:.3f} mm"
            ),
            value=f_val,
            limit=f_lim,
            unit="mm",
            kind="deflection",
            eq={
                "kind": "deflection",
                "kf_str": kf_str,
                "q_tc": q_tc_n_mm,
                "l": span_mm,
                "E": E_mpa,
                "J": I_mm4,
                "value": f_val,
                "limit": f_lim,
                "deflection_ratio": None if def_limit_mm is not None else (deflection_ratio or 400.0),
                "def_limit_mm": def_limit_mm,
            },
        )
    )
    return checks


def _finalize_result(
    element: str,
    element_title: str,
    system: str,
    system_label: str,
    summary_inputs: List[Dict[str, str]],
    section_table: List[Dict[str, str]],
    loads: List[Dict[str, Any]],
    groups: List[Dict[str, Any]],
    boq: List[Dict[str, Any]],
    geometry: Dict[str, Any],
    scheme_label: str,
    deflection_note: str,
) -> Dict[str, Any]:
    total_checks = 0
    passed_count = 0
    failed_names: List[str] = []
    for grp in groups:
        grp_pass = True
        for c in grp["checks"]:
            total_checks += 1
            if c["passed"]:
                passed_count += 1
            else:
                grp_pass = False
                failed_names.append(c["name"])
        grp["passed"] = grp_pass

    return {
        "element": element,
        "element_title": element_title,
        "system": system,
        "system_label": system_label,
        "standard": "TCVN 4453:1995",
        "scheme_label": scheme_label,
        "deflection_note": deflection_note,
        "overall_pass": passed_count == total_checks,
        "passed_count": passed_count,
        "total_checks": total_checks,
        "failed_names": failed_names,
        "summary_inputs": summary_inputs,
        "section_table": section_table,
        "loads": loads,
        "groups": groups,
        "boq": boq,
        "geometry": geometry,
    }


def _positive(val: Any, name: str) -> float:
    v = float(val)
    if v <= 0 or math.isnan(v) or math.isinf(v):
        raise ValueError(f"Giá trị '{name}' phải lớn hơn 0.")
    return v


def _require_key(mapping: Dict[str, Any], key: str, label: str) -> Dict[str, Any]:
    if key not in mapping:
        raise ValueError(f"Không tìm thấy vật liệu {label}: '{key}'.")
    return mapping[key]


def _lateral_concrete_pressure(H_mm: float, V_m_h: float, k1: float, k2: float) -> Tuple[float, float, float]:
    H_m = H_mm / 1000.0
    p_hydro = 25.0 * H_m
    p_speed = 25.0 * (0.27 * V_m_h + 0.78) * k1 * k2
    return p_hydro, p_speed, min(p_hydro, p_speed)


# ==============================================================================
# TRADITIONAL FORMWORK (GỖ PHỦ PHIM / THÉP ĐỊNH HÌNH)
# ==============================================================================

def _effective_clamp_props(joist: Dict[str, Any], n_extra: int) -> Tuple[float, float, int, str]:
    """Avoid double-multiplying when user already selected a paired 2× section."""
    base_bars = int(joist.get("bars", 1))
    if base_bars >= 2:
        return joist["W"], joist["I"], base_bars, joist["name"]
    total_bars = max(1, int(n_extra))
    label = joist["name"] if total_bars == 1 else f"{total_bars}×{joist['name']}"
    return joist["W"] * total_bars, joist["I"] * total_bars, total_bars, label


def calculate_slab(req: Dict[str, Any]) -> Dict[str, Any]:
    h_s = _positive(req.get("h_s", 120), "h_s")
    span_b = _positive(req.get("span_b", 5000), "span_b")
    span_l = _positive(req.get("span_l", 6000), "span_l")
    g_vk = _positive(req.get("g_vk", 0.40), "g_vk")
    l1 = _positive(req.get("l1", 300), "l1")
    l2 = _positive(req.get("l2", 900), "l2")
    l3 = _positive(req.get("l3", 1200), "l3")
    scheme = req.get("scheme", "continuous")
    def_ratio = _positive(req.get("deflection_ratio", 400), "deflection_ratio")

    panel = _require_key(PANEL_MAP, req.get("panel_id", "ply_18"), "ván mặt")
    j1 = _require_key(JOIST_MAP, req.get("joist1_id", "box_50x50x1.8"), "xà gồ phụ")
    j2 = _require_key(JOIST_MAP, req.get("joist2_id", "box_50x100x2.0"), "xà gồ chính")
    prop = _require_key(PROP_MAP, req.get("prop_id", "giao_nem_d49"), "cột chống")
    _, _, _, scheme_label, scheme_note, _, _, _ = _get_scheme_coeffs(scheme)

    g_bt_tc = 25.0 * (h_s / 1000.0)
    g_bt_tt = g_bt_tc * 1.2
    g_vk_tc = g_vk
    g_vk_tt = g_vk_tc * 1.1
    p1_tc, p1_tt = 2.5, 2.5 * 1.3
    p2_tc, p2_tt = 1.5, 1.5 * 1.3
    pd_tc, pd_tt = 2.0, 2.0 * 1.3

    q_tc_1 = g_bt_tc + g_vk_tc + p1_tc + pd_tc
    q_tt_1 = g_bt_tt + g_vk_tt + p1_tt + pd_tt
    q_tc_2 = g_bt_tc + g_vk_tc + p2_tc + pd_tc
    q_tt_2 = g_bt_tt + g_vk_tt + p2_tt + pd_tt
    q_tc_def = g_bt_tc + g_vk_tc

    loads = [
        {"name": "Trọng lượng BTCT tươi (γ_bt = 25 kN/m^3)", "symbol": "g_1", "q_tc": round(g_bt_tc, 3), "n": 1.2, "q_tt": round(g_bt_tt, 3), "unit": "kN/m^2", "note": "Tĩnh tải"},
        {"name": "Trọng lượng ván khuôn & xà gồ", "symbol": "g_2", "q_tc": round(g_vk_tc, 3), "n": 1.1, "q_tt": round(g_vk_tt, 3), "unit": "kN/m^2", "note": "Tĩnh tải"},
        {"name": "Người & dụng cụ thi công (ván, xà gồ phụ)", "symbol": "g_3", "q_tc": round(p1_tc, 3), "n": 1.3, "q_tt": round(p1_tt, 3), "unit": "kN/m^2", "note": "Hoạt tải"},
        {"name": "Người & dụng cụ thi công (xà gồ chính, chống)", "symbol": "g_4", "q_tc": round(p2_tc, 3), "n": 1.3, "q_tt": round(p2_tt, 3), "unit": "kN/m^2", "note": "Hoạt tải"},
        {"name": "Tải trọng đầm rung bê tông", "symbol": "g_5", "q_tc": round(pd_tc, 3), "n": 1.3, "q_tt": round(pd_tt, 3), "unit": "kN/m^2", "note": "Hoạt tải"},
        {"name": "Tổng tải tính ván mặt & xà gồ phụ", "symbol": "P_tt1", "q_tc": round(q_tc_1, 3), "n": "-", "q_tt": round(q_tt_1, 3), "unit": "kN/m^2", "is_total": True, "note": "TTGH 1"},
        {"name": "Tổng tải tính xà gồ chính & cột chống", "symbol": "P_tt2", "q_tc": round(q_tc_2, 3), "n": "-", "q_tt": round(q_tt_2, 3), "unit": "kN/m^2", "is_total": True, "note": "TTGH 1"},
        {"name": "Tải tiêu chuẩn kiểm tra độ võng (tĩnh tải)", "symbol": "P_tc", "q_tc": round(q_tc_def, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "is_total": True, "note": "TTGH 2"},
    ]

    b_strip = 1000.0
    t_p = panel["t"]
    W_p = b_strip * (t_p ** 2) / 6.0
    I_p = b_strip * (t_p ** 3) / 12.0
    panel_checks = _build_bending_checks(
        "Ván mặt", q_tt_1, q_tc_def, l1, W_p, I_p, panel["E"], panel["f"], scheme,
        deflection_ratio=def_ratio,
        shear_params={"b": b_strip, "t": t_p, "tau": panel["tau"]} if panel["is_wood"] else None,
    )

    q_tt_j1 = q_tt_1 * (l1 / 1000.0)
    q_tc_j1 = q_tc_def * (l1 / 1000.0)
    j1_checks = _build_bending_checks("Xà gồ phụ", q_tt_j1, q_tc_j1, l2, j1["W"], j1["I"], j1["E"], j1["f"], scheme, deflection_ratio=def_ratio)

    q_tt_j2 = q_tt_2 * (l2 / 1000.0)
    q_tc_j2 = q_tc_def * (l2 / 1000.0)
    j2_checks = _build_bending_checks("Xà gồ chính", q_tt_j2, q_tc_j2, l3, j2["W"], j2["I"], j2["E"], j2["f"], scheme, deflection_ratio=def_ratio)

    area_truyen = (l2 / 1000.0) * (l3 / 1000.0)
    n_prop = q_tt_2 * area_truyen
    prop_check = _make_check(
        name="Sức chịu tải cột chống",
        formula="N = q_tt2 × (l_2 × l_3) ≤ [N]",
        substitution=f"N = {q_tt_2:.3f} × ({l2/1000:.2f} × {l3/1000:.2f}) = {n_prop:.2f} kN ≤ [N] = {prop['capacity_kn']:.1f} kN",
        value=n_prop,
        limit=prop["capacity_kn"],
        unit="kN",
        kind="stability",
        eq={"kind": "prop_simple", "q": q_tt_2, "a": l2 / 1000.0, "b": l3 / 1000.0, "n_div": 1, "value": n_prop, "limit": prop["capacity_kn"]},
    )

    groups = [
        {"title": f"Kiểm tra ván mặt sàn ({panel['name']})", "meta": f"Dải tính b = 1000 mm, dày t = {t_p:.0f} mm, nhịp l_1 = {l1:.0f} mm, W = {W_p:,.0f} mm^3, J = {I_p:,.0f} mm^4", "checks": panel_checks},
        {"title": f"Kiểm tra xà gồ phụ lớp 1 ({j1['name']})", "meta": f"Bước l_1 = {l1:.0f} mm, nhịp l_2 = {l2:.0f} mm, q_tt = {q_tt_j1:.3f} kN/m, W = {j1['W']:,.0f} mm^3, J = {j1['I']:,.0f} mm^4", "checks": j1_checks},
        {"title": f"Kiểm tra xà gồ chính lớp 2 ({j2['name']})", "meta": f"Bước l_2 = {l2:.0f} mm, nhịp l_3 = {l3:.0f} mm, q_tt = {q_tt_j2:.3f} kN/m, W = {j2['W']:,.0f} mm^3, J = {j2['I']:,.0f} mm^4", "checks": j2_checks},
        {"title": f"Kiểm tra hệ cột chống ({prop['name']})", "meta": f"Diện truyền tải F = {l2/1000:.2f} × {l3/1000:.2f} = {area_truyen:.3f} m^2/chân", "checks": [prop_check]},
    ]

    area_s = (span_b / 1000.0) * (span_l / 1000.0)
    n_j1_rows = math.ceil(span_l / l1) + 1
    n_j2_rows = math.ceil(span_b / l2) + 1
    b1 = int(j1.get("bars", 1))
    b2 = int(j2.get("bars", 1))
    boq = [
        {"item": f"Ván khuôn đáy sàn ({panel['name']})", "unit": "m^2", "qty": round(area_s, 2), "note": f"{span_b/1000:.2f} × {span_l/1000:.2f} m"},
        {"item": f"Xà gồ phụ ({j1['name']})", "unit": "m", "qty": round(n_j1_rows * span_b / 1000.0 * b1, 2), "note": f"{n_j1_rows} vị trí × {b1} thanh"},
        {"item": f"Xà gồ chính ({j2['name']})", "unit": "m", "qty": round(n_j2_rows * span_l / 1000.0 * b2, 2), "note": f"{n_j2_rows} vị trí × {b2} thanh"},
        {"item": f"Chân cột chống ({prop['name']})", "unit": "cái", "qty": int((math.ceil(span_b / l2) + 1) * (math.ceil(span_l / l3) + 1)), "note": f"Lưới {l2/1000:.2f} × {l3/1000:.2f} m"},
    ]

    section_table = [
        {"name": panel["name"], "section": f"1000×{t_p:.0f}", "E": f"{panel['E']:,.0f}", "R": f"{panel['f']:.1f}", "W": f"{W_p:,.0f}", "J": f"{I_p:,.0f}"},
        {"name": j1["name"], "section": (f"{b1}×" if b1 > 1 else "") + f"{j1['b']:.0f}×{j1['h']:.0f}×{j1['t']:.1f}", "E": f"{j1['E']:,.0f}", "R": f"{j1['f']:.1f}", "W": f"{j1['W']:,.0f}", "J": f"{j1['I']:,.0f}"},
        {"name": j2["name"], "section": (f"{b2}×" if b2 > 1 else "") + f"{j2['b']:.0f}×{j2['h']:.0f}×{j2['t']:.1f}", "E": f"{j2['E']:,.0f}", "R": f"{j2['f']:.1f}", "W": f"{j2['W']:,.0f}", "J": f"{j2['I']:,.0f}"},
    ]

    summary_inputs = [
        {"label": "Chiều dày sàn (h_s)", "value": f"{h_s:.0f} mm"},
        {"label": "Kích thước ô sàn (B × L)", "value": f"{span_b:.0f} × {span_l:.0f} mm"},
        {"label": "Sơ đồ tính toán", "value": f"{scheme_label} ({scheme_note})"},
        {"label": "Ván mặt sàn", "value": f"{panel['name']} (E = {panel['E']:,.0f} MPa, [f] = {panel['f']:.0f} MPa)"},
        {"label": "Xà gồ phụ lớp 1", "value": f"{j1['name']} — bước l_1 = {l1:.0f} mm"},
        {"label": "Xà gồ chính lớp 2", "value": f"{j2['name']} — bước l_2 = {l2:.0f} mm"},
        {"label": "Hệ cột chống", "value": f"{prop['name']} ([N] = {prop['capacity_kn']:.0f} kN) — bước l_3 = {l3:.0f} mm"},
        {"label": "Giới hạn độ võng", "value": f"[f] = l / {def_ratio:.0f}"},
    ]

    geometry = {"system": "traditional", "h_s": h_s, "span_b": span_b, "span_l": span_l, "l1": l1, "l2": l2, "l3": l3, "t_panel": panel["t"], "h_j1": j1["h"], "h_j2": j2["h"], "panel_name": panel["name"], "j1_name": j1["name"], "j2_name": j2["name"], "prop_name": prop["name"]}
    return _finalize_result("slab", "VÁN KHUÔN SÀN", "plywood", "Ván khuôn gỗ phủ phim (2 lớp xà gồ)", summary_inputs, section_table, loads, groups, boq, geometry, scheme_label, f"[f] = l / {def_ratio:.0f}")


def calculate_beam(req: Dict[str, Any]) -> Dict[str, Any]:
    b_d = _positive(req.get("b_d", 300), "b_d")
    h_d = _positive(req.get("h_d", 600), "h_d")
    h_s = float(req.get("h_s", 120))
    if h_s < 0 or h_s >= h_d:
        raise ValueError("Chiều dày sàn h_s phải nhỏ hơn chiều cao dầm h_d.")
    length_d = _positive(req.get("length_d", 6000), "length_d")
    g_vk = _positive(req.get("g_vk", 0.40), "g_vk")
    l1 = _positive(req.get("l1", 300), "l1")
    l2 = _positive(req.get("l2", 900), "l2")
    l_s = _positive(req.get("l_s", 300), "l_s")
    n_joists = int(_positive(req.get("n_joists", 2), "n_joists"))
    n_props = int(_positive(req.get("n_props", 1), "n_props"))
    scheme = req.get("scheme", "continuous")
    def_ratio = _positive(req.get("deflection_ratio", 400), "deflection_ratio")

    panel = _require_key(PANEL_MAP, req.get("panel_id", "ply_18"), "ván khuôn")
    joist = _require_key(JOIST_MAP, req.get("joist_id", "box_50x100x2.0"), "xà gồ đáy dầm")
    prop = _require_key(PROP_MAP, req.get("prop_id", "giao_nem_d49"), "cột chống")
    _, _, _, scheme_label, scheme_note, _, _, _ = _get_scheme_coeffs(scheme)
    h_side = h_d - h_s

    g_bt_tc = 25.0 * (h_d / 1000.0)
    g_bt_tt = g_bt_tc * 1.2
    g_vk_tc = g_vk
    g_vk_tt = g_vk_tc * 1.1
    p1_tc, p1_tt = 2.5, 2.5 * 1.3
    p2_tc, p2_tt = 1.5, 1.5 * 1.3
    pd_tc, pd_tt = 2.0, 2.0 * 1.3
    q_tc_1 = g_bt_tc + g_vk_tc + p1_tc + pd_tc
    q_tt_1 = g_bt_tt + g_vk_tt + p1_tt + pd_tt
    q_tt_2 = g_bt_tt + g_vk_tt + p2_tt + pd_tt
    q_tc_def = g_bt_tc + g_vk_tc
    p_ngang_tc = 25.0 * (h_side / 1000.0)
    p_ngang_tt = p_ngang_tc * 1.3
    p_side_tt = p_ngang_tt + pd_tt

    loads = [
        {"name": "Trọng lượng BTCT tươi đáy dầm (25×h_d)", "symbol": "g_1", "q_tc": round(g_bt_tc, 3), "n": 1.2, "q_tt": round(g_bt_tt, 3), "unit": "kN/m^2", "note": "Đáy dầm"},
        {"name": "Trọng lượng ván khuôn & xà gồ", "symbol": "g_2", "q_tc": round(g_vk_tc, 3), "n": 1.1, "q_tt": round(g_vk_tt, 3), "unit": "kN/m^2", "note": "Đáy dầm"},
        {"name": "Người & dụng cụ (ván đáy)", "symbol": "g_3", "q_tc": round(p1_tc, 3), "n": 1.3, "q_tt": round(p1_tt, 3), "unit": "kN/m^2", "note": "Đáy dầm"},
        {"name": "Người & dụng cụ (xà gồ, cột chống)", "symbol": "g_4", "q_tc": round(p2_tc, 3), "n": 1.3, "q_tt": round(p2_tt, 3), "unit": "kN/m^2", "note": "Đáy dầm"},
        {"name": "Tải trọng đầm rung bê tông", "symbol": "g_5", "q_tc": round(pd_tc, 3), "n": 1.3, "q_tt": round(pd_tt, 3), "unit": "kN/m^2", "note": "Đáy & Thành"},
        {"name": "Tổng tải tính ván đáy dầm", "symbol": "P_tt1", "q_tc": round(q_tc_1, 3), "n": "-", "q_tt": round(q_tt_1, 3), "unit": "kN/m^2", "is_total": True, "note": "TTGH 1"},
        {"name": "Tổng tải tính xà gồ & chống đáy dầm", "symbol": "P_tt2", "q_tc": round(g_bt_tc + g_vk_tc + p2_tc + pd_tc, 3), "n": "-", "q_tt": round(q_tt_2, 3), "unit": "kN/m^2", "is_total": True, "note": "TTGH 1"},
        {"name": "Áp lực ngang BTCT tươi lên thành dầm", "symbol": "p_1", "q_tc": round(p_ngang_tc, 3), "n": 1.3, "q_tt": round(p_ngang_tt, 3), "unit": "kN/m^2", "note": "Thành dầm"},
        {"name": "Tổng áp lực tính ván thành dầm", "symbol": "P_thành", "q_tc": round(p_ngang_tc + pd_tc, 3), "n": "-", "q_tt": round(p_side_tt, 3), "unit": "kN/m^2", "is_total": True, "note": "TTGH 1"},
    ]

    t_p = panel["t"]
    W_p = b_d * (t_p ** 2) / 6.0
    I_p = b_d * (t_p ** 3) / 12.0
    bottom_checks = _build_bending_checks(
        "Ván đáy dầm", q_tt_1 * b_d / 1000.0, q_tc_def * b_d / 1000.0, l1, W_p, I_p, panel["E"], panel["f"], scheme,
        deflection_ratio=def_ratio, shear_params={"b": b_d, "t": t_p, "tau": panel["tau"]} if panel["is_wood"] else None,
    )
    q_tt_j = q_tt_2 * (b_d / 1000.0) / n_joists
    q_tc_j = q_tc_def * (b_d / 1000.0) / n_joists
    joist_checks = _build_bending_checks("Xà gồ đáy dầm", q_tt_j, q_tc_j, l2, joist["W"], joist["I"], joist["E"], joist["f"], scheme, deflection_ratio=def_ratio)

    n_prop_val = q_tt_2 * (b_d / 1000.0) * (l2 / 1000.0) / n_props
    prop_check = _make_check(
        name="Sức chịu tải cột chống đáy dầm",
        formula="N = (q_tt2 × b_d × l_2) / n_chống ≤ [N]",
        substitution=f"N = ({q_tt_2:.3f} × {b_d/1000:.2f} × {l2/1000:.2f}) / {n_props} = {n_prop_val:.2f} kN ≤ [N] = {prop['capacity_kn']:.1f} kN",
        value=n_prop_val, limit=prop["capacity_kn"], unit="kN", kind="stability",
        eq={"kind": "prop_simple", "q": q_tt_2, "a": b_d / 1000.0, "b": l2 / 1000.0, "n_div": n_props, "value": n_prop_val, "limit": prop["capacity_kn"]},
    )

    W_side = 1000.0 * (t_p ** 2) / 6.0
    I_side = 1000.0 * (t_p ** 3) / 12.0
    side_checks = _build_bending_checks(
        "Ván thành dầm", p_side_tt, p_ngang_tc, l_s, W_side, I_side, panel["E"], panel["f"], scheme,
        deflection_ratio=def_ratio, shear_params={"b": 1000.0, "t": t_p, "tau": panel["tau"]} if panel["is_wood"] else None,
    )

    groups = [
        {"title": f"Kiểm tra ván đáy dầm ({panel['name']})", "meta": f"Bề rộng b_d = {b_d:.0f} mm, dày t = {t_p:.0f} mm, nhịp l_1 = {l1:.0f} mm", "checks": bottom_checks},
        {"title": f"Kiểm tra xà gồ dọc đáy dầm ({n_joists} thanh {joist['name']})", "meta": f"Tải trên 1 thanh: q_tt = {q_tt_j:.3f} kN/m, nhịp l_2 = {l2:.0f} mm", "checks": joist_checks},
        {"title": f"Kiểm tra cột chống đáy dầm ({prop['name']})", "meta": f"Số chân chống/hàng: {n_props}, bước dọc l_2 = {l2:.0f} mm", "checks": [prop_check]},
        {"title": f"Kiểm tra ván thành dầm ({panel['name']})", "meta": f"Chiều cao thành h_thành = h_d − h_s = {h_side:.0f} mm, bước sườn đứng l_s = {l_s:.0f} mm", "checks": side_checks},
    ]

    boq = [
        {"item": f"Ván khuôn đáy dầm ({panel['name']})", "unit": "m^2", "qty": round(b_d / 1000.0 * length_d / 1000.0, 2), "note": f"{b_d/1000:.2f} × {length_d/1000:.2f} m"},
        {"item": f"Ván khuôn 2 thành dầm ({panel['name']})", "unit": "m^2", "qty": round(2.0 * h_side / 1000.0 * length_d / 1000.0, 2), "note": f"2 × {h_side/1000:.2f} × {length_d/1000:.2f} m"},
        {"item": f"Xà gồ dọc đáy dầm ({joist['name']})", "unit": "m", "qty": round(n_joists * length_d / 1000.0, 2), "note": f"{n_joists} thanh × {length_d/1000:.2f} m"},
        {"item": f"Cột chống đáy dầm ({prop['name']})", "unit": "cái", "qty": int((math.ceil(length_d / l2) + 1) * n_props), "note": f"{n_props} chân/hàng, bước {l2/1000:.2f} m"},
    ]

    section_table = [
        {"name": f"Ván đáy ({panel['name']})", "section": f"{b_d:.0f}×{t_p:.0f}", "E": f"{panel['E']:,.0f}", "R": f"{panel['f']:.1f}", "W": f"{W_p:,.0f}", "J": f"{I_p:,.0f}"},
        {"name": f"Xà gồ ({joist['name']})", "section": f"{joist['b']:.0f}×{joist['h']:.0f}×{joist['t']:.1f}", "E": f"{joist['E']:,.0f}", "R": f"{joist['f']:.1f}", "W": f"{joist['W']:,.0f}", "J": f"{joist['I']:,.0f}"},
    ]

    summary_inputs = [
        {"label": "Tiết diện dầm (b_d × h_d)", "value": f"{b_d:.0f} × {h_d:.0f} mm (L_d = {length_d:.0f} mm)"},
        {"label": "Chiều dày sàn giao dầm (h_s)", "value": f"{h_s:.0f} mm (h_thành = {h_side:.0f} mm)"},
        {"label": "Sơ đồ tính toán", "value": f"{scheme_label} ({scheme_note})"},
        {"label": "Ván đáy & thành dầm", "value": f"{panel['name']} (l_1 = {l1:.0f} mm, l_s = {l_s:.0f} mm)"},
        {"label": "Xà gồ dọc đáy dầm", "value": f"{n_joists} thanh {joist['name']} (nhịp l_2 = {l2:.0f} mm)"},
        {"label": "Cột chống đáy dầm", "value": f"{n_props} chân/hàng {prop['name']} ([N] = {prop['capacity_kn']:.0f} kN)"},
        {"label": "Giới hạn độ võng", "value": f"[f] = l / {def_ratio:.0f}"},
    ]

    geometry = {"system": "traditional", "b_d": b_d, "h_d": h_d, "h_s": h_s, "h_side": h_side, "length_d": length_d, "l1": l1, "l2": l2, "l_s": l_s, "n_joists": n_joists, "n_props": n_props, "t_panel": t_p, "h_joist": joist["h"], "panel_name": panel["name"], "joist_name": joist["name"], "prop_name": prop["name"]}
    return _finalize_result("beam", "VÁN KHUÔN DẦM", "plywood", "Ván khuôn gỗ phủ phim (2 lớp xà gồ)", summary_inputs, section_table, loads, groups, boq, geometry, scheme_label, f"[f] = l / {def_ratio:.0f}")


def calculate_column(req: Dict[str, Any]) -> Dict[str, Any]:
    b_c = _positive(req.get("b_c", 400), "b_c")
    h_c = _positive(req.get("h_c", 600), "h_c")
    H_c = _positive(req.get("H_c", 3600), "H_c")
    V = _positive(req.get("pour_speed", 1.5), "pour_speed")
    k1 = _positive(req.get("k1", 1.0), "k1")
    k2 = _positive(req.get("k2", 1.0), "k2")
    l_s = _positive(req.get("l_s", 200), "l_s")
    l_g = _positive(req.get("l_g", 500), "l_g")
    n_clamp_bars = int(_positive(req.get("n_clamp_bars", 2), "n_clamp_bars"))
    scheme = req.get("scheme", "continuous")
    def_ratio = _positive(req.get("deflection_ratio", 400), "deflection_ratio")

    panel = _require_key(PANEL_MAP, req.get("panel_id", "ply_18"), "ván mặt cột")
    rib = _require_key(JOIST_MAP, req.get("rib_id", "box_50x50x1.8"), "sườn đứng")
    clamp = _require_key(JOIST_MAP, req.get("clamp_id", "box_50x100x2.0"), "gông cột")
    tie = _require_key(TIE_ROD_MAP, req.get("tie_id", "ty_d14"), "ty ren gông cột")
    _, _, _, scheme_label, scheme_note, _, _, _ = _get_scheme_coeffs(scheme)

    p_hydro, p_speed, p_bt_tc = _lateral_concrete_pressure(H_c, V, k1, k2)
    p_bt_tt = p_bt_tc * 1.3
    p_do_tc, p_do_tt = 4.0, 4.0 * 1.3
    p_tt_tot = p_bt_tt + p_do_tt

    loads = [
        {"name": f"Áp lực thủy tĩnh γ_bt·H (H = {H_c/1000:.2f} m)", "symbol": "p_h", "q_tc": round(p_hydro, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "note": "Tham khảo"},
        {"name": f"Áp lực tốc độ đổ V = {V:.2f} m/h (k_1 = {k1:.2f}, k_2 = {k2:.2f})", "symbol": "p_v", "q_tc": round(p_speed, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "note": "Tham khảo"},
        {"name": "Áp lực ngang BTCT tươi (min)", "symbol": "g_1", "q_tc": round(p_bt_tc, 3), "n": 1.3, "q_tt": round(p_bt_tt, 3), "unit": "kN/m^2", "note": "Hoạt tải ngang"},
        {"name": "Chấn động khi đổ bê tông (bơm/thùng)", "symbol": "g_2", "q_tc": round(p_do_tc, 3), "n": 1.3, "q_tt": round(p_do_tt, 3), "unit": "kN/m^2", "note": "Hoạt tải ngang"},
        {"name": "Tổng áp lực ngang tính toán", "symbol": "P_tt", "q_tc": round(p_bt_tc + p_do_tc, 3), "n": "-", "q_tt": round(p_tt_tot, 3), "unit": "kN/m^2", "is_total": True, "note": "TTGH 1"},
        {"name": "Áp lực tiêu chuẩn kiểm tra độ võng", "symbol": "P_tc", "q_tc": round(p_bt_tc, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "is_total": True, "note": "TTGH 2"},
    ]

    t_p = panel["t"]
    W_p = 1000.0 * (t_p ** 2) / 6.0
    I_p = 1000.0 * (t_p ** 3) / 12.0
    panel_checks = _build_bending_checks(
        "Ván mặt cột", p_tt_tot, p_bt_tc, l_s, W_p, I_p, panel["E"], panel["f"], scheme,
        deflection_ratio=def_ratio, shear_params={"b": 1000.0, "t": t_p, "tau": panel["tau"]} if panel["is_wood"] else None,
    )
    rib_checks = _build_bending_checks("Sườn đứng cột", p_tt_tot * l_s / 1000.0, p_bt_tc * l_s / 1000.0, l_g, rib["W"], rib["I"], rib["E"], rib["f"], scheme, deflection_ratio=def_ratio)

    max_side = max(b_c, h_c)
    L_clamp = max_side + 2.0 * t_p + 2.0 * rib["h"]
    q_tt_clamp = p_tt_tot * (l_g / 1000.0)
    q_tc_clamp = p_bt_tc * (l_g / 1000.0)
    W_clamp, I_clamp, eff_clamp_bars, clamp_disp = _effective_clamp_props(clamp, n_clamp_bars)
    clamp_checks = _build_bending_checks(f"Gông cột ({clamp_disp})", q_tt_clamp, q_tc_clamp, L_clamp, W_clamp, I_clamp, clamp["E"], clamp["f"], "simple", deflection_ratio=def_ratio)
    n_ty = 0.5 * q_tt_clamp * (max_side / 1000.0)
    clamp_checks.append(_make_check(
        name=f"Lực kéo ty ren gông cột ({tie['name']})",
        formula="N_ty = 0.5 × (P_tt × l_g) × max(b_c, h_c) ≤ [N_ty]",
        substitution=f"N_ty = 0.5 × ({p_tt_tot:.2f} × {l_g/1000:.2f}) × {max_side/1000:.2f} = {n_ty:.2f} kN ≤ [N_ty] = {tie['capacity_kn']:.2f} kN",
        value=n_ty, limit=tie["capacity_kn"], unit="kN", kind="stability",
    ))

    groups = [
        {"title": f"Kiểm tra ván mặt cột ({panel['name']})", "meta": f"Dải tính b = 1000 mm, dày t = {t_p:.0f} mm, bước sườn đứng l_s = {l_s:.0f} mm", "checks": panel_checks},
        {"title": f"Kiểm tra sườn đứng ({rib['name']})", "meta": f"Bước l_s = {l_s:.0f} mm, bước gông l_g = {l_g:.0f} mm", "checks": rib_checks},
        {"title": f"Kiểm tra gông cột ({clamp_disp}) & {tie['name']}", "meta": f"Dầm đơn giản nhịp L_gông = {L_clamp:.0f} mm, W = {W_clamp:,.0f} mm^3", "checks": clamp_checks},
    ]

    perimeter_m = 2.0 * (b_c + h_c) / 1000.0
    n_ribs = 2 * (math.ceil(b_c / l_s) + 1) + 2 * (math.ceil(h_c / l_s) + 1)
    n_clamp_levels = math.ceil(H_c / l_g) + 1
    boq = [
        {"item": f"Ván khuôn cột ({panel['name']})", "unit": "m^2", "qty": round(perimeter_m * H_c / 1000.0, 2), "note": f"Chu vi {perimeter_m:.2f} × H {H_c/1000:.2f} m"},
        {"item": f"Sườn đứng cột ({rib['name']})", "unit": "m", "qty": round(n_ribs * H_c / 1000.0 * int(rib.get("bars", 1)), 2), "note": f"{n_ribs} vị trí × {H_c/1000:.2f} m"},
        {"item": f"Gông cột ({clamp_disp})", "unit": "m", "qty": round(n_clamp_levels * 4 * ((max_side + 300.0) / 1000.0) * eff_clamp_bars, 2), "note": f"{n_clamp_levels} tầng gông"},
        {"item": f"Ty ren & bát chuồn ({tie['name']})", "unit": "bộ", "qty": int(n_clamp_levels * 2), "note": f"{n_clamp_levels} tầng × 2 ty/tầng"},
    ]

    section_table = [
        {"name": panel["name"], "section": f"1000×{t_p:.0f}", "E": f"{panel['E']:,.0f}", "R": f"{panel['f']:.1f}", "W": f"{W_p:,.0f}", "J": f"{I_p:,.0f}"},
        {"name": rib["name"], "section": f"{rib['b']:.0f}×{rib['h']:.0f}×{rib['t']:.1f}", "E": f"{rib['E']:,.0f}", "R": f"{rib['f']:.1f}", "W": f"{rib['W']:,.0f}", "J": f"{rib['I']:,.0f}"},
        {"name": f"Gông ({clamp_disp})", "section": f"{eff_clamp_bars}×{clamp['b']:.0f}×{clamp['h']:.0f}×{clamp['t']:.1f}", "E": f"{clamp['E']:,.0f}", "R": f"{clamp['f']:.1f}", "W": f"{W_clamp:,.0f}", "J": f"{I_clamp:,.0f}"},
    ]

    summary_inputs = [
        {"label": "Tiết diện & chiều cao cột", "value": f"b_c × h_c = {b_c:.0f} × {h_c:.0f} mm, H_c = {H_c:.0f} mm"},
        {"label": "Tốc độ đổ bê tông (V)", "value": f"{V:.2f} m/h (k_1 = {k1:.2f}, k_2 = {k2:.2f})"},
        {"label": "Sơ đồ tính toán", "value": f"{scheme_label} ({scheme_note})"},
        {"label": "Ván mặt cột", "value": f"{panel['name']} (t = {t_p:.0f} mm)"},
        {"label": "Sườn đứng", "value": f"{rib['name']} — bước l_s = {l_s:.0f} mm"},
        {"label": "Gông cột", "value": f"{n_clamp_bars} thanh {clamp['name']} — bước l_g = {l_g:.0f} mm"},
        {"label": "Ty ren gông cột", "value": f"{tie['name']} ([N_ty] = {tie['capacity_kn']:.2f} kN)"},
        {"label": "Giới hạn độ võng", "value": f"[f] = l / {def_ratio:.0f}"},
    ]

    geometry = {"system": "traditional", "b_c": b_c, "h_c": h_c, "H_c": H_c, "l_s": l_s, "l_g": l_g, "t_panel": t_p, "h_rib": rib["h"], "h_clamp": clamp["h"], "n_clamp_bars": n_clamp_bars, "panel_name": panel["name"], "rib_name": rib["name"], "clamp_name": clamp["name"], "tie_name": tie["name"]}
    return _finalize_result("column", "VÁN KHUÔN CỘT", "plywood", "Ván khuôn gỗ phủ phim (2 lớp xà gồ)", summary_inputs, section_table, loads, groups, boq, geometry, scheme_label, f"[f] = l / {def_ratio:.0f}")


def calculate_wall(req: Dict[str, Any]) -> Dict[str, Any]:
    t_w = _positive(req.get("t_w", 300), "t_w")
    H_w = _positive(req.get("H_w", 3600), "H_w")
    L_w = _positive(req.get("L_w", 6000), "L_w")
    V = _positive(req.get("pour_speed", 1.5), "pour_speed")
    k1 = _positive(req.get("k1", 1.0), "k1")
    k2 = _positive(req.get("k2", 1.0), "k2")
    l1 = _positive(req.get("l1", 250), "l1")
    l2 = _positive(req.get("l2", 600), "l2")
    l3 = _positive(req.get("l3", 600), "l3")
    n_waler_bars = int(_positive(req.get("n_waler_bars", 2), "n_waler_bars"))
    scheme = req.get("scheme", "continuous")
    def_ratio = _positive(req.get("deflection_ratio", 400), "deflection_ratio")

    panel = _require_key(PANEL_MAP, req.get("panel_id", "ply_18"), "ván mặt vách")
    rib = _require_key(JOIST_MAP, req.get("rib_id", "box_50x50x1.8"), "sườn đứng")
    waler = _require_key(JOIST_MAP, req.get("waler_id", "box_50x100x2.0"), "sườn ngang")
    tie = _require_key(TIE_ROD_MAP, req.get("tie_id", "ty_d14"), "ty ren xuyên vách")
    _, _, _, scheme_label, scheme_note, _, _, _ = _get_scheme_coeffs(scheme)

    p_hydro, p_speed, p_bt_tc = _lateral_concrete_pressure(H_w, V, k1, k2)
    p_bt_tt = p_bt_tc * 1.3
    p_do_tc, p_do_tt = 4.0, 4.0 * 1.3
    p_tt_tot = p_bt_tt + p_do_tt

    loads = [
        {"name": f"Áp lực thủy tĩnh γ_bt·H (H = {H_w/1000:.2f} m)", "symbol": "p_h", "q_tc": round(p_hydro, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "note": "Tham khảo"},
        {"name": f"Áp lực tốc độ đổ V = {V:.2f} m/h (k_1 = {k1:.2f}, k_2 = {k2:.2f})", "symbol": "p_v", "q_tc": round(p_speed, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "note": "Tham khảo"},
        {"name": "Áp lực ngang BTCT tươi (min)", "symbol": "g_1", "q_tc": round(p_bt_tc, 3), "n": 1.3, "q_tt": round(p_bt_tt, 3), "unit": "kN/m^2", "note": "Hoạt tải ngang"},
        {"name": "Chấn động khi đổ bê tông (bơm/thùng)", "symbol": "g_2", "q_tc": round(p_do_tc, 3), "n": 1.3, "q_tt": round(p_do_tt, 3), "unit": "kN/m^2", "note": "Hoạt tải ngang"},
        {"name": "Tổng áp lực ngang tính toán", "symbol": "P_tt", "q_tc": round(p_bt_tc + p_do_tc, 3), "n": "-", "q_tt": round(p_tt_tot, 3), "unit": "kN/m^2", "is_total": True, "note": "TTGH 1"},
        {"name": "Áp lực tiêu chuẩn kiểm tra độ võng", "symbol": "P_tc", "q_tc": round(p_bt_tc, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "is_total": True, "note": "TTGH 2"},
    ]

    t_p = panel["t"]
    W_p = 1000.0 * (t_p ** 2) / 6.0
    I_p = 1000.0 * (t_p ** 3) / 12.0
    panel_checks = _build_bending_checks(
        "Ván mặt vách", p_tt_tot, p_bt_tc, l1, W_p, I_p, panel["E"], panel["f"], scheme,
        deflection_ratio=def_ratio, shear_params={"b": 1000.0, "t": t_p, "tau": panel["tau"]} if panel["is_wood"] else None,
    )
    rib_checks = _build_bending_checks("Sườn đứng vách", p_tt_tot * l1 / 1000.0, p_bt_tc * l1 / 1000.0, l2, rib["W"], rib["I"], rib["E"], rib["f"], scheme, deflection_ratio=def_ratio)
    W_waler, I_waler, eff_waler_bars, waler_disp = _effective_clamp_props(waler, n_waler_bars)
    waler_checks = _build_bending_checks(f"Sườn ngang ({waler_disp})", p_tt_tot * l2 / 1000.0, p_bt_tc * l2 / 1000.0, l3, W_waler, I_waler, waler["E"], waler["f"], scheme, deflection_ratio=def_ratio)

    area_tie = (l2 / 1000.0) * (l3 / 1000.0)
    n_ty = p_tt_tot * area_tie
    tie_check = _make_check(
        name=f"Sức chịu kéo ty ren ({tie['name']})",
        formula="N_ty = P_tt × (l_2 × l_3) ≤ [N_ty]",
        substitution=f"N_ty = {p_tt_tot:.2f} × ({l2/1000:.2f} × {l3/1000:.2f}) = {n_ty:.2f} kN ≤ [N_ty] = {tie['capacity_kn']:.2f} kN",
        value=n_ty, limit=tie["capacity_kn"], unit="kN", kind="stability",
    )

    groups = [
        {"title": f"Kiểm tra ván mặt vách ({panel['name']})", "meta": f"Dải tính b = 1000 mm, dày t = {t_p:.0f} mm, bước l_1 = {l1:.0f} mm", "checks": panel_checks},
        {"title": f"Kiểm tra sườn đứng lớp 1 ({rib['name']})", "meta": f"Bước l_1 = {l1:.0f} mm, nhịp l_2 = {l2:.0f} mm", "checks": rib_checks},
        {"title": f"Kiểm tra sườn ngang lớp 2 ({waler_disp})", "meta": f"Bước l_2 = {l2:.0f} mm, nhịp ty ren l_3 = {l3:.0f} mm, W = {W_waler:,.0f} mm^3", "checks": waler_checks},
        {"title": f"Kiểm tra ty ren xuyên vách ({tie['name']})", "meta": f"Diện truyền tải F = {l2/1000:.2f} × {l3/1000:.2f} = {area_tie:.3f} m^2/ty", "checks": [tie_check]},
    ]

    n_ribs = 2 * (math.ceil(L_w / l1) + 1)
    n_waler_rows = 2 * (math.ceil(H_w / l2) + 1)
    boq = [
        {"item": f"Ván khuôn 2 mặt vách ({panel['name']})", "unit": "m^2", "qty": round(2.0 * L_w / 1000.0 * H_w / 1000.0, 2), "note": f"2 × {L_w/1000:.2f} × {H_w/1000:.2f} m"},
        {"item": f"Sườn đứng lớp 1 ({rib['name']})", "unit": "m", "qty": round(n_ribs * H_w / 1000.0 * int(rib.get("bars", 1)), 2), "note": f"{n_ribs} vị trí × {H_w/1000:.2f} m"},
        {"item": f"Sườn ngang lớp 2 ({waler_disp})", "unit": "m", "qty": round(n_waler_rows * L_w / 1000.0 * eff_waler_bars, 2), "note": f"{n_waler_rows} hàng × {eff_waler_bars} thanh"},
        {"item": f"Ty ren xuyên vách ({tie['name']})", "unit": "bộ", "qty": int((math.ceil(H_w / l2) + 1) * (math.ceil(L_w / l3) + 1)), "note": f"Lưới {l2/1000:.2f} × {l3/1000:.2f} m"},
    ]

    section_table = [
        {"name": panel["name"], "section": f"1000×{t_p:.0f}", "E": f"{panel['E']:,.0f}", "R": f"{panel['f']:.1f}", "W": f"{W_p:,.0f}", "J": f"{I_p:,.0f}"},
        {"name": rib["name"], "section": f"{rib['b']:.0f}×{rib['h']:.0f}×{rib['t']:.1f}", "E": f"{rib['E']:,.0f}", "R": f"{rib['f']:.1f}", "W": f"{rib['W']:,.0f}", "J": f"{rib['I']:,.0f}"},
        {"name": f"Sườn ngang ({waler_disp})", "section": f"{eff_waler_bars}×{waler['b']:.0f}×{waler['h']:.0f}×{waler['t']:.1f}", "E": f"{waler['E']:,.0f}", "R": f"{waler['f']:.1f}", "W": f"{W_waler:,.0f}", "J": f"{I_waler:,.0f}"},
    ]

    summary_inputs = [
        {"label": "Kích thước vách (t_w × H_w × L_w)", "value": f"{t_w:.0f} × {H_w:.0f} × {L_w:.0f} mm"},
        {"label": "Tốc độ đổ bê tông (V)", "value": f"{V:.2f} m/h (k_1 = {k1:.2f}, k_2 = {k2:.2f})"},
        {"label": "Sơ đồ tính toán", "value": f"{scheme_label} ({scheme_note})"},
        {"label": "Ván mặt vách", "value": f"{panel['name']} (t = {t_p:.0f} mm)"},
        {"label": "Sườn đứng lớp 1", "value": f"{rib['name']} — bước l_1 = {l1:.0f} mm"},
        {"label": "Sườn ngang lớp 2", "value": f"{n_waler_bars} thanh {waler['name']} — bước l_2 = {l2:.0f} mm"},
        {"label": "Ty ren xuyên vách", "value": f"{tie['name']} ([N_ty] = {tie['capacity_kn']:.2f} kN) — bước l_3 = {l3:.0f} mm"},
        {"label": "Giới hạn độ võng", "value": f"[f] = l / {def_ratio:.0f}"},
    ]

    geometry = {"system": "traditional", "t_w": t_w, "H_w": H_w, "L_w": L_w, "l1": l1, "l2": l2, "l3": l3, "t_panel": t_p, "h_rib": rib["h"], "h_waler": waler["h"], "n_waler_bars": n_waler_bars, "panel_name": panel["name"], "rib_name": rib["name"], "waler_name": waler["name"], "tie_name": tie["name"]}
    return _finalize_result("wall", "VÁN KHUÔN VÁCH", "plywood", "Ván khuôn gỗ phủ phim (2 lớp xà gồ)", summary_inputs, section_table, loads, groups, boq, geometry, scheme_label, f"[f] = l / {def_ratio:.0f}")


# ==============================================================================
# ALUMINUM FORMWORK (GETO 6061-T6 — THEO FORM THUYẾT MINH PBL9)
# ==============================================================================

def _steel_prop_buckling_check(label: str, load_kn: float, l_work_mm: float, prop: Dict[str, Any]) -> Dict[str, Any]:
    lam = prop["mu"] * l_work_mm / prop["i_rad"]
    phi = phi_tcvn5575(lam)
    cap_kn = phi * prop["A"] * prop["fy"] / 1000.0
    return _make_check(
        name=f"Ổn định cột chống ({label})",
        formula="P = φ·A·R_y  (với λ = μ·l_0 / i, tra φ theo TCVN 5575:2012)",
        substitution=(
            f"d_trong = {prop['d_in']:.1f} mm, A = {prop['A']:.2f} mm^2, i = {prop['i_rad']:.2f} mm; "
            f"λ = {prop['mu']:.2f}×{l_work_mm:.0f}/{prop['i_rad']:.2f} = {lam:.2f} → φ = {phi:.4f}; "
            f"P = {load_kn:.2f} kN ≤ [P] = {phi:.4f}×{prop['A']:.2f}×{prop['fy']:.0f}/10^3 = {cap_kn:.2f} kN"
        ),
        value=load_kn,
        limit=cap_kn,
        unit="kN",
        kind="stability",
        eq={"kind": "prop_buckling", "mu": prop["mu"], "l_work": l_work_mm, "i_rad": prop["i_rad"], "lam": lam, "phi": phi, "A": prop["A"], "fy": prop["fy"], "value": load_kn, "limit": cap_kn},
    )


def _alu_section_table() -> List[Dict[str, str]]:
    sp = ALUMINUM_SPEC
    return [
        {"name": sp["face"]["name"], "section": f"1×{sp['face']['t']:.0f}", "E": f"{sp['E']:,.0f}", "R": f"{sp['f']:.0f}", "W": f"{sp['face']['W']:.2f}", "J": f"{sp['face']['J']:.2f}"},
        {"name": sp["rib"]["name"], "section": f"{sp['rib']['h']:.1f}×{sp['rib']['b']:.0f}", "E": f"{sp['E']:,.0f}", "R": f"{sp['f']:.0f}", "W": f"{sp['rib']['W']:,.2f}", "J": f"{sp['rib']['J']:,.2f}"},
        {"name": sp["frame"]["name"], "section": f"{sp['frame']['h']:.1f}×{sp['frame']['b']:.0f}", "E": f"{sp['E']:,.0f}", "R": f"{sp['f']:.0f}", "W": f"{sp['frame']['W']:,.2f}", "J": f"{sp['frame']['J']:,.2f}"},
    ]


def _alu_tie_check(
    tie_type: str,
    load_kn: float,
    formula_load_str: str,
    subst_load_str: str,
    req: Dict[str, Any],
    context_label: str = "",
) -> Tuple[Dict[str, Any], str, str, str]:
    """Return (check_dict, display_name, boq_item_label, tie_type_normalized)."""
    t_norm = "thanh_la" if str(tie_type).lower().strip() == "thanh_la" else "ty_xuyen"
    if t_norm == "thanh_la":
        ft_obj = _require_key(FLAT_TIE_MAP, req.get("flat_tie_id", "la_18x2.5"), "thanh la thép")
        f_la = ft_obj["fy"] / ft_obj["gamma_m"]
        a_net = (ft_obj["b"] - ft_obj["d_hole"]) * ft_obj["t"]
        cap_kn = a_net * f_la / 1000.0
        chk = _make_check(
            name=f"Chịu kéo thanh la thép{context_label} ({ft_obj['name']})",
            formula=f"{formula_load_str} ≤ [N] = A_net·(f_y / γ_m)",
            substitution=(
                f"A_net = ({ft_obj['b']:.0f}−{ft_obj['d_hole']:.0f})×{ft_obj['t']:.1f} = {a_net:.1f} mm^2, "
                f"f = {f_la:.2f} MPa; {subst_load_str} = {load_kn:.2f} kN ≤ [N] = {cap_kn:.2f} kN"
            ),
            value=load_kn, limit=cap_kn, unit="kN", kind="stability",
            eq={"kind": "flat_tie", "fy": ft_obj["fy"], "gamma_m": ft_obj["gamma_m"], "f_la": f_la, "b": ft_obj["b"], "d_hole": ft_obj["d_hole"], "t": ft_obj["t"], "a_net": a_net, "value": load_kn, "limit": cap_kn},
        )
        return chk, ft_obj["name"], f"Thanh la thép & chốt nêm ({ft_obj['name']})", "thanh_la"

    tie = _require_key(TIE_ROD_MAP, req.get("tie_id", "ty_d12"), "ty xuyên")
    cap_kn = tie["ft"] * math.pi * (tie["diameter_mm"] ** 2) / 4.0 / 1000.0
    chk = _make_check(
        name=f"Lực kéo ty xuyên{context_label} ({tie['name']})",
        formula=f"{formula_load_str} ≤ [S] = f_t·π·d^2 / 4",
        substitution=f"{subst_load_str} = {load_kn:.2f} kN ≤ [S] = {cap_kn:.2f} kN",
        value=load_kn, limit=cap_kn, unit="kN", kind="stability",
        eq={"kind": "tie_circle", "ft": tie["ft"], "d": tie["diameter_mm"], "value": load_kn, "limit": cap_kn},
    )
    return chk, tie["name"], f"Ty xuyên & bát chuồn ({tie['name']})", "ty_xuyen"


def calculate_aluminum_slab(req: Dict[str, Any]) -> Dict[str, Any]:
    sp = ALUMINUM_SPEC
    h_s = _positive(req.get("h_s", 200), "h_s")
    H_tang = _positive(req.get("H_tang", 3500), "H_tang")
    span_b = _positive(req.get("span_b", 5000), "span_b")
    span_l = _positive(req.get("span_l", 6000), "span_l")
    panel_w = _positive(req.get("panel_w", 500), "panel_w")
    panel_l = _positive(req.get("panel_l", 1050), "panel_l")
    l_rib = _positive(req.get("l_rib", 210), "l_rib")
    l_prop_x = _positive(req.get("l_prop_x", 1200), "l_prop_x")
    l_prop_y = _positive(req.get("l_prop_y", 1200), "l_prop_y")
    def_lim = _positive(req.get("def_limit_mm", sp["def_limit_mm"]), "def_limit_mm")
    prop = _require_key(STEEL_PROP_MAP, req.get("prop_steel_id", "q235_d48x4"), "cột chống Q235")

    g1_tc = 25.0 * (h_s / 1000.0)
    g2_tc = 1.0 * (h_s / 1000.0)  # cốt thép sàn 100 daN/m^3
    g3_tc = sp["g_vk"]
    g4_tc, g5_tc, g6_tc = 2.50, 2.00, 4.00
    P_tc = g1_tc + g2_tc + g3_tc + g4_tc
    P_tt = 1.2 * g1_tc + 1.2 * g2_tc + 1.1 * g3_tc + 0.9 * (1.3 * g4_tc + 1.3 * g5_tc + 1.3 * g6_tc)

    loads = [
        {"name": "Trọng lượng bê tông tươi (γ_bt = 25 kN/m^3)", "symbol": "g_1", "q_tc": round(g1_tc, 3), "n": 1.2, "q_tt": round(1.2 * g1_tc, 3), "unit": "kN/m^2"},
        {"name": "Trọng lượng cốt thép sàn (1.0 kN/m^3)", "symbol": "g_2", "q_tc": round(g2_tc, 3), "n": 1.2, "q_tt": round(1.2 * g2_tc, 3), "unit": "kN/m^2"},
        {"name": "Trọng lượng bản thân ván khuôn nhôm", "symbol": "g_3", "q_tc": round(g3_tc, 3), "n": 1.1, "q_tt": round(1.1 * g3_tc, 3), "unit": "kN/m^2"},
        {"name": "Người & dụng cụ thi công", "symbol": "g_4", "q_tc": round(g4_tc, 3), "n": 1.3, "q_tt": round(1.3 * g4_tc, 3), "unit": "kN/m^2"},
        {"name": "Tải trọng do đầm rung", "symbol": "g_5", "q_tc": round(g5_tc, 3), "n": 1.3, "q_tt": round(1.3 * g5_tc, 3), "unit": "kN/m^2"},
        {"name": "Chấn động khi đổ bê tông bằng bơm", "symbol": "g_6", "q_tc": round(g6_tc, 3), "n": 1.3, "q_tt": round(1.3 * g6_tc, 3), "unit": "kN/m^2"},
        {"name": "Tổ hợp tải trọng (hệ số tổ hợp 0.9 cho hoạt tải)", "symbol": "P_tt", "q_tc": round(P_tc, 3), "n": "-", "q_tt": round(P_tt, 3), "unit": "kN/m^2", "is_total": True},
    ]

    p_tt_mpa = P_tt / 1000.0
    p_tc_mpa = P_tc / 1000.0
    rib_span = max(100.0, panel_w - 2.0 * sp["frame"]["b"])
    frame_w = panel_w / 2.0

    face_checks = _build_bending_checks("Tấm mặt nhôm", p_tt_mpa, p_tc_mpa, l_rib, sp["face"]["W"], sp["face"]["J"], sp["E"], sp["f"], "continuous", def_limit_mm=def_lim, custom_kM=1.0 / 9.0, custom_kM_str="1/9")
    rib_checks = _build_bending_checks("Sườn đứng nhôm", p_tt_mpa * l_rib, p_tc_mpa * l_rib, rib_span, sp["rib"]["W"], sp["rib"]["J"], sp["E"], sp["f"], "simple", def_limit_mm=def_lim)
    frame_checks = _build_bending_checks("Sườn khung nhôm", p_tt_mpa * frame_w, p_tc_mpa * frame_w, panel_l, sp["frame"]["W"], sp["frame"]["J"], sp["E"], sp["f"], "simple", def_limit_mm=def_lim)

    area_prop = (l_prop_x / 1000.0) * (l_prop_y / 1000.0)
    load_prop_kn = P_tt * area_prop
    l_work = max(500.0, H_tang - h_s - prop["head_h"])
    prop_check = _steel_prop_buckling_check(prop["name"], load_prop_kn, l_work, prop)

    groups = [
        {"title": f"Kiểm tra tấm mặt nhôm ({panel_l:.0f}×{panel_w:.0f}×4 mm)", "meta": f"Dải tính 1 mm, gối tựa sườn đứng bước l_s = {l_rib:.0f} mm, sơ đồ dầm liên tục (M = q_tt·l^2/9)", "checks": face_checks},
        {"title": f"Kiểm tra sườn đứng nhôm ({sp['rib']['name']})", "meta": f"Sơ đồ dầm đơn giản nhịp l = {rib_span:.0f} mm, bề rộng truyền tải {l_rib:.0f} mm", "checks": rib_checks},
        {"title": f"Kiểm tra sườn khung nhôm ({sp['frame']['name']})", "meta": f"Sơ đồ dầm đơn giản nhịp l = {panel_l:.0f} mm, bề rộng truyền tải {frame_w:.0f} mm", "checks": frame_checks},
        {"title": f"Kiểm tra cột chống sàn ({prop['name']})", "meta": f"Diện truyền tải F = {l_prop_x/1000:.2f}×{l_prop_y/1000:.2f} = {area_prop:.2f} m^2, chiều cao làm việc l_0 = {l_work:.0f} mm", "checks": [prop_check]},
    ]

    area_s = (span_b / 1000.0) * (span_l / 1000.0)
    n_panels = math.ceil(area_s / ((panel_w / 1000.0) * (panel_l / 1000.0)))
    n_props = (math.ceil(span_b / l_prop_x) + 1) * (math.ceil(span_l / l_prop_y) + 1)
    boq = [
        {"item": f"Tấm ván khuôn sàn nhôm GETO ({panel_l:.0f}×{panel_w:.0f} mm)", "unit": "tấm", "qty": int(n_panels), "note": f"Diện tích {area_s:.2f} m^2"},
        {"item": f"Diện tích ván khuôn sàn", "unit": "m^2", "qty": round(area_s, 2), "note": f"{span_b/1000:.2f} × {span_l/1000:.2f} m"},
        {"item": f"Cột chống thép đơn ({prop['name']})", "unit": "cây", "qty": int(n_props), "note": f"Lưới {l_prop_x/1000:.2f} × {l_prop_y/1000:.2f} m"},
    ]

    summary_inputs = [
        {"label": "Hệ ván khuôn", "value": sp["system_name"]},
        {"label": "Chiều dày sàn (h_s) / Chiều cao tầng", "value": f"h_s = {h_s:.0f} mm / H_tầng = {H_tang:.0f} mm"},
        {"label": "Kích thước ô sàn (B × L)", "value": f"{span_b:.0f} × {span_l:.0f} mm"},
        {"label": "Kích thước tấm nhôm sàn", "value": f"{panel_l:.0f} × {panel_w:.0f} × 4 mm (bước sườn l_s = {l_rib:.0f} mm)"},
        {"label": "Lưới cột chống sàn", "value": f"{l_prop_x:.0f} × {l_prop_y:.0f} mm ({prop['name']})"},
        {"label": "Giới hạn độ võng", "value": f"[f] = {def_lim:.1f} mm (ACI 347R-14 cấp C)"},
    ]

    geometry = {"system": "aluminum", "h_s": h_s, "span_b": span_b, "span_l": span_l, "l1": l_rib, "l2": l_prop_x, "l3": l_prop_y, "panel_w": panel_w, "panel_l": panel_l, "t_panel": 4.0, "h_j1": 63.5, "h_j2": 63.5, "panel_name": "Nhôm GETO 6061-T6 (4mm)", "j1_name": "Sườn đứng 63.5×6", "j2_name": "Khung nhôm 63.5×8", "prop_name": prop["name"]}
    return _finalize_result("slab", "VÁN KHUÔN SÀN NHÔM", "aluminum", "Ván khuôn nhôm GETO (6061-T6)", summary_inputs, _alu_section_table(), loads, groups, boq, geometry, "Liên tục 1/9 (mặt) & Đơn giản 1/8 (sườn/khung)", f"[f] = {def_lim:.1f} mm")


def calculate_aluminum_beam(req: Dict[str, Any]) -> Dict[str, Any]:
    sp = ALUMINUM_SPEC
    b_d = _positive(req.get("b_d", 300), "b_d")
    h_d = _positive(req.get("h_d", 800), "h_d")
    h_s = float(req.get("h_s", 200))
    if h_s < 0 or h_s >= h_d:
        raise ValueError("Chiều dày sàn h_s phải nhỏ hơn chiều cao dầm h_d.")
    H_tang = _positive(req.get("H_tang", 3500), "H_tang")
    length_d = _positive(req.get("length_d", 8000), "length_d")
    l_rib_bot = _positive(req.get("l_rib_bot", 225), "l_rib_bot")
    l_frame_bot = _positive(req.get("l_frame_bot", 900), "l_frame_bot")
    l_prop = _positive(req.get("l_prop", 1050), "l_prop")
    l_rib_side = _positive(req.get("l_rib_side", 300), "l_rib_side")
    l_frame_side = _positive(req.get("l_frame_side", 600), "l_frame_side")
    def_lim = _positive(req.get("def_limit_mm", sp["def_limit_mm"]), "def_limit_mm")
    prop = _require_key(STEEL_PROP_MAP, req.get("prop_steel_id", "q235_d48x4"), "cột chống Q235")
    tie_type_req = str(req.get("tie_type", "thanh_la"))
    h_side = h_d - h_s

    g1_tc = 25.0 * (h_d / 1000.0)
    g2_tc = 1.65 * (h_d / 1000.0)  # cốt thép dầm 165 daN/m^3
    g3_tc = sp["g_vk"]
    g4_tc, g5_tc, g6_tc = 2.50, 2.00, 4.00
    P_tc = g1_tc + g2_tc + g3_tc + g4_tc
    P_tt = 1.2 * g1_tc + 1.2 * g2_tc + 1.1 * g3_tc + 0.9 * (1.3 * g4_tc + 1.3 * g5_tc + 1.3 * g6_tc)

    p1_side_tc = 25.0 * (h_side / 1000.0)
    P_side_tt = 1.3 * p1_side_tc + 0.9 * (1.3 * g5_tc + 1.3 * g6_tc)

    loads = [
        {"name": "Trọng lượng BT tươi đáy dầm (25×h_d)", "symbol": "g_1", "q_tc": round(g1_tc, 3), "n": 1.2, "q_tt": round(1.2 * g1_tc, 3), "unit": "kN/m^2"},
        {"name": "Trọng lượng cốt thép dầm (1.65 kN/m^3)", "symbol": "g_2", "q_tc": round(g2_tc, 3), "n": 1.2, "q_tt": round(1.2 * g2_tc, 3), "unit": "kN/m^2"},
        {"name": "Trọng lượng ván khuôn nhôm", "symbol": "g_3", "q_tc": round(g3_tc, 3), "n": 1.1, "q_tt": round(1.1 * g3_tc, 3), "unit": "kN/m^2"},
        {"name": "Người & dụng cụ thi công", "symbol": "g_4", "q_tc": round(g4_tc, 3), "n": 1.3, "q_tt": round(1.3 * g4_tc, 3), "unit": "kN/m^2"},
        {"name": "Tải trọng đầm rung bê tông", "symbol": "g_5", "q_tc": round(g5_tc, 3), "n": 1.3, "q_tt": round(1.3 * g5_tc, 3), "unit": "kN/m^2"},
        {"name": "Chấn động khi đổ bằng bơm", "symbol": "g_6", "q_tc": round(g6_tc, 3), "n": 1.3, "q_tt": round(1.3 * g6_tc, 3), "unit": "kN/m^2"},
        {"name": "Tổ hợp tải đáy dầm (hệ số 0.9 cho hoạt tải)", "symbol": "P_đáy", "q_tc": round(P_tc, 3), "n": "-", "q_tt": round(P_tt, 3), "unit": "kN/m^2", "is_total": True},
        {"name": "Áp lực ngang thành dầm (25×h_thành)", "symbol": "p_1", "q_tc": round(p1_side_tc, 3), "n": 1.3, "q_tt": round(1.3 * p1_side_tc, 3), "unit": "kN/m^2"},
        {"name": "Tổ hợp tải thành dầm", "symbol": "P_thành", "q_tc": round(p1_side_tc, 3), "n": "-", "q_tt": round(P_side_tt, 3), "unit": "kN/m^2", "is_total": True},
    ]

    p_tt_mpa, p_tc_mpa = P_tt / 1000.0, P_tc / 1000.0
    rib_span_bot = max(100.0, b_d - 2.0 * sp["frame"]["b"])
    frame_w_bot = b_d / 2.0

    bot_face = _build_bending_checks("Tấm mặt đáy dầm", p_tt_mpa, p_tc_mpa, l_rib_bot, sp["face"]["W"], sp["face"]["J"], sp["E"], sp["f"], "continuous", def_limit_mm=def_lim, custom_kM=1.0 / 9.0, custom_kM_str="1/9")
    bot_rib = _build_bending_checks("Sườn đứng đáy dầm", p_tt_mpa * l_rib_bot, p_tc_mpa * l_rib_bot, rib_span_bot, sp["rib"]["W"], sp["rib"]["J"], sp["E"], sp["f"], "simple", def_limit_mm=def_lim)
    bot_frame = _build_bending_checks("Sườn khung đáy dầm", p_tt_mpa * frame_w_bot, p_tc_mpa * frame_w_bot, l_frame_bot, sp["frame"]["W"], sp["frame"]["J"], sp["E"], sp["f"], "simple", def_limit_mm=def_lim)

    area_prop = (l_prop / 1000.0) * (b_d / 1000.0)
    load_prop_kn = P_tt * area_prop
    l_work = max(500.0, H_tang - h_d - prop["head_h"])
    prop_check = _steel_prop_buckling_check(prop["name"], load_prop_kn, l_work, prop)

    ps_tt_mpa, ps_tc_mpa = P_side_tt / 1000.0, p1_side_tc / 1000.0
    side_face = _build_bending_checks("Tấm mặt thành dầm", ps_tt_mpa, ps_tc_mpa, l_rib_side, sp["face"]["W"], sp["face"]["J"], sp["E"], sp["f"], "continuous", def_limit_mm=def_lim, custom_kM=1.0 / 8.0, custom_kM_str="1/8")
    side_frame = _build_bending_checks("Sườn khung thành dầm", ps_tt_mpa * 150.0, ps_tc_mpa * 150.0, l_frame_side, sp["frame"]["W"], sp["frame"]["J"], sp["E"], sp["f"], "simple", def_limit_mm=def_lim)

    n_la_kn = ps_tt_mpa * 150.0 * l_frame_side / 1000.0
    la_check, tie_disp, tie_boq_label, tie_type_norm = _alu_tie_check(
        tie_type_req, n_la_kn, "N = q_tt·l", f"N = {ps_tt_mpa * 150:.2f}×{l_frame_side:.0f}/10^3", req, " thành dầm"
    )

    groups = [
        {"title": f"Kiểm tra tấm mặt đáy dầm (l_s = {l_rib_bot:.0f} mm)", "meta": f"Bề rộng b_d = {b_d:.0f} mm, sơ đồ liên tục (M = q_tt·l^2/9)", "checks": bot_face},
        {"title": f"Kiểm tra sườn đứng đáy dầm ({sp['rib']['name']})", "meta": f"Nhịp l = {rib_span_bot:.0f} mm, bề rộng truyền tải {l_rib_bot:.0f} mm", "checks": bot_rib},
        {"title": f"Kiểm tra sườn khung đáy dầm ({sp['frame']['name']})", "meta": f"Nhịp l = {l_frame_bot:.0f} mm, bề rộng truyền tải {frame_w_bot:.0f} mm", "checks": bot_frame},
        {"title": f"Kiểm tra cột chống đáy dầm ({prop['name']})", "meta": f"F = {l_prop/1000:.2f}×{b_d/1000:.2f} = {area_prop:.3f} m^2, l_0 = {l_work:.0f} mm", "checks": [prop_check]},
        {"title": f"Kiểm tra tấm mặt & khung thành dầm (h_thành = {h_side:.0f} mm)", "meta": f"Sườn đứng bước {l_rib_side:.0f} mm, khung ngang nhịp {l_frame_side:.0f} mm", "checks": side_face + side_frame},
        {"title": f"Kiểm tra liên kết thành dầm ({tie_disp})", "meta": f"Khoảng cách theo bước khung {l_frame_side:.0f} mm", "checks": [la_check]},
    ]

    boq = [
        {"item": "Ván khuôn đáy dầm nhôm GETO", "unit": "m^2", "qty": round(b_d / 1000.0 * length_d / 1000.0, 2), "note": f"{b_d/1000:.2f} × {length_d/1000:.2f} m"},
        {"item": "Ván khuôn 2 thành dầm nhôm GETO", "unit": "m^2", "qty": round(2.0 * h_side / 1000.0 * length_d / 1000.0, 2), "note": f"2 × {h_side/1000:.2f} × {length_d/1000:.2f} m"},
        {"item": f"Cột chống đáy dầm ({prop['name']})", "unit": "cây", "qty": int(math.ceil(length_d / l_prop) + 1), "note": f"Bước {l_prop/1000:.2f} m"},
        {"item": tie_boq_label, "unit": "bộ", "qty": int((math.ceil(length_d / l_frame_side) + 1) * 2), "note": "2 hàng liên kết"},
    ]

    summary_inputs = [
        {"label": "Hệ ván khuôn", "value": sp["system_name"]},
        {"label": "Tiết diện dầm (b_d × h_d) / L_d", "value": f"{b_d:.0f} × {h_d:.0f} mm / L_d = {length_d:.0f} mm"},
        {"label": "Chiều dày sàn h_s / h_thành", "value": f"h_s = {h_s:.0f} mm / h_thành = {h_side:.0f} mm"},
        {"label": "Bước sườn đáy / khung đáy / chống", "value": f"{l_rib_bot:.0f} / {l_frame_bot:.0f} / {l_prop:.0f} mm"},
        {"label": "Liên kết thành dầm", "value": f"{tie_disp} (bước {l_frame_side:.0f} mm)"},
        {"label": "Giới hạn độ võng", "value": f"[f] = {def_lim:.1f} mm (ACI 347R-14 cấp C)"},
    ]

    geometry = {"system": "aluminum", "tie_type": tie_type_norm, "b_d": b_d, "h_d": h_d, "h_s": h_s, "h_side": h_side, "length_d": length_d, "l1": l_rib_bot, "l2": l_prop, "l_s": l_rib_side, "n_joists": 2, "n_props": 1, "t_panel": 4.0, "h_joist": 63.5, "panel_name": "Nhôm GETO 6061-T6 (4mm)", "joist_name": "Khung nhôm 63.5×8", "prop_name": prop["name"]}
    return _finalize_result("beam", "VÁN KHUÔN DẦM NHÔM", "aluminum", "Ván khuôn nhôm GETO (6061-T6)", summary_inputs, _alu_section_table(), loads, groups, boq, geometry, "Liên tục 1/9 (mặt đáy) & Đơn giản 1/8", f"[f] = {def_lim:.1f} mm")


def _alu_panel_clamp_info(panel_h: float, l_clamp: float) -> Tuple[bool, int, List[int]]:
    """Check whether clamp spacing evenly divides 1 representative aluminum panel height."""
    ph_int = max(1, int(round(panel_h)))
    n_spans = max(1, int(round(panel_h / l_clamp))) if l_clamp > 0 else 1
    is_even = bool(l_clamp > 0 and panel_h >= l_clamp - 1e-3 and abs(panel_h - n_spans * l_clamp) < 1e-3)
    divisors = [ph_int // k for k in range(2, 20) if ph_int % k == 0 and 240 <= (ph_int // k) <= 900]
    divisors = sorted(set(divisors), reverse=True)
    if not divisors:
        divisors = sorted({int(round(panel_h / k)) for k in (3, 4, 5, 6) if 240 <= (panel_h / k) <= 900}, reverse=True)
    return is_even, n_spans, divisors


def calculate_aluminum_column(req: Dict[str, Any]) -> Dict[str, Any]:
    sp = ALUMINUM_SPEC
    b_c = _positive(req.get("b_c", 300), "b_c")
    h_c = _positive(req.get("h_c", 300), "h_c")
    H_c = _positive(req.get("H_c", 6200), "H_c")
    V = _positive(req.get("pour_speed", 1.5), "pour_speed")
    k1 = _positive(req.get("k1", 1.2), "k1")
    k2 = _positive(req.get("k2", 0.95), "k2")
    panel_h = _positive(req.get("panel_h", 2400), "panel_h")
    l_rib = _positive(req.get("l_rib", 230), "l_rib")
    l_clamp = _positive(req.get("l_clamp", 800), "l_clamp")
    l_tie = _positive(req.get("l_tie", 450), "l_tie")
    n_clamp_bars = int(_positive(req.get("n_clamp_bars", 2), "n_clamp_bars"))
    def_lim = _positive(req.get("def_limit_mm", sp["def_limit_mm"]), "def_limit_mm")
    is_even, n_panel_spans, sug_divs = _alu_panel_clamp_info(panel_h, l_clamp)

    clamp = _require_key(JOIST_MAP, req.get("clamp_id", "box_50x50x2.0"), "gông cột")
    tie_type_req = str(req.get("tie_type", "ty_xuyen"))

    p_hydro, p_speed, g1_tc = _lateral_concrete_pressure(H_c, V, k1, k2)
    g4_tc, g5_tc = 2.00, 4.00
    P_tc = g1_tc
    P_tt = 1.3 * g1_tc + 0.9 * (1.3 * g4_tc + 1.3 * g5_tc)

    loads = [
        {"name": f"Áp lực thủy tĩnh γ_bt·H (H = {H_c/1000:.2f} m)", "symbol": "p_h", "q_tc": round(p_hydro, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "note": "Tham khảo"},
        {"name": f"Áp lực theo tốc độ đổ V = {V:.2f} m/h (k_1 = {k1:.2f}, k_2 = {k2:.2f})", "symbol": "g_1", "q_tc": round(g1_tc, 3), "n": 1.3, "q_tt": round(1.3 * g1_tc, 3), "unit": "kN/m^2"},
        {"name": "Tải trọng do đầm rung", "symbol": "g_4", "q_tc": round(g4_tc, 3), "n": 1.3, "q_tt": round(1.3 * g4_tc, 3), "unit": "kN/m^2"},
        {"name": "Chấn động khi đổ bằng bơm", "symbol": "g_5", "q_tc": round(g5_tc, 3), "n": 1.3, "q_tt": round(1.3 * g5_tc, 3), "unit": "kN/m^2"},
        {"name": "Tổ hợp tải trọng ngang (hệ số 0.9 cho hoạt tải)", "symbol": "P_tt", "q_tc": round(P_tc, 3), "n": "-", "q_tt": round(P_tt, 3), "unit": "kN/m^2", "is_total": True},
    ]

    p_tt_mpa, p_tc_mpa = P_tt / 1000.0, P_tc / 1000.0
    max_side = max(b_c, h_c)
    rib_span = max(100.0, max_side - 2.0 * sp["frame"]["b"])

    face_checks = _build_bending_checks("Tấm mặt cột nhôm", p_tt_mpa, p_tc_mpa, l_rib, sp["face"]["W"], sp["face"]["J"], sp["E"], sp["f"], "continuous", def_limit_mm=def_lim, custom_kM=1.0 / 9.0, custom_kM_str="1/9")
    rib_checks = _build_bending_checks("Sườn đứng cột", p_tt_mpa * l_rib, p_tc_mpa * l_rib, rib_span, sp["rib"]["W"], sp["rib"]["J"], sp["E"], sp["f"], "simple", def_limit_mm=def_lim)
    frame_checks = _build_bending_checks("Sườn khung cột", p_tt_mpa * 150.0, p_tc_mpa * 150.0, l_clamp, sp["frame"]["W"], sp["frame"]["J"], sp["E"], sp["f"], "continuous", def_limit_mm=def_lim, custom_kM=1.0 / 9.0, custom_kM_str="1/9")

    W_clamp, I_clamp, eff_clamp_bars, clamp_disp = _effective_clamp_props(clamp, n_clamp_bars)
    q_tt_cl = p_tt_mpa * l_clamp
    q_tc_cl = p_tc_mpa * l_clamp
    clamp_checks = _build_bending_checks(f"Gông cột ({clamp_disp})", q_tt_cl, q_tc_cl, l_tie, W_clamp, I_clamp, clamp["E"], clamp["f"], "simple", deflection_ratio=400.0)

    s_ty_kn = q_tt_cl * (l_tie / 2.0) / 1000.0
    ty_check, tie_disp, tie_boq_label, tie_type_norm = _alu_tie_check(
        tie_type_req, s_ty_kn, "S = q_tt·(l_ty / 2)", f"S = {q_tt_cl:.2f}×{l_tie/2:.0f}/10^3", req, " gông cột"
    )

    frame_meta_note = (
        f" — tấm H_tấm = {panel_h:.0f} mm chia đều {n_panel_spans} nhịp (2 đầu tấm có gông khóa chuyển vị)"
        if is_even
        else f" — khuyến nghị chọn l_g là ước của H_tấm = {panel_h:.0f} mm ({', '.join(str(x) for x in sug_divs[:4])} mm) để 2 đầu tấm đều có gông"
    )
    groups = [
        {"title": f"Kiểm tra tấm mặt nhôm cột (t = 4 mm, l_s = {l_rib:.0f} mm)", "meta": "Sơ đồ dầm liên tục (M = q_tt·l^2/9)", "checks": face_checks},
        {"title": f"Kiểm tra sườn đứng ({sp['rib']['name']})", "meta": f"Dầm đơn giản nhịp {rib_span:.0f} mm", "checks": rib_checks},
        {"title": f"Kiểm tra sườn khung ({sp['frame']['name']})", "meta": f"Dầm liên tục nhịp l_g = {l_clamp:.0f} mm, bề rộng 150 mm{frame_meta_note}", "checks": frame_checks},
        {"title": f"Kiểm tra gông cột ({clamp_disp}) & {tie_disp}", "meta": f"Nhịp liên kết l_ty = {l_tie:.0f} mm, W = {W_clamp:,.0f} mm^3", "checks": clamp_checks + [ty_check]},
    ]

    sec_tbl = _alu_section_table() + [
        {"name": f"Gông cột ({clamp_disp})", "section": f"{eff_clamp_bars}×{clamp['b']:.0f}×{clamp['h']:.0f}×{clamp['t']:.1f}", "E": f"{clamp['E']:,.0f}", "R": f"{clamp['f']:.1f}", "W": f"{W_clamp:,.0f}", "J": f"{I_clamp:,.0f}"},
    ]

    perimeter_m = 2.0 * (b_c + h_c) / 1000.0
    n_levels = math.ceil(H_c / l_clamp) + 1
    boq = [
        {"item": "Ván khuôn cột nhôm GETO", "unit": "m^2", "qty": round(perimeter_m * H_c / 1000.0, 2), "note": f"Chu vi {perimeter_m:.2f} × H {H_c/1000:.2f} m"},
        {"item": f"Gông cột ({clamp_disp})", "unit": "m", "qty": round(n_levels * 4 * ((max_side + 250.0) / 1000.0) * eff_clamp_bars, 2), "note": f"{n_levels} tầng gông"},
        {"item": tie_boq_label, "unit": "bộ", "qty": int(n_levels * 2), "note": f"{n_levels} tầng × 2 liên kết"},
    ]

    panel_check_val = (
        f"H_tấm = {panel_h:.0f} mm ({n_panel_spans} × {l_clamp:.0f} mm — 2 đầu tấm có gông)"
        if is_even
        else f"H_tấm = {panel_h:.0f} mm (gợi ý l_g: {', '.join(str(x) for x in sug_divs[:4])} mm)"
    )
    summary_inputs = [
        {"label": "Hệ ván khuôn", "value": sp["system_name"]},
        {"label": "Tiết diện cột (b_c × h_c) / H_c", "value": f"{b_c:.0f} × {h_c:.0f} mm / H_c = {H_c:.0f} mm"},
        {"label": "Tấm nhôm kiểm tra (H_tấm)", "value": panel_check_val},
        {"label": "Tốc độ đổ V / k_1 / k_2", "value": f"V = {V:.2f} m/h, k_1 = {k1:.2f}, k_2 = {k2:.2f}"},
        {"label": "Bước sườn / gông / liên kết", "value": f"{l_rib:.0f} / {l_clamp:.0f} / {l_tie:.0f} mm"},
        {"label": "Gông cột & hệ liên kết", "value": f"{clamp_disp} & {tie_disp}"},
        {"label": "Giới hạn độ võng", "value": f"[f] = {def_lim:.1f} mm (tấm nhôm) / l/400 (gông thép)"},
    ]

    geometry = {"system": "aluminum", "tie_type": tie_type_norm, "b_c": b_c, "h_c": h_c, "H_c": H_c, "panel_h": panel_h, "l_s": l_rib, "l_g": l_clamp, "t_panel": 4.0, "h_rib": 63.5, "h_clamp": clamp["h"], "n_clamp_bars": eff_clamp_bars, "panel_name": "Nhôm GETO 6061-T6 (4mm)", "rib_name": "Sườn đứng 63.5×6", "clamp_name": clamp_disp, "tie_name": tie_disp}
    return _finalize_result("column", "VÁN KHUÔN CỘT NHÔM", "aluminum", "Ván khuôn nhôm GETO (6061-T6)", summary_inputs, sec_tbl, loads, groups, boq, geometry, "Liên tục 1/9 (mặt/khung) & Đơn giản 1/8", f"[f] = {def_lim:.1f} mm")


def calculate_aluminum_wall(req: Dict[str, Any]) -> Dict[str, Any]:
    sp = ALUMINUM_SPEC
    t_w = _positive(req.get("t_w", 400), "t_w")
    H_w = _positive(req.get("H_w", 3300), "H_w")
    L_w = _positive(req.get("L_w", 3000), "L_w")
    V = _positive(req.get("pour_speed", 1.5), "pour_speed")
    k1 = _positive(req.get("k1", 1.2), "k1")
    k2 = _positive(req.get("k2", 0.95), "k2")
    panel_w = _positive(req.get("panel_w", 600), "panel_w")
    panel_h = _positive(req.get("panel_h", 2400), "panel_h")
    l_rib = _positive(req.get("l_rib", 230), "l_rib")
    l_clamp = _positive(req.get("l_clamp", 600), "l_clamp")
    l_tie = _positive(req.get("l_tie", 600), "l_tie")
    n_clamp_bars = int(_positive(req.get("n_clamp_bars", 2), "n_clamp_bars"))
    def_lim = _positive(req.get("def_limit_mm", sp["def_limit_mm"]), "def_limit_mm")
    is_even, n_panel_spans, sug_divs = _alu_panel_clamp_info(panel_h, l_clamp)

    clamp = _require_key(JOIST_MAP, req.get("clamp_id", "box_50x50x2.0"), "gông vách")
    tie_type_req = str(req.get("tie_type", "ty_xuyen"))

    p_hydro, p_speed, g1_tc = _lateral_concrete_pressure(H_w, V, k1, k2)
    g4_tc, g5_tc = 2.00, 4.00
    P_tc = g1_tc
    P_tt = 1.3 * g1_tc + 0.9 * (1.3 * g4_tc + 1.3 * g5_tc)

    loads = [
        {"name": f"Áp lực thủy tĩnh γ_bt·H (H = {H_w/1000:.2f} m)", "symbol": "p_h", "q_tc": round(p_hydro, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "note": "Tham khảo"},
        {"name": f"Áp lực theo tốc độ đổ V = {V:.2f} m/h (k_1 = {k1:.2f}, k_2 = {k2:.2f})", "symbol": "g_1", "q_tc": round(g1_tc, 3), "n": 1.3, "q_tt": round(1.3 * g1_tc, 3), "unit": "kN/m^2"},
        {"name": "Tải trọng do đầm rung", "symbol": "g_4", "q_tc": round(g4_tc, 3), "n": 1.3, "q_tt": round(1.3 * g4_tc, 3), "unit": "kN/m^2"},
        {"name": "Chấn động khi đổ bằng bơm", "symbol": "g_5", "q_tc": round(g5_tc, 3), "n": 1.3, "q_tt": round(1.3 * g5_tc, 3), "unit": "kN/m^2"},
        {"name": "Tổ hợp tải trọng ngang (hệ số 0.9 cho hoạt tải)", "symbol": "P_tt", "q_tc": round(P_tc, 3), "n": "-", "q_tt": round(P_tt, 3), "unit": "kN/m^2", "is_total": True},
    ]

    p_tt_mpa, p_tc_mpa = P_tt / 1000.0, P_tc / 1000.0
    rib_span = max(100.0, panel_w - 2.0 * sp["frame"]["b"])
    frame_w = panel_w / 2.0

    face_checks = _build_bending_checks("Tấm mặt vách nhôm", p_tt_mpa, p_tc_mpa, l_rib, sp["face"]["W"], sp["face"]["J"], sp["E"], sp["f"], "continuous", def_limit_mm=def_lim, custom_kM=1.0 / 9.0, custom_kM_str="1/9")
    rib_checks = _build_bending_checks("Sườn đứng vách", p_tt_mpa * l_rib, p_tc_mpa * l_rib, rib_span, sp["rib"]["W"], sp["rib"]["J"], sp["E"], sp["f"], "simple", def_limit_mm=def_lim)
    frame_checks = _build_bending_checks("Sườn khung vách", p_tt_mpa * frame_w, p_tc_mpa * frame_w, l_clamp, sp["frame"]["W"], sp["frame"]["J"], sp["E"], sp["f"], "continuous", def_limit_mm=def_lim, custom_kM=1.0 / 9.0, custom_kM_str="1/9")

    W_clamp, I_clamp, eff_clamp_bars, clamp_disp = _effective_clamp_props(clamp, n_clamp_bars)
    q_tt_cl = p_tt_mpa * l_clamp
    q_tc_cl = p_tc_mpa * l_clamp
    clamp_checks = _build_bending_checks(f"Gông ngang ({clamp_disp})", q_tt_cl, q_tc_cl, l_tie, W_clamp, I_clamp, clamp["E"], clamp["f"], "continuous", deflection_ratio=400.0)

    s_ty_kn = q_tt_cl * l_tie / 1000.0
    ty_check, tie_disp, tie_boq_label, tie_type_norm = _alu_tie_check(
        tie_type_req, s_ty_kn, "S = P_tt·(l_g × l_ty)", f"S = {P_tt:.2f}×({l_clamp/1000:.2f}×{l_tie/1000:.2f})", req, " vách"
    )

    frame_meta_note = (
        f" — tấm H_tấm = {panel_h:.0f} mm chia đều {n_panel_spans} nhịp (2 đầu tấm có gông khóa chuyển vị)"
        if is_even
        else f" — khuyến nghị chọn l_g là ước của H_tấm = {panel_h:.0f} mm ({', '.join(str(x) for x in sug_divs[:4])} mm) để 2 đầu tấm đều có gông"
    )
    groups = [
        {"title": f"Kiểm tra tấm mặt nhôm vách ({panel_w:.0f} mm, l_s = {l_rib:.0f} mm)", "meta": "Sơ đồ dầm liên tục (M = q_tt·l^2/9)", "checks": face_checks},
        {"title": f"Kiểm tra sườn đứng ({sp['rib']['name']})", "meta": f"Dầm đơn giản nhịp {rib_span:.0f} mm", "checks": rib_checks},
        {"title": f"Kiểm tra sườn khung ({sp['frame']['name']})", "meta": f"Dầm liên tục nhịp l_g = {l_clamp:.0f} mm, bề rộng {frame_w:.0f} mm{frame_meta_note}", "checks": frame_checks},
        {"title": f"Kiểm tra gông ngang ({clamp_disp}) & {tie_disp}", "meta": f"Nhịp liên kết l_ty = {l_tie:.0f} mm, W = {W_clamp:,.0f} mm^3", "checks": clamp_checks + [ty_check]},
    ]

    sec_tbl = _alu_section_table() + [
        {"name": f"Gông ngang ({clamp_disp})", "section": f"{eff_clamp_bars}×{clamp['b']:.0f}×{clamp['h']:.0f}×{clamp['t']:.1f}", "E": f"{clamp['E']:,.0f}", "R": f"{clamp['f']:.1f}", "W": f"{W_clamp:,.0f}", "J": f"{I_clamp:,.0f}"},
    ]

    n_rows = 2 * (math.ceil(H_w / l_clamp) + 1)
    n_ties = (math.ceil(H_w / l_clamp) + 1) * (math.ceil(L_w / l_tie) + 1)
    boq = [
        {"item": "Ván khuôn 2 mặt vách nhôm GETO", "unit": "m^2", "qty": round(2.0 * L_w / 1000.0 * H_w / 1000.0, 2), "note": f"2 × {L_w/1000:.2f} × {H_w/1000:.2f} m"},
        {"item": f"Gông thép ngang ({clamp_disp})", "unit": "m", "qty": round(n_rows * L_w / 1000.0 * eff_clamp_bars, 2), "note": f"{n_rows} hàng × {eff_clamp_bars} thanh"},
        {"item": tie_boq_label, "unit": "bộ", "qty": int(n_ties), "note": f"Lưới {l_clamp/1000:.2f} × {l_tie/1000:.2f} m"},
    ]

    panel_check_val = (
        f"H_tấm = {panel_h:.0f} mm ({n_panel_spans} × {l_clamp:.0f} mm — 2 đầu tấm có gông)"
        if is_even
        else f"H_tấm = {panel_h:.0f} mm (gợi ý l_g: {', '.join(str(x) for x in sug_divs[:4])} mm)"
    )
    summary_inputs = [
        {"label": "Hệ ván khuôn", "value": sp["system_name"]},
        {"label": "Kích thước vách (t_w × H_w × L_w)", "value": f"{t_w:.0f} × {H_w:.0f} × {L_w:.0f} mm"},
        {"label": "Tấm nhôm kiểm tra (H_tấm)", "value": panel_check_val},
        {"label": "Tốc độ đổ V / k_1 / k_2", "value": f"V = {V:.2f} m/h, k_1 = {k1:.2f}, k_2 = {k2:.2f}"},
        {"label": "Bề rộng tấm / bước sườn / gông / liên kết", "value": f"{panel_w:.0f} / {l_rib:.0f} / {l_clamp:.0f} / {l_tie:.0f} mm"},
        {"label": "Gông ngang & hệ liên kết", "value": f"{clamp_disp} & {tie_disp}"},
        {"label": "Giới hạn độ võng", "value": f"[f] = {def_lim:.1f} mm (tấm nhôm) / l/400 (gông thép)"},
    ]

    geometry = {"system": "aluminum", "tie_type": tie_type_norm, "t_w": t_w, "H_w": H_w, "L_w": L_w, "panel_h": panel_h, "l1": l_rib, "l2": l_clamp, "l3": l_tie, "t_panel": 4.0, "h_rib": 63.5, "h_waler": clamp["h"], "n_waler_bars": eff_clamp_bars, "panel_name": "Nhôm GETO 6061-T6 (4mm)", "rib_name": "Sườn đứng 63.5×6", "waler_name": clamp_disp, "tie_name": tie_disp}
    return _finalize_result("wall", "VÁN KHUÔN VÁCH NHÔM", "aluminum", "Ván khuôn nhôm GETO (6061-T6)", summary_inputs, sec_tbl, loads, groups, boq, geometry, "Liên tục 1/9 (mặt/khung) & Liên tục 1/10 (gông)", f"[f] = {def_lim:.1f} mm")


# ==============================================================================
# STEEL PANEL FORMWORK (THÉP ĐỊNH HÌNH — 1 LỚP XÀ GỒ / GÔNG)
# ==============================================================================

def calculate_steel_slab(req: Dict[str, Any]) -> Dict[str, Any]:
    h_s = _positive(req.get("h_s", 120), "h_s")
    span_b = _positive(req.get("span_b", 5000), "span_b")
    span_l = _positive(req.get("span_l", 6000), "span_l")
    g_vk = _positive(req.get("g_vk", 0.35), "g_vk")
    l1 = _positive(req.get("l1", 1000), "l1")
    l2 = _positive(req.get("l2", 1200), "l2")
    scheme = req.get("scheme", "continuous")
    def_ratio = _positive(req.get("deflection_ratio", 400), "deflection_ratio")

    panel = _require_key(STEEL_PANEL_MAP, req.get("panel_id", "steel_300x55x2.0"), "tấm thép định hình")
    joist = _require_key(JOIST_MAP, req.get("joist_id", "box_50x100x2.0"), "xà gồ đỡ (1 lớp)")
    prop = _require_key(PROP_MAP, req.get("prop_id", "giao_nem_d49"), "cột chống")
    _, _, _, scheme_label, scheme_note, _, _, _ = _get_scheme_coeffs(scheme)

    g_bt_tc = 25.0 * (h_s / 1000.0)
    g_bt_tt = g_bt_tc * 1.2
    g_vk_tc, g_vk_tt = g_vk, g_vk * 1.1
    p1_tc, p1_tt = 2.5, 2.5 * 1.3
    p2_tc, p2_tt = 1.5, 1.5 * 1.3
    pd_tc, pd_tt = 2.0, 2.0 * 1.3

    q_tc_1 = g_bt_tc + g_vk_tc + p1_tc + pd_tc
    q_tt_1 = g_bt_tt + g_vk_tt + p1_tt + pd_tt
    q_tc_2 = g_bt_tc + g_vk_tc + p2_tc + pd_tc
    q_tt_2 = g_bt_tt + g_vk_tt + p2_tt + pd_tt
    q_tc_def = g_bt_tc + g_vk_tc

    loads = [
        {"name": "Trọng lượng BTCT tươi (γ_bt = 25 kN/m^3)", "symbol": "g_1", "q_tc": round(g_bt_tc, 3), "n": 1.2, "q_tt": round(g_bt_tt, 3), "unit": "kN/m^2"},
        {"name": "Trọng lượng tấm thép định hình & xà gồ", "symbol": "g_2", "q_tc": round(g_vk_tc, 3), "n": 1.1, "q_tt": round(g_vk_tt, 3), "unit": "kN/m^2"},
        {"name": "Người & dụng cụ thi công (tấm thép)", "symbol": "g_3", "q_tc": round(p1_tc, 3), "n": 1.3, "q_tt": round(p1_tt, 3), "unit": "kN/m^2"},
        {"name": "Người & dụng cụ thi công (xà gồ, chống)", "symbol": "g_4", "q_tc": round(p2_tc, 3), "n": 1.3, "q_tt": round(p2_tt, 3), "unit": "kN/m^2"},
        {"name": "Tải trọng đầm rung bê tông", "symbol": "g_5", "q_tc": round(pd_tc, 3), "n": 1.3, "q_tt": round(pd_tt, 3), "unit": "kN/m^2"},
        {"name": "Tổng tải tính tấm thép định hình", "symbol": "P_tt1", "q_tc": round(q_tc_1, 3), "n": "-", "q_tt": round(q_tt_1, 3), "unit": "kN/m^2", "is_total": True},
        {"name": "Tổng tải tính xà gồ & cột chống", "symbol": "P_tt2", "q_tc": round(q_tc_2, 3), "n": "-", "q_tt": round(q_tt_2, 3), "unit": "kN/m^2", "is_total": True},
        {"name": "Tải tiêu chuẩn kiểm tra độ võng", "symbol": "P_tc", "q_tc": round(q_tc_def, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2", "is_total": True},
    ]

    panel_checks = _build_bending_checks("Tấm thép định hình", q_tt_1, q_tc_def, l1, panel["W_1m"], panel["J_1m"], panel["E"], panel["f"], scheme, deflection_ratio=def_ratio)
    q_tt_j = q_tt_2 * (l1 / 1000.0)
    q_tc_j = q_tc_def * (l1 / 1000.0)
    joist_checks = _build_bending_checks("Xà gồ đỡ (1 lớp)", q_tt_j, q_tc_j, l2, joist["W"], joist["I"], joist["E"], joist["f"], scheme, deflection_ratio=def_ratio)

    area_p = (l1 / 1000.0) * (l2 / 1000.0)
    n_prop = q_tt_2 * area_p
    prop_check = _make_check(
        name="Sức chịu tải cột chống",
        formula="N = q_tt2 × (l_1 × l_2) ≤ [N]",
        substitution=f"N = {q_tt_2:.3f} × ({l1/1000:.2f} × {l2/1000:.2f}) = {n_prop:.2f} kN ≤ [N] = {prop['capacity_kn']:.1f} kN",
        value=n_prop, limit=prop["capacity_kn"], unit="kN", kind="stability",
        eq={"kind": "prop_simple", "q": q_tt_2, "a": l1 / 1000.0, "b": l2 / 1000.0, "n_div": 1, "value": n_prop, "limit": prop["capacity_kn"]},
    )

    groups = [
        {"title": f"Kiểm tra tấm thép định hình ({panel['name']})", "meta": f"Dải rộng 1 m, có gân tăng cứng (W = {panel['W_1m']:,.0f} mm^3, J = {panel['J_1m']:,.0f} mm^4), nhịp l_1 = {l1:.0f} mm", "checks": panel_checks},
        {"title": f"Kiểm tra xà gồ đỡ 1 lớp ({joist['name']})", "meta": f"Đỡ trực tiếp tấm thép, bước l_1 = {l1:.0f} mm, nhịp l_2 = {l2:.0f} mm, q_tt = {q_tt_j:.3f} kN/m", "checks": joist_checks},
        {"title": f"Kiểm tra hệ cột chống ({prop['name']})", "meta": f"Diện truyền tải F = {l1/1000:.2f} × {l2/1000:.2f} = {area_p:.3f} m^2/chân", "checks": [prop_check]},
    ]

    area_s = (span_b / 1000.0) * (span_l / 1000.0)
    bj = int(joist.get("bars", 1))
    n_rows = math.ceil(span_b / l1) + 1
    boq = [
        {"item": f"Tấm ván khuôn thép ({panel['name']})", "unit": "m^2", "qty": round(area_s, 2), "note": f"{span_b/1000:.2f} × {span_l/1000:.2f} m"},
        {"item": f"Xà gồ đỡ 1 lớp ({joist['name']})", "unit": "m", "qty": round(n_rows * span_l / 1000.0 * bj, 2), "note": f"{n_rows} vị trí × {bj} thanh"},
        {"item": f"Chân cột chống ({prop['name']})", "unit": "cái", "qty": int((math.ceil(span_b / l1) + 1) * (math.ceil(span_l / l2) + 1)), "note": f"Lưới {l1/1000:.2f} × {l2/1000:.2f} m"},
    ]

    section_table = [
        {"name": panel["name"], "section": f"1000×{panel['t']:.0f} (gân)", "E": f"{panel['E']:,.0f}", "R": f"{panel['f']:.1f}", "W": f"{panel['W_1m']:,.0f}", "J": f"{panel['J_1m']:,.0f}"},
        {"name": joist["name"], "section": (f"{bj}×" if bj > 1 else "") + f"{joist['b']:.0f}×{joist['h']:.0f}×{joist['t']:.1f}", "E": f"{joist['E']:,.0f}", "R": f"{joist['f']:.1f}", "W": f"{joist['W']:,.0f}", "J": f"{joist['I']:,.0f}"},
    ]

    summary_inputs = [
        {"label": "Hệ ván khuôn", "value": "Ván khuôn thép định hình (1 lớp xà gồ)"},
        {"label": "Chiều dày sàn (h_s) / Kích thước", "value": f"h_s = {h_s:.0f} mm / {span_b:.0f} × {span_l:.0f} mm"},
        {"label": "Sơ đồ tính toán", "value": f"{scheme_label} ({scheme_note})"},
        {"label": "Tấm thép định hình", "value": f"{panel['name']} — nhịp l_1 = {l1:.0f} mm"},
        {"label": "Xà gồ đỡ (1 lớp duy nhất)", "value": f"{joist['name']} — nhịp l_2 = {l2:.0f} mm"},
        {"label": "Hệ cột chống", "value": f"{prop['name']} ([N] = {prop['capacity_kn']:.0f} kN)"},
    ]

    geometry = {"system": "steel", "h_s": h_s, "span_b": span_b, "span_l": span_l, "l1": l1, "l2": l2, "l3": l2, "t_panel": panel["t"], "h_j1": 0, "h_j2": joist["h"], "panel_name": panel["name"], "j1_name": "Không dùng lớp phụ", "j2_name": joist["name"], "prop_name": prop["name"]}
    return _finalize_result("slab", "VÁN KHUÔN THÉP SÀN", "steel", "Ván khuôn thép định hình (1 lớp xà gồ)", summary_inputs, section_table, loads, groups, boq, geometry, scheme_label, f"[f] = l / {def_ratio:.0f}")


def calculate_steel_beam(req: Dict[str, Any]) -> Dict[str, Any]:
    b_d = _positive(req.get("b_d", 300), "b_d")
    h_d = _positive(req.get("h_d", 600), "h_d")
    h_s = float(req.get("h_s", 120))
    if h_s < 0 or h_s >= h_d:
        raise ValueError("Chiều dày sàn h_s phải nhỏ hơn chiều cao dầm h_d.")
    length_d = _positive(req.get("length_d", 6000), "length_d")
    g_vk = _positive(req.get("g_vk", 0.35), "g_vk")
    l1 = _positive(req.get("l1", 900), "l1")
    l2 = _positive(req.get("l2", 1000), "l2")
    l_s = _positive(req.get("l_s", 600), "l_s")
    n_joists = int(_positive(req.get("n_joists", 2), "n_joists"))
    n_props = int(_positive(req.get("n_props", 1), "n_props"))
    scheme = req.get("scheme", "continuous")
    def_ratio = _positive(req.get("deflection_ratio", 400), "deflection_ratio")

    panel = _require_key(STEEL_PANEL_MAP, req.get("panel_id", "steel_300x55x2.0"), "tấm thép định hình")
    joist = _require_key(JOIST_MAP, req.get("joist_id", "box_50x100x2.0"), "xà gồ đáy dầm")
    prop = _require_key(PROP_MAP, req.get("prop_id", "giao_nem_d49"), "cột chống")
    _, _, _, scheme_label, scheme_note, _, _, _ = _get_scheme_coeffs(scheme)
    h_side = h_d - h_s

    g_bt_tc = 25.0 * (h_d / 1000.0)
    g_bt_tt = g_bt_tc * 1.2
    g_vk_tc, g_vk_tt = g_vk, g_vk * 1.1
    p1_tc, p1_tt = 2.5, 2.5 * 1.3
    p2_tc, p2_tt = 1.5, 1.5 * 1.3
    pd_tc, pd_tt = 2.0, 2.0 * 1.3
    q_tt_1 = g_bt_tt + g_vk_tt + p1_tt + pd_tt
    q_tt_2 = g_bt_tt + g_vk_tt + p2_tt + pd_tt
    q_tc_def = g_bt_tc + g_vk_tc
    p_ngang_tc = 25.0 * (h_side / 1000.0)
    p_side_tt = 1.3 * p_ngang_tc + pd_tt

    loads = [
        {"name": "Trọng lượng BTCT tươi đáy dầm (25×h_d)", "symbol": "g_1", "q_tc": round(g_bt_tc, 3), "n": 1.2, "q_tt": round(g_bt_tt, 3), "unit": "kN/m^2"},
        {"name": "Trọng lượng tấm thép định hình & xà gồ", "symbol": "g_2", "q_tc": round(g_vk_tc, 3), "n": 1.1, "q_tt": round(g_vk_tt, 3), "unit": "kN/m^2"},
        {"name": "Người & dụng cụ (tấm đáy)", "symbol": "g_3", "q_tc": round(p1_tc, 3), "n": 1.3, "q_tt": round(p1_tt, 3), "unit": "kN/m^2"},
        {"name": "Người & dụng cụ (xà gồ, chống)", "symbol": "g_4", "q_tc": round(p2_tc, 3), "n": 1.3, "q_tt": round(p2_tt, 3), "unit": "kN/m^2"},
        {"name": "Tải trọng đầm rung bê tông", "symbol": "g_5", "q_tc": round(pd_tc, 3), "n": 1.3, "q_tt": round(pd_tt, 3), "unit": "kN/m^2"},
        {"name": "Tổng tải tính tấm đáy dầm", "symbol": "P_tt1", "q_tc": round(g_bt_tc + g_vk_tc + p1_tc + pd_tc, 3), "n": "-", "q_tt": round(q_tt_1, 3), "unit": "kN/m^2", "is_total": True},
        {"name": "Tổng tải tính xà gồ & chống", "symbol": "P_tt2", "q_tc": round(g_bt_tc + g_vk_tc + p2_tc + pd_tc, 3), "n": "-", "q_tt": round(q_tt_2, 3), "unit": "kN/m^2", "is_total": True},
        {"name": "Áp lực ngang lên thành dầm", "symbol": "P_thành", "q_tc": round(p_ngang_tc, 3), "n": 1.3, "q_tt": round(p_side_tt, 3), "unit": "kN/m^2", "is_total": True},
    ]

    W_bot = panel["W_1m"] * (b_d / 1000.0)
    J_bot = panel["J_1m"] * (b_d / 1000.0)
    bot_checks = _build_bending_checks("Tấm thép đáy dầm", q_tt_1 * b_d / 1000.0, q_tc_def * b_d / 1000.0, l1, W_bot, J_bot, panel["E"], panel["f"], scheme, deflection_ratio=def_ratio)
    q_tt_j = q_tt_2 * (b_d / 1000.0) / n_joists
    q_tc_j = q_tc_def * (b_d / 1000.0) / n_joists
    joist_checks = _build_bending_checks("Xà gồ đáy dầm", q_tt_j, q_tc_j, l2, joist["W"], joist["I"], joist["E"], joist["f"], scheme, deflection_ratio=def_ratio)

    n_prop_val = q_tt_2 * (b_d / 1000.0) * (l2 / 1000.0) / n_props
    prop_check = _make_check(name="Sức chịu tải cột chống đáy dầm", formula="N = (q_tt2 × b_d × l_2) / n_chống ≤ [N]", substitution=f"N = ({q_tt_2:.3f} × {b_d/1000:.2f} × {l2/1000:.2f}) / {n_props} = {n_prop_val:.2f} kN ≤ [N] = {prop['capacity_kn']:.1f} kN", value=n_prop_val, limit=prop["capacity_kn"], unit="kN", kind="stability")
    side_checks = _build_bending_checks("Tấm thép thành dầm", p_side_tt, p_ngang_tc, l_s, panel["W_1m"], panel["J_1m"], panel["E"], panel["f"], scheme, deflection_ratio=def_ratio)

    groups = [
        {"title": f"Kiểm tra tấm thép đáy dầm ({panel['name']})", "meta": f"Bề rộng b_d = {b_d:.0f} mm, nhịp l_1 = {l1:.0f} mm", "checks": bot_checks},
        {"title": f"Kiểm tra xà gồ dọc đáy dầm ({n_joists} cụm {joist['name']})", "meta": f"Nhịp l_2 = {l2:.0f} mm, q_tt = {q_tt_j:.3f} kN/m", "checks": joist_checks},
        {"title": f"Kiểm tra cột chống đáy dầm ({prop['name']})", "meta": f"{n_props} chân/hàng, bước l_2 = {l2:.0f} mm", "checks": [prop_check]},
        {"title": f"Kiểm tra tấm thép thành dầm (h_thành = {h_side:.0f} mm)", "meta": f"Bước thanh chống/gông thành l_s = {l_s:.0f} mm", "checks": side_checks},
    ]

    bj = int(joist.get("bars", 1))
    boq = [
        {"item": f"Tấm thép đáy dầm ({panel['name']})", "unit": "m^2", "qty": round(b_d / 1000.0 * length_d / 1000.0, 2), "note": f"{b_d/1000:.2f} × {length_d/1000:.2f} m"},
        {"item": f"Tấm thép 2 thành dầm ({panel['name']})", "unit": "m^2", "qty": round(2.0 * h_side / 1000.0 * length_d / 1000.0, 2), "note": f"2 × {h_side/1000:.2f} × {length_d/1000:.2f} m"},
        {"item": f"Xà gồ dọc đáy dầm ({joist['name']})", "unit": "m", "qty": round(n_joists * bj * length_d / 1000.0, 2), "note": f"{n_joists * bj} thanh × {length_d/1000:.2f} m"},
        {"item": f"Cột chống đáy dầm ({prop['name']})", "unit": "cái", "qty": int((math.ceil(length_d / l2) + 1) * n_props), "note": f"Bước {l2/1000:.2f} m"},
    ]

    section_table = [
        {"name": panel["name"], "section": f"1000×{panel['t']:.0f} (gân)", "E": f"{panel['E']:,.0f}", "R": f"{panel['f']:.1f}", "W": f"{panel['W_1m']:,.0f}", "J": f"{panel['J_1m']:,.0f}"},
        {"name": joist["name"], "section": (f"{bj}×" if bj > 1 else "") + f"{joist['b']:.0f}×{joist['h']:.0f}×{joist['t']:.1f}", "E": f"{joist['E']:,.0f}", "R": f"{joist['f']:.1f}", "W": f"{joist['W']:,.0f}", "J": f"{joist['I']:,.0f}"},
    ]

    summary_inputs = [
        {"label": "Hệ ván khuôn", "value": "Ván khuôn thép định hình (1 lớp xà gồ)"},
        {"label": "Tiết diện dầm (b_d × h_d) / L_d", "value": f"{b_d:.0f} × {h_d:.0f} mm / L_d = {length_d:.0f} mm"},
        {"label": "Sơ đồ tính toán", "value": f"{scheme_label} ({scheme_note})"},
        {"label": "Tấm thép định hình", "value": f"{panel['name']} (l_1 = {l1:.0f} mm, l_s = {l_s:.0f} mm)"},
        {"label": "Xà gồ đỡ & cột chống", "value": f"{n_joists} cụm {joist['name']} / {prop['name']}"},
    ]

    geometry = {"system": "steel", "b_d": b_d, "h_d": h_d, "h_s": h_s, "h_side": h_side, "length_d": length_d, "l1": l1, "l2": l2, "l_s": l_s, "n_joists": n_joists, "n_props": n_props, "t_panel": panel["t"], "h_joist": joist["h"], "panel_name": panel["name"], "joist_name": joist["name"], "prop_name": prop["name"]}
    return _finalize_result("beam", "VÁN KHUÔN THÉP DẦM", "steel", "Ván khuôn thép định hình (1 lớp xà gồ)", summary_inputs, section_table, loads, groups, boq, geometry, scheme_label, f"[f] = l / {def_ratio:.0f}")


def calculate_steel_column(req: Dict[str, Any]) -> Dict[str, Any]:
    b_c = _positive(req.get("b_c", 400), "b_c")
    h_c = _positive(req.get("h_c", 600), "h_c")
    H_c = _positive(req.get("H_c", 3600), "H_c")
    V = _positive(req.get("pour_speed", 1.5), "pour_speed")
    k1 = _positive(req.get("k1", 1.0), "k1")
    k2 = _positive(req.get("k2", 1.0), "k2")
    l_g = _positive(req.get("l_g", 600), "l_g")
    n_clamp_bars = int(_positive(req.get("n_clamp_bars", 1), "n_clamp_bars"))
    scheme = req.get("scheme", "continuous")
    def_ratio = _positive(req.get("deflection_ratio", 400), "deflection_ratio")

    panel = _require_key(STEEL_PANEL_MAP, req.get("panel_id", "steel_300x55x2.0"), "tấm thép định hình")
    clamp = _require_key(JOIST_MAP, req.get("clamp_id", "box2_50x50x2.0"), "gông cột")
    tie = _require_key(TIE_ROD_MAP, req.get("tie_id", "ty_d14"), "ty ren")
    _, _, _, scheme_label, scheme_note, _, _, _ = _get_scheme_coeffs(scheme)

    p_hydro, p_speed, p_bt_tc = _lateral_concrete_pressure(H_c, V, k1, k2)
    p_tt_tot = 1.3 * p_bt_tc + 1.3 * 4.0

    loads = [
        {"name": f"Áp lực thủy tĩnh γ_bt·H (H = {H_c/1000:.2f} m)", "symbol": "p_h", "q_tc": round(p_hydro, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2"},
        {"name": "Áp lực ngang BTCT tươi (min)", "symbol": "g_1", "q_tc": round(p_bt_tc, 3), "n": 1.3, "q_tt": round(1.3 * p_bt_tc, 3), "unit": "kN/m^2"},
        {"name": "Chấn động khi đổ bê tông", "symbol": "g_2", "q_tc": 4.0, "n": 1.3, "q_tt": 5.2, "unit": "kN/m^2"},
        {"name": "Tổng áp lực ngang tính toán", "symbol": "P_tt", "q_tc": round(p_bt_tc + 4.0, 3), "n": "-", "q_tt": round(p_tt_tot, 3), "unit": "kN/m^2", "is_total": True},
    ]

    # Tấm thép định hình đứng truyền lực TRỰC TIẾP vào gông cột (không cần sườn đứng phụ)
    panel_checks = _build_bending_checks("Tấm thép cột", p_tt_tot, p_bt_tc, l_g, panel["W_1m"], panel["J_1m"], panel["E"], panel["f"], scheme, deflection_ratio=def_ratio)
    max_side = max(b_c, h_c)
    L_clamp = max_side + 2.0 * panel["t"]
    W_clamp, I_clamp, eff_bars, clamp_disp = _effective_clamp_props(clamp, n_clamp_bars)
    clamp_checks = _build_bending_checks(f"Gông cột ({clamp_disp})", p_tt_tot * l_g / 1000.0, p_bt_tc * l_g / 1000.0, L_clamp, W_clamp, I_clamp, clamp["E"], clamp["f"], "simple", deflection_ratio=def_ratio)
    n_ty = 0.5 * p_tt_tot * (l_g / 1000.0) * (max_side / 1000.0)
    clamp_checks.append(_make_check(name=f"Lực kéo ty ren gông ({tie['name']})", formula="N_ty = 0.5 × (P_tt × l_g) × max(b_c, h_c) ≤ [N_ty]", substitution=f"N_ty = 0.5 × ({p_tt_tot:.2f} × {l_g/1000:.2f}) × {max_side/1000:.2f} = {n_ty:.2f} kN ≤ [N_ty] = {tie['capacity_kn']:.2f} kN", value=n_ty, limit=tie["capacity_kn"], unit="kN", kind="stability"))

    groups = [
        {"title": f"Kiểm tra tấm thép cột ({panel['name']})", "meta": f"Tấm thép có gân tựa trực tiếp lên gông, nhịp l_g = {l_g:.0f} mm (không cần sườn phụ)", "checks": panel_checks},
        {"title": f"Kiểm tra gông cột ({clamp_disp}) & {tie['name']}", "meta": f"Nhịp L_gông = {L_clamp:.0f} mm, W = {W_clamp:,.0f} mm^3", "checks": clamp_checks},
    ]

    perim = 2.0 * (b_c + h_c) / 1000.0
    n_lvl = math.ceil(H_c / l_g) + 1
    boq = [
        {"item": f"Tấm thép định hình cột ({panel['name']})", "unit": "m^2", "qty": round(perim * H_c / 1000.0, 2), "note": f"Chu vi {perim:.2f} × H {H_c/1000:.2f} m"},
        {"item": f"Gông cột ({clamp_disp})", "unit": "m", "qty": round(n_lvl * 4 * ((max_side + 250.0) / 1000.0) * eff_bars, 2), "note": f"{n_lvl} tầng gông"},
        {"item": f"Ty ren & bát chuồn ({tie['name']})", "unit": "bộ", "qty": int(n_lvl * 2), "note": f"{n_lvl} tầng × 2 ty"},
    ]

    section_table = [
        {"name": panel["name"], "section": f"1000×{panel['t']:.0f} (gân)", "E": f"{panel['E']:,.0f}", "R": f"{panel['f']:.1f}", "W": f"{panel['W_1m']:,.0f}", "J": f"{panel['J_1m']:,.0f}"},
        {"name": f"Gông ({clamp_disp})", "section": f"{eff_bars}×{clamp['b']:.0f}×{clamp['h']:.0f}×{clamp['t']:.1f}", "E": f"{clamp['E']:,.0f}", "R": f"{clamp['f']:.1f}", "W": f"{W_clamp:,.0f}", "J": f"{I_clamp:,.0f}"},
    ]

    summary_inputs = [
        {"label": "Hệ ván khuôn", "value": "Ván khuôn thép định hình (1 lớp gông)"},
        {"label": "Tiết diện & chiều cao cột", "value": f"{b_c:.0f} × {h_c:.0f} mm, H_c = {H_c:.0f} mm"},
        {"label": "Sơ đồ tính toán", "value": f"{scheme_label} ({scheme_note})"},
        {"label": "Tấm thép định hình", "value": f"{panel['name']} — bước gông l_g = {l_g:.0f} mm"},
        {"label": "Gông cột & ty ren", "value": f"{clamp_disp} & {tie['name']}"},
    ]

    geometry = {"system": "steel", "b_c": b_c, "h_c": h_c, "H_c": H_c, "l_s": l_g, "l_g": l_g, "t_panel": panel["t"], "h_rib": 0, "h_clamp": clamp["h"], "n_clamp_bars": eff_bars, "panel_name": panel["name"], "rib_name": "Không dùng sườn phụ", "clamp_name": clamp_disp, "tie_name": tie["name"]}
    return _finalize_result("column", "VÁN KHUÔN THÉP CỘT", "steel", "Ván khuôn thép định hình (1 lớp gông)", summary_inputs, section_table, loads, groups, boq, geometry, scheme_label, f"[f] = l / {def_ratio:.0f}")


def calculate_steel_wall(req: Dict[str, Any]) -> Dict[str, Any]:
    t_w = _positive(req.get("t_w", 300), "t_w")
    H_w = _positive(req.get("H_w", 3600), "H_w")
    L_w = _positive(req.get("L_w", 6000), "L_w")
    V = _positive(req.get("pour_speed", 1.5), "pour_speed")
    k1 = _positive(req.get("k1", 1.0), "k1")
    k2 = _positive(req.get("k2", 1.0), "k2")
    l1 = _positive(req.get("l1", 600), "l1")
    l2 = _positive(req.get("l2", 600), "l2")
    n_waler_bars = int(_positive(req.get("n_waler_bars", 1), "n_waler_bars"))
    scheme = req.get("scheme", "continuous")
    def_ratio = _positive(req.get("deflection_ratio", 400), "deflection_ratio")

    panel = _require_key(STEEL_PANEL_MAP, req.get("panel_id", "steel_300x55x2.0"), "tấm thép định hình")
    waler = _require_key(JOIST_MAP, req.get("waler_id", "box2_50x50x2.0"), "gông ngang")
    tie = _require_key(TIE_ROD_MAP, req.get("tie_id", "ty_d14"), "ty ren xuyên vách")
    _, _, _, scheme_label, scheme_note, _, _, _ = _get_scheme_coeffs(scheme)

    p_hydro, p_speed, p_bt_tc = _lateral_concrete_pressure(H_w, V, k1, k2)
    p_tt_tot = 1.3 * p_bt_tc + 1.3 * 4.0

    loads = [
        {"name": f"Áp lực thủy tĩnh γ_bt·H (H = {H_w/1000:.2f} m)", "symbol": "p_h", "q_tc": round(p_hydro, 3), "n": "-", "q_tt": "-", "unit": "kN/m^2"},
        {"name": "Áp lực ngang BTCT tươi (min)", "symbol": "g_1", "q_tc": round(p_bt_tc, 3), "n": 1.3, "q_tt": round(1.3 * p_bt_tc, 3), "unit": "kN/m^2"},
        {"name": "Chấn động khi đổ bê tông", "symbol": "g_2", "q_tc": 4.0, "n": 1.3, "q_tt": 5.2, "unit": "kN/m^2"},
        {"name": "Tổng áp lực ngang tính toán", "symbol": "P_tt", "q_tc": round(p_bt_tc + 4.0, 3), "n": "-", "q_tt": round(p_tt_tot, 3), "unit": "kN/m^2", "is_total": True},
    ]

    panel_checks = _build_bending_checks("Tấm thép vách", p_tt_tot, p_bt_tc, l1, panel["W_1m"], panel["J_1m"], panel["E"], panel["f"], scheme, deflection_ratio=def_ratio)
    W_waler, I_waler, eff_bars, waler_disp = _effective_clamp_props(waler, n_waler_bars)
    waler_checks = _build_bending_checks(f"Gông ngang ({waler_disp})", p_tt_tot * l1 / 1000.0, p_bt_tc * l1 / 1000.0, l2, W_waler, I_waler, waler["E"], waler["f"], scheme, deflection_ratio=def_ratio)

    area_tie = (l1 / 1000.0) * (l2 / 1000.0)
    n_ty = p_tt_tot * area_tie
    tie_check = _make_check(name=f"Sức chịu kéo ty ren ({tie['name']})", formula="N_ty = P_tt × (l_1 × l_2) ≤ [N_ty]", substitution=f"N_ty = {p_tt_tot:.2f} × ({l1/1000:.2f} × {l2/1000:.2f}) = {n_ty:.2f} kN ≤ [N_ty] = {tie['capacity_kn']:.2f} kN", value=n_ty, limit=tie["capacity_kn"], unit="kN", kind="stability")

    groups = [
        {"title": f"Kiểm tra tấm thép vách ({panel['name']})", "meta": f"Tấm thép tựa trực tiếp lên gông ngang, bước l_1 = {l1:.0f} mm", "checks": panel_checks},
        {"title": f"Kiểm tra gông ngang 1 lớp ({waler_disp})", "meta": f"Bước l_1 = {l1:.0f} mm, nhịp ty ren l_2 = {l2:.0f} mm, W = {W_waler:,.0f} mm^3", "checks": waler_checks},
        {"title": f"Kiểm tra ty ren xuyên vách ({tie['name']})", "meta": f"Lưới ty {l1/1000:.2f} × {l2/1000:.2f} = {area_tie:.3f} m^2/ty", "checks": [tie_check]},
    ]

    n_rows = 2 * (math.ceil(H_w / l1) + 1)
    boq = [
        {"item": f"Tấm thép 2 mặt vách ({panel['name']})", "unit": "m^2", "qty": round(2.0 * L_w / 1000.0 * H_w / 1000.0, 2), "note": f"2 × {L_w/1000:.2f} × {H_w/1000:.2f} m"},
        {"item": f"Gông ngang 1 lớp ({waler_disp})", "unit": "m", "qty": round(n_rows * L_w / 1000.0 * eff_bars, 2), "note": f"{n_rows} hàng × {eff_bars} thanh"},
        {"item": f"Ty ren xuyên vách ({tie['name']})", "unit": "bộ", "qty": int((math.ceil(H_w / l1) + 1) * (math.ceil(L_w / l2) + 1)), "note": f"Lưới {l1/1000:.2f} × {l2/1000:.2f} m"},
    ]

    section_table = [
        {"name": panel["name"], "section": f"1000×{panel['t']:.0f} (gân)", "E": f"{panel['E']:,.0f}", "R": f"{panel['f']:.1f}", "W": f"{panel['W_1m']:,.0f}", "J": f"{panel['J_1m']:,.0f}"},
        {"name": f"Gông ({waler_disp})", "section": f"{eff_bars}×{waler['b']:.0f}×{waler['h']:.0f}×{waler['t']:.1f}", "E": f"{waler['E']:,.0f}", "R": f"{waler['f']:.1f}", "W": f"{W_waler:,.0f}", "J": f"{I_waler:,.0f}"},
    ]

    summary_inputs = [
        {"label": "Hệ ván khuôn", "value": "Ván khuôn thép định hình (1 lớp gông)"},
        {"label": "Kích thước vách (t_w × H_w × L_w)", "value": f"{t_w:.0f} × {H_w:.0f} × {L_w:.0f} mm"},
        {"label": "Sơ đồ tính toán", "value": f"{scheme_label} ({scheme_note})"},
        {"label": "Tấm thép định hình", "value": f"{panel['name']} — bước gông l_1 = {l1:.0f} mm"},
        {"label": "Gông ngang & ty ren", "value": f"{waler_disp} — bước ty l_2 = {l2:.0f} mm ({tie['name']})"},
    ]

    geometry = {"system": "steel", "t_w": t_w, "H_w": H_w, "L_w": L_w, "l1": l1, "l2": l2, "l3": l2, "t_panel": panel["t"], "h_rib": 0, "h_waler": waler["h"], "n_waler_bars": eff_bars, "panel_name": panel["name"], "rib_name": "Không dùng sườn phụ", "waler_name": waler_disp, "tie_name": tie["name"]}
    return _finalize_result("wall", "VÁN KHUÔN THÉP VÁCH", "steel", "Ván khuôn thép định hình (1 lớp gông)", summary_inputs, section_table, loads, groups, boq, geometry, scheme_label, f"[f] = l / {def_ratio:.0f}")


CALCULATORS_TRADITIONAL = {
    "slab": calculate_slab,
    "beam": calculate_beam,
    "column": calculate_column,
    "wall": calculate_wall,
}

CALCULATORS_STEEL = {
    "slab": calculate_steel_slab,
    "beam": calculate_steel_beam,
    "column": calculate_steel_column,
    "wall": calculate_steel_wall,
}

CALCULATORS_ALUMINUM = {
    "slab": calculate_aluminum_slab,
    "beam": calculate_aluminum_beam,
    "column": calculate_aluminum_column,
    "wall": calculate_aluminum_wall,
}


def calculate(element: str, req: Dict[str, Any]) -> Dict[str, Any]:
    system = str(req.get("system", "plywood")).lower().strip()
    if system == "aluminum":
        table = CALCULATORS_ALUMINUM
    elif system == "steel":
        table = CALCULATORS_STEEL
    else:
        table = CALCULATORS_TRADITIONAL
    if element not in table:
        raise ValueError(f"Cấu kiện không hợp lệ: '{element}'. Chọn: slab, beam, column, wall.")
    return table[element](req)
