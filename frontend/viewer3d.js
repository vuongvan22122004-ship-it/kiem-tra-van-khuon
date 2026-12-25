/* Studio-Quality Realistic 3D Formwork Viewer (Three.js + PMREM Environment + BIM Details). */

import * as THREE from "./vendor/three.module.min.js";
import { OrbitControls } from "./vendor/OrbitControls.js";

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function getById(list, id, fallback) {
  if (!Array.isArray(list)) return fallback;
  return list.find((item) => item.id === id) || list[0] || fallback;
}

/** Evenly spaced positions from -span/2 to +span/2 (symmetric, no awkward gaps). */
function spacedPositions(spanM, stepM, maxCount = 40) {
  if (spanM <= 0 || stepM <= 0) return [0];
  const nIntervals = Math.max(1, Math.min(maxCount, Math.round(spanM / stepM)));
  const positions = [];
  for (let i = 0; i <= nIntervals; i++) {
    positions.push(-spanM / 2 + (spanM * i) / nIntervals);
  }
  return positions;
}

/** Evenly spaced positions inside [start, end] matching target step. */
function evenRange(start, end, stepM, maxCount = 30) {
  const len = end - start;
  if (len <= 0 || stepM <= 0) return [(start + end) / 2];
  const nIntervals = Math.max(1, Math.min(maxCount, Math.round(len / stepM)));
  const out = [];
  for (let i = 0; i <= nIntervals; i++) {
    out.push(start + (len * i) / nIntervals);
  }
  return out;
}

/** Vertical clamp elevations for aluminum panels so bottom, seam (y = panelH), and top always have clamps. */
function aluPanelClampYs(totalH, panelH, step, maxCount = 14) {
  const ys = [];
  const yBot = 0.06;
  const yTop = totalH - 0.06;
  const stepSafe = Math.max(step, 0.2);
  let yStart = 0;
  while (yStart < totalH - 0.08) {
    const yEnd = Math.min(yStart + panelH, totalH);
    const segLen = yEnd - yStart;
    const nSeg = Math.max(1, Math.round(segLen / stepSafe));
    for (let i = 0; i <= nSeg; i++) {
      let y = yStart + (segLen * i) / nSeg;
      if (y < yBot) y = yBot;
      if (y > yTop) y = yTop;
      if (!ys.length || Math.abs(y - ys[ys.length - 1]) > 0.08) ys.push(y);
    }
    yStart += panelH;
    if (ys.length >= maxCount) break;
  }
  return ys.slice(0, maxCount);
}

export class FormworkViewer3D {
  constructor(container) {
    this.container = container;
    this.concreteVisible = true;
    this.isDark = false;
    this.currentElement = null;
    this.concreteGroup = new THREE.Group();
    this.modelGroup = new THREE.Group();
    this.disposables = [];

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xeef2f7);

    const w = container.clientWidth || 640;
    const h = container.clientHeight || 480;
    this.camera = new THREE.PerspectiveCamera(38, w / h, 0.05, 80);
    this.camera.position.set(5.8, 4.4, 6.4);

    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h);
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.15;
    container.appendChild(this.renderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.minDistance = 0.9;
    this.controls.maxDistance = 26;

    this._initEnvironment();
    this._initLights();
    this._initGround();
    this.scene.add(this.modelGroup);
    this.scene.add(this.concreteGroup);

    // Calibrated PBR materials (bright brushed metallic reflections via PMREM studio env)
    this.materials = {
      concrete: new THREE.MeshStandardMaterial({
        color: 0xaab4c0,
        roughness: 0.85,
        metalness: 0.05,
        transparent: true,
        opacity: 0.48,
        depthWrite: false,
      }),
      concreteEdge: new THREE.LineBasicMaterial({ color: 0x64748b, transparent: true, opacity: 0.72 }),
      cadEdge: new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.28 }),
      cadEdgeLight: new THREE.LineBasicMaterial({ color: 0x1e293b, transparent: true, opacity: 0.35 }),
      seamLine: new THREE.LineBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.65 }),

      // Brushed Aluminum GETO 6061-T6 (realistic bright silver — never looks black!)
      aluPanel: new THREE.MeshStandardMaterial({ color: 0xd9e2ec, roughness: 0.34, metalness: 0.56 }),
      aluRib: new THREE.MeshStandardMaterial({ color: 0x9fb3c8, roughness: 0.36, metalness: 0.58 }),
      aluFrame: new THREE.MeshStandardMaterial({ color: 0x7b96b4, roughness: 0.36, metalness: 0.55 }),

      // Plywood & Timber
      plyPanel: new THREE.MeshStandardMaterial({ color: 0x7c4d28, roughness: 0.46, metalness: 0.06 }),
      timberPanel: new THREE.MeshStandardMaterial({ color: 0xcf9b5e, roughness: 0.80, metalness: 0.0 }),
      steelPanel: new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.35, metalness: 0.55 }),

      // Joists / Walers / Clamps
      joist1Steel: new THREE.MeshStandardMaterial({ color: 0x14b8a6, roughness: 0.38, metalness: 0.42 }),
      joist1Wood: new THREE.MeshStandardMaterial({ color: 0xc27829, roughness: 0.80, metalness: 0.0 }),
      joist2Steel: new THREE.MeshStandardMaterial({ color: 0x3b82f6, roughness: 0.36, metalness: 0.45 }),
      joist2Wood: new THREE.MeshStandardMaterial({ color: 0x9a5b25, roughness: 0.80, metalness: 0.0 }),

      // Galvanized Steel Shoring & Raking Props
      propOuter: new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.38, metalness: 0.45 }),
      propInner: new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.28, metalness: 0.65 }),
      propDark: new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.42, metalness: 0.55 }),
      ledger: new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.35, metalness: 0.60 }),

      // Tie Rod (Ty xuyên) & Flat Tie (Thanh la)
      pvcSleeve: new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.65, metalness: 0.0 }),
      tieRod: new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.32, metalness: 0.68 }),
      washer: new THREE.MeshStandardMaterial({ color: 0xf59e0b, roughness: 0.38, metalness: 0.45 }),
      wingNut: new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.36, metalness: 0.30 }),
      flatTie: new THREE.MeshStandardMaterial({ color: 0xfbbf24, roughness: 0.32, metalness: 0.62 }),
      wedgePin: new THREE.MeshStandardMaterial({ color: 0xf97316, roughness: 0.38, metalness: 0.40 }),

      slabWing: new THREE.MeshStandardMaterial({
        color: 0xcbd5e1,
        roughness: 0.88,
        metalness: 0.02,
        transparent: true,
        opacity: 0.32,
        depthWrite: false,
      }),
    };

    this._resizeObserver = new ResizeObserver(() => {
      requestAnimationFrame(() => this.resize());
    });
    this._resizeObserver.observe(container);

    this._rafId = null;
    this._animate();
  }

  /** Bake a procedural bright softbox studio room into scene.environment so metals gleam realistically. */
  _initEnvironment() {
    try {
      const pmrem = new THREE.PMREMGenerator(this.renderer);
      const envScene = new THREE.Scene();
      envScene.background = new THREE.Color(0xcbd5e1);

      const panelMat = (hex, intensity = 1) => {
        const c = new THREE.Color(hex).multiplyScalar(intensity);
        return new THREE.MeshBasicMaterial({ color: c });
      };
      // Overhead softbox
      const top = new THREE.Mesh(new THREE.PlaneGeometry(20, 20), panelMat(0xffffff, 1.8));
      top.position.set(0, 8, 0);
      top.rotation.x = Math.PI / 2;
      envScene.add(top);

      // Key warm wall
      const front = new THREE.Mesh(new THREE.PlaneGeometry(24, 14), panelMat(0xfff7ed, 1.35));
      front.position.set(10, 3, 10);
      front.lookAt(0, 0, 0);
      envScene.add(front);

      // Cool fill wall
      const back = new THREE.Mesh(new THREE.PlaneGeometry(24, 14), panelMat(0xdbeafe, 1.15));
      back.position.set(-10, 4, -8);
      back.lookAt(0, 0, 0);
      envScene.add(back);

      // Soft floor bounce
      const bot = new THREE.Mesh(new THREE.PlaneGeometry(24, 24), panelMat(0x94a3b8, 0.85));
      bot.position.set(0, -6, 0);
      bot.rotation.x = -Math.PI / 2;
      envScene.add(bot);

      this.scene.environment = pmrem.fromScene(envScene, 0.04).texture;
      pmrem.dispose();
    } catch (err) {
      console.warn("PMREM env fallback:", err);
    }
  }

  _initLights() {
    const hemi = new THREE.HemisphereLight(0xf8fafc, 0x64748b, 1.1);
    hemi.position.set(0, 14, 0);
    this.scene.add(hemi);

    const key = new THREE.DirectionalLight(0xfffaf0, 1.35);
    key.position.set(7, 12, 8);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.camera.near = 1;
    key.shadow.camera.far = 32;
    const d = 6.5;
    key.shadow.camera.left = -d;
    key.shadow.camera.right = d;
    key.shadow.camera.top = d;
    key.shadow.camera.bottom = -d;
    key.shadow.bias = -0.0004;
    this.scene.add(key);

    const rim = new THREE.DirectionalLight(0xbfdbfe, 0.85);
    rim.position.set(-8, 6, -7);
    this.scene.add(rim);

    const fill = new THREE.DirectionalLight(0xe2e8f0, 0.55);
    fill.position.set(-6, 3, 7);
    this.scene.add(fill);
  }

  _initGround() {
    this._grid = new THREE.GridHelper(14, 28, 0x94a3b8, 0xdbe3ee);
    this._grid.position.y = 0.001;
    this.scene.add(this._grid);

    const groundGeo = new THREE.PlaneGeometry(18, 18);
    const groundMat = new THREE.ShadowMaterial({ opacity: 0.16 });
    this._ground = new THREE.Mesh(groundGeo, groundMat);
    this._ground.rotation.x = -Math.PI / 2;
    this._ground.receiveShadow = true;
    this.scene.add(this._ground);
  }

  setTheme(isDark) {
    this.isDark = Boolean(isDark);
    this.scene.background = new THREE.Color(this.isDark ? 0x0f172a : 0xeef2f7);
    if (this._grid) {
      this.scene.remove(this._grid);
      this._grid.geometry.dispose();
      if (Array.isArray(this._grid.material)) this._grid.material.forEach((m) => m.dispose());
      else this._grid.material.dispose();
    }
    this._grid = new THREE.GridHelper(
      14,
      28,
      this.isDark ? 0x475569 : 0x94a3b8,
      this.isDark ? 0x1e293b : 0xdbe3ee
    );
    this._grid.position.y = 0.001;
    this.scene.add(this._grid);
  }

  _animate() {
    this._rafId = requestAnimationFrame(() => this._animate());
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  resize() {
    const w = this.container.clientWidth;
    const h = this.container.clientHeight;
    if (w <= 0 || h <= 0) return;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  _trackGeo(geo) {
    this.disposables.push(geo);
    return geo;
  }

  _clearModel() {
    this.modelGroup.clear();
    this.concreteGroup.clear();
    for (const geo of this.disposables) geo.dispose();
    this.disposables = [];
  }

  _addBox(targetGroup, w, h, d, x, y, z, mat, addEdge = false) {
    const geo = this._trackGeo(new THREE.BoxGeometry(w, h, d));
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(x, y, z);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    targetGroup.add(mesh);

    if (addEdge) {
      const eGeo = this._trackGeo(new THREE.EdgesGeometry(geo));
      const lines = new THREE.LineSegments(eGeo, this.materials.cadEdgeLight);
      lines.position.set(x, y, z);
      targetGroup.add(lines);
    }
    return mesh;
  }

  _addConcreteBox(w, h, d, x, y, z, isWing = false) {
    const geo = this._trackGeo(new THREE.BoxGeometry(w, h, d));
    const mesh = new THREE.Mesh(geo, isWing ? this.materials.slabWing : this.materials.concrete);
    mesh.position.set(x, y, z);
    this.concreteGroup.add(mesh);
    const edges = this._trackGeo(new THREE.EdgesGeometry(geo));
    const line = new THREE.LineSegments(edges, this.materials.concreteEdge);
    line.position.set(x, y, z);
    this.concreteGroup.add(line);
  }

  _addCylinder(r, h, x, y, z, mat, rotX = 0, rotZ = 0, segs = 14) {
    const geo = this._trackGeo(new THREE.CylinderGeometry(r, r, h, segs));
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(x, y, z);
    if (rotX) mesh.rotation.x = rotX;
    if (rotZ) mesh.rotation.z = rotZ;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    this.modelGroup.add(mesh);
    return mesh;
  }

  /** Realistic telescopic steel prop with base plate, collar, inner tube, and U-head fork. */
  _addProp(x, z, topY) {
    const plateH = 0.02;
    this._addBox(this.modelGroup, 0.15, plateH, 0.15, x, plateH / 2, z, this.materials.propDark, true);
    const lowerH = Math.min(topY * 0.52, 1.4);
    this._addCylinder(0.030, lowerH, x, plateH + lowerH / 2, z, this.materials.propOuter);
    // Threaded adjustment collar
    this._addCylinder(0.044, 0.06, x, plateH + lowerH, z, this.materials.propDark);
    const upperH = Math.max(0.2, topY - plateH - lowerH - 0.06);
    this._addCylinder(0.022, upperH, x, plateH + lowerH + upperH / 2, z, this.materials.propInner);
    // U-head fork cradling the beam/joist
    const uY = topY - 0.015;
    this._addBox(this.modelGroup, 0.15, 0.022, 0.15, x, uY, z, this.materials.propDark, true);
    this._addBox(this.modelGroup, 0.018, 0.085, 0.14, x - 0.066, uY + 0.045, z, this.materials.propDark);
    this._addBox(this.modelGroup, 0.018, 0.085, 0.14, x + 0.066, uY + 0.045, z, this.materials.propDark);
  }

  /** Realistic 3-part telescopic diagonal push-pull prop (cây chống xiên tăng-đơ). */
  _addRakingProp(pBottom, pTop) {
    const v1 = new THREE.Vector3(pBottom[0], pBottom[1], pBottom[2]);
    const v2 = new THREE.Vector3(pTop[0], pTop[1], pTop[2]);
    const dir = new THREE.Vector3().subVectors(v2, v1);
    const len = dir.length();
    if (len < 0.35) return;
    const unit = dir.clone().normalize();
    const quat = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), unit);

    // Lower outer blue tube (54% of length)
    const lowerLen = len * 0.54;
    const lowerMid = v1.clone().addScaledVector(unit, lowerLen * 0.5);
    const lowerGeo = this._trackGeo(new THREE.CylinderGeometry(0.028, 0.028, lowerLen, 12));
    const lowerTube = new THREE.Mesh(lowerGeo, this.materials.propOuter);
    lowerTube.position.copy(lowerMid);
    lowerTube.quaternion.copy(quat);
    lowerTube.castShadow = true;
    this.modelGroup.add(lowerTube);

    // Central threaded turnbuckle collar at 54% mark
    const collarPos = v1.clone().addScaledVector(unit, lowerLen);
    const collarGeo = this._trackGeo(new THREE.CylinderGeometry(0.040, 0.040, 0.09, 12));
    const collar = new THREE.Mesh(collarGeo, this.materials.propDark);
    collar.position.copy(collarPos);
    collar.quaternion.copy(quat);
    collar.castShadow = true;
    this.modelGroup.add(collar);

    // Upper galvanized silver inner tube (46% of length)
    const upperLen = len - lowerLen;
    const upperMid = v1.clone().addScaledVector(unit, lowerLen + upperLen * 0.5);
    const upperGeo = this._trackGeo(new THREE.CylinderGeometry(0.021, 0.021, upperLen, 12));
    const upperTube = new THREE.Mesh(upperGeo, this.materials.propInner);
    upperTube.position.copy(upperMid);
    upperTube.quaternion.copy(quat);
    upperTube.castShadow = true;
    this.modelGroup.add(upperTube);

    // Floor anchor base plate + 2 anchor bolt caps
    this._addBox(this.modelGroup, 0.16, 0.022, 0.16, v1.x, 0.011, v1.z, this.materials.propDark, true);
    this._addCylinder(0.009, 0.020, v1.x - 0.052, 0.026, v1.z - 0.052, this.materials.tieRod, 0, 0, 8);
    this._addCylinder(0.009, 0.020, v1.x + 0.052, 0.026, v1.z + 0.052, this.materials.tieRod, 0, 0, 8);
    // Top swivel U-bracket shoe
    this._addBox(this.modelGroup, 0.11, 0.11, 0.06, v2.x, v2.y, v2.z, this.materials.propDark, true);
  }

  /** Vertical corner locking bolt + top/bottom hex nuts clamping staggered orthogonal walers. */
  _addCornerLockBolt(x, yBot, yTop, z) {
    const h = Math.max(0.06, yTop - yBot);
    const yMid = (yBot + yTop) / 2;
    this._addCylinder(0.008, h + 0.05, x, yMid, z, this.materials.tieRod, 0, 0, 8);
    this._addBox(this.modelGroup, 0.030, 0.014, 0.030, x, yTop + 0.007, z, this.materials.propDark, true);
    this._addBox(this.modelGroup, 0.030, 0.014, 0.030, x, yBot - 0.007, z, this.materials.propDark, true);
  }

  /** Draw either Ty xuyên (PVC sleeve + cones + steel rod + washer + wing nut) or Thanh la (flat strap + pin/wedge). */
  _addTieHardwareZ(x, y, innerHalfZ, outerFaceZ, tieType = "ty_xuyen") {
    if (tieType === "thanh_la") {
      // Flat metallic steel strap (Thanh la thép) through concrete & formwork
      const totalZ = 2 * outerFaceZ + 0.12;
      this._addBox(this.modelGroup, 0.026, 0.009, totalZ, x, y, 0, this.materials.flatTie, true);
      // Locking pin & wedge (chốt nêm) on both outer faces
      for (const s of [-1, 1]) {
        const zPos = s * (outerFaceZ + 0.032);
        this._addBox(this.modelGroup, 0.016, 0.095, 0.020, x, y, zPos, this.materials.wedgePin, true);
        this._addBox(this.modelGroup, 0.045, 0.055, 0.014, x, y, s * (outerFaceZ + 0.012), this.materials.propDark);
      }
      return;
    }
    // Ty xuyên: light gray PVC sleeve + end cones only when passing through concrete (innerHalfZ > 0.01)
    if (innerHalfZ > 0.01) {
      this._addCylinder(0.014, 2 * innerHalfZ, x, y, 0, this.materials.pvcSleeve, Math.PI / 2, 0, 10);
      for (const s of [-1, 1]) {
        this._addCylinder(0.020, 0.024, x, y, s * (innerHalfZ - 0.012), this.materials.pvcSleeve, Math.PI / 2, 0, 10);
      }
    }
    // Steel threaded tie rod passing cleanly past both walers
    this._addCylinder(0.009, 2 * outerFaceZ + 0.18, x, y, 0, this.materials.tieRod, Math.PI / 2, 0, 10);
    // Square washer plate + 3D butterfly wing nut (bát chuồn) on both sides
    for (const s of [-1, 1]) {
      this._addBox(this.modelGroup, 0.082, 0.082, 0.014, x, y, s * (outerFaceZ + 0.01), this.materials.washer, true);
      this._addBox(this.modelGroup, 0.095, 0.022, 0.026, x, y, s * (outerFaceZ + 0.032), this.materials.wingNut);
      this._addCylinder(0.020, 0.032, x, y, s * (outerFaceZ + 0.032), this.materials.wingNut, Math.PI / 2, 0, 10);
    }
  }

  _panelMat(panel, isAluminum = false) {
    if (isAluminum) return this.materials.aluPanel;
    if (!panel) return this.materials.plyPanel;
    if (!panel.is_wood) return this.materials.steelPanel;
    return panel.id.startsWith("ply") ? this.materials.plyPanel : this.materials.timberPanel;
  }

  _joistMat(joist, layer = 1, isAluminum = false) {
    if (isAluminum) return layer === 1 ? this.materials.aluRib : this.materials.aluFrame;
    if (!joist || !joist.is_wood) return layer === 1 ? this.materials.joist1Steel : this.materials.joist2Steel;
    return layer === 1 ? this.materials.joist1Wood : this.materials.joist2Wood;
  }

  setConcreteVisible(visible) {
    this.concreteVisible = Boolean(visible);
    this.concreteGroup.visible = this.concreteVisible;
  }

  _buildSlab(state, presets) {
    const isAlu = state.system === "aluminum";
    const isSteel = state.system === "steel";
    const panel = isAlu
      ? { t: 18, is_wood: false, id: "alu" }
      : isSteel
      ? { t: 38, is_wood: false, id: "steel" }
      : getById(presets.panels, state.panel_id, { t: 18, is_wood: true, id: "ply_18" });
    const j1 = isAlu
      ? { b: 12, h: 63.5, is_wood: false, bars: 1 }
      : isSteel
      ? null
      : getById(presets.joists, state.joist1_id, { b: 50, h: 50, is_wood: false, bars: 1 });
    const j2 = isAlu
      ? { b: 18, h: 63.5, is_wood: false, bars: 1 }
      : getById(presets.joists, isSteel ? state.joist_id : state.joist2_id, { b: 50, h: 100, is_wood: false, bars: 1 });

    const B = clamp((Number(state.span_b) || 5000) / 1000, 1.2, 6.0);
    const L = clamp((Number(state.span_l) || 6000) / 1000, 1.2, 6.0);
    const hs = clamp((Number(state.h_s) || (isAlu ? 200 : 120)) / 1000, 0.06, 0.6);
    const tp = isSteel ? 0.036 : clamp(panel.t / 1000, 0.016, 0.04);
    const l1 = clamp((Number(isAlu ? state.l_rib : state.l1) || (isSteel ? 1000 : 300)) / 1000, 0.15, 2.2);
    const l2 = clamp((Number(isAlu ? state.l_prop_x : (isSteel ? state.l1 : state.l2)) || 900) / 1000, 0.35, 3.0);
    const l3 = clamp((Number(isAlu ? state.l_prop_y : (isSteel ? state.l2 : state.l3)) || 1200) / 1000, 0.35, 3.0);

    const j1b = j1 ? clamp((j1.b || 50) / 1000, 0.018, 0.15) : 0;
    const j1h = j1 ? clamp((j1.h || 50) / 1000, 0.038, 0.18) : 0;
    const j2b = clamp((j2.b || 50) / 1000, 0.025, 0.18);
    const j2h = clamp((j2.h || 100) / 1000, 0.055, 0.22);

    const propTopY = 2.45;
    const j2CenterY = propTopY + j2h / 2;
    const j1CenterY = propTopY + j2h + j1h / 2;
    const panelCenterY = propTopY + j2h + j1h + tp / 2;
    const concCenterY = propTopY + j2h + j1h + tp + hs / 2;

    const xs = spacedPositions(B, l2, 10);
    const zs = spacedPositions(L, l3, 10);

    for (const x of xs) {
      for (const z of zs) {
        this._addProp(x, z, propTopY);
      }
    }
    const braceY = 1.25;
    for (const x of xs) this._addCylinder(0.016, L, x, braceY, 0, this.materials.ledger, Math.PI / 2, 0, 10);
    for (const z of zs) this._addCylinder(0.016, B, 0, braceY, z, this.materials.ledger, 0, Math.PI / 2, 10);

    const matJ2 = this._joistMat(j2, 2, isAlu);
    const j2Bars = Number(j2.bars) || 1;
    const j2Gap = j2b + 0.014;
    for (const x of xs) {
      for (let k = 0; k < j2Bars; k++) {
        this._addBox(this.modelGroup, j2b, j2h, L + 0.16, x + (k - (j2Bars - 1) / 2) * j2Gap, j2CenterY, 0, matJ2, true);
      }
    }

    if (j1) {
      const matJ1 = this._joistMat(j1, 1, isAlu);
      const j1Bars = Number(j1.bars) || 1;
      const j1Gap = j1b + 0.012;
      const zJ1s = evenRange(-L / 2 + j1b / 2, L / 2 - j1b / 2, l1, 30);
      for (const z of zJ1s) {
        for (let k = 0; k < j1Bars; k++) {
          this._addBox(this.modelGroup, B + 0.16, j1h, j1b, 0, j1CenterY, z + (k - (j1Bars - 1) / 2) * j1Gap, matJ1, true);
        }
      }
    }

    this._addBox(this.modelGroup, B, tp, L, 0, panelCenterY, 0, this._panelMat(panel, isAlu), true);
    this._addConcreteBox(B, hs, L, 0, concCenterY, 0, false);
  }

  _buildBeam(state, presets) {
    const isAlu = state.system === "aluminum";
    const isSteel = state.system === "steel";
    const panel = isAlu ? { t: 16, is_wood: false, id: "alu" } : (isSteel ? { t: 36, is_wood: false, id: "steel" } : getById(presets.panels, state.panel_id, { t: 18, is_wood: true, id: "ply_18" }));
    const joist = isAlu ? { b: 22, h: 63.5, is_wood: false, bars: 1 } : getById(presets.joists, state.joist_id, { b: 50, h: 100, is_wood: false, bars: 1 });

    const bd = clamp((Number(state.b_d) || 300) / 1000, 0.18, 1.4);
    const hd = clamp((Number(state.h_d) || (isAlu ? 800 : 600)) / 1000, 0.25, 1.8);
    const hs = clamp((Number(state.h_s) || (isAlu ? 200 : 120)) / 1000, 0.06, hd - 0.1);
    const hSide = Math.max(0.1, hd - hs);
    const Ld = clamp((Number(state.length_d) || 6000) / 1000, 1.5, 5.2);
    const tp = isSteel ? 0.036 : clamp(panel.t / 1000, 0.016, 0.04);
    const l2 = clamp((Number(isAlu ? state.l_prop : state.l2) || 900) / 1000, 0.35, 3.0);
    const ls = clamp((Number(isAlu ? state.l_rib_side : state.l_s) || 300) / 1000, 0.15, 1.5);
    const nJoists = isAlu ? 2 : clamp(Math.round(Number(state.n_joists) || 2), 1, 6);
    const nProps = isAlu ? 1 : clamp(Math.round(Number(state.n_props) || 1), 1, 4);

    const jb = clamp((joist.b || 50) / 1000, 0.025, 0.15);
    const jh = clamp((joist.h || 100) / 1000, 0.05, 0.22);

    const propTopY = 2.15;
    const crossH = 0.09;
    const crossW = Math.max(bd + 0.9, 1.3);
    const joistCenterY = propTopY + crossH + jh / 2;
    const panelBottomY = propTopY + crossH + jh + tp / 2;
    const beamBottomY = propTopY + crossH + jh + tp;

    const zs = spacedPositions(Ld, l2, 10);
    const matPanel = this._panelMat(panel, isAlu);
    const matJ2 = this._joistMat(joist, 2, isAlu);
    const matRib = isAlu ? this.materials.aluRib : this.materials.joist1Steel;

    for (const z of zs) {
      const pxs = nProps === 1 ? [0] : spacedPositions(Math.max(bd + 0.15, 0.45), (bd + 0.15) / (nProps - 1), 4);
      for (const px of pxs) this._addProp(px, z, propTopY);
      this._addBox(this.modelGroup, crossW, crossH, 0.09, 0, propTopY + crossH / 2, z, matJ2, true);

      const braceBotX = crossW * 0.42;
      const braceBotY = propTopY + crossH;
      const braceTopX = bd / 2 + tp + 0.05;
      const braceTopY = beamBottomY + hSide * 0.72;
      for (const side of [-1, 1]) {
        const dx = (braceBotX - braceTopX) * side;
        const dy = braceTopY - braceBotY;
        const bLen = Math.hypot(dx, dy);
        const angle = Math.atan2(dx, dy);
        const brace = this._addBox(this.modelGroup, 0.036, bLen, 0.036, ((braceBotX + braceTopX) / 2) * side, (braceBotY + braceTopY) / 2, z, matRib, true);
        brace.rotation.z = angle;
      }
    }

    if (zs.length > 1) this._addCylinder(0.016, Ld, 0, 1.1, 0, this.materials.ledger, Math.PI / 2, 0, 10);

    const jBars = isAlu ? 1 : Number(joist.bars) || 1;
    const jxs = nJoists === 1 ? [0] : spacedPositions(Math.max(0.06, bd - jb), (bd - jb) / (nJoists - 1), 6);
    for (const jx of jxs) {
      for (let k = 0; k < jBars; k++) {
        this._addBox(this.modelGroup, jb, jh, Ld + 0.2, jx + (k - (jBars - 1) / 2) * (jb + 0.012), joistCenterY, 0, matJ2, true);
      }
    }

    this._addBox(this.modelGroup, bd + 2 * tp, tp, Ld, 0, panelBottomY, 0, matPanel, true);
    this._addBox(this.modelGroup, tp, hSide, Ld, -bd / 2 - tp / 2, beamBottomY + hSide / 2, 0, matPanel, true);
    this._addBox(this.modelGroup, tp, hSide, Ld, bd / 2 + tp / 2, beamBottomY + hSide / 2, 0, matPanel, true);

    const ribZs = evenRange(-Ld / 2 + 0.04, Ld / 2 - 0.04, ls, 24);
    for (const z of ribZs) {
      this._addBox(this.modelGroup, 0.042, hSide, 0.042, -bd / 2 - tp - 0.021, beamBottomY + hSide / 2, z, matRib, true);
      this._addBox(this.modelGroup, 0.042, hSide, 0.042, bd / 2 + tp + 0.021, beamBottomY + hSide / 2, z, matRib, true);
    }

    // Aluminum beam side ties (Thanh la or Ty xuyên)
    if (isAlu) {
      const tieType = state.tie_type || "thanh_la";
      const tieZs = evenRange(-Ld / 2 + 0.25, Ld / 2 - 0.25, (Number(state.l_frame_side) || 600) / 1000, 14);
      const tieY = beamBottomY + hSide * 0.45;
      for (const tz of tieZs) {
        if (tieType === "thanh_la") {
          this._addBox(this.modelGroup, bd + 2 * tp + 0.16, 0.010, 0.028, 0, tieY, tz, this.materials.flatTie, true);
          for (const s of [-1, 1]) {
            this._addBox(this.modelGroup, 0.018, 0.09, 0.022, s * (bd / 2 + tp + 0.065), tieY, tz, this.materials.wedgePin, true);
          }
        } else {
          this._addCylinder(0.010, bd + 2 * tp + 0.24, 0, tieY, tz, this.materials.tieRod, 0, Math.PI / 2, 10);
          for (const s of [-1, 1]) {
            this._addBox(this.modelGroup, 0.024, 0.075, 0.075, s * (bd / 2 + tp + 0.065), tieY, tz, this.materials.wingNut, true);
          }
        }
      }
    }

    this._addConcreteBox(bd, hd, Ld, 0, beamBottomY + hd / 2, 0, false);
    const wingW = 0.55;
    this._addConcreteBox(wingW, hs, Ld, -bd / 2 - wingW / 2, beamBottomY + hd - hs / 2, 0, true);
    this._addConcreteBox(wingW, hs, Ld, bd / 2 + wingW / 2, beamBottomY + hd - hs / 2, 0, true);
  }

  _buildColumn(state, presets) {
    const isAlu = state.system === "aluminum";
    const isSteel = state.system === "steel";
    const panel = isAlu ? { t: 18, is_wood: false, id: "alu" } : (isSteel ? { t: 36, is_wood: false, id: "steel" } : getById(presets.panels, state.panel_id, { t: 18, is_wood: true, id: "ply_18" }));
    const rib = isAlu ? { b: 14, h: 63.5, is_wood: false } : (isSteel ? null : getById(presets.joists, state.rib_id, { b: 50, h: 50, is_wood: false }));
    const clampBar = getById(presets.joists, state.clamp_id, { b: 50, h: 50, is_wood: false });

    const bc = clamp((Number(state.b_c) || 300) / 1000, 0.2, 1.8);
    const hc = clamp((Number(state.h_c) || 300) / 1000, 0.2, 1.8);
    const Hc = clamp((Number(state.H_c) || 3600) / 1000, 1.5, 4.4);
    const tp = isSteel ? 0.036 : clamp(panel.t / 1000, 0.016, 0.04);
    const ls = clamp((Number(isAlu ? state.l_rib : state.l_s) || 200) / 1000, 0.12, 1.0);
    const lg = clamp((Number(isAlu ? state.l_clamp : state.l_g) || 500) / 1000, 0.2, 1.6);
    const nClamp = Number(clampBar.bars) >= 2 ? 2 : clamp(Math.round(Number(state.n_clamp_bars) || 2), 1, 3);
    const tieType = isAlu ? (state.tie_type || "ty_xuyen") : "ty_xuyen";

    const rb = rib ? clamp((rib.b || 50) / 1000, 0.018, 0.12) : 0;
    const rh = rib ? clamp((rib.h || 50) / 1000, 0.035, 0.12) : 0;
    const cb = clamp((clampBar.b || 50) / 1000, 0.035, 0.12);
    const ch = clamp((clampBar.h || 100) / 1000, 0.05, 0.15);

    const matPanel = this._panelMat(panel, isAlu);
    const matRib = this._joistMat(rib, 1, isAlu);
    const matClamp = this._joistMat(clampBar, 2, false);

    this._addConcreteBox(hc, Hc, bc, 0, Hc / 2, 0, false);

    this._addBox(this.modelGroup, hc + 2 * tp, Hc, tp, 0, Hc / 2, bc / 2 + tp / 2, matPanel, true);
    this._addBox(this.modelGroup, hc + 2 * tp, Hc, tp, 0, Hc / 2, -bc / 2 - tp / 2, matPanel, true);
    this._addBox(this.modelGroup, tp, Hc, bc, hc / 2 + tp / 2, Hc / 2, 0, matPanel, true);
    this._addBox(this.modelGroup, tp, Hc, bc, -hc / 2 - tp / 2, Hc / 2, 0, matPanel, true);

    if (rib) {
      for (const rx of spacedPositions(hc - rb, ls, 10)) {
        this._addBox(this.modelGroup, rb, Hc, rh, rx, Hc / 2, bc / 2 + tp + rh / 2, matRib, true);
        this._addBox(this.modelGroup, rb, Hc, rh, rx, Hc / 2, -bc / 2 - tp - rh / 2, matRib, true);
      }
      for (const rz of spacedPositions(bc - rb, ls, 10)) {
        this._addBox(this.modelGroup, rh, Hc, rb, hc / 2 + tp + rh / 2, Hc / 2, rz, matRib, true);
        this._addBox(this.modelGroup, rh, Hc, rb, -hc / 2 - tp - rh / 2, Hc / 2, rz, matRib, true);
      }
    }

    // Base kicker track (nẹp chân cột) & 4 vertical corner angle trims
    this._addBox(this.modelGroup, hc + 2 * tp + 0.04, 0.028, 0.016, 0, 0.014, bc / 2 + tp + 0.008, this.materials.propDark);
    this._addBox(this.modelGroup, hc + 2 * tp + 0.04, 0.028, 0.016, 0, 0.014, -bc / 2 - tp - 0.008, this.materials.propDark);
    this._addBox(this.modelGroup, 0.016, 0.028, bc + 2 * tp + 0.04, hc / 2 + tp + 0.008, 0.014, 0, this.materials.propDark);
    this._addBox(this.modelGroup, 0.016, 0.028, bc + 2 * tp + 0.04, -hc / 2 - tp - 0.008, 0.014, 0, this.materials.propDark);
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        this._addBox(this.modelGroup, 0.024, Hc, 0.024, sx * (hc / 2 + tp + 0.004), Hc / 2, sz * (bc / 2 + tp + 0.004), this.materials.propDark);
      }
    }

    // EVEN symmetric vertical clamp spacing — for aluminum, lock clamps at bottom, panelH seam & top joints
    const panelH = clamp((Number(state.panel_h) || 2400) / 1000, 1.2, 3.6);
    const clampYs = isAlu ? aluPanelClampYs(Hc, panelH, lg, 14) : evenRange(0.28, Hc - 0.28, lg, 12);
    if (isAlu && Hc > panelH + 0.05) {
      this._addBox(this.modelGroup, hc + 2 * tp + 0.024, 0.016, 0.010, 0, panelH, bc / 2 + tp + 0.005, this.materials.propDark);
      this._addBox(this.modelGroup, hc + 2 * tp + 0.024, 0.016, 0.010, 0, panelH, -bc / 2 - tp - 0.005, this.materials.propDark);
      this._addBox(this.modelGroup, 0.010, 0.016, bc + 2 * tp + 0.024, hc / 2 + tp + 0.005, panelH, 0, this.materials.propDark);
      this._addBox(this.modelGroup, 0.010, 0.016, bc + 2 * tp + 0.024, -hc / 2 - tp - 0.005, panelH, 0, this.materials.propDark);
    }
    const outX = hc / 2 + tp + rh;
    const outZ = bc / 2 + tp + rh;
    const slot = 0.018;
    const lenX = 2 * (outX + ch) + 0.18;
    const lenZ = 2 * (outZ + ch) + 0.18;
    const hPair = nClamp >= 2 ? 2 * cb + slot : cb;
    const yXOff = hPair / 2 + 0.002;
    const yZOff = -hPair / 2 - 0.002;
    const halfStep = (cb + slot) / 2;
    const barOffs = nClamp >= 2 ? [-halfStep, halfStep] : [0];
    const boltBotOff = yZOff - hPair / 2;
    const boltTopOff = yXOff + hPair / 2;

    for (const cy of clampYs) {
      for (const bOff of barOffs) {
        this._addBox(this.modelGroup, lenX, cb, ch, 0, cy + yXOff + bOff, outZ + ch / 2, matClamp, true);
        this._addBox(this.modelGroup, lenX, cb, ch, 0, cy + yXOff + bOff, -outZ - ch / 2, matClamp, true);
        this._addBox(this.modelGroup, ch, cb, lenZ, outX + ch / 2, cy + yZOff + bOff, 0, matClamp, true);
        this._addBox(this.modelGroup, ch, cb, lenZ, -outX - ch / 2, cy + yZOff + bOff, 0, matClamp, true);
      }
      for (const sx of [-1, 1]) {
        const tx = sx * (outX + ch + 0.045);
        this._addTieHardwareZ(tx, cy + yXOff, bc / 2, outZ + ch, tieType);
        for (const sz of [-1, 1]) {
          this._addCornerLockBolt(sx * (outX + ch / 2), cy + boltBotOff, cy + boltTopOff, sz * (outZ + ch / 2));
        }
      }
    }

    // 2-level push-pull raking props on two perpendicular faces (matching site practice)
    this._addRakingProp([0, 0, outZ + 1.85], [0, Hc * 0.78, outZ + ch + 0.02]);
    this._addRakingProp([0, 0, outZ + 1.05], [0, Hc * 0.38, outZ + ch + 0.02]);
    this._addRakingProp([outX + 1.85, 0, 0], [outX + ch + 0.02, Hc * 0.78, 0]);
    this._addRakingProp([outX + 1.05, 0, 0], [outX + ch + 0.02, Hc * 0.38, 0]);
  }

  _buildWall(state, presets) {
    const isAlu = state.system === "aluminum";
    const isSteel = state.system === "steel";
    const panel = isAlu ? { t: 18, is_wood: false, id: "alu" } : (isSteel ? { t: 36, is_wood: false, id: "steel" } : getById(presets.panels, state.panel_id, { t: 18, is_wood: true, id: "ply_18" }));
    const rib = isAlu ? { b: 14, h: 63.5, is_wood: false } : (isSteel ? null : getById(presets.joists, state.rib_id, { b: 50, h: 50, is_wood: false }));
    const waler = getById(presets.joists, isAlu ? state.clamp_id : state.waler_id, { b: 50, h: 50, is_wood: false });

    const tw = clamp((Number(state.t_w) || 300) / 1000, 0.15, 1.0);
    const Hw = clamp((Number(state.H_w) || 3600) / 1000, 1.5, 4.4);
    const Lw = clamp((Number(state.L_w) || 6000) / 1000, 1.8, 5.2);
    const tp = isSteel ? 0.036 : clamp(panel.t / 1000, 0.016, 0.04);
    const l1 = clamp((Number(isAlu ? state.l_rib : state.l1) || 250) / 1000, 0.15, 1.2);
    const l2 = clamp((Number(isAlu ? state.l_clamp : (isSteel ? state.l1 : state.l2)) || 600) / 1000, 0.25, 2.0);
    const l3 = clamp((Number(isAlu ? state.l_tie : (isSteel ? state.l2 : state.l3)) || 600) / 1000, 0.25, 2.0);
    const nWaler = Number(waler.bars) >= 2 ? 2 : clamp(Math.round(Number(isAlu ? state.n_clamp_bars : state.n_waler_bars) || 2), 1, 3);
    const tieType = isAlu ? (state.tie_type || "ty_xuyen") : "ty_xuyen";
    const panelW = clamp((Number(state.panel_w) || 600) / 1000, 0.3, 1.2);

    const rb = rib ? clamp((rib.b || 50) / 1000, 0.018, 0.12) : 0;
    const rh = rib ? clamp((rib.h || 50) / 1000, 0.035, 0.12) : 0;
    const wb = clamp((waler.b || 50) / 1000, 0.035, 0.12);
    const wh = clamp((waler.h || 100) / 1000, 0.05, 0.15);

    const matPanel = this._panelMat(panel, isAlu);
    const matRib = this._joistMat(rib, 1, isAlu);
    const matWaler = this._joistMat(waler, 2, false);

    this._addConcreteBox(Lw, Hw, tw, 0, Hw / 2, 0, false);

    // Panels both sides with crisp CAD edges
    this._addBox(this.modelGroup, Lw, Hw, tp, 0, Hw / 2, tw / 2 + tp / 2, matPanel, true);
    this._addBox(this.modelGroup, Lw, Hw, tp, 0, Hw / 2, -tw / 2 - tp / 2, matPanel, true);

    // Stop-end formwork panels (ván bịt 2 đầu vách) enclosing concrete & side panel edges
    this._addBox(this.modelGroup, tp, Hw, tw + 2 * tp, -Lw / 2 - tp / 2, Hw / 2, 0, matPanel, true);
    this._addBox(this.modelGroup, tp, Hw, tw + 2 * tp, Lw / 2 + tp / 2, Hw / 2, 0, matPanel, true);

    // Modular panel vertical joint seams + pin & wedge clips (chốt nêm ghép tấm)
    const clipYs = isAlu || isSteel ? evenRange(0.35, Hw - 0.35, 0.65, 6) : [];
    if (isAlu || isSteel) {
      const seamXs = evenRange(-Lw / 2, Lw / 2, panelW, 14);
      for (const sx of seamXs) {
        if (Math.abs(sx) >= Lw / 2 - 0.02) continue;
        this._addBox(this.modelGroup, 0.014, Hw, 0.008, sx, Hw / 2, tw / 2 + tp + 0.004, this.materials.propDark);
        this._addBox(this.modelGroup, 0.014, Hw, 0.008, sx, Hw / 2, -tw / 2 - tp - 0.004, this.materials.propDark);
        for (const cy of clipYs) {
          this._addBox(this.modelGroup, 0.028, 0.016, 0.022, sx, cy, tw / 2 + tp + 0.011, this.materials.wedgePin, true);
          this._addBox(this.modelGroup, 0.028, 0.016, 0.022, sx, cy, -tw / 2 - tp - 0.011, this.materials.wedgePin, true);
        }
      }
    }

    // Base kicker track (nẹp chân vách)
    this._addBox(this.modelGroup, Lw + 2 * tp + 0.04, 0.028, 0.016, 0, 0.014, tw / 2 + tp + 0.008, this.materials.propDark);
    this._addBox(this.modelGroup, Lw + 2 * tp + 0.04, 0.028, 0.016, 0, 0.014, -tw / 2 - tp - 0.008, this.materials.propDark);
    this._addBox(this.modelGroup, 0.016, 0.028, tw + 2 * tp + 0.04, -Lw / 2 - tp - 0.008, 0.014, 0, this.materials.propDark);
    this._addBox(this.modelGroup, 0.016, 0.028, tw + 2 * tp + 0.04, Lw / 2 + tp + 0.008, 0.014, 0, this.materials.propDark);

    // 4 External corner angle trims (thanh V góc ngoài) + corner pin-wedge clips
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        const cx = sx * (Lw / 2 + tp + 0.004);
        const cz = sz * (tw / 2 + tp + 0.004);
        this._addBox(this.modelGroup, 0.024, Hw, 0.024, cx, Hw / 2, cz, this.materials.propDark);
        for (const cy of clipYs) {
          this._addBox(this.modelGroup, 0.028, 0.016, 0.022, cx + sx * 0.006, cy, cz + sz * 0.006, this.materials.wedgePin, true);
        }
      }
    }

    // 3 Top spreader bars (cữ giữ bề rộng đỉnh vách)
    for (const spX of [-Lw * 0.35, 0, Lw * 0.35]) {
      this._addBox(this.modelGroup, 0.032, 0.016, tw + 2 * tp + 0.04, spX, Hw + 0.008, 0, this.materials.propDark, true);
    }

    // Vertical ribs spaced evenly (front/back + both stop-end faces)
    if (rib) {
      const ribXs = evenRange(-Lw / 2 + rb / 2, Lw / 2 - rb / 2, l1, 24);
      for (const rx of ribXs) {
        this._addBox(this.modelGroup, rb, Hw, rh, rx, Hw / 2, tw / 2 + tp + rh / 2, matRib, true);
        this._addBox(this.modelGroup, rb, Hw, rh, rx, Hw / 2, -tw / 2 - tp - rh / 2, matRib, true);
      }
      const endRibZs = evenRange(-tw / 2 + rb / 2, tw / 2 - rb / 2, l1, 6);
      for (const rz of endRibZs) {
        this._addBox(this.modelGroup, rh, Hw, rb, -Lw / 2 - tp - rh / 2, Hw / 2, rz, matRib, true);
        this._addBox(this.modelGroup, rh, Hw, rb, Lw / 2 + tp + rh / 2, Hw / 2, rz, matRib, true);
      }
    }

    // EVEN symmetric horizontal walers — tight-paired orthogonal stacking (X-pair above Z-pair) + corner bolts + end lock ties
    const outX = Lw / 2 + tp + rh;
    const outZ = tw / 2 + tp + rh;
    const slot = 0.018;
    const walerLen = 2 * (outX + wh) + 0.22;
    const endWalerLen = 2 * (outZ + wh) + 0.18;
    const panelH = clamp((Number(state.panel_h) || 2400) / 1000, 1.2, 3.6);
    const walerYs = isAlu ? aluPanelClampYs(Hw, panelH, l2, 14) : evenRange(0.32, Hw - 0.32, l2, 10);
    if (isAlu && Hw > panelH + 0.05) {
      this._addBox(this.modelGroup, Lw + 2 * tp + 0.024, 0.016, 0.010, 0, panelH, tw / 2 + tp + 0.005, this.materials.propDark);
      this._addBox(this.modelGroup, Lw + 2 * tp + 0.024, 0.016, 0.010, 0, panelH, -tw / 2 - tp - 0.005, this.materials.propDark);
    }
    const tieXs = evenRange(-Lw / 2 + 0.28, Lw / 2 - 0.28, l3, 14);
    const hPair = nWaler >= 2 ? 2 * wb + slot : wb;
    const yXOff = hPair / 2 + 0.002;
    const yZOff = -hPair / 2 - 0.002;
    const halfStep = (wb + slot) / 2;
    const barOffs = nWaler >= 2 ? [-halfStep, halfStep] : [0];
    const boltBotOff = yZOff - hPair / 2;
    const boltTopOff = yXOff + hPair / 2;

    for (const wy of walerYs) {
      for (const bOff of barOffs) {
        this._addBox(this.modelGroup, walerLen, wb, wh, 0, wy + yXOff + bOff, outZ + wh / 2, matWaler, true);
        this._addBox(this.modelGroup, walerLen, wb, wh, 0, wy + yXOff + bOff, -outZ - wh / 2, matWaler, true);
        this._addBox(this.modelGroup, wh, wb, endWalerLen, -outX - wh / 2, wy + yZOff + bOff, 0, matWaler, true);
        this._addBox(this.modelGroup, wh, wb, endWalerLen, outX + wh / 2, wy + yZOff + bOff, 0, matWaler, true);
      }
      // Internal ties through concrete wall — centered in the 18 mm slot of the X-pair
      for (const tx of tieXs) {
        this._addTieHardwareZ(tx, wy + yXOff, tw / 2, outZ + wh, tieType);
      }
      // External end-clamping tie rods + 4 corner vertical lock bolts
      for (const sx of [-1, 1]) {
        this._addTieHardwareZ(sx * (outX + wh + 0.055), wy + yXOff, 0, outZ + wh, "ty_xuyen");
        for (const sz of [-1, 1]) {
          this._addCornerLockBolt(sx * (outX + wh / 2), wy + boltBotOff, wy + boltTopOff, sz * (outZ + wh / 2));
        }
      }
    }

    // Diagonal push-pull raking props stabilizing the wall
    const braceXs = Lw >= 2.4 ? [-Lw * 0.28, Lw * 0.28] : [0];
    for (const bx of braceXs) {
      this._addRakingProp([bx, 0, outZ + wh + 1.55], [bx, Hw * 0.72, outZ + wh + 0.02]);
      this._addRakingProp([bx, 0, -outZ - wh - 1.55], [bx, Hw * 0.72, -outZ - wh - 0.02]);
    }
  }

  _getModelBox() {
    const box = new THREE.Box3();
    box.expandByObject(this.modelGroup);
    if (this.concreteGroup.children.length > 0) box.expandByObject(this.concreteGroup);
    return box;
  }

  setView(mode = "iso") {
    const box = this._getModelBox();
    if (box.isEmpty()) return;
    const center = new THREE.Vector3();
    const size = new THREE.Vector3();
    box.getCenter(center);
    box.getSize(size);
    const maxDim = Math.max(size.x, size.y, size.z, 1.5);
    const dist = maxDim * 1.62;

    this.controls.target.copy(center);
    if (mode === "front") {
      this.camera.position.set(center.x, center.y + size.y * 0.05, center.z + dist * 1.08);
    } else if (mode === "top") {
      this.camera.position.set(center.x, center.y + dist * 1.28, center.z + 0.01);
    } else {
      this.camera.position.set(center.x + dist * 0.72, center.y + dist * 0.48, center.z + dist * 0.78);
    }
    this.camera.lookAt(center);
    this.controls.update();
  }

  update(element, presets, state) {
    if (!presets || !state) return;
    const elementChanged = this.currentElement !== element;
    this.currentElement = element;
    this._clearModel();
    if (element === "slab") this._buildSlab(state, presets);
    else if (element === "beam") this._buildBeam(state, presets);
    else if (element === "column") this._buildColumn(state, presets);
    else if (element === "wall") this._buildWall(state, presets);
    this.concreteGroup.visible = this.concreteVisible;
    if (elementChanged) this.setView("iso");
  }
}
