"""Native Microsoft Word Equation (OMML <m:oMath>) builder matching PBL9 thesis PDF 100%.

- Genuine editable Word equations (<m:oMathPara><m:oMath> & inline <m:oMath>) in Cambria Math.
- Uses multiplication sign `×` everywhere (ZERO middle-dot `·`).
- Uses Vietnamese decimal comma `,` with NO thousands separator (e.g. `118029,97`, `0,0509`, `70000`).
- Center-aligns every display equation block (`m:jc val="center"` + `WD_ALIGN_PARAGRAPH.CENTER`).
- Matches PBL9 PDF pages 51, 53, 54:
  * Red lead-in (`Tính theo điều kiện cường độ:` / `Tính theo điều kiện độ võng:` / ...)
  * Centered formula → calculation lines
  * `Ta có: <inline equation>`
  * Red `⇨` conclusion (`về mặt cường độ` / `về mặt độ võng` / ...)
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


def vn_num(val: float, decimals: int = 2, strip_zeros: bool = False) -> str:
    """Format a number using Vietnamese decimal comma `,` with NO thousands separator."""
    s = f"{float(val):.{decimals}f}"
    if strip_zeros and "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(".", ",")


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


def append_omath_inline(paragraph, elements: List[etree._Element]):
    """Append an inline OMML equation (<m:oMath>) inside a text paragraph (e.g. `Ta có: ...`)."""
    om = _el(f"{M}oMath")
    for el in elements:
        om.append(el)
    paragraph._p.append(om)


def _fmt_frac_pair(label: str) -> Tuple[str, str]:
    if "/" in label:
        a, b = label.split("/", 1)
        return a.strip(), b.strip()
    return "1", label.strip()


def _unit_n_mm2() -> List[etree._Element]:
    return [m_run("(", normal=True), m_frac(m_run("N", normal=True), m_sup(m_run("mm", normal=True), m_run("2"))), m_run(")", normal=True)]


def build_check_pbl9_block(eq: Dict[str, Any]) -> Dict[str, Any]:
    """Build structured PBL9 PDF-exact equation block: {lead, intro, lines, compare, conclusion_aspect}."""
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

        line_formula = [
            m_sub(m_run("σ"), m_run("max")),
            m_run(" = "),
            m_frac(m_sub(m_run("M"), m_run("max")), m_run("W")),
            m_run(" ≤ "),
            m_parens(m_run("f"), "[", "]"),
        ]
        num_sym = [m_sub(m_run("q"), m_run("tt")), m_run(" × "), m_sup(m_run("l"), m_run("2"))]
        num_val = [m_run(vn_num(q_tt, 4)), m_run(" × "), m_sup(m_run(vn_num(l_mm, 0)), m_run("2"))]
        if kM_num != "1":
            num_sym = [m_run(kM_num), m_run(" × ")] + num_sym
            num_val = [m_run(kM_num), m_run(" × ")] + num_val
        line_moment = [
            m_sub(m_run("M"), m_run("max")),
            m_run(" = "),
            m_frac(num_sym, m_run(kM_den)),
            m_run(" = "),
            m_frac(num_val, m_run(kM_den)),
            m_run(f" = {vn_num(M_val, 2)} "),
            m_run("(N.mm)", normal=True),
        ]
        line_stress = [
            m_sub(m_run("σ"), m_run("max")),
            m_run(" = "),
            m_frac(m_sub(m_run("M"), m_run("max")), m_run("W")),
            m_run(" = "),
            m_frac(m_run(vn_num(M_val, 2)), m_run(vn_num(W_val, 2, strip_zeros=True))),
            m_run(f" = {vn_num(sig, 2)} "),
            m_run("(N/", normal=True),
            m_sup(m_run("mm", normal=True), m_run("2")),
            m_run(")", normal=True),
        ]
        compare = (
            [m_sub(m_run("σ"), m_run("max")), m_run(f" = {vn_num(sig, 2)} ")]
            + _unit_n_mm2()
            + [m_run(f" {cmp_sym} "), m_parens(m_run("f"), "[", "]"), m_run(f" = {vn_num(f_lim, 1, strip_zeros=True)} ")]
            + _unit_n_mm2()
        )
        return {
            "lead": "Tính theo điều kiện cường độ:",
            "intro": "",
            "lines": [line_formula, line_moment, line_stress],
            "compare": compare,
            "conclusion_aspect": "về mặt cường độ",
        }

    if kind == "shear":
        kQ_str = str(eq["kQ_str"]).replace(".", ",")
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
            m_run(f" = {kQ_str} × {vn_num(q_tt, 4)} × {vn_num(l_mm, 0)} = {vn_num(Q_val, 2)} "),
            m_run("(N)", normal=True),
            m_run(";  "),
            m_sub(m_run("τ"), m_run("max")),
            m_run(" = "),
            m_frac([m_run(f"3 × {vn_num(Q_val, 2)}")], [m_run(f"2 × {vn_num(b_mm, 0)} × {vn_num(t_mm, 0)}")]),
            m_run(f" = {vn_num(tau, 3)} "),
            m_run("(N/", normal=True),
            m_sup(m_run("mm", normal=True), m_run("2")),
            m_run(")", normal=True),
        ]
        compare = (
            [m_sub(m_run("τ"), m_run("max")), m_run(f" = {vn_num(tau, 3)} ")]
            + _unit_n_mm2()
            + [m_run(f" {cmp_sym} "), m_parens(m_run("τ"), "[", "]"), m_run(f" = {vn_num(tau_lim, 2, strip_zeros=True)} ")]
            + _unit_n_mm2()
        )
        return {
            "lead": "Tính theo điều kiện cắt:",
            "intro": "",
            "lines": [line_formula, line_subst],
            "compare": compare,
            "conclusion_aspect": "về mặt cắt",
        }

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

        intro = ""
        if def_mm is not None:
            intro = (
                "Nhằm tối ưu hóa thiết kế mà vẫn đảm bảo chất lượng công trình, "
                "căn cứ theo thông lệ thiết kế quốc tế và tham chiếu dung sai bề mặt cấp C "
                "theo tiêu chuẩn ACI 347R-14 (bề mặt bê tông có công tác tô bả/hoàn thiện sau khi tháo dỡ), "
                f"độ võng cho phép của bản mặt tấm ván khuôn nhôm được khống chế ở mức giới hạn tuyệt đối: [f] = {vn_num(def_mm, 1)} mm."
            )

        line_cond = [m_sub(m_run("f"), m_run("max")), m_run(" ≤ "), m_parens(m_run("f"), "[", "]")]
        lim_sym = (
            [m_parens(m_run("f"), "[", "]")]
            if def_mm is not None
            else [m_parens(m_run("f"), "[", "]"), m_run(" = "), m_frac(m_run("l"), m_run(vn_num(dr, 0)))]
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
                [m_run(vn_num(q_tc, 4)), m_run(" × "), m_sup(m_run(vn_num(l_mm, 0)), m_run("4"))],
                [m_run(vn_num(E_val, 0)), m_run(" × "), m_run(vn_num(J_val, 2, strip_zeros=True))],
            ),
            m_run(f" = {vn_num(f_val, 3)} mm"),
        ]
        compare = [
            m_sub(m_run("f"), m_run("max")),
            m_run(f" = {vn_num(f_val, 3)} mm {cmp_sym} "),
            m_parens(m_run("f"), "[", "]"),
            m_run(f" = {vn_num(f_lim, 3, strip_zeros=True)} mm"),
        ]
        return {
            "lead": "Tính theo điều kiện độ võng:",
            "intro": intro,
            "lines": [line_cond, line_formula, line_subst],
            "compare": compare,
            "conclusion_aspect": "về mặt độ võng",
        }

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
            m_frac([m_run(f"{vn_num(mu, 2)} × {vn_num(l_work, 0)}")], [m_run(vn_num(i_rad, 2))]),
            m_run(f" = {vn_num(lam, 2)} ⇒ φ = {vn_num(phi, 4)} ;  "),
            m_parens(m_run("P"), "[", "]"),
            m_run(" = "),
            m_frac([m_run(f"{vn_num(phi, 4)} × {vn_num(A_val, 2)} × {vn_num(fy, 0)}")], [m_sup(m_run("10"), m_run("3"))]),
            m_run(f" = {vn_num(cap_kn, 2)} "),
            m_run("kN", normal=True),
        ]
        compare = [
            m_run(f"P = {vn_num(load_kn, 2)} "),
            m_run("kN", normal=True),
            m_run(f" {cmp_sym} "),
            m_parens(m_run("P"), "[", "]"),
            m_run(f" = {vn_num(cap_kn, 2)} "),
            m_run("kN", normal=True),
        ]
        return {
            "lead": "Tính theo điều kiện ổn định cột chống:",
            "intro": "",
            "lines": [line_formula, line_subst],
            "compare": compare,
            "conclusion_aspect": "về mặt ổn định",
        }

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
                m_frac([m_run(f"{vn_num(q, 3)} × {vn_num(a, 2)} × {vn_num(b, 2)}")], [m_run(str(n_div))]),
                m_run(f" = {vn_num(val, 2)} "),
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
                m_run(f"N = {vn_num(q, 3)} × ({vn_num(a, 2)} × {vn_num(b, 2)}) = {vn_num(val, 2)} "),
                m_run("kN", normal=True),
            ]
        compare = [
            m_run(f"N = {vn_num(val, 2)} "),
            m_run("kN", normal=True),
            m_run(f" {cmp_sym} "),
            m_parens(m_run("N"), "[", "]"),
            m_run(f" = {vn_num(lim, 1, strip_zeros=True)} "),
            m_run("kN", normal=True),
        ]
        return {
            "lead": "Tính theo điều kiện chịu nén cột chống:",
            "intro": "",
            "lines": [line_formula, line_subst],
            "compare": compare,
            "conclusion_aspect": "về mặt ổn định",
        }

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
            m_frac([m_run(f"{vn_num(ft, 0)} × π × "), m_sup(m_run(vn_num(d, 0)), m_run("2"))], [m_run("4 × "), m_sup(m_run("10"), m_run("3"))]),
            m_run(f" = {vn_num(lim, 2)} "),
            m_run("kN", normal=True),
        ]
        compare = [
            m_run(f"S = {vn_num(val, 2)} "),
            m_run("kN", normal=True),
            m_run(f" {cmp_sym} "),
            m_parens(m_run("S"), "[", "]"),
            m_run(f" = {vn_num(lim, 2)} "),
            m_run("kN", normal=True),
        ]
        return {
            "lead": "Tính theo điều kiện chịu kéo ty xuyên:",
            "intro": "",
            "lines": [line_formula, line_subst],
            "compare": compare,
            "conclusion_aspect": "về mặt chịu kéo",
        }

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
            m_frac(m_run(vn_num(fy, 0)), m_run(vn_num(gm, 2))),
            m_run(f" = {vn_num(f_la, 2)} "),
            m_run("(N/", normal=True),
            m_sup(m_run("mm", normal=True), m_run("2")),
            m_run(") ;  ", normal=True),
            m_sub(m_run("A"), m_run("net")),
            m_run(f" = ({vn_num(b, 0)} − {vn_num(d_hole, 0)}) × {vn_num(t, 1)} = {vn_num(a_net, 1)} "),
            m_sup(m_run("mm", normal=True), m_run("2")),
        ]
        compare = [
            m_run(f"N = {vn_num(val, 2)} "),
            m_run("kN", normal=True),
            m_run(f" {cmp_sym} "),
            m_parens(m_run("N"), "[", "]"),
            m_run(f" = {vn_num(lim, 2)} "),
            m_run("kN", normal=True),
        ]
        return {
            "lead": "Tính theo điều kiện chịu kéo thanh la thép:",
            "intro": "",
            "lines": [line_formula, line_subst],
            "compare": compare,
            "conclusion_aspect": "về mặt chịu kéo",
        }

    # Fallback tie_simple
    val = eq["value"]
    lim = eq["limit"]
    cmp_sym = "≤" if val <= lim + 1e-9 else ">"
    line_formula = [m_sub(m_run("N"), m_run("ty")), m_run(" ≤ "), m_parens(m_sub(m_run("N"), m_run("ty")), "[", "]")]
    compare = [
        m_sub(m_run("N"), m_run("ty")),
        m_run(f" = {vn_num(val, 2)} "),
        m_run("kN", normal=True),
        m_run(f" {cmp_sym} "),
        m_parens(m_sub(m_run("N"), m_run("ty")), "[", "]"),
        m_run(f" = {vn_num(lim, 2)} "),
        m_run("kN", normal=True),
    ]
    return {
        "lead": "Tính theo điều kiện chịu kéo liên kết:",
        "intro": "",
        "lines": [line_formula],
        "compare": compare,
        "conclusion_aspect": "về mặt chịu kéo",
    }


def build_check_equation_lines(eq: Dict[str, Any]) -> List[List[etree._Element]]:
    """Backward-compatible wrapper returning centered equation lines."""
    return build_check_pbl9_block(eq)["lines"]


def build_check_equations(eq: Dict[str, Any]) -> Tuple[List[etree._Element], List[etree._Element]]:
    """Backward-compatible wrapper returning (first_line, last_line)."""
    lines = build_check_equation_lines(eq)
    return lines[0], lines[-1]
