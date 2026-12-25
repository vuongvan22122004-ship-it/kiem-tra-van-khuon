/* Formwork Checking Web App (TCVN 4453:1995) — Button Pickers + Categorized Joist Modal */
import { FormworkViewer3D } from "./viewer3d.js";

const ELEMENT_LABELS = { slab: "Sàn", beam: "Dầm", column: "Cột", wall: "Vách" };

let PRESETS = null;
let CURRENT_SYSTEM = "plywood"; // "plywood" | "steel" | "aluminum"
let CURRENT_ELEMENT = "slab";
let STATE_BY_SYS = { plywood: {}, steel: {}, aluminum: {} };
let LAST_RESULT = null;
let DEBOUNCE_TIMER = null;
let VIEWER_3D = null;

// Modal picker state
let ACTIVE_PICK_KEY = null;
let ACTIVE_PICK_CAT = "all";

// Auth & Pro Plan state
let AUTH_USER = null;
let BILLING_CONFIG = { plans: [], free_word_limit: 2, demo_billing: true };
let CURRENT_ORDER = null;
let AUTH_MODE = "login";
let POST_AUTH_ACTION = null;

function formatVnd(n) {
  return Number(n || 0).toLocaleString("vi-VN") + "đ";
}

// Crisp inline Lucide-style SVG icons (no emojis)
const ICONS = {
  star: `<svg class="ic-sm" viewBox="0 0 24 24" aria-hidden="true"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>`,
  user: `<svg class="ic-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`,
  pdf: `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>`,
  cube: `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/></svg>`,
  download: `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`,
  check: `<svg class="ic-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>`,
  alert: `<svg class="ic-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`,
  sparkles: `<svg class="ic-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3z"/></svg>`,
};
let CHECKS_FILTER_FAIL_ONLY = false;
let LAST_OPTIMIZE_DATA = null;

function renderAuthUi() {
  const area = document.getElementById("authArea");
  if (area) {
    if (!AUTH_USER) {
      area.innerHTML = `
        <button type="button" id="openProBtn" class="btn-pro-cta" title="Xem các gói Pro">${ICONS.star}<span>Pro</span></button>
        <button type="button" id="openAuthBtn" class="btn-outline">${ICONS.user}<span>Đăng nhập</span></button>
      `;
      area.querySelector("#openProBtn")?.addEventListener("click", () => openProModal(""));
      area.querySelector("#openAuthBtn")?.addEventListener("click", () => openAuthModal("login", "", null));
    } else {
      const isAdm = Boolean(AUTH_USER.is_admin);
      const badge = isAdm
        ? `<span class="plan-badge pro" title="Toàn quyền Admin Pro vĩnh viễn">ADMIN • PRO</span>`
        : AUTH_USER.is_pro
          ? `<span class="plan-badge pro" title="Còn ${AUTH_USER.pro_days_left} ngày sử dụng Pro">PRO • ${AUTH_USER.pro_days_left}n</span>`
          : `<span class="plan-badge free" title="Còn ${AUTH_USER.free_word_remaining}/${AUTH_USER.free_word_limit} lượt xuất Word miễn phí">FREE</span>`;
      const adminLink = isAdm
        ? `<a href="/admin" class="btn-outline" style="text-decoration:none;" title="Mở trang quản trị">Admin</a>`
        : "";
      const upgradeBtn = AUTH_USER.is_pro
        ? ""
        : `<button type="button" id="openProBtn" class="btn-pro-cta" title="Nâng cấp gói Pro">${ICONS.star}<span>Nâng cấp</span></button>`;
      area.innerHTML = `
        ${adminLink}
        ${upgradeBtn}
        <button type="button" id="userPillBtn" class="user-pill" title="${esc(AUTH_USER.email)} — nhấn để xem gói tài khoản">
          <span class="up-name">${esc(AUTH_USER.full_name)}</span>
          ${badge}
        </button>
        <button type="button" id="logoutBtn" class="btn-outline btn-logout" title="Đăng xuất">Thoát</button>
      `;
      area.querySelector("#openProBtn")?.addEventListener("click", () => openProModal(""));
      area.querySelector("#userPillBtn")?.addEventListener("click", () => openProModal(""));
      area.querySelector("#logoutBtn")?.addEventListener("click", handleLogout);
    }
  }

  // Update mini PRO tags / tooltips on gated buttons
  const pdfBtn = document.getElementById("openPdfBtn");
  const isPro = Boolean(AUTH_USER && AUTH_USER.is_pro);
  if (pdfBtn) {
    pdfBtn.innerHTML = isPro
      ? `${ICONS.pdf}<span>Nhập PDF</span>`
      : `${ICONS.pdf}<span>Nhập PDF</span><span class="pro-tag-mini">PRO</span>`;
  }
  const ifcBtn = document.getElementById("exportIfcBtn");
  if (ifcBtn) {
    ifcBtn.innerHTML = isPro
      ? `${ICONS.cube}<span>Xuất Revit (.ifc)</span>`
      : `${ICONS.cube}<span>Xuất Revit (.ifc)</span><span class="pro-tag-mini">PRO</span>`;
    ifcBtn.title = isPro
      ? "Xuất file BIM IFC2X3 — mở trực tiếp trên mọi phiên bản Revit 2019 → mới nhất"
      : "Tính năng gói Pro — nhấn để nâng cấp & mở khóa";
  }
  const wordBtn = document.getElementById("exportWordBtn");
  if (wordBtn) {
    if (isPro) {
      wordBtn.title = "Tài khoản Pro — xuất thuyết minh Word không giới hạn";
    } else if (AUTH_USER) {
      wordBtn.title = `Tài khoản Miễn phí — còn ${AUTH_USER.free_word_remaining}/${AUTH_USER.free_word_limit} lượt xuất Word`;
    } else {
      wordBtn.title = `Đăng nhập để xuất Word (tặng ${BILLING_CONFIG.free_word_limit || 2} lượt miễn phí)`;
    }
  }
  document.querySelectorAll(".pro-opt-card .pro-tag-mini").forEach((tag) => {
    tag.classList.toggle("hidden", isPro);
  });
}

async function refreshAuth() {
  try {
    const res = await fetch("/api/auth/me");
    if (!res.ok) return;
    const data = await res.json();
    AUTH_USER = data.user || null;
    BILLING_CONFIG = {
      plans: data.plans || [],
      free_word_limit: data.free_word_limit ?? 2,
      demo_billing: Boolean(data.demo_billing),
      bank_name: data.bank_name || "",
      bank_account: data.bank_account || "",
      bank_owner: data.bank_owner || "",
    };
    renderAuthUi();
  } catch (_) {}
}

function setAuthMode(mode) {
  AUTH_MODE = mode === "register" ? "register" : "login";
  document.querySelectorAll(".auth-tab").forEach((b) => b.classList.toggle("active", b.dataset.authMode === AUTH_MODE));
  const nameWrap = document.getElementById("authNameWrap");
  const submitBtn = document.getElementById("authSubmitBtn");
  if (nameWrap) nameWrap.classList.toggle("hidden", AUTH_MODE !== "register");
  if (submitBtn) submitBtn.textContent = AUTH_MODE === "register" ? "Đăng ký miễn phí" : "Đăng nhập";
  const errEl = document.getElementById("authError");
  if (errEl) errEl.classList.add("hidden");
}

function openAuthModal(mode = "login", reasonMsg = "", afterAction = null) {
  POST_AUTH_ACTION = afterAction;
  setAuthMode(mode);
  const msgEl = document.getElementById("authMessage");
  if (msgEl) {
    if (reasonMsg) {
      msgEl.textContent = reasonMsg;
      msgEl.classList.remove("hidden");
    } else {
      msgEl.classList.add("hidden");
    }
  }
  document.getElementById("authError")?.classList.add("hidden");
  document.getElementById("authModal")?.classList.remove("hidden");
}

function closeAuthModal() {
  document.getElementById("authModal")?.classList.add("hidden");
}

async function handleAuthSubmit(e) {
  e.preventDefault();
  const errEl = document.getElementById("authError");
  const submitBtn = document.getElementById("authSubmitBtn");
  const email = document.getElementById("authEmail").value.trim();
  const password = document.getElementById("authPassword").value;
  const full_name = document.getElementById("authFullName").value.trim();

  errEl.classList.add("hidden");
  submitBtn.disabled = true;
  const orig = submitBtn.textContent;
  submitBtn.textContent = "Đang xử lý...";

  try {
    const endpoint = AUTH_MODE === "register" ? "/api/auth/register" : "/api/auth/login";
    const body = AUTH_MODE === "register" ? { email, password, full_name } : { email, password };
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không thể xác thực tài khoản.");
    AUTH_USER = data.user;
    renderAuthUi();
    closeAuthModal();
    document.getElementById("authPassword").value = "";
    if (POST_AUTH_ACTION) {
      const fn = POST_AUTH_ACTION;
      POST_AUTH_ACTION = null;
      fn();
    }
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = orig;
  }
}

async function handleLogout() {
  try {
    await fetch("/api/auth/logout", { method: "POST" });
  } catch (_) {}
  AUTH_USER = null;
  CURRENT_ORDER = null;
  renderAuthUi();
}

function renderProPlans() {
  const grid = document.getElementById("proPlansGrid");
  if (!grid) return;
  const plans = BILLING_CONFIG.plans || [];
  grid.innerHTML = plans
    .map(
      (p) => `
      <div class="pro-plan-card ${p.popular ? "popular" : ""}">
        <div class="ppc-badge">${esc(p.badge || "")}</div>
        <div class="ppc-name">${esc(p.name)}</div>
        <div class="ppc-price">${formatVnd(p.amount_vnd)}<span> / ${p.duration_days} ngày</span></div>
        <ul class="ppc-features">
          ${(p.features || []).map((f) => `<li>✓ ${esc(f)}</li>`).join("")}
        </ul>
        <button type="button" class="btn-pick-plan" data-plan-id="${esc(p.id)}">Chọn gói này</button>
      </div>`
    )
    .join("");

  grid.querySelectorAll("[data-plan-id]").forEach((btn) => {
    btn.addEventListener("click", () => selectProPlan(btn.dataset.planId));
  });
}

function openProModal(reasonMsg = "") {
  const statusEl = document.getElementById("proStatusBanner");
  if (statusEl) {
    if (AUTH_USER && AUTH_USER.is_admin) {
      statusEl.className = "pro-status-banner is-pro";
      statusEl.innerHTML = `${ICONS.star} <strong>Tài khoản Admin (Chủ web)</strong> — toàn bộ tính năng Pro đã được mở khóa vĩnh viễn!`;
    } else if (AUTH_USER && AUTH_USER.is_pro) {
      const expStr = AUTH_USER.pro_expires_at ? new Date(AUTH_USER.pro_expires_at).toLocaleDateString("vi-VN") : "";
      statusEl.className = "pro-status-banner is-pro";
      statusEl.innerHTML = `${ICONS.star} Tài khoản <strong>${esc(AUTH_USER.full_name)}</strong> đang dùng <strong>${esc(AUTH_USER.plan_name)}</strong> (còn <strong>${AUTH_USER.pro_days_left} ngày</strong>, hết hạn ${expStr}). Bạn có thể gia hạn thêm bên dưới.`;
    } else if (AUTH_USER) {
      statusEl.className = "pro-status-banner";
      statusEl.innerHTML = `Tài khoản <strong>${esc(AUTH_USER.full_name)}</strong> (Miễn phí) — còn <strong>${AUTH_USER.free_word_remaining}/${AUTH_USER.free_word_limit}</strong> lượt xuất Word miễn phí.`;
    } else {
      statusEl.className = "pro-status-banner";
      statusEl.innerHTML = `Bạn chưa đăng nhập. Hãy chọn gói hoặc đăng nhập để nhận <strong>${BILLING_CONFIG.free_word_limit || 2} lượt xuất Word miễn phí</strong>.`;
    }
  }
  const reasonEl = document.getElementById("proReasonBanner");
  if (reasonEl) {
    if (reasonMsg) {
      reasonEl.textContent = reasonMsg;
      reasonEl.classList.remove("hidden");
    } else {
      reasonEl.classList.add("hidden");
    }
  }
  document.getElementById("proPlansGrid")?.classList.remove("hidden");
  document.getElementById("proPaymentBox")?.classList.add("hidden");
  renderProPlans();
  document.getElementById("proModal")?.classList.remove("hidden");
}

function closeProModal() {
  document.getElementById("proModal")?.classList.add("hidden");
}

async function selectProPlan(planId) {
  if (!AUTH_USER) {
    closeProModal();
    openAuthModal("register", "Đăng ký hoặc đăng nhập để tạo mã VietQR nâng cấp gói Pro.", () => openProModal(""));
    return;
  }
  const reasonEl = document.getElementById("proReasonBanner");
  try {
    const res = await fetch("/api/billing/create-order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plan_id: planId }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không tạo được đơn hàng.");
    CURRENT_ORDER = data.order;
    document.getElementById("proQrImg").src = CURRENT_ORDER.qr_url;
    document.getElementById("proPayTitle").textContent = `Thanh toán ${CURRENT_ORDER.plan_name} (${CURRENT_ORDER.duration_days} ngày)`;
    document.getElementById("proBankName").textContent = CURRENT_ORDER.bank_name;
    document.getElementById("proBankAcc").textContent = CURRENT_ORDER.bank_account;
    document.getElementById("proBankOwner").textContent = CURRENT_ORDER.bank_owner;
    document.getElementById("proPayAmount").textContent = formatVnd(CURRENT_ORDER.amount_vnd);
    document.getElementById("proOrderCode").textContent = CURRENT_ORDER.order_code;
    const demoBtn = document.getElementById("demoConfirmPayBtn");
    if (demoBtn) demoBtn.classList.toggle("hidden", !BILLING_CONFIG.demo_billing);
    document.getElementById("proPlansGrid").classList.add("hidden");
    document.getElementById("proPaymentBox").classList.remove("hidden");
    if (reasonEl) reasonEl.classList.add("hidden");
  } catch (err) {
    if (reasonEl) {
      reasonEl.textContent = err.message;
      reasonEl.classList.remove("hidden");
    }
  }
}

async function demoConfirmOrder() {
  if (!CURRENT_ORDER) return;
  const btn = document.getElementById("demoConfirmPayBtn");
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Đang kích hoạt...";
  try {
    const res = await fetch("/api/billing/demo-confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ order_code: CURRENT_ORDER.order_code }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không kích hoạt được gói Pro.");
    AUTH_USER = data.user;
    renderAuthUi();
    closeProModal();
    showError("");
  } catch (err) {
    const note = document.getElementById("proPayNote");
    if (note) note.textContent = "Lỗi: " + err.message;
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
}

function tryOpenPdfModal() {
  if (!AUTH_USER) {
    openAuthModal("login", "Đăng nhập để sử dụng tính năng nhập bản vẽ PDF tự động.", tryOpenPdfModal);
    return;
  }
  if (!AUTH_USER.is_pro) {
    openProModal("Nhập bản vẽ PDF tự động là tính năng thuộc gói Pro.");
    return;
  }
  document.getElementById("pdfModal").classList.remove("hidden");
}

// Beginner-friendly Step-by-Step Input Mode
const INPUT_MODE_KEY = "vk_input_mode";
let INPUT_MODE = "wizard"; // "wizard" | "all"
let WIZARD_STEP = 1; // 1..4

const WIZARD_TIPS = {
  1: "Bước 1/4: Chọn loại cấu kiện (Sàn, Dầm, Cột, Vách) và hệ ván khuôn bạn muốn tính. Mô hình 3D ở giữa sẽ tự cập nhật ngay!",
  2: "Bước 2/4: Nhập kích thước cấu kiện theo bản vẽ (đơn vị mm). Có thể bỏ qua nếu giữ thông số mẫu.",
  3: "Bước 3/4: Nhấn chọn loại ván, xà gồ / gông (có cả loại 2× gộp), cột chống và hệ liên kết chịu kéo.",
  4: "Bước 4/4: Chỉnh khoảng cách bố trí (mm) và sơ đồ tính đến khi đạt 100% (màu xanh) để xuất Word & Revit!",
};

const ELEM_CARDS = [
  { id: "slab", title: "Sàn", sub: "Bản sàn BTCT" },
  { id: "beam", title: "Dầm", sub: "Đáy & thành dầm" },
  { id: "column", title: "Cột", sub: "Ván khuôn cột" },
  { id: "wall", title: "Vách", sub: "Vách BTCT 2 mặt" },
];

const SYS_CARDS = [
  { id: "plywood", title: "Gỗ phủ phim", sub: "Truyền thống • 2 lớp xà gồ" },
  { id: "steel", title: "Thép định hình", sub: "Có gân • 1 lớp xà gồ" },
  { id: "aluminum", title: "Nhôm GETO", sub: "Hợp kim 6061-T6 • Chuyên dụng" },
];

const SYS_LABELS = { plywood: "Gỗ phủ phim", steel: "Thép định hình", aluminum: "Nhôm GETO" };

function loadInputMode() {
  try {
    const saved = localStorage.getItem(INPUT_MODE_KEY);
    if (saved === "wizard" || saved === "all") INPUT_MODE = saved;
  } catch (_) {}
}

function saveInputMode() {
  try {
    localStorage.setItem(INPUT_MODE_KEY, INPUT_MODE);
  } catch (_) {}
}

function updateWizardChrome() {
  const isWiz = INPUT_MODE === "wizard";
  document.querySelectorAll(".imode-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.imode === INPUT_MODE);
  });
  const sysWrap = document.getElementById("systemSwitchWrap");
  const stepper = document.getElementById("wizardStepper");
  const tip = document.getElementById("wizardTip");
  const footer = document.getElementById("wizardFooter");

  if (sysWrap) sysWrap.classList.toggle("hidden", isWiz);
  if (stepper) stepper.classList.toggle("hidden", !isWiz);
  if (tip) {
    tip.classList.toggle("hidden", !isWiz);
    if (isWiz) tip.textContent = WIZARD_TIPS[WIZARD_STEP] || "";
  }
  if (footer) footer.classList.toggle("hidden", !isWiz);

  if (isWiz) {
    document.querySelectorAll("#wizardStepper .wstep-btn").forEach((b) => {
      const n = Number(b.dataset.wstep);
      b.classList.toggle("active", n === WIZARD_STEP);
      b.classList.toggle("done", n < WIZARD_STEP);
    });
    const prevBtn = document.getElementById("wizPrevBtn");
    const nextBtn = document.getElementById("wizNextBtn");
    const label = document.getElementById("wizStepLabel");
    if (prevBtn) prevBtn.disabled = WIZARD_STEP <= 1;
    if (label) label.textContent = `Bước ${WIZARD_STEP} / 4`;
    if (nextBtn) nextBtn.textContent = WIZARD_STEP < 4 ? "Tiếp theo →" : "↺ Nhập lại từ B1";
  }
}

function updateWizardFinalStatus(data) {
  const box = document.getElementById("wizardFinalStatus");
  if (!box) return;
  if (!data) {
    box.className = "wiz-final-status";
    box.innerHTML = `<div class="wfs-title">Đang tính toán kiểm tra...</div>`;
    return;
  }
  if (data.overall_pass) {
    box.className = "wiz-final-status pass";
    box.innerHTML = `
      <div class="wfs-title">${ICONS.check} ĐẠT TẤT CẢ (${data.passed_count}/${data.total_checks})</div>
      <div class="wfs-sub">Sẵn sàng xuất thuyết minh Word (.docx) hoặc mô hình Revit (.ifc).</div>
      <div class="wfs-actions">
        <button type="button" class="btn-export-ifc" id="wizQuickIfcBtn">Xuất Revit (.ifc)</button>
        <button type="button" class="btn-export" id="wizQuickWordBtn">Xuất Word (.docx)</button>
      </div>`;
    box.querySelector("#wizQuickIfcBtn")?.addEventListener("click", exportIfc);
    box.querySelector("#wizQuickWordBtn")?.addEventListener("click", exportWord);
  } else {
    const nFail = data.total_checks - data.passed_count;
    const names = (data.failed_names || []).join("; ");
    box.className = "wiz-final-status fail";
    box.innerHTML = `
      <div class="wfs-title">${ICONS.alert} CHƯA ĐẠT (${nFail}/${data.total_checks} mục)</div>
      <div class="wfs-sub">${fmtMathHtml(names)}.<br/>Mẹo: giảm khoảng cách l<sub>1</sub>, l<sub>2</sub>, l<sub>3</sub> hoặc quay lại Bước 3 chọn tiết diện lớn hơn (2× gộp / tăng D ty).</div>`;
  }
}

// UI Theme / Appearance settings (persisted in localStorage)
const SETTINGS_KEY = "vk_ui_settings";
const DEFAULT_SETTINGS = { theme: "light", accent: "navy", font: "sans", size: "md" };
let UI_SETTINGS = { ...DEFAULT_SETTINGS };

function loadSettings() {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (raw) UI_SETTINGS = { ...DEFAULT_SETTINGS, ...JSON.parse(raw) };
  } catch (_) {}
  applySettings();
}

function saveSettings() {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(UI_SETTINGS));
  } catch (_) {}
}

function applySettings() {
  const root = document.documentElement;
  root.setAttribute("data-theme", UI_SETTINGS.theme);
  root.setAttribute("data-accent", UI_SETTINGS.accent);
  root.setAttribute("data-font", UI_SETTINGS.font);
  root.setAttribute("data-size", UI_SETTINGS.size);

  document.querySelectorAll("[data-set-key]").forEach((btn) => {
    const k = btn.dataset.setKey;
    const v = btn.dataset.setVal;
    btn.classList.toggle("active", UI_SETTINGS[k] === v);
  });

  if (VIEWER_3D && typeof VIEWER_3D.setTheme === "function") {
    VIEWER_3D.setTheme(UI_SETTINGS.theme === "dark");
  }
}

function esc(str) {
  return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

const MATH_RE = /([A-Za-zÀ-ỹστρφγλμ]+)(?:_([A-Za-z0-9À-ỹ]+)|\^([0-9]+))|([0-9]+)\^([0-9]+)/g;
function fmtMathHtml(text) {
  const safe = esc(text);
  return safe.replace(MATH_RE, (match, base, sub, sup, num, nsup) => {
    if (base !== undefined) {
      if (sub !== undefined) return `${base}<sub>${sub}</sub>`;
      if (sup !== undefined) return `${base}<sup>${sup}</sup>`;
    }
    if (num !== undefined && nsup !== undefined) return `${num}<sup>${nsup}</sup>`;
    return match;
  });
}

function getActiveState() {
  return STATE_BY_SYS[CURRENT_SYSTEM][CURRENT_ELEMENT];
}

function showError(msg) {
  const box = document.getElementById("errorBox");
  if (!msg) {
    box.classList.add("hidden");
    box.textContent = "";
    return;
  }
  box.textContent = msg;
  box.classList.remove("hidden");
}

function numField(key, label, val, opts = {}) {
  const step = opts.step ?? "any";
  const min = opts.min ?? "0";
  const hint = opts.hint ? `<div class="field-hint">${fmtMathHtml(opts.hint)}</div>` : "";
  return `
    <div class="field ${opts.full ? "full" : ""}">
      <label for="f_${key}">${fmtMathHtml(label)}</label>
      <input id="f_${key}" data-key="${key}" data-type="number" type="number" step="${step}" min="${min}" value="${esc(val)}" />
      ${hint}
    </div>
  `;
}

/** Tactile inline button-grid picker (zero native <select>!) */
function buttonPicker(key, label, items, selectedId, formatTitle, formatSub, cols = 2) {
  const clsCols = cols === 3 ? "choice-grid cols-3" : "choice-grid";
  const btns = items
    .map((it) => {
      const val = it.id ?? it.value;
      const active = String(val) === String(selectedId) ? "active" : "";
      const sub = formatSub ? `<span class="cb-sub">${fmtMathHtml(formatSub(it))}</span>` : "";
      return `
        <button type="button" class="choice-btn ${active}" data-pick-key="${esc(key)}" data-pick-val="${esc(val)}">
          <span class="cb-title">${fmtMathHtml(formatTitle(it))}</span>
          ${sub}
        </button>`;
    })
    .join("");
  return `
    <div class="field full">
      <label>${fmtMathHtml(label)}</label>
      <div class="${clsCols}">${btns}</div>
    </div>
  `;
}

/** Joist / Rib / Clamp picker card with quick-toggle buttons + opens categorized modal */
function joistPicker(key, label, selectedId, quickIds) {
  const j = PRESETS.joists.find((it) => it.id === selectedId) || PRESETS.joists[0];
  const is2x = Number(j.bars) >= 2;
  const badge = is2x ? `<span class="badge-2x">2× gộp</span>` : "";
  const quickBtns = quickIds
    .map((qid) => {
      const q = PRESETS.joists.find((it) => it.id === qid);
      if (!q) return "";
      const active = q.id === selectedId ? "active" : "";
      return `<button type="button" class="quick-btn ${active}" data-pick-key="${esc(key)}" data-pick-val="${esc(q.id)}" title="${esc(q.name)}">${esc(q.short || q.name)}</button>`;
    })
    .join("");

  return `
    <div class="field full">
      <label>${fmtMathHtml(label)}</label>
      <button type="button" class="joist-picker-btn" data-open-joist="${esc(key)}" data-modal-title="${esc(label)}">
        <span class="jp-info">
          <span class="jp-name">${esc(j.name)} ${badge}</span>
          <span class="jp-meta">W = ${(j.W / 1e3).toFixed(1)}k mm<sup>3</sup> &bull; J = ${(j.I / 1e3).toFixed(0)}k mm<sup>4</sup></span>
        </span>
        <span class="jp-cta">Đổi (${PRESETS.joists.length}) ▾</span>
      </button>
      <div class="quick-row">${quickBtns}</div>
    </div>
  `;
}

function schemeButtons(s) {
  return `
    <div class="form-section-title">Sơ đồ tính &amp; Giới hạn võng</div>
    <div class="field-grid">
      ${buttonPicker(
        "scheme",
        "Sơ đồ tính toán",
        [
          { value: "simple", title: "1 nhịp", sub: "ql^2/8 • 5/384" },
          { value: "two_span", title: "2 nhịp", sub: "ql^2/8 • 1/185" },
          { value: "continuous", title: "≥ 3 nhịp", sub: "ql^2/9 • 1/128" },
        ],
        s.scheme,
        (x) => x.title,
        (x) => x.sub,
        3
      )}
      ${buttonPicker(
        "deflection_ratio",
        "Độ võng cho phép [f]",
        [
          { value: 400, title: "l / 400", sub: "Lộ diện" },
          { value: 250, title: "l / 250", sub: "Che khuất" },
        ],
        Number(s.deflection_ratio),
        (x) => x.title,
        (x) => x.sub,
        2
      )}
    </div>
  `;
}

function renderSteelForm(s) {
  const panelBtn = () => buttonPicker("panel_id", "Tấm thép định hình (có gân)", PRESETS.steel_panels, s.panel_id, (p) => p.short || p.name, (p) => `W=${(p.W_1m / 1e3).toFixed(1)}k`, 2);
  const propBtn = () => buttonPicker("prop_id", "Hệ cột chống", PRESETS.props, s.prop_id, (p) => p.short || p.name, (p) => `[N]=${p.capacity_kn}kN`, 3);
  const tieBtn = () => buttonPicker("tie_id", "Ty ren", PRESETS.tie_rods, s.tie_id, (t) => t.short || t.name, (t) => `${t.capacity_kn}kN`, 3);

  const steelInfo = `<div class="info-note">
    Tấm thép định hình đã có gân tăng cứng quanh biên — chỉ cần <b>1 lớp xà gồ / gông đỡ</b> trực tiếp.
  </div>`;

  if (CURRENT_ELEMENT === "slab") {
    return {
      noteHtml: steelInfo,
      dimsHtml: `
        <div class="form-section-title">Kích thước ô sàn</div>
        <div class="field-grid">
          ${numField("h_s", "Dày sàn h_s (mm)", s.h_s, { step: 10 })}
          ${numField("g_vk", "Tải tấm thép g_vk (kN/m^2)", s.g_vk, { step: 0.05 })}
          ${numField("span_b", "Rộng B (mm)", s.span_b, { step: 100 })}
          ${numField("span_l", "Dài L (mm)", s.span_l, { step: 100 })}
        </div>`,
      matHtml: `
        <div class="form-section-title">Chọn vật liệu (1 lớp xà gồ)</div>
        <div class="field-grid">
          ${panelBtn()}
          ${joistPicker("joist_id", "Xà gồ đỡ (1 lớp duy nhất)", s.joist_id, ["box_50x100x2.0", "box2_50x100x2.0", "steel_I100"])}
          ${propBtn()}
        </div>`,
      layoutHtml: `
        <div class="form-section-title">Khoảng cách bố trí (mm)</div>
        <div class="field-grid">
          ${numField("l1", "Bước xà gồ l_1", s.l1, { step: 50 })}
          ${numField("l2", "Bước cột chống l_2", s.l2, { step: 100 })}
        </div>
        ${schemeButtons(s)}`,
    };
  }
  if (CURRENT_ELEMENT === "beam") {
    return {
      noteHtml: steelInfo,
      dimsHtml: `
        <div class="form-section-title">Kích thước dầm</div>
        <div class="field-grid">
          ${numField("b_d", "Rộng b_d (mm)", s.b_d, { step: 50 })}
          ${numField("h_d", "Cao h_d (mm)", s.h_d, { step: 50 })}
          ${numField("h_s", "Dày sàn h_s (mm)", s.h_s, { step: 10 })}
          ${numField("length_d", "Dài L_d (mm)", s.length_d, { step: 100 })}
        </div>`,
      matHtml: `
        <div class="form-section-title">Chọn vật liệu</div>
        <div class="field-grid">
          ${panelBtn()}
          ${joistPicker("joist_id", "Xà gồ dọc đáy dầm", s.joist_id, ["box_50x100x2.0", "box2_50x50x2.0", "steel_I100"])}
          ${propBtn()}
          ${numField("n_joists", "Số cụm xà gồ", s.n_joists, { step: 1, min: 1 })}
          ${numField("n_props", "Số chân/hàng", s.n_props, { step: 1, min: 1 })}
        </div>`,
      layoutHtml: `
        <div class="form-section-title">Khoảng cách bố trí (mm)</div>
        <div class="field-grid">
          ${numField("l1", "Nhịp tấm đáy l_1", s.l1, { step: 50 })}
          ${numField("l2", "Bước chống l_2", s.l2, { step: 50 })}
          ${numField("l_s", "Bước gông thành l_s", s.l_s, { step: 50 })}
          ${numField("g_vk", "Tải thép g_vk (kN/m^2)", s.g_vk, { step: 0.05 })}
        </div>
        ${schemeButtons(s)}`,
    };
  }
  if (CURRENT_ELEMENT === "column") {
    return {
      noteHtml: steelInfo,
      dimsHtml: `
        <div class="form-section-title">Kích thước cột &amp; Đổ bê tông</div>
        <div class="field-grid">
          ${numField("b_c", "Cạnh b_c (mm)", s.b_c, { step: 50 })}
          ${numField("h_c", "Cạnh h_c (mm)", s.h_c, { step: 50 })}
          ${numField("H_c", "Cao H_c (mm)", s.H_c, { step: 100 })}
          ${numField("pour_speed", "Tốc độ đổ V (m/h)", s.pour_speed, { step: 0.25, hint: "Thường 1.5–2.5 m/h" })}
          ${numField("k1", "Hệ số k_1", s.k1, { step: 0.05, hint: "Độ sụt BT (1.0–1.2)" })}
          ${numField("k2", "Hệ số k_2", s.k2, { step: 0.05, hint: "Nhiệt độ BT (0.85–1.15)" })}
        </div>`,
      matHtml: `
        <div class="form-section-title">Tấm thép, Gông &amp; Ty ren</div>
        <div class="field-grid">
          ${panelBtn()}
          ${joistPicker("clamp_id", "Gông cột (1 lớp trực tiếp)", s.clamp_id, ["box2_50x50x2.0", "box2_50x100x2.0", "steel_2xU100"])}
          ${tieBtn()}
        </div>`,
      layoutHtml: `
        <div class="form-section-title">Khoảng cách bố trí (mm)</div>
        <div class="field-grid">
          ${numField("l_g", "Bước gông l_g (mm)", s.l_g, { step: 50, full: true })}
        </div>
        ${schemeButtons(s)}`,
    };
  }
  return {
    noteHtml: steelInfo,
    dimsHtml: `
      <div class="form-section-title">Kích thước vách &amp; Đổ bê tông</div>
      <div class="field-grid">
        ${numField("t_w", "Dày vách t_w (mm)", s.t_w, { step: 50 })}
        ${numField("H_w", "Cao H_w (mm)", s.H_w, { step: 100 })}
        ${numField("L_w", "Dài L_w (mm)", s.L_w, { step: 100 })}
        ${numField("pour_speed", "Tốc độ đổ V (m/h)", s.pour_speed, { step: 0.25, hint: "Thường 1.5–2.5 m/h" })}
        ${numField("k1", "Hệ số k_1", s.k1, { step: 0.05, hint: "Độ sụt BT (1.0–1.2)" })}
        ${numField("k2", "Hệ số k_2", s.k2, { step: 0.05, hint: "Nhiệt độ BT (0.85–1.15)" })}
      </div>`,
    matHtml: `
      <div class="form-section-title">Tấm thép, Gông ngang &amp; Ty ren</div>
      <div class="field-grid">
        ${panelBtn()}
        ${joistPicker("waler_id", "Gông ngang (1 lớp trực tiếp)", s.waler_id, ["box2_50x50x2.0", "box2_50x100x2.0", "steel_2xU100"])}
        ${tieBtn()}
      </div>`,
    layoutHtml: `
      <div class="form-section-title">Khoảng cách bố trí (mm)</div>
      <div class="field-grid">
        ${numField("l1", "Bước gông ngang l_1 (mm)", s.l1, { step: 50 })}
        ${numField("l2", "Bước ty ren l_2 (mm)", s.l2, { step: 50 })}
      </div>
      ${schemeButtons(s)}`,
  };
}

function renderTraditionalForm(s) {
  const panelBtn = () => buttonPicker("panel_id", "Ván mặt khuôn", PRESETS.panels, s.panel_id, (p) => p.short || p.name, (p) => `t=${p.t} | [f]=${p.f}`, 2);
  const propBtn = () => buttonPicker("prop_id", "Hệ cột chống", PRESETS.props, s.prop_id, (p) => p.short || p.name, (p) => `[N]=${p.capacity_kn}kN`, 3);
  const tieBtn = () => buttonPicker("tie_id", "Ty ren", PRESETS.tie_rods, s.tie_id, (t) => t.short || t.name, (t) => `${t.capacity_kn}kN`, 3);

  if (CURRENT_ELEMENT === "slab") {
    return {
      noteHtml: "",
      dimsHtml: `
        <div class="form-section-title">Kích thước ô sàn</div>
        <div class="field-grid">
          ${numField("h_s", "Dày sàn h_s (mm)", s.h_s, { step: 10 })}
          ${numField("g_vk", "Tải ván g_vk (kN/m^2)", s.g_vk, { step: 0.05 })}
          ${numField("span_b", "Rộng B (mm)", s.span_b, { step: 100 })}
          ${numField("span_l", "Dài L (mm)", s.span_l, { step: 100 })}
        </div>`,
      matHtml: `
        <div class="form-section-title">Chọn vật liệu bằng nút bấm</div>
        <div class="field-grid">
          ${panelBtn()}
          ${joistPicker("joist1_id", "Xà gồ phụ (lớp 1)", s.joist1_id, ["box_50x50x1.8", "box2_50x50x1.8", "timber_50x100"])}
          ${joistPicker("joist2_id", "Xà gồ chính (lớp 2)", s.joist2_id, ["box_50x100x2.0", "box2_50x100x2.0", "steel_I100"])}
          ${propBtn()}
        </div>`,
      layoutHtml: `
        <div class="form-section-title">Khoảng cách bố trí (mm)</div>
        <div class="field-grid">
          ${numField("l1", "Bước phụ l_1", s.l1, { step: 50 })}
          ${numField("l2", "Bước chính l_2", s.l2, { step: 50 })}
          ${numField("l3", "Bước chống l_3", s.l3, { step: 100, full: true })}
        </div>
        ${schemeButtons(s)}`,
    };
  }
  if (CURRENT_ELEMENT === "beam") {
    return {
      noteHtml: "",
      dimsHtml: `
        <div class="form-section-title">Kích thước dầm</div>
        <div class="field-grid">
          ${numField("b_d", "Rộng b_d (mm)", s.b_d, { step: 50 })}
          ${numField("h_d", "Cao h_d (mm)", s.h_d, { step: 50 })}
          ${numField("h_s", "Dày sàn h_s (mm)", s.h_s, { step: 10 })}
          ${numField("length_d", "Dài L_d (mm)", s.length_d, { step: 100 })}
        </div>`,
      matHtml: `
        <div class="form-section-title">Chọn vật liệu bằng nút bấm</div>
        <div class="field-grid">
          ${panelBtn()}
          ${joistPicker("joist_id", "Xà gồ dọc đáy dầm", s.joist_id, ["box_50x100x2.0", "box2_50x50x2.0", "box2_50x100x2.0"])}
          ${propBtn()}
          ${numField("n_joists", "Số cụm xà gồ đáy", s.n_joists, { step: 1, min: 1 })}
          ${numField("n_props", "Số chân chống/hàng", s.n_props, { step: 1, min: 1 })}
        </div>`,
      layoutHtml: `
        <div class="form-section-title">Khoảng cách bố trí (mm)</div>
        <div class="field-grid">
          ${numField("l1", "Bước sườn đáy l_1", s.l1, { step: 50 })}
          ${numField("l2", "Bước chống l_2", s.l2, { step: 50 })}
          ${numField("l_s", "Bước sườn thành l_s", s.l_s, { step: 50 })}
          ${numField("g_vk", "Tải ván g_vk (kN/m^2)", s.g_vk, { step: 0.05 })}
        </div>
        ${schemeButtons(s)}`,
    };
  }
  if (CURRENT_ELEMENT === "column") {
    return {
      noteHtml: "",
      dimsHtml: `
        <div class="form-section-title">Kích thước cột &amp; Đổ bê tông</div>
        <div class="field-grid">
          ${numField("b_c", "Cạnh b_c (mm)", s.b_c, { step: 50 })}
          ${numField("h_c", "Cạnh h_c (mm)", s.h_c, { step: 50 })}
          ${numField("H_c", "Cao H_c (mm)", s.H_c, { step: 100 })}
          ${numField("pour_speed", "Tốc độ đổ V (m/h)", s.pour_speed, { step: 0.25, hint: "Thường 1.5–2.5 m/h" })}
          ${numField("k1", "Hệ số k_1", s.k1, { step: 0.05, hint: "Độ sụt BT (1.0–1.2)" })}
          ${numField("k2", "Hệ số k_2", s.k2, { step: 0.05, hint: "Nhiệt độ BT (0.85–1.15)" })}
        </div>`,
      matHtml: `
        <div class="form-section-title">Chọn vật liệu bằng nút bấm</div>
        <div class="field-grid">
          ${panelBtn()}
          ${joistPicker("rib_id", "Sườn đứng cột", s.rib_id, ["box_50x50x1.8", "box2_50x50x1.8", "timber_50x100"])}
          ${joistPicker("clamp_id", "Gông cột", s.clamp_id, ["box2_50x50x2.0", "box2_50x100x2.0", "steel_2xU100"])}
          ${tieBtn()}
        </div>`,
      layoutHtml: `
        <div class="form-section-title">Bố trí &amp; Khoảng cách</div>
        <div class="field-grid">
          ${numField("l_s", "Bước sườn l_s (mm)", s.l_s, { step: 25 })}
          ${numField("l_g", "Bước gông l_g (mm)", s.l_g, { step: 50 })}
          ${numField("n_clamp_bars", "Số thanh / 1 gông", s.n_clamp_bars, { step: 1, min: 1, full: true, hint: "Tự nhận 2 thanh nếu chọn tiết diện gộp 2×" })}
        </div>
        ${schemeButtons(s)}`,
    };
  }
  return {
    noteHtml: "",
    dimsHtml: `
      <div class="form-section-title">Kích thước vách &amp; Đổ bê tông</div>
      <div class="field-grid">
        ${numField("t_w", "Dày vách t_w (mm)", s.t_w, { step: 50 })}
        ${numField("H_w", "Cao H_w (mm)", s.H_w, { step: 100 })}
        ${numField("L_w", "Dài L_w (mm)", s.L_w, { step: 100 })}
        ${numField("pour_speed", "Tốc độ đổ V (m/h)", s.pour_speed, { step: 0.25, hint: "Thường 1.5–2.5 m/h" })}
        ${numField("k1", "Hệ số k_1", s.k1, { step: 0.05, hint: "Độ sụt BT (1.0–1.2)" })}
        ${numField("k2", "Hệ số k_2", s.k2, { step: 0.05, hint: "Nhiệt độ BT (0.85–1.15)" })}
      </div>`,
    matHtml: `
      <div class="form-section-title">Chọn vật liệu bằng nút bấm</div>
      <div class="field-grid">
        ${panelBtn()}
        ${joistPicker("rib_id", "Sườn đứng lớp 1", s.rib_id, ["box_50x50x1.8", "box2_50x50x1.8", "timber_50x100"])}
        ${joistPicker("waler_id", "Sườn ngang lớp 2", s.waler_id, ["box2_50x50x2.0", "box2_50x100x2.0", "steel_2xU100"])}
        ${tieBtn()}
      </div>`,
    layoutHtml: `
      <div class="form-section-title">Bố trí &amp; Khoảng cách</div>
      <div class="field-grid">
        ${numField("l1", "Bước đứng l_1 (mm)", s.l1, { step: 25 })}
        ${numField("l2", "Bước ngang l_2 (mm)", s.l2, { step: 50 })}
        ${numField("l3", "Bước ty l_3 (mm)", s.l3, { step: 50 })}
        ${numField("n_waler_bars", "Số thanh / gông", s.n_waler_bars, { step: 1, min: 1 })}
      </div>
      ${schemeButtons(s)}`,
  };
}

function aluClampDivisors(panelH) {
  const ph = Math.max(1, Math.round(Number(panelH) || 2400));
  const divs = [];
  for (let k = 2; k <= 20; k++) {
    if (ph % k === 0) {
      const val = ph / k;
      if (val >= 240 && val <= 900 && !divs.includes(val)) divs.push(val);
    }
  }
  divs.sort((a, b) => b - a);
  if (!divs.length) {
    for (const k of [3, 4, 5, 6]) {
      const val = Math.round(ph / k);
      if (val >= 240 && val <= 900 && !divs.includes(val)) divs.push(val);
    }
  }
  return divs;
}

function renderAluClampDivisorChips(s) {
  const ph = Math.round(Number(s.panel_h) || 2400);
  const lc = Number(s.l_clamp) || 600;
  const divs = aluClampDivisors(ph);
  const isEven = lc > 0 && ph >= lc && Math.abs(ph - Math.round(ph / lc) * lc) < 0.01;
  const chips = divs
    .slice(0, 6)
    .map((d) => {
      const nSp = Math.round(ph / d);
      const active = Math.abs(lc - d) < 0.01 ? "active" : "";
      return `<button type="button" class="quick-btn ${active}" data-pick-key="l_clamp" data-pick-val="${d}" title="Chia đều tấm ${ph} mm thành ${nSp} nhịp">${d} <span style="opacity:.7">(${nSp}n)</span></button>`;
    })
    .join("");
  const note = isEven
    ? `<div class="field-hint" style="color:var(--pass);">Khớp tấm ${ph} mm: <b>${Math.round(ph / lc)} × ${lc} mm</b> (2 đầu tấm có gông khóa chuyển vị)</div>`
    : `<div class="field-hint" style="color:var(--warn);">Nên chọn l<sub>g</sub> là ước của ${ph} mm (ví dụ ${divs.slice(0, 3).join(", ")}) để 2 đầu tấm đều có gông</div>`;
  return `
    <div class="field full" style="margin-top:-2px;">
      <label style="font-size:11px;color:var(--muted);">Gợi ý bước gông chia đều tấm ${ph} mm</label>
      <div class="quick-row">${chips}</div>
      ${note}
    </div>`;
}

function renderAluminumForm(s) {
  const propBtn = () => buttonPicker("prop_steel_id", "Cột chống thép Q235", PRESETS.steel_props, s.prop_steel_id, (p) => p.short || p.name, () => "Q235", 2);
  const flatTieBtn = () => buttonPicker("flat_tie_id", "Thanh la thép", PRESETS.flat_ties, s.flat_tie_id || "la_18x2.5", (f) => f.short || f.name, (f) => `lỗ D${f.d_hole}`, 3);
  const tieBtn = () => buttonPicker("tie_id", "Ty xuyên (ren)", PRESETS.tie_rods, s.tie_id || "ty_d12", (t) => t.short || t.name, (t) => `${t.capacity_kn}kN`, 3);
  const tieTypePicker = (def = "ty_xuyen") => {
    const cur = s.tie_type || def;
    return `
      ${buttonPicker(
        "tie_type",
        "Hệ liên kết chịu kéo",
        [
          { value: "ty_xuyen", title: "Ty xuyên", sub: "Ống PVC + bát chuồn" },
          { value: "thanh_la", title: "Thanh la thép", sub: "La phẳng + chốt nêm" },
        ],
        cur,
        (x) => x.title,
        (x) => x.sub,
        2
      )}
      ${cur === "thanh_la" ? flatTieBtn() : tieBtn()}
    `;
  };

  const aluInfo = `<div class="info-note">
    Hợp kim <b>6061-T6</b>: E = 70,000 MPa, [f] = 200 MPa, mặt 4 mm, sườn 63.5×6, khung 63.5×8.
  </div>`;

  if (CURRENT_ELEMENT === "slab") {
    return {
      noteHtml: aluInfo,
      dimsHtml: `
        <div class="form-section-title">1 tấm nhôm sàn &amp; Chiều cao tầng</div>
        <div class="field-grid">
          ${numField("h_s", "Dày sàn h_s (mm)", s.h_s, { step: 10 })}
          ${numField("H_tang", "Cao tầng H_t (mm)", s.H_tang, { step: 100 })}
          ${numField("panel_w", "Rộng 1 tấm (mm)", s.panel_w, { step: 50, hint: "Chuẩn GETO: 500–600 mm" })}
          ${numField("panel_l", "Dài 1 tấm (mm)", s.panel_l, { step: 50, hint: "Chuẩn GETO: 1050–1200 mm" })}
        </div>
        <details class="opt-extra-dims">
          <summary>Kích thước ô sàn B × L (chỉ dùng cho 3D &amp; khối lượng)</summary>
          <div class="field-grid" style="margin-top:6px;">
            ${numField("span_b", "Rộng B (mm)", s.span_b, { step: 100 })}
            ${numField("span_l", "Dài L (mm)", s.span_l, { step: 100 })}
          </div>
        </details>`,
      matHtml: `
        <div class="form-section-title">Cột chống thép Q235</div>
        <div class="field-grid">
          ${propBtn()}
        </div>`,
      layoutHtml: `
        <div class="form-section-title">Khoảng cách bố trí &amp; Giới hạn võng</div>
        <div class="field-grid">
          ${numField("l_rib", "Bước sườn l_s (mm)", s.l_rib, { step: 10 })}
          ${numField("def_limit_mm", "Võng [f] (mm)", s.def_limit_mm, { step: 0.5 })}
          ${numField("l_prop_x", "Bước chống X (mm)", s.l_prop_x, { step: 50 })}
          ${numField("l_prop_y", "Bước chống Y (mm)", s.l_prop_y, { step: 50 })}
        </div>`,
    };
  }
  if (CURRENT_ELEMENT === "beam") {
    return {
      noteHtml: aluInfo,
      dimsHtml: `
        <div class="form-section-title">Kích thước dầm &amp; Tầng</div>
        <div class="field-grid">
          ${numField("b_d", "Rộng b_d (mm)", s.b_d, { step: 50 })}
          ${numField("h_d", "Cao h_d (mm)", s.h_d, { step: 50 })}
          ${numField("h_s", "Dày sàn h_s (mm)", s.h_s, { step: 10 })}
          ${numField("H_tang", "Cao tầng H_t (mm)", s.H_tang, { step: 100 })}
          ${numField("length_d", "Dài dầm L_d (mm)", s.length_d, { step: 100, full: true })}
        </div>`,
      matHtml: `
        <div class="form-section-title">Cột chống &amp; Hệ liên kết thành</div>
        <div class="field-grid">
          ${propBtn()}
          ${tieTypePicker("thanh_la")}
        </div>`,
      layoutHtml: `
        <div class="form-section-title">Khoảng cách sườn, khung &amp; cột chống</div>
        <div class="field-grid">
          ${numField("l_rib_bot", "Bước sườn đáy (mm)", s.l_rib_bot, { step: 15 })}
          ${numField("l_frame_bot", "Nhịp khung đáy (mm)", s.l_frame_bot, { step: 50 })}
          ${numField("l_rib_side", "Bước sườn thành (mm)", s.l_rib_side, { step: 25 })}
          ${numField("l_frame_side", "Nhịp khung thành (mm)", s.l_frame_side, { step: 50 })}
          ${numField("l_prop", "Bước chống l_c (mm)", s.l_prop, { step: 50 })}
          ${numField("def_limit_mm", "Võng [f] (mm)", s.def_limit_mm, { step: 0.5 })}
        </div>`,
    };
  }
  if (CURRENT_ELEMENT === "column") {
    return {
      noteHtml: aluInfo,
      dimsHtml: `
        <div class="form-section-title">Kích thước cột &amp; Đổ bê tông</div>
        <div class="field-grid">
          ${numField("b_c", "Cạnh b_c (mm)", s.b_c, { step: 50 })}
          ${numField("h_c", "Cạnh h_c (mm)", s.h_c, { step: 50 })}
          ${numField("H_c", "Cao H_c (mm)", s.H_c, { step: 100 })}
          ${numField("panel_h", "Cao 1 tấm H_tấm (mm)", s.panel_h || 2400, { step: 100, hint: "Chuẩn GETO: 2400 mm" })}
          ${numField("pour_speed", "Tốc độ đổ V (m/h)", s.pour_speed, { step: 0.25, hint: "Thường 1.5–2.5 m/h" })}
          ${numField("k1", "Hệ số k_1", s.k1, { step: 0.05, hint: "Độ sụt BT (1.0–1.2)" })}
          ${numField("k2", "Hệ số k_2", s.k2, { step: 0.05, hint: "Nhiệt độ BT (0.85–1.15)", full: true })}
        </div>`,
      matHtml: `
        <div class="form-section-title">Gông thép &amp; Hệ liên kết</div>
        <div class="field-grid">
          ${joistPicker("clamp_id", "Thép hộp gông cột", s.clamp_id, ["box2_50x50x2.0", "box2_50x100x2.0", "steel_2xU100"])}
          ${tieTypePicker("ty_xuyen")}
        </div>`,
      layoutHtml: `
        <div class="form-section-title">Khoảng cách bố trí &amp; Giới hạn võng</div>
        <div class="field-grid">
          ${numField("l_rib", "Bước sườn l_s (mm)", s.l_rib, { step: 10 })}
          ${numField("l_clamp", "Bước gông l_g (mm)", s.l_clamp, { step: 50 })}
          ${renderAluClampDivisorChips(s)}
          ${numField("l_tie", "Bước liên kết l_ty (mm)", s.l_tie, { step: 25 })}
          ${numField("def_limit_mm", "Võng [f] (mm)", s.def_limit_mm, { step: 0.5 })}
        </div>`,
    };
  }
  return {
    noteHtml: aluInfo,
    dimsHtml: `
      <div class="form-section-title">Kích thước vách &amp; Đổ bê tông</div>
      <div class="field-grid">
        ${numField("t_w", "Dày vách t_w (mm)", s.t_w, { step: 50 })}
        ${numField("H_w", "Cao H_w (mm)", s.H_w, { step: 100 })}
        ${numField("L_w", "Dài L_w (mm)", s.L_w, { step: 100 })}
        ${numField("panel_h", "Cao 1 tấm H_tấm (mm)", s.panel_h || 2400, { step: 100, hint: "Chuẩn GETO: 2400 mm" })}
        ${numField("pour_speed", "Tốc độ đổ V (m/h)", s.pour_speed, { step: 0.25, hint: "Thường 1.5–2.5 m/h" })}
        ${numField("k1", "Hệ số k_1", s.k1, { step: 0.05, hint: "Độ sụt BT (1.0–1.2)" })}
        ${numField("k2", "Hệ số k_2", s.k2, { step: 0.05, hint: "Nhiệt độ BT (0.85–1.15)", full: true })}
      </div>`,
    matHtml: `
      <div class="form-section-title">Gông ngang &amp; Hệ liên kết</div>
      <div class="field-grid">
        ${joistPicker("clamp_id", "Thép hộp gông ngang", s.clamp_id, ["box2_50x50x2.0", "box2_50x100x2.0", "steel_2xU100"])}
        ${tieTypePicker("ty_xuyen")}
      </div>`,
    layoutHtml: `
      <div class="form-section-title">Khoảng cách bố trí &amp; Giới hạn võng</div>
      <div class="field-grid">
        ${numField("panel_w", "Rộng tấm (mm)", s.panel_w, { step: 50 })}
        ${numField("l_rib", "Bước sườn l_s (mm)", s.l_rib, { step: 10 })}
        ${numField("l_clamp", "Bước gông l_g (mm)", s.l_clamp, { step: 50 })}
        ${renderAluClampDivisorChips(s)}
        ${numField("l_tie", "Bước liên kết l_ty (mm)", s.l_tie, { step: 50 })}
        ${numField("def_limit_mm", "Võng [f] (mm)", s.def_limit_mm, { step: 0.5 })}
      </div>`,
  };
}

function updateLegend() {
  const leg = document.querySelector(".viewer3d-legend");
  if (!leg) return;
  if (CURRENT_SYSTEM === "aluminum") {
    leg.innerHTML = `<i style="background:#94a3b8"></i>BT <i style="background:#cbd5e1;border:1px solid #64748b"></i>Nhôm <i style="background:#64748b"></i>Sườn <i style="background:#3b82f6"></i>Khung <i style="background:#dc2626"></i>Ty`;
  } else if (CURRENT_SYSTEM === "steel") {
    leg.innerHTML = `<i style="background:#94a3b8"></i>BT <i style="background:#64748b"></i>Tấm thép <i style="background:#1d4ed8"></i>Xà gồ/Gông <i style="background:#dc2626"></i>Ty`;
  } else {
    leg.innerHTML = `<i style="background:#94a3b8"></i>BT <i style="background:#6b4423"></i>Ván <i style="background:#0f766e"></i>Sườn <i style="background:#1d4ed8"></i>Xà gồ <i style="background:#dc2626"></i>Ty`;
  }
}

function applySelection(key, rawVal) {
  const st = getActiveState();
  st[key] = key === "deflection_ratio" || key === "l_clamp" ? Number(rawVal) : rawVal;
  // Auto set n_clamp_bars to 1 if user picks a 2x paired section directly
  if (key === "clamp_id" || key === "waler_id") {
    const j = PRESETS.joists.find((it) => it.id === rawVal);
    if (j && Number(j.bars) >= 2) {
      if ("n_clamp_bars" in st) st.n_clamp_bars = 1;
      if ("n_waler_bars" in st) st.n_waler_bars = 1;
    }
  }
  renderForm();
  if (VIEWER_3D) VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
  scheduleCalc();
}

function renderJoistModalGrid() {
  const grid = document.getElementById("joistModalGrid");
  const currentId = getActiveState()[ACTIVE_PICK_KEY];
  const list = PRESETS.joists.filter((j) => ACTIVE_PICK_CAT === "all" || j.category === ACTIVE_PICK_CAT);
  grid.innerHTML = list
    .map((j) => {
      const is2x = Number(j.bars) >= 2;
      const active = j.id === currentId ? "active" : "";
      const badge = is2x ? `<span class="badge-2x">2× gộp</span>` : "";
      return `
        <button type="button" class="joist-card ${active}" data-modal-joist="${esc(j.id)}">
          <span class="jc-top">
            <span class="jc-name">${esc(j.name)}</span>
            ${badge}
          </span>
          <span class="jc-specs">W = ${(j.W / 1e3).toFixed(1)}k mm<sup>3</sup> &bull; J = ${(j.I / 1e3).toFixed(0)}k mm<sup>4</sup></span>
          <span class="jc-specs">E = ${(j.E / 1e3).toFixed(0)}k MPa &bull; [f] = ${j.f} MPa</span>
        </button>`;
    })
    .join("");

  grid.querySelectorAll("[data-modal-joist]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const jid = btn.dataset.modalJoist;
      closeJoistModal();
      applySelection(ACTIVE_PICK_KEY, jid);
    });
  });
}

function openJoistModal(key, title) {
  ACTIVE_PICK_KEY = key;
  document.getElementById("joistModalTitle").textContent = `Chọn tiết diện — ${title}`;
  document.querySelectorAll("#joistModalCats .cat-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.cat === ACTIVE_PICK_CAT);
  });
  renderJoistModalGrid();
  document.getElementById("joistModal").classList.remove("hidden");
}

function closeJoistModal() {
  document.getElementById("joistModal").classList.add("hidden");
}

function renderOptimizeBannerHtml() {
  const isPro = Boolean(AUTH_USER && AUTH_USER.is_pro);
  const tag = `<span class="pro-tag-mini${isPro ? " hidden" : ""}">PRO</span>`;
  return `
    <div class="pro-opt-card">
      <div class="poc-text">
        <div class="poc-title">${ICONS.sparkles}<span>Không muốn chọn vật liệu thủ công?</span>${tag}</div>
        <div class="poc-sub">Tự động tính &amp; đề xuất tổ hợp <strong>${ELEMENT_LABELS[CURRENT_ELEMENT]} (${SYS_LABELS[CURRENT_SYSTEM]})</strong> kinh tế nhất, đạt 100%.</div>
      </div>
      <button type="button" class="btn-optimize-pro" data-run-optimize="1">
        ${ICONS.sparkles}<span>Đề xuất tối ưu</span>
      </button>
    </div>
  `;
}

function closeOptimizeModal() {
  document.getElementById("optimizeModal")?.classList.add("hidden");
}

function renderOptimizeModal(data) {
  const sub = document.getElementById("optimizeModalSub");
  const body = document.getElementById("optimizeModalBody");
  if (!body) return;
  if (sub) {
    sub.textContent = `Đã phân tích ${data.evaluated_count} tổ hợp cho ${ELEMENT_LABELS[data.element] || data.element} (${SYS_LABELS[data.system] || data.system}) — chọn phương án phù hợp nhất.`;
  }
  const options = [data.best, ...(data.alternatives || [])].filter(Boolean);
  body.innerHTML = `
    <div class="opt-grid${options.length === 1 ? " single" : ""}">
      ${options
        .map((opt, idx) => {
          const isRec = idx === 0;
          const pctCls = opt.max_ratio_pct <= 75 ? "pass" : opt.max_ratio_pct <= 95 ? "warn" : "fail";
          const specs = (opt.summary_lines || [])
            .map(
              (ln) => `
              <div class="opt-spec-row">
                <span class="osr-label">${fmtMathHtml(ln.label)}</span>
                <strong class="osr-val">${fmtMathHtml(ln.value)}</strong>
              </div>`
            )
            .join("");
          return `
            <div class="opt-card${isRec ? " recommended" : ""}">
              <div class="oc-head">
                <div>
                  <div class="oc-badge${isRec ? " rec" : ""}">${esc(opt.badge || "")}</div>
                  <div class="oc-title">${esc(opt.label)}</div>
                </div>
                <span class="status-kpi-chip ${pctCls}">Max: ${Number(opt.max_ratio_pct).toFixed(1)}%</span>
              </div>
              <p class="oc-reason">${fmtMathHtml(opt.reason || "")}</p>
              <div class="opt-specs">${specs}</div>
              <button type="button" class="btn-apply-opt${isRec ? " primary" : ""}" data-apply-opt="${idx}">
                Áp dụng phương án này
              </button>
            </div>`;
        })
        .join("")}
    </div>
  `;
  body.querySelectorAll("[data-apply-opt]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const opt = options[Number(btn.dataset.applyOpt)];
      if (!opt) return;
      STATE_BY_SYS[CURRENT_SYSTEM][CURRENT_ELEMENT] = JSON.parse(JSON.stringify(opt.inputs));
      closeOptimizeModal();
      if (INPUT_MODE === "wizard") WIZARD_STEP = 4;
      renderForm();
      if (VIEWER_3D) {
        VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
        requestAnimationFrame(() => VIEWER_3D.resize());
      }
      if (opt.result) {
        LAST_RESULT = opt.result;
        renderResult(opt.result);
      } else {
        runCalculation();
      }
    });
  });
  document.getElementById("optimizeModal")?.classList.remove("hidden");
}

async function runAutoOptimize() {
  if (!AUTH_USER) {
    openAuthModal("login", "Đăng nhập để dùng tính năng Tự động đề xuất phương án tối ưu (Pro).", runAutoOptimize);
    return;
  }
  if (!AUTH_USER.is_pro) {
    openProModal("Tính năng Tự động đề xuất phương án tối ưu dành riêng cho gói Pro — nhập kích thước và chọn phương án chuẩn chỉ với 1 nhấn.");
    return;
  }
  const btns = Array.from(document.querySelectorAll("[data-run-optimize]"));
  const origHtmls = btns.map((b) => b.innerHTML);
  btns.forEach((b) => {
    b.disabled = true;
    b.innerHTML = `${ICONS.sparkles}<span>Đang tối ưu...</span>`;
  });
  showError("");
  try {
    const payload = { ...getActiveState(), system: CURRENT_SYSTEM };
    const res = await fetch(`/api/optimize/${CURRENT_ELEMENT}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      if (res.status === 401) {
        openAuthModal("login", data.detail, runAutoOptimize);
        return;
      }
      if (res.status === 402) {
        openProModal(data.detail);
        return;
      }
      throw new Error(data.detail || "Không thể tối ưu phương án.");
    }
    LAST_OPTIMIZE_DATA = data;
    renderOptimizeModal(data);
  } catch (err) {
    showError(err.message);
  } finally {
    btns.forEach((b, i) => {
      b.disabled = false;
      b.innerHTML = origHtmls[i];
    });
  }
}

function renderWizardStep(sections) {
  if (WIZARD_STEP === 1) {
    const elemCards = ELEM_CARDS.map(
      (e) => `
      <button type="button" class="wiz-pick-card ${CURRENT_ELEMENT === e.id ? "active" : ""}" data-wiz-elem="${e.id}">
        <span class="wpc-title">${e.title}</span>
        <span class="wpc-sub">${e.sub}</span>
      </button>`
    ).join("");
    const sysCards = SYS_CARDS.map(
      (sy) => `
      <button type="button" class="wiz-pick-card full ${CURRENT_SYSTEM === sy.id ? "active" : ""}" data-wiz-sys="${sy.id}">
        <span class="wpc-title">${sy.title}</span>
        <span class="wpc-sub">${sy.sub}</span>
      </button>`
    ).join("");
    return `
      <div class="form-section-title">A. Chọn cấu kiện cần kiểm tra</div>
      <div class="wiz-pick-grid cols-2">${elemCards}</div>
      <div class="form-section-title">B. Chọn hệ ván khuôn</div>
      <div class="wiz-pick-grid cols-1">${sysCards}</div>
      <button type="button" id="wizOpenPdfBtn" class="wiz-pdf-btn">${ICONS.pdf}<span>Có sẵn bản vẽ PDF? Tự lấy kích thước</span></button>
    `;
  }
  const ctxPill = `<div class="wiz-context-pill">Đang thiết kế: <strong>${ELEMENT_LABELS[CURRENT_ELEMENT]}</strong> &bull; <strong>${SYS_LABELS[CURRENT_SYSTEM]}</strong></div>`;
  if (WIZARD_STEP === 2) {
    return `${ctxPill}${sections.noteHtml}${sections.dimsHtml}${renderOptimizeBannerHtml()}`;
  }
  if (WIZARD_STEP === 3) {
    return `${ctxPill}${sections.matHtml}`;
  }
  return `${ctxPill}${sections.layoutHtml}<div id="wizardFinalStatus" class="wiz-final-status"></div>`;
}

function renderForm() {
  updateLegend();
  updateWizardChrome();
  const s = getActiveState();
  const sysTag = CURRENT_SYSTEM === "aluminum" ? " (Nhôm)" : (CURRENT_SYSTEM === "steel" ? " (Thép)" : " (Gỗ)");
  document.getElementById("inputTitle").textContent = `Thông số — ${ELEMENT_LABELS[CURRENT_ELEMENT]}${sysTag}`;
  const form = document.getElementById("inputForm");
  const sections = CURRENT_SYSTEM === "aluminum" ? renderAluminumForm(s) : (CURRENT_SYSTEM === "steel" ? renderSteelForm(s) : renderTraditionalForm(s));

  if (INPUT_MODE === "wizard") {
    form.innerHTML = renderWizardStep(sections);
    if (WIZARD_STEP === 4) updateWizardFinalStatus(LAST_RESULT);
  } else {
    form.innerHTML = `${sections.noteHtml}${sections.dimsHtml}${renderOptimizeBannerHtml()}${sections.matHtml}${sections.layoutHtml}`;
  }
  form.scrollTop = 0;

  form.querySelectorAll("input[data-type='number']").forEach((el) => {
    const handler = () => {
      getActiveState()[el.dataset.key] = Number(el.value);
      if (VIEWER_3D) VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
      scheduleCalc();
    };
    el.addEventListener("input", handler);
    el.addEventListener("change", handler);
  });

  form.querySelectorAll("[data-pick-key]").forEach((btn) => {
    btn.addEventListener("click", () => applySelection(btn.dataset.pickKey, btn.dataset.pickVal));
  });

  form.querySelectorAll("[data-open-joist]").forEach((btn) => {
    btn.addEventListener("click", () => openJoistModal(btn.dataset.openJoist, btn.dataset.modalTitle));
  });

  // Wizard Step 1 element & system card clicks
  form.querySelectorAll("[data-wiz-elem]").forEach((btn) => {
    btn.addEventListener("click", () => {
      CURRENT_ELEMENT = btn.dataset.wizElem;
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.element === CURRENT_ELEMENT));
      renderForm();
      if (VIEWER_3D) {
        VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
        requestAnimationFrame(() => VIEWER_3D.resize());
      }
      runCalculation();
    });
  });

  form.querySelectorAll("[data-wiz-sys]").forEach((btn) => {
    btn.addEventListener("click", () => {
      CURRENT_SYSTEM = btn.dataset.wizSys;
      document.querySelectorAll(".sys-btn").forEach((b) => b.classList.toggle("active", b.dataset.system === CURRENT_SYSTEM));
      renderForm();
      if (VIEWER_3D) {
        VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
        requestAnimationFrame(() => VIEWER_3D.resize());
      }
      runCalculation();
    });
  });

  form.querySelector("#wizOpenPdfBtn")?.addEventListener("click", tryOpenPdfModal);
  form.querySelectorAll("[data-run-optimize]").forEach((btn) => {
    btn.addEventListener("click", runAutoOptimize);
  });
}

function scheduleCalc() {
  clearTimeout(DEBOUNCE_TIMER);
  DEBOUNCE_TIMER = setTimeout(runCalculation, 180);
}

async function runCalculation() {
  try {
    showError("");
    const payload = { ...getActiveState(), system: CURRENT_SYSTEM };
    const res = await fetch(`/api/calculate/${CURRENT_ELEMENT}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không thể tính toán.");
    LAST_RESULT = data;
    renderResult(data);
  } catch (err) {
    LAST_RESULT = null;
    showError(err.message);
    document.getElementById("exportWordBtn").disabled = true;
    const ifcB = document.getElementById("exportIfcBtn");
    if (ifcB) ifcB.disabled = true;
  }
}

function renderSvg(el, g) {
  const isAlu = g.system === "aluminum";
  const isSteel = g.system === "steel";
  const pf = isAlu ? "#cbd5e1" : (isSteel ? "#94a3b8" : "#fde68a");
  const pe = isAlu ? "#475569" : (isSteel ? "#1e293b" : "#d97706");
  const jf = isAlu ? "#93c5fd" : (isSteel ? "#bfdbfe" : "#99f6e4");
  const je = isAlu ? "#1d4ed8" : (isSteel ? "#1d4ed8" : "#0f766e");

  if (el === "slab") {
    return `
      <svg viewBox="0 0 680 260" xmlns="http://www.w3.org/2000/svg" font-family="Times New Roman, serif">
        <rect x="60" y="34" width="560" height="46" fill="#e2e8f0" stroke="#475569" stroke-width="1.5"/>
        <text x="340" y="61" text-anchor="middle" font-size="13.5" font-weight="700" fill="#1e293b">Bê tông sàn h<tspan dy="3" font-size="10">s</tspan><tspan dy="-3"> = ${g.h_s} mm</tspan></text>
        ${isSteel
          ? `<rect x="60" y="80" width="560" height="24" fill="${pf}" stroke="${pe}" stroke-width="1.3"/>
             <rect x="52" y="104" width="576" height="34" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.4"/>
             <text x="340" y="126" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1b365d">Xà gồ đỡ 1 lớp: ${esc(g.j2_name)}</text>`
          : `<rect x="60" y="80" width="560" height="12" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
             ${[100, 196, 292, 388, 484, 580].map((x) => `<rect x="${x - 10}" y="92" width="20" height="20" fill="${jf}" stroke="${je}" stroke-width="1.2"/>`).join("")}
             <rect x="52" y="112" width="576" height="26" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.4"/>
             <text x="340" y="129" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1b365d">${esc(g.j2_name)}</text>`}
        ${[135, 340, 545].map((x) => `<rect x="${x - 7}" y="138" width="14" height="82" fill="#cbd5e1" stroke="#334155" stroke-width="1.2"/><rect x="${x - 20}" y="220" width="40" height="7" fill="#334155"/>`).join("")}
        <line x1="135" y1="184" x2="545" y2="184" stroke="#334155" stroke-width="1.3" stroke-dasharray="6,4"/>
        <line x1="30" y1="227" x2="650" y2="227" stroke="#0f172a" stroke-width="2"/>
        <line x1="196" y1="158" x2="292" y2="158" stroke="#1e40af" stroke-width="1.2"/>
        <line x1="196" y1="153" x2="196" y2="163" stroke="#1e40af" stroke-width="1.2"/>
        <line x1="292" y1="153" x2="292" y2="163" stroke="#1e40af" stroke-width="1.2"/>
        <text x="244" y="152" text-anchor="middle" font-size="12" font-weight="700" fill="#1e40af">l<tspan dy="3" font-size="9">1</tspan><tspan dy="-3"> = ${g.l1}</tspan></text>
        <line x1="135" y1="244" x2="545" y2="244" stroke="#1e40af" stroke-width="1.2"/>
        <text x="238" y="257" text-anchor="middle" font-size="12" font-weight="700" fill="#1e40af">l<tspan dy="3" font-size="9">3</tspan><tspan dy="-3"> = ${g.l3} mm</tspan></text>
        <text x="442" y="257" text-anchor="middle" font-size="12" font-weight="700" fill="#1e40af">l<tspan dy="3" font-size="9">3</tspan><tspan dy="-3"> = ${g.l3} mm</tspan></text>
        <text x="64" y="22" font-size="12" font-weight="700" fill="${pe}">Mặt ván: ${esc(g.panel_name)}</text>
        <text x="620" y="22" text-anchor="end" font-size="12" font-weight="700" fill="${je}">${esc(g.j1_name)} (l<tspan dy="3" font-size="9">2</tspan><tspan dy="-3"> = ${g.l2})</tspan></text>
      </svg>`;
  }
  if (el === "beam") {
    return `
      <svg viewBox="0 0 680 265" xmlns="http://www.w3.org/2000/svg" font-family="Times New Roman, serif">
        <rect x="80" y="42" width="180" height="36" fill="#e2e8f0" stroke="#64748b" stroke-width="1.3"/>
        <rect x="420" y="42" width="180" height="36" fill="#e2e8f0" stroke="#64748b" stroke-width="1.3"/>
        <rect x="260" y="42" width="160" height="118" fill="#e2e8f0" stroke="#475569" stroke-width="1.6"/>
        <text x="340" y="96" text-anchor="middle" font-size="13.5" font-weight="700" fill="#1e293b">Dầm BTCT</text>
        <text x="340" y="115" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1e40af">${g.b_d} × ${g.h_d} mm</text>
        <rect x="248" y="160" width="184" height="12" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
        <rect x="248" y="78" width="12" height="82" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
        <rect x="420" y="78" width="12" height="82" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
        <rect x="234" y="78" width="14" height="84" fill="${jf}" stroke="${je}" stroke-width="1.2"/>
        <rect x="432" y="78" width="14" height="84" fill="${jf}" stroke="${je}" stroke-width="1.2"/>
        <line x1="234" y1="125" x2="185" y2="188" stroke="${je}" stroke-width="2.5"/>
        <line x1="446" y1="125" x2="495" y2="188" stroke="${je}" stroke-width="2.5"/>
        <rect x="268" y="172" width="22" height="18" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.2"/>
        <rect x="390" y="172" width="22" height="18" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.2"/>
        <rect x="170" y="190" width="340" height="12" fill="#dbeafe" stroke="#1b365d" stroke-width="1.2"/>
        <rect x="332" y="202" width="16" height="36" fill="#cbd5e1" stroke="#334155" stroke-width="1.2"/>
        <line x1="70" y1="238" x2="610" y2="238" stroke="#0f172a" stroke-width="2"/>
        <text x="340" y="28" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1e40af">b<tspan dy="3" font-size="9">d</tspan><tspan dy="-3"> = ${g.b_d} | h</tspan><tspan dy="3" font-size="9">s</tspan><tspan dy="-3"> = ${g.h_s} | h</tspan><tspan dy="3" font-size="9">thành</tspan><tspan dy="-3"> = ${g.h_side} mm</tspan></text>
        <text x="340" y="257" text-anchor="middle" font-size="12" font-weight="700" fill="#1b365d">${esc(g.joist_name)}  |  ${esc(g.prop_name)}</text>
      </svg>`;
  }
  if (el === "column") {
    return `
      <svg viewBox="0 0 680 265" xmlns="http://www.w3.org/2000/svg" font-family="Times New Roman, serif">
        <rect x="220" y="55" width="240" height="145" fill="#e2e8f0" stroke="#475569" stroke-width="1.6"/>
        <text x="340" y="122" text-anchor="middle" font-size="14" font-weight="700" fill="#1e293b">Cột BTCT</text>
        <text x="340" y="142" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1e40af">${g.b_c} × ${g.h_c} mm (H=${g.H_c})</text>
        <rect x="208" y="43" width="264" height="12" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
        <rect x="208" y="200" width="264" height="12" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
        <rect x="208" y="55" width="12" height="145" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
        <rect x="460" y="55" width="12" height="145" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
        <rect x="172" y="16" width="336" height="14" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.3"/>
        <rect x="172" y="225" width="336" height="14" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.3"/>
        <rect x="180" y="10" width="14" height="236" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.3"/>
        <rect x="486" y="10" width="14" height="236" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.3"/>
        <circle cx="187" cy="23" r="6" fill="#dc2626"/><circle cx="493" cy="23" r="6" fill="#dc2626"/>
        <circle cx="187" cy="232" r="6" fill="#dc2626"/><circle cx="493" cy="232" r="6" fill="#dc2626"/>
        <text x="340" y="258" text-anchor="middle" font-size="12" font-weight="700" fill="#1b365d">Sườn: ${esc(g.rib_name)} | Gông: ${esc(g.clamp_name)} | ${esc(g.tie_name)}</text>
      </svg>`;
  }
  return `
    <svg viewBox="0 0 680 265" xmlns="http://www.w3.org/2000/svg" font-family="Times New Roman, serif">
      <rect x="290" y="28" width="100" height="202" fill="#e2e8f0" stroke="#475569" stroke-width="1.6"/>
      <text x="340" y="124" text-anchor="middle" font-size="13.5" font-weight="700" fill="#1e293b">Vách</text>
      <text x="340" y="143" text-anchor="middle" font-size="12" font-weight="700" fill="#1e40af">t<tspan dy="3" font-size="9">w</tspan><tspan dy="-3">=${g.t_w}</tspan></text>
      <rect x="276" y="28" width="14" height="202" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
      <rect x="390" y="28" width="14" height="202" fill="${pf}" stroke="${pe}" stroke-width="1.2"/>
      ${[66, 130, 194].map((y) => `<rect x="234" y="${y - 10}" width="26" height="20" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.2"/><rect x="420" y="${y - 10}" width="26" height="20" fill="#bfdbfe" stroke="#2563eb" stroke-width="1.2"/><line x1="210" y1="${y}" x2="470" y2="${y}" stroke="#dc2626" stroke-width="3"/>`).join("")}
      <line x1="120" y1="230" x2="560" y2="230" stroke="#0f172a" stroke-width="2"/>
      <text x="340" y="254" text-anchor="middle" font-size="12" font-weight="700" fill="#1b365d">Sườn: ${esc(g.rib_name)} | Gông: ${esc(g.waler_name)} | ${esc(g.tie_name)}</text>
    </svg>`;
}

function renderResult(data) {
  const banner = document.getElementById("statusBanner");
  const head = document.getElementById("statusHeadline");
  const kpi = document.getElementById("statusKpi");
  const sub = document.getElementById("statusSub");
  const btn = document.getElementById("exportWordBtn");
  const ifcBtn = document.getElementById("exportIfcBtn");

  // Compute max utilization ratio across all checks for scientific KPI strip
  const allChecks = data.groups.flatMap((g) => g.checks);
  const maxRatio = allChecks.length ? Math.max(...allChecks.map((c) => Number(c.ratio_pct) || 0)) : 0;
  if (kpi) {
    kpi.classList.remove("hidden", "pass", "warn", "fail");
    kpi.classList.add(!data.overall_pass ? "fail" : maxRatio >= 80 ? "warn" : "pass");
    kpi.textContent = `Max: ${maxRatio.toFixed(1)}%`;
    kpi.title = "Hệ số sử dụng lớn nhất trong tất cả các mục kiểm tra";
  }

  banner.classList.remove("loading", "pass", "fail");
  if (data.overall_pass) {
    CHECKS_FILTER_FAIL_ONLY = false;
    banner.classList.add("pass");
    head.textContent = `ĐẠT TẤT CẢ (${data.passed_count}/${data.total_checks}) — ${data.system_label}`;
    sub.textContent = "Đủ điều kiện — sẵn sàng xuất Word (.docx) & Revit (.ifc).";
    btn.disabled = false;
    if (ifcBtn) ifcBtn.disabled = false;
  } else {
    const nFail = data.total_checks - data.passed_count;
    banner.classList.add("fail");
    head.textContent = `CHƯA ĐẠT (${nFail}/${data.total_checks}) — ${data.system_label}`;
    sub.innerHTML = fmtMathHtml(`Cần điều chỉnh: ${data.failed_names.join("; ")}.`);
    btn.disabled = true;
    if (ifcBtn) ifcBtn.disabled = true;
  }

  document.getElementById("svgDiagram").innerHTML = renderSvg(data.element, data.geometry);
  if (VIEWER_3D) VIEWER_3D.update(data.element, PRESETS, getActiveState());
  if (INPUT_MODE === "wizard" && WIZARD_STEP === 4) updateWizardFinalStatus(data);

  const nFail = data.total_checks - data.passed_count;
  const filterBarHtml = !data.overall_pass
    ? `<div class="checks-filter-bar">
         <button type="button" class="cfilter-btn ${!CHECKS_FILTER_FAIL_ONLY ? "active" : ""}" data-cfilter="all">Tất cả (${data.total_checks})</button>
         <button type="button" class="cfilter-btn ${CHECKS_FILTER_FAIL_ONLY ? "active" : ""}" data-cfilter="fail">Chỉ mục chưa đạt (${nFail})</button>
       </div>`
    : "";

  const groupsHtml = data.groups
    .filter((grp) => !CHECKS_FILTER_FAIL_ONLY || !grp.passed)
    .map((grp) => {
      const checksToShow = CHECKS_FILTER_FAIL_ONLY ? grp.checks.filter((c) => !c.passed) : grp.checks;
      const itemsHtml = checksToShow
        .map((c) => {
          const pct = Math.min(100, Math.max(0, c.ratio_pct));
          const barCls = !c.passed ? "fail" : c.ratio_pct >= 80 ? "warn" : "pass";
          return `
            <div class="check-item is-${barCls}">
              <div class="check-top">
                <span class="check-name">${fmtMathHtml(c.name)}</span>
                <span class="check-metrics">
                  <strong>${c.value} / ${c.limit} ${fmtMathHtml(c.unit)}</strong> <span class="pct-tag">(${c.ratio_pct}%)</span>
                  <span class="pill ${c.passed ? "pass" : "fail"}">${c.passed ? "ĐẠT" : "KHÔNG ĐẠT"}</span>
                </span>
              </div>
              <div class="bar-track"><div class="bar-fill ${barCls}" style="width:${pct}%"></div></div>
              <div class="check-detail">
                <span class="check-formula">${fmtMathHtml(c.formula)}</span>
                <span>${fmtMathHtml(c.substitution)}</span>
              </div>
            </div>`;
        })
        .join("");
      return `
        <div class="group-box">
          <div class="group-head">
            <h3>${fmtMathHtml(grp.title)}</h3>
            <span class="pill ${grp.passed ? "pass" : "fail"}">${grp.passed ? "ĐẠT" : "KHÔNG ĐẠT"}</span>
          </div>
          <div class="group-meta">${fmtMathHtml(grp.meta)}</div>
          ${itemsHtml}
        </div>`;
    })
    .join("");

  const checkContainer = document.getElementById("checkGroups");
  checkContainer.innerHTML = filterBarHtml + groupsHtml;
  checkContainer.querySelectorAll("[data-cfilter]").forEach((fb) => {
    fb.addEventListener("click", () => {
      CHECKS_FILTER_FAIL_ONLY = fb.dataset.cfilter === "fail";
      renderResult(data);
    });
  });

  const loadRows = data.loads
    .map(
      (ld) => `
      <tr class="${ld.is_total ? "total-row" : ""}">
        <td>${fmtMathHtml(ld.name)}</td>
        <td class="ctr">${fmtMathHtml(ld.symbol || "-")}</td>
        <td class="ctr">${typeof ld.n === "number" ? ld.n.toFixed(1) : esc(ld.n)}</td>
        <td class="num">${typeof ld.q_tc === "number" ? ld.q_tc.toFixed(3) : esc(ld.q_tc)}</td>
        <td class="num">${typeof ld.q_tt === "number" ? ld.q_tt.toFixed(3) : esc(ld.q_tt)}</td>
        <td class="ctr">${fmtMathHtml(ld.unit)}</td>
      </tr>`
    )
    .join("");
  document.getElementById("loadTable").innerHTML = `
    <thead>
      <tr>
        <th>Loại tải trọng</th>
        <th class="ctr">Ký hiệu</th>
        <th class="ctr">Hệ số n</th>
        <th class="num">q<sub>tc</sub></th>
        <th class="num">q<sub>tt</sub></th>
        <th class="ctr">Đơn vị</th>
      </tr>
    </thead>
    <tbody>${loadRows}</tbody>`;

  const boqRows = data.boq
    .map(
      (b, i) => `
      <tr>
        <td class="ctr">${i + 1}</td>
        <td>${fmtMathHtml(b.item)}</td>
        <td class="ctr">${fmtMathHtml(b.unit)}</td>
        <td class="num"><strong>${esc(b.qty)}</strong></td>
        <td>${fmtMathHtml(b.note)}</td>
      </tr>`
    )
    .join("");
  document.getElementById("boqTable").innerHTML = `
    <thead>
      <tr>
        <th class="ctr">STT</th>
        <th>Hạng mục vật tư</th>
        <th class="ctr">Đơn vị</th>
        <th class="num">Khối lượng</th>
        <th>Ghi chú</th>
      </tr>
    </thead>
    <tbody>${boqRows}</tbody>`;
}

async function exportIfc() {
  if (!LAST_RESULT || !LAST_RESULT.overall_pass) return;
  if (!AUTH_USER) {
    openAuthModal("login", "Đăng nhập để xuất mô hình 3D Revit (.ifc).", () => {
      if (AUTH_USER && AUTH_USER.is_pro) exportIfc();
      else openProModal("Xuất mô hình 3D Revit (.ifc) là tính năng thuộc gói Pro.");
    });
    return;
  }
  if (!AUTH_USER.is_pro) {
    openProModal("Xuất mô hình 3D Revit (.ifc) là tính năng thuộc gói Pro.");
    return;
  }
  const btn = document.getElementById("exportIfcBtn");
  const origText = btn.innerHTML;
  btn.disabled = true;
  btn.textContent = "Đang xuất IFC...";
  showError("");
  try {
    const project_info = {
      project_name: document.getElementById("projName").value.trim(),
      item_name: document.getElementById("projItem").value.trim(),
      author: document.getElementById("projAuthor").value.trim(),
    };
    const res = await fetch(`/api/export-ifc/${CURRENT_ELEMENT}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ inputs: { ...getActiveState(), system: CURRENT_SYSTEM }, project_info }),
    });
    if (!res.ok) {
      const errData = await res.json();
      if (res.status === 401) {
        openAuthModal("login", errData.detail, exportIfc);
        return;
      }
      if (res.status === 402) {
        openProModal(errData.detail);
        return;
      }
      throw new Error(errData.detail || "Không thể xuất file Revit (.ifc).");
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const sysSlug = CURRENT_SYSTEM === "aluminum" ? "nhom" : (CURRENT_SYSTEM === "steel" ? "thep" : "go");
    a.download = `Van_khuon_${sysSlug}_${CURRENT_ELEMENT}_IFC2X3.ifc`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (err) {
    showError(err.message);
  } finally {
    btn.innerHTML = origText;
    btn.disabled = !(LAST_RESULT && LAST_RESULT.overall_pass);
    renderAuthUi();
  }
}

async function handlePdfUpload(file) {
  if (!file) return;
  const statusEl = document.getElementById("pdfStatusText");
  const resultArea = document.getElementById("pdfResultArea");
  const candWrap = document.getElementById("pdfCandidates");
  const previewImg = document.getElementById("pdfPreviewImg");
  const listTitle = document.getElementById("pdfListTitle");

  statusEl.textContent = `Đang phân tích bản vẽ "${file.name}"...`;
  try {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch("/api/parse-pdf", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không đọc được file PDF.");

    statusEl.textContent = data.message;
    previewImg.src = data.preview_b64;
    listTitle.textContent = `Cấu kiện phát hiện (${data.candidates.length}) — ${data.filename}`;
    resultArea.classList.remove("hidden");

    if (!data.candidates.length) {
      candWrap.innerHTML = `<div class="pdf-cand-desc">Không có cấu kiện tự động — hãy xem ảnh trang vẽ bên trái và nhập số liệu thủ công.</div>`;
      return;
    }

    candWrap.innerHTML = data.candidates
      .map(
        (c, idx) => `
        <div class="pdf-cand-card">
          <div class="pdf-cand-info">
            <div class="pdf-cand-title">
              <span class="elem-tag">${esc(ELEMENT_LABELS[c.element] || c.element)}</span>
              <span>${fmtMathHtml(c.label)}</span>
            </div>
            <div class="pdf-cand-desc">${fmtMathHtml(c.description)}</div>
          </div>
          <button type="button" class="btn-chip" data-apply-cand="${idx}">Áp dụng →</button>
        </div>`
      )
      .join("");

    candWrap.querySelectorAll("[data-apply-cand]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cand = data.candidates[Number(btn.dataset.applyCand)];
        if (!cand) return;
        // Switch tab to candidate element
        CURRENT_ELEMENT = cand.element;
        document.querySelectorAll(".tab-btn").forEach((b) => {
          b.classList.toggle("active", b.dataset.element === CURRENT_ELEMENT);
        });
        // Apply extracted dimensions into active state
        const st = getActiveState();
        Object.entries(cand.dims || {}).forEach(([k, v]) => {
          if (k in st) st[k] = v;
        });
        document.getElementById("pdfModal").classList.add("hidden");
        if (INPUT_MODE === "wizard") WIZARD_STEP = 2;
        renderForm();
        if (VIEWER_3D) {
          VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
          requestAnimationFrame(() => VIEWER_3D.resize());
        }
        runCalculation();
      });
    });
  } catch (err) {
    statusEl.textContent = `Lỗi: ${err.message}`;
  }
}

async function exportWord() {
  if (!LAST_RESULT || !LAST_RESULT.overall_pass) return;
  if (!AUTH_USER) {
    openAuthModal("login", `Đăng nhập để xuất thuyết minh Word (tặng ${BILLING_CONFIG.free_word_limit || 2} lượt miễn phí).`, exportWord);
    return;
  }
  const btn = document.getElementById("exportWordBtn");
  const origText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Đang tạo file Word...";
  showError("");
  try {
    const project_info = {
      project_name: document.getElementById("projName").value.trim(),
      item_name: document.getElementById("projItem").value.trim(),
      author: document.getElementById("projAuthor").value.trim(),
    };
    const res = await fetch(`/api/export-word/${CURRENT_ELEMENT}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ inputs: { ...getActiveState(), system: CURRENT_SYSTEM }, project_info }),
    });
    if (!res.ok) {
      const errData = await res.json();
      if (res.status === 401) {
        openAuthModal("login", errData.detail, exportWord);
        return;
      }
      if (res.status === 402) {
        openProModal(errData.detail);
        return;
      }
      throw new Error(errData.detail || "Không thể xuất file Word.");
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const sysSlug = CURRENT_SYSTEM === "aluminum" ? "nhom_" : (CURRENT_SYSTEM === "steel" ? "thep_" : "go_");
    a.download = `Thuyet_minh_van_khuon_${sysSlug}${CURRENT_ELEMENT}.docx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    await refreshAuth();
  } catch (err) {
    showError(err.message);
  } finally {
    btn.textContent = origText;
    btn.disabled = !(LAST_RESULT && LAST_RESULT.overall_pass);
  }
}

async function init() {
  loadSettings();
  loadInputMode();
  try {
    const res = await fetch("/api/presets");
    PRESETS = await res.json();
    STATE_BY_SYS.plywood = JSON.parse(JSON.stringify(PRESETS.defaults));
    STATE_BY_SYS.steel = JSON.parse(JSON.stringify(PRESETS.defaults_steel));
    STATE_BY_SYS.aluminum = JSON.parse(JSON.stringify(PRESETS.defaults_aluminum));

    const container3d = document.getElementById("viewer3dContainer");
    if (container3d) {
      try {
        VIEWER_3D = new FormworkViewer3D(container3d);
        VIEWER_3D.setTheme(UI_SETTINGS.theme === "dark");
      } catch (webglErr) {
        console.warn("WebGL init failed:", webglErr);
      }
    }

    // Settings modal wiring
    const settingsModal = document.getElementById("settingsModal");
    document.getElementById("openSettingsBtn").addEventListener("click", () => {
      applySettings();
      settingsModal.classList.remove("hidden");
    });

    // Usage Guide modal wiring
    const guideModal = document.getElementById("guideModal");
    const closeGuide = () => guideModal.classList.add("hidden");
    document.getElementById("openGuideBtn").addEventListener("click", () => guideModal.classList.remove("hidden"));
    document.getElementById("guideModalClose").addEventListener("click", closeGuide);
    document.getElementById("guideCloseBtn").addEventListener("click", closeGuide);
    guideModal.addEventListener("click", (e) => {
      if (e.target.id === "guideModal") closeGuide();
    });
    document.getElementById("guideStartWizardBtn").addEventListener("click", () => {
      INPUT_MODE = "wizard";
      WIZARD_STEP = 1;
      saveInputMode();
      closeGuide();
      renderForm();
    });

    // Input Mode (Từng bước vs Tất cả) & Wizard Stepper wiring
    document.querySelectorAll(".imode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        INPUT_MODE = btn.dataset.imode;
        saveInputMode();
        renderForm();
      });
    });
    document.querySelectorAll("#wizardStepper .wstep-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        WIZARD_STEP = Number(btn.dataset.wstep);
        renderForm();
      });
    });
    document.getElementById("wizPrevBtn").addEventListener("click", () => {
      if (WIZARD_STEP > 1) {
        WIZARD_STEP -= 1;
        renderForm();
      }
    });
    document.getElementById("wizNextBtn").addEventListener("click", () => {
      WIZARD_STEP = WIZARD_STEP < 4 ? WIZARD_STEP + 1 : 1;
      renderForm();
    });
    const closeSettings = () => settingsModal.classList.add("hidden");
    document.getElementById("settingsModalClose").addEventListener("click", closeSettings);
    document.getElementById("doneSettingsBtn").addEventListener("click", closeSettings);
    settingsModal.addEventListener("click", (e) => {
      if (e.target.id === "settingsModal") closeSettings();
    });
    document.querySelectorAll("[data-set-key]").forEach((btn) => {
      btn.addEventListener("click", () => {
        UI_SETTINGS[btn.dataset.setKey] = btn.dataset.setVal;
        applySettings();
        saveSettings();
      });
    });
    document.getElementById("resetSettingsBtn").addEventListener("click", () => {
      UI_SETTINGS = { ...DEFAULT_SETTINGS };
      applySettings();
      saveSettings();
    });

    // Joist modal wiring
    document.getElementById("joistModalClose").addEventListener("click", closeJoistModal);
    document.getElementById("joistModal").addEventListener("click", (e) => {
      if (e.target.id === "joistModal") closeJoistModal();
    });
    document.querySelectorAll("#joistModalCats .cat-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#joistModalCats .cat-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        ACTIVE_PICK_CAT = btn.dataset.cat;
        renderJoistModalGrid();
      });
    });

    // 3D / 2D view switch
    const mode3dBtn = document.getElementById("mode3dBtn");
    const mode2dBtn = document.getElementById("mode2dBtn");
    const panel3d = document.getElementById("panel3d");
    const svgDiagram = document.getElementById("svgDiagram");
    const toolbar3d = document.getElementById("toolbar3d");

    mode3dBtn.addEventListener("click", () => {
      mode3dBtn.classList.add("active");
      mode2dBtn.classList.remove("active");
      panel3d.classList.remove("hidden");
      toolbar3d.classList.remove("hidden");
      svgDiagram.classList.add("hidden");
      if (VIEWER_3D) {
        VIEWER_3D.resize();
        VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
      }
    });

    mode2dBtn.addEventListener("click", () => {
      mode2dBtn.classList.add("active");
      mode3dBtn.classList.remove("active");
      panel3d.classList.add("hidden");
      toolbar3d.classList.add("hidden");
      svgDiagram.classList.remove("hidden");
    });

    document.querySelectorAll("[data-view]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (VIEWER_3D) VIEWER_3D.setView(btn.dataset.view);
      });
    });
    document.getElementById("toggleConcrete").addEventListener("change", (e) => {
      if (VIEWER_3D) VIEWER_3D.setConcreteVisible(e.target.checked);
    });

    document.querySelectorAll(".sys-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".sys-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        CURRENT_SYSTEM = btn.dataset.system;
        renderForm();
        if (VIEWER_3D) {
          VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
          requestAnimationFrame(() => VIEWER_3D.resize());
        }
        runCalculation();
      });
    });

    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        CURRENT_ELEMENT = btn.dataset.element;
        renderForm();
        if (VIEWER_3D) {
          VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
          requestAnimationFrame(() => VIEWER_3D.resize());
        }
        runCalculation();
      });
    });

    const tabMap = {
      checks: document.getElementById("tabChecks"),
      loads: document.getElementById("tabLoads"),
      boq: document.getElementById("tabBoq"),
    };
    document.querySelectorAll(".res-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".res-tab").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const target = btn.dataset.restab;
        Object.entries(tabMap).forEach(([k, el]) => el?.classList.toggle("hidden", k !== target));
      });
    });

    document.getElementById("resetBtn").addEventListener("click", () => {
      const src = CURRENT_SYSTEM === "aluminum" ? PRESETS.defaults_aluminum : (CURRENT_SYSTEM === "steel" ? PRESETS.defaults_steel : PRESETS.defaults);
      STATE_BY_SYS[CURRENT_SYSTEM][CURRENT_ELEMENT] = JSON.parse(JSON.stringify(src[CURRENT_ELEMENT]));
      renderForm();
      if (VIEWER_3D) {
        VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
        VIEWER_3D.setView("iso");
      }
      runCalculation();
    });

    document.getElementById("exportWordBtn").addEventListener("click", exportWord);
    document.getElementById("exportIfcBtn").addEventListener("click", exportIfc);

    // PDF Import modal wiring
    const pdfModal = document.getElementById("pdfModal");
    const pdfFileInput = document.getElementById("pdfFileInput");
    const pdfDropzone = document.getElementById("pdfDropzone");
    document.getElementById("openPdfBtn").addEventListener("click", tryOpenPdfModal);
    document.getElementById("pdfModalClose").addEventListener("click", () => pdfModal.classList.add("hidden"));
    pdfModal.addEventListener("click", (e) => {
      if (e.target.id === "pdfModal") pdfModal.classList.add("hidden");
    });
    document.getElementById("pdfBrowseBtn").addEventListener("click", () => pdfFileInput.click());
    pdfFileInput.addEventListener("change", (e) => {
      if (e.target.files && e.target.files[0]) handlePdfUpload(e.target.files[0]);
    });
    pdfDropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      pdfDropzone.classList.add("dragover");
    });
    pdfDropzone.addEventListener("dragleave", () => pdfDropzone.classList.remove("dragover"));
    pdfDropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      pdfDropzone.classList.remove("dragover");
      if (e.dataTransfer.files && e.dataTransfer.files[0]) handlePdfUpload(e.dataTransfer.files[0]);
    });
    document.getElementById("toggleProjectBtn").addEventListener("click", () => {
      document.getElementById("projectPanel").classList.toggle("hidden");
      if (VIEWER_3D) setTimeout(() => VIEWER_3D.resize(), 40);
    });

    // Auth modal & Pro modal wiring
    document.getElementById("authModalClose").addEventListener("click", closeAuthModal);
    document.getElementById("authModal").addEventListener("click", (e) => {
      if (e.target.id === "authModal") closeAuthModal();
    });
    document.querySelectorAll(".auth-tab").forEach((b) => {
      b.addEventListener("click", () => setAuthMode(b.dataset.authMode));
    });
    document.getElementById("authForm").addEventListener("submit", handleAuthSubmit);

    document.getElementById("proModalClose").addEventListener("click", closeProModal);
    document.getElementById("proModal").addEventListener("click", (e) => {
      if (e.target.id === "proModal") closeProModal();
    });
    document.getElementById("proBackToPlansBtn").addEventListener("click", () => {
      document.getElementById("proPaymentBox").classList.add("hidden");
      document.getElementById("proPlansGrid").classList.remove("hidden");
    });
    document.getElementById("copyOrderCodeBtn").addEventListener("click", async () => {
      if (!CURRENT_ORDER) return;
      try {
        await navigator.clipboard.writeText(CURRENT_ORDER.order_code);
        const cb = document.getElementById("copyOrderCodeBtn");
        cb.textContent = "Đã chép ✓";
        setTimeout(() => (cb.textContent = "Sao chép"), 1400);
      } catch (_) {}
    });
    document.getElementById("inputForm").addEventListener("submit", (e) => e.preventDefault());
    document.getElementById("demoConfirmPayBtn").addEventListener("click", demoConfirmOrder);
    document.getElementById("optimizeModalClose")?.addEventListener("click", closeOptimizeModal);
    document.getElementById("optimizeModal")?.addEventListener("click", (e) => {
      if (e.target.id === "optimizeModal") closeOptimizeModal();
    });

    await refreshAuth();
    renderForm();
    if (VIEWER_3D) VIEWER_3D.update(CURRENT_ELEMENT, PRESETS, getActiveState());
    await runCalculation();
  } catch (err) {
    showError("Không thể khởi tạo dữ liệu từ máy chủ: " + err.message);
  }
}

document.addEventListener("DOMContentLoaded", init);
