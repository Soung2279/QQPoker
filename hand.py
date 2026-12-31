"""One hand. PokerKit owns betting, pots and settlement before hex bonuses."""

import random
import sqlite3
import warnings
from bisect import bisect_right
from typing import NamedTuple

import pokerkit as pk

from astrbot_plugin_qqpoker.records import round_stats, victory_tier
from hex_cards import FATE_TARGETS, HexCards, HexHistory, high_rank
from hex_rewards import (BASIC_RATE, DUAL_BLACK, DUAL_RED, GIANT_RATE, GLASS_RATE, LONE_STEP,
                         MAGE_RATE, SNOW_REWARD, SNOW_THROW_LIMIT, STAND_STEP, WEALTH_CREDIT,
                         account_payoff, dual_rewards, lone_percent, mage_refund, settlement_bonuses,
                         stand_bonus)

BLINDS = (10, 20)
HAND_CAP = 3000
GAME = pk.NoLimitTexasHoldem(tuple(pk.Automation), False, 0, BLINDS, BLINDS[1],
                            mode=pk.Mode.CASH_GAME)
STREETS = ("翻牌前", "翻牌", "转牌", "河牌")
FATE_LEVELS = ("随机翻牌", "两张字母牌和一张数字牌", "一对", "三张同花色", "三条")


class HexRule(NamedTuple):
    title: str
    description: str
    details: tuple[str, ...]


MAGE_RANGE = f"{MAGE_RATE[0]}%～{MAGE_RATE[1]}%"
FATE_HIGH, FATE_PAIR, FATE_FLUSH, FATE_TRIPS = FATE_TARGETS
HEX_POOL = {
    "basic": HexRule("回归基本功", f"只开 3 张公共牌，返还实际投入的 {BASIC_RATE}%。", (
        "翻牌、转牌、河牌各开 1 张，仍有 4 轮下注。比牌时，2 张手牌和 3 张公共牌全用上。",
        f"不管输赢，哪怕弃牌，也能拿回实际投入的 {BASIC_RATE}%。盲注算在内，没人跟注而退回的部分不算。",
        f"比如你一共下了 301，退回 100，就按剩下的 201 算。结算再返 {201 * BASIC_RATE // 100}，小数舍去。返还只加余额，不加分。",
    )),
    "refresh": HexRule("终极刷新", "10 秒内决定：两张手牌全换或全留。", (
        "想换牌，点手牌旁的「刷新」，两张一起换。每人只能换一次。",
        "想留牌，点「保留手牌」。10 秒内没选，或正在托管，系统就保留两张原牌。",
        "新牌从剩下的牌里抽。换掉的牌、别人拿过的牌和预留的公共牌都不会再抽到。",
    )),
    "prism": HexRule("质变：棱彩阶", "必须换 1 张手牌，随机换到 J、Q、K 或 A。", (
        "点你想换掉的那张牌，另一张保留。10 秒内没选，或正在托管，系统就随机选一张换掉。",
        "新牌从另一副牌里抽，只有 J、Q、K、A，花色随机。你可能把 A 换成 J，也可能抽回一模一样的牌。",
        "相同的牌可以一起用。比如两张红桃 A 既能凑一对，也能一起凑同花。凑齐 5 张同点数的牌仍算四条。",
    )),
    "mage": HexRule("大法师", f"每次主动下注，有一半机会返还 {MAGE_RANGE}。", (
        f"下注、跟注、加注或全下，每次都单独抽一次。抽中的机会是 50%，返还比例在 {MAGE_RANGE} 之间随机选。盲注和过牌不算。",
        f"只算这次新投的筹码。比如从 100 加到 300，新投了 200，抽中就返 {2 * MAGE_RATE[0]}～{2 * MAGE_RATE[1]}，小数舍去。",
        "返还的筹码马上存入余额，不加分，也不增加这手还能下的金额。底池里的筹码照常保留。",
    )),
    "lone": HexRule("孤勇者", f"摊牌的人越少，底池加成越高。2 人加 {lone_percent(2)}%。", (
        f"看最后有几个人没弃牌：2 人加 {lone_percent(2)}%，3 人加 {lone_percent(3)}%，每多 1 人少 {LONE_STEP} 个百分点，10 人不加。",
        "全下的人也算。要是其他人都弃牌，只剩你一个人，就直接拿走原来的底池。",
        f"比如 3 人摊牌，底池有 100，系统就加 {lone_percent(3)}，赢家拿 {100 + lone_percent(3)}。主池和边池分别加完再分。加成舍去小数，计入得分。",
    )),
    "blade": HexRule("亮出你的剑", "先亮 1 张公共牌，每人也亮 1 张手牌。", (
        "第一次下注前，系统从前 3 张公共牌中随机翻开 1 张，再从每人的手牌中随机亮出 1 张。",
        "彩边标出的牌全桌可见。你手里没带彩边的那张，只有你自己看得见。",
        "第一轮下注结束后，只再翻开另外 2 张公共牌。转牌和河牌照常发。",
    )),
    "wealth": HexRule("来财", f"每人临时多 {WEALTH_CREDIT:,} 筹码，只限这手下注。", (
        f"系统给每人 {WEALTH_CREDIT:,} 临时筹码，加上你带入的筹码，这手最多能下 {HAND_CAP + WEALTH_CREDIT:,}，盲注也算在内。",
        f"比如你带入 200，就能下 {200 + WEALTH_CREDIT:,}。即使全输，你也只亏 200，多出的 {WEALTH_CREDIT:,} 由系统承担。",
        "赢的筹码照常到账，得分按实际输赢算。临时筹码不能打赏，这手结束就收回。",
    )),
    "glass": HexRule("玻璃大炮", f"分到底池多拿 {GLASS_RATE}%，没分到多扣投入的 {GLASS_RATE}%。", (
        f"只要分到筹码，就按你从主池和边池分到的总额再奖 {GLASS_RATE}%。一分没拿到，就按实际投入再扣 {GLASS_RATE}%，弃牌也算。",
        f"比如两人各下 500。赢家拿走 1,000，再奖 {10 * GLASS_RATE}；输家除了输掉 500，还要再扣 {5 * GLASS_RATE}。",
        "没人跟注而退回的部分不算。奖惩只算一次，舍去小数，计入得分。余额低于或等于 0 时，要补到正数才能继续。",
    )),
    "science": HexRule("科学狂人", "公共牌全是数字或全是字母，手牌不限。", (
        "5 张公共牌只用一类牌：一半机会全是数字牌（2～10），一半机会全是字母牌（J、Q、K、A）。你的手牌两类都可能有。",
        "看完前 3 张，就知道后 2 张是哪一类。比如翻出 3、8、10，转牌和河牌就一定也在 2～10 之间。",
    )),
    "upgrade": HexRule("随机升级", "随机抽一个点数，同点数的手牌能变花色。", (
        "发牌前，系统从 13 个点数里随机抽一个。每个点数机会相同，全桌用同一个点数。",
        "只有抽中点数的手牌能变花色，公共牌不变。两张手牌都符合时，可以分别变花色，也可以变得完全一样。",
        "花色轮换只有自己看得见，不用点牌。摊牌时系统自动选出最强组合，有几种一样强就随机选一种。",
    )),
    "snow": HexRule("下雪天", f"每人前 {SNOW_THROW_LIMIT} 次扔表情，双方各得 {SNOW_REWARD} 筹码。", (
        "下注期间，点另一位在线参赛玩家的头像 →「表情」，送鲜花、扔番茄或鸡蛋。每 0.5 秒可以扔一次。",
        f"谁扔就用谁的次数。你扔出的前 {SNOW_THROW_LIMIT} 个表情，每个都让你和对方各得 {SNOW_REWARD} 筹码。换个目标也不会重置次数。",
        "次数用完还能扔，但不再发奖。别人还有次数，扔给你时你仍能拿奖。奖励只加余额，不加分，也不能在这手用来下注。",
        "发自己的表情包和打赏都没有奖励，间隔仍是 1 秒。",
    )),
    "giant": HexRule("歌利亚巨人", f"手牌发 3 张，最多用 2 张。分到底池多拿 {GIANT_RATE}%。", (
        "每人多拿 1 张带彩边的手牌。系统自动帮你凑出最强的 5 张牌。",
        "3 张手牌最多用 2 张。比如手里有 3 张 A，也只能用其中 2 张。只用 1 张手牌或只用公共牌也可以。",
        f"你从主池和边池一共分到多少，就按这个数再奖 {GIANT_RATE}%。比如分到 1,000，就多拿 {10 * GIANT_RATE}。退回的筹码不算。奖励舍去小数，计入得分。",
    )),
    "stand": HexRule("屹立不倒", f"摊牌的人越多，主池奖金越高，最多 {stand_bonus(10):,}。", (
        f"最后有 2 人没弃牌，主池就加 {stand_bonus(2)} 筹码。每多 1 人再加 {STAND_STEP}。比如 3 人加 {stand_bonus(3)}，10 人加 {stand_bonus(10):,}。",
        "全下的人也算。要是其他人都弃牌，只剩你一个人，就没有奖金。",
        "整桌只加这一份奖金。谁赢主池谁拿，多人平分主池就一起分奖金。奖金计入得分，边池没有加成。",
    )),
    "fate": HexRule("命运之卡牌", "全桌额外投多少，决定前 3 张公共牌怎么发。", (
        "首轮下注后，没弃牌的人都能选一次，全下也能选。输入金额点「投注」，或点「补」凑到下一档。不想投就点「不投注」。超时或托管默认不投。",
        "这笔筹码直接从余额扣，不进底池，也不计分。这手还能照常下注，所以输牌后余额可能为负。",
        "把全桌额外投的筹码加起来，看前 3 张牌：\n"
        f"不到 {FATE_HIGH:,}：随机发。\n"
        f"{FATE_HIGH:,}～{FATE_PAIR - 1:,}：2 张不同点数的字母牌加 1 张数字牌，花色不全相同。\n"
        f"{FATE_PAIR:,}～{FATE_FLUSH - 1:,}：一对加 1 张其他点数的牌。\n"
        f"{FATE_FLUSH:,}～{FATE_TRIPS - 1:,}：3 张花色相同。\n"
        f"满 {FATE_TRIPS:,}：立即停止投注，发 3 张同点数的牌。",
        "公共牌从另一副牌里发，可能和手牌完全一样。最后 2 张随机发，不受投注金额影响。",
    )),
    "numbers": HexRule("物理转魔法", "只发数字牌：2～10。", (
        "手牌和公共牌都只发 2 到 10，四种花色都有。这手最大的点数是 10。",
        "全桌共用这 36 张牌，照常选最强的 5 张比大小。能凑出的最大顺子是 6、7、8、9、10。",
    )),
    "faces": HexRule("魔法转物理", "只发字母牌：J、Q、K、A。", (
        "手牌和公共牌都只有这 4 个点数，凑不出顺子。16 张字母牌发完后，从另一副牌里补，所以可能出现两张完全一样的牌。",
        "同一点数最多按四条算。比如有 5 张 A、1 张 K 和 1 张 J，系统会用 4 张 A 配 1 张 K。",
        "如果 7 张牌全是同一个点数，就没有别的牌可配。比四条时，第 5 张按最小算。",
    )),
    "duality": HexRule("物法皆修", f"看公共牌：每张红牌人人拿 {DUAL_RED:,}，每张黑牌赢家拿 {DUAL_BLACK}。", (
        f"结算时只看翻开的公共牌。每张红桃或方片，所有拿到手牌的人各得 {DUAL_RED:,} 筹码，弃牌也有。",
        f"每张黑桃或梅花，分到主池或边池的人各得 {DUAL_BLACK}。平分也拿全额，一个人赢了多个池只拿一份。",
        f"比如翻出两红一黑就结束，人人拿 {2 * DUAL_RED:,}，赢家再拿 {DUAL_BLACK}，一共 {2 * DUAL_RED + DUAL_BLACK:,}。奖励只加余额，不加分。",
    )),
}


def hex_info(kind, upgrade_rank=None):
    rule = HEX_POOL[kind]
    info = dict(id=kind, title=rule.title, description=rule.description, details=list(rule.details))
    if kind == "upgrade" and upgrade_rank is not None:
        rank = "10" if upgrade_rank == "T" else upgrade_rank
        info.update(upgradeRank=upgrade_rank, title=f"{rule.title}：{rank}",
                    description=f"手里的 {rank} 可以当任意花色用，公共牌不变。")
        info["details"][0] = (
            f"全桌从 13 个点数里等概率抽一个，这手抽中了 {rank}。"
            f"比如你差一张红桃就能凑同花，手里的黑桃 {rank} 就能当红桃 {rank} 用。"
        )
    return info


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
    def __init__(self, number, players, dealer, hex_id=None, *, upgrade_rank=None):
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
        self.deck = HexCards(hex_id, GAME, stacks, upgrade_rank=upgrade_rank) if hex_id else None
        self.mechanism = hex_info(hex_id, self.deck.upgrade_rank) if self.deck else None
        self.opening = bool(self.deck)
        self.redraws = {p.id: "pending" for p in players} if hex_id in ("refresh", "prism") else {}
        self.refunds = {}
        self.last_refund = {}
        self.snow_rewards = {}
        self.snow_throws_left = {p.id: SNOW_THROW_LIMIT for p in players} if hex_id == "snow" else {}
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
        self.log = [f"海克斯 · {self.mechanism['title']}"] if self.mechanism else []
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
        info = self.mechanism.copy()
        if self.deck.flop_index is not None:
            info["flopIndex"] = self.deck.flop_index
        if self.hex_id == "blade":
            info["flopCard"] = self.deck.board5[self.deck.flop_index]
        if self.hex_id in ("lone", "stand"):
            info["remaining"] = self.remaining
        if self.hex_id == "lone":
            info["lonePercent"] = lone_percent(self.remaining)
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
            self.log.append("命运投注  ·  目标 " + " / ".join(f"{n:,}" for n in FATE_TARGETS))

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
            if self.hex_id == "basic" and (refund := invested[i] * BASIC_RATE // 100):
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
        if self.mechanism:
            summary["hex"] = dict(id=self.hex_id, title=self.mechanism["title"])
            if self.deck.upgrade_rank is not None:
                summary["hex"]["upgradeRank"] = self.deck.upgrade_rank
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
