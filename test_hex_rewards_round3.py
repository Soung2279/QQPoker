"""Third-round pot boosts and account-only credits through PokerKit and SQLite."""

import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

import pokerkit as pk

from hand import Hand, replay_investments
from hex_cards import HexHistory
from hex_rewards import stand_bonus
from store import Store


class RoundThreeRewardsTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(":memory:"))
        self.addCleanup(self.store.db.close)

    def deal(self, kind, stacks, cards=""):
        def shuffle(deck):
            top = pk.Card.clean(cards)
            deck.clear()
            deck.extend(top)
            deck.extend(c for c in pk.Deck.STANDARD if c not in top)

        players = []
        self.tokens = {}
        for amount in stacks:
            p, token = self.store.login(None)
            self.store.set_chips(p.id, p.stack, amount)
            p.stack = amount
            players.append(p)
            self.tokens[p.id] = token
        with patch("pokerkit.state.shuffle", shuffle):
            h = Hand(self.store.last_hand() + 1, players, players[-1], kind)
        h.begin()
        return h

    def check_saved(self, h, stacks, scores):
        phh, = self.store.db.execute("SELECT private_phh FROM hands WHERE id=?", (h.number,)).fetchone()
        replay = list(HexHistory.loads(phh))[-1]
        # PHH describes the original played pots, before any system credits.
        self.assertEqual(replay.payoffs, h.state.payoffs)
        self.assertEqual(replay_investments(phh), [r["invested"] for r in h.summary["results"]])
        for p, balance, score in zip(h.players, stacks, scores, strict=True):
            saved = self.store.find(self.tokens[p.id])
            for account in (p, saved):
                self.assertEqual((account.stack, account.score, account.counted_score),
                                 (balance, score, score if h.board else 0))
            history = self.store.history(p.id)[0]
            self.assertEqual(history["delta"], score)
            self.assertEqual(history["results"], h.summary["results"])
            self.assertEqual(history["awards"], h.summary["awards"])
            self.assertEqual(history["board"], h.board)

    def test_stand_pays_only_for_players_still_in_at_showdown(self):
        for count, reward in enumerate((200, 425, 650, 875, 1100, 1325, 1550, 1775, 2000), 2):
            with self.subTest(count=count):
                h = self.deal("stand", [1000] * 10)
                for _ in range(10 - count):
                    h.act("fold")
                while h.actor:
                    h.act("call")
                h.settle(self.store)
                self.assertEqual(stand_bonus(count), reward)
                self.assertEqual(sum(r.get("bonus", 0) for r in h.summary["results"]), reward)
                self.assertEqual(sum(p.score for p in h.players), reward)
                self.assertEqual(sum(p.stack for p in h.players), 10000 + reward)

    def test_stand_does_not_reward_a_walk_even_on_the_river(self):
        h = self.deal("stand", [1000, 1000])
        while len(h.board) < 5:
            h.act("call")
        h.act("raise", 900)
        h.act("fold")
        h.settle(self.store)
        self.assertEqual(stand_bonus(h.remaining), 0)
        self.assertTrue(all("bonus" not in r for r in h.summary["results"]))
        self.check_saved(h, [1020, 980], [20, -20])

    def test_stand_splits_after_boosting_odd_main_pot_and_leaves_side_pot_alone(self):
        h = self.deal("stand", [51, 102, 200], "AcAd AhAs KcKd 2s4d8h9cQs")
        h.act("raise", 200)
        h.act("call")
        h.act("call")
        h.settle(self.store)
        # Replace a 77/76 split with (153 + 425) / 2, not 77+213 and 76+212.
        short, middle, _ = h.players
        self.assertEqual(h.summary["awards"], [
            dict(pool=0, id=short.id, amount=289),
            dict(pool=0, id=middle.id, amount=289),
            dict(pool=1, id=middle.id, amount=102),
        ])
        self.assertEqual([r.get("bonus", 0) for r in h.summary["results"]], [212, 213, 0])
        self.check_saved(h, [289, 391, 98], [238, 289, -102])

    def test_duality_counts_only_cards_already_flipped_when_opponent_folds(self):
        for count, credits in [(0, [0, 0]), (3, [2500, 2000]), (4, [3000, 2000]), (5, [3500, 2000])]:
            with self.subTest(count=count):
                h = self.deal("duality", [1000] * 2, "AcAd KhKs 2d4h8c9sQs")
                while len(h.board) < count:
                    h.act("call")
                if count:
                    h.act("raise", 900)
                self.assertNotIn("dualReward", h.seat_view(h.players[0], h.players[0].id))
                h.act("fold")
                h.settle(self.store)
                self.assertEqual(len(h.board), count)
                self.assertEqual([r.get("dualReward", 0) for r in h.summary["results"]], credits)
                margin = 20 if count else 10
                self.check_saved(h, [1000 + margin + credits[0], 1000 - margin + credits[1]],
                                 [margin, -margin])

    def test_duality_split_and_multiple_pots_pay_each_winner_once(self):
        h = self.deal("duality", [51, 102, 200], "AcAd AhAs KcKd 2s4d8h9cQs")
        h.act("raise", 200)
        h.act("call")
        h.act("call")
        h.settle(self.store)
        self.assertEqual([a["amount"] for a in h.summary["awards"]], [77, 76, 102])
        for player, reward in zip(h.players, [3500, 3500, 2000], strict=True):
            self.assertEqual(h.seat_view(player, player.id)["dualReward"], reward)
        self.assertTrue(all("bonus" not in r for r in h.summary["results"]))
        self.check_saved(h, [3577, 3678, 2098], [26, 76, -102])

    def test_duality_black_cards_reward_a_side_winner_despite_net_loss(self):
        h = self.deal("duality", [90, 100, 150], "AhAd KhKd 7c6s 2s4c8s9cQs")
        h.act("raise", 150)
        h.act("call")
        h.act("call")
        h.settle(self.store)
        self.assertEqual([r.get("dualReward", 0) for r in h.summary["results"]], [2500, 2500, 0])
        self.assertEqual([p.wins for p in h.players], [1, 0, 0])
        self.check_saved(h, [2770, 2520, 50], [180, -80, -100])

    def test_duality_red_cards_include_preflop_fold_and_commit_only_once(self):
        h = self.deal("duality", [1000] * 3, "AcAs KcKs 7c6s 2h4d8h9dQd")
        h.act("fold")
        while h.actor:
            h.act("call")
        self.store.db.execute("PRAGMA query_only=ON")
        with self.assertRaises(sqlite3.Error):
            h.settle(self.store)
        self.assertIsNone(h.summary)
        self.assertEqual([p.stack for p in h.players], [1000] * 3)
        self.store.db.execute("PRAGMA query_only=OFF")
        h.settle(self.store)
        self.assertEqual([r["dualReward"] for r in h.summary["results"]], [5000] * 3)
        self.check_saved(h, [6020, 5980, 6000], [20, -20, 0])
