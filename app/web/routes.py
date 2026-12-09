"""Rute /dashboard. Semua halaman berisi data memerlukan cookie sesi; hanya-baca terhadap data pengguna.

Tanpa python-multipart: form dibaca manual (urlencoded). POST diperiksa Origin-nya (anti-CSRF, di
samping cookie SameSite=Lax). Format token/cookie diperiksa sebelum menyentuh database.
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from html import escape
from urllib.parse import parse_qsl, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.agent import job_sources
from app.db import SessionFactory, get_session_factory
from app.errors import log_error, resolve_factory
from app.finance.export import ExportRequest, build_export
from app.web import auth, layout, search_data
from app.web.modules import account, finance, home, jobs, search, tasks

COOKIE = "dash_sid"
THEME_COOKIE = "dash_theme"  # preferensi tampilan saja, bukan rahasia
FAIL_DELAY_SECONDS = 1.0
MAX_FORM_BYTES = 4096
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    ),
}

FactoryProvider = Callable[[], SessionFactory]


def require_enabled(settings: Settings = Depends(get_settings)) -> None:
    if not settings.dashboard_enabled:
        raise HTTPException(status_code=404)


router = APIRouter(prefix="/dashboard", dependencies=[Depends(require_enabled)])


async def form_data(request: Request) -> dict[str, str]:
    body = await request.body()
    if len(body) > MAX_FORM_BYTES:
        raise HTTPException(status_code=413)
    return dict(parse_qsl(body.decode("utf-8", "replace")))


def same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is not None and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(status_code=403)


def _html(content: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(content, status_code=status, headers=SECURITY_HEADERS)


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303, headers=SECURITY_HEADERS)


def _theme(request: Request) -> str:
    value = request.cookies.get(THEME_COOKIE, "")
    return value if value in ("light", "dark") else "auto"


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE, token, max_age=int(auth.SESSION_TTL.total_seconds()), path="/dashboard",
        secure=True, httponly=True, samesite="lax",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/dashboard", secure=True, httponly=True, samesite="lax")


def login_page(settings: Settings, message: str = "", status: int = 401, theme: str = "auto") -> HTMLResponse:
    body = f'<div class="notice" style="margin:0 0 14px">{escape(message)}</div>' if message else ""
    body += layout.card(
        "Masuk lewat bot", '<p>Buka chat bot di Telegram, ketik <b>dashboard</b>, lalu buka tautan yang dikirim.</p>',
        "logo")
    if settings.dashboard_password_hash.get_secret_value():
        body += layout.card(
            "Masuk dengan sandi",
            '<form method="post" action="/dashboard/login">'
            '<input type="password" name="sandi" autocomplete="current-password" required maxlength="200" '
            'aria-label="Sandi" placeholder="Sandi dashboard"><button class="block">Masuk</button></form>', "lock")
    return _html(layout.auth_page("Masuk", body, theme), status)


def _error_page(settings: Settings, factory_provider: FactoryProvider, where: str, exc: Exception) -> HTMLResponse:
    log_error(resolve_factory(factory_provider), settings, f"web:{where}", exc)
    return _html(layout.document("Error", "<main><h1>Waduh, ada error</h1><p>Sudah dicatat. Coba muat ulang.</p></main>"),
                 500)


def authed(
    request: Request, settings: Settings, factory_provider: FactoryProvider, where: str,
    handle: Callable[[Session, datetime, str], Response],
) -> Response:
    """Jalankan `handle(session, now, hash_sesi)` bila cookie sah; selain itu halaman masuk (401)."""
    token = request.cookies.get(COOKIE)
    theme = _theme(request)
    if not auth.valid_token_format(token):
        return login_page(settings, theme=theme)
    try:
        now = datetime.now(UTC)
        with factory_provider()() as s:
            found = auth.check_session(s, token, now)
            if found is None:
                response: Response = login_page(settings, "Sesi sudah berakhir atau dicabut.", theme=theme)
                _clear_cookie(response)
                return response
            row, refreshed = found
            if refreshed:
                s.commit()
            response = handle(s, now, row.id_hash)
        if refreshed and "set-cookie" not in response.headers:
            _set_cookie(response, token)
        return response
    except HTTPException:
        raise
    except Exception as exc:
        return _error_page(settings, factory_provider, where, exc)


# --- halaman ------------------------------------------------------------------------


@router.get("")
def home_page(request: Request, settings: Settings = Depends(get_settings),
              provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        return _html(layout.page("Beranda", "home", home.render(home.load(s, now)), now, _theme(request)))

    return authed(request, settings, provider, "home", handle)


@router.get("/keuangan")
def finance_page(request: Request, c: str | None = None, settings: Settings = Depends(get_settings),
                 provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        cycle_id = int(c) if c and c.isdigit() and len(c) <= 9 else None
        return _html(layout.page("Keuangan", "finance", finance.render(finance.load(s, now, cycle_id)), now, _theme(request)))

    return authed(request, settings, provider, "finance", handle)


@router.get("/tugas")
def tasks_page(request: Request, settings: Settings = Depends(get_settings),
               provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        return _html(layout.page("To-Do", "tasks", tasks.render(tasks.load(s, now)), now, _theme(request)))

    return authed(request, settings, provider, "tasks", handle)


@router.get("/lowongan")
def jobs_page(request: Request, hari: str = "30", settings: Settings = Depends(get_settings),
              provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        days = int(hari) if hari in ("0", "7", "30") else 30
        view = jobs.load(s, now, days, job_sources(settings))
        return _html(layout.page("Lowongan", "jobs", jobs.render(view), now, _theme(request)))

    return authed(request, settings, provider, "jobs", handle)


@router.get("/keuangan/cari")
def finance_search(request: Request, settings: Settings = Depends(get_settings),
                   provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        body = search.transactions(s, now, search_data.TxFilter.parse(request.query_params))
        return _html(layout.page("Cari transaksi", "finance", body, now, _theme(request)))

    return authed(request, settings, provider, "finance_search", handle)


@router.get("/tugas/cari")
def tasks_search(request: Request, settings: Settings = Depends(get_settings),
                 provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        body = search.tasks(s, now, search_data.TaskFilter.parse(request.query_params))
        return _html(layout.page("Cari tugas", "tasks", body, now, _theme(request)))

    return authed(request, settings, provider, "tasks_search", handle)


@router.get("/lowongan/cari")
def jobs_search(request: Request, settings: Settings = Depends(get_settings),
                provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        body = search.jobs(s, search_data.JobFilter.parse(request.query_params))
        return _html(layout.page("Cari lowongan", "jobs", body, now, _theme(request)))

    return authed(request, settings, provider, "jobs_search", handle)


@router.get("/akun")
def account_page(request: Request, settings: Settings = Depends(get_settings),
                 provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, current: str) -> Response:
        theme = _theme(request)
        body = account.render(account.load(s, now, current), theme)
        return _html(layout.page("Akun", "account", body, now, theme))

    return authed(request, settings, provider, "account", handle)


@router.get("/export.csv")
def export_csv(request: Request, modul: str = "finance", cakupan: str = "cycle", dihapus: str = "",
               settings: Settings = Depends(get_settings),
               provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        if modul not in ("finance", "tasks", "jobs") or cakupan not in ("cycle", "last_cycle", "all"):
            raise HTTPException(status_code=404)
        result = build_export(s, ExportRequest(modul, cakupan, dihapus == "1"), now)
        if isinstance(result, str):
            body = f'<h1>Ekspor</h1><p>{escape(result)}</p><a href="/dashboard/akun">Kembali</a>'
            return _html(layout.page("Ekspor", "account", body, now, _theme(request)))
        return Response(result.data, media_type="text/csv; charset=utf-8", headers={
            **SECURITY_HEADERS, "Content-Disposition": f'attachment; filename="{result.filename}"'})

    return authed(request, settings, provider, "export", handle)


# --- perangkat & keluar -------------------------------------------------------------


@router.post("/akun/cabut", dependencies=[Depends(same_origin)])
def revoke_device(request: Request, form: dict[str, str] = Depends(form_data),
                  settings: Settings = Depends(get_settings),
                  provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        auth.revoke_session(s, form.get("id", ""), now)
        s.commit()
        return _redirect("/dashboard/akun")

    return authed(request, settings, provider, "revoke", handle)


@router.post("/akun/keluar-semua", dependencies=[Depends(same_origin)])
def revoke_everything(request: Request, settings: Settings = Depends(get_settings),
                      provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, _: str) -> Response:
        auth.revoke_all(s, now)
        s.commit()
        response = _redirect("/dashboard/login")
        _clear_cookie(response)
        return response

    return authed(request, settings, provider, "revoke_all", handle)


@router.post("/logout", dependencies=[Depends(same_origin)])
def logout(request: Request, settings: Settings = Depends(get_settings),
           provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    def handle(s: Session, now: datetime, current: str) -> Response:
        auth.revoke_session(s, current, now)
        s.commit()
        response = _redirect("/dashboard/login")
        _clear_cookie(response)
        return response

    return authed(request, settings, provider, "logout", handle)


# --- tampilan -----------------------------------------------------------------------


def _back_to(request: Request) -> str:
    """Halaman asal (dari Referer) bila memang halaman dashboard di situs ini; selain itu Beranda."""
    parts = urlsplit(request.headers.get("referer", ""))
    path = parts.path
    ours = parts.netloc == request.headers.get("host") and (path == "/dashboard" or path.startswith("/dashboard/"))
    if not ours or path.startswith("/dashboard/tema"):
        return "/dashboard"
    return f"{path}?{parts.query}" if parts.query else path


@router.get("/tema/{mode}")
def set_theme(mode: str, request: Request) -> Response:
    """Simpan pilihan tema di cookie. Tanpa login: hanya preferensi tampilan, tidak membaca data."""
    theme = layout.THEMES.get(mode)
    if theme is None:
        raise HTTPException(status_code=404)
    response = _redirect(_back_to(request))
    if theme == "auto":
        response.delete_cookie(THEME_COOKIE, path="/dashboard", secure=True, httponly=True, samesite="lax")
    else:
        response.set_cookie(THEME_COOKIE, theme, max_age=365 * 24 * 3600, path="/dashboard",
                            secure=True, httponly=True, samesite="lax")
    return response


# --- masuk --------------------------------------------------------------------------


@router.get("/login")
def login_form(request: Request, settings: Settings = Depends(get_settings)) -> Response:
    return login_page(settings, status=200, theme=_theme(request))


@router.post("/login", dependencies=[Depends(same_origin)])
def login_password(request: Request, form: dict[str, str] = Depends(form_data),
                   settings: Settings = Depends(get_settings),
                   provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    stored = settings.dashboard_password_hash.get_secret_value()
    if not stored:
        raise HTTPException(status_code=404)
    password = form.get("sandi", "")
    refusal = "Sandi salah, atau login sandi sedang dikunci sementara (15 menit)."
    if not password or len(password) > auth.MAX_PASSWORD_LEN:
        return login_page(settings, refusal)
    try:
        now = datetime.now(UTC)
        ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        token = None
        with provider()() as s:
            if auth.password_login(s, password, stored, ip, now) == "ok":
                token = auth.create_session(s, now, request.headers.get("user-agent"))
            s.commit()
    except Exception as exc:
        return _error_page(settings, provider, "login", exc)
    if token is None:
        time.sleep(FAIL_DELAY_SECONDS)
        return login_page(settings, refusal)
    response = _redirect("/dashboard")
    _set_cookie(response, token)
    return response


_BAD_LINK = "Tautan sudah dipakai atau kedaluwarsa. Minta yang baru di bot: ketik dashboard."


@router.get("/masuk/{token}")
def link_confirm(token: str, request: Request, settings: Settings = Depends(get_settings)) -> Response:
    """Hanya menampilkan tombol (TIDAK memakai tautan), supaya pratinjau Telegram tidak menghabiskannya."""
    if not auth.valid_token_format(token):
        return login_page(settings, _BAD_LINK, status=404)
    body = layout.card(
        "Konfirmasi masuk",
        f'<form method="post" action="/dashboard/masuk/{token}"><button class="block">Buka dashboard</button></form>'
        '<p class="muted small">Perangkat ini akan diingat 30 hari.</p>', "lock")
    return _html(layout.auth_page("Masuk", body, _theme(request)))


@router.post("/masuk/{token}", dependencies=[Depends(same_origin)])
def link_consume(token: str, request: Request, settings: Settings = Depends(get_settings),
                 provider: FactoryProvider = Depends(get_session_factory)) -> Response:
    if not auth.valid_token_format(token):
        return login_page(settings, _BAD_LINK, status=404)
    try:
        now = datetime.now(UTC)
        session_token = None
        with provider()() as s:
            if auth.consume_link(s, token, now):
                session_token = auth.create_session(s, now, request.headers.get("user-agent"))
            s.commit()
    except Exception as exc:
        return _error_page(settings, provider, "link", exc)
    if session_token is None:
        return login_page(settings, _BAD_LINK)
    response = _redirect("/dashboard")
    _set_cookie(response, session_token)
    return response
