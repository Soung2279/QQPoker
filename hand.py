"""One hand. PokerKit owns betting, pots and settlement before hex bonuses."""

import random
import sqlite3
import warnings
from typing import NamedTuple

import pokerkit as pk

from astrbot_plugin_qqpoker.records import round_stats, victory_tier
from hex_cards import HexCards, HexHistory, high_rank
from hex_rewards import lone_bonus, mage_refund

BLINDS = (10, 20)
HAND_CAP = 3000
GAME = pk.NoLimitTexasHoldem(tuple(pk.Automation), False, 0, BLINDS, BLINDS[1],
                            mode=pk.Mode.CASH_GAME)
STREETS = ("翻牌前", "翻牌", "转牌", "河牌")


class HexRule(NamedTuple):
    title: str
    description: str
    details: tuple[str, ...]


HEX_POOL = {
    "basic": HexRule("回归基本功", "翻牌只开 1 张，转牌和河牌各开 1 张。用两张手牌和三张公共牌比大小。", (
        "前三张公共牌随机保留一张作为翻牌，另外两张移出本手。转牌和河牌各开一张。",
        "仍有四轮下注。摊牌时只有五张牌可用，必须用上自己的两张手牌和全部三张公共牌。",
    )),
    "refresh": HexRule("终极刷新", "首次行动前有一次机会同时换掉两张手牌。10 秒内未选择则保留原牌。", (
        "下盲注后有 10 秒做决定。点「刷新」同时换掉两张手牌，每人限一次，不能只换一张。",
        "新牌从剩余牌堆抽取，不会抽到已发的手牌、换掉的旧牌或预留的五张公共牌。",
        "点「保留手牌」或超时就保留原牌。所有人选定后开始下注。",
    )),
    "prism": HexRule("质变：棱彩阶", "每人随机一张手牌换成 J、Q、K 或 A。新牌来自额外牌池，可能与其他牌完全相同。", (
        "每人随机一张手牌自动换成随机花色的 J、Q、K 或 A。原来的 A 也可能换成 J。",
        "新牌来自独立牌池，允许重复。例如，两张红桃 A 可以组成一对，也可以一起用于同花。",
        "仍按常规牌型取最强的五张。五张同点数不会组成新牌型，按四条配最佳踢脚牌比较。",
    )),
    "mage": HexRule("大法师", "除盲注外，每次投入筹码有 50% 概率返还本次投入的 15%～30%。返还不计分。", (
        "下注、跟注、加注和全下时各有 50% 概率返还本次新增投入的 15%～30%，向下取整。盲注和过牌不触发。",
        "例如，已下注 100，再加到 300，只按新增的 200 计算，触发时返还 30～60。",
        "返还直接记入账户，不减少底池，不计入得分，也不增加本手可用筹码。",
    )),
    "lone": HexRule("孤勇者", "比牌人数越少，底池加成越高。2 人比牌翻倍，10 人无加成。弃牌独赢不加成。", (
        "按摊牌时未弃牌的人数计算，包含全下玩家。两人加成 100%，每多一人减少 12.5 个百分点。",
        "例如，三人比牌时底池加成 87.5%，800 筹码变成 1,500。十人比牌或其他人都弃牌时没有加成。",
        "主池和各边池分别计算加成，向下取整后再分给各池赢家。加成计入得分。",
    )),
    "blade": HexRule("亮出你的剑", "提前翻开前三张公共牌中的一张，再随机亮出每人一张手牌，全桌可见。", (
        "首次下注前，随机公开前三张公共牌中的一张，以及每位玩家的一张手牌。彩边标出的牌全桌都能看到。",
        "预亮不跳过翻牌前的下注。正式翻牌时，已公开的牌留在原位，只再翻开另外两张。",
        "另一张手牌仍按普通德州规则保密，转牌和河牌照常发放。",
    )),
}


def hex_info(kind):
    rule = HEX_POOL[kind]
    return dict(id=kind, title=rule.title, description=rule.description, details=list(rule.details))


def hand_limit(balance):
    return min(max(0, balance), HAND_CAP)


def investments(state):
    """Count matched chips, including the last aggressor's matched bet on a fold."""
    totals = [0] * len(state.stacks)
    last = None
    for index, op in enumerate(state.operations):
        if not isinstance(op, pk.BetCollection):
            continue
        last = index
        for i, bet in enumerate(op.bets):
            totals[i] += bet
    # PokerKit leaves the winner's entire final bet outside the pot when
    # everyone folds. Only the part covered by another player was at risk.
    if last and isinstance(state.operations[last - 1], pk.Folding) and sum(state.statuses) == 1:
        winner = state.statuses.index(True)
        final_bets = state.operations[last].bets
        if not final_bets[winner]:
            totals[winner] += max(final_bets)
    return totals


def replay_investments(phh):
    state = list(HexHistory.loads(phh))[-1]
    return investments(state)


class Hand:
    def __init__(self, number, players, dealer, hex_id=None):
        self.number = number
        self.dealer = dealer
        # First index is SB (BB heads up); the button always goes last.
        i = players.index(dealer) + 1
        self.players = players[i:] + players[:i]
        # Only the chips brought into this hand participate in bets and side pots.
        stacks = [hand_limit(p.stack) for p in self.players]
        self.hex_id = hex_id
        self.deck = HexCards(hex_id, GAME, stacks) if hex_id else None
        self.opening = bool(self.deck)
        self.redraws = {p.id: "pending" for p in players} if hex_id == "refresh" else {}
        self.refunds = {}
        self.last_refund = {}
        if self.deck:
            self.state = self.deck.state
            self.cards = {p.id: self.deck.cards[i] for i, p in enumerate(self.players)}
        else:
            self.state = GAME(stacks, len(players))
            self.cards = {p.id: [] for p in players}
        self.folded = set()
        self.actions = {}
        self.log = [f"海克斯 · {HEX_POOL[hex_id].title}"] if hex_id else []
        self.version = 1
        self.summary = None
        self.best = {}
        for op in self.state.operations:
            if not self.deck and isinstance(op, pk.HoleDealing):
                self.cards[self.players[op.player_index].id].extend(map(repr, op.cards))
            if isinstance(op, pk.BlindOrStraddlePosting):
                p = self.players[op.player_index]
                sb = op.player_index == (1 if len(players) == 2 else 0)
                self.actions[p.id] = "小盲" if sb else "大盲"
                self.log.append(f"{p.name}  {self.actions[p.id]} {op.amount}")

    @property
    def remaining(self):
        return len(self.players) - len(self.folded)

    def hex_view(self):
        if not self.deck:
            return None
        info = hex_info(self.hex_id)
        if self.deck.flop_index is not None:
            info["flopIndex"] = self.deck.flop_index
        if self.hex_id == "blade":
            info["flopCard"] = self.deck.board5[self.deck.flop_index]
        if self.hex_id == "lone":
            info["remaining"] = self.remaining
        return info

    def redraw(self, p, refresh):
        if not self.opening or self.redraws.get(p.id) != "pending" or type(refresh) is not bool:
            raise ValueError("本手无法再刷新手牌")
        if refresh:
            self.deck.redraw(self.players.index(p))
            self.log.append(f"{p.name}  刷新手牌")
        self.redraws[p.id] = "used" if refresh else "kept"

    def begin(self):
        for pid, choice in self.redraws.items():
            if choice == "pending":
                self.redraws[pid] = "kept"
        self.deck.begin()
        self.opening = False
        self.version += 1

    @property
    def actor(self):
        index = self.state.actor_index
        return self.players[index] if index is not None else None

    @property
    def board(self):
        return [repr(c) for row in self.state.board_cards for c in row]

    @property
    def street(self):
        return STREETS[self.state.street_index] if self.state.status else "结算"

    def legal(self):
        s = self.state
        return {"call": s.checking_or_calling_amount, "min": s.min_completion_betting_or_raising_to_amount,
                "max": s.max_completion_betting_or_raising_to_amount, "matched": max(s.bets),
                "fold": bool(s.checking_or_calling_amount) and s.can_fold()}

    def bot_action(self):
        """A casual practice opponent; its decisions see only the legal action menu."""
        legal = self.legal()
        chance = random.random()
        if legal["min"] and chance < .15 and legal["min"] <= 120:
            return "raise", min(legal["max"], legal["min"] + random.choice((0, 10, 20)))
        if legal["fold"] and chance > (.88 if legal["call"] <= 100 else .64):
            return "fold", None
        return "call", None

    def act(self, move, amount=None, timed_out=False, *, away=False, store=None):
        if self.opening:
            raise ValueError("请等待海克斯开场结束")
        s, player = self.state, self.actor
        i, street = s.actor_index, self.street
        call = s.checking_or_calling_amount
        # A forced free fold by the last non-all-in player can leave a
        # side pot with no eligible winner. Check it down in that case.
        if (move == "fold" and away and not call
                and not any(live and j != i and s.stacks[j] for j, live in enumerate(s.statuses))):
            move = "call"
        refund = 0
        if move == "fold" and (away or call):
            # PokerKit permits an unforced fold but warns because a check is free.
            with warnings.catch_warnings():
                if away:
                    warnings.filterwarnings("ignore", "^There is no reason for this player to fold\\.$",
                                            UserWarning, "pokerkit.state")
                s.fold()
            self.folded.add(player.id)
            label = "弃牌"
        elif move == "call" and s.can_check_or_call():
            all_in = call == s.stacks[i]
            refund = self._credit_refund(store, player, call)
            s.check_or_call()
            label = "全下" if all_in else "跟注" if call else "过牌"
        elif (move == "raise" and type(amount) is int and
              amount > 0 and s.can_complete_bet_or_raise_to(amount)):
            label = "全下" if amount == s.bets[i] + s.stacks[i] else "加注到" if max(s.bets) else "下注"
            refund = self._credit_refund(store, player, amount - s.bets[i])
            s.complete_bet_or_raise_to(amount)
        else:
            raise ValueError("当前不能执行这个操作")
        n = amount if move == "raise" else call if move == "call" else 0
        text = ("托管" if away else "超时" if timed_out else "") + label + (f" {n}" if n else "")
        self.log.append(f"{player.name}  {text}")
        self.actions[player.id] = text
        self.version += 1
        if refund:
            self.refunds[player.id] = self.refunds.get(player.id, 0) + refund
            self.last_refund[player.id] = dict(version=self.version, amount=refund)
            self.log.append(f"{player.name}  大法师返还 {refund} 筹码（不计分）")
        if s.status and street != self.street:
            self.actions.clear()
            self.log.append(f"{self.street}  ·  底池 {s.total_pot_amount}")

    def _credit_refund(self, store, player, paid):
        # Validate the move first, then commit the credit before PokerKit
        # advances. A failed write must leave the same player able to retry.
        if self.hex_id != "mage" or not paid:
            return 0
        refund = mage_refund(paid)
        if refund:
            try:
                store.refund(player, refund)
            except sqlite3.Error:
                raise ValueError("筹码返还写入失败，下注未提交，请重试") from None
        return refund

    def settle(self, store):
        s = self.state
        if s.status or self.summary:
            raise RuntimeError("Not an unsettled terminal state")
        if sum(s.payoffs) or any(n < 0 for n in s.stacks):
            raise RuntimeError("Invalid settlement")
        revealed = {}
        awards = []
        for op in s.operations:
            if isinstance(op, pk.HoleCardsShowingOrMucking) and op.hole_cards:
                revealed[self.players[op.player_index].id] = list(map(repr, op.hole_cards))
            if isinstance(op, pk.ChipsPushing):
                for i, value in enumerate(op.amounts):
                    if value:
                        awards.append(dict(id=self.players[i].id, pool=op.pot_index, amount=value))
        results = []
        invested = investments(s)
        bonuses = lone_bonus(awards, self.remaining) if self.hex_id == "lone" else {}
        for i, p in enumerate(self.players):
            rank = ""
            if p.id in revealed and len(self.board) == (3 if self.hex_id == "basic" else 5):
                rank, self.best[p.id] = (self.deck.rank(i, self.board) if self.deck
                                         else high_rank(revealed[p.id], self.board))
            delta = s.payoffs[i] + bonuses.get(p.id, 0)
            result = dict(id=p.id, name=p.name, delta=delta, stack=p.stack + delta,
                          cards=revealed.get(p.id, []), rank=rank, invested=invested[i])
            if p.id in bonuses:
                result["bonus"] = bonuses[p.id]
                self.log.append(f"{p.name}  孤勇者加成 {bonuses[p.id]:+d}")
            if p.id in self.refunds:
                result["refund"] = self.refunds[p.id]
            results.append(result)
        summary = dict(hand=self.number, board=self.board, results=results, awards=awards,
                       log=self.log, dealer=self.dealer.id, small_blind=BLINDS[0])
        if self.hex_id:
            summary["hex"] = dict(id=self.hex_id, title=HEX_POOL[self.hex_id].title)
        phh = self.deck.phh() if self.deck else pk.HandHistory.from_game_state(GAME, s).dumps()
        store.save(summary, phh, self.cards)
        self.summary = summary
        for p, r in zip(self.players, results):
            p.stack = r["stack"]
            p.score += r["delta"]
            hands, wins, rate, counted_score = round_stats(summary, r)
            p.hands += hands
            p.wins += wins
            p.rate_sum += rate
            p.counted_score += counted_score

    def seat_view(self, player, viewer):
        i = self.players.index(player)
        pid, s = player.id, self.state
        result = self.summary["results"][i] if self.summary else {}
        cards = self.cards[pid] if pid == viewer else result.get("cards", [])
        if not cards and pid not in self.folded and not self.summary:
            cards = ["?", "?"]
        extra = {}
        if self.hex_id in ("blade", "prism"):
            index = self.deck.indices[i]
            if self.hex_id == "blade" and cards == ["?", "?"]:
                cards[index] = self.cards[pid][index]
            if self.hex_id == "blade" or pid == viewer or result.get("cards"):
                extra["hexIndex"] = index
            if self.hex_id == "prism" and self.opening and pid == viewer:
                extra["original"] = self.deck.original[i]
        if self.redraws:
            extra["redraw"] = self.redraws[pid]
        if pid in self.last_refund:
            extra["refund"] = self.last_refund[pid]
        # Freeze the denominator before blinds. After settlement preview the next hand.
        limit = hand_limit(player.stack) if self.summary else s.starting_stacks[i]
        balance = player.stack if self.summary else player.stack + s.payoffs[i]
        return dict(cards=cards, stack=balance, handLimit=limit, available=limit if self.summary else s.stacks[i],
                    bet=s.bets[i], action=self.actions.get(pid, ""),
                    folded=pid in self.folded, dealer=self.dealer == player,
                    delta=result.get("delta"), rank=result.get("rank", ""),
                    best=self.best.get(pid, []), **extra,
                    tier=victory_tier(result, self.summary["small_blind"]) if self.summary else None)
