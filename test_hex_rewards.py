import unittest
from pathlib import Path
from unittest.mock import call, patch

from hand import Hand
from hex_rewards import lone_bonus, mage_refund
from store import DAILY_REFILLS, Store


class RewardTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(":memory:"))
        self.addCleanup(self.store.db.close)

    def test_mage_chance_endpoints_and_rounding(self):
        with (patch("hex_rewards.random.random", side_effect=[.5, .499, 0, .1]) as chance,
              patch("hex_rewards.random.randint", side_effect=[15, 30, 29]) as percent):
            self.assertEqual(mage_refund(0), 0)
            chance.assert_not_called()
            self.assertEqual(mage_refund(1000), 0)
            percent.assert_not_called()
            self.assertEqual(mage_refund(1000), 150)
            self.assertEqual(mage_refund(1000), 300)
            self.assertEqual(mage_refund(11), 3)
            self.assertEqual(percent.call_args_list, [call(15, 30)] * 3)

    def test_credit_pays_debt_without_score_or_refill_and_rejects_stale_balance(self):
        a, token = self.store.login(None)
        b, _ = self.store.login(None)
        self.store.tip(a, b, 1150)
        stale = self.store.find(token)
        self.store.refund(a, 100)
        self.assertEqual((a.stack, a.score), (-50, 0))
        with self.assertRaisesRegex(ValueError, "余额已变化"):
            self.store.refund(stale, 100)
        self.assertEqual(stale.stack, -150)
        self.store.refund(a, 80)
        saved = self.store.find(token)
        self.assertEqual((saved.stack, saved.score, saved.tip_net), (30, 0, -1150))
        self.assertEqual(self.store.refills_left(a, 0), DAILY_REFILLS)

    def test_mage_only_new_bets_including_final_call_and_unchanged_buy_in(self):
        a, ta = self.store.login(None)
        b, tb = self.store.login(None)
        with (patch("hand.mage_refund", wraps=mage_refund) as roll,
              patch("hex_rewards.random.random", return_value=.25),
              patch("hex_rewards.random.randint", side_effect=[20, 30, 30, 30, 20])):
            h = Hand(1, [a, b], a, hex_id="mage")
            h.begin()
            with self.assertRaises(ValueError):
                h.act("raise", 21, store=self.store)
            roll.assert_not_called()
            h.act("raise", 100, store=self.store)
            self.assertEqual(self.store.find(ta).stack, 1018)
            view = h.seat_view(a, a.id)
            self.assertEqual((view["stack"], view["available"], view["handLimit"]), (918, 900, 1000))
            self.assertEqual(view["refund"]["amount"], 18)
            h.act("raise", 250, store=self.store)
            h.act("call", store=self.store)
            h.act("call", store=self.store)  # free check
            self.assertEqual(h.legal()["max"], 750)
            h.act("raise", 750, store=self.store)
            h.act("call", store=self.store)
            self.assertEqual(roll.call_args_list, [call(n) for n in (90, 230, 150, 750, 750)])
            h.settle(self.store)
        # A gets 20% of 90, 30% of 150 and 30% of 750. B gets 30% of 230 and 20% of 750.
        for player, token, credit in [(a, ta, 288), (b, tb, 219)]:
            delta = h.state.payoffs[h.players.index(player)]
            saved = self.store.find(token)
            self.assertEqual((saved.stack, saved.score, saved.counted_score, saved.tip_net),
                             (1000 + delta + credit, delta, delta, 0))
            history = self.store.history(player.id)[0]
            row = next(r for r in history["results"] if r["id"] == player.id)
            self.assertEqual((row["refund"], history["delta"], row["invested"]), (credit, delta, 1000))

    def test_mage_uncalled_all_in_keeps_only_the_single_immediate_refund(self):
        players = [self.store.login(None)[0] for _ in range(6)]
        h = Hand(1, players, players[-1], hex_id="mage")
        h.begin()
        raiser = h.actor
        with (patch("hex_rewards.random.random", return_value=.25),
              patch("hex_rewards.random.randint", return_value=30)):
            h.act("raise", 1000, store=self.store)
        self.assertEqual(raiser.stack, 1300)
        while h.actor:
            h.act("fold", store=self.store)
        h.settle(self.store)
        # Only 20 was matched, but the immediate reward used the full action.
        result = next(r for r in self.store.history(raiser.id)[0]["results"] if r["id"] == raiser.id)
        self.assertEqual((result["invested"], result["refund"], result["delta"]), (20, 300, 30))
        self.assertEqual((raiser.stack, sum(p.stack for p in players)), (1330, 6300))

    def test_lone_scales_from_heads_up_to_full_table(self):
        for contenders, expected in enumerate(range(9400, 4999, -550), start=2):
            with self.subTest(contenders=contenders):
                awards = [dict(id=3, pool=0, amount=5000)]
                bonus = lone_bonus(awards, contenders)
                self.assertEqual(awards[0]["amount"], expected)
                self.assertEqual(bonus.get(3, 0), expected - 5000)

    def test_refund_write_failure_leaves_final_call_retryable(self):
        a, _ = self.store.login(None)
        b, _ = self.store.login(None)
        h = Hand(1, [a, b], a, hex_id="mage")
        h.begin()
        with patch("hand.mage_refund", side_effect=[0, 294, 294]):
            h.act("raise", 1000, store=self.store)
            version = h.version
            self.store.db.execute("PRAGMA query_only=ON")
            with self.assertRaisesRegex(ValueError, "下注未提交"):
                h.act("call", store=self.store)
            self.assertEqual((h.actor, h.version, b.stack), (b, version, 1000))
            self.store.db.execute("PRAGMA query_only=OFF")
            h.act("call", store=self.store)
        h.settle(self.store)
        self.assertEqual(a.stack + b.stack, 2294)
        self.assertEqual(a.score + b.score, 0)

    def test_lone_boosts_whole_pool_before_splitting_and_accumulates_side_pot(self):
        awards = [dict(id=9, pool=0, amount=53), dict(id=1, pool=0, amount=53),
                  dict(id=9, pool=1, amount=35)]
        bonus = lone_bonus(awards, 3)
        # floor(106 * 1.77) = 187. The first winner by seat order gets the odd chip.
        self.assertEqual([w["amount"] for w in awards], [94, 93, 61])
        self.assertEqual(bonus, {9: 67, 1: 40})

    def test_lone_won_by_fold_never_boosts(self):
        a, _ = self.store.login(None)
        b, _ = self.store.login(None)
        h = Hand(1, [a, b], a, hex_id="lone")
        h.begin()
        h.act("fold", store=self.store)
        self.assertEqual(h.hex_view()["lonePercent"], 0)
        h.settle(self.store)
        self.assertEqual((a.stack, b.stack, a.score, b.score), (990, 1010, -10, 10))

    def test_lone_counts_showdown_contenders_not_original_seats_or_winners(self):
        players = [self.store.login(None)[0] for _ in range(3)]
        h = Hand(1, players, players[0], hex_id="lone")
        h.begin()
        self.assertIs(type(h.hex_view()["lonePercent"]), int)
        self.assertEqual(h.hex_view()["lonePercent"], 77)
        h.act("fold", store=self.store)
        self.assertEqual(h.hex_view()["remaining"], 2)
        self.assertEqual(h.hex_view()["lonePercent"], 88)
        while h.actor:
            h.act("call", store=self.store)
        h.settle(self.store)
        self.assertEqual(sum(w["amount"] for w in h.summary["awards"]), 75)
        self.assertEqual(sum(p.score for p in players), 35)
        self.assertEqual(players[0].score, 0)

    def test_lone_three_all_ins_boost_main_and_side_pots_but_not_uncalled_chips(self):
        accounts = [self.store.login(None) for _ in range(3)]
        players = [p for p, _ in accounts]
        balances = [200, 50, 100]
        for p, balance in zip(players, balances):
            self.store.set_chips(p.id, p.stack, balance)
            p.stack = balance
        h = Hand(1, players, players[0], hex_id="lone")
        h.begin()
        h.act("raise", 200, store=self.store)
        h.act("call", store=self.store)
        h.act("call", store=self.store)
        h.settle(self.store)
        totals = [sum(w["amount"] for w in h.summary["awards"] if w["pool"] == i) for i in [0, 1]]
        self.assertEqual(totals, [265, 177])
        self.assertEqual(sum(p.stack for p in players), 542)
        self.assertEqual(sum(p.score for p in players), 192)
        for (p, token), start in zip(accounts, balances):
            history = self.store.history(p.id)[0]
            result = next(r for r in history["results"] if r["id"] == p.id)
            delta = h.state.payoffs[h.players.index(p)] + result.get("bonus", 0)
            saved = self.store.find(token)
            self.assertEqual((saved.score, saved.counted_score, history["delta"]), (delta,) * 3)
            self.assertEqual((p.stack, saved.stack), (start + delta,) * 2)
