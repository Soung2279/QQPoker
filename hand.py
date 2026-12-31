"""One hand. PokerKit owns betting, pots and settlement before hex bonuses."""

import random
import sqlite3
import warnings
from bisect import bisect_right
from typing import NamedTuple

import pokerkit as pk

from astrbot_plugin_qqpoker.records import round_stats, victory_tier
from hex_cards import FATE_TARGETS, HexCards, HexHistory, high_rank
from hex_rewards import (DUAL_BLACK, DUAL_RED, MAGE_RATE, SNOW_REWARD, WEALTH_CREDIT,
                         account_payoff, dual_rewards, mage_refund, settlement_bonuses, stand_bonus)

BLINDS = (10, 20)
HAND_CAP = 3000
GAME = pk.NoLimitTexasHoldem(tuple(pk.Automation), False, 0, BLINDS, BLINDS[1],
                            mode=pk.Mode.CASH_GAME)
STREETS = ("翻牌前", "翻牌", "转牌", "河牌")
FATE_LEVELS = ("随机翻牌", "字母高牌", "一对", "同花", "三条")


class HexRule(NamedTuple):
    title: str
    description: str
    details: tuple[str, ...]


def suit_upgrade(title, rank):
    return HexRule(title, f"你的手牌 {rank} 可以变成任意花色。摊牌时自动选出最强组合。", (
        f"只有自己手里的 {rank} 能变花色，公共牌和其他点数保持不变。手里有两张 {rank} 时，两张都能变。",
        "花色循环仅自己可见。比牌时选最强组合，多个花色同样强则随机定一个；变色后允许出现相同牌面。",
    ))


MAGE_RANGE = f"{MAGE_RATE[0]}%～{MAGE_RATE[1]}%"
HEX_POOL = {
    "basic": HexRule("回归基本功", "翻牌、转牌、河牌各开 1 张。结算后，每人返还本手实际投入的 50%。", (
        "前三张公共牌随机保留一张作为翻牌，另外两张移出本手。转牌和河牌各开一张。",
        "仍有四轮下注。摊牌时只有五张牌可用，必须用上自己的两张手牌和全部三张公共牌。",
        "结算后，无论输赢或是否弃牌，按本手各轮实际投入总额返还 50% 到账户，向下取整，不计分。含盲注，不含未被跟注而退回的筹码。",
    )),
    "refresh": HexRule("终极刷新", "首次行动前有一次机会同时换掉两张手牌。10 秒内未选择则保留原牌。", (
        "下盲注后有 10 秒做决定。点「刷新」同时换掉两张手牌，每人限一次，不能只换一张。",
        "新牌从剩余牌堆抽取，不会抽到已发的手牌、换掉的旧牌或预留的五张公共牌。",
        "点「保留手牌」或超时就保留原牌。所有人选定后开始下注。",
    )),
    "prism": HexRule("质变：棱彩阶", "首次下注前，点选 1 张手牌刷新。新牌从额外牌池随机抽取，为 J、Q、K 或 A。", (
        "发牌后有 10 秒选择。点哪张就换哪张，另一张保留。每人只换一次，超时或暂离托管时由系统随机代选。",
        "新牌是随机花色的 J、Q、K 或 A，原来的 A 也可能换成 J。",
        "新牌来自独立牌池，允许重复。例如，两张红桃 A 可以组成一对，也可以一起用于同花。",
        "仍按常规牌型取最强的五张。五张同点数不会组成新牌型，按四条配最佳踢脚牌比较。",
    )),
    "mage": HexRule("大法师", f"除盲注外，每次投入筹码有 50% 概率返还本次投入的 {MAGE_RANGE}。返还不计分。", (
        f"下注、跟注、加注和全下时各有 50% 概率返还本次新增投入的 {MAGE_RANGE}，向下取整。盲注和过牌不触发。",
        f"例如，已下注 100，再加到 300，只按新增的 200 计算，触发时返还 {2 * MAGE_RATE[0]}～{2 * MAGE_RATE[1]} 筹码。",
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
    "wealth": HexRule("来财", "每人额外获得 3,000 临时投注额度，本手最多可用 6,000。结算后失效。", (
        "在原有带入额上增加 3,000，盲注照扣。例如账户只有 200，本手可用 3,200。",
        "先用自有额度，净亏损超出原带入额的部分由系统承担。净赢照常入账，得分按实际输赢计算。",
        "临时额度不能打赏或兑现，结算时收回。下一手按账户余额重新计算额度。",
    )),
    "glass": HexRule("玻璃大炮", "赢得的底池额外增加 30%；没赢到池的人额外损失本手投入的 30%。", (
        "赢到任一底池：合计实际分得的主池、边池份额，额外奖励 30%。赢得 1,000 就再得 300。",
        "没有赢到池：按各轮累计投入另扣 30%，包括弃牌前的投入。未被跟注而退回的筹码不算。",
        "每人只计算一次，向下取整，奖惩计分。账户可扣成负数，补充到正数后才能继续。",
    )),
    "science": HexRule("科学狂人", "五张公共牌要么全是 2～10，要么全是 J、Q、K、A。两种情况各占一半。", (
        "发牌前以相同概率选定数字组或字母组，再从选中的组里随机抽出五张不同的公共牌。",
        "手牌从剩下的牌中发放，不受分组限制。翻牌、转牌和河牌仍按正常顺序揭开。",
    )),
    "ace": suit_upgrade("升级：A", "A"),
    "two": suit_upgrade("升级 - 2", "2"),
    "snow": HexRule("下雪天", f"向其他玩家投掷表情只需冷却 0.5 秒，每次双方各得 {SNOW_REWARD} 筹码，不计分。", (
        "下注期间，点击本手其他在线玩家的头像，选择「表情」，送鲜花、扔番茄或鸡蛋。",
        f"每次成功投掷，双方账户各增加 {SNOW_REWARD} 筹码，不计入得分，也不增加本手可用额度。",
        "自己的表情包和打赏红包仍冷却 1 秒，不触发奖励。结算后恢复普通互动。",
    )),
    "giant": HexRule("歌利亚巨人", "每人多发一张手牌，三选二自动取最强组合。赢得的底池额外增加 15%。", (
        "先发两张手牌并预留五张公共牌，再从剩余牌堆给每人补一张彩边手牌。",
        "系统分别用三种两张手牌组合按普通德州比牌，自动取最强五张。最多用两张手牌，也可以只用公共牌。",
        "合计分得的主池和边池份额，额外奖励 15%，向下取整并计分。退回的未跟注筹码不参与加成。",
    )),
    "stand": HexRule("屹立不倒", "比牌人数越多，主池奖励越高。2 人奖 200，每多一人再奖 225，10 人奖 2,000。", (
        "按摊牌时未弃牌的人数计算，包含全下玩家。其他人都弃牌时没有奖励。",
        "奖励只加到主池一次，再由主池赢家平分，计入得分和牌局记录。边池照常分配。",
    )),
    "fate": HexRule("命运之卡牌", "首轮下注后可额外投注，合力决定翻牌：500 高牌、1,000 一对、2,000 同花、4,000 三条。", (
        "翻牌前仍在场的人从庄家左侧起各选一次，包括全下玩家。可不投、输入金额或一键补到下一档，超时或托管不投。达到 4,000 立即结束。",
        "从头像旁的剩余余额直扣，不进底池、不计分。普通下注额度不变，后续输牌可能使余额为负。",
        "按全桌总额达到的最高档发前三张公牌。未满 500 随机发；500 档从 J、Q、K、A 中随机取两种，各有 50% 机会出现，再配一张数字牌，花色不全相同。",
        "手牌来自公共牌池。五张公牌来自独立的额外牌池，可能和手牌相同；转牌、河牌不受档位限制。",
    )),
    "numbers": HexRule("物理转魔法", "手牌和公共牌全是 2～10 的数字牌，花色随机。", (
        "只用数字牌，按普通德州规则比牌。先从公共牌池发手牌，再发公牌，牌数不足时从额外牌池补足。",
    )),
    "faces": HexRule("魔法转物理", "手牌和公共牌全是 J、Q、K、A，花色随机。", (
        "先用公共牌池的 16 张字母牌发手牌，再发公牌。牌数不足时从独立的字母牌池补足，可能出现相同牌面。",
        "仍取最强五张。五张以上同点数不算新牌型，按四条搭配最佳踢脚牌比较。没有其他点数可用时，踢脚牌最小。",
    )),
    "duality": HexRule("物法皆修", f"每张红色公牌让全员获得 {DUAL_RED:,} 筹码，每张黑色公牌让赢家再得 {DUAL_BLACK} 筹码。", (
        "结算时只数已翻开的公牌，提前结束也算。每张红桃、方块都奖励本手发到牌的所有人，包括已弃牌者。",
        "每张黑桃、梅花都奖励分得主池或边池的每位赢家。平分时每人拿足奖励，赢多个池也只算一次。",
        "奖励直接存入账户，不计入底池和得分。",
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
        credit = WEALTH_CREDIT if hex_id == "wealth" else 0
        self.cap = HAND_CAP + credit
        stacks = [hand_limit(p.stack) + credit for p in self.players]
        self.hex_id = hex_id
        self.deck = HexCards(hex_id, GAME, stacks) if hex_id else None
        self.opening = bool(self.deck)
        self.redraws = {p.id: "pending" for p in players} if hex_id in ("refresh", "prism") else {}
        self.refunds = {}
        self.last_refund = {}
        self.snow_rewards = {}
        self.fate_queue = []
        self.fate_paid = {}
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
        if self.hex_id in ("lone", "stand"):
            info["remaining"] = self.remaining
        if self.hex_id == "stand":
            info["standBonus"] = stand_bonus(self.remaining)
        if self.fate_queue or self.fate_paid:
            total = sum(self.fate_paid.values())
            level = bisect_right(FATE_TARGETS, total)
            info["fate"] = dict(total=total, level=level, done=not self.fate_queue,
                                target=FATE_TARGETS[level] if level < len(FATE_TARGETS) else None)
        if self.hex_id == "snow":
            info["snowReward"] = SNOW_REWARD
        return info

    def redraw(self, p, choice):
        if not self.opening or self.redraws.get(p.id) != "pending":
            raise ValueError("本手无法再刷新手牌")
        if self.hex_id == "prism":
            self.deck.choose_prism(self.players.index(p), choice)
            self.redraws[p.id] = "used"
            return
        if type(choice) is not bool:
            raise ValueError("请选择刷新或保留手牌")
        if choice:
            self.deck.redraw(self.players.index(p))
            self.log.append(f"{p.name}  刷新手牌")
        self.redraws[p.id] = "used" if choice else "kept"

    def begin(self):
        self.deck.begin()
        for pid, choice in self.redraws.items():
            if choice == "pending":
                self.redraws[pid] = "used" if self.hex_id == "prism" else "kept"
        self.opening = False
        self.version += 1
        self._start_fate()

    def _start_fate(self):
        if self.deck and self.deck.fate_pending:
            # One turn per live seat, including players all-in with their normal stack.
            self.fate_queue = [p for p in self.players if p.id not in self.folded]
            self.actions.clear()
            self.log.append("命运投注  ·  目标 500 / 1,000 / 2,000 / 4,000")

    def fate_limit(self):
        player = self.fate_queue[0]
        balance = player.stack + account_payoff(self, self.players.index(player))
        return min(max(0, balance), FATE_TARGETS[-1] - sum(self.fate_paid.values()))

    def _act_fate(self, move, amount, timed_out, away, store):
        player = self.fate_queue[0]
        total = sum(self.fate_paid.values())
        if away or timed_out or move == "pass":
            amount = 0
        elif move == "fill":
            amount = FATE_TARGETS[bisect_right(FATE_TARGETS, total)] - total
        elif move != "invest" or type(amount) is not int or amount <= 0:
            raise ValueError("请选择不投注、补齐，或输入正整数投注")
        if amount > self.fate_limit():
            raise ValueError("余额不足或超过本轮剩余目标")
        if amount:
            try:
                store.fate_bet(player, amount)
            except sqlite3.Error:
                raise ValueError("命运投注扣款失败，请重试") from None
        self.fate_paid[player.id] = amount
        self.fate_queue.pop(0)
        self.version += 1
        total += amount
        text = f"命运投注 {amount}" if amount else ("托管" if away else "超时" if timed_out else "") + "不投注"
        self.actions[player.id] = text
        self.log.append(f"{player.name}  {text}  ·  累计 {total}")
        if not self.fate_queue or total == FATE_TARGETS[-1]:
            self.fate_queue.clear()
            self.deck.finish_fate(total)
            self.actions.clear()
            self.log.append(f"命运投注合计 {total}  ·  {FATE_LEVELS[bisect_right(FATE_TARGETS, total)]}")
            if self.state.status:
                self.log.append(f"{self.street}  ·  底池 {self.state.total_pot_amount}")

    @property
    def actor(self):
        if self.fate_queue:
            return self.fate_queue[0]
        index = self.state.actor_index
        return self.players[index] if index is not None else None

    @property
    def board(self):
        return [repr(c) for row in self.state.board_cards for c in row]

    @property
    def street(self):
        if self.fate_queue:
            return "命运投注"
        return STREETS[self.state.street_index] if self.state.status else "结算"

    def legal(self):
        if self.fate_queue:
            return None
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
        if self.fate_queue:
            return self._act_fate(move, amount, timed_out, away, store)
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
        self._start_fate()
        if s.status and not self.fate_queue and street != self.street:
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
        if self.deck:
            self.deck.resolve()
        revealed = {}
        best = {}
        awards = []
        for op in s.operations:
            if isinstance(op, pk.HoleCardsShowingOrMucking) and op.hole_cards:
                pid = self.players[op.player_index].id
                revealed[pid] = self.cards[pid] if self.deck else list(map(repr, op.hole_cards))
            if isinstance(op, pk.ChipsPushing):
                for i, value in enumerate(op.amounts):
                    if value:
                        awards.append(dict(id=self.players[i].id, pool=op.pot_index, amount=value))
        results = []
        log = self.log.copy()
        invested = investments(s)
        bonuses = settlement_bonuses(self, awards, invested)
        credits = dual_rewards(self, awards)
        for i, p in enumerate(self.players):
            rank = ""
            if p.id in revealed and len(self.board) == (3 if self.hex_id == "basic" else 5):
                rank, best[p.id] = (self.deck.rank(i, self.board) if self.deck
                                    else high_rank(revealed[p.id], self.board))
            payoff = account_payoff(self, i)
            delta = payoff + bonuses.get(p.id, 0)
            result = dict(id=p.id, name=p.name, delta=delta, stack=p.stack + delta,
                          cards=revealed.get(p.id, []), rank=rank, invested=invested[i])
            if p.id in bonuses:
                result["bonus"] = bonuses[p.id]
                label = "加成" if bonuses[p.id] > 0 else "额外损失"
                log.append(f"{p.name}  {HEX_POOL[self.hex_id].title}{label} {bonuses[p.id]:+d}")
            if payoff > s.payoffs[i]:
                result["covered"] = payoff - s.payoffs[i]
                log.append(f"{p.name}  来财 · 系统承担 {result['covered']} 筹码")
            # Unlike mage credits, this refund has not yet reached the account.
            # Commit it with the hand, without changing the pots or score.
            if self.hex_id == "basic" and (refund := invested[i] // 2):
                result["refund"] = refund
                result["stack"] += refund
                log.append(f"{p.name}  本手投入 {invested[i]}，回归基本功返还 {refund} 筹码（不计分）")
            elif p.id in self.refunds:
                result["refund"] = self.refunds[p.id]
            if p.id in self.snow_rewards:
                result["snowReward"] = self.snow_rewards[p.id]
            if p.id in credits:
                result["dualReward"] = credits[p.id]
                result["stack"] += credits[p.id]
                log.append(f"{p.name}  物法皆修奖励 {credits[p.id]} 筹码（不计分）")
            if self.fate_paid.get(p.id):
                result["fatePaid"] = self.fate_paid[p.id]
            results.append(result)
        summary = dict(hand=self.number, board=self.board, results=results, awards=awards,
                       log=log, dealer=self.dealer.id, small_blind=BLINDS[0])
        if self.hex_id:
            summary["hex"] = dict(id=self.hex_id, title=HEX_POOL[self.hex_id].title)
        phh = self.deck.phh() if self.deck else pk.HandHistory.from_game_state(GAME, s).dumps()
        store.save(summary, phh, self.cards)
        self.log = log
        self.best = best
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
            cards = ["?"] * len(self.cards[pid])
        extra = {}
        if "bonus" in result:
            extra["bonus"] = result["bonus"]
        if "dualReward" in result:
            extra["dualReward"] = result["dualReward"]
        if self.hex_id in ("blade", "prism"):
            index = self.deck.indices[i]
            if self.hex_id == "blade" and cards == ["?", "?"]:
                cards[index] = self.cards[pid][index]
            if index is not None and (self.hex_id == "blade" or pid == viewer or result.get("cards")):
                extra["hexIndex"] = index
        if self.redraws and (self.hex_id == "refresh" or pid == viewer):
            extra["redraw"] = self.redraws[pid]
        if self.hex_id == "basic" and pid == viewer and result.get("refund"):
            extra["refund"] = dict(version=self.version, amount=result["refund"])
        elif pid in self.last_refund:
            extra["refund"] = self.last_refund[pid]
        # Freeze the denominator before blinds. After settlement preview the next hand.
        limit = hand_limit(player.stack) if self.summary else s.starting_stacks[i]
        balance = player.stack if self.summary else player.stack + account_payoff(self, i)
        return dict(cards=cards, stack=balance, handLimit=limit, available=limit if self.summary else s.stacks[i],
                    bet=s.bets[i], action=self.actions.get(pid, ""),
                    folded=pid in self.folded, dealer=self.dealer == player,
                    delta=result.get("delta"), rank=result.get("rank", ""),
                    best=self.best.get(pid, []), **extra,
                    tier=victory_tier(result, self.summary["small_blind"]) if self.summary else None)
