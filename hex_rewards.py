"""Per-hand credits, account liability and settlement awards."""

import random
from collections import defaultdict


WEALTH_CREDIT = 3000
SNOW_REWARD = 50
MAGE_RATE = (30, 50)
DUAL_RED = 1000
DUAL_BLACK = 500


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


def stand_bonus(remaining: int) -> int:
    """Fixed showdown prize, once per hand regardless of the number of pots."""
    return min(2000, 200 + 225 * (remaining - 2)) if remaining >= 2 else 0


def dual_rewards(hand, awards: list[dict]) -> dict[int, int]:
    """Only exposed board cards grant account credits, never score."""
    if hand.hex_id != "duality":
        return {}
    board = hand.board
    everyone = sum(card[-1] in "dh" for card in board) * DUAL_RED
    extra = sum(card[-1] in "cs" for card in board) * DUAL_BLACK
    winners = {award["id"] for award in awards if award["amount"] > 0}
    return {p.id: everyone + (extra if p.id in winners else 0)
            for p in hand.players if everyone or (extra and p.id in winners)}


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
    if not 2 <= remaining < 10:
        return {}
    pools = defaultdict(list)
    for award in awards:
        pools[award["pool"]].append(award)
    bonuses = defaultdict(int)
    for winners in pools.values():
        total = sum(w["amount"] for w in winners)
        extra = total * (10 - remaining) // 8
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
    rate = 30 if hand.hex_id == "glass" else 15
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
            change = -(paid * rate // 100)
        else:
            continue
        if change:
            bonuses[player.id] = change
    return bonuses
