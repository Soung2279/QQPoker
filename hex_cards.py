"""Per-hand card rules. PokerKit still controls betting, showdowns and pots."""

import random
from copy import copy
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations, product

import pokerkit as pk


LABELS = dict(zip(pk.Label, ("高牌", "一对", "两对", "三条", "顺子", "同花",
                            "葫芦", "四条", "同花顺"), strict=True))
FATE_TARGETS = (500, 1000, 2000, 4000)
NUMBERS, FACES, SUITS = "23456789T", "JQKA", "cdhs"
RANKS = NUMBERS + FACES
MIXED_SUITS = tuple(s for s in product(SUITS, repeat=3) if len(set(s)) > 1)
STANDARD = tuple(map(repr, pk.Deck.STANDARD))
PRISMS = tuple(c for c in STANDARD if c[0] in FACES)


def _fate_board(total):
    """Draw a constrained flop, then an unrestricted turn and river from the same extra deck."""
    high, pair, flush, trips = FATE_TARGETS
    if total < high:
        return random.sample(STANDARD, 5)
    if total >= trips:
        ranks = [random.choice(RANKS)] * 3
        suits = random.sample(SUITS, 3)
    elif total >= flush:
        ranks = random.sample(RANKS, 3)
        suits = [random.choice(SUITS)] * 3
    elif total >= pair:
        repeated, single = random.sample(RANKS, 2)
        ranks = [repeated, repeated, single]
        suits = random.sample(SUITS, 2) + [random.choice(SUITS)]
    else:
        # Two out of four distinct faces gives each an exact 50% chance.
        ranks = random.sample(FACES, 2) + [random.choice(NUMBERS)]
        suits = random.choice(MIXED_SUITS)
    flop = [r + s for r, s in zip(ranks, suits, strict=True)]
    random.shuffle(flop)
    return flop + random.sample([c for c in STANDARD if c not in flop], 2)


@dataclass(frozen=True, repr=False)
class _ExtraCard(pk.Card):
    # A second Ah must not consume the reserved Ah when PokerKit shows
    # and re-consumes a player's cards during a preflop all-in.
    slot: int


class _PrismLookup:
    """Extend standard five-card comparisons to flushes with repeated ranks."""

    rank_order = pk.RankOrder.STANDARD

    @staticmethod
    def has_entry(cards):
        return len(cards) == 5

    @classmethod
    def get_entry(cls, cards):
        entry = pk.StandardHighHand.lookup.get_entry_or_none(cards)
        if entry is None:
            # Standard tables omit suited pairs/trips. A suited full house
            # or four of a kind would still outrank a flush.
            distinct = len({c.rank for c in cards})
            if distinct == 1:
                entry = pk.Entry(0, pk.Label.FOUR_OF_A_KIND)
            elif distinct == 2:
                suit = pk.Suit.CLUB if cards[0].suit != pk.Suit.CLUB else pk.Suit.SPADE
                entry = pk.StandardHighHand.lookup.get_entry((pk.Card(cards[0].rank, suit), *cards[1:]))
            else:
                entry = pk.Entry(0, pk.Label.FLUSH)
        value = entry.index
        if entry.label == pk.Label.FLUSH:
            value = 0
            for rank in sorted((cls.rank_order.index(c.rank) for c in cards), reverse=True):
                value = value * 13 + rank
        elif entry.label == pk.Label.FOUR_OF_A_KIND:
            # A second deck can leave all five board cards (or even all seven
            # cards) identical in rank. Any real kicker beats a missing one.
            ranks = [cls.rank_order.index(c.rank) + 1 for c in cards]
            quads = sorted(ranks)[2]
            value = quads * 14 + next((rank for rank in ranks if rank != quads), 0)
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


def _upgrade_hand(rank):
    # Bind the target to this evaluator, never to a shared game or base class.
    class Upgrade(_UpgradedHand):
        target = pk.Rank(rank)
        faces = pk.Card.clean("".join(rank + suit for suit in SUITS))

    return Upgrade


class _GiantHand(pk.StandardHighHand):
    @classmethod
    def from_game(cls, hole_cards, board_cards=()):
        holes, board = pk.Card.clean(hole_cards), pk.Card.clean(board_cards)
        # PokerKit also compares the visible board before anyone has shown.
        if len(holes) <= 2:
            return pk.StandardHighHand.from_game(holes, board)
        return max(pk.StandardHighHand.from_game(pair, board) for pair in combinations(holes, 2))


LEGACY_UPGRADES = {"ace": "A", "two": "2", "king": "K"}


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


def _configure(game, kind, upgrade_rank=None):
    if kind == "basic":
        pre, flop, turn, river = game.streets
        game.streets = pre, replace(flop, board_dealing_count=1), turn, river
    elif kind == "prism":
        game.hand_types = (PrismHand,)
    elif kind in ("fate", "faces"):
        game.hand_types = (_per_deal(PrismHand),)
    elif kind == "upgrade":
        game.hand_types = (_per_deal(_upgrade_hand(upgrade_rank)),)
    elif kind == "giant":
        pre, *rest = game.streets
        game.streets = (replace(pre, hole_dealing_statuses=(False,) * 3), *rest)
        game.hand_types = (_per_deal(_GiantHand),)
    return game


class HexHistory(pk.HandHistory):
    """Replay PHH using its optional QQPoker rules, also accepting ordinary PHH."""

    def create_game(self):
        kind = self.user_defined_fields.get("_hex")
        if kind in LEGACY_UPGRADES:
            return _configure(super().create_game(), "upgrade", LEGACY_UPGRADES[kind])
        return _configure(super().create_game(), kind, self.user_defined_fields.get("_upgrade_rank"))

    def create_state(self):
        state = super().create_state()
        # PHH identifies cards by face only. Allow explicit deals and
        # re-shows of duplicate faces without consuming the public original.
        extras = self.user_defined_fields.get("_extras", "")
        state.deck_cards.extend(pk.Card.clean(extras) * 2)
        return state


class HexCards:
    """Reserve cards before activating PokerKit's first betting round."""

    def __init__(self, kind, game, stacks, *, upgrade_rank=None):
        self.kind = kind
        # Tables announce the rank before dealing. Standalone deals draw it here.
        self.upgrade_rank = None
        if kind == "upgrade":
            self.upgrade_rank = random.choice(RANKS) if upgrade_rank is None else upgrade_rank
        self.game = _configure(copy(game), kind, self.upgrade_rank)
        # Stop after blinds even when every player is all-in: they still
        # get their refresh window before any board or showdown is run.
        self.game.automations = tuple(a for a in game.automations if a != pk.Automation.HOLE_DEALING)
        self.state = self.game(stacks, len(stacks))
        # Index supplemental cards by deal position (the pairs, then the board).
        # Identical faces from the two decks must not consume one another.
        self._extra_slots = set()
        if kind == "fate":
            self.state.automations = tuple(a for a in self.game.automations if a != pk.Automation.CARD_BURNING)
        if kind in ("numbers", "faces"):
            self._restrict_deck(NUMBERS if kind == "numbers" else FACES, 2 * len(stacks) + 5)
        if kind == "science":
            ranks = random.choice((NUMBERS, FACES))
            deck = self.state.deck_cards
            selected = random.sample([c for c in deck if c.rank in ranks], 5)
            for card in selected:
                deck.remove(card)
            self.board5 = list(map(repr, selected))
        self.cards = [self._draw(2) for _ in stacks]
        self.original = [pair.copy() for pair in self.cards]
        if kind != "science":
            self.board5 = [] if kind == "fate" else self._draw(5)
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

    def _restrict_deck(self, ranks, count):
        # Reserve eligible cards in shuffled order. At 6+ seats the face
        # deck runs out on the board; at 9+ even the last holes need extras.
        deck = self.state.deck_cards
        eligible = [card for card in deck if card.rank in ranks]
        reserved = eligible[:count]
        for card in reserved:
            deck.remove(card)
        if len(reserved) < count:
            self._extra_slots.update(range(len(reserved), count))
            reserved += random.sample(eligible, count - len(reserved))
        deck.extendleft(reversed(reserved))

    def _materialize(self, codes, offset):
        return [_ExtraCard(card.rank, card.suit, pos) if pos in self._extra_slots else card
                for pos, card in enumerate(pk.Card.parse(*codes), offset)]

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
        self._extra_slots.add(2 * player_index + index)

    def begin(self):
        if self.started:
            raise RuntimeError("Hand already started")
        if self.kind == "prism":
            for i, choice in enumerate(self.indices):
                if choice is None:
                    self.choose_prism(i, random.randrange(2))
        self.started = True
        if self.kind != "fate":
            self._queue_board()
        deck = self.state.deck_cards
        for i, pair in enumerate(self.cards):
            cards = self._materialize(pair, 2 * i)
            deck.extend(cards)
            self.state.deal_hole(cards, i)

    def _queue_board(self):
        board = self._materialize(self.board5, 2 * len(self.cards))
        flop = [board[self.flop_index]] if self.kind == "basic" else board[:3]
        # Keep the three regular burns. All are from the unused deck, after
        # refresh choices, and never replace any of the reserved board.
        deck = self.state.deck_cards
        burns = [deck.popleft() for _ in range(3)]
        deck.extendleft(reversed([burns[0], *flop, burns[1], board[3], burns[2], board[4]]))

    @property
    def fate_pending(self):
        return (self.kind == "fate" and self.state.street_index == 1
                and self.state.card_burning_status and not self.board5)

    def finish_fate(self, total: int):
        if not self.fate_pending or type(total) is not int or total < 0:
            raise ValueError("当前无法结束命运投注")
        self.board5 = _fate_board(total)
        offset = 2 * len(self.cards)
        self._extra_slots.update(range(offset, offset + 5))
        self._queue_board()
        self.state.automations = self.game.automations
        self.state.burn_card()

    def resolve(self):
        """Freeze one random best suit assignment per showdown, never on a fold."""
        if self.upgrade_rank is None or self.resolved or self.state.status:
            return
        board = tuple(self.state.get_board_cards(0))
        if len(board) != 5:
            return
        upgrade = self.game.hand_types[0]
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
        if self.upgrade_rank is not None:
            extras["_upgrade_rank"] = self.upgrade_rank
        state = self.state
        if self._extra_slots:
            extras["_extras"] = "".join(
                repr(c) for op in state.operations if isinstance(op, (pk.HoleDealing, pk.BoardDealing))
                for c in op.cards if isinstance(c, _ExtraCard)
            )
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
