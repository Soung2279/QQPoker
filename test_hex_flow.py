"""Exercise the server snapshots and clocks through actual poker actions."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hand import HEX_POOL, hex_info
from store import Store
from table import Table


def seat(snapshot, player):
    return next(s for s in snapshot["seats"] if s and s["id"] == player.id)


class HexFlowTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(":memory:"))
        self.addCleanup(self.store.db.close)
        self.t = Table(self.store)
        self.a, self.b = self.add(), self.add()

    def add(self):
        return self.t.connect(self.store.login(None)[0])

    def expire(self):
        self.t.deadline = 1
        self.assertTrue(self.t.tick())

    def intro(self, kind):
        t = self.t
        if not t.hex_active:
            t.command(self.a, dict(type="requestHexVote"))
            if t.hand:
                self.expire()
            for pid in t.vote.voters:
                t.command(t.online[pid], dict(type="hexVote", voteId=t.vote.id, agree=True))
        old = t.number, t.dealer
        with patch("table.random.choice", return_value=kind) as pick:
            self.expire()
        pick.assert_called_once()
        pool, = pick.call_args.args
        self.assertIsInstance(pool, tuple)
        self.assertIn(kind, pool)
        view = t.view(self.a)
        self.assertEqual(view["hex"], t.view(self.b)["hex"])
        self.assertEqual(view["hex"]["id"], kind)
        self.assertTrue(view["hexActive"])
        self.assertIsNone(view["hexVote"])
        self.assertFalse({"hexIndex", "redraw", "refund", "original", "cards"} & seat(view, self.a).keys())
        self.assertEqual((view["phase"], view["pot"], view["board"]), ("intro", 0, []))
        self.assertEqual(old, (t.number, t.dealer))
        self.assertIsNone(t.hand)
        return pool

    def test_draw_excludes_only_the_previous_hex_and_allows_a_b_a(self):
        t = self.t
        previous = None
        for kind in ("basic", "refresh", "basic"):
            pool = self.intro(kind)
            self.assertCountEqual(pool, set(HEX_POOL) - {previous})
            self.expire()
            self.assertEqual(t.hand.hex_id, kind)
            self.expire()
            t.act("fold")
            previous = kind

    def test_cancelled_intro_does_not_replace_last_dealt_hex(self):
        t = self.t
        self.intro("basic")
        self.expire()
        self.expire()
        t.act("fold")
        self.intro("blade")
        t.kick(self.b)
        self.expire()
        self.assertEqual((t.view(self.a)["phase"], t.number), ("idle", 1))
        self.b = self.add()
        self.assertCountEqual(self.intro("blade"), set(HEX_POOL) - {"basic"})

    def test_entire_pool_then_a_normal_hand_no_carry_over(self):
        t, a, b = self.t, self.a, self.b
        self.assertIn("two", HEX_POOL)
        self.assertNotIn("king", HEX_POOL)
        previous = None
        for kind in HEX_POOL:
            with self.subTest(kind=kind):
                pool = self.intro(kind)
                self.assertCountEqual(pool, set(HEX_POOL) - {previous})
                info = hex_info(kind)
                details = info["details"]
                self.assertIsInstance(details, list)
                self.assertTrue(details)
                self.assertTrue(all(isinstance(line, str) and line.strip() for line in details))
                self.assertNotEqual("".join(details), info["description"])
                self.assertEqual(t.view(a)["hex"], info)
                self.expire()
                view = t.view(a)
                self.assertEqual(view["hex"]["details"], details)
                self.assertEqual(view["hex"].get("snowReward"), 50 if kind == "snow" else None)
                self.assertEqual((view["phase"], view["pot"], view["actor"]), ("opening", 30, None))
                self.assertIsNone(view["legal"])
                self.assertEqual(view["handCap"], 6000 if kind == "wealth" else 3000)
                count = 3 if kind == "giant" else 2
                self.assertEqual(len(seat(view, a)["cards"]), count)
                if kind != "blade":
                    self.assertEqual(seat(view, b)["cards"], ["?"] * count)
                for p in (a, b):
                    at_table = seat(view, p)
                    limit = min(3000, p.stack) + (3000 if kind == "wealth" else 0)
                    self.assertEqual(at_table["handLimit"], limit)
                    self.assertEqual(at_table["available"], limit - at_table["bet"])
                with self.assertRaises(ValueError):
                    t.command(a, dict(type="move", hand=t.number, move="call", version=view["version"]))
                self.expire()
                self.assertEqual(t.view(b)["hex"]["details"], details)
                while t.hand.actor:
                    t.act("pass" if t.hand.fate_queue else "call")
                settled = t.view(a)
                self.assertEqual(settled["handCap"], 3000)
                self.assertEqual(seat(settled, a)["available"], min(3000, a.stack))
                history = self.store.history(a.id)[0]
                self.assertEqual(history["hex"]["id"], kind)
                self.assertEqual(len(history["board"]), 3 if kind == "basic" else 5)
                self.assertEqual(history["mine"], t.hand.cards[a.id])
                self.assertEqual(len(history["mine"]), count)
                for r in history["results"]:
                    self.assertEqual(seat(settled, t.online[r["id"]]).get("bonus"), r.get("bonus"))
                previous = kind
        t.command(b, dict(type="requestHexVote", hand=t.number, target=False))
        self.expire()
        poll = t.view(b)
        self.assertEqual((poll["phase"], poll["hex"], poll["hexActive"]), ("voting", None, True))
        self.assertFalse(poll["hexVote"]["target"])
        self.assertFalse({"hexIndex", "redraw", "refund", "original", "cards"} & seat(poll, a).keys())
        for player in (a, b):
            t.command(player, dict(type="hexVote", voteId=t.vote.id, agree=True))
        self.assertFalse(t.hex_active)
        self.expire()
        self.assertEqual(t.view(b)["phase"], "play")
        self.assertIsNone(t.view(b)["hex"])
        self.assertEqual(seat(t.view(b), a)["cards"], ["?", "?"])
        while t.hand.actor:
            t.act("call")
        self.assertNotIn("hex", self.store.history(b.id)[0])
        self.assertEqual((a.hands, b.hands), (len(HEX_POOL) + 1,) * 2)
        # A normal hand clears the live effect, but does not reset the draw history.
        self.assertCountEqual(self.intro(next(iter(HEX_POOL))), set(HEX_POOL) - {previous})

    def test_pending_switch_does_not_interrupt_refresh_and_timeout_keeps_hex(self):
        t, a, b = self.t, self.a, self.b
        self.intro("refresh")
        self.expire()
        deadline = t.deadline
        self.assertTrue(t.view(b)["canRequestHexVote"])
        t.command(b, dict(type="requestHexVote", hand=t.number, target=False))
        self.assertEqual((t.view(a)["phase"], t.deadline), ("opening", deadline))
        self.assertTrue(t.view(a)["hexVotePending"])
        for p in (a, b):
            t.command(p, dict(type="redraw", hand=t.number, refresh=False))
        self.expire()
        t.act("fold")
        self.expire()
        self.assertEqual(t.view(b)["phase"], "voting")
        t.command(a, dict(type="hexVote", voteId=t.vote.id, agree=True))
        self.expire()
        result = t.view(b)
        self.assertEqual(result["hexVote"]["outcome"], "timeout")
        self.assertTrue(result["hexActive"])
        self.assertFalse(result["hexVotePending"])
        self.intro("basic")

    def test_snow_repeat_throws_survive_reconnect_without_inflating_score_or_bets(self):
        t, a, b = self.t, self.a, self.b
        self.intro("snow")
        self.expire()
        self.expire()
        before = t.view(a)
        self.assertEqual(before["hex"]["snowReward"], 50)
        with patch("table.time.monotonic", return_value=100) as clock:
            event = t.react(a, dict(target=b.id, item="flower", reward=500))
            self.assertEqual(event["reward"], before["hex"]["snowReward"])
            self.assertEqual([row["stack"] for row in self.store.accounts()], [1050, 1050])
            self.assertAlmostEqual(event["otherReadyAt"] - event["readyAt"], .5)
            t.disconnect(a)
            t.connect(a)
            clock.return_value = 100.499
            with self.assertRaisesRegex(ValueError, "冷却"):
                t.react(a, dict(target=b.id, item="egg"))
            clock.return_value = 100.5
            rejoined = t.view(a)
            self.assertEqual(rejoined["hex"]["snowReward"], 50)
            self.assertEqual(rejoined["reactionReadyAt"], 0)
            self.assertGreater(rejoined["reactionOtherReadyAt"], rejoined["now"])
            with self.assertRaisesRegex(ValueError, "冷却"):
                t.command(a, dict(type="tipStart", target=b.id))
            with self.assertRaisesRegex(ValueError, "冷却"):
                t.react(a, dict(target=a.id, item="beg"))
            self.assertEqual(t.react(a, dict(target=b.id, item="egg"))["reward"], 50)
            self.assertEqual(t.react(b, dict(target=a.id, item="tomato"))["reward"], 50)
            self.assertEqual((a.stack, b.stack, a.score, b.score), (1150, 1150, 0, 0))
            for p in (a, b):
                current, original = seat(t.view(a), p), seat(before, p)
                self.assertEqual(current["stack"], original["stack"] + 150)
                self.assertEqual((current["available"], current["handLimit"]),
                                 (original["available"], original["handLimit"]))
                self.assertEqual(p.tip_net, 0)
            self.assertEqual(t.view(a)["legal"], before["legal"])
            while t.hand.actor:
                t.act("call")
            for p in (a, b):
                history = self.store.history(p.id)[0]
                self.assertEqual(p.stack, 1150 + history["delta"])
                self.assertEqual((p.score, p.counted_score), (history["delta"],) * 2)
                self.assertEqual([r["snowReward"] for r in history["results"]], [150, 150])
            clock.return_value = 101
            with self.assertRaisesRegex(ValueError, "冷却"):
                t.react(b, dict(target=a.id, item="flower"))
            clock.return_value = 101.5
            self.assertNotIn("reward", t.react(b, dict(target=a.id, item="flower")))
            self.assertEqual(a.stack + b.stack, 2300)

    def test_snow_excludes_unavailable_players_tips_and_stickers(self):
        t, a, b = self.t, self.a, self.b
        self.intro("snow")
        observer = self.add()
        throw = dict(target=b.id, item="flower")
        self.expire()
        with self.assertRaises(ValueError):
            t.react(a, throw)
        self.expire()
        for sender, target in [(observer, a), (a, observer), (a, a)]:
            with self.assertRaises(ValueError):
                t.react(sender, dict(throw, target=target.id))
        t.command(b, dict(type="away"))
        with self.assertRaises(ValueError):
            t.react(a, throw)
        t.command(b, dict(type="resume"))
        t.disconnect(b)
        with self.assertRaises(ValueError):
            t.react(a, throw)
        t.connect(b)
        with patch("table.time.monotonic", return_value=100) as clock:
            self.assertNotIn("reward", t.react(b, dict(item="beg", target=b.id)))
            t.command(a, dict(type="tipStart", target=b.id))
            tip = t.react(a, dict(item="tip", target=b.id, amount=25, token=t.view(a)["tip"]["token"]))
            self.assertNotIn("reward", tip)
            clock.return_value = 100.5
            for p, q in ((a, b), (b, a)):
                with self.assertRaisesRegex(ValueError, "冷却"):
                    t.react(p, dict(throw, target=q.id))
            self.assertEqual((a.stack, b.stack, observer.stack), (975, 1025, 1000))
            self.assertFalse(t.hand.snow_rewards)
            clock.return_value = 101
            t.react(a, throw)
        self.assertEqual((a.stack, b.stack, observer.stack), (1025, 1075, 1000))
        self.assertEqual((a.tip_net, b.tip_net, a.score, b.score), (-25, 25, 0, 0))
        self.assertEqual(t.hand.snow_rewards, {a.id: 50, b.id: 50})

    def test_snow_second_credit_failure_rolls_back_both_and_allows_retry(self):
        t, a, b = self.t, self.a, self.b
        self.intro("snow")
        self.expire()
        self.expire()
        throw = dict(target=b.id, item="egg")
        db = self.store.db
        db.execute(f"""CREATE TEMP TRIGGER fail_recipient BEFORE UPDATE ON players
                       WHEN OLD.id={b.id} BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
        with self.assertRaisesRegex(ValueError, "写入失败"):
            t.react(a, throw)
        self.assertEqual((a.stack, b.stack), (1000, 1000))
        self.assertEqual([row["stack"] for row in self.store.accounts()], [1000, 1000])
        self.assertFalse(t.hand.snow_rewards)
        db.execute("DROP TRIGGER fail_recipient")
        self.assertEqual(t.react(a, throw)["reward"], 50)
        self.assertEqual([row["stack"] for row in self.store.accounts()], [1050, 1050])
        self.assertEqual(t.hand.snow_rewards, {a.id: 50, b.id: 50})

    def test_redraw_is_private_once_per_hand_and_survives_reconnect(self):
        t, a, b = self.t, self.a, self.b
        self.intro("refresh")
        observer = self.add()
        self.assertTrue(t.view(observer)["watchOnly"])
        with self.assertRaises(ValueError):
            t.command(a, dict(type="addBot"))
        self.expire()
        move = dict(type="redraw", hand=t.number, refresh=True)
        old_a, old_b = (t.hand.cards[p.id].copy() for p in (a, b))
        for p, bad in [(a, {"refresh": 1}), (a, {"index": 0}), (a, {"hand": 0}), (observer, {})]:
            with self.assertRaises(ValueError):
                t.command(p, move | bad)
        t.command(a, move)
        new_a = t.hand.cards[a.id].copy()
        self.assertFalse(set(new_a) & set(old_a + old_b + t.hand.deck.board5))
        t.disconnect(a)
        rejoined = t.view(t.connect(a))
        self.assertEqual(seat(rejoined, a)["cards"], new_a)
        self.assertEqual(seat(rejoined, a)["redraw"], "used")
        self.assertEqual(seat(t.view(observer), a)["cards"], ["?", "?"])
        with self.assertRaises(ValueError):
            t.command(a, move)
        self.expire()
        self.assertEqual(t.hand.cards[b.id], old_b)
        self.assertEqual(seat(t.view(b), b)["redraw"], "kept")
        with self.assertRaises(ValueError):
            t.command(b, move)

    def test_prism_chooses_one_private_card_before_betting_and_survives_reconnect(self):
        t, a, b = self.t, self.a, self.b
        self.intro("prism")
        observer = self.add()
        self.expire()
        deadline = t.deadline
        command = dict(type="redraw", hand=t.number)
        before = {p.id: seat(t.view(p), p)["cards"].copy() for p in (a, b)}
        self.assertEqual(before[a.id], t.hand.deck.original[t.hand.players.index(a)])
        for bad in [{}, {"refresh": True}, {"index": 1, "refresh": False}, {"index": False},
                    {"index": 1.0}, {"index": "0"}, {"index": -1}, {"index": 2},
                    {"index": 1, "hand": t.number - 1}]:
            with self.assertRaises(ValueError):
                t.command(a, command | bad)
        with self.assertRaises(ValueError):
            t.command(observer, dict(command, index=0))
        self.assertEqual(seat(t.view(a), a)["redraw"], "pending")
        self.assertNotIn("hexIndex", seat(t.view(a), a))
        with patch("hex_cards.random.choice", return_value="Jh"):
            t.command(a, dict(command, index=0))
        self.assertIsNone(t.hand.actor)
        self.assertEqual(t.deadline, deadline)
        t.disconnect(a)
        mine = seat(t.view(t.connect(a)), a)
        self.assertEqual((mine["redraw"], mine["hexIndex"], mine["cards"]), ("used", 0, ["Jh", before[a.id][1]]))
        self.assertNotIn("original", mine)
        with self.assertRaises(ValueError):
            t.command(a, dict(command, index=1))
        for viewer in (observer, b):
            other = seat(t.view(viewer), a)
            self.assertEqual(other["cards"], ["?", "?"])
            self.assertFalse({"hexIndex", "redraw", "original"} & other.keys())
        with patch("hex_cards.random.choice", return_value="Ac"):
            t.command(b, dict(command, index=1))
        self.assertLess(t.deadline, deadline)
        self.assertIsNone(t.hand.actor)
        self.expire()
        self.assertEqual(seat(t.view(b), b)["cards"], [before[b.id][0], "Ac"])
        self.assertNotIn("hexIndex", seat(t.view(a), b))
        # An all-in forces both hands to show; a normal loser can muck.
        t.act("raise", t.hand.legal()["max"])
        while t.hand.actor:
            t.act("call")
        for p, idx in [(a, 0), (b, 1)]:
            shown = seat(t.view(observer), p)
            self.assertEqual(shown["hexIndex"], idx)
            self.assertEqual(shown["cards"], self.store.history(p.id)[0]["mine"])

    def test_prism_timeout_and_away_cannot_skip_or_repeat_a_swap(self):
        t, a, b = self.t, self.a, self.b
        self.intro("prism")
        t.away.add(b.id)
        self.expire()
        self.assertEqual(seat(t.view(b), b)["redraw"], "used")
        managed = t.hand.cards[b.id].copy()
        for p in (b, a):
            if p is a:
                t.deadline = 1
            with self.assertRaises(ValueError):
                t.command(p, dict(type="redraw", hand=t.number, index=0))
        self.expire()
        self.assertEqual(t.view(a)["phase"], "play")
        self.assertEqual(t.hand.cards[b.id], managed)
        mine = seat(t.view(a), a)
        self.assertEqual(mine["redraw"], "used")
        self.assertIn(mine["cards"][mine["hexIndex"]][0], "JQKA")
        with self.assertRaises(ValueError):
            t.command(a, dict(type="redraw", hand=t.number, index=0))
        t.act("fold")
        self.assertNotIn("hexIndex", seat(t.view(b), a))

    def test_blade_opening_never_exposes_unselected_faces_to_bystanders(self):
        t, a, b = self.t, self.a, self.b
        self.intro("blade")
        late = self.add()
        self.expire()
        view = t.view(late)
        for p in [a, b]:
            shown = seat(view, p)
            idx = shown["hexIndex"]
            self.assertEqual(shown["cards"][idx], t.hand.cards[p.id][idx])
            self.assertEqual(shown["cards"][1 - idx], "?")
        self.assertFalse(view["board"])
        self.expire()
        t.act("call")
        t.act("call")
        self.assertEqual(t.hand.board[view["hex"]["flopIndex"]], view["hex"]["flopCard"])

    def test_one_card_flop_counts_for_stats_even_when_won_by_fold(self):
        t, a, b = self.t, self.a, self.b
        self.intro("basic")
        self.expire()
        self.expire()
        t.act("call")
        t.act("call")
        t.act("raise", 20)
        t.act("fold")
        self.assertEqual((len(t.hand.board), a.hands, b.hands), (1, 1, 1))
        self.assertEqual(self.store.history(a.id)[0]["delta"], -20)
        # A rebuild from private hand histories must match the live count.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rebuild.sqlite3"
            snapshot = Store(path)
            self.store.db.backup(snapshot.db)
            snapshot.db.executescript("""
                DROP VIEW player_profiles;
                ALTER TABLE players DROP COLUMN counted_score;
                ALTER TABLE players DROP COLUMN rate_sum;
                ALTER TABLE results DROP COLUMN invested;
            """)
            snapshot.db.close()
            rebuilt = Store(path)
            try:
                row = rebuilt.db.execute("SELECT hands,counted_score,rate_sum FROM players WHERE id=?",
                                         (a.id,)).fetchone()
                self.assertEqual(tuple(row), (1, -20, -100))
            finally:
                rebuilt.db.close()

    def test_last_managed_big_blind_cannot_burn_abandoned_side_pot(self):
        t, a, b, c = self.t, self.a, self.b, self.add()
        for p, stack in [(a, 1), (b, 40), (c, 40)]:
            self.store.set_chips(p.id, p.stack, stack)
            p.stack = stack
        self.intro("basic")
        self.expire()
        self.expire()
        t.act("call")
        t.act("fold")
        t.kick(b)
        self.assertIsNotNone(t.hand.summary)
        refunds = sum(r.get("refund", 0) for r in t.hand.summary["results"])
        self.assertEqual(refunds, 10)
        self.assertEqual(sum(p.stack for p in [a, b, c]) - refunds, 81)
        self.assertEqual(sum(p.score for p in [a, b, c]), 0)
