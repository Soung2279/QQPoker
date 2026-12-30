"""Loopback-only service. A live game connection owns the event subscription."""

import asyncio
import logging
import secrets
import sqlite3
from collections import deque
from contextlib import suppress

from aiohttp import web

from .messages import QQ, plain_text
from .records import announcement, player_name

GROUP = 1006090183
logger = logging.getLogger(__name__)


async def send_group(bot, text):
    # Keep names, including any literal CQ syntax, inside one plain-text segment.
    await asyncio.wait_for(bot.call_action(
        "send_group_msg", group_id=GROUP, message=[{"type": "text", "data": {"text": text}}]), 7)


class GroupBridge:
    def __init__(self, get_client, key, database=None):
        if len(key) < 32:
            raise ValueError("QQPoker bridge.key 未配置")
        self.get_client = get_client
        self.key = key
        self.database = database
        self.announced = deque(maxlen=256)
        self.sending = asyncio.Lock()
        self.socket = None
        self.fetch = None
        self.runner = None

    async def start(self, port=8766):
        @web.middleware
        async def local(request, handler):
            auth = request.headers.get("Authorization", "").encode()
            if (request.remote != "127.0.0.1" or "Origin" in request.headers
                    or not secrets.compare_digest(auth, f"Bearer {self.key}".encode())):
                raise web.HTTPForbidden()
            return await handler(request)

        app = web.Application(middlewares=[local], client_max_size=4096)
        app.router.add_get("/roster", self.full_roster)
        app.router.add_post("/members", self.members)
        app.router.add_post("/announce", self.announce)
        app.router.add_get("/events", self.events)
        app.router.add_get("/status", self.status)
        self.runner = web.AppRunner(app, access_log=None)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", port).start()

    async def close(self):
        if self.fetch:
            self.fetch.cancel()
            with suppress(asyncio.CancelledError):
                await self.fetch
        if self.socket is not None:
            await self.socket.close()
        if self.runner:
            await self.runner.cleanup()

    async def status(self, request):
        return web.json_response(dict(group=GROUP, listening=self.socket is not None,
                                      adapter=self.get_client() is not None,
                                      commands=self.database is not None))

    async def announce(self, request):
        try:
            data = await request.json()
        except ValueError:
            raise web.HTTPBadRequest() from None
        if (not isinstance(data, dict) or set(data) != {"hand"}
                or type(data["hand"]) is not int or not 0 < data["hand"] < 2**63):
            raise web.HTTPBadRequest()
        hand = data["hand"]
        async with self.sending:
            if hand in self.announced:
                return web.json_response({"sent": True})
            bot = self.get_client()
            if not bot or self.database is None:
                raise web.HTTPServiceUnavailable()
            try:
                text = await asyncio.to_thread(announcement, self.database, hand)
            except sqlite3.Error:
                raise web.HTTPServiceUnavailable() from None
            if not text:
                raise web.HTTPNotFound()
            try:
                await send_group(bot, text)
            except Exception as exc:
                logger.warning("QQPoker 第 %d 手播报未确认：%s", hand, type(exc).__name__)
                # A timeout can mean QQ already accepted the message.
                raise web.HTTPBadGateway() from None
            self.announced.append(hand)
            return web.json_response({"sent": True})

    async def roster(self, bot):
        try:
            rows = await asyncio.wait_for(bot.call_action(
                "get_group_member_list", group_id=GROUP, no_cache=True), 6)
            if not isinstance(rows, list) or not rows:
                return None
            return {str(row["user_id"]): str(row.get("card") or "").strip()
                    or str(row.get("nickname") or "").strip() or "群成员"
                    for row in rows if isinstance(row, dict) and QQ.fullmatch(str(row.get("user_id")))
                    and str(row.get("group_id", GROUP)) == str(GROUP)}
        except Exception:
            # Do not write OneBot payloads (including QQ numbers) to the log.
            return None
        finally:
            self.fetch = None

    async def fetch_members(self):
        bot = self.get_client()
        if not bot:
            raise web.HTTPServiceUnavailable()
        # Coalesce simultaneous requests, never reuse an old roster for a new entry.
        if self.fetch is None:
            self.fetch = asyncio.create_task(self.roster(bot))
        names = await asyncio.shield(self.fetch)
        if not names:
            raise web.HTTPServiceUnavailable()
        return names

    async def full_roster(self, request):
        return web.json_response(dict(group=GROUP, members=await self.fetch_members()))

    async def members(self, request):
        ids = await request.json()
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 64
                or not all(isinstance(q, str) and QQ.fullmatch(q) for q in ids)):
            raise web.HTTPBadRequest()
        names = await self.fetch_members()
        return web.json_response({q: names[q] for q in ids if q in names})

    async def events(self, request):
        bot = self.get_client()
        if not bot:
            raise web.HTTPServiceUnavailable()
        if self.socket is not None:
            raise web.HTTPConflict()
        ws = web.WebSocketResponse(max_msg_size=128)
        seen = deque(maxlen=512)

        async def message(event):
            if (self.socket is not ws or ws.closed or str(event.get("group_id")) != str(GROUP)
                    or event.get("message_type") != "group"):
                return
            sender = str(event.get("user_id", ""))
            mid = event.get("message_id")
            if mid is not None:
                if mid in seen:
                    return
                seen.append(mid)
            text = plain_text(event.get("message", event.get("raw_message")))
            profile = event.get("sender")
            profile = profile if isinstance(profile, dict) else {}
            name = str(profile.get("card") or "").strip() or str(profile.get("nickname") or "")
            with suppress(ConnectionError, RuntimeError):
                await ws.send_json(dict(group=GROUP, text=text, name=player_name(name)[:8],
                                        time=event.get("time"),
                                        qq=sender if QQ.fullmatch(sender) else None))

        self.socket = ws
        try:
            await ws.prepare(request)
            bot.subscribe("message.group", message)
            await ws.send_json(dict(group=GROUP, listening=True))
            # Close promptly even if the game server freezes without closing TCP.
            while self.get_client() is bot:
                if (await ws.receive(timeout=9)).data != "live":
                    break
        except (TimeoutError, ConnectionError):
            pass
        finally:
            bot.unsubscribe("message.group", message)
            self.socket = None
            if ws.prepared:
                await ws.close()
        return ws
