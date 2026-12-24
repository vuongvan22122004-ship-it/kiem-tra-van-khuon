"""User authentication, Pro subscription plans, and VietQR order/webhook billing (SQLite, stdlib-only)."""

from __future__ import annotations
import base64
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent

FREE_WORD_LIMIT = 2
SESSION_TTL_SECONDS = 30 * 24 * 3600  # 30 days
PBKDF2_ITERS = 200_000

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ORDER_CODE_RE = re.compile(r"VKPRO[A-Z0-9]{6}", re.IGNORECASE)

PLANS: Dict[str, Dict[str, Any]] = {
    "pro_week": {
        "id": "pro_week",
        "name": "Gói Sinh viên",
        "duration_days": 7,
        "amount_vnd": 39_000,
        "badge": "Đồ án / PBL",
        "popular": False,
        "features": [
            "Tự động đề xuất phương án tối ưu (1 click)",
            "Xuất Word (.docx) chuẩn Equation không giới hạn",
            "Xuất mô hình 3D Revit (.ifc) 2019 → mới nhất",
            "Nhập bản vẽ PDF tự động lấy kích thước",
            "Hiệu lực 7 ngày — phù hợp chạy đồ án",
        ],
    },
    "pro_month": {
        "id": "pro_month",
        "name": "Gói Kỹ sư Pro",
        "duration_days": 30,
        "amount_vnd": 129_000,
        "badge": "Phổ biến nhất",
        "popular": True,
        "features": [
            "Tự động đề xuất phương án tối ưu (1 click)",
            "Xuất Word (.docx) chuẩn Equation không giới hạn",
            "Xuất mô hình 3D Revit (.ifc) 2019 → mới nhất",
            "Nhập bản vẽ PDF tự động lấy kích thước",
            "Hiệu lực 30 ngày — tối ưu cho kỹ sư biện pháp",
        ],
    },
    "pro_year": {
        "id": "pro_year",
        "name": "Gói Doanh nghiệp",
        "duration_days": 365,
        "amount_vnd": 990_000,
        "badge": "Tiết kiệm 36%",
        "popular": False,
        "features": [
            "Tự động đề xuất phương án tối ưu (1 click)",
            "Toàn bộ tính năng Pro không giới hạn cả năm",
            "Xuất Word & Revit (.ifc) cho mọi dự án",
            "Nhập PDF tự động không giới hạn",
            "Chỉ ~82.500đ/tháng — hỗ trợ ưu tiên",
        ],
    },
}


def _db_path() -> Path:
    custom = os.environ.get("VK_DB_PATH")
    p = Path(custom) if custom else (BASE_DIR / "data" / "app.db")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _secret_key() -> bytes:
    env_key = os.environ.get("VK_SECRET_KEY", "").strip()
    if env_key:
        return env_key.encode("utf-8")
    key_file = _db_path().parent / ".secret_key"
    if key_file.exists():
        raw = key_file.read_text(encoding="utf-8").strip()
        if len(raw) >= 32:
            return raw.encode("utf-8")
    raw = secrets.token_hex(32)
    key_file.write_text(raw, encoding="utf-8")
    return raw.encode("utf-8")


@contextmanager
def _connect():
    conn = sqlite3.connect(str(_db_path()), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _parse_iso(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _bank_config() -> Dict[str, Any]:
    return {
        "bank_bin": os.environ.get("VK_BANK_BIN", "970422").strip(),
        "bank_name": os.environ.get("VK_BANK_NAME_SHORT", "MB Bank").strip(),
        "bank_account": os.environ.get("VK_BANK_ACCOUNT", "0123456789").strip(),
        "bank_owner": os.environ.get("VK_BANK_OWNER", "CHU TAI KHOAN").strip(),
        "demo_billing": os.environ.get("VK_DEMO_BILLING", "1").strip() == "1",
    }


def get_billing_public_config() -> Dict[str, Any]:
    cfg = _bank_config()
    return {
        "plans": list(PLANS.values()),
        "free_word_limit": FREE_WORD_LIMIT,
        "demo_billing": cfg["demo_billing"],
        "bank_name": cfg["bank_name"],
        "bank_account": cfg["bank_account"],
        "bank_owner": cfg["bank_owner"],
    }


def _build_vietqr_url(amount_vnd: int, order_code: str) -> str:
    cfg = _bank_config()
    bin_code = urllib.parse.quote(cfg["bank_bin"])
    acc = urllib.parse.quote(cfg["bank_account"])
    params = urllib.parse.urlencode(
        {
            "amount": str(int(amount_vnd)),
            "addInfo": order_code,
            "accountName": cfg["bank_owner"],
        }
    )
    return f"https://img.vietqr.io/image/{bin_code}-{acc}-compact2.png?{params}"


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                plan TEXT NOT NULL DEFAULT 'free',
                pro_expires_at TEXT,
                free_word_used INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_code TEXT UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                plan_id TEXT NOT NULL,
                amount_vnd INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                paid_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users (id)
            );

            CREATE TABLE IF NOT EXISTS usage_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                element TEXT NOT NULL DEFAULT '',
                system TEXT NOT NULL DEFAULT '',
                user_id INTEGER,
                ip_hash TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERS)
    return f"pbkdf2_sha256${PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters_s, salt_hex, dk_hex = stored.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iters = int(iters_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode(text + pad)


def create_session_token(user_id: int) -> str:
    payload = {"uid": int(user_id), "exp": int(time.time()) + SESSION_TTL_SECONDS}
    body = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(_secret_key(), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64u_encode(sig)}"


def verify_session_token(token: Optional[str]) -> Optional[int]:
    if not token or "." not in token:
        return None
    try:
        body, sig_b64 = token.split(".", 1)
        expected = hmac.new(_secret_key(), body.encode("ascii"), hashlib.sha256).digest()
        actual = _b64u_decode(sig_b64)
        if not hmac.compare_digest(actual, expected):
            return None
        payload = json.loads(_b64u_decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return int(payload["uid"])
    except Exception:
        return None


def _sanitize_user(row: sqlite3.Row) -> Dict[str, Any]:
    now = _utc_now()
    exp_dt = _parse_iso(row["pro_expires_at"])
    is_pro = bool(exp_dt and exp_dt > now)
    days_left = 0
    if is_pro and exp_dt:
        rem_sec = (exp_dt - now).total_seconds()
        days_left = max(1, int((rem_sec + 86399) // 86400))

    plan_id = row["plan"] if is_pro else "free"
    plan_name = PLANS[plan_id]["name"] if is_pro and plan_id in PLANS else "Miễn phí"
    used = int(row["free_word_used"] or 0)

    return {
        "id": int(row["id"]),
        "email": row["email"],
        "full_name": row["full_name"],
        "role": row["role"],
        "plan": plan_id,
        "plan_name": plan_name,
        "is_pro": is_pro,
        "pro_expires_at": row["pro_expires_at"] if is_pro else None,
        "pro_days_left": days_left,
        "free_word_used": used,
        "free_word_limit": FREE_WORD_LIMIT,
        "free_word_remaining": max(0, FREE_WORD_LIMIT - used),
        "created_at": row["created_at"],
    }


def _format_order(row: sqlite3.Row) -> Dict[str, Any]:
    cfg = _bank_config()
    plan = PLANS.get(row["plan_id"], {})
    return {
        "id": int(row["id"]),
        "order_code": row["order_code"],
        "user_id": int(row["user_id"]),
        "plan_id": row["plan_id"],
        "plan_name": plan.get("name", row["plan_id"]),
        "duration_days": plan.get("duration_days", 0),
        "amount_vnd": int(row["amount_vnd"]),
        "status": row["status"],
        "created_at": row["created_at"],
        "paid_at": row["paid_at"],
        "qr_url": _build_vietqr_url(int(row["amount_vnd"]), row["order_code"]),
        "bank_name": cfg["bank_name"],
        "bank_account": cfg["bank_account"],
        "bank_owner": cfg["bank_owner"],
    }


def register_user(email: str, password: str, full_name: str = "") -> Dict[str, Any]:
    clean_email = (email or "").strip().lower()
    clean_name = (full_name or "").strip()
    if not EMAIL_RE.match(clean_email):
        raise ValueError("Email không đúng định dạng.")
    if not password or len(password) < 6:
        raise ValueError("Mật khẩu cần tối thiểu 6 ký tự.")
    if not clean_name:
        clean_name = clean_email.split("@", 1)[0]

    pw_hash = hash_password(password)
    now_iso = _iso_utc(_utc_now())
    try:
        with _connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO users (email, full_name, password_hash, role, plan, free_word_used, created_at)
                VALUES (?, ?, ?, 'user', 'free', 0, ?)
                """,
                (clean_email, clean_name[:80], pw_hash, now_iso),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return _sanitize_user(row)
    except sqlite3.IntegrityError as exc:
        raise ValueError("Email này đã được đăng ký. Vui lòng đăng nhập.") from exc


def authenticate_user(email: str, password: str) -> Optional[Dict[str, Any]]:
    clean_email = (email or "").strip().lower()
    if not clean_email or not password:
        return None
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            return None
        return _sanitize_user(row)


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        return _sanitize_user(row) if row else None


def increment_free_word(user_id: int) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE users SET free_word_used = free_word_used + 1 WHERE id = ?",
            (int(user_id),),
        )


def _generate_order_code(conn: sqlite3.Connection) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(20):
        code = "VKPRO" + "".join(secrets.choice(alphabet) for _ in range(6))
        exists = conn.execute("SELECT 1 FROM orders WHERE order_code = ?", (code,)).fetchone()
        if not exists:
            return code
    raise RuntimeError("Không tạo được mã đơn hàng duy nhất.")


def create_order(user_id: int, plan_id: str) -> Dict[str, Any]:
    plan = PLANS.get(plan_id)
    if not plan:
        raise ValueError("Gói nâng cấp không hợp lệ.")
    now_iso = _iso_utc(_utc_now())
    with _connect() as conn:
        code = _generate_order_code(conn)
        cur = conn.execute(
            """
            INSERT INTO orders (order_code, user_id, plan_id, amount_vnd, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (code, int(user_id), plan_id, int(plan["amount_vnd"]), now_iso),
        )
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _format_order(row)


def list_user_orders(user_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (int(user_id), int(limit)),
        ).fetchall()
        return [_format_order(r) for r in rows]


def get_order_by_code(order_code: str) -> Optional[Dict[str, Any]]:
    code = (order_code or "").strip().upper()
    if not code:
        return None
    with _connect() as conn:
        row = conn.execute("SELECT * FROM orders WHERE order_code = ?", (code,)).fetchone()
        return _format_order(row) if row else None


def mark_order_paid(order_code: str) -> Optional[Dict[str, Any]]:
    code = (order_code or "").strip().upper()
    if not code:
        return None
    now = _utc_now()
    now_iso = _iso_utc(now)

    with _connect() as conn:
        order_row = conn.execute("SELECT * FROM orders WHERE order_code = ?", (code,)).fetchone()
        if not order_row:
            return None
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (order_row["user_id"],)).fetchone()
        if not user_row:
            return None

        # Idempotent: if already paid, just return current state
        if order_row["status"] == "paid":
            return {"order": _format_order(order_row), "user": _sanitize_user(user_row), "already_paid": True}

        plan = PLANS.get(order_row["plan_id"], PLANS["pro_month"])
        curr_exp = _parse_iso(user_row["pro_expires_at"])
        base_dt = curr_exp if (curr_exp and curr_exp > now) else now
        new_exp = _iso_utc(base_dt + timedelta(days=int(plan["duration_days"])))

        conn.execute(
            "UPDATE orders SET status = 'paid', paid_at = ? WHERE id = ?",
            (now_iso, order_row["id"]),
        )
        conn.execute(
            "UPDATE users SET plan = ?, pro_expires_at = ? WHERE id = ?",
            (order_row["plan_id"], new_exp, user_row["id"]),
        )
        updated_order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_row["id"],)).fetchone()
        updated_user = conn.execute("SELECT * FROM users WHERE id = ?", (user_row["id"],)).fetchone()
        return {"order": _format_order(updated_order), "user": _sanitize_user(updated_user), "already_paid": False}


def process_payment_webhook(payload: Dict[str, Any], provided_secret: str = "") -> Dict[str, Any]:
    """Handle PayOS / SePay style VietQR bank transfer webhook callbacks."""
    configured_secret = os.environ.get("VK_WEBHOOK_SECRET", "").strip()
    if configured_secret:
        clean_provided = (provided_secret or "").strip()
        if clean_provided.lower().startswith("apikey "):
            clean_provided = clean_provided[7:].strip()
        elif clean_provided.lower().startswith("bearer "):
            clean_provided = clean_provided[7:].strip()
        if not hmac.compare_digest(clean_provided, configured_secret):
            raise PermissionError("Webhook secret không hợp lệ.")

    # Extract order code from common VietQR webhook fields
    search_blob = " ".join(
        str(payload.get(k, "")) for k in ("order_code", "content", "description", "addInfo")
    )
    m = ORDER_CODE_RE.search(search_blob.upper())
    if not m:
        raise ValueError("Không tìm thấy mã đơn VKPRO hợp lệ trong nội dung chuyển khoản.")
    order_code = m.group(0).upper()

    order = get_order_by_code(order_code)
    if not order:
        raise ValueError(f"Không tìm thấy đơn hàng {order_code}.")

    # Verify amount if provided
    raw_amt = payload.get("transferAmount", payload.get("amount"))
    if raw_amt is not None:
        try:
            paid_amt = int(float(raw_amt))
        except (TypeError, ValueError) as exc:
            raise ValueError("Số tiền không hợp lệ.") from exc
        if paid_amt < order["amount_vnd"]:
            raise ValueError(f"Số tiền chuyển ({paid_amt:,}đ) nhỏ hơn giá trị đơn ({order['amount_vnd']:,}đ).")

    result = mark_order_paid(order_code)
    if not result:
        raise ValueError("Không thể cập nhật trạng thái đơn hàng.")
    return result


# ===== Admin Auth, Analytics & Manual Pro Management =====

ADMIN_SESSION_TTL = 365 * 24 * 3600  # 1 year (persistent admin Pro access)


def get_virtual_admin_user() -> Dict[str, Any]:
    return {
        "id": 0,
        "email": "admin@system",
        "full_name": "Admin",
        "role": "admin",
        "plan": "admin",
        "plan_name": "Admin Pro (Vĩnh viễn)",
        "is_pro": True,
        "is_admin": True,
        "pro_expires_at": None,
        "pro_days_left": 9999,
        "free_word_used": 0,
        "free_word_limit": FREE_WORD_LIMIT,
        "free_word_remaining": FREE_WORD_LIMIT,
        "created_at": "",
    }


def get_admin_password() -> str:
    return os.environ.get("VK_ADMIN_PASSWORD", "admin123456").strip()


def create_admin_token() -> str:
    payload = {"role": "admin", "exp": int(time.time()) + ADMIN_SESSION_TTL}
    body = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(_secret_key(), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64u_encode(sig)}"


def verify_admin_token(token: Optional[str]) -> bool:
    if not token or "." not in token:
        return False
    try:
        body, sig_b64 = token.split(".", 1)
        expected = hmac.new(_secret_key(), body.encode("ascii"), hashlib.sha256).digest()
        actual = _b64u_decode(sig_b64)
        if not hmac.compare_digest(actual, expected):
            return False
        payload = json.loads(_b64u_decode(body).decode("utf-8"))
        return payload.get("role") == "admin" and int(payload.get("exp", 0)) >= int(time.time())
    except Exception:
        return False


def _hash_ip(client_ip: str) -> str:
    raw = (client_ip or "").strip()
    if not raw:
        return ""
    return hashlib.sha256(_secret_key() + b":" + raw.encode("utf-8")).hexdigest()[:12]


def log_event(
    event_type: str,
    element: str = "",
    system: str = "",
    user_id: Optional[int] = None,
    client_ip: str = "",
) -> None:
    try:
        now_iso = _iso_utc(_utc_now())
        ip_h = _hash_ip(client_ip)
        with _connect() as conn:
            conn.execute(
                """
                INSERT INTO usage_events (event_type, element, system, user_id, ip_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (str(event_type)[:32], str(element)[:24], str(system)[:24], user_id, ip_h, now_iso),
            )
    except Exception:
        pass


def admin_set_user_pro(user_id: int, days: int) -> Optional[Dict[str, Any]]:
    now = _utc_now()
    with _connect() as conn:
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if not user_row:
            return None
        if int(days) <= 0:
            conn.execute(
                "UPDATE users SET plan = 'free', pro_expires_at = NULL WHERE id = ?",
                (int(user_id),),
            )
        else:
            d = int(days)
            plan_id = "pro_year" if d >= 180 else ("pro_month" if d >= 20 else "pro_week")
            curr_exp = _parse_iso(user_row["pro_expires_at"])
            base_dt = curr_exp if (curr_exp and curr_exp > now) else now
            new_exp = _iso_utc(base_dt + timedelta(days=d))
            conn.execute(
                "UPDATE users SET plan = ?, pro_expires_at = ? WHERE id = ?",
                (plan_id, new_exp, int(user_id)),
            )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        return _sanitize_user(updated)


def get_admin_stats() -> Dict[str, Any]:
    today_prefix = _utc_now().date().isoformat()
    with _connect() as conn:
        total_visits = conn.execute("SELECT COUNT(*) FROM usage_events WHERE event_type = 'visit'").fetchone()[0]
        unique_visitors = conn.execute(
            "SELECT COUNT(DISTINCT ip_hash) FROM usage_events WHERE event_type = 'visit' AND ip_hash != ''"
        ).fetchone()[0]
        visits_today = conn.execute(
            "SELECT COUNT(*) FROM usage_events WHERE event_type = 'visit' AND created_at LIKE ?",
            (f"{today_prefix}%",),
        ).fetchone()[0]
        total_calcs = conn.execute("SELECT COUNT(*) FROM usage_events WHERE event_type = 'calc'").fetchone()[0]
        total_word = conn.execute("SELECT COUNT(*) FROM usage_events WHERE event_type = 'export_word'").fetchone()[0]
        total_ifc = conn.execute("SELECT COUNT(*) FROM usage_events WHERE event_type = 'export_ifc'").fetchone()[0]
        total_pdf = conn.execute("SELECT COUNT(*) FROM usage_events WHERE event_type = 'parse_pdf'").fetchone()[0]

        user_rows = conn.execute("SELECT * FROM users ORDER BY id DESC LIMIT 200").fetchall()
        users = [_sanitize_user(r) for r in user_rows]
        email_map = {u["id"]: u["email"] for u in users}
        pro_users = sum(1 for u in users if u["is_pro"])

        order_rows = conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 200").fetchall()
        orders = []
        paid_orders = 0
        pending_orders = 0
        total_revenue = 0
        for r in order_rows:
            od = _format_order(r)
            od["user_email"] = email_map.get(od["user_id"], f"#{od['user_id']}")
            orders.append(od)
            if od["status"] == "paid":
                paid_orders += 1
                total_revenue += od["amount_vnd"]
            else:
                pending_orders += 1

        event_rows = conn.execute(
            "SELECT id, event_type, element, system, user_id, ip_hash, created_at FROM usage_events ORDER BY id DESC LIMIT 40"
        ).fetchall()
        recent_events = [
            {
                "id": int(r["id"]),
                "event_type": r["event_type"],
                "element": r["element"],
                "system": r["system"],
                "user_email": email_map.get(r["user_id"], "Khách") if r["user_id"] else "Khách",
                "ip_hash": r["ip_hash"],
                "created_at": r["created_at"],
            }
            for r in event_rows
        ]

    return {
        "summary": {
            "total_visits": int(total_visits),
            "unique_visitors": int(unique_visitors),
            "visits_today": int(visits_today),
            "total_calcs": int(total_calcs),
            "total_word_exports": int(total_word),
            "total_ifc_exports": int(total_ifc),
            "total_pdf_parses": int(total_pdf),
            "total_users": len(users),
            "pro_users": pro_users,
            "free_users": len(users) - pro_users,
            "total_orders": len(orders),
            "paid_orders": paid_orders,
            "pending_orders": pending_orders,
            "total_revenue_vnd": total_revenue,
        },
        "users": users,
        "orders": orders,
        "recent_events": recent_events,
    }
