"""The invitation-only HTTPS entrance shares the local table, not the local API."""

import secrets
import time
from collections import OrderedDict, deque
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response, WebSocket
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from astrbot_plugin_qqpoker.entrance import COOKIE, allowed_link

PORT = 8768


def invitation(directory, *, include_pending=False):
    try:
        if not include_pending and (directory / "invite.pending").exists():
            return None
        file = directory / "invite.txt"
        if time.time() - file.stat().st_mtime > 90:
            return None
        link = file.read_text("ascii").strip()
    except (OSError, UnicodeError):
        return None
    return link if allowed_link(directory, link) else None


def friend_app(directory, dist, play, avatar, status):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    attempts = OrderedDict()

    def invite_code(request):
        link = invitation(directory, include_pending=True)
        if not link:
            return None
        url = urlsplit(link)
        if request.headers.get("host", "").lower() != url.netloc:
            return None
        return url.path.split("/")[-1]

    def invited(request, code):
        return bool(code and secrets.compare_digest(request.cookies.get(COOKIE, "").encode(),
                                                     code.encode()))

    @app.middleware("http")
    async def gate(request: Request, call_next):
        code = invite_code(request)
        if not code or request.method not in ("GET", "HEAD"):
            return Response(status_code=404)
        if request.url.path == "/play/" + code:
            response = FileResponse(dist / "index.html")
            response.set_cookie(COOKIE, code, secure=True, httponly=True, samesite="lax")
        elif invited(request, code):
            response = await call_next(request)
        else:
            return Response(status_code=404)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' wss://"
            + request.headers["host"] + "; frame-ancestors 'none'; base-uri 'none'")
        if request.url.path.startswith(("/play/", "/api/")):
            response.headers["Cache-Control"] = "private, no-store"
        elif request.url.path.startswith("/assets/") and response.status_code == 200:
            response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        return response

    @app.get("/api/status")
    async def health():
        result = await status()
        return dict(group=result["group"], astrbot=result["astrbot"])

    app.add_api_route("/api/avatar/{handle}", avatar, methods=["GET"])

    @app.websocket("/ws")
    async def socket(ws: WebSocket):
        if (not invited(ws, invite_code(ws)) or
                ws.headers.get("origin") != "https://" + ws.headers["host"]):
            await ws.close(1008)
            return
        if ws.headers["host"].endswith(".trycloudflare.com"):
            ip = ws.headers.get("cf-connecting-ip", ws.client.host)
        else:
            ip = ws.headers.get("x-forwarded-for", ws.client.host).split(",")[-1].strip()
        now = time.monotonic()
        times = attempts.setdefault(ip, deque())
        attempts.move_to_end(ip)
        if len(attempts) > 512:
            attempts.popitem(last=False)
        while times and times[0] < now - 60:
            times.popleft()
        if len(times) >= 15:
            await ws.accept()
            await ws.send_json(dict(type="loginError", message="入桌尝试过多，请稍后重试"))
            await ws.close(4003)
            return
        times.append(now)
        await play(ws, public=True)

    app.mount("/", StaticFiles(directory=dist, html=True, check_dir=False))
    return app
