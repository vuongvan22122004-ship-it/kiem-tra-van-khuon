"""Pure-Python ISO-10303-21 IFC2X3 Exporter for universal Revit compatibility (Revit 2019 → 2026+).

Why IFC2X3?
- Opens natively in EVERY Revit version from Revit 2019 to the latest release (no plugins needed).
- Preserves 3D extruded solid geometry, millimeter units, RGB colors, element names & BIM categories:
  * IFCSLAB / IFCBEAM / IFCCOLUMN / IFCWALL (concrete)
  * IFCPLATE  (formwork panels)
  * IFCBEAM   (primary joists, clamps, walers, cross bearers)
  * IFCMEMBER (secondary ribs, ledgers, tie rods, flat ties, raking props)
  * IFCCOLUMN (shoring steel props)

Coordinate system: Standard BIM Z-up in millimeters (mm).
"""

from __future__ import annotations
import datetime
import io
import math
import uuid
from typing import Any, Dict, List, Tuple

from backend.materials import JOIST_MAP, PANEL_MAP, STEEL_PANEL_MAP

# IFC GlobalId base64 alphabet (22 chars from 128-bit UUID)
_IFC_B64 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def _ifc_guid() -> str:
    n = uuid.uuid4().int
    chars = []
    # Top 2 bits then 21 chunks of 6 bits = 22 chars
    for shift in range(126, -1, -6):
        chars.append(_IFC_B64[(n >> shift) & 0x3F])
    return "".join(chars)


def _esc(text: str) -> str:
    """Escape ASCII/Unicode string safely for STEP IFC2X3 single-quoted strings."""
    safe = (
        str(text)
        .replace("\\", "\\\\")
        .replace("'", "''")
    )
    # Encode non-ASCII chars as \X2\XXXX\X0\ for strict IFC2X3 STEP compliance across all Revit versions
    out = []
    for ch in safe:
        code = ord(ch)
        if 32 <= code <= 126:
            out.append(ch)
        else:
            out.append(f"\\X2\\{code:04X}\\X0\\")
    return "".join(out)


def _spaced(span: float, step: float, max_count: int = 24) -> List[float]:
    if span <= 0 or step <= 0:
        return [0.0]
    n = max(1, min(max_count, int(round(span / step))))
    return [-span / 2.0 + (span * i) / n for i in range(n + 1)]


def _even_range(start: float, end: float, step: float, max_count: int = 24) -> List[float]:
    length = end - start
    if length <= 0 or step <= 0:
        return [(start + end) / 2.0]
    n = max(1, min(max_count, int(round(length / step))))
    return [start + (length * i) / n for i in range(n + 1)]


def _norm(v: Tuple[float, float, float]) -> Tuple[float, float, float]:
    m = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if m < 1e-9:
        return (0.0, 0.0, 1.0)
    return (v[0] / m, v[1] / m, v[2] / m)


def _cross(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> Tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _basis_from_z(z_dir: Tuple[float, float, float]) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    z = _norm(z_dir)
    ref = (1.0, 0.0, 0.0) if abs(z[0]) < 0.85 else (0.0, 1.0, 0.0)
    x = _norm(_cross(ref, z))
    return z, x


class _IfcBuilder:
    def __init__(self, project_name: str, author: str):
        self._id = 0
        self.lines: List[str] = []
        self.elements: List[int] = []
        self._style_cache: Dict[Tuple[float, float, float, float], int] = {}

        # Owner & units
        person = self._add(f"IFCPERSON($,'{_esc(author)}',$,$,$,$,$,$)")
        org = self._add("IFCORGANIZATION($,'FormworkWeb BIM',$,$,$)")
        p_org = self._add(f"IFCPERSONANDORGANIZATION({person},{org},$)")
        app = self._add(f"IFCAPPLICATION({org},'2.0','FormworkWeb IFC2X3','FormworkWeb')")
        ts = int(datetime.datetime.now(datetime.timezone.utc).timestamp())
        self.owner = self._add(f"IFCOWNERHISTORY({p_org},{app},$,.ADDED.,$,$,$,{ts})")

        # Origins & standard axes
        self.origin = self._pt(0.0, 0.0, 0.0)
        self.dir_x = self._dir(1.0, 0.0, 0.0)
        self.dir_y = self._dir(0.0, 1.0, 0.0)
        self.dir_z = self._dir(0.0, 0.0, 1.0)
        world_ax = self._add(f"IFCAXIS2PLACEMENT3D({self.origin},{self.dir_z},{self.dir_x})")
        self.ctx = self._add(f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,{world_ax},$)")
        self.sub_ctx = self._add(
            f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Body','Model',*,*,*,*,{self.ctx},$,.MODEL_VIEW.,$)"
        )

        # Units: Millimeters (standard for Revit / structural detailing)
        u_len = self._add("IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.)")
        u_area = self._add("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)")
        u_vol = self._add("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)")
        u_ang = self._add("IFCSIUNIT(*,.PLANEANGLEUNIT.,$,.RADIAN.)")
        units = self._add(f"IFCUNITASSIGNMENT(({u_len},{u_area},{u_vol},{u_ang}))")

        # Spatial hierarchy: Project -> Site -> Building -> Storey
        self.project = self._add(
            f"IFCPROJECT('{_ifc_guid()}',{self.owner},'{_esc(project_name)}',$,$,$,$,({self.ctx}),{units})"
        )
        site_pl = self._add(f"IFCLOCALPLACEMENT($,{world_ax})")
        self.site = self._add(
            f"IFCSITE('{_ifc_guid()}',{self.owner},'Cong trinh',$,$,{site_pl},$,$,.ELEMENT.,$,$,$,$,$)"
        )
        bldg_pl = self._add(f"IFCLOCALPLACEMENT({site_pl},{world_ax})")
        self.building = self._add(
            f"IFCBUILDING('{_ifc_guid()}',{self.owner},'Hang muc',$,$,{bldg_pl},$,$,.ELEMENT.,$,$,$)"
        )
        storey_pl = self._add(f"IFCLOCALPLACEMENT({bldg_pl},{world_ax})")
        self.storey = self._add(
            f"IFCBUILDINGSTOREY('{_ifc_guid()}',{self.owner},'Tang dien hinh',$,$,{storey_pl},$,$,.ELEMENT.,0.)"
        )
        self.storey_pl = storey_pl

        self._add(f"IFCRELAGGREGATES('{_ifc_guid()}',{self.owner},$,$,{self.project},({self.site}))")
        self._add(f"IFCRELAGGREGATES('{_ifc_guid()}',{self.owner},$,$,{self.site},({self.building}))")
        self._add(f"IFCRELAGGREGATES('{_ifc_guid()}',{self.owner},$,$,{self.building},({self.storey}))")

    def _add(self, entity: str) -> str:
        self._id += 1
        ref = f"#{self._id}"
        self.lines.append(f"{ref}={entity};")
        return ref

    def _pt(self, x: float, y: float, z: float) -> str:
        return self._add(f"IFCCARTESIANPOINT(({x:.2f},{y:.2f},{z:.2f}))")

    def _dir(self, x: float, y: float, z: float) -> str:
        return self._add(f"IFCDIRECTION(({x:.6f},{y:.6f},{z:.6f}))")

    def _style(self, rgb: Tuple[float, float, float], transparency: float = 0.0) -> str:
        key = (round(rgb[0], 3), round(rgb[1], 3), round(rgb[2], 3), round(transparency, 3))
        if key in self._style_cache:
            return self._style_cache[key]
        col = self._add(f"IFCCOLOURRGB($,{key[0]:.3f},{key[1]:.3f},{key[2]:.3f})")
        rend = self._add(
            f"IFCSURFACESTYLERENDERING({col},{key[3]:.3f},$,$,$,$,$,$,.NOTDEFINED.)"
        )
        ss = self._add(f"IFCSURFACESTYLE($,.BOTH.,({rend}))")
        assign = self._add(f"IFCPRESENTATIONSTYLEASSIGNMENT(({ss}))")
        self._style_cache[key] = assign
        return assign

    def _emit_product(self, ifc_class: str, name: str, tag: str, shape_rep: str) -> str:
        pl = self._add(
            f"IFCLOCALPLACEMENT({self.storey_pl},#{self._raw_identity_ax()})"
        )
        prod_shape = self._add(f"IFCPRODUCTDEFINITIONSHAPE($,$,({shape_rep}))")
        if ifc_class == "IFCSLAB":
            ref = self._add(f"IFCSLAB('{_ifc_guid()}',{self.owner},'{_esc(name)}',$,'{_esc(tag)}',{pl},{prod_shape},$,.FLOOR.)")
        elif ifc_class == "IFCWALL":
            ref = self._add(f"IFCWALLSTANDARDCASE('{_ifc_guid()}',{self.owner},'{_esc(name)}',$,'{_esc(tag)}',{pl},{prod_shape},$)")
        elif ifc_class in ("IFCBEAM", "IFCCOLUMN", "IFCMEMBER", "IFCPLATE"):
            ref = self._add(f"{ifc_class}('{_ifc_guid()}',{self.owner},'{_esc(name)}',$,'{_esc(tag)}',{pl},{prod_shape},$)")
        else:
            ref = self._add(f"IFCBUILDINGELEMENTPROXY('{_ifc_guid()}',{self.owner},'{_esc(name)}',$,'{_esc(tag)}',{pl},{prod_shape},$,$)")
        self.elements.append(ref)
        return ref

    def _raw_identity_ax(self) -> int:
        ref = self._add(f"IFCAXIS2PLACEMENT3D({self.origin},{self.dir_z},{self.dir_x})")
        return int(ref[1:])

    def add_box(
        self,
        name: str,
        ifc_class: str,
        dx: float,
        dy: float,
        dz: float,
        cx: float,
        cy: float,
        cz: float,
        rgb: Tuple[float, float, float],
        transparency: float = 0.0,
        tag: str = "Formwork",
    ):
        """Add an axis-aligned rectangular box centered at (cx, cy, cz) in mm."""
        if dx <= 0.5 or dy <= 0.5 or dz <= 0.5:
            return
        pt2 = self._add("IFCCARTESIANPOINT((0.,0.))")
        d2 = self._add("IFCDIRECTION((1.,0.))")
        prof_ax = self._add(f"IFCAXIS2PLACEMENT2D({pt2},{d2})")
        prof = self._add(f"IFCRECTANGLEPROFILEDEF(.AREA.,$,{prof_ax},{dx:.2f},{dy:.2f})")
        base_pt = self._pt(cx, cy, cz - dz / 2.0)
        solid_ax = self._add(f"IFCAXIS2PLACEMENT3D({base_pt},{self.dir_z},{self.dir_x})")
        solid = self._add(f"IFCEXTRUDEDAREASOLID({prof},{solid_ax},{self.dir_z},{dz:.2f})")
        style = self._style(rgb, transparency)
        self._add(f"IFCSTYLEDITEM({solid},({style}),$)")
        rep = self._add(f"IFCSHAPEREPRESENTATION({self.sub_ctx},'Body','SweptSolid',({solid}))")
        self._emit_product(ifc_class, name, tag, rep)

    def add_cylinder_between(
        self,
        name: str,
        ifc_class: str,
        radius: float,
        p1: Tuple[float, float, float],
        p2: Tuple[float, float, float],
        rgb: Tuple[float, float, float],
        tag: str = "Formwork",
    ):
        """Add a circular cylinder solid extruded from p1 to p2 (mm)."""
        vec = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
        length = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
        if length < 1.0 or radius <= 0.5:
            return
        z_dir, x_dir = _basis_from_z(vec)
        pt2 = self._add("IFCCARTESIANPOINT((0.,0.))")
        d2 = self._add("IFCDIRECTION((1.,0.))")
        prof_ax = self._add(f"IFCAXIS2PLACEMENT2D({pt2},{d2})")
        prof = self._add(f"IFCCIRCLEPROFILEDEF(.AREA.,$,{prof_ax},{radius:.2f})")
        base_pt = self._pt(p1[0], p1[1], p1[2])
        zd = self._dir(*z_dir)
        xd = self._dir(*x_dir)
        solid_ax = self._add(f"IFCAXIS2PLACEMENT3D({base_pt},{zd},{xd})")
        solid = self._add(f"IFCEXTRUDEDAREASOLID({prof},{solid_ax},{self.dir_z},{length:.2f})")
        style = self._style(rgb, 0.0)
        self._add(f"IFCSTYLEDITEM({solid},({style}),$)")
        rep = self._add(f"IFCSHAPEREPRESENTATION({self.sub_ctx},'Body','SweptSolid',({solid}))")
        self._emit_product(ifc_class, name, tag, rep)

    def add_prop(self, name: str, x: float, y: float, top_z: float):
        """Add steel shoring prop (base plate + lower tube + collar + inner tube + U-head)."""
        self.add_box(f"{name}_Base", "IFCPLATE", 150, 150, 20, x, y, 10, (0.28, 0.33, 0.41), tag="Prop")
        lower_h = min(top_z * 0.52, 1400.0)
        self.add_cylinder_between(f"{name}_PipeOut", "IFCCOLUMN", 28.0, (x, y, 20), (x, y, 20 + lower_h), (0.22, 0.74, 0.97), tag="Prop")
        self.add_cylinder_between(f"{name}_PipeIn", "IFCCOLUMN", 21.0, (x, y, 20 + lower_h), (x, y, top_z - 20), (0.88, 0.91, 0.95), tag="Prop")
        self.add_box(f"{name}_UHead", "IFCPLATE", 150, 150, 25, x, y, top_z - 12.5, (0.28, 0.33, 0.41), tag="Prop")

    def finalize(self, description: str) -> bytes:
        if self.elements:
            refs = ",".join(self.elements)
            self._add(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('{_ifc_guid()}',{self.owner},$,$,({refs}),{self.storey})")

        now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        header = [
            "ISO-10303-21;",
            "HEADER;",
            f"FILE_DESCRIPTION(('ViewDefinition [CoordinationView]','{_esc(description)}'),'2;1');",
            f"FILE_NAME('van_khuon.ifc','{now}',('FormworkWeb'),('FormworkWeb BIM'),'FormworkWeb','FormworkWeb 2.0','');",
            "FILE_SCHEMA(('IFC2X3'));",
            "ENDSEC;",
            "DATA;",
        ]
        footer = ["ENDSEC;", "END-ISO-10303-21;"]
        return "\n".join(header + self.lines + footer).encode("utf-8")


# RGB color palettes (0..1)
_C_CONCRETE = (0.68, 0.72, 0.76)
_C_PLYWOOD = (0.49, 0.30, 0.16)
_C_STEEL_PANEL = (0.40, 0.46, 0.55)
_C_ALU_PANEL = (0.84, 0.88, 0.92)
_C_RIB_TEAL = (0.08, 0.72, 0.65)
_C_ALU_RIB = (0.62, 0.70, 0.78)
_C_JOIST_BLUE = (0.23, 0.51, 0.96)
_C_TIE_ROD = (0.39, 0.45, 0.55)
_C_WING_NUT = (0.93, 0.27, 0.27)
_C_FLAT_TIE = (0.98, 0.75, 0.14)
_C_LEDGER = (0.58, 0.64, 0.72)


def _build_ifc_slab(ifc: _IfcBuilder, geom: Dict[str, Any], state: Dict[str, Any]):
    sys_name = geom.get("system", "plywood")
    is_alu = sys_name == "aluminum"
    is_steel = sys_name == "steel"

    B = float(geom.get("span_b", 5000))
    L = float(geom.get("span_l", 6000))
    hs = float(geom.get("h_s", 120))
    tp = float(geom.get("t_panel", 18))
    if is_alu:
        tp = 16.0
    l1 = float(geom.get("l1", 300))
    l2 = float(geom.get("l2", 900))
    l3 = float(geom.get("l3", l2))

    j1_h = 0.0 if is_steel else (63.5 if is_alu else float(geom.get("h_j1", 50)))
    j2_h = 63.5 if is_alu else float(geom.get("h_j2", 100))
    j1_obj = JOIST_MAP.get(state.get("joist1_id", ""), {"b": 50, "bars": 1})
    j2_obj = JOIST_MAP.get(state.get("joist2_id" if sys_name == "plywood" else "joist_id", ""), {"b": 50, "bars": 1})
    j1_b = 14.0 if is_alu else float(j1_obj.get("b", 50))
    j2_b = 20.0 if is_alu else float(j2_obj.get("b", 50))
    j1_bars = 1 if is_alu else int(j1_obj.get("bars", 1))
    j2_bars = 1 if is_alu else int(j2_obj.get("bars", 1))

    prop_top = 2450.0
    z_j2 = prop_top + j2_h / 2.0
    z_j1 = prop_top + j2_h + j1_h / 2.0
    z_pan = prop_top + j2_h + j1_h + tp / 2.0
    z_conc = prop_top + j2_h + j1_h + tp + hs / 2.0

    xs = _spaced(B, l2 if not is_steel else l1, 10)
    ys = _spaced(L, l3 if not is_steel else l2, 10)

    # Shoring props + ledgers
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            ifc.add_prop(f"CotChong_{i+1}_{j+1}", x, y, prop_top)
        ifc.add_cylinder_between(f"GhangDoc_{i+1}", "IFCMEMBER", 16.0, (x, -L / 2, 1250), (x, L / 2, 1250), _C_LEDGER, tag="Bracing")
    for j, y in enumerate(ys):
        ifc.add_cylinder_between(f"GhangNgang_{j+1}", "IFCMEMBER", 16.0, (-B / 2, y, 1250), (B / 2, y, 1250), _C_LEDGER, tag="Bracing")

    # Primary joists (along Y)
    for i, x in enumerate(xs):
        for k in range(j2_bars):
            off = (k - (j2_bars - 1) / 2.0) * (j2_b + 14.0)
            ifc.add_box(f"XaGoChinh_{i+1}_{k+1}", "IFCBEAM", j2_b, L + 160, j2_h, x + off, 0, z_j2, _C_ALU_RIB if is_alu else _C_JOIST_BLUE, tag="PrimaryJoist")

    # Secondary joists (along X — omitted for Steel Formwork!)
    if not is_steel:
        y_j1s = _even_range(-L / 2 + j1_b / 2, L / 2 - j1_b / 2, l1, 28)
        for j, y in enumerate(y_j1s):
            for k in range(j1_bars):
                off = (k - (j1_bars - 1) / 2.0) * (j1_b + 12.0)
                ifc.add_box(f"XaGoPhu_{j+1}_{k+1}", "IFCMEMBER", B + 160, j1_b, j1_h, 0, y + off, z_j1, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="SecondaryJoist")

    # Panel + concrete slab
    pan_col = _C_ALU_PANEL if is_alu else (_C_STEEL_PANEL if is_steel else _C_PLYWOOD)
    ifc.add_box("VanMatSan", "IFCPLATE", B, L, tp, 0, 0, z_pan, pan_col, tag="Panel")
    ifc.add_box("BeTongSan", "IFCSLAB", B, L, hs, 0, 0, z_conc, _C_CONCRETE, transparency=0.45, tag="Concrete")


def _build_ifc_beam(ifc: _IfcBuilder, geom: Dict[str, Any], state: Dict[str, Any]):
    sys_name = geom.get("system", "plywood")
    is_alu = sys_name == "aluminum"
    is_steel = sys_name == "steel"

    bd = float(geom.get("b_d", 300))
    hd = float(geom.get("h_d", 600))
    hs = float(geom.get("h_s", 120))
    h_side = max(100.0, hd - hs)
    Ld = float(geom.get("length_d", 6000))
    tp = 16.0 if is_alu else (36.0 if is_steel else float(geom.get("t_panel", 18)))
    l2 = float(geom.get("l2", 900))
    ls = float(geom.get("l_s", 300))
    n_j = int(geom.get("n_joists", 2))
    n_p = int(geom.get("n_props", 1))
    joist_obj = JOIST_MAP.get(state.get("joist_id", ""), {"b": 50, "h": 100, "bars": 1})
    jb = 22.0 if is_alu else float(joist_obj.get("b", 50))
    jh = 63.5 if is_alu else float(joist_obj.get("h", 100))

    prop_top = 2150.0
    cross_h = 90.0
    cross_w = max(bd + 900.0, 1300.0)
    z_j = prop_top + cross_h + jh / 2.0
    z_pan_b = prop_top + cross_h + jh + tp / 2.0
    z_beam_bot = prop_top + cross_h + jh + tp

    ys = _spaced(Ld, l2, 10)
    for j, y in enumerate(ys):
        pxs = [0.0] if n_p == 1 else _spaced(max(bd + 150.0, 450.0), (bd + 150.0) / (n_p - 1), 4)
        for i, px in enumerate(pxs):
            ifc.add_prop(f"CotChongDam_{j+1}_{i+1}", px, y, prop_top)
        ifc.add_box(f"DaNgang_{j+1}", "IFCBEAM", cross_w, 90, cross_h, 0, y, prop_top + cross_h / 2.0, _C_JOIST_BLUE, tag="CrossBearer")

    # Longitudinal joists under bottom panel
    jxs = [0.0] if n_j == 1 else _spaced(max(60.0, bd - jb), (bd - jb) / (n_j - 1), 6)
    for i, jx in enumerate(jxs):
        ifc.add_box(f"XaGoDayDam_{i+1}", "IFCBEAM", jb, Ld + 200, jh, jx, 0, z_j, _C_ALU_RIB if is_alu else _C_JOIST_BLUE, tag="PrimaryJoist")

    # Bottom + side panels
    pan_col = _C_ALU_PANEL if is_alu else (_C_STEEL_PANEL if is_steel else _C_PLYWOOD)
    ifc.add_box("VanDayDam", "IFCPLATE", bd + 2 * tp, Ld, tp, 0, 0, z_pan_b, pan_col, tag="Panel")
    ifc.add_box("VanThanhDam_Trai", "IFCPLATE", tp, Ld, h_side, -bd / 2 - tp / 2, 0, z_beam_bot + h_side / 2, pan_col, tag="Panel")
    ifc.add_box("VanThanhDam_Phai", "IFCPLATE", tp, Ld, h_side, bd / 2 + tp / 2, 0, z_beam_bot + h_side / 2, pan_col, tag="Panel")

    # Vertical ribs on side panels
    for j, y in enumerate(_even_range(-Ld / 2 + 40, Ld / 2 - 40, ls, 24)):
        ifc.add_box(f"SuonThanhT_{j+1}", "IFCMEMBER", 42, 42, h_side, -bd / 2 - tp - 21, y, z_beam_bot + h_side / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")
        ifc.add_box(f"SuonThanhP_{j+1}", "IFCMEMBER", 42, 42, h_side, bd / 2 + tp + 21, y, z_beam_bot + h_side / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")

    # Aluminum beam side ties
    if is_alu:
        tt = geom.get("tie_type", "thanh_la")
        ty_ys = _even_range(-Ld / 2 + 250, Ld / 2 - 250, float(state.get("l_frame_side", 600)), 14)
        tz = z_beam_bot + h_side * 0.45
        for j, y in enumerate(ty_ys):
            if tt == "thanh_la":
                ifc.add_box(f"ThanhLaDam_{j+1}", "IFCMEMBER", bd + 2 * tp + 160, 28, 10, 0, y, tz, _C_FLAT_TIE, tag="FlatTie")
            else:
                ifc.add_cylinder_between(f"TyXuyenDam_{j+1}", "IFCMEMBER", 10.0, (-bd / 2 - tp - 120, y, tz), (bd / 2 + tp + 120, y, tz), _C_TIE_ROD, tag="TieRod")

    ifc.add_box("BeTongDam", "IFCBEAM", bd, Ld, hd, 0, 0, z_beam_bot + hd / 2, _C_CONCRETE, transparency=0.45, tag="Concrete")


def _build_ifc_column(ifc: _IfcBuilder, geom: Dict[str, Any], state: Dict[str, Any]):
    sys_name = geom.get("system", "plywood")
    is_alu = sys_name == "aluminum"
    is_steel = sys_name == "steel"

    bc = float(geom.get("b_c", 400))
    hc = float(geom.get("h_c", 600))
    Hc = float(geom.get("H_c", 3600))
    tp = 18.0 if is_alu else (36.0 if is_steel else float(geom.get("t_panel", 18)))
    ls = float(geom.get("l_s", 200))
    lg = float(geom.get("l_g", 500))
    n_clamp = int(geom.get("n_clamp_bars", 2))
    tie_type = geom.get("tie_type", "ty_xuyen") if is_alu else "ty_xuyen"
    rh = 0.0 if is_steel else (63.5 if is_alu else float(geom.get("h_rib", 50)))
    rb = 16.0 if is_alu else 50.0
    cb, ch = 50.0, float(geom.get("h_clamp", 50))

    # Concrete column
    ifc.add_box("BeTongCot", "IFCCOLUMN", hc, bc, Hc, 0, 0, Hc / 2, _C_CONCRETE, transparency=0.45, tag="Concrete")

    # 4 Panels
    pan_col = _C_ALU_PANEL if is_alu else (_C_STEEL_PANEL if is_steel else _C_PLYWOOD)
    ifc.add_box("VanCot_Truoc", "IFCPLATE", hc + 2 * tp, tp, Hc, 0, bc / 2 + tp / 2, Hc / 2, pan_col, tag="Panel")
    ifc.add_box("VanCot_Sau", "IFCPLATE", hc + 2 * tp, tp, Hc, 0, -bc / 2 - tp / 2, Hc / 2, pan_col, tag="Panel")
    ifc.add_box("VanCot_Phai", "IFCPLATE", tp, bc, Hc, hc / 2 + tp / 2, 0, Hc / 2, pan_col, tag="Panel")
    ifc.add_box("VanCot_Trai", "IFCPLATE", tp, bc, Hc, -hc / 2 - tp / 2, 0, Hc / 2, pan_col, tag="Panel")

    # Vertical ribs (omitted for steel)
    if not is_steel:
        for i, rx in enumerate(_spaced(hc - rb, ls, 10)):
            ifc.add_box(f"SuonCotT_{i+1}", "IFCMEMBER", rb, rh, Hc, rx, bc / 2 + tp + rh / 2, Hc / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")
            ifc.add_box(f"SuonCotS_{i+1}", "IFCMEMBER", rb, rh, Hc, rx, -bc / 2 - tp - rh / 2, Hc / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")
        for j, ry in enumerate(_spaced(bc - rb, ls, 10)):
            ifc.add_box(f"SuonCotP_{j+1}", "IFCMEMBER", rh, rb, Hc, hc / 2 + tp + rh / 2, ry, Hc / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")
            ifc.add_box(f"SuonCotTr_{j+1}", "IFCMEMBER", rh, rb, Hc, -hc / 2 - tp - rh / 2, ry, Hc / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")

    # Horizontal clamps (even vertical spacing, tight-paired orthogonal stacking: X-pair above Z-pair) + ties
    out_x = hc / 2 + tp + rh
    out_y = bc / 2 + tp + rh
    slot = 18.0
    len_x = 2 * (out_x + ch) + 180.0
    len_y = 2 * (out_y + ch) + 180.0
    h_pair = (2 * cb + slot) if n_clamp >= 2 else cb
    z_x_off = h_pair / 2.0 + 2.0
    z_z_off = -h_pair / 2.0 - 2.0
    half_step = (cb + slot) / 2.0
    bar_offs = [-half_step, half_step] if n_clamp >= 2 else [0.0]
    for lvl, cz in enumerate(_even_range(280.0, Hc - 280.0, lg, 12)):
        for k, b_off in enumerate(bar_offs):
            ifc.add_box(f"GongCot_{lvl+1}_T_{k+1}", "IFCBEAM", len_x, ch, cb, 0, out_y + ch / 2, cz + z_x_off + b_off, _C_JOIST_BLUE, tag="Clamp")
            ifc.add_box(f"GongCot_{lvl+1}_S_{k+1}", "IFCBEAM", len_x, ch, cb, 0, -out_y - ch / 2, cz + z_x_off + b_off, _C_JOIST_BLUE, tag="Clamp")
            ifc.add_box(f"GongCot_{lvl+1}_P_{k+1}", "IFCBEAM", ch, len_y, cb, out_x + ch / 2, 0, cz + z_z_off + b_off, _C_JOIST_BLUE, tag="Clamp")
            ifc.add_box(f"GongCot_{lvl+1}_Tr_{k+1}", "IFCBEAM", ch, len_y, cb, -out_x - ch / 2, 0, cz + z_z_off + b_off, _C_JOIST_BLUE, tag="Clamp")
        for sx in (-1.0, 1.0):
            tx = sx * (out_x + ch + 45.0)
            if tie_type == "thanh_la":
                ifc.add_box(f"ThanhLaCot_{lvl+1}_{int(sx>0)}", "IFCMEMBER", 26, 2 * (out_y + ch) + 120, 9, tx, 0, cz + z_x_off, _C_FLAT_TIE, tag="FlatTie")
            else:
                ifc.add_cylinder_between(f"TyCot_{lvl+1}_{int(sx>0)}", "IFCMEMBER", 9.0, (tx, -out_y - ch - 90, cz + z_x_off), (tx, out_y + ch + 90, cz + z_x_off), _C_TIE_ROD, tag="TieRod")

    # 2-level raking props on two perpendicular faces
    ifc.add_cylinder_between("ChongXienCot_1A", "IFCMEMBER", 25.0, (0, out_y + 1850, 0), (0, out_y + ch + 20, Hc * 0.78), (0.22, 0.74, 0.97), tag="RakingProp")
    ifc.add_cylinder_between("ChongXienCot_1B", "IFCMEMBER", 25.0, (0, out_y + 1050, 0), (0, out_y + ch + 20, Hc * 0.38), (0.22, 0.74, 0.97), tag="RakingProp")
    ifc.add_cylinder_between("ChongXienCot_2A", "IFCMEMBER", 25.0, (out_x + 1850, 0, 0), (out_x + ch + 20, 0, Hc * 0.78), (0.22, 0.74, 0.97), tag="RakingProp")
    ifc.add_cylinder_between("ChongXienCot_2B", "IFCMEMBER", 25.0, (out_x + 1050, 0, 0), (out_x + ch + 20, 0, Hc * 0.38), (0.22, 0.74, 0.97), tag="RakingProp")


def _build_ifc_wall(ifc: _IfcBuilder, geom: Dict[str, Any], state: Dict[str, Any]):
    sys_name = geom.get("system", "plywood")
    is_alu = sys_name == "aluminum"
    is_steel = sys_name == "steel"

    tw = float(geom.get("t_w", 300))
    Hw = float(geom.get("H_w", 3600))
    Lw = float(geom.get("L_w", 6000))
    tp = 18.0 if is_alu else (36.0 if is_steel else float(geom.get("t_panel", 18)))
    l1 = float(geom.get("l1", 250))
    l2 = float(geom.get("l2", 600))
    l3 = float(geom.get("l3", l2))
    n_waler = int(geom.get("n_waler_bars", 2))
    tie_type = geom.get("tie_type", "ty_xuyen") if is_alu else "ty_xuyen"
    rh = 0.0 if is_steel else (63.5 if is_alu else float(geom.get("h_rib", 50)))
    rb = 16.0 if is_alu else 50.0
    wb, wh = 50.0, float(geom.get("h_waler", 50))

    # Concrete wall
    ifc.add_box("BeTongVach", "IFCWALL", Lw, tw, Hw, 0, 0, Hw / 2, _C_CONCRETE, transparency=0.45, tag="Concrete")

    # Both face panels + stop-end panels (ván bịt 2 đầu vách)
    pan_col = _C_ALU_PANEL if is_alu else (_C_STEEL_PANEL if is_steel else _C_PLYWOOD)
    ifc.add_box("VanVach_Truoc", "IFCPLATE", Lw, tp, Hw, 0, tw / 2 + tp / 2, Hw / 2, pan_col, tag="Panel")
    ifc.add_box("VanVach_Sau", "IFCPLATE", Lw, tp, Hw, 0, -tw / 2 - tp / 2, Hw / 2, pan_col, tag="Panel")
    ifc.add_box("VanVach_DauTrai", "IFCPLATE", tp, tw + 2 * tp, Hw, -Lw / 2 - tp / 2, 0, Hw / 2, pan_col, tag="Panel")
    ifc.add_box("VanVach_DauPhai", "IFCPLATE", tp, tw + 2 * tp, Hw, Lw / 2 + tp / 2, 0, Hw / 2, pan_col, tag="Panel")

    # Vertical ribs (omitted for steel) on both main faces and both stop-end faces
    if not is_steel:
        for i, rx in enumerate(_even_range(-Lw / 2 + rb / 2, Lw / 2 - rb / 2, l1, 24)):
            ifc.add_box(f"SuonVachT_{i+1}", "IFCMEMBER", rb, rh, Hw, rx, tw / 2 + tp + rh / 2, Hw / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")
            ifc.add_box(f"SuonVachS_{i+1}", "IFCMEMBER", rb, rh, Hw, rx, -tw / 2 - tp - rh / 2, Hw / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")
        for i, ry in enumerate(_even_range(-tw / 2 + rb / 2, tw / 2 - rb / 2, l1, 6)):
            ifc.add_box(f"SuonDauVachTr_{i+1}", "IFCMEMBER", rh, rb, Hw, -Lw / 2 - tp - rh / 2, ry, Hw / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")
            ifc.add_box(f"SuonDauVachP_{i+1}", "IFCMEMBER", rh, rb, Hw, Lw / 2 + tp + rh / 2, ry, Hw / 2, _C_ALU_RIB if is_alu else _C_RIB_TEAL, tag="Rib")

    # Even horizontal walers — tight-paired orthogonal stacking (X-pair above Z-pair) + end clamp tie rods + internal ties
    out_x = Lw / 2 + tp + rh
    out_y = tw / 2 + tp + rh
    slot = 18.0
    waler_len = 2 * (out_x + wh) + 220.0
    end_waler_len = 2 * (out_y + wh) + 180.0
    h_pair = (2 * wb + slot) if n_waler >= 2 else wb
    z_x_off = h_pair / 2.0 + 2.0
    z_z_off = -h_pair / 2.0 - 2.0
    half_step = (wb + slot) / 2.0
    bar_offs = [-half_step, half_step] if n_waler >= 2 else [0.0]
    waler_zs = _even_range(320.0, Hw - 320.0, l2 if not is_steel else l1, 10)
    tie_xs = _even_range(-Lw / 2 + 280.0, Lw / 2 - 280.0, l3 if not is_steel else l2, 14)
    for lvl, wz in enumerate(waler_zs):
        for k, b_off in enumerate(bar_offs):
            ifc.add_box(f"GongVachT_{lvl+1}_{k+1}", "IFCBEAM", waler_len, wh, wb, 0, out_y + wh / 2, wz + z_x_off + b_off, _C_JOIST_BLUE, tag="Waler")
            ifc.add_box(f"GongVachS_{lvl+1}_{k+1}", "IFCBEAM", waler_len, wh, wb, 0, -out_y - wh / 2, wz + z_x_off + b_off, _C_JOIST_BLUE, tag="Waler")
            ifc.add_box(f"GongDauVachTr_{lvl+1}_{k+1}", "IFCBEAM", wh, end_waler_len, wb, -out_x - wh / 2, 0, wz + z_z_off + b_off, _C_JOIST_BLUE, tag="Waler")
            ifc.add_box(f"GongDauVachP_{lvl+1}_{k+1}", "IFCBEAM", wh, end_waler_len, wb, out_x + wh / 2, 0, wz + z_z_off + b_off, _C_JOIST_BLUE, tag="Waler")
        for j, tx in enumerate(tie_xs):
            if tie_type == "thanh_la":
                ifc.add_box(f"ThanhLaVach_{lvl+1}_{j+1}", "IFCMEMBER", 26, 2 * (out_y + wh) + 120, 9, tx, 0, wz + z_x_off, _C_FLAT_TIE, tag="FlatTie")
            else:
                ifc.add_cylinder_between(f"TyVach_{lvl+1}_{j+1}", "IFCMEMBER", 9.0, (tx, -out_y - wh - 90, wz + z_x_off), (tx, out_y + wh + 90, wz + z_x_off), _C_TIE_ROD, tag="TieRod")
        # External end-clamping tie rods locking the extended main walers
        for sx, lbl in ((-1.0, "Tr"), (1.0, "P")):
            tx = sx * (out_x + wh + 55.0)
            ifc.add_cylinder_between(f"TyKhoaDauVach_{lvl+1}_{lbl}", "IFCMEMBER", 9.0, (tx, -out_y - wh - 90, wz + z_x_off), (tx, out_y + wh + 90, wz + z_x_off), _C_TIE_ROD, tag="TieRod")

    # Raking props both faces
    brace_xs = [-Lw * 0.28, Lw * 0.28] if Lw >= 2400.0 else [0.0]
    for i, bx in enumerate(brace_xs):
        ifc.add_cylinder_between(f"ChongXienVachT_{i+1}", "IFCMEMBER", 25.0, (bx, out_y + wh + 1550, 0), (bx, out_y + wh + 20, Hw * 0.72), (0.22, 0.74, 0.97), tag="RakingProp")
        ifc.add_cylinder_between(f"ChongXienVachS_{i+1}", "IFCMEMBER", 25.0, (bx, -out_y - wh - 1550, 0), (bx, -out_y - wh - 20, Hw * 0.72), (0.22, 0.74, 0.97), tag="RakingProp")


def build_ifc_model(result: Dict[str, Any], inputs: Dict[str, Any], project_info: Dict[str, str] | None = None) -> io.BytesIO:
    """Generate a universal IFC2X3 model BytesIO compatible with Revit 2019 → 2026+."""
    info = project_info or {}
    proj_name = (info.get("project_name") or "Cong trinh Van Khuon").strip()
    author = (info.get("author") or "Ky su thiet ke").strip()

    ifc = _IfcBuilder(project_name=proj_name, author=author)
    elem = result["element"]
    geom = result["geometry"]

    builder_map = {
        "slab": _build_ifc_slab,
        "beam": _build_ifc_beam,
        "column": _build_ifc_column,
        "wall": _build_ifc_wall,
    }
    builder_map.get(elem, _build_ifc_slab)(ifc, geom, inputs)

    raw = ifc.finalize(f"{result['element_title']} - {result['system_label']}")
    return io.BytesIO(raw)
