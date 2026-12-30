import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from pokerkit import HandHistory

from server import make_app
from store import Store
from table import Table


class TableTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(":memory:"))
        self.addCleanup(self.store.db.close)
        self.table = Table(self.store)

    def add(self):
        p, _ = self.store.login(None)
        return self.table.connect(p)

    def test_refill_only_at_zero_keeps_score_and_survives_relogin(self):
        p, token = self.store.login(None)
        self.assertEqual(p.stack, 1000)
        self.table.connect(p)
        p.stack, p.score = 0, -1000
        self.store.db.execute("UPDATE players SET stack=0,score=-1000 WHERE id=?", (p.id,))
        self.assertEqual(self.table.view(p)["refillAmount"], 2000)
        self.table.command(p, {"type": "refill"})
        with self.assertRaises(ValueError):
            self.table.command(p, {"type": "refill"})
        saved = self.store.find(token)
        self.assertEqual((p.stack, saved.stack, saved.score), (2000, 2000, -1000))
        credits = self.store.db.execute("SELECT amount FROM credits WHERE player=? ORDER BY rowid", (p.id,))
        self.assertEqual([row[0] for row in credits], [1000, 2000])

    def test_hand_cap_across_streets_preserves_reserve_and_history(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        a.stack, b.stack, c.stack = 5200, 3800, 900
        t.start()
        view = t.view(a)
        self.assertEqual(view["handCap"], 3000)
        self.assertEqual(view["legal"]["max"], 3000)
        self.assertEqual({s["id"]: (s["available"], s["handLimit"]) for s in view["seats"] if s},
                         {a.id: (3000, 3000), b.id: (2980, 3000), c.id: (890, 900)})
        t.act("raise", 500)
        t.act("call")
        t.act("call")
        t.act("call")
        self.assertIs(t.hand.actor, b)
        self.assertEqual(t.view(b)["legal"]["max"], 2500)
        with self.assertRaises(ValueError):
            t.act("raise", 2501)
        t.act("raise", 2500)
        seat = next(s for s in t.view(a)["seats"] if s and s["id"] == b.id)
        self.assertEqual((seat["stack"], seat["available"], seat["handLimit"]), (800, 0, 3000))
        t.act("call")
        t.act("call")
        self.assertEqual(sum(p.stack for p in (a, b, c)), 9900)
        self.assertEqual(sum(w["amount"] for w in t.hand.summary["awards"]), 6900)
        for p, start in [(a, 5200), (b, 3800), (c, 900)]:
            row = self.store.db.execute("SELECT invested,ending,delta FROM results WHERE player=?",
                                        (p.id,)).fetchone()
            self.assertEqual(tuple(row), (min(start, 3000), start + p.score, p.score))
            self.assertEqual(p.stack, row["ending"])
        t.finish()
        self.assertEqual(t.hand.state.starting_stacks,
                         tuple(min(p.stack, 3000) for p in t.hand.players))

    def test_hand_limit_resets_after_loss_before_next_blind(self):
        for start, limit in [(4000, 1500), (8000, 3000)]:
            with self.subTest(start=start):
                t = Table(self.store)
                a, b = [t.connect(self.store.login(None)[0]) for _ in range(2)]
                a.stack, b.stack = start, 8000
                t.start()
                t.act("raise", 2500)
                t.act("call")
                seat = t.view(b)["seats"][0]
                self.assertEqual((seat["available"], seat["handLimit"]), (500, 3000))
                t.act("raise", 100)
                t.act("fold")
                seat = t.view(a)["seats"][0]
                self.assertEqual((seat["stack"], seat["available"], seat["handLimit"]),
                                 (start - 2500, limit, limit))
                t.finish()
                seat = t.view(a)["seats"][0]
                self.assertEqual((seat["available"], seat["handLimit"]), (limit - 20, limit))
                t.act("call")
                self.assertEqual(t.view(a)["legal"]["max"], limit)

    def test_streak_continues_over_reconnect_then_ends_on_loss(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        for count in range(1, 5):
            if t.hand.actor is a:
                t.act("raise", 40)
            t.act("fold")
            self.assertEqual(t.view(a)["seats"][0]["streak"], count)
            t.finish()
        t.disconnect(a)
        t.connect(a)
        self.assertEqual(t.view(b)["seats"][0]["streak"], 4)
        t.act("fold")
        self.assertEqual(t.view(a)["seats"][0]["streak"], 0)

    def test_side_pots_replay_and_record_privacy(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        a.stack, b.stack, c.stack = 200, 50, 100
        t.start()
        h = t.hand
        self.assertEqual(h.actor, a)
        t.act("raise", 200)
        t.act("call")
        t.act("call")
        totals = [sum(w["amount"] for w in h.summary["awards"] if w["pool"] == i) for i in [0, 1]]
        self.assertEqual(totals, [150, 100])
        self.assertEqual({r["id"]: r["invested"] for r in h.summary["results"]},
                         {a.id: 100, b.id: 50, c.id: 100})
        self.assertEqual(sum(p.stack for p in (a, b, c)), 350)
        phh, = self.store.db.execute("SELECT private_phh FROM hands").fetchone()
        self.assertEqual(list(HandHistory.loads(phh))[-1].stacks, h.state.stacks)
        self.assertNotIn("private_phh", self.store.history(a.id)[0])
        t.finish()
        if t.hand:
            self.assertNotEqual(t.hand.dealer, a)

    def test_queue_timeout_and_late_join(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        more = [self.add() for _ in range(9)]
        self.assertEqual(t.view(more[-1])["queue"], 1)
        self.assertTrue(all(s.get("cards") in (None, ["?", "?"]) for s in t.view(more[-1])["seats"]))
        t.leave(more[0])
        self.assertIn(more[-1], t.people())
        self.assertNotIn(more[-1], t.hand.players)
        t.deadline = 1
        t.tick()
        self.assertEqual(t.view(a)["phase"], "result")
        self.assertEqual(self.store.history(a.id)[0]["delta"], -10)
        self.assertTrue(all(not r["cards"] for r in self.store.history(b.id)[0]["results"]))
        t.finish()
        self.assertEqual(len(t.hand.players), 10)
        self.assertIn(more[-1], t.hand.players)
        while t.hand.actor:
            t.act("call")
        self.assertEqual(sum(p.score for p in t.people()), 0)

    def test_tenth_seat_with_nine_bots_and_human_priority(self):
        t = self.table
        player = self.add()
        for _ in range(9):
            t.command(player, dict(type="addBot"))
        self.assertEqual(len({p.avatar for p in t.people() if p.bot}), 9)
        with self.assertRaises(ValueError):
            t.command(player, dict(type="addBot"))
        with self.assertRaises(ValueError):
            t.command(player, dict(type="edit", name="玩家", avatar=9))
        t.start()
        self.assertEqual(len(t.hand.players), 10)
        newcomer = self.add()
        self.assertEqual(t.queue, [newcomer])
        while t.hand.actor:
            t.act("call")
        t.finish()
        self.assertIn(newcomer, t.hand.players)
        self.assertEqual(len(t.hand.players), 10)

    def test_rejected_action_keeps_turn(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        cmd = dict(type="move", hand=1, version=1, move="raise", amount=40)
        with self.assertRaises(ValueError):
            t.command(b, cmd)
        with self.assertRaises(ValueError):
            t.command(a, dict(cmd, amount=39))
        t.command(a, cmd)
        t.act("call")
        t.act("call")
        self.assertEqual(t.hand.actor, a)
        with self.assertRaises(ValueError):
            t.command(a, cmd)
        t.deadline = 1
        t.tick()
        self.assertEqual(t.hand.street, "转牌")

    def test_auto_folds_across_blinds_then_returns_with_current_cards(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        t.disconnect(b)
        t.offline[b.id] -= 13
        t.act("call")
        self.assertLess(t.action_deadline() - time.time(), 1)
        for loss in [20, 30, 50]:
            self.assertIs(t.hand.actor, b)
            t.auto_after = 1
            self.assertTrue(t.tick())
            self.assertIn(b.id, t.hand.folded)
            self.assertEqual((b.stack, b.score, a.score), (1000-loss, -loss, loss))
            t.finish()
            if t.hand.actor is a:
                t.act("call")
        self.assertEqual(len(self.store.history(b.id)), 3)
        self.assertEqual(b.hands, 0)
        self.assertIs(t.connect(b), b)
        self.assertIs(t.hand.actor, b)
        own = next(s for s in t.view(b)["seats"] if s and s["id"] == b.id)
        self.assertEqual(own["cards"], t.hand.cards[b.id])
        self.assertGreater(t.action_deadline() - time.time(), 24)
        self.assertTrue(t.view(b)["legal"])
        t.act("call")
        self.assertIs(t.hand.actor, a)

    def test_all_disconnected_freezes_clock_and_explicit_leave_releases_seat(self):
        t = self.table
        a, b = self.add(), self.add()
        with patch("table.time.time", return_value=100) as clock:
            t.start()
            original = t.deadline
            t.disconnect(a)
            self.assertEqual(t.action_deadline(), 112)
            clock.return_value = 103
            t.connect(a)
            self.assertEqual(t.action_deadline(), original)
            t.disconnect(a)
            t.disconnect(b)
            clock.return_value = 703
            self.assertFalse(t.tick())
            self.assertTrue(t.view(a)["paused"])
            t.connect(a)
            self.assertEqual(t.action_deadline(), original + 600)
            self.assertEqual(t.hand.version, 1)
            t.command(a, dict(type="leave"))
            t.act("fold")
            t.finish()
            self.assertIsNone(t.hand)
            self.assertEqual(t.deadline, 0)
            self.assertNotIn(a, t.seats)
            self.assertIn(b, t.seats)

    def test_reconnect_after_flop_uses_latest_progress_and_committed_profile(self):
        t = self.table
        player, token = self.store.login_qq("12345678", "群友")
        a = t.connect(player)
        b = self.add()
        t.start()
        cards = t.hand.cards[a.id].copy()
        t.act("call")
        t.disconnect(a)
        t.act("call")
        t.act("raise", 35)
        current = t.view(t.connect(self.store.find(token)))
        self.assertEqual((current["street"], len(current["board"]), current["legal"]["call"]),
                         ("翻牌", 3, 35))
        self.assertEqual(current["seats"][0]["cards"], cards)
        self.assertEqual(current["actor"], a.id)
        self.assertEqual(current["version"], 4)
        t.command(a, dict(type="move", hand=current["hand"], version=current["version"], move="fold"))
        self.assertEqual(t.view(a)["me"], self.store.find(token).profile())
        self.assertEqual((a.hands, a.score, a.profile()["rate"]), (1, -20, -100))
        self.assertEqual((b.hands, b.score, b.profile()["rate"]), (1, 20, 100))

    def test_away_does_not_restore_folded_cards_or_change_all_in(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        t.start()
        t.command(a, dict(type="away"))
        self.assertIsNone(t.view(a)["legal"])
        with self.assertRaises(ValueError):
            t.command(a, dict(type="move", hand=1, version=1, move="call"))
        t.auto_after = 1
        t.tick()
        t.command(a, dict(type="resume"))
        self.assertIn(a.id, t.hand.folded)
        self.assertEqual(t.view(a)["seats"][0]["cards"], t.hand.cards[a.id])
        self.assertFalse(t.view(b)["seats"][0]["cards"])
        self.assertIsNone(t.view(a)["legal"])
        t.act("raise", 1000)
        t.disconnect(b)
        t.act("call")
        self.assertNotIn(b.id, t.hand.folded)
        self.assertEqual(len(t.hand.board), 5)
        self.assertEqual((a.hands, b.hands, c.hands), (1, 1, 1))
        self.assertEqual(a.profile()["rate"], 0)
        self.assertEqual(sum(p.score for p in (a,b,c)), 0)

    def test_reaction_limits_survive_a_rejoin(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        data = dict(target=b.id, item="egg")
        for invalid in (dict(data, target=a.id), dict(data, target=33),
                        dict(data, target=float(b.id)), dict(data, item="other")):
            with self.assertRaises(ValueError):
                t.react(a, invalid)
        with patch("table.time") as clock:
            clock.monotonic.return_value = 1
            t.react(a, data)
            t.disconnect(a)
            t.connect(a)
            clock.monotonic.return_value = 1.999
            with self.assertRaisesRegex(ValueError, "冷却"):
                t.react(a, dict(data, item="tomato"))
            t.react(b, dict(target=a.id, item="flower"))
            clock.monotonic.return_value = 2
            t.react(a, data)
        t.disconnect(b)
        with self.assertRaisesRegex(ValueError, "在座"):
            t.react(a, data)

    def test_daily_refills_survive_qq_login_and_reset_at_beijing_midnight(self):
        t = self.table
        qq = "111111"
        p = t.connect(self.store.login_qq(qq, "小麦")[0])
        other = self.add()
        def bust(player):
            with self.store.db as db:
                db.execute("UPDATE players SET stack=0 WHERE id=?", (player.id,))
            player.stack = 0

        midnight = (int(time.time()) + 28800) // 86400 * 86400 + 57600
        with patch("table.time.time", return_value=midnight-1) as clock:
            for n in (3, 2, 1):
                bust(p)
                self.assertEqual(t.view(p)["refillsLeft"], n)
                t.command(p, dict(type="refill"))
                self.assertEqual((p.stack, p.score), (2000, 0))
                with self.assertRaises(ValueError):
                    t.command(p, dict(type="refill"))
            bust(p)
            t.leave(p)
            p = t.connect(self.store.login_qq(qq, "新群名片")[0])
            self.assertFalse(t.view(p)["canRefill"])
            with self.assertRaisesRegex(ValueError, "3 次"):
                t.command(p, dict(type="refill"))
            bust(other)
            self.assertEqual(t.view(other)["refillsLeft"], 3)
            clock.return_value = midnight
            self.assertTrue(t.tick())
            self.assertEqual(t.view(p)["refillsLeft"], 3)
            t.command(p, dict(type="refill"))
            self.assertEqual(p.stack, 2000)

    def test_exclusive_tip_and_replay_protection(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        start = dict(type="tipStart", target=b.id)
        with patch("table.time.monotonic", return_value=100) as clock:
            t.command(a, start)
            token = t.view(a)["tip"]["token"]
            self.assertIsNone(t.view(b)["tip"])
            for sender, target in [(b,a), (c,b), (a,c)]:
                with self.assertRaisesRegex(ValueError, "打赏进行中"):
                    t.command(sender, dict(type="tipStart", target=target.id))
            data = dict(item="tip", target=b.id, amount=3000, token=token)
            for invalid in (dict(data,target=c.id), dict(data,token=""), dict(data,target=[b.id,c.id]),
                            *(dict(data,amount=n) for n in (0, -1, True, 1.5, "1", 3001))):
                with self.assertRaises(ValueError):
                    t.react(a, invalid)
            self.assertEqual(t.react(a, data)["amount"], 3000)
            self.assertEqual((a.stack, b.stack, a.score, b.score), (-2000, 4000, -3000, 3000))
            with self.assertRaisesRegex(ValueError, "冷却"):
                t.react(a, dict(item="beg", target=a.id))
            clock.return_value += 1
            t.react(a, dict(item="beg", target=a.id))
            with self.assertRaisesRegex(ValueError, "打赏进行中"):
                t.command(c, start)
            clock.return_value += 2
            with self.assertRaises(ValueError):
                t.react(a, data)
            t.command(c, start)
            t.command(c, dict(type="tipCancel", target=b.id))
            t.command(b, dict(type="tipStart",target=c.id))
            t.disconnect(c)
            self.assertFalse(t.view(b)["tipBusy"])
            t.command(b, dict(type="tipStart",target=a.id))
            clock.return_value += 31
            t.tick()
            self.assertFalse(t.view(a)["tipBusy"])
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM tips").fetchone()[0], 1)

    def test_tip_during_hand_preserves_betting_and_settles_once(self):
        t = self.table
        player, token = self.store.login(None)
        a, b = t.connect(player), self.add()
        t.start()
        before = t.view(a)
        t.command(a, dict(type="tipStart", target=b.id))
        t.react(a, dict(item="tip", target=b.id, amount=1750, token=t.view(a)["tip"]["token"]))
        self.assertEqual(t.view(a)["legal"], before["legal"])
        self.assertEqual(t.view(a)["seats"][0]["available"], 990)
        self.assertFalse(t.view(a)["canRefill"])
        t.act("fold")
        self.assertEqual((a.stack, a.score, b.stack, b.score), (-760, -1760, 2760, 1760))
        self.assertEqual(self.store.find(token).profile(), a.profile())
        self.assertEqual(self.store.history(a.id)[0]["delta"], -10)
        t.command(a, dict(type="refill"))
        self.assertEqual((a.stack, a.score), (1240, -1760))
        self.assertEqual(self.store.find(token).profile(), a.profile())

    def test_broke_spectator_can_request_and_receive_tip(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        self.store.tip(c, a, 1000)
        t.start()
        self.assertTrue(t.watching(c))
        t.react(c, dict(target=c.id, item="beg"))
        with self.assertRaises(ValueError):
            t.react(c, dict(target=a.id, item="beg"))
        t.command(a, dict(type="tipStart",target=c.id))
        t.react(a, dict(item="tip", amount=1000, target=c.id, token=t.view(a)["tip"]["token"]))
        self.assertEqual(c.stack, 1000)
        self.assertNotIn(c, t.hand.players)
        t.act("fold")
        t.finish()
        self.assertIn(c, t.hand.players)

    def test_tip_rolls_back_if_recipient_balance_changed(self):
        a, b = self.add(), self.add()
        b.stack += 1
        with self.assertRaises(ValueError):
            self.store.tip(a, b, 300)
        self.assertEqual((a.stack, a.score), (1000, 0))
        self.assertEqual(tuple(self.store.db.execute("SELECT stack,score FROM players WHERE id=?",
                                                      (a.id,)).fetchone()), (1000, 0))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM tips").fetchone()[0], 0)


def read_until(ws, test):
    for _ in range(15):
        msg = ws.receive_json()
        if test(msg):
            return msg
    raise AssertionError("snapshot missing")


class LocalAdminTest(unittest.TestCase):
    def test_only_local_current_balance_can_trigger_restart(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "poker.sqlite3"
        store = Store(path)
        sender, token = store.login_qq("12345678", "玩家")
        recipient, _ = store.login(None)
        store.tip(sender, recipient, 1400)
        store.db.close()

        app = make_app(path, bridge_url="http://127.0.0.1:0")
        origin = "http://127.0.0.1:8765"
        with TestClient(app, base_url=origin, client=("127.0.0.1", 51234)) as client:
            with patch.object(app.state, "restart") as restart:
                url = f"/admin/players/{sender.id}"
                snapshot = client.get("/admin/players").json()
                self.assertEqual([p["stack"] for p in snapshot["players"]], [-400, 2400])
                self.assertNotIn("identity", snapshot["players"][0])
                body = dict(instance=snapshot["instance"], hand=None, expected=-400, amount=0)
                self.assertEqual(client.post(url, json=body).status_code, 403)
                client.headers["Origin"] = origin
                for change, status in [({"amount": -1}, 422), ({"amount": True}, 422),
                                       ({"expected": 10}, 409), ({"instance": "old"}, 409),
                                       ({"hand": 1}, 409)]:
                    self.assertEqual(client.post(url, json=body | change).status_code, status)
                restart.assert_not_called()
                self.assertEqual(client.post(url, json=body).status_code, 200)
                self.assertEqual(client.post(url, json=body).status_code, 409)
                restart.assert_called_once()

        reopened = Store(path)
        self.addCleanup(reopened.db.close)
        saved = reopened.find(token)
        self.assertEqual((saved.stack, saved.score), (0, -1400))
        self.assertEqual(reopened.db.execute("SELECT count(*) FROM credits").fetchone()[0], 2)


class WebSocketTest(unittest.TestCase):
    def test_two_sessions_reconnect_and_reopen_database(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "game.sqlite3"
            app = make_app(db)
            with TestClient(app) as client, client.websocket_connect("/ws") as b:
                with client.websocket_connect("/ws") as a:
                    a.send_json(dict(type="hello"))
                    token = a.receive_json()["token"]
                    me = a.receive_json()["me"]["id"]
                    b.send_json(dict(type="hello"))
                    b.receive_json()
                    first = read_until(a, lambda s: s["phase"] == "play")
                    other = read_until(b, lambda s: s["phase"] == "play")
                    own = first["seats"][0]["cards"]
                    self.assertEqual(other["seats"][0]["cards"], ["?", "?"])
                    self.assertEqual(first["actor"], me)
                    target = other["me"]["id"]
                    a.send_json(dict(type="reaction", target=target, item="flower", sender=target))
                    event = a.receive_json()
                    self.assertEqual(event, b.receive_json())
                    self.assertEqual((event["type"], event["sender"], event["target"], event["item"]),
                                     ("reaction", me, target, "flower"))
                with client.websocket_connect("/ws") as rejoined:
                    rejoined.send_json(dict(type="hello", token=token))
                    rejoined.receive_json()
                    new = rejoined.receive_json()
                    self.assertEqual(own, new["seats"][0]["cards"])
                    self.assertEqual(new["deadline"], first["deadline"])
                    self.assertGreater(new["reactionReadyAt"], new["now"])
                    rejoined.send_json(dict(type="reaction", target=target, item="egg"))
                    self.assertIn("冷却", rejoined.receive_json()["message"])
                    rejoined.send_json(dict(type="move", hand=1, version=1, move="fold"))
                    read_until(b, lambda s: s["phase"] == "result")
                    b.send_json(dict(type="history"))
                    history = read_until(b, lambda s: s["type"] == "history")
                    self.assertNotEqual(history["items"][0]["mine"], own)
            with TestClient(make_app(db)) as c, c.websocket_connect("/ws") as ws:
                ws.send_json(dict(type="hello", token=token))
                ws.receive_json()
                profile = ws.receive_json()["me"]
                self.assertEqual((profile["id"], profile["score"], profile["stack"]), (me, -10, 990))
