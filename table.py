"""A single in-process table. Mutations are synchronous on the ASGI event loop."""

import random
import time
from collections import deque

from astrbot_plugin_qqpoker.records import highlights
from hand import BLINDS, HAND_CAP, Hand
from store import NAMES, REFILL, Player

SEATS = 10
TURN_SECONDS = 25
RECONNECT_GRACE = 12
REACTION_SECONDS = 1


class Table:
    def __init__(self, store, announce=None):
        self.store = store
        self.announce = announce
        self.number = store.last_hand()
        self.hand: Hand | None = None
        self.seats: list[Player | None] = [None] * SEATS
        self.online = {}
        self.offline = {}
        self.reserved = set()  # Only players already dealt in keep a disconnected seat.
        self.away = set()
        self.queue = []
        self.leaving = set()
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

    def notice(self, text, kind="info"):
        self.event_no += 1
        self.events.append(dict(id=self.event_no, text=text, kind=kind, time=time.time()))

    def people(self):
        return [p for p in self.seats if p]

    def ready(self):
        return [p for p in self.people() if (p.bot or p.id in self.online or p.id in self.reserved)
                and p.stack and p.id not in self.leaving]

    def can_start(self, ready):
        return len(ready) >= 2 and any(p.id in self.online and p.id not in self.away for p in ready)

    def watching(self, p):
        return p in self.queue or bool(self.hand and p not in self.hand.players)

    def can_refill(self, p):
        if p.stack or p in self.queue or p.id in self.away:
            return False
        h = self.hand
        return not h or bool(h.summary) or (p not in h.players and p.id in self.reserved)

    def check_access(self, p, kind):
        if self.online.get(p.id) is not p:
            raise ValueError("请重新连接牌桌")
        if self.watching(p):
            if kind == "join" and p not in self.seats and p not in self.queue:
                return
            if kind == "refill" and self.can_refill(p):
                return
            if kind == "leave" and not self.hand:
                return
            raise ValueError("本轮仅可观战和查看群聊")
        if p.id in self.away and kind not in ("resume", "leave", "history", "ranking"):
            raise ValueError("请先返回对局")

    def managed(self, p):
        return p.id in self.away or p.id in self.offline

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
        self.notice(f"{p.name} 已入座" + ("，下一手加入" if self.hand else ""))

    def join(self, p):
        if p in self.seats or p in self.queue:
            self.leaving.discard(p.id)
            return
        if None in self.seats:
            self.assign(p)
        else:
            self.queue.append(p)
            bot = next((b for b in self.people() if b.bot and b.id not in self.leaving), None)
            if bot:
                self.leave(bot)

    def leave(self, p):
        if p in self.queue:
            self.queue.remove(p)
        if p not in self.seats:
            return
        if self.hand and p in self.hand.players:
            self.leaving.add(p.id)
        else:
            self.seats[self.seats.index(p)] = None
            self.leaving.discard(p.id)
            self.offline.pop(p.id, None)
            self.reserved.discard(p.id)
            self.streaks.pop(p.id, None)
            self.away.discard(p.id)
            self.missed.pop(p.id, None)
            self.notice(f"{p.name} 已离座")
            if self.queue:
                self.assign(self.queue.pop(0))

    def connect(self, p):
        # Reuse the live Player so that a reconnect does not replace a hand reference.
        existing = next((v for v in self.people() + self.queue if v.id == p.id), None)
        if existing and p.qq:
            existing.name, existing.photo = p.name, p.photo
        p = existing or p
        self.online[p.id] = p
        self.offline.pop(p.id, None)
        self.away.discard(p.id)
        if not existing:
            self.join(p)
        self.schedule()
        return p

    def disconnect(self, p):
        self.online.pop(p.id, None)
        if p in self.queue:
            self.queue.remove(p)
        if p in self.seats:
            self.offline[p.id] = time.time()
            self.missed.pop(p.id, None)
        self.schedule()

    def schedule(self):
        if self.hand:
            if not self.hand.summary:
                live = any(p.id in self.online and p.id not in self.away for p in self.people())
                if not live and self.paused_since is None:
                    self.paused_since = time.time()
                elif live and self.paused_since is not None:
                    self.deadline += time.time() - self.paused_since
                    self.paused_since = None
            return
        ready = self.ready()
        if not self.can_start(ready):
            self.deadline = 0
        elif not self.deadline:
            self.deadline = time.time() + 3

    def start(self):
        ready = self.ready()
        if not self.can_start(ready):
            self.deadline = 0
            return
        self.dealer = next((self.dealer + i) % SEATS for i in range(1, SEATS+1)
                           if self.seats[(self.dealer + i) % SEATS] in ready)
        self.number += 1
        self.hand = Hand(self.number, ready, self.seats[self.dealer])
        self.reserved.update(p.id for p in ready if not p.bot)
        self.notice(f"第 {self.number} 手开始 · {self.hand.dealer.name} 坐庄", "deal")
        for text in self.hand.log:
            self.notice(text, "bet")
        self.advance(1.3)

    def advance(self, delay):
        h = self.hand
        if not h.state.status:
            h.settle(self.store)
            winners = [r for r in h.summary["results"] if r["delta"] > 0]
            self.streaks = {r["id"]: self.streaks.get(r["id"], 0) + 1 for r in winners}
            names = "、".join(r["name"] for r in winners)
            self.notice(f"{names} 赢得底池" if winners else "平分底池", "win")
            self.deadline = time.time() + 5 + delay
            if self.announce and highlights(h.summary, {p.id for p in h.players if p.qq}):
                self.announce(h.number)
        else:
            now = time.time()
            duration = random.uniform(1.2, 2.3) if h.actor.bot else TURN_SECONDS
            self.auto_after = now + delay + .5
            self.deadline = now + delay + duration

    def act(self, move, amount=None, timeout=False, *, away=False):
        h = self.hand
        start, previous = len(h.log), len(h.board)
        pid = h.actor.id
        h.act(move, amount, timeout, away=away)
        self.missed[pid] = self.missed.get(pid, 0) + 1 if timeout else 0
        for text in h.log[start:]:
            self.notice(text, "fold" if move == "fold" else "bet")
        self.advance(.4 * (len(h.board) - previous))

    def finish(self):
        self.hand = None
        self.deadline = 0
        self.paused_since = None
        for p in self.people():
            if (p.id in self.leaving or self.missed.get(p.id, 0) >= 2
                    or (self.managed(p) and not p.stack)):
                self.leave(p)
            elif p.bot and not p.stack:
                p.stack = REFILL
        self.schedule()
        if self.deadline:
            self.start()

    def tick(self):
        now, changed = time.time(), False
        for p in self.people():
            if (p.id in self.offline and now - self.offline[p.id] > RECONNECT_GRACE
                    and (p.id not in self.reserved or not p.stack)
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
            if not self.hand:
                self.start()
            elif self.hand.summary:
                self.finish()
            elif self.hand.actor.bot:
                self.act(*self.hand.bot_action())
            elif self.managed(self.hand.actor):
                self.act("fold", away=True)
            else:
                self.act("fold" if self.hand.legal()["call"] else "call", timeout=True)
            changed = True
        return changed

    def react(self, p, data):
        self.check_access(p, "reaction")
        target, item = data.get("target"), data.get("item")
        if (p not in self.seats
                or type(target) is not int or target == p.id
                or not any(v.id == target and not self.watching(v) and not self.managed(v)
                           for v in self.people())):
            raise ValueError("请向其他在座玩家发送表情")
        if item not in ("flower", "tomato", "egg"):
            raise ValueError("未知表情")
        now = time.monotonic()
        if self.reaction_until.get(p.id, 0) > now:
            raise ValueError("表情冷却中，请稍后再试")
        self.reaction_until = {k: v for k, v in self.reaction_until.items() if v > now}
        self.reaction_until[p.id] = now + REACTION_SECONDS
        return dict(type="reaction", sender=p.id, target=target, item=item,
                    readyAt=time.time() + REACTION_SECONDS)

    def command(self, p, data):
        kind = data.get("type")
        self.check_access(p, kind)
        h = self.hand
        if kind == "move":
            if (not h or h.actor != p or h.number != data.get("hand") or
                    h.version != data.get("version") or time.time() >= self.deadline):
                raise ValueError("行动已更新，请以当前牌桌为准")
            self.act(data.get("move"), data.get("amount"))
        elif kind == "addBot":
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
            if p.id not in self.reserved or p.id in self.leaving or not p.stack:
                raise ValueError("参战后才可暂离托管")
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
            if not self.can_refill(p):
                raise ValueError("仅在筹码用尽并结算后可以补充")
            self.store.refill(p)
            self.join(p)
        else:
            raise ValueError("未知操作")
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
                        available=min(v.stack, HAND_CAP), streak=self.streaks.get(v.id, 0),
                        away=v.id in self.away, leaving=v.id in self.leaving)
            if active:
                seat.update(h.seat_view(v, p.id))
            seats.append(seat)
        remaining = self.reaction_until.get(p.id, 0) - time.monotonic()
        watching = self.watching(p)
        return dict(type="table", me=p.profile(), seats=seats, hand=self.number, blinds=BLINDS,
                    handCap=HAND_CAP, refillAmount=REFILL, turnSeconds=TURN_SECONDS,
                    watchOnly=watching, paused=self.paused_since is not None,
                    canRefill=self.can_refill(p),
                    reactionReadyAt=time.time() + remaining if remaining > 0 else 0,
                    phase=("result" if h.summary else "play") if h else "starting" if self.deadline else "idle",
                    queue=self.queue.index(p)+1 if p in self.queue else 0,
                    now=time.time(), deadline=self.action_deadline(), events=list(self.events),
                    version=h.version if h else 0, board=h.board if h else [],
                    actor=h.actor.id if h and h.actor else None, street=h.street if h else "",
                    legal=h.legal() if h and h.actor == p and not self.managed(p) else None,
                    awards=h.summary["awards"] if h and h.summary else [],
                    pot=h.state.total_pot_amount if h else 0)
