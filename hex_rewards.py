"""Per-hand credits, account liability and settlement awards."""

import random
from collections import defaultdict


# Rates are integer percentages; the rules shown to players use these too.
BASIC_RATE = 20
MAGE_RATE = (15, 30)
LONE_STEP = 11
WEALTH_CREDIT = 750
GLASS_WIN_RATE, GLASS_LOSS_RATE = 15, 10
SNOW_REWARD = 10
SNOW_THROW_LIMIT = 25
GIANT_RATE = 8
STAND_BASE, STAND_STEP = 200, 225
DUAL_RED, DUAL_BLACK = 100, 200


def account_payoff(hand, index: int) -> int:
    """The part of PokerKit's live/final payoff that belongs to the account."""
    state = hand.state
    payoff = state.payoffs[index]
    if hand.hex_id == "wealth":
        # Freeze the player's own stake at deal time. Transfers during the
        # hand neither spend the temporary credit nor change the loss cap.
        own = state.starting_stacks[index] - WEALTH_CREDIT
        return max(-own, payoff)
    return payoff


def mage_refund(amount: int) -> int:
    """Roll only on chips newly committed by a voluntary action."""
    if amount <= 0 or random.random() >= .5:
        return 0
    return amount * random.randint(*MAGE_RATE) // 100


def lone_percent(remaining: int) -> int:
    return (10 - remaining) * LONE_STEP if 2 <= remaining < 10 else 0


def stand_bonus(remaining: int) -> int:
    """Fixed showdown prize, once per hand regardless of the number of pots."""
    return STAND_BASE + STAND_STEP * (min(remaining, 10) - 2) if remaining >= 2 else 0


def dual_rewards(hand, awards: list[dict]) -> dict[int, int]:
    """Only exposed board cards grant account credits, never score."""
    if hand.hex_id != "duality":
        return {}
    board = hand.board
    if not board:
        return {}
    red = sum(card[-1] in "dh" for card in board)
    black = len(board) - red
    if red > black:
        return {p.id: DUAL_RED for p in hand.players}
    winners = {award["id"] for award in awards if award["amount"] > 0}
    if black > red:
        return {pid: DUAL_BLACK for pid in winners}
    return {p.id: DUAL_RED // 2 + (DUAL_BLACK // 2 if p.id in winners else 0)
            for p in hand.players}


def _boost_pot(winners: list[dict], extra: int) -> dict[int, int]:
    """Split the enlarged pot once, respecting the original seat order."""
    if not winners or not extra:
        return {}
    share, odd = divmod(sum(w["amount"] for w in winners) + extra, len(winners))
    bonuses = {}
    for i, winner in enumerate(winners):
        # PokerKit gives the entire remainder to the first Hold'em winner.
        payout = share + (odd if i == 0 else 0)
        bonuses[winner["id"]] = payout - winner["amount"]
        winner["amount"] = payout
    return {pid: delta for pid, delta in bonuses.items() if delta}


def lone_bonus(awards: list[dict], remaining: int) -> dict[int, int]:
    """Re-split each boosted pot in place; return changes to PokerKit payoffs."""
    rate = lone_percent(remaining)
    if not rate:
        return {}
    pools = defaultdict(list)
    for award in awards:
        pools[award["pool"]].append(award)
    bonuses = defaultdict(int)
    for winners in pools.values():
        total = sum(w["amount"] for w in winners)
        extra = total * rate // 100
        for pid, delta in _boost_pot(winners, extra).items():
            bonuses[pid] += delta
    return {pid: delta for pid, delta in bonuses.items() if delta}


def settlement_bonuses(hand, awards: list[dict], invested: list[int]) -> dict[int, int]:
    """Include win boosts in public awards and return signed score adjustments."""
    if hand.hex_id == "lone":
        return lone_bonus(awards, hand.remaining)
    if hand.hex_id == "stand":
        return _boost_pot([w for w in awards if w["pool"] == 0], stand_bonus(hand.remaining))
    if hand.hex_id not in ("glass", "giant"):
        return {}
    rate = GLASS_WIN_RATE if hand.hex_id == "glass" else GIANT_RATE
    by_player = defaultdict(list)
    for award in awards:
        by_player[award["id"]].append(award)
    bonuses = {}
    for player, paid, payoff in zip(hand.players, invested, hand.state.payoffs, strict=True):
        wins = by_player[player.id]
        if wins:
            # When everyone folds, PokerKit pushes only the other bets on
            # the last street. Restore the winner's matched share, never
            # the uncalled excess, before calculating the gross prize.
            if len(wins) == 1:
                wins[0]["amount"] = payoff + paid
            # Carry fractional chips across pots so rounding occurs just
            # once per player, even for a split main pot plus side pots.
            change = carry = 0
            for win in wins:
                extra, carry = divmod(win["amount"] * rate + carry, 100)
                win["amount"] += extra
                change += extra
        elif hand.hex_id == "glass":
            change = -(paid * GLASS_LOSS_RATE // 100)
        else:
            continue
        if change:
            bonuses[player.id] = change
    return bonuses
