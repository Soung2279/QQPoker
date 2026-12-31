import unittest
from unittest.mock import patch

import pokerkit as pk

from hex_cards import HexCards, HexHistory, PrismHand, high_rank


GAME = pk.NoLimitTexasHoldem(tuple(pk.Automation), False, 0, (10, 20), 20, mode=pk.Mode.CASH_GAME)


def deal(kind, stacks, prefix=""):
    def rig(deck):
        cards = pk.Card.clean(prefix)
        assert len(set(cards)) == len(cards)
        deck.clear()
        deck.extend(cards)
        deck.extend(c for c in pk.Deck.STANDARD if c not in cards)

    if prefix:
        with patch("pokerkit.state.shuffle", rig):
            deck = HexCards(kind, GAME, stacks)
    else:
        deck = HexCards(kind, GAME, stacks)
    deck.begin()
    return deck


def check_down(deck):
    while deck.state.actor_index is not None:
        deck.state.check_or_call()


def board(state):
    return list(map(repr, state.get_board_cards(0)))


class RoundThreeCardsTest(unittest.TestCase):
    def check_replay(self, deck):
        self.assertFalse(deck.state.status)
        replay = list(HexHistory.loads(deck.phh()))[-1]
        self.assertFalse(replay.status)
        self.assertEqual(replay.stacks, deck.state.stacks)
        self.assertEqual(board(replay), board(deck.state))
        self.assertEqual([list(map(repr, op.cards)) for op in replay.operations
                          if isinstance(op, pk.HoleDealing)], deck.cards)
        # Unrecorded burn faces all replay as the same "??" placeholder.
        self.assertEqual(sum(isinstance(op, pk.CardBurning) for op in replay.operations),
                         len(deck.state.burn_cards))

    def test_fate_waits_before_first_burn_and_resumes_each_betting_street(self):
        deck = deal("fate", [150, 150])
        s = deck.state
        self.assertFalse(deck.fate_pending)
        with self.assertRaises(ValueError):
            deck.finish_fate(4000)
        s.check_or_call()
        self.assertFalse(deck.fate_pending)
        s.check_or_call()
        self.assertTrue(deck.fate_pending)
        self.assertTrue(s.status)
        self.assertIsNone(s.actor_index)
        self.assertEqual((deck.board5, board(s), s.burn_cards), ([], [], []))
        self.assertEqual(s.total_pot_amount, 40)
        for invalid in (-1, True, 4000.0, "500", None):
            with self.assertRaises(ValueError):
                deck.finish_fate(invalid)
            self.assertTrue(deck.fate_pending)
        deck.finish_fate(500)
        self.assertFalse(deck.fate_pending)
        with self.assertRaises(ValueError):
            deck.finish_fate(4000)
        self.assertEqual(s.total_pot_amount, 40)
        self.assertEqual(s.stacks, [130, 130])
        for street in (1, 2, 3):
            self.assertEqual(s.street_index, street)
            self.assertEqual(len(s.burn_cards), street)
            self.assertEqual(board(s), deck.board5[:street + 2])
            self.assertEqual(s.actor_index, 0)
            s.check_or_call()
            s.check_or_call()
            self.assertFalse(deck.fate_pending)
        self.check_replay(deck)

    def test_fate_preflop_fold_never_draws_a_board(self):
        deck = deal("fate", [100, 100])
        deck.state.fold()
        self.assertFalse(deck.fate_pending)
        self.assertEqual((deck.board5, deck.state.burn_cards), ([], []))
        with self.assertRaises(ValueError):
            deck.finish_fate(0)
        self.check_replay(deck)

    def test_fate_tiers_apply_only_to_the_flop_even_with_blinds_all_in(self):
        for total in (0, 499, 500, 999, 1000, 1999, 2000, 3999, 4000):
            with self.subTest(total=total):
                deck = deal("fate", [4, 5])
                self.assertTrue(deck.fate_pending)
                self.assertEqual(deck.state.burn_cards, [])
                deck.finish_fate(total)
                self.assertEqual(board(deck.state), deck.board5)
                self.assertEqual(len(set(deck.board5)), 5)
                self.assertEqual(len(deck.state.burn_cards), 3)
                ranks = [c[0] for c in deck.board5[:3]]
                suits = {c[1] for c in deck.board5[:3]}
                if total >= 4000:
                    self.assertEqual((len(set(ranks)), len(suits)), (1, 3))
                elif total >= 2000:
                    self.assertEqual((len(set(ranks)), len(suits)), (3, 1))
                elif total >= 1000:
                    self.assertEqual(len(set(ranks)), 2)
                    self.assertGreater(len(suits), 1)
                elif total >= 500:
                    self.assertEqual(len(set(ranks)), 3)
                    self.assertEqual(sum(r in "JQKA" for r in ranks), 2)
                    self.assertGreater(len(suits), 1)
                self.check_replay(deck)

    def test_fate_independent_deck_can_match_holes_and_burn_in_an_all_in_side_pot(self):
        deck = deal("fate", [40, 100, 100], "AhKh 9h8h 4d4c Qh2c3c")
        s = deck.state
        s.complete_bet_or_raise_to(100)
        check_down(deck)
        self.assertTrue(deck.fate_pending)
        with patch("hex_cards.random.sample", return_value=["Ah", "Qh", "Jh", "6c", "7d"]):
            deck.finish_fate(0)
        self.assertEqual(board(s), ["Ah", "Qh", "Jh", "6c", "7d"])
        self.assertEqual(list(map(repr, s.burn_cards)), ["Qh", "2c", "3c"])
        self.assertEqual(deck.rank(0, deck.board5)[1].count("Ah"), 2)
        self.assertEqual(s.stacks, [120, 120, 0])
        self.check_replay(deck)

    def test_fate_fold_after_flop_does_not_record_unrevealed_turn_or_river(self):
        deck = deal("fate", [100, 100])
        check_down(deck)
        deck.finish_fate(2000)
        deck.state.complete_bet_or_raise_to(60)
        deck.state.fold()
        self.assertEqual(board(deck.state), deck.board5[:3])
        history = HexHistory.loads(deck.phh())
        self.assertEqual(history.user_defined_fields["_extras"], "".join(deck.board5[:3]))
        self.check_replay(deck)

    def test_color_restriction_applies_to_holes_and_board_without_duplicates(self):
        for n in range(2, 11):
            for kind, suits in (("numbers", "cs"), ("faces", "dh")):
                with self.subTest(kind=kind, seats=n):
                    deck = deal(kind, [100] * n)
                    codes = [c for pair in deck.cards for c in pair] + deck.board5
                    self.assertEqual(len(codes), n * 2 + 5)
                    self.assertTrue(all(c[1] in suits for c in codes))
                    self.assertEqual(len(set(codes)), len(codes))
                    if n == 10:
                        self.assertEqual({c[0] for c in codes}, set("23456789TJQKA"))
                    deck.state.complete_bet_or_raise_to(100)
                    check_down(deck)
                    self.assertFalse(deck.fate_pending)
                    self.assertEqual(board(deck.state), deck.board5)
                    self.assertEqual(len(deck.state.burn_cards), 3)
                    fields = HexHistory.loads(deck.phh()).user_defined_fields
                    self.assertNotIn("_extras", fields)
                    self.check_replay(deck)

    def test_legacy_faces_replays_seven_equal_ranks_without_a_kicker(self):
        history = HexHistory.loads("""
variant = 'NT'
ante_trimming_status = false
antes = [0, 0, 0, 0, 0, 0, 0]
blinds_or_straddles = [10, 20, 0, 0, 0, 0, 0]
min_bet = 20
starting_stacks = [100, 100, 100, 100, 100, 100, 100]
actions = [
    'd dh p1 AcAd', 'd dh p2 JcJd', 'd dh p3 JhJs', 'd dh p4 QcQd',
    'd dh p5 QhQs', 'd dh p6 KcKd', 'd dh p7 KhKs', 'p3 cbr 100',
    'p4 cc', 'p5 cc', 'p6 cc', 'p7 cc', 'p1 cc', 'p2 cc', 'p3 sm JhJs',
    'p4 sm QcQd', 'p5 sm QhQs', 'p6 sm KcKd', 'p7 sm KhKs', 'p1 sm AcAd',
    'p2 sm JcJd', 'd db AhAsAc', 'd db Ad', 'd db Ah'
]
_hex = 'faces'
_extras = 'AcAdAh'
""")
        state = list(history)[-1]
        self.assertEqual(high_rank([], board(state), PrismHand)[0], "四条")
        self.assertEqual(state.stacks, [0, 0, 0, 0, 0, 350, 350])
        self.assertLess(PrismHand("KcKdKhKsAs"), PrismHand("AcAdAhAsAc"))
        self.assertLess(PrismHand("AcAdAhAsAc"), PrismHand("AcAdAhAs2c"))
