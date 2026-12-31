import unittest
from unittest.mock import patch

import pokerkit as pk

from hex_cards import HexCards, HexHistory, PrismHand, high_rank


GAME = pk.NoLimitTexasHoldem(tuple(pk.Automation), False, 0, (10, 20), 20, mode=pk.Mode.CASH_GAME)


def board(state):
    return list(map(repr, state.get_board_cards(0)))


class HexCardsTest(unittest.TestCase):
    def check_replay(self, deck):
        state = deck.state
        self.assertFalse(state.status)
        replay = list(HexHistory.loads(deck.phh()))[-1]
        self.assertFalse(replay.status)
        self.assertEqual(board(replay), board(state))
        self.assertEqual(replay.stacks, state.stacks)

    def test_basic_keeps_one_flop_and_all_betting_rounds(self):
        deck = HexCards("basic", GAME, [150, 150])
        deck.begin()
        s = deck.state
        expected = [deck.board5[deck.flop_index], *deck.board5[3:]]
        for street in range(4):
            self.assertEqual(s.street_index, street)
            self.assertEqual(board(s), expected[:street])
            s.check_or_call()
            s.check_or_call()
        self.assertEqual(len(deck.rank(0, board(s))[1]), 5)
        self.check_replay(deck)
        self.assertEqual(GAME.streets[1].board_dealing_count, 3)

    def test_full_table_refresh_never_reuses_reserved_or_discarded_cards(self):
        deck = HexCards("refresh", GAME, [100] * 10)
        for i in reversed(range(10)):
            deck.redraw(i)
        dealt = deck.board5 + [c for pair in deck.original + deck.cards for c in pair]
        self.assertEqual(len(set(dealt)), 45)
        with self.assertRaises(ValueError):
            deck.redraw(3)
        deck.begin()
        deck.state.complete_bet_or_raise_to(100)
        while deck.state.status:
            deck.state.check_or_call()
        self.assertEqual(board(deck.state), deck.board5)
        self.check_replay(deck)

    def test_blinds_all_in_do_not_skip_refresh(self):
        deck = HexCards("refresh", GAME, [4, 5])
        self.assertEqual(deck.state.stacks, [0, 0])
        self.assertEqual(board(deck.state), [])
        deck.redraw(0)
        deck.begin()
        dealt = [list(map(repr, op.cards)) for op in deck.state.operations if isinstance(op, pk.HoleDealing)]
        self.assertEqual(dealt, deck.cards)
        self.assertNotEqual(dealt[0], deck.original[0])
        self.assertEqual(dealt[1], deck.original[1])
        with self.assertRaises(ValueError):
            deck.redraw(1)
        self.check_replay(deck)

    def test_prism_keeps_originals_until_each_valid_choice(self):
        with patch("hex_cards.random.choice", side_effect=["Qh", "Ks"]) as draw:
            deck = HexCards("prism", GAME, [100, 100])
            original = [pair.copy() for pair in deck.cards]
            reserved = deck.board5.copy(), list(deck.state.deck_cards)
            self.assertEqual(deck.original, original)
            self.assertEqual(deck.indices, [None, None])
            for invalid in (-1, 2, False, True, 1.0, None, "0"):
                with self.subTest(invalid=invalid):
                    with self.assertRaises(ValueError):
                        deck.choose_prism(invalid, 0)
                    with self.assertRaises(ValueError):
                        deck.choose_prism(0, invalid)
            draw.assert_not_called()
            deck.choose_prism(1, 0)
            self.assertEqual(deck.cards, [original[0], ["Qh", original[1][1]]])
            self.assertEqual(deck.indices, [None, 0])
            for index in (0, 1):
                with self.assertRaises(ValueError):
                    deck.choose_prism(1, index)
            deck.choose_prism(0, 1)
            self.assertEqual(deck.cards, [[original[0][0], "Ks"], ["Qh", original[1][1]]])
            self.assertEqual(deck.original, original)
            self.assertEqual((deck.board5, list(deck.state.deck_cards)), reserved)
            deck.begin()
            self.assertEqual(draw.call_count, 2)
            with self.assertRaises(ValueError):
                deck.choose_prism(0, 0)
        with self.assertRaises(ValueError):
            HexCards("blade", GAME, [100, 100]).choose_prism(0, 1)
        deck.state.fold()
        self.check_replay(deck)

    def test_prism_timeout_fills_only_missing_choices_even_if_blinds_all_in(self):
        deck = HexCards("prism", GAME, [4, 5])
        self.assertEqual(deck.state.stacks, [0, 0])
        self.assertEqual(board(deck.state), [])
        with (patch("hex_cards.random.randrange", return_value=1) as choose,
              patch("hex_cards.random.choice", side_effect=["Jc", "Ad"])):
            deck.choose_prism(0, 0)
            deck.begin()
        choose.assert_called_once_with(2)
        self.assertEqual(deck.indices, [0, 1])
        self.assertEqual(deck.cards, [["Jc", deck.original[0][1]], [deck.original[1][0], "Ad"]])
        self.assertEqual(board(deck.state), deck.board5)
        history = HexHistory.loads(deck.phh())
        self.assertEqual(history.user_defined_fields["_extras"], "JcAd")
        replay = list(history)[-1]
        dealt = [list(map(repr, op.cards)) for op in replay.operations if isinstance(op, pk.HoleDealing)]
        self.assertEqual(dealt, deck.cards)
        self.check_replay(deck)

    def test_prism_duplicate_faces_in_all_in_and_side_pot(self):
        def rig(cards):
            # After replacement each player has the same extra Ah as the flop.
            top = pk.Card.clean("JdKh Qd3s 6d9h AhQh8h4h2c")
            cards.clear()
            cards.extend(top)
            cards.extend(c for c in pk.Deck.STANDARD if c not in top)

        with patch("pokerkit.state.shuffle", rig), patch("hex_cards.random.choice", return_value="Ah"):
            deck = HexCards("prism", GAME, [40, 100, 100])
            for i in range(3):
                deck.choose_prism(i, 0)
        deck.begin()
        s = deck.state
        s.complete_bet_or_raise_to(100)
        s.check_or_call()
        s.check_or_call()
        self.assertEqual(board(s), deck.board5)
        self.assertEqual(s.stacks, [120, 0, 120])  # Kh wins the main; 9h takes the side.
        self.assertEqual(deck.rank(0, board(s))[0], "同花")
        self.assertEqual(deck.rank(0, board(s))[1].count("Ah"), 2)
        self.check_replay(deck)
        self.assertEqual(GAME.hand_types, (pk.StandardHighHand,))

    def test_duplicate_ranks_use_the_best_standard_category(self):
        for cards, rank in (("AhAhAhKh9h", "同花"), ("AhAhAhKhKh", "葫芦"),
                            ("AhAhAhAhKh", "四条"), ("AhAhAhKsKd", "葫芦"),
                            ("AhAhKhKh5s", "两对"), ("AhAhKs7d6h", "一对"),
                            ("AhAhAhKs7c", "三条"), ("AhKhQhJhTh", "皇家同花顺")):
            with self.subTest(cards=cards):
                self.assertEqual(high_rank(cards[:4], cards[4:], PrismHand)[0], rank)
        rank, best = high_rank("AhAh", "AsAdAc8h3s", PrismHand)
        self.assertEqual(rank, "四条")
        self.assertIn("8h", best)
        self.assertGreater(PrismHand("AhAhJh9h4h"), PrismHand("AhKhJh9h4h"))
        self.assertLess(PrismHand("AhAhJh9h4h"), PrismHand("4h4c4s3h3d"))

    def test_blade_cards_match_the_later_flop_and_showdown(self):
        deck = HexCards("blade", GAME, [200, 200])
        exposed = [pair[j] for pair, j in zip(deck.cards, deck.indices, strict=True)]
        flop = deck.board5[deck.flop_index]
        deck.begin()
        s = deck.state
        self.assertEqual(board(s), [])
        s.check_or_call()
        s.check_or_call()
        self.assertEqual(board(s)[deck.flop_index], flop)
        s.complete_bet_or_raise_to(180)
        s.check_or_call()
        shown = {op.player_index: list(map(repr, op.hole_cards)) for op in s.operations
                 if isinstance(op, pk.HoleCardsShowingOrMucking)}
        for i, card in enumerate(exposed):
            self.assertEqual(shown[i][deck.indices[i]], card)
        self.check_replay(deck)
