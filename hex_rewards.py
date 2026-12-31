"""Account credits and showdown awards that do not change betting limits."""

import random
from collections import defaultdict


def mage_refund(amount: int) -> int:
    """Roll only on chips newly committed by a voluntary action."""
    if amount <= 0 or random.random() >= .5:
        return 0
    return amount * random.randint(15, 30) // 100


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
