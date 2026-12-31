"""Per-hand credits, account liability and settlement awards."""

import random
from collections import defaultdict


WEALTH_CREDIT = 3000
SNOW_REWARD = 50
MAGE_RATE = (30, 50)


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
        share, odd = divmod(total + extra, len(winners))
        # Awards arrive in PokerKit seat order. Hold'em assigns any remainder
        # to the first winner, even when the original split had odd chips too.
        for i, winner in enumerate(winners):
            payout = share + (odd if i == 0 else 0)
            bonuses[winner["id"]] += payout - winner["amount"]
            winner["amount"] = payout
    return {pid: delta for pid, delta in bonuses.items() if delta}


def settlement_bonuses(hand, awards: list[dict], invested: list[int]) -> dict[int, int]:
    """Include win boosts in public awards and return signed score adjustments."""
    if hand.hex_id == "lone":
        return lone_bonus(awards, hand.remaining)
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
