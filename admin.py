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


class KickRequest(BaseModel):
    instance: str
    hand: StrictInt | None
    session: str


class SettlementRequest(BaseModel):
    instance: str
    version: StrictInt


def admin_app(game, kick):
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

    def room_status(table, player):
        if player.id in table.offline:
            return "离线托管" if player.id in table.reserved else "等待重连"
        if player in table.queue:
            return "排队中"
        if player not in table.seats or table.watching(player):
            return "观战中"
        if player.id in table.away:
            return "暂离托管"
        if table.hand and table.hand.actor is player:
            return "思考中"
        return "对局中" if unfinished_hand() else "已入座"

    @admin.get("/players")
    async def players():
        table = game.state.table
        accounts = table.store.accounts()
        members = {p.id: p for p in table.people()}
        members.update(table.online)
        for account in accounts:
            pid = account["id"]
            account["online"] = pid in table.online
            if pid in table.room_sessions:
                account["session"] = table.room_sessions[pid]
                account["status"] = room_status(table, members[pid])
            elif pid in table.forced:
                account["status"] = "托管离桌中"
        return dict(instance=game.state.instance, hand=unfinished_hand(), players=accounts,
                    settling=table.settling, version=table.settlement_version)

    @admin.post("/settle")
    async def settle(request: SettlementRequest):
        table = game.state.table
        if not game.state.restart:
            raise HTTPException(503, "请通过本机启动脚本运行牌桌")
        if (game.state.restarting or request.instance != game.state.instance
                or request.version != table.settlement_version or table.settling):
            raise HTTPException(409, "结算状态已变化，请核对最新账户余额")
        # Keep play suspended from the balance read through stopping the old table.
        try:
            table.store.settle_diamonds()
        except sqlite3.Error:
            raise HTTPException(503, "钻石结算失败，请核对账户后重试") from None
        game.state.restart()
        return {"settled": True}

    @admin.post("/players/{player_id}/kick")
    async def remove(player_id: int, request: KickRequest):
        table = game.state.table
        if (game.state.restarting or request.instance != game.state.instance
                or request.hand != unfinished_hand()
                or table.room_sessions.get(player_id) != request.session):
            raise HTTPException(409, "房间状态已变化，请重新选择玩家")
        player = table.online.get(player_id) or next(p for p in table.people() if p.id == player_id)
        try:
            await kick(player)
        except sqlite3.Error:
            raise HTTPException(503, "数据库写入失败，请刷新核对牌桌状态") from None
        return {"removed": True}

    @admin.post("/players/{player_id}")
    async def update(player_id: int, edit: ChipEdit):
        if not game.state.restart or game.state.restarting:
            raise HTTPException(503, "请通过本机启动脚本运行牌桌")
        if game.state.table.settling:
            raise HTTPException(409, "钻石结算中，请稍后再试")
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
