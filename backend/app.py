"""Starlette API & static web server for Formwork Checking Web App."""

from __future__ import annotations
import hmac
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from backend.auth import (
    ADMIN_SESSION_TTL,
    FREE_WORD_LIMIT,
    SESSION_TTL_SECONDS,
    admin_set_user_pro,
    authenticate_user,
    create_admin_token,
    create_order,
    create_session_token,
    get_admin_password,
    get_admin_stats,
    get_billing_public_config,
    get_order_by_code,
    get_user_by_id,
    get_virtual_admin_user,
    increment_free_word,
    init_db,
    list_user_orders,
    log_event,
    mark_order_paid,
    process_payment_webhook,
    register_user,
    verify_admin_token,
    verify_session_token,
)
from backend.engine import calculate
from backend.ifc_export import build_ifc_model
from backend.materials import get_presets_payload
from backend.optimizer import optimize_formwork
from backend.pdf_parser import parse_structural_pdf
from backend.word_export import build_word_report

FRONTEND_DIR = BASE_DIR / "frontend"
SESSION_COOKIE = "vk_session"
ADMIN_COOKIE = "vk_admin_session"

init_db()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("X-Forwarded-For", "")
    if fwd:
        return fwd.split(",", 1)[0].strip()
    return request.client.host if request.client else ""


def is_admin(request: Request) -> bool:
    return verify_admin_token(request.cookies.get(ADMIN_COOKIE))


def _log_uid(user):
    return user["id"] if (user and int(user.get("id", 0)) > 0) else None


def get_current_user(request: Request):
    adm = is_admin(request)
    token = request.cookies.get(SESSION_COOKIE)
    uid = verify_session_token(token)
    if uid:
        u = get_user_by_id(uid)
        if u:
            u["is_admin"] = adm
            if adm:
                u["is_pro"] = True
                u["plan_name"] = "Admin Pro (Vĩnh viễn)"
                u["pro_days_left"] = 9999
            return u
    if adm:
        return get_virtual_admin_user()
    return None


def _set_session_cookie(response: JSONResponse, user_id: int) -> JSONResponse:
    token = create_session_token(user_id)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return response


async def index(request: Request):
    u = get_current_user(request)
    log_event("visit", user_id=_log_uid(u), client_ip=_client_ip(request))
    return FileResponse(FRONTEND_DIR / "index.html")


async def admin_page(request: Request):
    return FileResponse(FRONTEND_DIR / "admin.html")


async def api_admin_auto(request: Request):
    """One-click bookmark login: sets 1-year stateless Admin Pro cookie and redirects to '/'."""
    key = request.query_params.get("key", "").strip()
    if not key or not hmac.compare_digest(key, get_admin_password()):
        return JSONResponse({"detail": "Khóa quản trị không hợp lệ."}, status_code=401)
    resp = RedirectResponse(url="/", status_code=302)
    resp.set_cookie(
        ADMIN_COOKIE,
        create_admin_token(),
        max_age=ADMIN_SESSION_TTL,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return resp


async def api_admin_login(request: Request):
    try:
        body = await request.json()
        pwd = str(body.get("password", "")).strip()
        if not hmac.compare_digest(pwd, get_admin_password()):
            return JSONResponse({"detail": "Mật khẩu quản trị không đúng."}, status_code=401)
        resp = JSONResponse({"ok": True})
        resp.set_cookie(
            ADMIN_COOKIE,
            create_admin_token(),
            max_age=ADMIN_SESSION_TTL,
            httponly=True,
            samesite="lax",
            path="/",
        )
        return resp
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi đăng nhập quản trị: {exc}"}, status_code=500)


async def api_admin_logout(request: Request):
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(ADMIN_COOKIE, path="/")
    return resp


async def api_admin_stats(request: Request):
    if not is_admin(request):
        return JSONResponse({"detail": "Cần đăng nhập quản trị."}, status_code=401)
    return JSONResponse(get_admin_stats())


async def api_admin_approve_order(request: Request):
    if not is_admin(request):
        return JSONResponse({"detail": "Cần đăng nhập quản trị."}, status_code=401)
    try:
        body = await request.json()
        order_code = str(body.get("order_code", "")).strip().upper()
        res = mark_order_paid(order_code)
        if not res:
            return JSONResponse({"detail": "Không tìm thấy đơn hàng."}, status_code=404)
        if not res.get("already_paid"):
            log_event("pro_paid", system=res["order"]["plan_id"], user_id=res["user"]["id"], client_ip=_client_ip(request))
        return JSONResponse(res)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi duyệt đơn: {exc}"}, status_code=500)


async def api_admin_set_pro(request: Request):
    if not is_admin(request):
        return JSONResponse({"detail": "Cần đăng nhập quản trị."}, status_code=401)
    try:
        body = await request.json()
        user_id = int(body.get("user_id", 0))
        days = int(body.get("days", 0))
        user = admin_set_user_pro(user_id, days)
        if not user:
            return JSONResponse({"detail": "Không tìm thấy tài khoản."}, status_code=404)
        if days > 0:
            log_event("pro_paid", system=f"manual_{days}d", user_id=user["id"], client_ip=_client_ip(request))
        return JSONResponse({"user": user})
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi cập nhật gói Pro: {exc}"}, status_code=500)


async def api_health(request: Request):
    return JSONResponse({"ok": True})


async def api_presets(request: Request):
    return JSONResponse(get_presets_payload())


async def api_calculate(request: Request):
    element = request.path_params["element"]
    try:
        payload = await request.json()
        result = calculate(element, payload)
        u = get_current_user(request)
        log_event("calc", element=element, system=result.get("system", ""), user_id=_log_uid(u), client_ip=_client_ip(request))
        return JSONResponse(result)
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi tính toán: {exc}"}, status_code=500)


async def api_optimize(request: Request):
    """Pro-only automatic formwork optimizer: proposes optimal 100%-passing configuration."""
    user = get_current_user(request)
    if not user:
        return JSONResponse(
            {
                "detail": "Vui lòng đăng nhập để sử dụng tính năng Tự động đề xuất phương án tối ưu (Pro).",
                "code": "AUTH_REQUIRED",
            },
            status_code=401,
        )
    if not user["is_pro"]:
        return JSONResponse(
            {
                "detail": "Tự động đề xuất phương án tối ưu là tính năng dành riêng cho gói Pro.",
                "code": "PRO_REQUIRED",
            },
            status_code=402,
        )
    element = request.path_params["element"]
    try:
        payload = await request.json()
        out = optimize_formwork(element, payload)
        log_event("optimize", element=element, system=out.get("system", ""), user_id=_log_uid(user), client_ip=_client_ip(request))
        return JSONResponse(out)
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi tối ưu phương án: {exc}"}, status_code=500)


async def api_auth_me(request: Request):
    user = get_current_user(request)
    payload = {"user": user}
    payload.update(get_billing_public_config())
    return JSONResponse(payload)


async def api_auth_register(request: Request):
    try:
        body = await request.json()
        user = register_user(
            email=body.get("email", ""),
            password=body.get("password", ""),
            full_name=body.get("full_name", ""),
        )
        log_event("register", user_id=user["id"], client_ip=_client_ip(request))
        resp = JSONResponse({"user": user})
        return _set_session_cookie(resp, user["id"])
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi đăng ký: {exc}"}, status_code=500)


async def api_auth_login(request: Request):
    try:
        body = await request.json()
        user = authenticate_user(body.get("email", ""), body.get("password", ""))
        if not user:
            return JSONResponse({"detail": "Email hoặc mật khẩu không đúng."}, status_code=401)
        resp = JSONResponse({"user": user})
        return _set_session_cookie(resp, user["id"])
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi đăng nhập: {exc}"}, status_code=500)


async def api_auth_logout(request: Request):
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE, path="/")
    resp.delete_cookie(ADMIN_COOKIE, path="/")
    return resp


async def api_billing_create_order(request: Request):
    user = get_current_user(request)
    if not user:
        return JSONResponse(
            {"detail": "Vui lòng đăng nhập trước khi nâng cấp gói Pro.", "code": "AUTH_REQUIRED"},
            status_code=401,
        )
    if int(user.get("id", 0)) == 0:
        return JSONResponse({"detail": "Tài khoản Admin đã có toàn quyền Pro vĩnh viễn."}, status_code=400)
    try:
        body = await request.json()
        order = create_order(user["id"], body.get("plan_id", "pro_month"))
        return JSONResponse({"order": order})
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi tạo đơn hàng: {exc}"}, status_code=500)


async def api_billing_orders(request: Request):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"detail": "Chưa đăng nhập.", "code": "AUTH_REQUIRED"}, status_code=401)
    if int(user.get("id", 0)) == 0:
        return JSONResponse({"orders": []})
    return JSONResponse({"orders": list_user_orders(user["id"])})


async def api_billing_demo_confirm(request: Request):
    if os.environ.get("VK_DEMO_BILLING", "1").strip() != "1":
        return JSONResponse({"detail": "Chế độ kích hoạt thử nghiệm đang tắt."}, status_code=403)
    user = get_current_user(request)
    if not user:
        return JSONResponse({"detail": "Chưa đăng nhập.", "code": "AUTH_REQUIRED"}, status_code=401)
    if int(user.get("id", 0)) == 0:
        return JSONResponse({"detail": "Tài khoản Admin đã có toàn quyền Pro vĩnh viễn."}, status_code=400)
    try:
        body = await request.json()
        order_code = str(body.get("order_code", "")).strip().upper()
        order = get_order_by_code(order_code)
        if not order or order["user_id"] != user["id"]:
            return JSONResponse({"detail": "Không tìm thấy đơn hàng hợp lệ."}, status_code=404)
        res = mark_order_paid(order_code)
        if res and not res.get("already_paid"):
            log_event("pro_paid", system=res["order"]["plan_id"], user_id=res["user"]["id"], client_ip=_client_ip(request))
        return JSONResponse(res)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi kích hoạt thử nghiệm: {exc}"}, status_code=500)


async def api_billing_webhook(request: Request):
    try:
        body = await request.json()
        secret = request.headers.get("X-Webhook-Secret") or request.headers.get("Authorization") or ""
        res = process_payment_webhook(body, secret)
        if not res.get("already_paid"):
            log_event("pro_paid", system=res["order"]["plan_id"], user_id=res["user"]["id"], client_ip=_client_ip(request))
        return JSONResponse({"ok": True, "order_code": res["order"]["order_code"], "already_paid": res["already_paid"]})
    except PermissionError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=403)
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi xử lý webhook: {exc}"}, status_code=500)


async def api_export_word(request: Request):
    element = request.path_params["element"]
    try:
        body = await request.json()
        if "inputs" in body and isinstance(body["inputs"], dict):
            calc_inputs = body["inputs"]
            project_info = body.get("project_info") or {}
        else:
            calc_inputs = body
            project_info = body.get("project_info") or {}

        result = calculate(element, calc_inputs)
        if not result["overall_pass"]:
            return JSONResponse(
                {
                    "detail": (
                        "Chưa thỏa mãn tất cả điều kiện kiểm tra. "
                        "Vui lòng điều chỉnh thông số cho đến khi đạt 100% để xuất file Word."
                    ),
                    "failed_names": result["failed_names"],
                },
                status_code=400,
            )

        user = get_current_user(request)
        if not user:
            return JSONResponse(
                {
                    "detail": f"Vui lòng đăng nhập để xuất thuyết minh Word (tặng {FREE_WORD_LIMIT} lượt miễn phí).",
                    "code": "AUTH_REQUIRED",
                },
                status_code=401,
            )
        if not user["is_pro"] and user["free_word_used"] >= FREE_WORD_LIMIT:
            return JSONResponse(
                {
                    "detail": f"Bạn đã dùng hết {FREE_WORD_LIMIT} lượt xuất Word miễn phí. Nâng cấp gói Pro để xuất không giới hạn!",
                    "code": "PRO_REQUIRED",
                },
                status_code=402,
            )

        docx_buf = build_word_report(result, project_info)
        if not user["is_pro"]:
            increment_free_word(user["id"])
        log_event("export_word", element=element, system=result.get("system", ""), user_id=_log_uid(user), client_ip=_client_ip(request))

        filename = f"Thuyet_minh_van_khuon_{element}.docx"
        headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
        }
        return StreamingResponse(
            docx_buf,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers=headers,
        )
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi xuất file Word: {exc}"}, status_code=500)


async def api_export_ifc(request: Request):
    """Export universal IFC2X3 model compatible with Revit 2019 → 2026+."""
    element = request.path_params["element"]
    try:
        body = await request.json()
        if "inputs" in body and isinstance(body["inputs"], dict):
            calc_inputs = body["inputs"]
            project_info = body.get("project_info") or {}
        else:
            calc_inputs = body
            project_info = body.get("project_info") or {}

        result = calculate(element, calc_inputs)
        if not result["overall_pass"]:
            return JSONResponse(
                {
                    "detail": (
                        "Chưa thỏa mãn tất cả điều kiện kiểm tra. "
                        "Vui lòng điều chỉnh thông số cho đến khi đạt 100% để xuất mô hình Revit (.ifc)."
                    ),
                    "failed_names": result["failed_names"],
                },
                status_code=400,
            )

        user = get_current_user(request)
        if not user:
            return JSONResponse(
                {
                    "detail": "Vui lòng đăng nhập để xuất mô hình 3D Revit (.ifc).",
                    "code": "AUTH_REQUIRED",
                },
                status_code=401,
            )
        if not user["is_pro"]:
            return JSONResponse(
                {
                    "detail": "Xuất mô hình 3D Revit (.ifc) là tính năng thuộc gói Pro.",
                    "code": "PRO_REQUIRED",
                },
                status_code=402,
            )

        ifc_buf = build_ifc_model(result, calc_inputs, project_info)
        log_event("export_ifc", element=element, system=result.get("system", ""), user_id=_log_uid(user), client_ip=_client_ip(request))
        sys_slug = result.get("system", "plywood")
        filename = f"Van_khuon_{sys_slug}_{element}_IFC2X3.ifc"
        return StreamingResponse(
            ifc_buf,
            media_type="application/x-step",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi xuất file Revit IFC: {exc}"}, status_code=500)


async def api_parse_pdf(request: Request):
    """Accept structural PDF upload, render preview PNG, and extract structural element dimensions."""
    user = get_current_user(request)
    if not user:
        return JSONResponse(
            {
                "detail": "Vui lòng đăng nhập để sử dụng tính năng nhập bản vẽ PDF tự động.",
                "code": "AUTH_REQUIRED",
            },
            status_code=401,
        )
    if not user["is_pro"]:
        return JSONResponse(
            {
                "detail": "Nhập bản vẽ PDF tự động là tính năng thuộc gói Pro.",
                "code": "PRO_REQUIRED",
            },
            status_code=402,
        )
    try:
        form = await request.form()
        upload = form.get("file")
        if upload is None:
            return JSONResponse({"detail": "Chưa chọn file PDF."}, status_code=400)
        filename = getattr(upload, "filename", "ban_ve.pdf") or "ban_ve.pdf"
        if not filename.lower().endswith(".pdf"):
            return JSONResponse({"detail": "Vui lòng chọn file có định dạng .pdf."}, status_code=400)

        pdf_bytes = await upload.read()
        if len(pdf_bytes) > 25 * 1024 * 1024:
            return JSONResponse({"detail": "File PDF quá lớn (tối đa 25 MB)."}, status_code=400)
        if len(pdf_bytes) < 50:
            return JSONResponse({"detail": "File PDF rỗng hoặc không hợp lệ."}, status_code=400)

        parsed = parse_structural_pdf(pdf_bytes, filename)
        log_event("parse_pdf", user_id=_log_uid(user), client_ip=_client_ip(request))
        return JSONResponse(parsed)
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"detail": f"Lỗi đọc file PDF: {exc}"}, status_code=500)


routes = [
    Route("/", index),
    Route("/admin", admin_page),
    Route("/admin/auto", api_admin_auto, methods=["GET"]),
    Route("/health", api_health, methods=["GET"]),
    Route("/api/admin/login", api_admin_login, methods=["POST"]),
    Route("/api/admin/logout", api_admin_logout, methods=["POST"]),
    Route("/api/admin/stats", api_admin_stats, methods=["GET"]),
    Route("/api/admin/approve-order", api_admin_approve_order, methods=["POST"]),
    Route("/api/admin/set-pro", api_admin_set_pro, methods=["POST"]),
    Route("/api/presets", api_presets, methods=["GET"]),
    Route("/api/auth/me", api_auth_me, methods=["GET"]),
    Route("/api/auth/register", api_auth_register, methods=["POST"]),
    Route("/api/auth/login", api_auth_login, methods=["POST"]),
    Route("/api/auth/logout", api_auth_logout, methods=["POST"]),
    Route("/api/billing/create-order", api_billing_create_order, methods=["POST"]),
    Route("/api/billing/orders", api_billing_orders, methods=["GET"]),
    Route("/api/billing/demo-confirm", api_billing_demo_confirm, methods=["POST"]),
    Route("/api/billing/webhook", api_billing_webhook, methods=["POST"]),
    Route("/api/calculate/{element}", api_calculate, methods=["POST"]),
    Route("/api/optimize/{element}", api_optimize, methods=["POST"]),
    Route("/api/export-word/{element}", api_export_word, methods=["POST"]),
    Route("/api/export-ifc/{element}", api_export_ifc, methods=["POST"]),
    Route("/api/parse-pdf", api_parse_pdf, methods=["POST"]),
    Mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static"),
]

app = Starlette(debug=False, routes=routes)


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
    print(f"Đang khởi chạy Web Kiểm Tra Ván Khuôn tại http://{host}:{port} ...")
    uvicorn.run(app, host=host, port=port)
