"""One hand. PokerKit owns every rule, card, legal action and payout."""

import random
import warnings

import pokerkit as pk

from astrbot_plugin_qqpoker.records import round_stats, victory_tier

BLINDS = (10, 20)
HAND_CAP = 3000
GAME = pk.NoLimitTexasHoldem(tuple(pk.Automation), False, 0, BLINDS, BLINDS[1],
                            mode=pk.Mode.CASH_GAME)
LABELS = dict(zip(pk.Label, ("高牌", "一对", "两对", "三条", "顺子", "同花",
                              "葫芦", "四条", "同花顺"), strict=True))
STREETS = ("翻牌前", "翻牌", "转牌", "河牌")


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
    state = list(pk.HandHistory.loads(phh))[-1]
    return investments(state)


class Hand:
    def __init__(self, number, players, dealer):
        self.number = number
        self.dealer = dealer
        # First index is SB (BB heads up); the button always goes last.
        i = players.index(dealer) + 1
        self.players = players[i:] + players[:i]
        # Only the chips brought into this hand participate in bets and side pots.
        self.state = GAME([hand_limit(p.stack) for p in self.players], len(players))
        self.cards = {p.id: [] for p in players}
        self.folded = set()
        self.actions = {}
        self.log = []
        self.version = 1
        self.summary = None
        self.best = {}
        for op in self.state.operations:
            if isinstance(op, pk.HoleDealing):
                self.cards[self.players[op.player_index].id].extend(map(repr, op.cards))
            if isinstance(op, pk.BlindOrStraddlePosting):
                p = self.players[op.player_index]
                sb = op.player_index == (1 if len(players) == 2 else 0)
                self.actions[p.id] = "小盲" if sb else "大盲"
                self.log.append(f"{p.name}  {self.actions[p.id]} {op.amount}")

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

    def act(self, move, amount=None, timed_out=False, *, away=False):
        s, player = self.state, self.actor
        i, street = s.actor_index, self.street
        call = s.checking_or_calling_amount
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
            s.check_or_call()
            label = "全下" if all_in else "跟注" if call else "过牌"
        elif (move == "raise" and type(amount) is int and
              amount > 0 and s.can_complete_bet_or_raise_to(amount)):
            label = "全下" if amount == s.bets[i] + s.stacks[i] else "加注到" if max(s.bets) else "下注"
            s.complete_bet_or_raise_to(amount)
        else:
            raise ValueError("当前不能执行这个操作")
        n = amount if move == "raise" else call if move == "call" else 0
        text = ("托管" if away else "超时" if timed_out else "") + label + (f" {n}" if n else "")
        self.log.append(f"{player.name}  {text}")
        self.actions[player.id] = text
        self.version += 1
        if s.status and street != self.street:
            self.actions.clear()
            self.log.append(f"{self.street}  ·  底池 {s.total_pot_amount}")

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
        for i, p in enumerate(self.players):
            rank = ""
            if p.id in revealed and len(self.board) == 5:
                high = pk.StandardHighHand.from_game("".join(revealed[p.id]), "".join(self.board))
                rank = LABELS[high.entry.label]
                if (high.entry.label == pk.Label.STRAIGHT_FLUSH
                        and {pk.Rank.TEN, pk.Rank.ACE} <= {c.rank for c in high.cards}):
                    rank = "皇家同花顺"
                self.best[p.id] = list(map(repr, high.cards))
            results.append(dict(id=p.id, name=p.name, delta=s.payoffs[i], stack=p.stack + s.payoffs[i],
                                cards=revealed.get(p.id, []), rank=rank, invested=invested[i]))
        summary = dict(hand=self.number, board=self.board, results=results, awards=awards,
                       log=self.log, dealer=self.dealer.id, small_blind=BLINDS[0])
        phh = pk.HandHistory.from_game_state(GAME, s).dumps()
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
        # Freeze the denominator before blinds. After settlement preview the next hand.
        limit = hand_limit(player.stack) if self.summary else s.starting_stacks[i]
        balance = player.stack if self.summary else player.stack + s.payoffs[i]
        return dict(cards=cards, stack=balance, handLimit=limit, available=limit if self.summary else s.stacks[i],
                    bet=s.bets[i], action=self.actions.get(pid, ""),
                    folded=pid in self.folded, dealer=self.dealer == player,
                    delta=result.get("delta"), rank=result.get("rank", ""),
                    best=self.best.get(pid, []),
                    tier=victory_tier(result, self.summary["small_blind"]) if self.summary else None)
