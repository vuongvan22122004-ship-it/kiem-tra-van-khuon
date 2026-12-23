"""Native Microsoft Word Equation (OMML <m:oMath>) builder matching PBL9 thesis format.

- Uses genuine editable Word equations (<m:oMathPara><m:oMath>) in Cambria Math.
- Uses multiplication sign `×` everywhere (ZERO middle-dot `·`).
- Center-aligns every display equation block (`m:jc val="center"` + `WD_ALIGN_PARAGRAPH.CENTER`).
- Breaks bending checks into PBL9 step-by-step lines: formula → M_max → σ_max ≤ [f].
"""

from __future__ import annotations
from typing import Any, Dict, List, Tuple

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm
from lxml import etree

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = f"{{{M_NS}}}"
W = f"{{{W_NS}}}"


def _el(tag: str, attrib: Dict[str, str] | None = None) -> etree._Element:
    return etree.Element(tag, attrib or {})


def m_run(text: str, normal: bool = False) -> etree._Element:
    """Create an OMML math run (<m:r>). Set normal=True for upright units/words."""
    r = _el(f"{M}r")
    if normal:
        rPr = _el(f"{M}rPr")
        rPr.append(_el(f"{M}nor"))
        r.append(rPr)
    w_rPr = _el(f"{W}rPr")
    rFonts = _el(f"{W}rFonts", {f"{W}ascii": "Cambria Math", f"{W}hAnsi": "Cambria Math"})
    w_rPr.append(rFonts)
    r.append(w_rPr)
    t = _el(f"{M}t")
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = str(text)
    r.append(t)
    return r


def _wrap(items: List[etree._Element] | etree._Element, parent: etree._Element):
    if isinstance(items, list):
        for it in items:
            parent.append(it)
    else:
        parent.append(items)


def m_frac(num: List[etree._Element] | etree._Element, den: List[etree._Element] | etree._Element) -> etree._Element:
    """Stacked fraction: num / den (<m:f>)."""
    f = _el(f"{M}f")
    fPr = _el(f"{M}fPr")
    fPr.append(_el(f"{M}type", {f"{M}val": "bar"}))
    f.append(fPr)
    n_el = _el(f"{M}num")
    _wrap(num, n_el)
    d_el = _el(f"{M}den")
    _wrap(den, d_el)
    f.append(n_el)
    f.append(d_el)
    return f


def m_sub(base: List[etree._Element] | etree._Element, sub: List[etree._Element] | etree._Element) -> etree._Element:
    """Subscript: base_sub (<m:sSub>)."""
    s = _el(f"{M}sSub")
    e = _el(f"{M}e")
    _wrap(base, e)
    sb = _el(f"{M}sub")
    _wrap(sub, sb)
    s.append(e)
    s.append(sb)
    return s


def m_sup(base: List[etree._Element] | etree._Element, sup: List[etree._Element] | etree._Element) -> etree._Element:
    """Superscript: base^sup (<m:sSup>)."""
    s = _el(f"{M}sSup")
    e = _el(f"{M}e")
    _wrap(base, e)
    sp = _el(f"{M}sup")
    _wrap(sup, sp)
    s.append(e)
    s.append(sp)
    return s


def m_parens(inner: List[etree._Element] | etree._Element, beg: str = "(", end: str = ")") -> etree._Element:
    """Auto-sized delimiter pair (<m:d>)."""
    d = _el(f"{M}d")
    dPr = _el(f"{M}dPr")
    dPr.append(_el(f"{M}begChr", {f"{M}val": beg}))
    dPr.append(_el(f"{M}endChr", {f"{M}val": end}))
    d.append(dPr)
    e = _el(f"{M}e")
    _wrap(inner, e)
    d.append(e)
    return d


def append_omath_para(paragraph, elements: List[etree._Element], jc: str = "center"):
    """Append a centered display-style OMML equation block (<m:oMathPara><m:oMath>) to a docx paragraph."""
    if jc == "center":
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.left_indent = Cm(0)
        paragraph.paragraph_format.first_line_indent = Cm(0)
    omp = _el(f"{M}oMathPara")
    ompp = _el(f"{M}oMathParaPr")
    ompp.append(_el(f"{M}jc", {f"{M}val": jc}))
    omp.append(ompp)
    om = _el(f"{M}oMath")
    for el in elements:
        om.append(el)
    omp.append(om)
    paragraph._p.append(omp)


def _fmt_frac_pair(label: str) -> Tuple[str, str]:
    if "/" in label:
        a, b = label.split("/", 1)
        return a.strip(), b.strip()
    return "1", label.strip()


def build_check_equation_lines(eq: Dict[str, Any]) -> List[List[etree._Element]]:
    """Build step-by-step centered OMML equation lines matching the PBL9 reference thesis."""
    kind = eq.get("kind")

    if kind == "bending":
        kM_num, kM_den = _fmt_frac_pair(eq["kM_str"])
        q_tt = eq["q_tt"]
        l_mm = eq["l"]
        M_val = eq["M"]
        W_val = eq["W"]
        sig = eq["value"]
        f_lim = eq["limit"]
        cmp_sym = "≤" if sig <= f_lim + 1e-9 else ">"

        # Line 1: σ_max = M_max / W ≤ [f]
        line_formula = [
            m_sub(m_run("σ"), m_run("max")),
            m_run(" = "),
            m_frac(m_sub(m_run("M"), m_run("max")), m_run("W")),
            m_run(" ≤ "),
            m_parens(m_run("f"), "[", "]"),
        ]

        # Line 2: M_max = (q_tt × l²) / k_den = (q_tt_val × l_val²) / k_den = M_val (N.mm)
        num_sym = [m_sub(m_run("q"), m_run("tt")), m_run(" × "), m_sup(m_run("l"), m_run("2"))]
        num_val = [m_run(f"{q_tt:.4f}"), m_run(" × "), m_sup(m_run(f"{l_mm:.0f}"), m_run("2"))]
        if kM_num != "1":
            num_sym = [m_run(kM_num), m_run(" × ")] + num_sym
            num_val = [m_run(kM_num), m_run(" × ")] + num_val
        line_moment = [
            m_sub(m_run("M"), m_run("max")),
            m_run(" = "),
            m_frac(num_sym, m_run(kM_den)),
            m_run(" = "),
            m_frac(num_val, m_run(kM_den)),
            m_run(f" = {M_val:,.1f} "),
            m_run("(N.mm)", normal=True),
        ]

        # Line 3: σ_max = M_max / W = M_val / W_val = sig (MPa) ≤ [f] = f_lim (MPa)
        line_stress = [
            m_sub(m_run("σ"), m_run("max")),
            m_run(" = "),
            m_frac(m_sub(m_run("M"), m_run("max")), m_run("W")),
            m_run(" = "),
            m_frac(m_run(f"{M_val:,.1f}"), m_run(f"{W_val:,.2f}")),
            m_run(f" = {sig:.2f} "),
            m_run("MPa", normal=True),
            m_run(f" {cmp_sym} "),
            m_parens(m_run("f"), "[", "]"),
            m_run(f" = {f_lim:.1f} "),
            m_run("MPa", normal=True),
        ]
        return [line_formula, line_moment, line_stress]

    if kind == "shear":
        kQ_str = eq["kQ_str"]
        q_tt = eq["q_tt"]
        l_mm = eq["l"]
        Q_val = eq["Q"]
        b_mm = eq["b"]
        t_mm = eq["t"]
        tau = eq["value"]
        tau_lim = eq["limit"]
        cmp_sym = "≤" if tau <= tau_lim + 1e-9 else ">"

        line_formula = [
            m_sub(m_run("τ"), m_run("max")),
            m_run(" = "),
            m_frac([m_run("3 × "), m_sub(m_run("Q"), m_run("max"))], [m_run("2 × b × t")]),
            m_run(" = "),
            m_frac(
                [m_run(f"3 × {kQ_str} × "), m_sub(m_run("q"), m_run("tt")), m_run(" × l")],
                [m_run("2 × b × t")],
            ),
            m_run(" ≤ "),
            m_parens(m_run("τ"), "[", "]"),
        ]
        line_subst = [
            m_sub(m_run("Q"), m_run("max")),
            m_run(f" = {kQ_str} × {q_tt:.4f} × {l_mm:.0f} = {Q_val:,.1f} "),
            m_run("N", normal=True),
            m_run(";  "),
            m_sub(m_run("τ"), m_run("max")),
            m_run(" = "),
            m_frac([m_run(f"3 × {Q_val:,.1f}")], [m_run(f"2 × {b_mm:.0f} × {t_mm:.0f}")]),
            m_run(f" = {tau:.3f} "),
            m_run("MPa", normal=True),
            m_run(f" {cmp_sym} "),
            m_parens(m_run("τ"), "[", "]"),
            m_run(f" = {tau_lim:.2f} "),
            m_run("MPa", normal=True),
        ]
        return [line_formula, line_subst]

    if kind == "deflection":
        nf, df = _fmt_frac_pair(eq["kf_str"])
        q_tc = eq["q_tc"]
        l_mm = eq["l"]
        E_val = eq["E"]
        J_val = eq["J"]
        f_val = eq["value"]
        f_lim = eq["limit"]
        dr = eq.get("deflection_ratio")
        def_mm = eq.get("def_limit_mm")
        cmp_sym = "≤" if f_val <= f_lim + 1e-9 else ">"

        lim_sym = (
            [m_parens(m_run("f"), "[", "]"), m_run(f" = {def_mm:.1f} "), m_run("mm", normal=True)]
            if def_mm is not None
            else [m_parens(m_run("f"), "[", "]"), m_run(" = "), m_frac(m_run("l"), m_run(f"{dr:.0f}"))]
        )
        line_formula = [
            m_sub(m_run("f"), m_run("max")),
            m_run(" = "),
            m_frac(m_run(nf), m_run(df)),
            m_run(" × "),
            m_frac([m_sub(m_run("q"), m_run("tc")), m_run(" × "), m_sup(m_run("l"), m_run("4"))], m_run("E × J")),
            m_run(" ≤ "),
        ] + lim_sym

        line_subst = [
            m_sub(m_run("f"), m_run("max")),
            m_run(" = "),
            m_frac(m_run(nf), m_run(df)),
            m_run(" × "),
            m_frac(
                [m_run(f"{q_tc:.4f}"), m_run(" × "), m_sup(m_run(f"{l_mm:.0f}"), m_run("4"))],
                [m_run(f"{E_val:,.0f}"), m_run(" × "), m_run(f"{J_val:,.2f}")],
            ),
            m_run(f" = {f_val:.3f} "),
            m_run("mm", normal=True),
            m_run(f" {cmp_sym} "),
            m_parens(m_run("f"), "[", "]"),
            m_run(f" = {f_lim:.3f} "),
            m_run("mm", normal=True),
        ]
        return [line_formula, line_subst]

    if kind == "prop_buckling":
        mu = eq["mu"]
        l_work = eq["l_work"]
        i_rad = eq["i_rad"]
        lam = eq["lam"]
        phi = eq["phi"]
        A_val = eq["A"]
        fy = eq["fy"]
        load_kn = eq["value"]
        cap_kn = eq["limit"]
        cmp_sym = "≤" if load_kn <= cap_kn + 1e-9 else ">"

        line_formula = [
            m_run("λ = "),
            m_frac([m_run("μ × "), m_sub(m_run("l"), m_run("0"))], m_run("i")),
            m_run(" ;   "),
            m_run("P ≤ "),
            m_parens(m_run("P"), "[", "]"),
            m_run(" = φ × A × "),
            m_sub(m_run("R"), m_run("y")),
        ]
        line_subst = [
            m_run("λ = "),
            m_frac([m_run(f"{mu:.2f} × {l_work:.0f}")], [m_run(f"{i_rad:.2f}")]),
            m_run(f" = {lam:.2f} ⇒ φ = {phi:.4f} ;  "),
            m_parens(m_run("P"), "[", "]"),
            m_run(" = "),
            m_frac([m_run(f"{phi:.4f} × {A_val:.2f} × {fy:.0f}")], [m_sup(m_run("10"), m_run("3"))]),
            m_run(f" = {cap_kn:.2f} "),
            m_run("kN", normal=True),
            m_run(f"  ({load_kn:.2f} {cmp_sym} {cap_kn:.2f} "),
            m_run("kN", normal=True),
            m_run(")"),
        ]
        return [line_formula, line_subst]

    if kind == "prop_simple":
        q = eq["q"]
        a = eq["a"]
        b = eq["b"]
        n_div = eq.get("n_div", 1)
        val = eq["value"]
        lim = eq["limit"]
        cmp_sym = "≤" if val <= lim + 1e-9 else ">"
        if n_div > 1:
            line_formula = [
                m_run("N = "),
                m_frac([m_sub(m_run("q"), m_run("tt")), m_run(" × "), m_sub(m_run("b"), m_run("d")), m_run(" × "), m_sub(m_run("l"), m_run("2"))], m_sub(m_run("n"), m_run("chống"))),
                m_run(" ≤ "),
                m_parens(m_run("N"), "[", "]"),
            ]
            line_subst = [
                m_run("N = "),
                m_frac([m_run(f"{q:.3f} × {a:.2f} × {b:.2f}")], [m_run(str(n_div))]),
                m_run(f" = {val:.2f} "),
                m_run("kN", normal=True),
                m_run(f" {cmp_sym} "),
                m_parens(m_run("N"), "[", "]"),
                m_run(f" = {lim:.1f} "),
                m_run("kN", normal=True),
            ]
        else:
            line_formula = [
                m_run("N = "),
                m_sub(m_run("q"), m_run("tt")),
                m_run(" × "),
                m_parens([m_sub(m_run("l"), m_run("a")), m_run(" × "), m_sub(m_run("l"), m_run("b"))]),
                m_run(" ≤ "),
                m_parens(m_run("N"), "[", "]"),
            ]
            line_subst = [
                m_run(f"N = {q:.3f} × ({a:.2f} × {b:.2f}) = {val:.2f} "),
                m_run("kN", normal=True),
                m_run(f" {cmp_sym} "),
                m_parens(m_run("N"), "[", "]"),
                m_run(f" = {lim:.1f} "),
                m_run("kN", normal=True),
            ]
        return [line_formula, line_subst]

    if kind == "tie_circle":
        ft = eq["ft"]
        d = eq["d"]
        val = eq["value"]
        lim = eq["limit"]
        cmp_sym = "≤" if val <= lim + 1e-9 else ">"
        line_formula = [
            m_run("S ≤ "),
            m_parens(m_run("S"), "[", "]"),
            m_run(" = "),
            m_frac([m_sub(m_run("f"), m_run("t")), m_run(" × π × "), m_sup(m_run("d"), m_run("2"))], m_run("4")),
        ]
        line_subst = [
            m_parens(m_run("S"), "[", "]"),
            m_run(" = "),
            m_frac([m_run(f"{ft:.0f} × π × "), m_sup(m_run(f"{d:.0f}"), m_run("2"))], [m_run("4 × "), m_sup(m_run("10"), m_run("3"))]),
            m_run(f" = {lim:.2f} "),
            m_run("kN", normal=True),
            m_run(f"  ;  S = {val:.2f} "),
            m_run("kN", normal=True),
            m_run(f" {cmp_sym} {lim:.2f} "),
            m_run("kN", normal=True),
        ]
        return [line_formula, line_subst]

    if kind == "flat_tie":
        fy = eq["fy"]
        gm = eq["gamma_m"]
        f_la = eq["f_la"]
        b = eq["b"]
        d_hole = eq["d_hole"]
        t = eq["t"]
        a_net = eq["a_net"]
        val = eq["value"]
        lim = eq["limit"]
        cmp_sym = "≤" if val <= lim + 1e-9 else ">"
        line_formula = [
            m_run("f = "),
            m_frac(m_sub(m_run("f"), m_run("y")), m_sub(m_run("γ"), m_run("m"))),
            m_run(" ;  "),
            m_run("N ≤ "),
            m_parens(m_run("N"), "[", "]"),
            m_run(" = "),
            m_sub(m_run("A"), m_run("net")),
            m_run(" × f"),
        ]
        line_subst = [
            m_run("f = "),
            m_frac(m_run(f"{fy:.0f}"), m_run(f"{gm:.2f}")),
            m_run(f" = {f_la:.2f} "),
            m_run("MPa", normal=True),
            m_run(" ;  "),
            m_sub(m_run("A"), m_run("net")),
            m_run(f" = ({b:.0f} − {d_hole:.0f}) × {t:.1f} = {a_net:.1f} "),
            m_sup(m_run("mm", normal=True), m_run("2")),
            m_run(f" ;  N = {val:.2f} {cmp_sym} {lim:.2f} "),
            m_run("kN", normal=True),
        ]
        return [line_formula, line_subst]

    # Fallback tie_simple
    val = eq["value"]
    lim = eq["limit"]
    cmp_sym = "≤" if val <= lim + 1e-9 else ">"
    line_formula = [m_sub(m_run("N"), m_run("ty")), m_run(" ≤ "), m_parens(m_sub(m_run("N"), m_run("ty")), "[", "]")]
    line_subst = [
        m_sub(m_run("N"), m_run("ty")),
        m_run(f" = {val:.2f} "),
        m_run("kN", normal=True),
        m_run(f" {cmp_sym} "),
        m_parens(m_sub(m_run("N"), m_run("ty")), "[", "]"),
        m_run(f" = {lim:.2f} "),
        m_run("kN", normal=True),
    ]
    return [line_formula, line_subst]


def build_check_equations(eq: Dict[str, Any]) -> Tuple[List[etree._Element], List[etree._Element]]:
    """Backward-compatible wrapper returning (first_line, last_line)."""
    lines = build_check_equation_lines(eq)
    return lines[0], lines[-1]
