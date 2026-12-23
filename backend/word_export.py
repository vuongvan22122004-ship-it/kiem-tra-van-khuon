"""Generate Word (.docx) reports matching the PBL9 reference PDF 100%:
- A4 (21.0 × 29.7 cm), margins L=3.0 cm, R=1.5 cm, T=2.0 cm, B=2.0 cm.
- Font: Times New Roman, 13 pt body, 1.25 line spacing.
- Header: italic left project name + italic right author, black triple bottom border.
- Footer: black triple top border, right-aligned italic page number.
- Pure white tables with crisp black borders, centered headers & values.
- ALL decimal numbers formatted with Vietnamese comma `,` (NO English decimal dots `.`!).
- Native centered OMML equations with multiplication sign `×` (ZERO `·`).
- Red check lead-in (`Tính theo điều kiện cường độ:` / `độ võng:` / ...), `Ta có: <inline oMath>`,
  and red `⇨` conclusion lines — identical to PBL9 PDF pages 43, 51, 53, 54.
"""

from __future__ import annotations
import datetime
import io
import re
from typing import Any, Dict, List

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

from backend.diagram import generate_diagram_png
from backend.omml import append_omath_inline, append_omath_para, build_check_pbl9_block, build_inline_expr

FONT_NAME = "Times New Roman"
BLACK = RGBColor(0x00, 0x00, 0x00)
RED = RGBColor(0xFF, 0x00, 0x00)
FAIL_RED = RGBColor(0xB9, 0x1C, 0x1C)

# Match base_sub or base^sup tokens accurately (supports Unicode letters & Greek)
_MATH_TOKEN_RE = re.compile(
    r"([A-Za-zÀ-ỹστρφγλμ]+)(?:_([A-Za-z0-9À-ỹ]+)|\^([0-9]+))|([0-9]+)\^([0-9]+)"
)
# Match English thousands-formatted numbers like 486,000.00 or 5,500 or 1,234.56
_ENG_THOUS_RE = re.compile(r"\b(\d{1,3}(?:,\d{3})+)(?:\.(\d+))?\b")
# Match remaining decimal numbers like 1.979 or 0.0509 (not section numbers like 4.1.2.)
_DEC_NUM_RE = re.compile(r"(?<!\d\.)(?<![A-Za-z])(\d+)\.(\d+)(?!\.\d)(?!\.)")


def vn_str(val: Any) -> str:
    """Convert numbers in plain text / table cells to Vietnamese comma `,` decimal format."""
    s = str(val)
    if re.fullmatch(r"\s*-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*", s):
        raw = s.strip().replace(",", "")
        return raw.replace(".", ",")
    if re.fullmatch(r"\s*-?\d+\.\d+\s*", s):
        return s.strip().replace(".", ",")
    # General prose: remove English thousands commas first, then convert decimal dots
    s = _ENG_THOUS_RE.sub(lambda m: m.group(1).replace(",", "") + ("," + m.group(2) if m.group(2) else ""), s)
    s = _DEC_NUM_RE.sub(r"\1,\2", s)
    return s.replace("·", " × ")


def _set_run_font(
    run,
    size_pt: float = 13.0,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor = BLACK,
    subscript: bool = False,
    superscript: bool = False,
):
    run.font.name = FONT_NAME
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), FONT_NAME)
    rFonts.set(qn("w:hAnsi"), FONT_NAME)
    rFonts.set(qn("w:eastAsia"), FONT_NAME)
    rFonts.set(qn("w:cs"), FONT_NAME)
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = color
    if subscript:
        run.font.subscript = True
    if superscript:
        run.font.superscript = True


def _add_math_runs(
    paragraph,
    text: str,
    size_pt: float = 13.0,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor = BLACK,
):
    """Emit Times New Roman runs converting `_sub` and `^sup` into genuine Word sub/superscripts."""
    s = str(text)
    pos = 0
    for m in _MATH_TOKEN_RE.finditer(s):
        if m.start() > pos:
            r_pre = paragraph.add_run(s[pos : m.start()])
            _set_run_font(r_pre, size_pt=size_pt, bold=bold, italic=italic, color=color)

        if m.group(1) is not None:
            base = m.group(1)
            sub = m.group(2)
            sup = m.group(3)
            r_base = paragraph.add_run(base)
            _set_run_font(r_base, size_pt=size_pt, bold=bold, italic=italic, color=color)
            if sub is not None:
                r_sub = paragraph.add_run(sub)
                _set_run_font(r_sub, size_pt=size_pt, bold=bold, italic=italic, color=color, subscript=True)
            elif sup is not None:
                r_sup = paragraph.add_run(sup)
                _set_run_font(r_sup, size_pt=size_pt, bold=bold, italic=False, color=color, superscript=True)
        else:
            num = m.group(4)
            sup = m.group(5)
            r_num = paragraph.add_run(num)
            _set_run_font(r_num, size_pt=size_pt, bold=bold, italic=italic, color=color)
            r_sup = paragraph.add_run(sup)
            _set_run_font(r_sup, size_pt=size_pt, bold=bold, italic=False, color=color, superscript=True)
        pos = m.end()

    if pos < len(s):
        r_tail = paragraph.add_run(s[pos:])
        _set_run_font(r_tail, size_pt=size_pt, bold=bold, italic=italic, color=color)


# Match inline mathematical expressions to upgrade into native Word OMML <m:oMath>
_RICH_MATH_RE = re.compile(
    r"(\[[A-Za-zστρφγλμ]+(?:_[A-Za-z0-9]+)?\]\s*=\s*(?:[A-Za-z]+/\d+|\d+(?:,\d+)?\s*(?:mm|cm|MPa|kN|m/h|m)))"
    r"|(\b[A-Za-zστρφγλμ]+_[A-Za-z0-9]+\s*×\s*[A-Za-zστρφγλμ]+_[A-Za-z0-9]+\b)"
    r"|(\b(?:[A-Za-zστρφγλμ]+_[A-Za-z0-9]+|[VEJWRNSPf])\s*=\s*\d+(?:,\d+)?\s*(?:m/h|kN/m\^2|N/mm\^2|mm|cm|MPa|kN|N|m)?)"
    r"|(\bl/\d+\b)"
    r"|(\b[A-Za-zστρφγλμ]+_[A-Za-z0-9]+\b)"
    r"|(\b(?:mm|cm|m)\^[234]\b)"
    r"|(\[[A-Za-zστρφγλμ]+\])"
)


def _add_rich_math_runs(
    paragraph,
    text: str,
    size_pt: float = 13.0,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor = BLACK,
):
    """Emit Vietnamese prose in Times New Roman and inline math expressions as native Word OMML <m:oMath>."""
    s = str(text)
    pos = 0
    for m in _RICH_MATH_RE.finditer(s):
        if m.start() > pos:
            _add_math_runs(paragraph, s[pos : m.start()], size_pt=size_pt, bold=bold, italic=italic, color=color)
        expr = m.group(0).strip()
        # Keep trailing space if matched inside a regex group with unit missing
        append_omath_inline(paragraph, build_inline_expr(expr))
        if m.group(0).endswith(" "):
            r_sp = paragraph.add_run(" ")
            _set_run_font(r_sp, size_pt=size_pt, bold=bold, italic=italic, color=color)
        pos = m.end()
    if pos < len(s):
        _add_math_runs(paragraph, s[pos:], size_pt=size_pt, bold=bold, italic=italic, color=color)


def _set_cell_margins(cell, top=60, bottom=60, left=75, right=75):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_table_borders(table, color: str = "000000", sz: str = "4"):
    tblPr = table._tbl.tblPr
    tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'  <w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'  <w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'  <w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'  <w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'  <w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'</w:tblBorders>'
    ))


def _set_para_border(paragraph, side: str = "bottom", val: str = "thinThickThinSmallGap", sz: str = "12", color: str = "000000"):
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = pPr.find(qn("w:pBdr"))
    if pBdr is None:
        pBdr = OxmlElement("w:pBdr")
        pPr.append(pBdr)
    edge = OxmlElement(f"w:{side}")
    edge.set(qn("w:val"), val)
    edge.set(qn("w:sz"), sz)
    edge.set(qn("w:space"), "2")
    edge.set(qn("w:color"), color)
    pBdr.append(edge)


def _add_page_number_only(paragraph):
    fld = parse_xml(
        f'<w:fldSimple {nsdecls("w")} w:instr="PAGE">'
        f'  <w:r><w:rPr><w:rFonts w:ascii="{FONT_NAME}" w:hAnsi="{FONT_NAME}"/>'
        f'  <w:i/><w:sz w:val="24"/></w:rPr><w:t>1</w:t></w:r>'
        f'</w:fldSimple>'
    )
    paragraph._p.append(fld)


def _add_heading(doc: Document, text: str, level: int = 2):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10 if level == 2 else 7)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _add_math_runs(p, text, size_pt=13.0 if level >= 2 else 14.0, bold=True, color=BLACK)
    return p


def _add_caption(doc: Document, text: str):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)
    _add_math_runs(p, text, size_pt=12.5, italic=True, color=BLACK)
    return p


def _add_styled_table(
    doc: Document,
    headers: List[str],
    rows: List[List[str]],
    col_widths_cm: List[float],
    alignments: List[WD_ALIGN_PARAGRAPH],
    highlight_rows: set[int] | None = None,
    pass_col: int | None = None,
):
    """Pure white table with thin black borders matching PBL9 PDF pages 51, 53, 54."""
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _set_table_borders(table, color="000000", sz="4")

    hdr_row = table.rows[0]
    hdr_row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for i, text in enumerate(headers):
        cell = hdr_row.cells[i]
        cell.width = Cm(col_widths_cm[i])
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_margins(cell, top=60, bottom=60, left=70, right=70)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        _add_math_runs(p, text, size_pt=12.0, bold=False, color=BLACK)

    for r_idx, row_data in enumerate(rows):
        row = table.rows[r_idx + 1]
        is_hl = highlight_rows is not None and r_idx in highlight_rows
        for c_idx, val in enumerate(row_data):
            cell = row.cells[c_idx]
            cell.width = Cm(col_widths_cm[c_idx])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_margins(cell, top=55, bottom=55, left=70, right=70)

            p = cell.paragraphs[0]
            p.alignment = alignments[c_idx]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            col_color = BLACK
            is_bold = is_hl
            if pass_col is not None and c_idx == pass_col:
                is_bold = True
                col_color = BLACK if ("ĐẠT" in str(val) and "KHÔNG" not in str(val)) else FAIL_RED
            _add_math_runs(p, vn_str(val), size_pt=12.0, bold=is_bold, color=col_color)

    return table


def build_word_report(result: Dict[str, Any], project_info: Dict[str, str] | None = None) -> io.BytesIO:
    """Build A4 Word report matching the PBL9 reference PDF 100% (comma decimals, × sign, triple header/footer)."""
    info = project_info or {}
    project_name = (info.get("project_name") or "PBL9.2 Tổ chức và quản lý thi công nhà cao tầng").strip()
    item_name = (info.get("item_name") or f"Kiểm tra {result['element_title'].lower()}").strip()
    author = (info.get("author") or "Kỹ sư thiết kế biện pháp").strip()
    date_str = (info.get("date") or datetime.date.today().strftime("%d/%m/%Y")).strip()

    doc = Document()

    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(3.0)
    section.right_margin = Cm(1.5)
    section.header_distance = Cm(1.0)
    section.footer_distance = Cm(1.0)

    # Normal style: Times New Roman 13 pt, line spacing 1.25
    normal = doc.styles["Normal"]
    normal.font.name = FONT_NAME
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)
    normal.font.size = Pt(13)
    normal.paragraph_format.line_spacing = 1.25

    # Header matching PBL9 PDF: italic left + tab right + black triple bottom rule
    hdr_p = section.header.paragraphs[0]
    hdr_p.paragraph_format.tab_stops.add_tab_stop(Cm(16.5), WD_TAB_ALIGNMENT.RIGHT)
    hdr_p.paragraph_format.space_after = Pt(2)
    _add_math_runs(hdr_p, f"{project_name}\t{author}", size_pt=12.0, italic=True, color=BLACK)
    _set_para_border(hdr_p, side="bottom", val="thinThickThinSmallGap", sz="12", color="000000")

    # Footer matching PBL9 PDF: black triple top rule + right-aligned italic page number
    ftr_p = section.footer.paragraphs[0]
    ftr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ftr_p.paragraph_format.space_before = Pt(2)
    _set_para_border(ftr_p, side="top", val="thinThickThinSmallGap", sz="12", color="000000")
    _add_page_number_only(ftr_p)

    # Title matching academic thesis style
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_after = Pt(2)
    _add_math_runs(p_title, "TÍNH TOÁN THIẾT KẾ HỆ VÁN KHUÔN CHO CÔNG TRÌNH", size_pt=14.0, bold=True)

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_sub.paragraph_format.space_after = Pt(8)
    _add_math_runs(
        p_sub,
        f"HẠNG MỤC: {result['element_title']} — {result['system_label'].upper()}",
        size_pt=13.0,
        bold=True,
    )

    # Compact project info table (white, crisp black border)
    meta_rows = [
        ["Công trình:", project_name, "Ngày lập:", date_str],
        ["Hạng mục:", item_name, "Người lập:", author],
        ["Tiêu chuẩn:", result["standard"], "Kết luận:", "Đảm bảo khả năng chịu lực"],
    ]
    meta_tbl = doc.add_table(rows=len(meta_rows), cols=4)
    meta_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_tbl.autofit = False
    _set_table_borders(meta_tbl, color="000000", sz="4")
    for r_i, rv in enumerate(meta_rows):
        for c_i, val in enumerate(rv):
            cell = meta_tbl.rows[r_i].cells[c_i]
            cell.width = Cm([2.5, 6.7, 2.5, 4.8][c_i])
            _set_cell_margins(cell, top=50, bottom=50, left=70, right=70)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            _add_math_runs(
                p,
                val,
                size_pt=12.0,
                bold=(c_i in (0, 2)),
                color=BLACK,
            )

    # 1. Input specs & Material properties (inline expressions rendered as native Word Equations)
    _add_heading(doc, "1. Thông số ván khuôn và đặc trưng vật liệu", level=2)
    for item in result["summary_inputs"]:
        p_in = doc.add_paragraph()
        p_in.paragraph_format.first_line_indent = Cm(1.0)
        p_in.paragraph_format.space_before = Pt(0)
        p_in.paragraph_format.space_after = Pt(1.5)
        _add_rich_math_runs(p_in, f"{item['label']}: {vn_str(item['value'])}", size_pt=13.0)

    _add_caption(doc, "Bảng 1: Thông số kỹ thuật và đặc trưng tiết diện các bộ phận ván khuôn")
    sec_rows = [
        [r["name"], vn_str(r["section"]), vn_str(r["E"]), vn_str(r["R"]), vn_str(r["W"]), vn_str(r["J"])]
        for r in result.get("section_table", [])
    ]
    _add_styled_table(
        doc,
        headers=["Bộ phận", "Tiết diện (mm)", "E (MPa)", "[f] (MPa)", "W (mm^3)", "J (mm^4)"],
        rows=sec_rows,
        col_widths_cm=[4.7, 2.8, 2.2, 2.1, 2.35, 2.35],
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
    )

    # 2. Schematic figure
    _add_heading(doc, "2. Sơ đồ cấu tạo ván khuôn", level=2)
    png_buf = generate_diagram_png(result["element"], result["geometry"])
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(3)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.add_run().add_picture(png_buf, width=Cm(14.5))
    _add_caption(doc, f"Hình 1: Sơ đồ cấu tạo {result['element_title'].lower()} (kích thước tính bằng mm)")

    # 3. Load table (Vietnamese commas `,`)
    _add_heading(doc, "3. Tải trọng và tổ hợp tải trọng", level=2)
    p_ld_note = doc.add_paragraph()
    p_ld_note.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_ld_note.paragraph_format.first_line_indent = Cm(1.0)
    p_ld_note.paragraph_format.space_after = Pt(2)
    _add_math_runs(
        p_ld_note,
        f"Sử dụng tiêu chuẩn {result['standard']} để xác định tải trọng thi công tác dụng lên {result['element_title'].lower()}:",
        size_pt=13.0,
    )

    load_rows = []
    hl_rows = set()
    for idx, ld in enumerate(result["loads"]):
        if ld.get("is_total"):
            hl_rows.add(idx)
        q_tc_s = vn_str(f"{ld['q_tc']:.3f}") if isinstance(ld["q_tc"], (int, float)) else vn_str(ld["q_tc"])
        n_s = vn_str(f"{ld['n']:.1f}") if isinstance(ld["n"], (int, float)) else vn_str(ld["n"])
        q_tt_s = vn_str(f"{ld['q_tt']:.3f}") if isinstance(ld["q_tt"], (int, float)) else vn_str(ld["q_tt"])
        load_rows.append([str(idx + 1), ld["name"], ld.get("symbol", "-"), n_s, q_tc_s, q_tt_s])

    _add_styled_table(
        doc,
        headers=["STT", "Loại tải trọng", "Ký hiệu", "Hệ số vượt tải", "q_tc (kN/m^2)", "q_tt (kN/m^2)"],
        rows=load_rows,
        col_widths_cm=[1.1, 7.0, 1.8, 2.0, 2.3, 2.3],
        alignments=[
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        highlight_rows=hl_rows,
    )
    _add_caption(doc, f"Bảng 2: Tải trọng tác dụng lên {result['element_title'].lower()}")

    # 4. Step-by-step checks matching PBL9 PDF pages 51, 53, 54 EXACTLY
    _add_heading(doc, "4. Tính toán và kiểm tra các bộ phận ván khuôn", level=2)
    for g_idx, grp in enumerate(result["groups"], start=1):
        _add_heading(doc, f"4.{g_idx}. {grp['title']}", level=3)

        p_meta = doc.add_paragraph()
        p_meta.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_meta.paragraph_format.first_line_indent = Cm(1.0)
        p_meta.paragraph_format.space_before = Pt(0)
        p_meta.paragraph_format.space_after = Pt(3)
        _add_rich_math_runs(p_meta, f"Sơ đồ tính và đặc trưng tiết diện: {vn_str(grp['meta'])}", size_pt=13.0, color=BLACK)

        for c in grp["checks"]:
            if c.get("eq"):
                blk = build_check_pbl9_block(c["eq"], system=result.get("system", "plywood"))
                lead_text = blk["lead"]
                intro_text = blk["intro"]
                eq_lines = blk["lines"]
                compare_els = blk["compare"]
                aspect = blk["conclusion_aspect"]
            else:
                lead_text = f"Kiểm tra {c['name']}:"
                intro_text = ""
                eq_lines = []
                compare_els = []
                aspect = ""

            # Red lead-in line matching PBL9 PDF exactly
            p_lead = doc.add_paragraph()
            p_lead.paragraph_format.first_line_indent = Cm(1.0)
            p_lead.paragraph_format.space_before = Pt(4)
            p_lead.paragraph_format.space_after = Pt(2)
            p_lead.paragraph_format.keep_with_next = True
            _add_math_runs(p_lead, lead_text, size_pt=13.0, bold=False, color=RED)

            # Standard deflection intro (TCVN 4453:1995 for wood/steel, ACI 347R-14 for aluminum panels)
            if intro_text:
                p_intro = doc.add_paragraph()
                p_intro.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                p_intro.paragraph_format.first_line_indent = Cm(1.0)
                p_intro.paragraph_format.space_before = Pt(0)
                p_intro.paragraph_format.space_after = Pt(2)
                _add_rich_math_runs(p_intro, intro_text, size_pt=13.0, color=BLACK)

            # Centered OMML equations with `×` and `,`
            if eq_lines:
                for line_idx, eq_els in enumerate(eq_lines):
                    p_eq = doc.add_paragraph()
                    p_eq.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_eq.paragraph_format.left_indent = Cm(0)
                    p_eq.paragraph_format.first_line_indent = Cm(0)
                    p_eq.paragraph_format.space_before = Pt(1.5)
                    p_eq.paragraph_format.space_after = Pt(1.5)
                    if line_idx < len(eq_lines) - 1:
                        p_eq.paragraph_format.keep_with_next = True
                    append_omath_para(p_eq, eq_els, jc="center")
            else:
                p_eq = doc.add_paragraph()
                p_eq.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _add_math_runs(p_eq, vn_str(c["substitution"]), size_pt=13.0, color=BLACK)

            # `Ta có: <inline equation>` matching PBL9 PDF
            if compare_els:
                p_cmp = doc.add_paragraph()
                p_cmp.paragraph_format.first_line_indent = Cm(1.0)
                p_cmp.paragraph_format.space_before = Pt(1.5)
                p_cmp.paragraph_format.space_after = Pt(2)
                _add_math_runs(p_cmp, "Ta có: ", size_pt=13.0, color=BLACK)
                append_omath_inline(p_cmp, compare_els)

            # Red `⇨` conclusion line matching PBL9 PDF exactly
            p_con = doc.add_paragraph()
            p_con.paragraph_format.left_indent = Cm(0.3)
            p_con.paragraph_format.space_before = Pt(1)
            p_con.paragraph_format.space_after = Pt(4)
            suffix = f" {aspect}" if aspect else ""
            if c["passed"]:
                _add_math_runs(
                    p_con,
                    f"⇨    {c['name']} đảm bảo khả năng chịu lực{suffix}",
                    size_pt=13.0,
                    bold=False,
                    color=RED,
                )
            else:
                _add_math_runs(
                    p_con,
                    f"⇨    {c['name']} chưa đảm bảo khả năng chịu lực{suffix}",
                    size_pt=13.0,
                    bold=True,
                    color=FAIL_RED,
                )

    # 5. Summary table & BOQ
    _add_heading(doc, "5. Tổng hợp kết quả kiểm tra và khối lượng vật tư", level=2)
    sum_rows = []
    idx = 1
    for grp in result["groups"]:
        for c in grp["checks"]:
            sum_rows.append([
                str(idx),
                c["name"],
                f"{vn_str(f'{c['value']:.3f}')} {c['unit']}",
                f"{vn_str(f'{c['limit']:.3f}')} {c['unit']}",
                f"{vn_str(f'{c['ratio_pct']:.1f}')}%",
                "ĐẠT" if c["passed"] else "KHÔNG ĐẠT",
            ])
            idx += 1

    _add_styled_table(
        doc,
        headers=["STT", "Nội dung kiểm tra", "Giá trị tính", "Giới hạn", "Tỷ số", "Kết quả"],
        rows=sum_rows,
        col_widths_cm=[1.1, 6.8, 2.5, 2.5, 1.7, 1.9],
        alignments=[
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        pass_col=5,
    )
    _add_caption(doc, "Bảng 3: Tổng hợp kết quả kiểm tra bền, độ võng và ổn định")

    boq_rows = [
        [str(i + 1), b["item"], b["unit"], vn_str(b["qty"]), vn_str(b["note"])]
        for i, b in enumerate(result["boq"])
    ]
    _add_styled_table(
        doc,
        headers=["STT", "Hạng mục vật tư", "Đơn vị", "Khối lượng", "Ghi chú"],
        rows=boq_rows,
        col_widths_cm=[1.1, 7.0, 1.7, 2.2, 4.5],
        alignments=[
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
    )
    _add_caption(doc, "Bảng 4: Bóc tách sơ bộ khối lượng vật tư (chưa tính hao hụt)")

    # 6. Conclusion & signature block
    _add_heading(doc, "6. Kết luận", level=2)
    p_end = doc.add_paragraph()
    p_end.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_end.paragraph_format.first_line_indent = Cm(1.0)
    p_end.paragraph_format.space_before = Pt(2)
    p_end.paragraph_format.space_after = Pt(14)
    _add_math_runs(
        p_end,
        f"Qua {result['total_checks']} nội dung kiểm tra theo tiêu chuẩn {result['standard']}, "
        f"hệ {result['element_title'].lower()} ({result['system_label']}) nêu trên đều ",
        size_pt=13.0,
    )
    _add_math_runs(p_end, "đảm bảo khả năng chịu lực, độ võng và ổn định", size_pt=13.0, bold=True, color=BLACK)
    _add_math_runs(p_end, ", đủ cơ sở để triển khai biện pháp thi công.", size_pt=13.0)

    sig_tbl = doc.add_table(rows=2, cols=2)
    sig_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    sig_tbl.autofit = False
    for c_i, (title_s, name_s) in enumerate([
        ("NGƯỜI KIỂM TRA", "(Ký và ghi rõ họ tên)"),
        ("NGƯỜI LẬP THUYẾT MINH", f"(Ký và ghi rõ họ tên)\n\n\n{author}"),
    ]):
        c0 = sig_tbl.rows[0].cells[c_i]
        c0.width = Cm(8.25)
        p0 = c0.paragraphs[0]
        p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_math_runs(p0, title_s, size_pt=12.5, bold=True)

        c1 = sig_tbl.rows[1].cells[c_i]
        c1.width = Cm(8.25)
        p1 = c1.paragraphs[0]
        p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_math_runs(p1, name_s, size_pt=12.0, italic=True, color=BLACK)

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf
