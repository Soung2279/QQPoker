import asyncio
import logging
import os
import secrets
import socket
import sqlite3
import sys
import time
import webbrowser
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import urlsplit

import aiohttp
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from admin import admin_app
from astrbot_plugin_qqpoker.messages import QQ
from astrbot_plugin_qqpoker.records import stats
from friends import PORT as FRIEND_PORT, friend_app, invitation
from hand import HEX_POOL
from qq_bridge import GROUP, LOCAL, NETWORK_ERRORS, GroupUnavailable, QQBridge
from store import Store
from table import RejoinRequired, Table

ROOT = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)


class Client:
    def __init__(self, socket):
        self.socket = socket
        self.queue = asyncio.Queue(maxsize=24)

    def send(self, msg):
        if self.queue.full():
            # A lagging connection only needs the latest snapshot.
            self.queue.get_nowait()
        self.queue.put_nowait(msg)

    async def writer(self):
        try:
            while True:
                await asyncio.wait_for(self.socket.send_json(await self.queue.get()), 5)
        except (TimeoutError, WebSocketDisconnect, RuntimeError, OSError):
            with suppress(RuntimeError, OSError):
                await self.socket.close()


def make_app(database, *, bridge_url=LOCAL, key_file=None, announce=False):
    clients = {}

    def group_event(event):
        for uid, client in clients.items():
            if app.state.table.online[uid].qq:
                client.send(event)

    def broadcast(table):
        app.state.bridge.active(bool(clients) and table.hand is not None)
        for uid, client in clients.items():
            client.send(table.view(table.online[uid]))

    async def kick(player):
        table = app.state.table
        table.kick(player)
        client = clients.pop(player.id, None)
        broadcast(table)
        if client:
            with suppress(RuntimeError, WebSocketDisconnect, OSError):
                await client.socket.close(code=4004 if player.id in table.forced else 4002)

    async def timer(table):
        while True:
            await asyncio.sleep(.12)
            if app.state.restarting:
                return
            if table.tick():
                broadcast(table)

    async def sync_profiles(table, bridge):
        while True:
            try:
                names = await bridge.roster()
                table.store.sync_roster(names)
            except NETWORK_ERRORS + (sqlite3.Error,) as error:
                if isinstance(error, sqlite3.Error):
                    logger.warning("群员档案写入失败：%s", type(error).__name__)
                await asyncio.sleep(15)
                continue
            app.state.roster_size = len(names)
            app.state.roster_synced_at = int(time.time())
            changed = False
            for p in [*table.online.values(), *table.people()]:
                if p.qq in names and p.name != names[p.qq]:
                    p.name = names[p.qq]
                    changed = True
            if changed:
                broadcast(table)
            await asyncio.sleep(300)

    @asynccontextmanager
    async def lifespan(app):
        app.state.instance = secrets.token_hex(16)
        app.state.restarting = False
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
            app.state.bridge = bridge = QQBridge(
                session, key_file or database.parent / "bridge.key", group_event, bridge_url)
            app.state.table = table = Table(Store(database, bridge.photos),
                                            bridge.announce if announce else None,
                                            loop=asyncio.get_running_loop() if database != Path(":memory:") else None)
            app.state.roster_size = app.state.roster_synced_at = 0
            tasks = [asyncio.create_task(timer(table)), asyncio.create_task(sync_profiles(table, bridge))]
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                if table.settlement_job is not None:
                    await asyncio.gather(table.settlement_job, return_exceptions=True)
                await bridge.close()
                table.store.db.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.restart = None
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.get("/api/status")
    async def status():
        bridge = app.state.bridge
        return {"game": "QQPoker", "running": True, "group": GROUP,
                "astrbot": await bridge.status(), "listening": bridge.listening,
                "rosterSize": app.state.roster_size, "rosterSyncedAt": app.state.roster_synced_at,
                "playing": app.state.table.hand is not None, "online": len(clients)}

    @app.get("/api/invite")
    async def invite():
        return {"url": invitation(database.parent)}

    @app.post("/api/qq/stats")
    async def qq_stats(request: Request):
        try:
            expected = app.state.bridge.headers()["Authorization"]
        except (OSError, ValueError):
            raise HTTPException(503) from None
        if ("origin" in request.headers or not secrets.compare_digest(
                request.headers.get("authorization", "").encode(), expected.encode())):
            raise HTTPException(403)
        try:
            qq = await request.json()
        except ValueError:
            raise HTTPException(400) from None
        if not isinstance(qq, str) or not QQ.fullmatch(qq):
            raise HTTPException(400)
        return await asyncio.to_thread(stats, database, qq)

    @app.get("/api/avatar/{handle}")
    async def avatar(handle: str):
        image = await app.state.bridge.photos.get(handle)
        if not image:
            return Response(status_code=404)
        return Response(image[0], media_type=image[1],
                        headers={"Cache-Control": "private, max-age=900",
                                 "X-Content-Type-Options": "nosniff"})

    async def member_name(qq):
        try:
            return await app.state.bridge.member(qq)
        except GroupUnavailable:
            # A successful lookup that excludes this number still rejects login.
            return None

    async def identify(hello, store, public):
        if "qq" in hello:
            qq = hello["qq"]
            name = await member_name(qq)
            table = app.state.table
            if any(p.qq == qq and p.id in table.forced for p in table.people()):
                raise ValueError("本手正在托管，请等结算后重新入桌")
            player, token = store.login_qq(qq, name)
        else:
            token = hello.get("token")
            if not token:
                if public:
                    raise ValueError("请使用群内的 QQ 号加入牌桌")
                return store.login(None)
            player = store.find(token)
            if not player or (public and not player.qq):
                raise ValueError("档案已在其他设备登录，请重新入桌")
            if not player.qq:
                return player, token
            name = await member_name(player.qq)
            # A different device may have taken over during the OneBot request.
            player = store.find(token)
            if not player:
                raise ValueError("档案已在其他设备登录，请重新入桌")
        if name is not None:
            store.sync_member(player, name)
        return player, token

    @app.websocket("/ws")
    async def local_socket(ws: WebSocket):
        origin = ws.headers.get("origin")
        if origin and urlsplit(origin).hostname not in ("localhost", "127.0.0.1"):
            await ws.close(1008)
            return
        await play(ws, public=False)

    async def play(ws: WebSocket, public):
        await ws.accept()
        try:
            hello = await asyncio.wait_for(ws.receive_json(), 8)
            if not isinstance(hello, dict) or hello.get("type") != "hello":
                await ws.close(1008)
                return
        except (ValueError, TimeoutError):
            with suppress(RuntimeError, OSError):
                await ws.close(1008)
            return
        except WebSocketDisconnect:
            return
        table = app.state.table
        try:
            player, token = await identify(hello, table.store, public)
            player = table.connect(player, manual="qq" in hello or hello.get("manual") is True)
        except RejoinRequired:
            broadcast(table)
            with suppress(RuntimeError, WebSocketDisconnect, OSError):
                if "qq" in hello:
                    await ws.send_json(dict(type="loginError", message="离线已超过 10 分钟，请重新入桌"))
                await ws.close(4004 if player.id in table.forced else 4002)
            return
        except ValueError as exc:
            with suppress(RuntimeError, WebSocketDisconnect, OSError):
                await ws.send_json(dict(type="loginError", message=str(exc)))
                await ws.close(4003)
            return
        old = clients.get(player.id)
        client = clients[player.id] = Client(ws)
        # Send the public rules once per connection, not with every turn.
        catalog = [dict(id=key, title=rule.title, description=rule.description)
                   for key, rule in HEX_POOL.items()]
        client.send(dict(type="welcome", token=token, member=bool(player.qq), qq=player.qq,
                         hexCatalog=catalog))
        sender = asyncio.create_task(client.writer())
        broadcast(table)
        bridge = app.state.bridge
        if player.qq and table.hand:
            client.send(dict(type="chatStatus", live=bridge.listening))
            if bridge.recent:
                client.send(dict(type="chat", items=list(bridge.recent)))
        try:
            if old:
                with suppress(RuntimeError, OSError):
                    await old.socket.close(code=4001)
            while True:
                msg = await ws.receive_json()
                if app.state.restarting or clients.get(player.id) is not client:
                    break
                if not isinstance(msg, dict):
                    continue
                kind = msg.get("type")
                try:
                    if kind in ("history", "ranking"):
                        table.check_access(player, kind)
                        if kind == "ranking":
                            client.send(dict(type=kind, items=table.store.ranking(), tips=table.store.tip_ranking()))
                        else:
                            client.send(dict(type=kind, items=table.store.history(player.id)))
                    elif kind == "sync":
                        client.send(table.view(player))
                    elif kind == "reaction":
                        event = table.react(player, msg)
                        for peer in clients.values():
                            peer.send(event)
                        if event["item"] == "tip" or event.get("reward"):
                            broadcast(table)
                    else:
                        table.command(player, msg)
                        broadcast(table)
                except ValueError as error:
                    client.send(dict(type="error", message=str(error)))
                    client.send(table.view(player))
        except (WebSocketDisconnect, RuntimeError, ValueError, OSError):
            pass
        finally:
            sender.cancel()
            with suppress(asyncio.CancelledError):
                await sender
            if clients.get(player.id) is client:
                clients.pop(player.id)
                table.disconnect(player)
                broadcast(table)

    dist = ROOT / "web/dist"
    app.state.friends = friend_app(database.parent, dist, play, avatar, status)
    app.mount("/admin", admin_app(app, kick))
    app.mount("/", StaticFiles(directory=dist, html=True, check_dir=False))
    return app


DEFAULT_DATABASE = ROOT / "data/poker.sqlite3"
DATABASE = Path(os.environ.get("QQPOKER_DB", DEFAULT_DATABASE))
app = make_app(DATABASE, announce=DATABASE == DEFAULT_DATABASE and os.environ.get("QQPOKER_PORT", "8765") == "8765")


async def run_local():
    import json
    import uvicorn

    port = int(os.environ.get("QQPOKER_PORT", 8765))
    url = f"http://127.0.0.1:{port}/"
    open_url = None
    if "--admin" in sys.argv:
        open_url = url + "admin/"
    elif "--open" in sys.argv:
        open_url = url
    signal = DATABASE.parent / f"stop-{port}.request"
    running = False
    try:
        with urlopen(url + "api/status", timeout=2) as res:
            running = json.load(res).get("game") == "QQPoker"
    except (OSError, ValueError, AttributeError):
        pass
    if "--stop" in sys.argv:
        if running:
            signal.touch()
            print("Stopping QQPoker ...")
        return
    if running:
        if open_url:
            webbrowser.open(open_url)
        return
    signal.unlink(missing_ok=True)
    print("QQPoker -", open_url or url, flush=True)

    async def dispatch(scope, receive, send):
        public = (scope["type"] != "lifespan" and port == 8765
                  and scope["server"][1] == FRIEND_PORT)
        target = app.state.friends if public else app
        await target(scope, receive, send)

    config = uvicorn.Config(dispatch, host="127.0.0.1", port=port, ws_max_size=4096,
                            ws_ping_interval=12, ws_ping_timeout=12, proxy_headers=False,
                            access_log=False)

    def restart():
        app.state.restarting = True
        server.should_exit = True

    async def controls():
        while not server.started:
            await asyncio.sleep(.1)
        if open_url:
            webbrowser.open(open_url)
        while not server.should_exit:
            if signal.exists():
                server.should_exit = True
                signal.unlink(missing_ok=True)
                return
            await asyncio.sleep(.4)

    app.state.restart = restart
    while True:
        server = uvicorn.Server(config)
        sockets = []
        try:
            for bind_port in ([port, FRIEND_PORT] if port == 8765 else [port]):
                listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sockets.append(listener)
                if os.name != "nt":
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", bind_port))
            controller = asyncio.create_task(controls())
            try:
                await server.serve(sockets=sockets)
            finally:
                controller.cancel()
                await asyncio.gather(controller, return_exceptions=True)
        finally:
            for listener in sockets:
                listener.close()
        if not app.state.restarting or signal.exists():
            break
        open_url = None

if __name__ == "__main__":
    asyncio.run(run_local())
