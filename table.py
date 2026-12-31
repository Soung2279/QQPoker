"""A single in-process table. Mutations are synchronous on the ASGI event loop."""

import logging
import random
import secrets
import sqlite3
import time
from collections import deque
from dataclasses import dataclass, field

from astrbot_plugin_qqpoker.records import highlights
from hand import BLINDS, HAND_CAP, HEX_POOL, Hand, hand_limit, hex_info
from hex_cards import RANKS
from hex_rewards import SNOW_REWARD
from store import FRAME_PRICES, NAMES, REFILL, WEEK, Player, refill_day, weekly_settlement_time

SEATS = 10
TURN_SECONDS = 25
RECONNECT_GRACE = 12
OFFLINE_LIMIT = 10 * 60
REACTION_SECONDS = 1
SNOW_SECONDS = .5
STICKERS = ("beg", "allin", "mercy", "shock")
TIP_SELECTION_SECONDS = 30
TIP_ANIMATION_SECONDS = 2.3
VOTE_SECONDS = 15
REVEAL_SECONDS = 2
HEX_NORMAL_HANDS = 3
INTRO_SECONDS = 4
OPENING_SECONDS = 3
REFRESH_SECONDS = 10


@dataclass
class HexVote:
    id: str
    target: bool
    roster: set[int]
    voters: list[int]
    round: int = 1
    votes: dict[int, bool] = field(default_factory=dict)
    outcome: str | None = None


@dataclass
class HexIntro:
    roster: set[int]
    selected: str
    upgrade_rank: str | None = None


class RejoinRequired(Exception):
    """A kicked player must explicitly return after the current hand."""


class Table:
    def __init__(self, store, announce=None, *, loop=None):
        self.store = store
        self.announce = announce
        self.number = store.last_hand()
        self.hand: Hand | None = None
        self.hex_active = False
        self.hex_remaining = HEX_NORMAL_HANDS
        self.last_hex: str | None = None
        self.hex_vote_pending = False
        self.vote: HexVote | None = None
        self.intro: HexIntro | None = None
        self.seats: list[Player | None] = [None] * SEATS
        self.online = {}
        self.offline = {}
        self.reserved = set()  # Only players already dealt in keep a disconnected seat.
        self.away = set()
        self.queue = []
        self.leaving = set()
        self.forced = set()
        self.room_sessions = {}
        self.missed = {}
        self.streaks = {}
        self.dealer = -1
        self.deadline = 0
        self.auto_after = 0
        self.paused_since = None
        self.events = deque(maxlen=60)
        self.event_no = 0
        self.next_bot = -1
        self.reaction_until = {}
        now = time.time()
        self.day = refill_day(now)
        self.weekly_due = weekly_settlement_time(now)
        if store.weekly_completed(self.weekly_due):
            self.weekly_due += WEEK
        self.loop = loop
        self.settlement_job = None
        self.settlement_version = 0
        self.weekly_retry = 0
        self.tip_pair = None
        self.tip_token = None
        self.tip_until = 0
        self.settle_diamonds(now)

    def notice(self, text, kind="info"):
        self.event_no += 1
        self.events.append(dict(id=self.event_no, text=text, kind=kind, time=time.time()))

    def people(self):
        return [p for p in self.seats if p]

    def ready(self):
        return [p for p in self.people() if (p.bot or p.id in self.online or p.id in self.reserved)
                and p.stack > 0 and p.id not in self.leaving]

    @property
    def settling(self):
        return self.settlement_job is not None or time.time() >= self.weekly_due

    def can_start(self, ready):
        if self.settling:
            return False
        return len(ready) >= 2 and any(p.id in self.online and p.id not in self.away for p in ready)

    def voter_ids(self, ready):
        return [p.id for p in ready if not p.bot and p.id in self.online and not self.managed(p)]

    def candidates(self):
        frozen = self.vote or self.intro
        return [p for p in self.ready() if not frozen or p.id in frozen.roster]

    def watching(self, p):
        frozen = self.vote or self.intro
        return (p in self.queue or bool(self.hand and p not in self.hand.players)
                or bool(frozen and p.id not in frozen.roster))

    def can_request_hex_vote(self, p):
        return (not self.vote and not self.intro and not self.hex_vote_pending and not self.settling
                and not self.watching(p) and p in self.seats and p.id not in self.leaving
                and p.stack > 0 and not p.bot and self.online.get(p.id) is p and not self.managed(p))

    def broke(self, p):
        if p.stack > 0 or p not in self.seats or p.id in self.away:
            return False
        h = self.hand
        return not h or bool(h.summary) or p not in h.players

    def refills_left(self, p):
        if self.broke(p):
            return self.store.refills_left(p, refill_day(time.time()))
        return None

    def can_refill(self, p):
        return bool(self.refills_left(p))

    def check_access(self, p, kind):
        if self.online.get(p.id) is not p:
            raise ValueError("请重新连接牌桌")
        if self.intro:
            raise ValueError("请等待海克斯介绍结束")
        if self.vote and kind != "hexVote":
            raise ValueError("模式选择期间仅可投票")
        if self.hand and self.hand.opening and kind not in ("redraw", "requestHexVote"):
            raise ValueError("请等待海克斯开场结束")
        if self.settling and kind in ("refill", "tipStart", "redeemFrame", "equipFrame"):
            raise ValueError("钻石结算中，请稍后再试")
        if self.watching(p):
            if kind == "join" and p not in self.seats and p not in self.queue:
                return
            if kind in ("refill", "sticker") and self.broke(p):
                return
            if kind == "leave" and not self.hand:
                return
            raise ValueError("本轮仅可观战和查看群聊")
        if p.id in self.away and kind not in ("resume", "leave", "history", "ranking"):
            raise ValueError("请先返回对局")

    def managed(self, p):
        return p.id in self.away or p.id in self.offline or p.id in self.forced

    def action_deadline(self):
        if self.paused_since is not None:
            return 0
        if not self.hand or not self.hand.actor:
            return self.deadline
        pid = self.hand.actor.id
        if pid in self.away:
            return min(self.deadline, self.auto_after)
        if pid in self.offline:
            grace = self.offline[pid] + RECONNECT_GRACE
            return min(self.deadline, max(grace, self.auto_after))
        return self.deadline

    def assign(self, p):
        occupied = [i for i, v in enumerate(self.seats) if v]
        def distance(i):
            return min((min(abs(i-j), SEATS-abs(i-j)) for j in occupied), default=0)
        index = max((i for i, v in enumerate(self.seats) if v is None), key=distance)
        self.seats[index] = p
        self.notice(f"{p.name} 已入座" + ("，下一手加入" if self.watching(p) else ""))

    def join(self, p):
        if p.id in self.forced:
            raise RejoinRequired
        if p in self.seats or p in self.queue:
            self.leaving.discard(p.id)
            return
        if None in self.seats:
            self.assign(p)
        else:
            self.queue.append(p)
            bot = next((b for b in self.people() if b.bot and b.id not in self.leaving), None)
            if bot and not self.vote and not self.intro:
                self.leave(bot)

    def leave(self, p, *, kicked=False):
        self.cancel_tip(p)
        if p in self.queue:
            self.queue.remove(p)
        if p not in self.seats:
            return
        if self.hand and p in self.hand.players and not (kicked and self.hand.summary):
            self.leaving.add(p.id)
        else:
            self.seats[self.seats.index(p)] = None
            self.forced.discard(p.id)
            if p.id not in self.online:
                self.room_sessions.pop(p.id, None)
            self.leaving.discard(p.id)
            self.offline.pop(p.id, None)
            self.reserved.discard(p.id)
            self.streaks.pop(p.id, None)
            self.away.discard(p.id)
            self.missed.pop(p.id, None)
            self.notice(f"{p.name} 已离座")
            if self.queue:
                self.assign(self.queue.pop(0))

    def kick(self, p):
        self.store.set_rejoin(p.id, True)
        self.room_sessions.pop(p.id, None)
        self.online.pop(p.id, None)
        self.offline.pop(p.id, None)
        self.away.discard(p.id)
        self.leave(p, kicked=True)
        if p.id in self.leaving:
            self.forced.add(p.id)
            self.notice(f"{p.name} 已被移出房间，本手托管弃牌")
        self.schedule()
        if self.hand and self.hand.actor is p:
            self.act("fold", away=True)

    def offline_expired(self, pid, now):
        return (pid in self.reserved and pid in self.offline
                and now - self.offline[pid] > OFFLINE_LIMIT)

    def connect(self, p, *, manual=False):
        # Reuse the live Player so that a reconnect does not replace a hand reference.
        existing = next((v for v in self.people() + self.queue if v.id == p.id), None)
        # A reconnect can arrive between the timeout and the next timer tick.
        if existing and self.offline_expired(p.id, time.time()):
            self.kick(existing)
            raise RejoinRequired
        if self.store.requires_rejoin(p.id):
            if not manual or p.id in self.forced:
                raise RejoinRequired
            self.store.set_rejoin(p.id, False)
        self.cancel_tip(p)
        if existing and p.qq:
            existing.name, existing.photo = p.name, p.photo
        p = existing or p
        self.online[p.id] = p
        self.room_sessions[p.id] = secrets.token_hex(12)
        self.offline.pop(p.id, None)
        self.away.discard(p.id)
        if not existing:
            self.join(p)
        self.schedule()
        return p

    def disconnect(self, p):
        self.cancel_tip(p)
        self.online.pop(p.id, None)
        if p in self.queue:
            self.queue.remove(p)
        if p in self.seats:
            self.offline[p.id] = time.time()
            self.missed.pop(p.id, None)
        else:
            self.room_sessions.pop(p.id, None)
        self.schedule()

    def schedule(self):
        if self.hand:
            if not self.hand.summary:
                # Finish a forced departure even if every remaining seat is managed.
                live = bool(self.forced) or any(
                    p.id in self.online and p.id not in self.away for p in self.people())
                if not live and self.paused_since is None:
                    self.paused_since = time.time()
                elif live and self.paused_since is not None:
                    self.deadline += time.time() - self.paused_since
                    self.paused_since = None
            return
        if self.intro or (self.vote and self.vote.outcome):
            return  # Finish the reveal before rechecking the frozen roster.
        if self.hex_vote_pending and not self.settling:
            self.hex_vote_pending = False
            if self.open_vote(self.ready(), not self.hex_active):
                return
        vote = self.vote
        if vote:
            # One live player may switch modes even while waiting for opponents.
            # Keep cast votes across reconnects, but only count live voters.
            vote.voters = self.voter_ids(self.candidates())
            if vote.voters and not self.settling:
                self.tally_vote()
                return
            self.vote = None
            self.deadline = 0
        if not self.can_start(self.ready()):
            self.deadline = 0
        elif not self.deadline:
            self.deadline = time.time() + 3

    def open_vote(self, ready, target, *, previous=None):
        voters = self.voter_ids(ready)
        if not voters:
            return False
        self.cancel_tip()
        roster = previous.roster if previous else {p.id for p in ready}
        self.vote = HexVote(secrets.token_hex(8), target, roster, voters,
                            round=previous.round + 1 if previous else 1)
        self.deadline = time.time() + VOTE_SECONDS
        return True

    def request_hex_vote(self, p, data):
        number = data.get("hand", self.number)
        target = not self.hex_active
        if type(number) is not int or number != self.number or data.get("target", target) is not target:
            raise ValueError("牌局或模式已更新，请重新发起投票")
        if not self.can_request_hex_vote(p):
            raise ValueError("当前无法发起模式投票")
        self.hex_vote_pending = True
        mode = "海克斯模式" if target else "普通德州"
        when = "本手结算后投票" if self.hand else "发起投票"
        self.notice(f"{p.name} 提议切换至{mode} · {when}")

    def cast_vote(self, p, data):
        vote = self.vote
        if (not vote or vote.outcome or vote.id != data.get("voteId")
                or time.time() >= self.deadline or self.settling):
            raise ValueError("本次投票已结束")
        if p.id not in vote.voters or p.id in vote.votes:
            raise ValueError("本轮无法重复投票或没有投票资格")
        agree = data.get("agree")
        if type(agree) is not bool:
            raise ValueError("请选择同意或拒绝")
        vote.votes[p.id] = agree
        self.tally_vote()

    def tally_vote(self):
        vote = self.vote
        ballots = [vote.votes.get(pid) for pid in vote.voters]
        now = time.time()
        if None in ballots and now < self.deadline:
            return
        yes, no = ballots.count(True), ballots.count(False)
        self.deadline = now + REVEAL_SECONDS
        result = f"同意 {yes} 票，拒绝 {no} 票"
        if yes > no:
            vote.outcome = "passed"
            self.hex_active = vote.target
            self.hex_remaining = HEX_NORMAL_HANDS
            if self.hex_active:
                for p in self.people():
                    if p.bot:
                        self.leave(p)
            self.notice(result + " · " + ("海克斯模式开启" if self.hex_active else "已切回普通德州"))
        elif yes == no and yes:
            vote.outcome = "tie"
            self.notice(result + " · 平票，重新投票")
        else:
            vote.outcome = "rejected" if no else "timeout"
            reason = result if no else "无人投票"
            self.notice(reason + " · 继续" + ("海克斯模式" if self.hex_active else "普通德州"))

    def start(self):
        """Advance from countdown, vote reveal or introduction to the next hand."""
        ready = self.candidates()
        if self.vote and self.vote.outcome == "tie" and not self.settling:
            if self.open_vote(ready, self.vote.target, previous=self.vote):
                return
        selected = self.intro.selected if self.intro else None
        upgrade_rank = self.intro.upgrade_rank if self.intro else None
        self.vote = None
        self.intro = None
        self.deadline = 0
        if not self.can_start(ready):
            self.schedule()
            return
        self.cancel_tip()
        if self.hex_active and self.hex_remaining == 0 and not selected:
            choices = tuple(kind for kind in HEX_POOL if kind != self.last_hex)
            selected = random.choice(choices or tuple(HEX_POOL))
            upgrade_rank = random.choice(RANKS) if selected == "upgrade" else None
            self.intro = HexIntro({p.id for p in ready}, selected, upgrade_rank)
            self.deadline = time.time() + INTRO_SECONDS
            self.notice(f"本手海克斯 · {hex_info(selected, upgrade_rank)['title']}")
            return
        self.dealer = next((self.dealer + i) % SEATS for i in range(1, SEATS+1)
                           if self.seats[(self.dealer + i) % SEATS] in ready)
        self.number += 1
        self.hand = Hand(self.number, ready, self.seats[self.dealer], selected, upgrade_rank=upgrade_rank)
        # A cancelled introduction never counts as a played hex hand.
        if selected:
            self.last_hex = selected
        # A full table may have received new waiters while the roster was frozen.
        bots = [p for p in ready if p.bot]
        for bot in bots[:len(self.queue)]:
            self.leave(bot)
        self.reserved.update(p.id for p in ready if not p.bot)
        self.notice(f"第 {self.number} 手开始 · {self.hand.dealer.name} 坐庄", "deal")
        for text in self.hand.log:
            self.notice(text, "bet")
        if self.hand.opening:
            for p in ready:
                if p.id in self.away and p.id in self.hand.redraws:
                    self.hand.redraw(p, random.randrange(2) if selected == "prism" else False)
            self.deadline = time.time() + (REFRESH_SECONDS if self.hand.redraws else OPENING_SECONDS)
        else:
            self.advance(1.3)

    def begin_betting(self):
        start = len(self.hand.log)
        self.hand.begin()
        for text in self.hand.log[start:]:
            self.notice(text, "bet")
        self.advance(.9 if self.hand.fate_queue else 0)
        if self.hand.actor and self.hand.actor.id in self.forced:
            self.act("fold", away=True)

    def advance(self, delay):
        h = self.hand
        if not h.state.status:
            h.settle(self.store)
            # Count settled hands only. A cancelled introduction is still due.
            if self.hex_active:
                self.hex_remaining = HEX_NORMAL_HANDS if h.hex_id else self.hex_remaining - 1
            self.settle_diamonds(time.time())
            winners = [r for r in h.summary["results"] if r["delta"] > 0]
            self.streaks = {r["id"]: self.streaks.get(r["id"], 0) + 1 for r in winners}
            names = "、".join(r["name"] for r in winners)
            self.notice(f"{names} 赢得底池" if winners else "平分底池", "win")
            for p in h.players:
                if p.id in self.forced:
                    self.leave(p, kicked=True)
            duration = 8 if h.hex_id == "duality" and h.board else 5
            self.deadline = time.time() + duration + delay
            if self.announce and highlights(h.summary, {p.id for p in h.players if p.qq}):
                self.announce(h.number)
        else:
            now = time.time()
            duration = random.uniform(1.2, 2.3) if h.actor.bot else TURN_SECONDS
            self.auto_after = now + delay + .5
            self.deadline = now + delay + duration

    def act(self, move, amount=None, timeout=False, *, away=False):
        self._act_once(move, amount, timeout, away)
        while self.hand.actor and self.hand.actor.id in self.forced:
            self._act_once("fold", None, False, True)

    def _act_once(self, move, amount, timeout, away):
        h = self.hand
        start, previous = len(h.log), len(h.board)
        was_fate = bool(h.fate_queue)
        pid = h.actor.id
        h.act(move, amount, timeout, away=away, store=self.store)
        if not was_fate or not timeout:
            self.missed[pid] = self.missed.get(pid, 0) + 1 if timeout else 0
        for text in h.log[start:]:
            self.notice(text, "fold" if move == "fold" and not was_fate else "bet")
        self.advance(.9 if h.fate_queue and not was_fate else .4 * (len(h.board) - previous))

    def finish(self):
        self.hand = None
        self.deadline = 0
        self.paused_since = None
        for p in self.people():
            if (p.id in self.leaving or self.missed.get(p.id, 0) >= 2
                    or (self.managed(p) and p.stack <= 0)):
                self.leave(p)
            elif p.bot and not p.stack:
                p.stack = REFILL
        self.schedule()
        if self.deadline and not self.vote:
            self.start()

    def settle_diamonds(self, now):
        job = self.settlement_job
        if job is not None:
            if not job.done():
                return False
            self.settlement_job = None
        else:
            if now < self.weekly_due or now < self.weekly_retry:
                return False
            # Skip missed weeks if the clock advanced while the table was paused.
            self.weekly_due = weekly_settlement_time(now)
            if now < self.weekly_due:
                self.schedule()
                return True
            if self.hand and not self.hand.summary:
                return False
            if self.vote or self.intro:
                self.vote = None
                self.intro = None
                self.deadline = 0
            if self.loop:
                self.settlement_job = self.loop.run_in_executor(None, self.store.settle_diamonds, self.weekly_due)
                self.schedule()
                return True
        try:
            balances = job.result() if job else self.store.settle_diamonds(self.weekly_due)
        except sqlite3.Error:
            logging.exception("Diamond settlement failed")
            self.weekly_retry = now + 1
            self.schedule()
            return True
        self.weekly_due += WEEK
        self.settlement_version += 1
        members = {p.id: p for p in self.people() + self.queue}
        members.update(self.online)
        for pid, player in members.items():
            if pid in balances:
                player.stack, player.diamonds = balances[pid]
        self.schedule()
        return True

    def tick(self):
        now = time.time()
        changed = self.settle_diamonds(now)
        day = refill_day(now)
        if day != self.day:
            self.day = day
            changed = changed or any(self.broke(p) for p in self.online.values())
        if self.tip_until and time.monotonic() >= self.tip_until:
            self.clear_tip()
            changed = True
        for p in self.people():
            if self.offline_expired(p.id, now):
                self.kick(p)
                changed = True
            elif (p.id in self.offline and now - self.offline[p.id] > RECONNECT_GRACE
                    and (p.id not in self.reserved or p.stack <= 0)
                    and (not self.hand or p not in self.hand.players)):
                self.leave(p)
                changed = True
        if not self.online and not self.hand:
            for p in self.people():
                if p.bot and not self.offline:
                    self.leave(p)
                    changed = True
        deadline = self.action_deadline()
        if deadline and now >= deadline:
            if self.vote and not self.vote.outcome:
                self.tally_vote()
            elif not self.hand:
                self.start()
            elif self.hand.opening:
                self.begin_betting()
            elif self.hand.summary:
                self.finish()
            elif self.hand.fate_queue:
                managed = self.managed(self.hand.actor)
                self.act("pass", away=managed, timeout=not managed)
            elif self.hand.actor.bot:
                self.act(*self.hand.bot_action())
            elif self.managed(self.hand.actor):
                self.act("fold", away=True)
            else:
                self.act("fold" if self.hand.legal()["call"] else "call", timeout=True)
            changed = True
        return changed

    def clear_tip(self):
        self.tip_pair = self.tip_token = None
        self.tip_until = 0

    def cancel_tip(self, p=None):
        if self.tip_pair and (p is None or p.id in self.tip_pair):
            self.clear_tip()

    def can_receive_tip(self, player):
        return (not player.bot and not self.managed(player) and player.id not in self.leaving
                and (not self.watching(player) or self.broke(player)))

    def tip_target(self, p, target):
        recipient = self.online.get(target) if type(target) is int else None
        if (not recipient or p not in self.seats or recipient not in self.seats
                or target == p.id or not self.can_receive_tip(recipient)):
            raise ValueError("请向其他在线在座玩家打赏")
        return recipient

    @property
    def snowing(self):
        h = self.hand
        return bool(h and h.hex_id == "snow" and not h.opening and not h.summary)

    def reaction_deadlines(self, pid):
        # A throw may be repeated sooner, but never shortens the cooldown
        # of stickers, tips or any interaction after settlement.
        throw, other = self.reaction_until.get(pid, (0, 0))
        return (throw if self.snowing else other), other

    def check_cooldown(self, p, now, *, throwing=False):
        throw, other = self.reaction_deadlines(p.id)
        if (throw if throwing else other) > now:
            raise ValueError("表情冷却中，请稍后再试")

    def begin_tip(self, p, target):
        now = time.monotonic()
        self.check_cooldown(p, now)
        if self.tip_until > now:
            raise ValueError("本桌已有打赏进行中")
        self.tip_target(p, target)
        if not p.tip_limit:
            raise ValueError("当前可打赏额度为 0")
        self.tip_pair = (p.id, target)
        self.tip_token = secrets.token_urlsafe(16)
        self.tip_until = now + TIP_SELECTION_SECONDS

    def react(self, p, data):
        target, item = data.get("target"), data.get("item")
        sticker = item in STICKERS
        throwing = item in ("flower", "tomato", "egg")
        self.check_access(p, "sticker" if sticker else "reaction")
        if p not in self.seats or type(target) is not int:
            raise ValueError("请选择在座玩家")
        if sticker:
            if target != p.id:
                raise ValueError("只能在自己的头像上发表情")
        elif item == "tip":
            if self.settling:
                raise ValueError("钻石结算中，请稍后再试")
            recipient = self.tip_target(p, target)
        elif throwing:
            recipient = next((v for v in self.people() if v.id == target), None)
            if target == p.id or not recipient or self.watching(recipient) or self.managed(recipient):
                raise ValueError("请向其他在座玩家发送表情")
        else:
            raise ValueError("未知表情")
        now = time.monotonic()
        self.check_cooldown(p, now, throwing=throwing)
        event = dict(type="reaction", sender=p.id, target=target, item=item)
        if item == "tip":
            if (self.tip_pair != (p.id, target) or self.tip_until <= now
                    or self.tip_token != data.get("token")):
                raise ValueError("打赏已结束，请重新选择")
            amount = data.get("amount")
            self.store.tip(p, recipient, amount)
            self.tip_pair = self.tip_token = None
            self.tip_until = time.monotonic() + TIP_ANIMATION_SECONDS
            event["amount"] = amount
            self.notice(f"{p.name} 向 {recipient.name} 打赏了 {amount:,} 筹码", "tip")
            self.schedule()
        elif throwing and self.snowing:
            # A zero reward still marks a snow throw for cooldown and animation.
            event["reward"] = 0
            if self.hand.snow_throws_left[p.id]:
                try:
                    self.store.snow_reward(p, recipient, SNOW_REWARD)
                except sqlite3.Error:
                    raise ValueError("互动奖励写入失败，表情未发送，请重试") from None
                self.hand.snow_throws_left[p.id] -= 1
                rewards = self.hand.snow_rewards
                for pid in (p.id, target):
                    rewards[pid] = rewards.get(pid, 0) + SNOW_REWARD
                event["reward"] = SNOW_REWARD
        delay = SNOW_SECONDS if "reward" in event else REACTION_SECONDS
        now, sent = time.monotonic(), time.time()
        self.reaction_until = {k: v for k, v in self.reaction_until.items() if v[1] > now}
        self.reaction_until[p.id] = (now + delay, now + REACTION_SECONDS)
        event["readyAt"] = sent + delay
        event["otherReadyAt"] = sent + REACTION_SECONDS
        return event

    def command(self, p, data):
        kind = data.get("type")
        self.check_access(p, kind)
        h = self.hand
        if kind == "requestHexVote":
            self.request_hex_vote(p, data)
        elif kind == "hexVote":
            self.cast_vote(p, data)
        elif kind == "redraw":
            if (not h or type(data.get("hand")) is not int or h.number != data["hand"]
                    or time.time() >= self.deadline or self.managed(p)):
                raise ValueError("本手刷新已结束")
            if "index" in data and "refresh" in data:
                raise ValueError("请按本手规则选择刷新方式")
            h.redraw(p, data.get("index" if h.hex_id == "prism" else "refresh"))
            if "pending" not in h.redraws.values():
                self.deadline = time.time() + .85
        elif kind == "move":
            if (not h or h.actor != p or self.managed(p) or self.paused_since is not None
                    or type(data.get("hand")) is not int or h.number != data["hand"]
                    or type(data.get("version")) is not int or h.version != data["version"]
                    or time.time() >= self.deadline):
                raise ValueError("行动已更新，请以当前牌桌为准")
            self.act(data.get("move"), data.get("amount"))
        elif kind in ("redeemFrame", "equipFrame"):
            self.store.set_frame(p, data.get("frame"), redeem=kind == "redeemFrame")
        elif kind == "tipStart":
            self.begin_tip(p, data.get("target"))
        elif kind == "tipCancel":
            if self.tip_pair == (p.id, data.get("target")):
                self.clear_tip()
        elif kind == "addBot":
            if self.hex_active:
                raise ValueError("海克斯模式下无法添加陪练")
            if p not in self.seats or None not in self.seats or self.queue:
                raise ValueError("没有可用的陪练座位")
            # Nine animal portraits can cover nine bots alongside a human.
            used = {v.avatar for v in self.people() if v.bot}
            choices = [i for i in range(len(NAMES)) if i not in used]
            taken = {v.avatar for v in self.people()}
            avatar = next((i for i in choices if i not in taken), choices[0])
            self.assign(Player(self.next_bot, NAMES[avatar] + "教练", avatar))
            self.next_bot -= 1
        elif kind == "removeBot":
            bot = next((v for v in self.people() if v.bot and v.id == data.get("id")), None)
            if not bot or p not in self.seats:
                raise ValueError("陪练已离座")
            self.leave(bot)
        elif kind == "edit":
            if p.qq:
                raise ValueError("QQ 资料由群名片和头像同步")
            name, avatar = data.get("name"), data.get("avatar")
            if (not isinstance(name, str) or not name.strip() or len(name) > 10
                    or not name.isprintable() or type(avatar) is not int or not 0 <= avatar < len(NAMES)):
                raise ValueError("请输入 1 至 10 字的昵称并选择头像")
            self.store.edit(p, name.strip(), avatar)
        elif kind == "away":
            if p.id not in self.reserved or p.id in self.leaving or p.stack <= 0:
                raise ValueError("参战后才可暂离托管")
            self.cancel_tip(p)
            self.away.add(p.id)
            self.missed.pop(p.id, None)
            self.notice(f"{p.name} 已暂离，托管弃牌")
        elif kind == "resume":
            if p.id not in self.away:
                raise ValueError("当前未托管")
            self.away.remove(p.id)
            self.notice(f"{p.name} 已返回对局")
        elif kind == "leave":
            self.away.discard(p.id)
            self.leave(p)
        elif kind == "join":
            self.missed[p.id] = 0
            self.join(p)
        elif kind == "refill":
            if not self.broke(p):
                raise ValueError("仅在筹码用尽并结算后可以补充")
            if data.get("balance", p.stack) != p.stack:
                raise ValueError("筹码余额已更新")
            self.store.refill(p)
            if self.watching(p) and not self.broke(p):
                self.cancel_tip(p)
            self.join(p)
        else:
            raise ValueError("未知操作")
        if kind != "hexVote":
            self.schedule()

    def view(self, p):
        h = self.hand
        seats = []
        for v in self.seats:
            if not v:
                seats.append(None)
                continue
            active = bool(h and v in h.players)
            seat = dict(**v.profile(), active=active, offline=not v.bot and v.id not in self.online,
                        canReceiveTip=self.can_receive_tip(v),
                        streak=self.streaks.get(v.id, 0),
                        away=v.id in self.away, leaving=v.id in self.leaving)
            if active:
                seat.update(h.seat_view(v, p.id))
            else:
                seat["available"] = seat["handLimit"] = hand_limit(v.stack)
            seats.append(seat)
        throw, other = self.reaction_deadlines(p.id)
        mono, now = time.monotonic(), time.time()
        watching = self.watching(p)
        left = self.refills_left(p)
        tip = None
        if self.tip_pair and self.tip_pair[0] == p.id:
            tip = dict(target=self.tip_pair[1], token=self.tip_token,
                       expires=time.time() + self.tip_until - time.monotonic())
        phase = ("result" if h.summary else "play") if h else "starting" if self.deadline else "idle"
        mechanism = h.hex_view() if h else None
        if self.snowing and not watching:
            mechanism["snowThrowsLeft"] = h.snow_throws_left[p.id]
        if h and h.fate_queue and h.actor == p and not self.managed(p):
            mechanism["fate"]["max"] = h.fate_limit()
        if h and h.opening:
            phase = "opening"
        ballot = None
        if self.intro:
            phase = "intro"
            mechanism = hex_info(self.intro.selected, self.intro.upgrade_rank)
        elif self.vote:
            vote = self.vote
            phase = "reveal" if vote.outcome else "voting"
            ballot = dict(id=vote.id, target=vote.target, outcome=vote.outcome, round=vote.round,
                          solo=sum(not v.bot for v in self.candidates()) < 2,
                          voters=[dict(id=pid, agree=vote.votes.get(pid)) for pid in vote.voters])
        return dict(type="table", me=p.profile(), seats=seats, hand=self.number, blinds=BLINDS,
                    framePrices=FRAME_PRICES, ownedFrames=p.owned_frames.copy(),
                    weeklyDue=self.weekly_due, settling=self.settling, settlementVersion=self.settlement_version,
                    handCap=h.cap if h and not h.summary else HAND_CAP,
                    refillAmount=REFILL, turnSeconds=TURN_SECONDS,
                    watchOnly=watching, paused=self.paused_since is not None,
                    canRefill=bool(left), refillsLeft=left,
                    tip=tip, tipBusy=self.tip_until > time.monotonic(), tipLimit=p.tip_limit,
                    reactionReadyAt=now + (throw - mono) if throw > mono else 0,
                    reactionOtherReadyAt=now + (other - mono) if other > mono else 0,
                    phase=phase, hexVote=ballot, hexActive=self.hex_active, hex=mechanism,
                    hexCycle=dict(normalHands=HEX_NORMAL_HANDS, remaining=self.hex_remaining) if self.hex_active else None,
                    hexVotePending=self.hex_vote_pending, canRequestHexVote=self.can_request_hex_vote(p),
                    queue=self.queue.index(p)+1 if p in self.queue else 0,
                    now=now, deadline=self.action_deadline(), events=list(self.events),
                    version=h.version if h else 0, board=h.board if h else [],
                    actor=h.actor.id if h and h.actor else None, street=h.street if h else "",
                    legal=h.legal() if h and h.actor == p and not self.managed(p) else None,
                    awards=h.summary["awards"] if h and h.summary else [],
                    pot=h.state.total_pot_amount if h else 0)
