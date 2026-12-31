"""The extra round must pause PokerKit without mixing its pot and account spend."""

import unittest
from pathlib import Path
from unittest.mock import patch

from hand import replay_investments
from store import Store
from table import Table


class FateFlowTest(unittest.TestCase):
    def deal(self, *balances):
        self.store = store = Store(Path(":memory:"))
        self.addCleanup(store.db.close)
        self.t = t = Table(store)
        self.tokens = {}
        for balance in balances:
            p, token = store.login(None)
            self.tokens[p.id] = token
            if p.stack != balance:
                self.assertTrue(store.set_chips(p.id, p.stack, balance))
                p.stack = balance
            t.connect(p)
        t.hex_active = True
        t.hex_remaining = 0
        with patch("table.random.choice", return_value="fate"):
            t.start()
        t.start()
        t.begin_betting()
        return t.hand

    def command(self, move, amount=None):
        h = self.t.hand
        data = dict(type="move", hand=h.number, version=h.version, move=move, amount=amount)
        self.t.command(h.actor, data)
        return data

    def preflop(self):
        h = self.t.hand
        while h.actor and h.street == "翻牌前":
            self.command("call")
        self.assertEqual(h.street, "命运投注")
        self.assertEqual(h.board, [])

    def account(self, player):
        return self.store.find(self.tokens[player.id])

    def test_fill_3500_with_500_then_resume_frozen_bets_and_score(self):
        h = self.deal(8000, 8000)
        t = self.t
        a, b = h.players
        self.assertNotIn("fate", t.view(a)["hex"])
        with self.assertRaises(ValueError):
            self.command("fill")
        self.preflop()
        self.assertEqual(h.actor, a)
        self.assertIsNone(t.view(a)["legal"])
        self.assertNotIn("max", t.view(b)["hex"]["fate"])
        self.assertEqual(t.view(a)["hex"]["fate"], dict(total=0, target=500, level=0, done=False, max=4000))
        self.command("invest", 3500)
        self.assertEqual(self.account(a).stack, 4500)
        self.assertEqual(h.seat_view(a, a.id)["stack"], 4480)
        self.assertEqual(t.view(b)["hex"]["fate"], dict(total=3500, target=4000, level=3, done=False, max=500))
        self.command("fill")
        self.assertEqual(self.account(b).stack, 7500)
        self.assertEqual(h.actor, a)
        self.assertEqual(len(h.board), 3)
        self.assertEqual(len({c[0] for c in h.board}), 1)
        self.assertEqual(t.view(a)["hex"]["fate"], dict(total=4000, target=None, level=4, done=True))
        self.assertEqual(t.view(a)["pot"], 40)
        self.assertEqual(h.state.stacks, [2980, 2980])
        self.command("raise", 2980)
        self.command("call")
        self.assertEqual(len(h.board), 5)
        self.assertEqual(sum(p.score for p in h.players), 0)
        for p, spent in [(a, 3500), (b, 500)]:
            result = next(r for r in self.store.history(p.id)[0]["results"] if r["id"] == p.id)
            self.assertEqual((result["fatePaid"], result["invested"]), (spent, 3000))
            self.assertEqual((p.stack, self.account(p).stack), (8000-spent+p.score,) * 2)
        phh, = self.store.db.execute("SELECT private_phh FROM hands").fetchone()
        self.assertEqual(replay_investments(phh), [3000, 3000])

    def test_each_threshold_advances_once_and_full_meter_skips_unused_turns(self):
        h = self.deal(*([5000] * 7))
        self.preflop()
        for target in (500, 1000, 2000, 4000):
            self.assertEqual(h.hex_view()["fate"]["target"], target)
            self.command("fill")
        self.assertEqual(list(h.fate_paid.values()), [500, 500, 1000, 2000])
        self.assertEqual(h.street, "翻牌")
        self.assertEqual(h.actor, h.players[0])
        with self.assertRaises(ValueError):
            self.command("pass")

    def test_reject_wrong_turn_stale_invalid_or_unfunded_payment(self):
        h = self.deal(400, 400)
        self.preflop()
        t, (a, b) = self.t, h.players
        self.assertEqual(t.view(a)["hex"]["fate"]["max"], 380)
        data = dict(type="move", hand=h.number, version=h.version, move="invest", amount=380)
        for p, change in [(b, {}), (a, {"hand": True}), (a, {"version": h.version-1}),
                          (a, {"move": "fold"}), (a, {"move": "raise"}), (a, {"move": "call"}),
                          (a, {"move": "fill"}), *((a, {"amount": n}) for n in
                          (True, 3.5, -1, 0, "7", None, 381, 4000))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                t.command(p, data | change)
        self.assertEqual((h.actor, a.stack, self.account(a).stack), (a, 400, 400))
        t.command(a, data)
        with self.assertRaises(ValueError):
            t.command(a, data)
        self.assertEqual((a.stack, self.account(a).stack), (20, 20))
        t.deadline = 1
        with self.assertRaises(ValueError):
            self.command("invest", 120)
        t.tick()
        self.assertEqual((b.stack, self.account(b).stack), (400, 400))
        self.assertEqual(h.hex_view()["fate"]["level"], 0)
        self.assertEqual(h.remaining, 2)

    def test_failed_sql_write_leaves_same_action_retryable(self):
        h = self.deal(5000, 5000)
        self.preflop()
        a, version = h.actor, h.version
        self.store.db.execute("""CREATE TRIGGER reject_payment AFTER UPDATE OF stack ON players
                              BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
        with self.assertRaisesRegex(ValueError, "扣款失败"):
            self.command("invest", 2000)
        self.assertEqual((a.stack, self.account(a).stack), (5000, 5000))
        self.assertEqual((h.actor, h.version, h.fate_paid), (a, version, {}))
        self.store.db.execute("DROP TRIGGER reject_payment")
        self.command("invest", 2000)
        self.assertEqual((a.stack, self.account(a).stack), (3000, 3000))
