import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pokerkit as pk
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from astrbot_plugin_qqpoker.bridge import GROUP, GroupBridge
from astrbot_plugin_qqpoker.messages import plain_text
from server import make_app
from share import CF, LHR, current_origin
from test_game import read_until, reject_on_socket, start_standard


class OneBot:
    def __init__(self):
        self.member = dict(user_id=12345678, card="群名片", nickname="QQ 昵称", group_id=GROUP)
        self.handlers = set()
        self.calls = []

    async def call_action(self, action, **kwargs):
        self.calls.append((action, kwargs))
        return [self.member, dict(user_id=87654321, nickname="另一群", group_id=123)]

    def subscribe(self, name, handler):
        self.handlers.add((name, handler))

    def unsubscribe(self, name, handler):
        self.handlers.remove((name, handler))

    async def send_event(self, group, mid, payload):
        for name, handler in self.handlers:
            if name == "message.group":
                await handler(dict(group_id=group, message_type="group", user_id=12345678,
                                   time=1782000000, sender=self.member,
                                   message_id=mid, message=payload))


async def eventually(condition):
    async with asyncio.timeout(3):
        while not condition():
            await asyncio.sleep(.02)


class GroupTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(temp) / "poker.sqlite3"
        key = self.path.with_name("bridge.key")
        key.write_text("t" * 48, "ascii")
        self.app = make_app(self.path, bridge_url="http://127.0.0.1:0", announce=True)

        async def dispatch(scope, receive, send):
            host = dict(scope.get("headers", ())).get(b"host", b"")
            target = self.app.state.friends if host.endswith((b".trycloudflare.com", b".lhr.life")) else self.app
            await target(scope, receive, send)

        self.client = self.enterContext(TestClient(dispatch))
        self.bot = OneBot()
        server = GroupBridge(lambda: self.bot, key.read_text("ascii"), self.path)
        self.run_async = self.client.portal.call
        self.run_async(server.start, 0)
        self.addCleanup(self.run_async, server.close)
        self.bridge = self.app.state.bridge
        self.bridge.base = "http://127.0.0.1:" + str(server.runner.addresses[0][1])

    def test_empty_table_syncs_only_target_group_without_chat_or_logins(self):
        async def get_roster(headers):
            async with self.bridge.session.get(self.bridge.base+"/roster", headers=headers) as res:
                return res.status

        self.assertEqual(self.run_async(get_roster, {}), 403)
        self.assertEqual(self.run_async(get_roster, {**self.bridge.headers(), "Origin":"null"}), 403)
        with TestClient(make_app(self.path, bridge_url=self.bridge.base)) as fresh:
            self.run_async(eventually, lambda: fresh.app.state.roster_size == 1)
            status = fresh.get("/api/status").json()
            self.assertEqual((status["online"], status["playing"], status["listening"]), (0, False, False))
            self.assertGreater(status["rosterSyncedAt"], 0)
            headers = self.bridge.headers()
            self.assertEqual(fresh.post("/api/qq/stats", headers=headers, json="12345678").json(),
                             dict(name="群名片", hands=0, score=0, rate=0, average=0, diamonds=0))
            self.assertIsNone(fresh.post("/api/qq/stats", headers=headers, json="87654321").json())
            self.assertFalse(self.bot.handlers)

    def login(self, **params):
        ws = self.enterContext(self.client.websocket_connect("/ws"))
        ws.send_json(dict(type="hello", **params))
        return ws

    def test_members_only_and_profile_refresh(self):
        self.assertTrue(self.client.get("/api/status").json()["astrbot"])
        self.assertEqual(self.login(qq="abc").receive_json()["type"], "loginError")
        self.assertFalse(self.bot.calls)
        self.assertEqual(self.login(qq="87654321").receive_json()["type"], "loginError")
        a = self.login(qq="12345678")
        token = a.receive_json()["token"]
        snapshot = a.receive_json()
        profile = snapshot["me"]
        self.assertNotIn("12345678", json.dumps(snapshot))
        self.assertTrue(profile["member"])
        self.assertEqual(profile["name"], "群名片")
        self.assertTrue(profile["photo"].startswith("/api/avatar/"))
        a.send_json(dict(type="edit", name="伪造", avatar=1))
        self.assertEqual(a.receive_json()["type"], "error")
        self.bot.member["card"] = " "
        b = self.login(token=token)
        b.receive_json()
        fresh = b.receive_json()
        self.assertEqual(fresh["me"]["name"], "QQ 昵称")
        self.assertEqual(fresh["me"]["id"], profile["id"])
        self.assertNotEqual(fresh["me"]["photo"], profile["photo"])
        self.assertEqual(sum(bool(s) for s in fresh["seats"]), 1)
        self.assertEqual(self.bot.calls, [
            ("get_group_member_list", dict(group_id=GROUP, no_cache=True))] * 3)
        old = self.bot
        self.bot = None
        self.assertIn("本地档案", self.login(qq="87654321").receive_json()["message"])
        offline = self.login(qq="12345678")
        offline_token = offline.receive_json()["token"]
        saved = offline.receive_json()["me"]
        self.assertEqual((saved["id"], saved["name"]), (profile["id"], "QQ 昵称"))
        self.assertEqual(self.login(token=token).receive_json()["type"], "loginError")
        base = self.bridge.base
        self.bridge.base = "http://127.0.0.1:0"
        resumed = self.login(token=offline_token)
        self.assertEqual(resumed.receive_json()["token"], offline_token)
        self.assertEqual(resumed.receive_json()["me"]["id"], profile["id"])
        self.bridge.base = base
        self.bot = old
        self.bot.member["user_id"] = 90909090
        for credentials in ({"token": offline_token}, {"qq": "12345678"}):
            denied = self.login(**credentials).receive_json()
            self.assertEqual(denied["type"], "loginError")
            self.assertIn("没有在群", denied["message"])
        self.assertFalse(self.bot.handlers)

    def test_cloudflare_invitation(self):
        self.check_invitation("poker-unittest.trycloudflare.com")

    def test_napcat_failure_during_hand_allows_rejoin_and_settlement(self):
        player = self.login(qq="12345678")
        token = player.receive_json()["token"]
        uid = player.receive_json()["me"]["id"]
        guest = self.login()
        guest.receive_json()
        guest.receive_json()
        self.run_async(setattr, self.app.state.table, "deadline", 1)
        reject_on_socket(player)
        hand = read_until(player, lambda m: m.get("phase") == "play")
        with patch.object(self.bot, "call_action", side_effect=ConnectionError):
            self.assertTrue(self.client.get("/api/status").json()["astrbot"])
            resumed = self.login(token=token)
            self.assertEqual(resumed.receive_json()["token"], token)
            table = resumed.receive_json()
            self.assertEqual(table["me"]["id"], uid)
            self.assertEqual(table["seats"][0]["cards"], hand["seats"][0]["cards"])
            resumed.send_json(dict(type="move", hand=hand["hand"], version=hand["version"], move="fold"))
            result = read_until(resumed, lambda m: m.get("phase") == "result")
            self.assertEqual(result["me"]["score"], -10)
            self.assertEqual(self.login(qq="87654321").receive_json()["type"], "loginError")

    def test_committed_highlight_and_private_stats(self):
        def play_quads():
            table = self.app.state.table
            table.connect(table.store.login_qq("12345678", "赢家\n[CQ:at,qq=all]")[0])
            table.connect(table.store.login(None)[0])

            def stack(deck):
                top = list(pk.Card.parse("2sAs3hAd9cAhAc5s7dTd8sKh"))
                tail = [card for card in deck if card not in top]
                deck.clear()
                deck.extend(top + tail)

            with patch("pokerkit.state.shuffle", stack):
                start_standard(table)
            while table.hand.actor:
                table.act("call")

        self.run_async(play_quads)
        self.run_async(eventually, lambda: not self.bridge.reports)
        self.assertEqual(len(self.bot.calls), 1)
        action, kwargs = self.bot.calls[0]
        self.assertEqual((action, kwargs["group_id"]), ("send_group_msg", GROUP))
        self.assertEqual(kwargs["message"], [dict(type="text", data={
            "text": "♠ 德州战报\n赢家 [CQ:at,qq=all]｜四条，净赢 20 筹码"})])

        async def post(payload, auth=True):
            async with self.bridge.session.post(self.bridge.base + "/announce", json=payload,
                    headers=self.bridge.headers() if auth else {}) as response:
                return response.status

        self.assertEqual(self.run_async(post, {"hand":1}, False), 403)
        self.assertEqual(self.run_async(post, {"hand":1, "text":"fake"}), 400)
        self.assertEqual(self.run_async(post, {"hand":2}), 404)
        self.assertEqual(self.run_async(post, {"hand":1}), 200)
        self.assertEqual(len(self.bot.calls), 1)
        url = "/api/qq/stats"
        self.assertEqual(self.client.post(url, json="12345678").status_code, 403)
        headers = self.bridge.headers()
        self.assertEqual(self.client.post(url, json="12345678",
                         headers={**headers,"origin":"http://evil.invalid"}).status_code, 403)
        self.assertEqual(self.client.post(url, headers=headers, json="12345678").json(),
                         dict(name="赢家 [CQ:at,qq=all]", score=20, hands=1, rate=100, average=20, diamonds=0))
        self.assertIsNone(self.client.post(url, headers=headers, json="54321").json())

    def test_localhost_run_invitation(self):
        self.check_invitation("poker-unittest.app.lhr.life")

    def test_joined_mid_hand_can_only_watch_and_read_chat_until_next_deal(self):
        a, b = self.login(), self.login()
        a.receive_json()
        target = a.receive_json()["me"]["id"]
        b.receive_json()
        b.receive_json()
        t = self.app.state.table
        self.run_async(setattr, t, "deadline", 1)
        reject_on_socket(a)
        first = read_until(a, lambda m: m.get("phase") == "play")
        self.run_async(eventually, lambda: self.bridge.listening)
        self.run_async(self.bot.send_event, GROUP, 1, "欢迎观战")
        self.run_async(eventually, lambda: bool(self.bridge.recent))
        late = self.login(qq="12345678")
        self.assertEqual(late.receive_json()["qq"], "12345678")
        watching = late.receive_json()
        self.assertTrue(watching["watchOnly"])
        self.assertIsNone(watching["legal"])
        self.assertTrue(all(s.get("cards") in (None, ["?","?"]) for s in watching["seats"] if s))
        self.assertEqual(read_until(late, lambda m: m["type"]=="chat")["items"][0]["text"], "欢迎观战")
        for kind in ("move", "reaction", "addBot", "removeBot", "edit", "away", "refill",
                     "history", "ranking", "join", "leave"):
            late.send_json(dict(type=kind, hand=1, version=1, move="fold", target=target, item="egg"))
            self.assertIn("观战", late.receive_json()["message"])
            self.assertTrue(late.receive_json()["watchOnly"])
        a.send_json(dict(type="reaction", target=watching["me"]["id"], item="egg"))
        self.assertIn("在座", read_until(a, lambda m: m["type"]=="error")["message"])
        a.send_json(dict(type="move", hand=first["hand"], version=first["version"], move="fold"))
        result = read_until(late, lambda m: m.get("phase") == "result")
        self.assertEqual(result["me"]["score"], 0)
        self.assertTrue(result["watchOnly"])
        self.run_async(setattr, t, "deadline", 1)
        reject_on_socket(late)
        joined = read_until(late, lambda m: m.get("hand")==2)
        seat = next(s for s in joined["seats"] if s and s["id"]==joined["me"]["id"])
        self.assertTrue(seat["active"])
        self.assertFalse(joined["watchOnly"])
        self.assertEqual(len(seat["cards"]), 2)
        self.assertNotIn("?", seat["cards"])
        late.send_json(dict(type="reaction", target=target, item="egg"))
        reaction = read_until(late, lambda m: m["type"] != "chatStatus")
        self.assertEqual((reaction["type"], reaction["item"]), ("reaction", "egg"))

    def check_invitation(self, host):
        origin = "https://" + host
        url = origin + "/play/" + "A"*32
        link = self.path.with_name("invite.txt")
        link.write_text(url, "ascii")
        pending = link.with_suffix(".pending")
        pending.touch()
        self.assertIsNone(self.client.get("/api/invite").json()["url"])
        pending.unlink()
        self.assertEqual(self.client.get("/api/invite").json(), {"url":url})
        endpoint = f"wss://{host}/ws"
        friend = self.client
        original = friend.base_url
        friend.base_url = origin
        try:
            self.assertEqual(friend.get("/").status_code, 404)
            with self.assertRaises(WebSocketDisconnect):
                with friend.websocket_connect(endpoint, headers={"origin":origin}):
                    self.fail("missing invitation")
            entry = friend.get(url)
            self.assertEqual(entry.status_code, 200)
            self.assertIn("HttpOnly", entry.headers["set-cookie"])
            self.assertEqual(friend.get("/api/invite").status_code, 404)
            for path in ("/admin/", "/admin/admin.js", "/admin/players"):
                self.assertEqual(friend.get(path).status_code, 404)
            self.assertEqual(friend.post("/admin/players/1", json={}).status_code, 404)
            self.assertEqual(friend.post("/admin/players/1/kick", json={}).status_code, 404)
            self.assertEqual(friend.post("/api/qq/stats", json="12345678",
                                         headers=self.bridge.headers()).status_code, 404)
            self.assertEqual(friend.get("/api/status").json(), {"group":GROUP,"astrbot":True})
            with self.assertRaises(WebSocketDisconnect):
                with friend.websocket_connect(endpoint, headers={"origin":"https://another.invalid"}):
                    self.fail("wrong origin")
            guest = self.enterContext(self.client.websocket_connect("ws://testserver/ws"))
            guest.send_json(dict(type="hello"))
            token = guest.receive_json()["token"]
            guest.receive_json()
            for credentials in ({}, {"token":token}, {"qq":"87654321"}):
                with friend.websocket_connect(endpoint, headers={"origin":origin}) as remote:
                    remote.send_json(dict(type="hello", **credentials))
                    self.assertEqual(remote.receive_json()["type"], "loginError")
            with friend.websocket_connect(endpoint, headers={"origin":origin}) as remote:
                remote.send_json(dict(type="hello", qq="12345678"))
                self.assertTrue(remote.receive_json()["member"])
                snapshot = remote.receive_json()
                self.assertEqual(snapshot["phase"], "starting")
                self.assertEqual(snapshot["seats"], guest.receive_json()["seats"])
            os.utime(link, (1, 1))
            self.assertEqual(friend.get(url).status_code, 404)
            with self.assertRaises(WebSocketDisconnect):
                with friend.websocket_connect(endpoint, headers={"origin":origin}):
                    self.fail("expired invitation")
        finally:
            friend.base_url = original

    def test_game_subscription_rejoin_and_settlement(self):
        a = self.login(qq="12345678")
        token = a.receive_json()["token"]
        uid = a.receive_json()["me"]["id"]
        b = self.login()
        b.receive_json()
        self.assertEqual(b.receive_json()["phase"], "starting")
        self.assertFalse(self.bot.handlers)
        reject_on_socket(a)
        first = read_until(a, lambda m: m.get("phase") == "play")
        self.run_async(eventually, lambda: self.bridge.listening)
        self.assertEqual(len(self.bot.handlers), 1)
        self.run_async(self.bot.send_event, GROUP+1, 1, "其他群")
        self.run_async(self.bot.send_event, GROUP, 1, [
            {"type":"text", "data":{"text":"群聊专用文本"}},
            {"type":"image", "data":{"url":"private"}},
            {"type":"video"}, {"type":"json", "data":{"data":"metadata"}}])
        self.run_async(self.bot.send_event, GROUP, 1, "重复消息")
        self.run_async(eventually, lambda: bool(self.bridge.recent))
        message = read_until(a, lambda m: m["type"] == "chat")["items"][0]
        self.assertEqual(set(message), {"id", "photo", "text", "name", "time"})
        self.assertEqual((message["name"], message["time"]), ("群名片", 1782000000))
        self.assertEqual(message["text"], "群聊专用文本[图片][视频][小程序]")
        self.assertNotIn("12345678", message["photo"])
        b.send_json(dict(type="history"))
        while (msg := b.receive_json())["type"] != "history":
            self.assertEqual(msg["type"], "table")
        self.bot.member["card"] = "新名片"
        c = self.login(qq="12345678")
        new_token = c.receive_json()["token"]
        rejoined = c.receive_json()
        self.assertEqual(rejoined["me"]["id"], uid)
        self.assertEqual(rejoined["seats"][0]["name"], "新名片")
        self.assertEqual(rejoined["seats"][0]["cards"], first["seats"][0]["cards"])
        self.assertEqual(read_until(c, lambda m: m["type"] == "chat")["items"], [message])
        self.bot.member["card"] = "群友测试名片一二三四五"
        for i in range(2, 33):
            self.run_async(self.bot.send_event, GROUP, i, str(i))
            read_until(c, lambda m: m["type"] == "chat")
        self.assertEqual([r["text"] for r in self.bridge.recent], list(map(str, range(3, 33))))
        self.assertEqual(self.bridge.recent[-1]["name"], "群友测试名片一二")
        self.assertEqual(self.login(token=token).receive_json()["type"], "loginError")
        b.send_json(dict(type="leave"))
        read_until(c, lambda m: any(s and s["leaving"] for s in m.get("seats", [])))
        c.send_json(dict(type="move", hand=first["hand"], version=first["version"], move="fold"))
        read_until(c, lambda m: m.get("phase") == "result")
        self.run_async(setattr, self.app.state.table, "deadline", 1)
        read_until(c, lambda m: m.get("phase") == "idle")
        self.run_async(eventually, lambda: not self.bot.handlers)
        self.assertFalse(self.bridge.recent)
        self.assertFalse(self.client.get("/api/status").json()["listening"])
        self.assertFalse(any(kind == "send_group_msg" for kind, args in self.bot.calls))
        with TestClient(make_app(self.path, bridge_url=self.bridge.base)) as fresh:
            with fresh.websocket_connect("/ws") as ws:
                ws.send_json(dict(type="hello", token=new_token))
                ws.receive_json()
                profile = ws.receive_json()["me"]
                self.assertEqual((profile["id"], profile["score"], profile["hands"]), (uid, -10, 0))
                self.assertEqual(profile["rate"], 0)
                ws.send_json(dict(type="history"))
                saved = ws.receive_json()["items"]
                self.assertEqual(len(saved), 1)
                self.assertNotIn("群聊专用文本", str(saved))


class TextTest(unittest.TestCase):
    def test_legacy_cq_text(self):
        self.assertEqual(plain_text("&#91;文本&#93;&amp;[CQ:record,file=voice][CQ:json,data=app]"),
                         "[文本]&[语音][小程序]")
        self.assertEqual(plain_text([{"type":"unknown","data":{"url":"private"}}]), "[消息]")


class TunnelTest(unittest.TestCase):
    def test_rotation_ignores_old_bandwidth_notice(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        log = directory / "tunnel.log"
        log.write_text("https://api.trycloudflare.com\nhttps://test-a.trycloudflare.com\n")
        self.assertEqual(current_origin(CF, log), "https://test-a.trycloudflare.com")
        events = [("registered", "first"), ("registered","second"), ("throttled","first")]
        log.write_text("\n".join(json.dumps({"type":"run.localhost.tunnel." + kind,
                      "subject": host + ".app.lhr.life"}) for kind,host in events))
        self.assertEqual(current_origin(LHR, log), "https://second.app.lhr.life")
