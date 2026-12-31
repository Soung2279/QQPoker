"""Per-hand card rules. PokerKit still controls betting, showdowns and pots."""

import random
from copy import copy
from dataclasses import dataclass, replace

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
    return game


class HexHistory(pk.HandHistory):
    """Replay PHH using its optional QQPoker rules, also accepting ordinary PHH."""

    def create_game(self):
        return _configure(super().create_game(), self.user_defined_fields.get("_hex"))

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
        self.cards = [self._draw(2) for _ in stacks]
        self.original = [pair.copy() for pair in self.cards]
        self.board5 = self._draw(5)
        self.flop_index = random.randrange(3) if kind in ("basic", "blade") else None
        self.indices = [random.randrange(2) for _ in stacks] if kind in ("prism", "blade") else []
        if kind == "prism":
            for i, j in enumerate(self.indices):
                self.cards[i][j] = random.choice(PRISMS)
        self.redrawn = set()
        self.started = False

    def _draw(self, count):
        return [repr(self.state.deck_cards.popleft()) for _ in range(count)]

    def redraw(self, index):
        if (self.kind != "refresh" or self.started or index in self.redrawn
                or not 0 <= index < len(self.cards)):
            raise ValueError("本手无法再次刷新")
        self.cards[index][:] = self._draw(2)
        self.redrawn.add(index)

    def begin(self):
        if self.started:
            raise RuntimeError("Hand already started")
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

    def rank(self, index, board):
        return high_rank(self.cards[index], board, self.game.hand_types[0])

    def phh(self):
        extras = {}
        if self.kind == "prism":
            extras["_extras"] = "".join(self.cards[i][j] for i, j in enumerate(self.indices))
        return HexHistory.from_game_state(self.game, self.state, _hex=self.kind, **extras).dumps()
