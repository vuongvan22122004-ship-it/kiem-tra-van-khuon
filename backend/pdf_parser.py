"""Structural PDF Drawing Parser using PyMuPDF (fitz).

Extracts structural element labels & dimensions (Sàn, Dầm, Cột, Vách) from CAD/Revit
vector PDF drawings and renders page 1 to PNG (base64) for instant preview in the web UI.
"""

from __future__ import annotations
import base64
import re
from typing import Any, Dict, List, Set, Tuple

import fitz  # PyMuPDF

# Vietnamese civil engineering structural tag patterns
_RE_STORY_H = re.compile(
    r"(?:chi[eề]u\s*cao\s*t[aầ]ng|h[_\s]*t[aầ]ng)\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*(mm|m)?",
    re.IGNORECASE,
)
_RE_BEAM = re.compile(
    r"\b((?:D[A-Z0-9]*|B\d+|D[AẦ]M)\s*[-:]?\s*(?:\d{1,3})?)\s*[\(\s:-]*(\d{3,4})\s*[xX×]\s*(\d{3,4})\s*(mm)?\)?",
    re.IGNORECASE,
)
_RE_COL = re.compile(
    r"\b((?:C[A-Z0-9]*|K\d+|C[OỘ]T)\s*[-:]?\s*(?:\d{1,3})?)\s*[\(\s:-]*(\d{3,4})\s*[xX×]\s*(\d{3,4})\s*(mm)?\)?",
    re.IGNORECASE,
)
_RE_SLAB = re.compile(
    r"(?:\b(?:h[_\s]*s|s[aà]n\s*d[aà]y|d[aà]y\s*s[aà]n)\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*(mm|m)?|\bS\d+\s*\(\s*h\s*=\s*(\d{2,3})\s*\))",
    re.IGNORECASE,
)
_RE_WALL = re.compile(
    r"\b((?:V[A-Z0-9]*|W\d+|V[AÁ]CH)\s*(?:d[aà]y)?)\s*[\(\s:-]*(\d{3})\s*[xX×]\s*(\d{3,5})\s*(mm)?\)?",
    re.IGNORECASE,
)


def _to_float(s: str) -> float:
    return float(s.replace(",", "."))


def _sanity_mm(val: float, lo: float, hi: float) -> bool:
    return lo <= val <= hi


def parse_structural_pdf(pdf_bytes: bytes, filename: str = "ban_ve.pdf") -> Dict[str, Any]:
    """Parse structural PDF bytes and return preview PNG + detected formwork candidates."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        page_count = len(doc)
        if page_count == 0:
            raise ValueError("File PDF không có trang nào.")

        # Render page 1 preview (~1000 px wide)
        page0 = doc[0]
        scale = min(2.0, max(0.8, 1000.0 / max(page0.rect.width, 1.0)))
        pix = page0.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        preview_b64 = "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii")

        # Extract text from up to 15 pages
        max_pages = min(page_count, 15)
        full_text = "\n".join(doc[i].get_text("text") or "" for i in range(max_pages))
        has_text = len(full_text.strip()) >= 20

        # Detect story height if mentioned
        story_h = 3600.0
        mh = _RE_STORY_H.search(full_text)
        if mh:
            raw_h = _to_float(mh.group(1))
            unit_h = (mh.group(2) or "").lower()
            if unit_h == "m" or raw_h < 20:
                raw_h *= 1000.0
            if _sanity_mm(raw_h, 2200, 9000):
                story_h = round(raw_h)

        candidates: List[Dict[str, Any]] = []
        seen: Set[Tuple[str, Tuple[float, ...]]] = set()

        def add_cand(elem: str, label: str, dims: Dict[str, float], desc: str, key_vals: Tuple[float, ...]):
            key = (elem, key_vals)
            if key in seen or len(candidates) >= 24:
                return
            seen.add(key)
            candidates.append({
                "element": elem,
                "label": label.strip(),
                "dims": dims,
                "description": desc,
            })

        if has_text:
            # 1. Slabs (h_s)
            for m in _RE_SLAB.finditer(full_text):
                raw_s = m.group(1) or m.group(3)
                if not raw_s:
                    continue
                val = _to_float(raw_s)
                unit = (m.group(2) or "").lower()
                if unit == "m" or val < 5:
                    val *= 1000.0
                if _sanity_mm(val, 70, 450):
                    val_r = round(val)
                    add_cand(
                        "slab",
                        f"Sàn dày {val_r} mm",
                        {"h_s": val_r, "H_tang": story_h},
                        f"h_s = {val_r} mm (H_tầng = {story_h:.0f} mm)",
                        (val_r,),
                    )

            # 2. Beams (b_d × h_d)
            for m in _RE_BEAM.finditer(full_text):
                tag = m.group(1).strip()
                b = float(m.group(2))
                h = float(m.group(3))
                # Typical beam dimensions: width 150-800, height 300-1800, usually h >= b
                if _sanity_mm(b, 150, 900) and _sanity_mm(h, 300, 2000) and h >= b:
                    if tag.upper() in ("D", "DB", "DX"):
                        tag = "Dầm"
                    add_cand(
                        "beam",
                        f"{tag} ({b:.0f}×{h:.0f})",
                        {"b_d": b, "h_d": h, "H_tang": story_h},
                        f"Tiết diện b_d × h_d = {b:.0f} × {h:.0f} mm",
                        (b, h),
                    )

            # 3. Columns (b_c × h_c)
            for m in _RE_COL.finditer(full_text):
                tag = m.group(1).strip()
                b = float(m.group(2))
                h = float(m.group(3))
                if _sanity_mm(b, 200, 1800) and _sanity_mm(h, 200, 1800):
                    if tag.upper() == "C":
                        tag = "Cột"
                    add_cand(
                        "column",
                        f"{tag} ({b:.0f}×{h:.0f})",
                        {"b_c": b, "h_c": h, "H_c": story_h},
                        f"Tiết diện b_c × h_c = {b:.0f} × {h:.0f} mm, H_c = {story_h:.0f} mm",
                        (b, h),
                    )

            # 4. Walls (t_w × L_w)
            for m in _RE_WALL.finditer(full_text):
                tag = m.group(1).strip()
                tw = float(m.group(2))
                lw = float(m.group(3))
                if _sanity_mm(tw, 150, 800) and _sanity_mm(lw, 1000, 15000):
                    add_cand(
                        "wall",
                        f"{tag} ({tw:.0f}×{lw:.0f})",
                        {"t_w": tw, "L_w": lw, "H_w": story_h},
                        f"t_w = {tw:.0f} mm, L_w = {lw:.0f} mm, H_w = {story_h:.0f} mm",
                        (tw, lw),
                    )

        if not has_text:
            message = (
                "File PDF này là ảnh scan (không có dữ liệu chữ vector). "
                "Vui lòng xem bản vẽ bên trái và nhập kích thước thủ công vào bảng tính."
            )
        elif not candidates:
            message = (
                "Đã đọc văn bản PDF nhưng chưa nhận diện được ký hiệu tiết diện (VD: D1 300x600, C1 400x600, hs=120). "
                "Bạn có thể xem trực tiếp bản vẽ bên trái để nhập kích thước nhanh."
            )
        else:
            message = f"Đã quét {max_pages}/{page_count} trang và tìm thấy {len(candidates)} cấu kiện tiềm năng — nhấn 'Áp dụng' để kiểm tra & xuất Revit."

        return {
            "filename": filename,
            "page_count": page_count,
            "has_text": has_text,
            "preview_b64": preview_b64,
            "story_height_mm": story_h,
            "candidates": candidates,
            "message": message,
        }
    finally:
        doc.close()
