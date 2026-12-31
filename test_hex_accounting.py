import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

import pokerkit as pk

from hand import Hand
from store import Store


class HexAccountingTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(":memory:"))
        self.addCleanup(self.store.db.close)

    def deal(self, kind, stacks, cards=None):
        """Seat the button last; use a real, deterministic deck when ranks matter."""
        def shuffle(deck):
            top = pk.Card.clean(cards or "")
            deck.clear()
            deck.extend(top)
            deck.extend(c for c in pk.Deck.STANDARD if c not in top)

        players = []
        self.tokens = {}
        for chips in stacks:
            p, token = self.store.login(None)
            self.store.set_chips(p.id, p.stack, chips)
            p.stack = chips
            self.tokens[p.id] = token
            players.append(p)
        with patch("pokerkit.state.shuffle", shuffle):
            h = Hand(self.store.last_hand() + 1, players, players[-1], kind)
        h.begin()
        return h

    def test_basic_refund_waits_for_settlement_and_preserves_tips_and_stats(self):
        h = self.deal("basic", [1000, 1000], "KhKd AhAd 2s4d8h9cQs")
        loser, winner = h.players
        with patch.object(self.store, "refund", wraps=self.store.refund) as instant_credit:
            for amount in (101, 55, 35, 45):
                h.act("raise", amount, store=self.store)
                h.act("call", store=self.store)
                if amount == 101:
                    self.store.tip(loser, winner, 900)
                for p in h.players:
                    self.assertNotIn("refund", h.seat_view(p, p.id))
            self.assertEqual((loser.stack, winner.stack), (100, 1900))
            h.settle(self.store)
            instant_credit.assert_not_called()

        # Four odd contributions total 236: round once, not once per bet.
        self.assertEqual(h.summary["awards"], [dict(id=winner.id, pool=0, amount=472)])
        for p, stack, delta, score, rate in [(loser, -18, -236, -1136, -100),
                                            (winner, 2254, 236, 1136, 100)]:
            view = h.seat_view(p, p.id)
            self.assertEqual(view["refund"], dict(amount=118, version=h.version))
            self.assertNotIn("refund", h.seat_view(p, -1))
            self.assertEqual((view["stack"], view["delta"]), (stack, delta))
            history = self.store.history(p.id)[0]
            row = next(r for r in history["results"] if r["id"] == p.id)
            self.assertNotIn("bonus", row)
            self.assertEqual((row["invested"], row["refund"], row["stack"], history["delta"]),
                             (236, 118, stack, delta))
            for account in (p, self.store.find(self.tokens[p.id])):
                self.assertEqual((account.stack, account.score, account.counted_score, account.rate_sum),
                                 (stack, score, delta, rate))

    def test_basic_all_in_side_pot_refunds_exclude_uncalled_excess(self):
        h = self.deal("basic", [51, 102, 200], "AhAd KhKd 7c6s 2s4d8h9cQs")
        h.act("raise", 200)
        h.act("call")
        h.act("call")
        h.settle(self.store)
        # The button gets 98 back uncalled. The side-pot winner broke even.
        self.assertEqual([a["amount"] for a in h.summary["awards"]], [153, 102])
        self.assertEqual([(r["invested"], r["refund"], r["delta"], r["stack"])
                          for r in h.summary["results"]],
                         [(51, 25, 102, 178), (102, 51, 0, 153), (102, 51, -102, 149)])
        self.assertEqual([p.wins for p in h.players], [1, 0, 0])

    def test_basic_blind_walk_rolls_back_and_retries_without_double_credit(self):
        h = self.deal("basic", [1000] * 3)
        small, big, button = h.players
        h.act("fold")
        h.act("fold")
        # Abort the second account write after the first already succeeded.
        db = self.store.db
        db.execute(f"""CREATE TEMP TRIGGER reject_second BEFORE UPDATE ON players
                       WHEN NEW.id = {big.id} BEGIN SELECT RAISE(ABORT, 'retry'); END""")
        log = h.log.copy()
        with self.assertRaises(sqlite3.Error):
            h.settle(self.store)
        self.assertIsNone(h.summary)
        self.assertEqual(h.log, log)
        for p in h.players:
            self.assertEqual((p.stack, self.store.find(self.tokens[p.id]).stack), (1000, 1000))
            self.assertEqual(self.store.history(p.id), [])
            self.assertNotIn("refund", h.seat_view(p, p.id))
        db.execute("DROP TRIGGER reject_second")
        h.settle(self.store)
        self.assertEqual([(p.stack, p.score, p.hands) for p in (small, big, button)],
                         [(995, -10, 0), (1015, 10, 0), (1000, 0, 0)])
        self.assertEqual([r.get("refund") for r in self.store.history(small.id)[0]["results"]],
                         [5, 5, None])
        self.assertNotIn("refund", h.seat_view(button, button.id))
        with self.assertRaises(RuntimeError):
            h.settle(self.store)

    def test_wealth_full_cap_preserves_reserve_and_expires_even_when_all_in(self):
        h = self.deal("wealth", [5200, 7000], "KhKd AhAd 2s4d8h9cQs")
        loser, winner = h.players
        view = h.seat_view(loser, loser.id)
        self.assertEqual((view["stack"], view["available"], view["handLimit"]), (5180, 5980, 6000))
        self.assertEqual(h.legal()["max"], 6000)
        h.act("raise", 6000)
        self.assertEqual(h.seat_view(winner, loser.id)["stack"], 4000)
        h.act("call")
        h.settle(self.store)
        self.assertEqual((loser.stack, loser.score), (2200, -3000))
        self.assertEqual((winner.stack, winner.score), (13000, 6000))
        history = self.store.history(loser.id)[0]
        self.assertEqual(history["results"][0]["covered"], 3000)
        self.assertNotIn("covered", history["results"][1])
        for p, limit in [(loser, 2200), (winner, 3000)]:
            view = h.seat_view(p, p.id)
            self.assertEqual((view["handLimit"], view["available"]), (limit, limit))
            saved = self.store.find(self.tokens[p.id])
            self.assertEqual((saved.stack, saved.score, saved.counted_score), (p.stack, p.score, p.score))
        normal = Hand(2, h.players, winner)
        self.assertEqual(normal.state.starting_stacks, (2200, 3000))

    def test_wealth_short_stack_does_not_consume_mid_hand_tip(self):
        h = self.deal("wealth", [8000, 200], "AhAd KhKd 2s4d8h9cQs")
        deep, short = h.players
        self.assertEqual(h.legal()["max"], 3200)
        h.act("raise", 800)
        self.store.tip(deep, short, 80)
        view = h.seat_view(short, deep.id)
        self.assertEqual((view["stack"], view["available"], view["handLimit"]), (80, 2400, 3200))
        h.act("raise", 6000)
        h.act("call")
        h.settle(self.store)
        self.assertEqual([r["invested"] for r in h.summary["results"]], [3200, 3200])
        self.assertEqual((short.stack, short.score), (80, -120))
        self.assertEqual((deep.stack, deep.score), (11120, 3120))
        self.assertEqual(self.store.history(short.id)[0]["delta"], -200)

    def test_wealth_fold_covers_only_spent_credit(self):
        h = self.deal("wealth", [7000, 200])
        h.act("raise", 850)
        h.act("raise", 2000)
        h.act("fold")
        h.settle(self.store)
        winner, loser = h.players
        self.assertEqual((winner.stack, winner.score), (7850, 850))
        self.assertEqual((loser.stack, loser.score), (0, -200))
        row = self.store.history(loser.id)[0]["results"][1]
        self.assertEqual((row["invested"], row["covered"], row["delta"]), (850, 650, -200))

    def test_wealth_unused_credit_and_uncalled_raise_do_not_enter_accounts(self):
        h = self.deal("wealth", [200, 6000])
        h.act("raise", 6000)
        h.act("fold")
        h.settle(self.store)
        self.assertEqual([(p.stack, p.score) for p in h.players], [(180, -20), (6020, 20)])
        self.assertTrue(all("covered" not in row for row in h.summary["results"]))

    def test_glass_all_streets_debt_history_and_refill(self):
        h = self.deal("glass", [1000, 1000], "KhKd AhAd 2s4d8h9cQs")
        for amount in (200, 100, 300, 400):
            h.act("raise", amount)
            h.act("call")
        h.settle(self.store)
        loser, winner = h.players
        self.assertEqual(h.summary["awards"], [dict(id=winner.id, pool=0, amount=2600)])
        self.assertEqual((loser.stack, winner.stack), (-300, 2600))
        for p, bonus, delta in [(loser, -300, -1300), (winner, 600, 1600)]:
            history = self.store.history(p.id)[0]
            row = next(r for r in history["results"] if r["id"] == p.id)
            self.assertEqual((row["invested"], row["bonus"], history["delta"]), (1000, bonus, delta))
            saved = self.store.find(self.tokens[p.id])
            self.assertEqual((saved.stack, saved.score, saved.counted_score), (p.stack, delta, delta))
        self.store.refill(loser)
        self.assertEqual((loser.stack, loser.score), (1700, -1300))

    def test_fold_awards_include_matched_wager_only(self):
        for kind, gross, loser_score in [("glass", 52, -26), ("giant", 46, -20)]:
            with self.subTest(kind=kind):
                h = self.deal(kind, [1000, 1000])
                h.act("raise", 900)
                h.act("fold")
                h.settle(self.store)
                self.assertEqual(h.summary["awards"][0]["amount"], gross)
                self.assertEqual([p.score for p in h.players], [loser_score, gross - 20])
                self.assertEqual([r["invested"] for r in h.summary["results"]], [20, 20])

    def test_main_and_side_pots_round_only_once_per_winner(self):
        for kind, totals, scores in [("glass", [198, 133], [-66, -132, 229]),
                                     ("giant", [175, 118], [-51, -102, 191])]:
            with self.subTest(kind=kind):
                h = self.deal(kind, [51, 102, 200], "7c6s KhKd AhAd 2s4d8h9cQs 3d5s2d")
                h.act("raise", 200)
                h.act("call")
                h.act("call")
                h.settle(self.store)
                # Main 153 + side 102; the remaining 98 were never matched.
                self.assertEqual([a["amount"] for a in h.summary["awards"]], totals)
                self.assertEqual([p.score for p in h.players], scores)
                self.assertEqual([self.store.history(p.id)[0]["delta"] for p in h.players], scores)

    def test_glass_side_winner_with_net_loss_is_not_charged_twice(self):
        h = self.deal("glass", [90, 100, 150], "AhAd KhKd 7c6s 2s4d8h9cQs")
        h.act("raise", 150)
        h.act("call")
        h.act("call")
        h.settle(self.store)
        self.assertEqual([r["bonus"] for r in h.summary["results"]], [81, 6, -30])
        self.assertEqual([p.score for p in h.players], [261, -74, -130])

    def test_glass_split_pot_uses_each_share_and_charges_folded_player(self):
        h = self.deal("glass", [1000] * 3, "2s3c 4c4h 7d7c ThJhQhKhAh")
        h.act("call")
        h.act("fold")
        while h.actor:
            h.act("call")
        h.settle(self.store)
        self.assertEqual([r["bonus"] for r in h.summary["results"]], [-3, 7, 7])
        self.assertEqual([p.score for p in h.players], [-13, 12, 12])
