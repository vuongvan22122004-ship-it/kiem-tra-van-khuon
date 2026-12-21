"""Generate clean engineering cross-section diagrams (PNG) for Word reports.

Supports both Traditional (wood/steel) and Aluminum (GETO 6061-T6) colorways.
Uses ASCII labels (l1, l2, l3, hs, bd, ...) to guarantee zero missing glyphs in Arial/Times New Roman.
"""

from __future__ import annotations
import io
from typing import Any, Dict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

plt.rcParams["font.sans-serif"] = ["Times New Roman", "Arial", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

NAVY = "#0F172A"
BLUE = "#2563EB"
CONCRETE = "#E2E8F0"
CONCRETE_EDGE = "#64748B"
PROP_COLOR = "#334155"
TIE_COLOR = "#DC2626"
DIM_COLOR = "#1E40AF"


def _palette(geom: Dict[str, Any]):
    if geom.get("system") == "aluminum":
        return {"panel_fill": "#CBD5E1", "panel_edge": "#475569", "joist_fill": "#93C5FD", "joist_edge": "#1D4ED8", "beam_fill": "#BFDBFE", "beam_edge": "#1E40AF", "label_panel": "#334155"}
    if geom.get("system") == "steel":
        return {"panel_fill": "#94A3B8", "panel_edge": "#1E293B", "joist_fill": "#BFDBFE", "joist_edge": "#1D4ED8", "beam_fill": "#BFDBFE", "beam_edge": "#1E40AF", "label_panel": "#1E293B"}
    return {"panel_fill": "#FDE68A", "panel_edge": "#D97706", "joist_fill": "#99F6E4", "joist_edge": "#0F766E", "beam_fill": "#BFDBFE", "beam_edge": "#2563EB", "label_panel": "#92400E"}


def _dim_h(ax, x1: float, x2: float, y: float, text: str, tick: float = 0.20):
    ax.annotate("", xy=(x1, y), xytext=(x2, y), arrowprops=dict(arrowstyle="<->", color=DIM_COLOR, lw=1.0))
    ax.plot([x1, x1], [y - tick, y + tick], color=DIM_COLOR, lw=0.8)
    ax.plot([x2, x2], [y - tick, y + tick], color=DIM_COLOR, lw=0.8)
    ax.text((x1 + x2) / 2, y + 0.14, text, color=DIM_COLOR, fontsize=9, ha="center", va="bottom", fontweight="bold")


def _dim_v(ax, y1: float, y2: float, x: float, text: str, tick: float = 0.20):
    ax.annotate("", xy=(x, y1), xytext=(x, y2), arrowprops=dict(arrowstyle="<->", color=DIM_COLOR, lw=1.0))
    ax.plot([x - tick, x + tick], [y1, y1], color=DIM_COLOR, lw=0.8)
    ax.plot([x - tick, x + tick], [y2, y2], color=DIM_COLOR, lw=0.8)
    ax.text(x + 0.18, (y1 + y2) / 2, text, color=DIM_COLOR, fontsize=9, ha="left", va="center", fontweight="bold")


def _draw_slab(ax, geom: Dict[str, Any], pal: Dict[str, str]):
    ax.set_xlim(-1.2, 11.4)
    ax.set_ylim(-0.8, 6.2)
    sys_name = geom.get("system", "plywood")
    sys_txt = "NHÔM GETO" if sys_name == "aluminum" else ("THÉP ĐỊNH HÌNH — 1 LỚP XÀ GỒ" if sys_name == "steel" else "GỖ PHỦ PHIM — 2 LỚP XÀ GỒ")
    ax.set_title(f"SƠ ĐỒ CẤU TẠO VÁN KHUÔN SÀN ({sys_txt})", fontsize=10.5, fontweight="bold", color=NAVY, pad=10)

    ax.add_patch(patches.Rectangle((0.5, 4.1), 9.0, 1.15, facecolor=CONCRETE, edgecolor=CONCRETE_EDGE, lw=1.4, hatch="///"))
    ax.text(5.0, 4.68, f"Bê tông sàn tươi  hs = {geom['h_s']:.0f} mm", fontsize=9.5, ha="center", va="center", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.88))

    if sys_name == "steel":
        ax.add_patch(patches.Rectangle((0.5, 3.65), 9.0, 0.45, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.3))
        ax.text(0.5, 5.55, f"Tấm thép định hình: {geom['panel_name']}", fontsize=8.8, color=pal["label_panel"], fontweight="bold")
        ax.add_patch(patches.Rectangle((0.4, 2.75), 9.2, 0.90, facecolor=pal["beam_fill"], edgecolor=pal["beam_edge"], lw=1.3))
        ax.text(5.0, 3.20, f"Xà gồ đỡ (1 lớp): {geom['j2_name']}", fontsize=8.8, ha="center", va="center", color=NAVY, fontweight="bold")
    else:
        ax.add_patch(patches.Rectangle((0.5, 3.85), 9.0, 0.25, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))
        ax.text(0.5, 5.55, f"Mặt ván: {geom['panel_name']}", fontsize=8.8, color=pal["label_panel"], fontweight="bold")
        for x in [1.0, 2.6, 4.2, 5.8, 7.4, 9.0]:
            ax.add_patch(patches.Rectangle((x - 0.16, 3.45), 0.32, 0.40, facecolor=pal["joist_fill"], edgecolor=pal["joist_edge"], lw=1.2))
        ax.text(9.5, 5.55, f"Sườn/Xà gồ 1: {geom['j1_name']}", fontsize=8.8, color=pal["joist_edge"], fontweight="bold", ha="right")
        ax.add_patch(patches.Rectangle((0.4, 2.75), 9.2, 0.70, facecolor=pal["beam_fill"], edgecolor=pal["beam_edge"], lw=1.3))
        ax.text(5.0, 3.10, f"Khung/Xà gồ 2: {geom['j2_name']}", fontsize=8.8, ha="center", va="center", color=NAVY, fontweight="bold")

    for px in [1.8, 5.0, 8.2]:
        ax.add_patch(patches.Rectangle((px - 0.10, 0.45), 0.20, 2.30, facecolor="#CBD5E1", edgecolor=PROP_COLOR, lw=1.2))
        ax.add_patch(patches.Rectangle((px - 0.35, 2.60), 0.70, 0.15, facecolor=PROP_COLOR, edgecolor=PROP_COLOR))
        ax.add_patch(patches.Rectangle((px - 0.35, 0.32), 0.70, 0.13, facecolor=PROP_COLOR, edgecolor=PROP_COLOR))
    ax.plot([1.8, 8.2], [1.45, 1.45], color=PROP_COLOR, lw=1.2, ls="--")
    ax.plot([0.2, 9.8], [0.32, 0.32], color="#0F172A", lw=1.8)
    ax.text(5.0, -0.08, f"Cột chống: {geom['prop_name']}  (lưới {geom['l2']:.0f} × {geom['l3']:.0f} mm)",
            fontsize=8.8, ha="center", color=PROP_COLOR, fontweight="bold")

    _dim_h(ax, 2.6, 4.2, 2.15, f"l1 = {geom['l1']:.0f} mm", tick=0.18)
    _dim_h(ax, 1.8, 5.0, 0.85, f"l3 = {geom['l3']:.0f} mm", tick=0.18)
    _dim_h(ax, 5.0, 8.2, 0.85, f"l3 = {geom['l3']:.0f} mm", tick=0.18)
    _dim_v(ax, 4.1, 5.25, 9.75, f"hs={geom['h_s']:.0f}")


def _draw_beam(ax, geom: Dict[str, Any], pal: Dict[str, str]):
    ax.set_xlim(-0.8, 10.6)
    ax.set_ylim(-0.6, 6.4)
    sys_txt = "NHÔM GETO" if geom.get("system") == "aluminum" else "TRUYỀN THỐNG"
    ax.set_title(f"SƠ ĐỒ MẶT CẮT VÁN KHUÔN DẦM ({sys_txt})", fontsize=11, fontweight="bold", color=NAVY, pad=10)

    ax.add_patch(patches.Rectangle((0.6, 4.35), 2.9, 0.85, facecolor=CONCRETE, edgecolor=CONCRETE_EDGE, lw=1.2, hatch="///"))
    ax.add_patch(patches.Rectangle((6.3, 4.35), 2.9, 0.85, facecolor=CONCRETE, edgecolor=CONCRETE_EDGE, lw=1.2, hatch="///"))
    ax.add_patch(patches.Rectangle((3.5, 2.55), 2.8, 2.65, facecolor=CONCRETE, edgecolor=CONCRETE_EDGE, lw=1.5, hatch="///"))
    ax.text(4.9, 3.88, f"Dầm BTCT\n{geom['b_d']:.0f} × {geom['h_d']:.0f} mm", fontsize=9.2, ha="center", va="center",
            fontweight="bold", bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.88))

    ax.add_patch(patches.Rectangle((3.28, 2.33), 3.24, 0.22, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))
    ax.add_patch(patches.Rectangle((3.28, 2.55), 0.22, 1.80, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))
    ax.add_patch(patches.Rectangle((6.30, 2.55), 0.22, 1.80, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))
    ax.add_patch(patches.Rectangle((0.6, 4.15), 2.9, 0.20, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.0))
    ax.add_patch(patches.Rectangle((6.3, 4.15), 2.9, 0.20, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.0))

    ax.add_patch(patches.Rectangle((3.00, 2.40), 0.28, 1.80, facecolor=pal["joist_fill"], edgecolor=pal["joist_edge"], lw=1.1))
    ax.add_patch(patches.Rectangle((6.52, 2.40), 0.28, 1.80, facecolor=pal["joist_fill"], edgecolor=pal["joist_edge"], lw=1.1))
    ax.plot([3.00, 2.15], [3.65, 1.95], color=pal["joist_edge"], lw=2.0)
    ax.plot([6.80, 7.65], [3.65, 1.95], color=pal["joist_edge"], lw=2.0)

    n_j = int(geom.get("n_joists", 2))
    j_xs = [4.9] if n_j == 1 else [3.75 + i * (2.3 / max(1, n_j - 1)) for i in range(n_j)]
    for jx in j_xs:
        ax.add_patch(patches.Rectangle((jx - 0.18, 1.80), 0.36, 0.53, facecolor=pal["beam_fill"], edgecolor=pal["beam_edge"], lw=1.2))
    ax.add_patch(patches.Rectangle((1.9, 1.50), 6.0, 0.30, facecolor="#E0E7FF", edgecolor=NAVY, lw=1.2))

    n_p = int(geom.get("n_props", 1))
    p_xs = [4.9] if n_p == 1 else [3.4 + i * (3.0 / max(1, n_p - 1)) for i in range(n_p)]
    for px in p_xs:
        ax.add_patch(patches.Rectangle((px - 0.11, 0.35), 0.22, 1.15, facecolor="#CBD5E1", edgecolor=PROP_COLOR, lw=1.2))
        ax.add_patch(patches.Rectangle((px - 0.35, 0.22), 0.70, 0.13, facecolor=PROP_COLOR, edgecolor=PROP_COLOR))
    ax.plot([0.5, 9.3], [0.22, 0.22], color="#0F172A", lw=1.8)

    _dim_h(ax, 3.5, 6.3, 5.55, f"bd = {geom['b_d']:.0f} mm", tick=0.18)
    _dim_v(ax, 2.55, 5.20, 7.25, f"hd={geom['h_d']:.0f}")
    _dim_v(ax, 4.35, 5.20, 9.35, f"hs={geom['h_s']:.0f}")
    ax.text(4.9, -0.18, f"{geom['joist_name']} | Chống: {geom['prop_name']} (l2={geom['l2']:.0f} mm)",
            fontsize=8.8, ha="center", color=NAVY, fontweight="bold")


def _draw_column(ax, geom: Dict[str, Any], pal: Dict[str, str]):
    ax.set_xlim(-0.8, 10.2)
    ax.set_ylim(-0.6, 6.4)
    sys_txt = "NHÔM GETO" if geom.get("system") == "aluminum" else "TRUYỀN THỐNG"
    ax.set_title(f"MẶT BẰNG VÁN KHUÔN & GÔNG CỘT ({sys_txt})", fontsize=11, fontweight="bold", color=NAVY, pad=10)

    cw, ch = 4.2, 3.2
    x0, y0 = 2.6, 1.55
    ax.add_patch(patches.Rectangle((x0, y0), cw, ch, facecolor=CONCRETE, edgecolor=CONCRETE_EDGE, lw=1.6, hatch="///"))
    ax.text(x0 + cw / 2, y0 + ch / 2, f"Cột BTCT\n{geom['b_c']:.0f} × {geom['h_c']:.0f} mm",
            fontsize=10, ha="center", va="center", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.88))

    pt = 0.22
    ax.add_patch(patches.Rectangle((x0 - pt, y0 - pt), cw + 2 * pt, pt, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))
    ax.add_patch(patches.Rectangle((x0 - pt, y0 + ch), cw + 2 * pt, pt, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))
    ax.add_patch(patches.Rectangle((x0 - pt, y0), pt, ch, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))
    ax.add_patch(patches.Rectangle((x0 + cw, y0), pt, ch, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))

    rt = 0.26
    for i in range(4):
        rx = x0 + 0.15 + i * (cw - 0.30) / 3 - rt / 2
        ax.add_patch(patches.Rectangle((rx, y0 + ch + pt), rt, rt, facecolor=pal["joist_fill"], edgecolor=pal["joist_edge"], lw=1.0))
        ax.add_patch(patches.Rectangle((rx, y0 - pt - rt), rt, rt, facecolor=pal["joist_fill"], edgecolor=pal["joist_edge"], lw=1.0))
    for i in range(3):
        ry = y0 + 0.2 + i * (ch - 0.4) / 2 - rt / 2
        ax.add_patch(patches.Rectangle((x0 - pt - rt, ry), rt, rt, facecolor=pal["joist_fill"], edgecolor=pal["joist_edge"], lw=1.0))
        ax.add_patch(patches.Rectangle((x0 + cw + pt, ry), rt, rt, facecolor=pal["joist_fill"], edgecolor=pal["joist_edge"], lw=1.0))

    ct = 0.32
    ox, oy, ow, oh = x0 - pt - rt, y0 - pt - rt, cw + 2 * (pt + rt), ch + 2 * (pt + rt)
    ax.add_patch(patches.Rectangle((ox - 0.5, oy - ct), ow + 1.0, ct, facecolor=pal["beam_fill"], edgecolor=pal["beam_edge"], lw=1.3))
    ax.add_patch(patches.Rectangle((ox - 0.5, oy + oh), ow + 1.0, ct, facecolor=pal["beam_fill"], edgecolor=pal["beam_edge"], lw=1.3))
    ax.add_patch(patches.Rectangle((ox - ct, oy - 0.5), ct, oh + 1.0, facecolor=pal["beam_fill"], edgecolor=pal["beam_edge"], lw=1.3))
    ax.add_patch(patches.Rectangle((ox + ow, oy - 0.5), ct, oh + 1.0, facecolor=pal["beam_fill"], edgecolor=pal["beam_edge"], lw=1.3))

    for tx in (ox - 0.35, ox + ow + 0.35):
        for ty in (oy - 0.35, oy + oh + 0.35):
            ax.add_patch(patches.Circle((tx, ty), 0.14, facecolor=TIE_COLOR, edgecolor="#7F1D1D", lw=1.0))

    _dim_h(ax, x0, x0 + cw, 5.75, f"hc = {geom['h_c']:.0f} mm", tick=0.18)
    _dim_v(ax, y0, y0 + ch, 8.2, f"bc={geom['b_c']:.0f}")
    ax.text(4.7, -0.05, f"Sườn đứng: {geom['rib_name']} (ls={geom['l_s']:.0f} mm) | Gông: {geom['n_clamp_bars']}× {geom['clamp_name']} (lg={geom['l_g']:.0f} mm) | {geom['tie_name']}",
            fontsize=8.3, ha="center", color=NAVY, fontweight="bold")


def _draw_wall(ax, geom: Dict[str, Any], pal: Dict[str, str]):
    ax.set_xlim(-0.8, 10.6)
    ax.set_ylim(-0.6, 6.4)
    sys_txt = "NHÔM GETO" if geom.get("system") == "aluminum" else "TRUYỀN THỐNG"
    ax.set_title(f"MẶT CẮT CẤU TẠO VÁN KHUÔN VÁCH ({sys_txt})", fontsize=11, fontweight="bold", color=NAVY, pad=10)

    ax.add_patch(patches.Rectangle((3.9, 0.5), 1.8, 5.1, facecolor=CONCRETE, edgecolor=CONCRETE_EDGE, lw=1.5, hatch="///"))
    ax.text(4.8, 3.05, f"Vách\nBTCT\ntw={geom['t_w']:.0f}", fontsize=9, ha="center", va="center", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.88))

    ax.add_patch(patches.Rectangle((3.65, 0.5), 0.25, 5.1, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))
    ax.add_patch(patches.Rectangle((5.70, 0.5), 0.25, 5.1, facecolor=pal["panel_fill"], edgecolor=pal["panel_edge"], lw=1.2))
    ax.add_patch(patches.Rectangle((3.35, 0.5), 0.30, 5.1, facecolor=pal["joist_fill"], edgecolor=pal["joist_edge"], lw=1.1))
    ax.add_patch(patches.Rectangle((5.95, 0.5), 0.30, 5.1, facecolor=pal["joist_fill"], edgecolor=pal["joist_edge"], lw=1.1))

    for y in [1.2, 2.9, 4.6]:
        ax.add_patch(patches.Rectangle((2.82, y - 0.22), 0.53, 0.44, facecolor=pal["beam_fill"], edgecolor=pal["beam_edge"], lw=1.2))
        ax.add_patch(patches.Rectangle((6.25, y - 0.22), 0.53, 0.44, facecolor=pal["beam_fill"], edgecolor=pal["beam_edge"], lw=1.2))
        ax.plot([2.35, 7.25], [y, y], color=TIE_COLOR, lw=2.2)
        ax.add_patch(patches.Rectangle((2.45, y - 0.18), 0.18, 0.36, facecolor=TIE_COLOR, edgecolor="#7F1D1D"))
        ax.add_patch(patches.Rectangle((6.97, y - 0.18), 0.18, 0.36, facecolor=TIE_COLOR, edgecolor="#7F1D1D"))
    ax.plot([1.0, 8.8], [0.5, 0.5], color="#0F172A", lw=1.8)

    _dim_h(ax, 3.9, 5.7, 5.9, f"tw = {geom['t_w']:.0f} mm", tick=0.16)
    _dim_v(ax, 1.2, 2.9, 7.8, f"l2={geom['l2']:.0f} mm")
    _dim_v(ax, 2.9, 4.6, 7.8, f"l2={geom['l2']:.0f} mm")
    ax.text(4.8, -0.08, f"Sườn đứng: {geom['rib_name']} (l1={geom['l1']:.0f}) | Gông: {geom['n_waler_bars']}× {geom['waler_name']} (l2={geom['l2']:.0f}) | {geom['tie_name']} (l3={geom['l3']:.0f})",
            fontsize=8.2, ha="center", color=NAVY, fontweight="bold")


def generate_diagram_png(element: str, geometry: Dict[str, Any]) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(7.6, 4.4), dpi=180)
    ax.set_aspect("equal", adjustable="box")
    ax.axis("off")
    fig.patch.set_facecolor("white")

    pal = _palette(geometry)
    draw_fn = {"slab": _draw_slab, "beam": _draw_beam, "column": _draw_column, "wall": _draw_wall}.get(element, _draw_slab)
    draw_fn(ax, geometry, pal)

    buf = io.BytesIO()
    plt.tight_layout(pad=0.6)
    fig.savefig(buf, format="png", dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return buf
