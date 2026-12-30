"""Local-only account management, mounted outside the shared game assets."""

import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictInt


class ChipEdit(BaseModel):
    instance: str
    hand: StrictInt | None
    expected: StrictInt = Field(ge=-(2**63 - 1), le=2**63 - 1)
    amount: StrictInt = Field(ge=0, le=2**53 - 1)


def admin_app(game):
    admin = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @admin.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.headers.get("host")
        port = request.scope["server"][1]
        if (not request.client or request.client.host != "127.0.0.1"
                or host not in (f"127.0.0.1:{port}", f"localhost:{port}")
                or any(key == "forwarded" or key.startswith("x-forwarded-") for key in request.headers)):
            return Response(status_code=404)
        if (request.headers.get("sec-fetch-site") not in (None, "none", "same-origin")
                and request.headers.get("sec-fetch-mode") != "navigate"):
            return Response(status_code=403)
        if request.method == "POST" and (
                request.headers.get("origin") != f"http://{host}"
                or request.headers.get("content-type", "").split(";")[0] != "application/json"):
            return Response(status_code=403)
        if game.state.restarting:
            return Response(status_code=503)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def unfinished_hand():
        hand = game.state.table.hand
        return hand.number if hand and not hand.summary else None

    @admin.get("/players")
    async def players():
        table = game.state.table
        accounts = table.store.accounts()
        for account in accounts:
            account["online"] = account["id"] in table.online
        return dict(instance=game.state.instance, hand=unfinished_hand(), players=accounts)

    @admin.post("/players/{player_id}")
    async def update(player_id: int, edit: ChipEdit):
        if not game.state.restart or game.state.restarting:
            raise HTTPException(503, "请通过本机启动脚本运行牌桌")
        if edit.instance != game.state.instance or edit.hand != unfinished_hand():
            raise HTTPException(409, "牌桌状态已变化，请重新确认")
        if not 0 < player_id < 2**63 or edit.amount == edit.expected:
            raise HTTPException(400, "请选择账户并输入新的筹码数量")
        try:
            changed = game.state.table.store.set_chips(player_id, edit.expected, edit.amount)
        except sqlite3.Error:
            raise HTTPException(503, "数据库写入失败，请稍后重试") from None
        if not changed:
            raise HTTPException(409, "账户余额已变化，请核对最新筹码")
        # No await between the conditional commit and stopping the old table.
        game.state.restart()
        return {"saved": True}

    admin.mount("/", StaticFiles(directory=Path(__file__).with_name("admin"), html=True))
    return admin
