import unittest
from unittest.mock import patch

import pokerkit as pk

from hex_cards import HexCards, HexHistory


GAME = pk.NoLimitTexasHoldem(tuple(pk.Automation), False, 0, (10, 20), 20, mode=pk.Mode.CASH_GAME)


def deal(kind, prefix, stacks=(100, 100)):
    def rig(deck):
        cards = pk.Card.clean(prefix)
        assert len(set(cards)) == len(cards)
        deck.clear()
        deck.extend(cards)
        deck.extend(c for c in pk.Deck.STANDARD if c not in cards)

    with patch("pokerkit.state.shuffle", rig):
        deck = HexCards(kind, GAME, stacks)
    deck.begin()
    return deck


def all_in(deck):
    state = deck.state
    state.complete_bet_or_raise_to(100)
    while state.status:
        state.check_or_call()
    deck.resolve()


class RoundTwoCardsTest(unittest.TestCase):
    def check_replay(self, deck):
        history = HexHistory.loads(deck.phh())
        replay = list(history)[-1]
        self.assertFalse(replay.status)
        self.assertEqual(replay.stacks, deck.state.stacks)
        self.assertEqual(list(map(repr, replay.get_board_cards(0))), deck.board5)
        for op in replay.operations:
            if isinstance(op, pk.HoleCardsShowingOrMucking) and op.hole_cards:
                self.assertEqual(list(map(repr, op.hole_cards)), deck.cards[op.player_index])
                high = replay.get_hand(op.player_index, 0, 0)
                if high:
                    self.assertEqual(list(map(repr, high.cards)), deck.rank(op.player_index, deck.board5)[1])

    def test_science_reserves_five_from_one_group_before_holes(self):
        for ranks in ("23456789T", "JQKA"):
            with (self.subTest(ranks=ranks), patch("hex_cards.random.choice", return_value=ranks),
                  patch("hex_cards.random.sample", side_effect=lambda cards, n: cards[:n])):
                deck = deal("science", "Ac2cKd3sQh4cJc5hAsTd")
                expected = ["2c", "3s", "4c", "5h", "Td"] if ranks[0] == "2" else ["Ac", "Kd", "Qh", "Jc", "As"]
                self.assertEqual(deck.board5, expected)
                self.assertTrue(all(c[0] not in ranks for pair in deck.cards for c in pair))
            all_in(deck)
            self.check_replay(deck)

    def test_upgrade_changes_the_winner_and_not_the_original_deal(self):
        for kind, rank, other in (("ace", "A", "K"), ("king", "K", "A")):
            with self.subTest(kind=kind):
                deck = deal(kind, f"{rank}c2s 9h8h {other}hQhJhTh3c")
                deck.resolve()
                self.assertEqual(deck.cards[0], [rank + "c", "2s"])
                all_in(deck)
                self.assertEqual(deck.state.stacks, [200, 0])
                self.assertEqual(deck.cards[0], [rank + "h", "2s"])
                self.assertEqual(deck.original[0], [rank + "c", "2s"])
                self.assertEqual(deck.rank(0, deck.board5)[0], "皇家同花顺")
                self.check_replay(deck)

    def test_upgrade_never_changes_public_suit(self):
        for kind, rank, other, label in (("ace", "A", "K", "同花顺"), ("king", "K", "A", "同花")):
            with self.subTest(kind=kind):
                deck = deal(kind, f"Th9h 3s3d {rank}c{other}hQhJh8d")
                all_in(deck)
                self.assertEqual(deck.rank(0, deck.board5)[0], label)
                self.check_replay(deck)

    def test_both_upgraded_holes_can_make_the_same_suited_face(self):
        for kind, rank, other in (("ace", "A", "K"), ("king", "K", "A")):
            with self.subTest(kind=kind):
                deck = deal(kind, f"{rank}c{rank}d Jh9h {other}hQh8h4s3c")
                all_in(deck)
                self.assertEqual(deck.cards[0], [rank + "h"] * 2)
                self.assertEqual(deck.rank(0, deck.board5)[0], "同花")
                self.assertEqual(deck.state.stacks, [200, 0])
                self.check_replay(deck)

    def test_upgrade_matches_a_board_face_without_consuming_it_or_altering_side_pot(self):
        deck = deal("ace", "AcQh 9h8h 4d4c AhKhJh6h2d", (40, 100, 100))
        all_in(deck)
        self.assertEqual(deck.state.stacks, [120, 120, 0])
        self.assertEqual(deck.rank(0, deck.board5)[1].count("Ah"), 2)
        self.check_replay(deck)

    def test_equally_strong_choices_are_randomized_only_once_at_showdown(self):
        deck = deal("ace", "Ac2h 9d8d QdJh7s3s2s")
        with patch("hex_cards.random.choice", side_effect=lambda choices: choices[-1]) as choose:
            all_in(deck)
            for _ in range(2):
                deck.resolve()
                self.assertEqual(deck.cards[0][0], "As")
                self.assertEqual(deck.rank(0, deck.board5)[0], "一对")
                deck.phh()
            self.assertEqual(choose.call_count, 1)
            self.assertEqual(len(choose.call_args.args[0]), 4)
        self.check_replay(deck)

    def test_identical_deals_resolve_independently_and_replay_their_own_suits(self):
        prefix = "Ac2h 9d8d QdJh7s3s2s"
        first, second = deal("ace", prefix), deal("ace", prefix)
        for deck, index in ((first, 1), (second, 3)):
            with patch("hex_cards.random.choice", side_effect=lambda choices: choices[index]):
                all_in(deck)
        self.assertEqual(first.cards[0], ["Ad", "2h"])
        self.assertEqual(second.cards[0], ["As", "2h"])
        for deck in (second, first):
            fields = HexHistory.loads(deck.phh()).user_defined_fields
            self.assertEqual(fields, {"_hex": "ace", "_extras": deck.cards[0][0]})
            self.check_replay(deck)

    def test_fold_does_not_resolve_against_an_unseen_board(self):
        deck = deal("king", "Kc2h 9h8d AhQhJhTh3c")
        deck.state.fold()
        deck.resolve()
        self.assertEqual(deck.cards, deck.original)
        self.assertEqual(list(deck.state.get_board_cards(0)), [])
        self.assertEqual(list(HexHistory.loads(deck.phh()))[-1].stacks, deck.state.stacks)

    def test_giant_extra_card_can_help_but_never_all_three_holes_at_once(self):
        cases = (
            ("AcAd KsKc Kh9d8c3h2s AhQh", "一对", [0, 200]),
            ("Ac2d KcKd AdKhQd4c8s Ah2c", "三条", [200, 0]),
            ("Ac2d KcKd KhQhJhThAh 9s2c", "皇家同花顺", [100, 100]),
        )
        for prefix, rank, stacks in cases:
            with self.subTest(prefix=prefix):
                deck = deal("giant", prefix)
                self.assertEqual(deck.cards[0][2], prefix.split()[-1][:2])
                all_in(deck)
                self.assertEqual(deck.state.stacks, stacks)
                self.assertEqual(deck.rank(0, deck.board5)[0], rank)
                self.check_replay(deck)
        self.assertEqual(GAME.streets[0].hole_dealing_statuses, (False, False))
        self.assertEqual(GAME.hand_types, (pk.StandardHighHand,))

    def test_two_to_ten_seats_use_one_physical_deck_even_with_short_blinds(self):
        for kind in ("science", "ace", "king", "giant"):
            for n in range(2, 11):
                with self.subTest(kind=kind, players=n):
                    deck = HexCards(kind, GAME, [4, 5] + [100] * (n - 2))
                    dealt = deck.board5 + [c for pair in deck.cards for c in pair]
                    self.assertEqual(len(set(dealt)), 5 + n * (3 if kind == "giant" else 2))
                    self.assertFalse(set(dealt).intersection(map(repr, deck.state.deck_cards)))
                    deck.begin()
                    while deck.state.status:
                        deck.state.check_or_call()
                    deck.resolve()
                    self.assertEqual(sum(deck.state.payoffs), 0)
                    self.check_replay(deck)
