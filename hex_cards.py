"""Per-hand card rules. PokerKit still controls betting, showdowns and pots."""

import random
from copy import copy
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations, product

import pokerkit as pk


LABELS = dict(zip(pk.Label, ("高牌", "一对", "两对", "三条", "顺子", "同花",
                            "葫芦", "四条", "同花顺"), strict=True))
PRISMS = tuple(repr(c) for c in pk.Deck.STANDARD if c.rank in "JQKA")


@dataclass(frozen=True, repr=False)
class _ExtraCard(pk.Card):
    # A second Ah must not consume the reserved Ah when PokerKit shows
    # and re-consumes a player's cards during a preflop all-in.
    owner: int


class _PrismLookup:
    """Extend standard five-card comparisons to flushes with repeated ranks."""

    rank_order = pk.RankOrder.STANDARD

    @staticmethod
    def has_entry(cards):
        # Five identical ranks do not define a new category. PokerKit will
        # still try all four-of-a-kind combinations with a real kicker.
        return len(cards) == 5 and any(c.rank != cards[0].rank for c in cards)

    @classmethod
    def get_entry(cls, cards):
        entry = pk.StandardHighHand.lookup.get_entry_or_none(cards)
        if entry is None:
            # Standard tables omit suited pairs/trips. A suited full house
            # or four of a kind would still outrank a flush.
            if len({c.rank for c in cards}) == 2:
                suit = pk.Suit.CLUB if cards[0].suit != pk.Suit.CLUB else pk.Suit.SPADE
                entry = pk.StandardHighHand.lookup.get_entry((pk.Card(cards[0].rank, suit), *cards[1:]))
            else:
                entry = pk.Entry(0, pk.Label.FLUSH)
        value = entry.index
        if entry.label == pk.Label.FLUSH:
            value = 0
            for rank in sorted((cls.rank_order.index(c.rank) for c in cards), reverse=True):
                value = value * 13 + rank
        # Give every category space for all five base-13 kicker digits.
        return pk.Entry(tuple(pk.Label).index(entry.label) * 13**5 + value, entry.label)


class PrismHand(pk.StandardHighHand):
    lookup = _PrismLookup()


class _UpgradedHand(PrismHand):
    """Change only hole suits. Repeated engine comparisons must never reroll."""

    @classmethod
    def options(cls, holes, board):
        choices = [cls.faces if c.rank == cls.target else (c,) for c in holes]
        best, pairs = None, []
        for pair in product(*choices):
            hand = PrismHand.from_game(pair, board)
            if best is None or hand > best:
                best, pairs = hand, [pair]
            elif hand == best:
                pairs.append(pair)
                # PHH shows the chosen suits. Keep those faces in its best
                # five instead of displaying a different equally good suit.
                if pair == holes:
                    best = hand
        return best, pairs

    @classmethod
    def from_game(cls, hole_cards, board_cards=()):
        return cls.options(pk.Card.clean(hole_cards), pk.Card.clean(board_cards))[0]


class _AceHand(_UpgradedHand):
    target = pk.Rank.ACE
    faces = pk.Card.clean("AcAdAhAs")


class _TwoHand(_UpgradedHand):
    target = pk.Rank.DEUCE
    faces = pk.Card.clean("2c2d2h2s")


class _LegacyKingHand(_UpgradedHand):
    target = pk.Rank.KING
    faces = pk.Card.clean("KcKdKhKs")


class _GiantHand(pk.StandardHighHand):
    @classmethod
    def from_game(cls, hole_cards, board_cards=()):
        holes, board = pk.Card.clean(hole_cards), pk.Card.clean(board_cards)
        # PokerKit also compares the visible board before anyone has shown.
        if len(holes) <= 2:
            return pk.StandardHighHand.from_game(holes, board)
        return max(pk.StandardHighHand.from_game(pair, board) for pair in combinations(holes, 2))


UPGRADES = {"ace": _AceHand, "two": _TwoHand}


def _per_deal(hand_type):
    # PokerKit repeats the same comparisons for every side pot. Allocate a
    # fresh evaluator per live deal or PHH replay, never a shared card cache.
    evaluate = lru_cache(maxsize=16)(hand_type.from_game)

    class DealHand(hand_type):
        @staticmethod
        def from_game(hole_cards, board_cards=()):
            return evaluate(pk.Card.clean(hole_cards), pk.Card.clean(board_cards))

    return DealHand


def high_rank(cards, board, hand_type=pk.StandardHighHand):
    high = hand_type.from_game("".join(cards), "".join(board))
    label = high.entry.label
    rank = LABELS[label]
    if label == pk.Label.STRAIGHT_FLUSH and {pk.Rank.TEN, pk.Rank.ACE} <= {c.rank for c in high.cards}:
        rank = "皇家同花顺"
    return rank, list(map(repr, high.cards))


def _configure(game, kind):
    if kind == "basic":
        pre, flop, turn, river = game.streets
        game.streets = pre, replace(flop, board_dealing_count=1), turn, river
    elif kind == "prism":
        game.hand_types = (PrismHand,)
    elif kind in UPGRADES:
        game.hand_types = (_per_deal(UPGRADES[kind]),)
    elif kind == "giant":
        pre, *rest = game.streets
        game.streets = (replace(pre, hole_dealing_statuses=(False,) * 3), *rest)
        game.hand_types = (_per_deal(_GiantHand),)
    return game


class HexHistory(pk.HandHistory):
    """Replay PHH using its optional QQPoker rules, also accepting ordinary PHH."""

    def create_game(self):
        kind = self.user_defined_fields.get("_hex")
        game = _configure(super().create_game(), kind)
        if kind == "king":  # Old hands keep the rules in force when dealt.
            game.hand_types = (_per_deal(_LegacyKingHand),)
        return game

    def create_state(self):
        state = super().create_state()
        # PHH identifies cards by face only. Allow explicit deals and
        # re-shows of duplicate faces without consuming the public original.
        extras = self.user_defined_fields.get("_extras", "")
        state.deck_cards.extend(pk.Card.clean(extras) * 2)
        return state


class HexCards:
    """Reserve cards before activating PokerKit's first betting round."""

    def __init__(self, kind, game, stacks):
        self.kind = kind
        self.game = _configure(copy(game), kind)
        # Stop after blinds even when every player is all-in: they still
        # get their refresh window before any board or showdown is run.
        self.game.automations = tuple(a for a in game.automations if a != pk.Automation.HOLE_DEALING)
        self.state = self.game(stacks, len(stacks))
        if kind == "science":
            ranks = random.choice(("23456789T", "JQKA"))
            deck = self.state.deck_cards
            selected = random.sample([c for c in deck if c.rank in ranks], 5)
            for card in selected:
                deck.remove(card)
            self.board5 = list(map(repr, selected))
        self.cards = [self._draw(2) for _ in stacks]
        self.original = [pair.copy() for pair in self.cards]
        if kind != "science":
            self.board5 = self._draw(5)
        if kind == "giant":
            for pair in self.cards:
                pair.extend(self._draw(1))
        self.flop_index = random.randrange(3) if kind in ("basic", "blade") else None
        self.indices = [random.randrange(2) for _ in stacks] if kind == "blade" else []
        if kind == "prism":
            self.indices = [None] * len(stacks)
        self.redrawn = set()
        self.started = False
        self.resolved = False

    def _draw(self, count):
        return [repr(self.state.deck_cards.popleft()) for _ in range(count)]

    def redraw(self, index):
        if (self.kind != "refresh" or self.started or index in self.redrawn
                or not 0 <= index < len(self.cards)):
            raise ValueError("本手无法再次刷新")
        self.cards[index][:] = self._draw(2)
        self.redrawn.add(index)

    def choose_prism(self, player_index, index):
        if (self.kind != "prism" or self.started or type(player_index) is not int
                or not 0 <= player_index < len(self.indices) or self.indices[player_index] is not None
                or type(index) is not int or index not in (0, 1)):
            raise ValueError("本手无法选择这张手牌进行质变")
        self.cards[player_index][index] = random.choice(PRISMS)
        self.indices[player_index] = index

    def begin(self):
        if self.started:
            raise RuntimeError("Hand already started")
        if self.kind == "prism":
            for i, choice in enumerate(self.indices):
                if choice is None:
                    self.choose_prism(i, random.randrange(2))
        self.started = True
        deck = self.state.deck_cards
        flop = [self.board5[self.flop_index]] if self.kind == "basic" else self.board5[:3]
        # Keep the three regular burns. All are from the unused deck, after
        # refresh choices, and never replace any of the reserved board.
        burns = self._draw(3)
        runout = [burns[0], *flop, burns[1], self.board5[3], burns[2], self.board5[4]]
        deck.extendleft(reversed(pk.Card.clean("".join(runout))))
        for i, pair in enumerate(self.cards):
            cards = list(pk.Card.parse(*pair))
            if self.kind == "prism":
                j = self.indices[i]
                cards[j] = _ExtraCard(cards[j].rank, cards[j].suit, i)
            deck.extend(cards)
            self.state.deal_hole(cards, i)

    def resolve(self):
        """Freeze one random best suit assignment per showdown, never on a fold."""
        if self.kind not in UPGRADES or self.resolved or self.state.status:
            return
        board = tuple(self.state.get_board_cards(0))
        if len(board) != 5:
            return
        upgrade = UPGRADES[self.kind]
        for op in self.state.operations:
            if isinstance(op, pk.HoleCardsShowingOrMucking):
                cards = self.cards[op.player_index]
                if any(c[0] == upgrade.target for c in cards):
                    _, pairs = upgrade.options(pk.Card.clean("".join(cards)), board)
                    cards[:] = map(repr, random.choice(pairs))
        self.resolved = True

    def rank(self, index, board):
        self.resolve()
        hand_type = PrismHand if self.resolved else self.game.hand_types[0]
        return high_rank(self.cards[index], board, hand_type)

    def phh(self):
        extras = {}
        state = self.state
        if self.kind == "prism" and self.started:
            extras["_extras"] = "".join(self.cards[i][j] for i, j in enumerate(self.indices))
        self.resolve()
        if self.resolved and self.cards != self.original:
            # Keep the physical deal in PHH, but show the exact faces chosen
            # at showdown, even when they coincide with a board/other card.
            state = copy(self.state)
            state.operations = [
                replace(op, hole_cards=pk.Card.clean("".join(self.cards[op.player_index])))
                if isinstance(op, pk.HoleCardsShowingOrMucking) and op.hole_cards else op
                for op in state.operations
            ]
            extras["_extras"] = "".join(c for pair, original in zip(self.cards, self.original)
                                        for c, old in zip(pair, original) if c != old)
        return HexHistory.from_game_state(self.game, state, _hex=self.kind, **extras).dumps()
