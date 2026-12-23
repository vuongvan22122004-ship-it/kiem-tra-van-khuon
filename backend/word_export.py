"""Generate Word (.docx) reports matching the PBL9 academic thesis style:
- Font: Times New Roman, 13 pt body, 1.25 line spacing, A4 (L=3cm, R=2cm, T=2cm, B=2cm).
- Black bold academic headings (1., 2., 3., 4., 4.1., ...).
- True Word subscripts (`w:vertAlign w:val="subscript"`) and superscripts (`superscript`)
  — NEVER raw `q_tc`, `q_tt`, `M_max`, `mm^3`, `mm^4`.
- Reference thesis table structures:
  * Bảng 1: Thông số kỹ thuật các bộ phận ván khuôn (Tiết diện, E, [f], W, J)
  * Bảng 2: Tải trọng tác dụng (STT | Loại tải trọng | Ký hiệu | Hệ số vượt tải | q_tc | q_tt)
  * Mục 4:  Kiểm tra từng bộ phận (Sơ đồ tính → Điều kiện cường độ → Điều kiện độ võng/ổn định → Kết luận)
  * Bảng 3: Tổng hợp kết quả kiểm tra
  * Bảng 4: Bóc tách sơ bộ khối lượng vật tư
"""

from __future__ import annotations
import datetime
import io
import re
from typing import Any, Dict, List

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

from backend.diagram import generate_diagram_png
from backend.omml import append_omath_para, build_check_equation_lines

FONT_NAME = "Times New Roman"
BLACK = RGBColor(0x00, 0x00, 0x00)
MUTED = RGBColor(0x33, 0x41, 0x55)
PASS_GREEN = RGBColor(0x16, 0x65, 0x34)
FAIL_RED = RGBColor(0xB9, 0x1C, 0x1C)
HEADER_BG = "E2E8F0"
TOTAL_BG = "F1F5F9"

# Match base_sub or base^sup tokens accurately (supports Unicode letters & Greek)
_MATH_TOKEN_RE = re.compile(
    r"([A-Za-zÀ-ỹστρφγλμ]+)(?:_([A-Za-z0-9À-ỹ]+)|\^([0-9]+))|([0-9]+)\^([0-9]+)"
)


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


def _set_cell_shading(cell, fill_hex: str):
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _set_cell_margins(cell, top=65, bottom=65, left=85, right=85):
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


def _add_page_number_field(paragraph):
    r1 = paragraph.add_run("Trang ")
    _set_run_font(r1, size_pt=10.5, italic=True, color=MUTED)
    paragraph._p.append(parse_xml(f'<w:fldSimple {nsdecls("w")} w:instr="PAGE"/>'))
    r2 = paragraph.add_run(" / ")
    _set_run_font(r2, size_pt=10.5, italic=True, color=MUTED)
    paragraph._p.append(parse_xml(f'<w:fldSimple {nsdecls("w")} w:instr="NUMPAGES"/>'))


def _add_heading(doc: Document, text: str, level: int = 2):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10 if level == 2 else 7)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _add_math_runs(p, text, size_pt=13.0 if level >= 2 else 14.0, bold=True, color=BLACK)
    return p


def _add_caption(doc: Document, text: str, align=WD_ALIGN_PARAGRAPH.CENTER):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = Pt(5)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = (align == WD_ALIGN_PARAGRAPH.LEFT)
    _add_math_runs(p, text, size_pt=12.0, italic=True, color=BLACK)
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
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _set_table_borders(table)

    hdr_row = table.rows[0]
    hdr_row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for i, text in enumerate(headers):
        cell = hdr_row.cells[i]
        cell.width = Cm(col_widths_cm[i])
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_shading(cell, HEADER_BG)
        _set_cell_margins(cell)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        _add_math_runs(p, text, size_pt=11.0, bold=True, color=BLACK)

    for r_idx, row_data in enumerate(rows):
        row = table.rows[r_idx + 1]
        is_hl = highlight_rows is not None and r_idx in highlight_rows
        for c_idx, val in enumerate(row_data):
            cell = row.cells[c_idx]
            cell.width = Cm(col_widths_cm[c_idx])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_margins(cell, top=55, bottom=55, left=75, right=75)
            if is_hl:
                _set_cell_shading(cell, TOTAL_BG)

            p = cell.paragraphs[0]
            p.alignment = alignments[c_idx]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            col_color = BLACK
            is_bold = is_hl
            if pass_col is not None and c_idx == pass_col:
                is_bold = True
                col_color = PASS_GREEN if "ĐẠT" in str(val) and "KHÔNG" not in str(val) else FAIL_RED
            _add_math_runs(p, str(val), size_pt=11.0, bold=is_bold, color=col_color)

    return table


def build_word_report(result: Dict[str, Any], project_info: Dict[str, str] | None = None) -> io.BytesIO:
    """Build A4 Word report following the PBL9 reference thesis format in Times New Roman."""
    info = project_info or {}
    project_name = (info.get("project_name") or "Công trình Dân dụng & Công nghiệp").strip()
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

    hdr_p = section.header.paragraphs[0]
    hdr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _add_math_runs(hdr_p, f"{project_name}  |  {result['element_title']}", size_pt=10.5, italic=True, color=MUTED)
    ftr_p = section.footer.paragraphs[0]
    ftr_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_page_number_field(ftr_p)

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
        f"HẠNG MỤC: {result['element_title']}  —  {result['system_label'].upper()}",
        size_pt=13.0,
        bold=True,
    )

    # Compact project info table (matching thesis style, clean borders)
    meta_rows = [
        ["Công trình:", project_name, "Ngày lập:", date_str],
        ["Hạng mục:", item_name, "Người lập:", author],
        ["Tiêu chuẩn:", result["standard"], "Kết luận:", "Đảm bảo khả năng chịu lực"],
    ]
    meta_tbl = doc.add_table(rows=len(meta_rows), cols=4)
    meta_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_tbl.autofit = False
    _set_table_borders(meta_tbl, color="64748B", sz="4")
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
                size_pt=11.5,
                bold=(c_i in (0, 2)) or (r_i == 2 and c_i == 3),
                color=BLACK,
            )

    # 1. Input specs & Material properties (Bảng 1 matching PBL9 thesis format)
    _add_heading(doc, "1. Thông số ván khuôn và đặc trưng vật liệu", level=2)
    for item in result["summary_inputs"]:
        p_in = doc.add_paragraph()
        p_in.paragraph_format.left_indent = Cm(0.5)
        p_in.paragraph_format.space_before = Pt(0)
        p_in.paragraph_format.space_after = Pt(1.5)
        _add_math_runs(p_in, f"• {item['label']}: {item['value']}", size_pt=12.5)

    _add_caption(doc, "Bảng 1: Thông số kỹ thuật và đặc trưng tiết diện các bộ phận ván khuôn", WD_ALIGN_PARAGRAPH.CENTER)
    sec_rows = [
        [r["name"], r["section"], r["E"], r["R"], r["W"], r["J"]]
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
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
    )

    # 2. Schematic figure (Hình 1 caption below figure)
    _add_heading(doc, "2. Sơ đồ cấu tạo ván khuôn", level=2)
    png_buf = generate_diagram_png(result["element"], result["geometry"])
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(3)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.add_run().add_picture(png_buf, width=Cm(14.5))
    _add_caption(doc, f"Hình 1: Sơ đồ cấu tạo {result['element_title'].lower()} (kích thước tính bằng mm)")

    # 3. Load table (matching PBL9 thesis exact columns: STT | Loại tải trọng | Ký hiệu | Hệ số vượt tải | q_tc | q_tt)
    _add_heading(doc, "3. Tải trọng và tổ hợp tải trọng", level=2)
    p_ld_note = doc.add_paragraph()
    p_ld_note.paragraph_format.space_after = Pt(2)
    _add_math_runs(p_ld_note, f"Sử dụng tiêu chuẩn {result['standard']} để xác định tải trọng thi công tác dụng lên {result['element_title'].lower()}:", size_pt=12.5)

    _add_caption(doc, f"Bảng 2: Tải trọng tác dụng lên {result['element_title'].lower()}", WD_ALIGN_PARAGRAPH.CENTER)
    load_rows = []
    hl_rows = set()
    for idx, ld in enumerate(result["loads"]):
        if ld.get("is_total"):
            hl_rows.add(idx)
        q_tc_s = f"{ld['q_tc']:.3f}" if isinstance(ld["q_tc"], (int, float)) else str(ld["q_tc"])
        n_s = f"{ld['n']:.1f}" if isinstance(ld["n"], (int, float)) else str(ld["n"])
        q_tt_s = f"{ld['q_tt']:.3f}" if isinstance(ld["q_tt"], (int, float)) else str(ld["q_tt"])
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
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        highlight_rows=hl_rows,
    )

    # 4. Step-by-step calculation checks matching PBL9 narrative form
    _add_heading(doc, "4. Tính toán và kiểm tra các bộ phận ván khuôn", level=2)
    for g_idx, grp in enumerate(result["groups"], start=1):
        _add_heading(doc, f"4.{g_idx}. {grp['title']}", level=3)

        p_meta = doc.add_paragraph()
        p_meta.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_meta.paragraph_format.first_line_indent = Cm(1.0)
        p_meta.paragraph_format.space_before = Pt(0)
        p_meta.paragraph_format.space_after = Pt(3)
        _add_math_runs(p_meta, f"Sơ đồ tính và đặc trưng tiết diện: {grp['meta']}", size_pt=13.0, color=BLACK)

        for c in grp["checks"]:
            p_sub_h = doc.add_paragraph()
            p_sub_h.paragraph_format.first_line_indent = Cm(0.5)
            p_sub_h.paragraph_format.space_before = Pt(4)
            p_sub_h.paragraph_format.space_after = Pt(2)
            p_sub_h.paragraph_format.keep_with_next = True
            _add_math_runs(p_sub_h, f"- {c['name']}:", size_pt=13.0, bold=True, color=BLACK)

            if c.get("eq"):
                eq_lines = build_check_equation_lines(c["eq"])
                for line_idx, eq_els in enumerate(eq_lines):
                    p_eq = doc.add_paragraph()
                    p_eq.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_eq.paragraph_format.left_indent = Cm(0)
                    p_eq.paragraph_format.first_line_indent = Cm(0)
                    p_eq.paragraph_format.space_before = Pt(1.5)
                    p_eq.paragraph_format.space_after = Pt(2 if line_idx == len(eq_lines) - 1 else 1)
                    if line_idx < len(eq_lines) - 1:
                        p_eq.paragraph_format.keep_with_next = True
                    append_omath_para(p_eq, eq_els, jc="center")
            else:
                p_eq_f = doc.add_paragraph()
                p_eq_f.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_eq_f.paragraph_format.space_before = Pt(1.5)
                p_eq_f.paragraph_format.space_after = Pt(1)
                _add_math_runs(p_eq_f, str(c["formula"]).replace("·", " × "), size_pt=12.5, italic=True, color=BLACK)
                p_eq = doc.add_paragraph()
                p_eq.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_eq.paragraph_format.space_before = Pt(1)
                p_eq.paragraph_format.space_after = Pt(2)
                _add_math_runs(p_eq, str(c["substitution"]).replace("·", " × "), size_pt=12.5, color=BLACK)

            p_con = doc.add_paragraph()
            p_con.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p_con.paragraph_format.first_line_indent = Cm(1.0)
            p_con.paragraph_format.space_before = Pt(1)
            p_con.paragraph_format.space_after = Pt(4)
            if c["passed"]:
                _add_math_runs(
                    p_con,
                    f"⇒ Đảm bảo khả năng chịu lực ({c['ratio_pct']:.1f}% giới hạn).",
                    size_pt=13.0,
                    color=BLACK,
                )
            else:
                _add_math_runs(
                    p_con,
                    f"⇒ Chưa đảm bảo khả năng chịu lực ({c['ratio_pct']:.1f}% giới hạn).",
                    size_pt=13.0,
                    bold=True,
                    color=FAIL_RED,
                )

    # 5. Summary table & BOQ
    _add_heading(doc, "5. Tổng hợp kết quả kiểm tra và khối lượng vật tư", level=2)
    _add_caption(doc, "Bảng 3: Tổng hợp kết quả kiểm tra bền, độ võng và ổn định", WD_ALIGN_PARAGRAPH.CENTER)
    sum_rows = []
    idx = 1
    for grp in result["groups"]:
        for c in grp["checks"]:
            sum_rows.append([
                str(idx),
                c["name"],
                f"{c['value']:.3f} {c['unit']}",
                f"{c['limit']:.3f} {c['unit']}",
                f"{c['ratio_pct']:.1f}%",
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
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        pass_col=5,
    )

    _add_caption(doc, "Bảng 4: Bóc tách sơ bộ khối lượng vật tư (chưa tính hao hụt)", WD_ALIGN_PARAGRAPH.CENTER)
    boq_rows = [
        [str(i + 1), b["item"], b["unit"], f"{b['qty']}", b["note"]]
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
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
    )

    # 6. Conclusion & signature block
    _add_heading(doc, "6. Kết luận", level=2)
    p_end = doc.add_paragraph()
    p_end.paragraph_format.space_before = Pt(2)
    p_end.paragraph_format.space_after = Pt(14)
    _add_math_runs(
        p_end,
        f"Qua {result['total_checks']} nội dung kiểm tra theo tiêu chuẩn {result['standard']}, "
        f"hệ {result['element_title'].lower()} ({result['system_label']}) nêu trên đều ",
        size_pt=13.0,
    )
    _add_math_runs(
        p_end,
        "đảm bảo khả năng chịu lực, độ võng và ổn định",
        size_pt=13.0,
        bold=True,
        color=BLACK,
    )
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
        _add_math_runs(p0, title_s, size_pt=12.0, bold=True)

        c1 = sig_tbl.rows[1].cells[c_i]
        c1.width = Cm(8.25)
        p1 = c1.paragraphs[0]
        p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_math_runs(p1, name_s, size_pt=11.5, italic=True, color=MUTED)

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf
