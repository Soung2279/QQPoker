"""Exercise the server snapshots and clocks through actual poker actions."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hand import HEX_POOL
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
        if not t.vote:
            self.expire()
        old = t.number, t.dealer
        for pid in t.vote.voters:
            t.command(t.online[pid], dict(type="hexVote", voteId=t.vote.id, agree=True))
        with patch("table.random.choice", return_value=kind) as pick:
            self.expire()
            view = t.view(self.a)
            self.assertEqual(view["hex"], t.view(self.b)["hex"])
            self.assertEqual(view["hex"]["id"], kind)
            self.assertEqual((view["phase"], view["pot"], view["board"]), ("intro", 0, []))
            self.assertEqual(old, (t.number, t.dealer))
            self.assertIsNone(t.hand)
            pick.assert_called_once_with(tuple(HEX_POOL))

    def test_all_six_then_a_normal_hand_no_carry_over(self):
        t, a, b = self.t, self.a, self.b
        for kind in HEX_POOL:
            with self.subTest(kind=kind):
                self.intro(kind)
                self.expire()
                view = t.view(a)
                self.assertEqual((view["phase"], view["pot"], view["actor"]), ("opening", 30, None))
                self.assertIsNone(view["legal"])
                with self.assertRaises(ValueError):
                    t.command(a, dict(type="move", hand=t.number, move="call", version=view["version"]))
                self.expire()
                while t.hand.actor:
                    t.act("call")
                history = self.store.history(a.id)[0]
                self.assertEqual(history["hex"]["id"], kind)
                self.assertEqual(len(history["board"]), 3 if kind == "basic" else 5)
                self.assertEqual(history["mine"], t.hand.cards[a.id])
                self.expire()
                poll = t.view(b)
                self.assertEqual((poll["phase"], poll["hex"], poll["hexActive"]), ("voting", None, False))
                self.assertFalse({"hexIndex", "redraw", "refund", "original", "cards"} & seat(poll, a).keys())
        t.command(b, dict(type="hexVote", voteId=t.vote.id, agree=False))
        self.expire()
        self.assertEqual(t.view(b)["phase"], "play")
        self.assertIsNone(t.view(b)["hex"])
        self.assertEqual(seat(t.view(b), a)["cards"], ["?", "?"])
        while t.hand.actor:
            t.act("call")
        self.assertNotIn("hex", self.store.history(b.id)[0])
        self.assertEqual((a.hands, b.hands), (7, 7))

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
        for p, bad in [(a, {"refresh": 1}), (a, {"hand": 0}), (observer, {})]:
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

    def test_opening_never_exposes_unselected_faces_to_bystanders(self):
        t, a, b = self.t, self.a, self.b
        self.intro("prism")
        self.expire()
        self.assertIn("original", seat(t.view(a), a))
        self.assertNotIn("original", seat(t.view(b), a))
        self.assertEqual(seat(t.view(b), a)["cards"], ["?", "?"])
        self.expire()
        self.assertNotIn("original", seat(t.view(a), a))
        t.act("fold")
        self.expire()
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
        self.assertEqual(sum(p.stack for p in [a, b, c]), 81)
        self.assertEqual(sum(p.score for p in [a, b, c]), 0)
