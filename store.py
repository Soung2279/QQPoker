"""Private, local identities and atomic hand settlement."""

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import closing, nullcontext
from dataclasses import dataclass, field
from pathlib import Path

from astrbot_plugin_qqpoker.records import round_stats
from hand import replay_investments

FRAME_PRICES = {"low": 3, "medium": 5, "high": 10, "gilt": 15}
DIAMOND_COST = 10_000
WEEKLY_STACK = 5_000
WEEK = 7 * 86400
# The first Sunday after the Unix epoch at 10:00 Beijing time (02:00 UTC).
SUNDAY_10 = 3 * 86400 + 2 * 3600
BUY_IN = 1000
REFILL = 2000
DAILY_REFILLS = 3
TIP_ALLOWANCE = 3000
NAMES = ("阿柴", "赤狐", "小麦", "大熊", "夜枭", "阿灰", "团子", "阿狸", "栗子")


def weekly_settlement_time(now):
    """Sunday 10:00 of the current Monday–Sunday week in Beijing."""
    monday = SUNDAY_10 - (6 * 24 + 10) * 3600
    return SUNDAY_10 + ((int(now) - monday) // WEEK) * WEEK


def refill_day(now):
    """Epoch time at midnight in Beijing. Credits are stored in UTC."""
    return (int(now) + 8 * 3600) // 86400 * 86400 - 8 * 3600


@dataclass
class Player:
    id: int
    name: str
    avatar: int
    stack: int = BUY_IN
    score: int = 0
    hands: int = 0
    wins: int = 0
    qq: str | None = field(default=None, repr=False)
    diamonds: int = 0
    frame: str = "base"
    owned_frames: list[str] = field(default_factory=list, init=False)
    photo: str | None = field(default=None, init=False)
    tip_net: int = field(default=0, init=False)
    counted_score: int = field(default=0, init=False)
    rate_sum: float = field(default=0.0, init=False)
    rate_base: int = field(default=0, init=False)

    @property
    def bot(self):
        return self.id < 0

    @property
    def tip_limit(self):
        return max(0, self.score + self.tip_net + TIP_ALLOWANCE)

    def profile(self):
        rated = self.hands - self.rate_base
        return dict(id=self.id, name=self.name, avatar=self.avatar, bot=self.bot,
                    member=self.qq is not None, photo=self.photo,
                    stack=self.stack, frame=self.frame, diamonds=self.diamonds, score=self.score, hands=self.hands, wins=self.wins,
                    average=self.counted_score / self.hands if self.hands else 0.0,
                    rate=self.rate_sum / rated if rated > 0 else 0.0)


class Store:
    def __init__(self, path: Path, photos=None):
        self.path = path
        self.photos = photos
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS players(
                id INTEGER PRIMARY KEY, identity TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                avatar INTEGER NOT NULL, stack INTEGER NOT NULL CHECK(stack >= 0),
                score INTEGER DEFAULT 0, hands INTEGER DEFAULT 0, wins INTEGER DEFAULT 0,
                rate_sum REAL NOT NULL DEFAULT 0, rate_base INTEGER NOT NULL DEFAULT 0,
                counted_score INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS weekly_settlements(
                scheduled INTEGER PRIMARY KEY, completed TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS hands(
                id INTEGER PRIMARY KEY, ended TEXT DEFAULT CURRENT_TIMESTAMP,
                summary TEXT NOT NULL, private_phh TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS results(
                hand INTEGER, player INTEGER, cards TEXT, delta INTEGER, ending INTEGER,
                invested INTEGER NOT NULL CHECK(invested >= 0),
                PRIMARY KEY(hand,player)
            );
            CREATE INDEX IF NOT EXISTS by_player ON results(player,hand);
            CREATE TABLE IF NOT EXISTS credits(
                player INTEGER, amount INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS credits_by_player ON credits(player);
            CREATE TABLE IF NOT EXISTS tips(
                sender INTEGER NOT NULL, recipient INTEGER NOT NULL CHECK(sender != recipient),
                amount INTEGER NOT NULL CHECK(amount > 0), created TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS tips_by_sender ON tips(sender, amount);
            CREATE TABLE IF NOT EXISTS ranking_base(
                player INTEGER PRIMARY KEY, last_hand INTEGER NOT NULL,
                score INTEGER NOT NULL, hands INTEGER NOT NULL, wins INTEGER NOT NULL,
                sent INTEGER NOT NULL, times INTEGER NOT NULL
            );
        """)
        with self.db as db:
            db.execute("BEGIN")
            # Existing files enforce stack >= 0. Keep the negative portion separately.
            if not any(row["name"] == "debt" for row in db.execute("PRAGMA table_info(players)")):
                db.execute("ALTER TABLE players ADD COLUMN debt INTEGER NOT NULL DEFAULT 0 CHECK(debt >= 0)")
            if not any(row["name"] == "qq" for row in db.execute("PRAGMA table_info(players)")):
                db.execute("ALTER TABLE players ADD COLUMN qq TEXT")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS by_qq ON players(qq) WHERE qq IS NOT NULL")
            if not any(row["name"] == "invested" for row in db.execute("PRAGMA table_info(results)")):
                db.execute("ALTER TABLE results ADD COLUMN invested INTEGER NOT NULL DEFAULT 0 CHECK(invested >= 0)")
                for row in db.execute("SELECT id,summary,private_phh FROM hands"):
                    players = json.loads(row["summary"])["results"]
                    amounts = replay_investments(row["private_phh"])
                    db.executemany("UPDATE results SET invested=? WHERE hand=? AND player=?",
                                   ((amount, row["id"], p["id"]) for p, amount in
                                    zip(players, amounts, strict=True) if p["id"] > 0))
            columns = {row["name"] for row in db.execute("PRAGMA table_info(players)")}
            if "tip_net" not in columns:
                # The old score included both sides of every tip. Preserve the score
                # reset and the original spending limit without replaying any chips.
                db.execute("ALTER TABLE players ADD COLUMN tip_net INTEGER NOT NULL DEFAULT 0")
                db.execute("""
                    UPDATE players SET tip_net=t.net, score=score-t.net
                    FROM (
                        SELECT player, sum(delta) AS net FROM (
                            SELECT sender AS player, -amount AS delta FROM tips
                            UNION ALL
                            SELECT recipient, amount FROM tips
                        ) GROUP BY player
                    ) AS t WHERE players.id=t.player""")
            if "diamonds" not in columns:
                db.execute("ALTER TABLE players ADD COLUMN diamonds INTEGER NOT NULL DEFAULT 0 CHECK(diamonds >= 0)")
            if "frame" not in columns:
                db.execute("ALTER TABLE players ADD COLUMN frame TEXT NOT NULL DEFAULT 'base'")
                db.execute("ALTER TABLE players ADD COLUMN owned_frames TEXT NOT NULL DEFAULT '[]'")
            if "requires_rejoin" not in columns:
                db.execute("ALTER TABLE players ADD COLUMN requires_rejoin INTEGER NOT NULL DEFAULT 0")
            if "rate_sum" not in columns:
                db.execute("ALTER TABLE players ADD COLUMN rate_sum REAL NOT NULL DEFAULT 0")
                # Only reclassify existing results. Never replay a payout or a credit.
                db.execute("""
                    UPDATE players AS p SET (hands,wins,rate_sum) = (
                        SELECT count(*), coalesce(sum(r.delta>0),0),
                               total(CASE WHEN r.delta=0 THEN 0.0 ELSE 100.0*r.invested/r.delta END)
                        FROM results r JOIN hands h ON r.hand=h.id
                        WHERE r.player=p.id AND json_array_length(h.summary,'$.board') >=
                            CASE json_extract(h.summary,'$.hex.id') WHEN 'basic' THEN 1 ELSE 3 END
                    )""")
            if "rate_base" not in columns:
                db.execute("ALTER TABLE players ADD COLUMN rate_base INTEGER NOT NULL DEFAULT 0")
            if "counted_score" not in columns:
                db.execute("ALTER TABLE players ADD COLUMN counted_score INTEGER NOT NULL DEFAULT 0")
                # Lifetime earnings include hands before the return-rate reset.
                db.execute("""
                    UPDATE players AS p SET counted_score = (
                        SELECT coalesce(sum(r.delta),0)
                        FROM results r JOIN hands h ON r.hand=h.id
                        WHERE r.player=p.id AND json_array_length(h.summary,'$.board') >=
                            CASE json_extract(h.summary,'$.hex.id') WHEN 'basic' THEN 1 ELSE 3 END
                    )""")
            if not {"rate_sum", "rate_base", "counted_score", "diamonds"} <= columns:
                db.execute("DROP VIEW IF EXISTS player_profiles")
            db.execute("""
                CREATE VIEW IF NOT EXISTS player_profiles AS
                SELECT qq,name,hands,score,coalesce(rate_sum / nullif(hands-rate_base,0),0.0) AS rate,
                       coalesce(1.0 * counted_score / nullif(hands,0),0.0) AS average, diamonds
                FROM players WHERE qq IS NOT NULL""")

    def weekly_completed(self, scheduled):
        return self.db.execute("SELECT 1 FROM weekly_settlements WHERE scheduled=?",
                               (scheduled,)).fetchone() is not None

    def settle_diamonds(self, scheduled=None):
        # The unique marker and all conversions commit or roll back together.
        # File-backed tables run this on a worker with its own SQLite connection.
        connection = nullcontext(self.db) if self.path == Path(":memory:") else closing(sqlite3.connect(self.path))
        with connection as db, db:
            if scheduled is not None:
                marker = db.execute("INSERT OR IGNORE INTO weekly_settlements(scheduled) VALUES(?)",
                                    (scheduled,))
                if not marker.rowcount:
                    return {}
            rows = db.execute("""
                UPDATE players SET diamonds=diamonds + max(stack - debt, 0) / ?,
                                   stack=?, debt=0
                RETURNING id, stack, diamonds
            """, (DIAMOND_COST, WEEKLY_STACK)).fetchall()
        return {pid: (balance, diamonds) for pid, balance, diamonds in rows}

    def find(self, token):
        if not isinstance(token, str) or len(token) != 43:
            return None
        row = self.db.execute("SELECT * FROM players WHERE identity=?",
                              (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        return self._player(row) if row else None

    def login(self, token):
        existing = self.find(token)
        if existing:
            return existing, token
        with self.db as db:
            token = secrets.token_urlsafe(32)
            key = hashlib.sha256(token.encode()).hexdigest()
            uid = db.execute("INSERT INTO players(identity,name,avatar,stack) VALUES(?,'',0,?)",
                             (key, BUY_IN)).lastrowid
            avatar = (uid - 1) % len(NAMES)
            name = NAMES[avatar] + (str(uid) if uid > len(NAMES) else "")
            db.execute("UPDATE players SET name=?,avatar=? WHERE id=?", (name, avatar, uid))
            db.execute("INSERT INTO credits(player,amount) VALUES(?,?)", (uid, BUY_IN))
        return Player(uid, name, avatar), token

    def _new_member(self, qq, name, identity):
        uid = self.db.execute("""INSERT INTO players(identity,name,avatar,stack,qq)
                                 VALUES(?,?,?,?,?)""",
                              (identity, name, int(qq) % len(NAMES), BUY_IN, qq)).lastrowid
        self.db.execute("INSERT INTO credits(player,amount) VALUES(?,?)", (uid, BUY_IN))

    def sync_roster(self, names):
        """Reconcile profiles without changing sessions, balances or departed members."""
        with self.db as db:
            existing = dict(db.execute("SELECT qq,name FROM players WHERE qq IS NOT NULL"))
            for qq, name in names.items():
                if qq not in existing:
                    # Not a session digest: no browser can sign in with this placeholder.
                    self._new_member(qq, name, "pending:" + secrets.token_hex(16))
                elif existing[qq] != name:
                    db.execute("UPDATE players SET name=? WHERE qq=?", (name, qq))

    def login_qq(self, qq, name=None):
        """Without a live group name, only an existing QQ profile can sign in."""
        token = secrets.token_urlsafe(32)
        key = hashlib.sha256(token.encode()).hexdigest()
        with self.db as db:
            updated = db.execute("UPDATE players SET identity=?,name=coalesce(?,name) WHERE qq=?",
                                 (key, name, qq))
            if not updated.rowcount:
                if name is None:
                    raise ValueError("群连接暂不可用，未找到该 QQ 号的本地档案")
                self._new_member(qq, name, key)
        return self.find(token), token

    def _player(self, row):
        p = Player(**{key: row[key] for key, f in Player.__dataclass_fields__.items() if f.init})
        p.stack -= row["debt"]
        p.tip_net = row["tip_net"]
        p.owned_frames = json.loads(row["owned_frames"])
        p.counted_score = row["counted_score"]
        p.rate_sum = row["rate_sum"]
        p.rate_base = row["rate_base"]
        if p.qq and self.photos:
            p.photo = self.photos.url(p.qq)
        return p

    def sync_member(self, player, name):
        if player.name != name:
            self.edit(player, name, player.avatar)
        if self.photos:
            player.photo = self.photos.url(player.qq, refresh=True)

    def edit(self, player, name, avatar):
        with self.db as db:
            db.execute("UPDATE players SET name=?,avatar=? WHERE id=?", (name, avatar, player.id))
        player.name, player.avatar = name, avatar

    def set_frame(self, player, frame, *, redeem):
        if not isinstance(frame, str) or (frame != "base" and frame not in FRAME_PRICES):
            raise ValueError("请选择有效的头像框")
        with self.db as db:
            db.execute("BEGIN IMMEDIATE")
            diamonds, owned = db.execute("SELECT diamonds, owned_frames FROM players WHERE id=?",
                                         (player.id,)).fetchone()
            frames = json.loads(owned)
            if frame != "base" and frame not in frames:
                if not redeem:
                    raise ValueError("请先兑换此头像框")
                price = FRAME_PRICES[frame]
                if diamonds < price:
                    raise ValueError("钻石不足")
                diamonds -= price
                frames.append(frame)
            db.execute("UPDATE players SET diamonds=?, owned_frames=?, frame=? WHERE id=?",
                       (diamonds, json.dumps(frames), frame, player.id))
        player.diamonds, player.owned_frames, player.frame = diamonds, frames, frame

    def accounts(self):
        rows = self.db.execute("""
            SELECT id, name, qq, avatar, stack - debt AS stack
            FROM players ORDER BY qq IS NULL, id
        """)
        return [dict(row) for row in rows]

    def requires_rejoin(self, player_id):
        return bool(self.db.execute("SELECT requires_rejoin FROM players WHERE id=?",
                                    (player_id,)).fetchone()[0])

    def set_rejoin(self, player_id, required):
        with self.db as db:
            db.execute("UPDATE players SET requires_rejoin=? WHERE id=?", (required, player_id))

    def set_chips(self, player_id, expected, amount):
        """Replace the net balance only if it still matches the editor's snapshot."""
        with self.db as db:
            updated = db.execute("""
                UPDATE players SET stack=?, debt=0
                WHERE id=? AND stack-debt=? AND stack-debt!=?
            """, (amount, player_id, expected, amount))
            return updated.rowcount == 1

    def refills_left(self, player, day):
        # Every account's first credit is the initial buy-in, including legacy accounts.
        used = self.db.execute("""
            SELECT count(*) FROM credits WHERE player=? AND
            rowid > (SELECT min(rowid) FROM credits WHERE player=?) AND
            created >= datetime(?, 'unixepoch') AND created < datetime(?, 'unixepoch')
        """, (player.id, player.id, day, day + 86400)).fetchone()[0]
        return max(0, DAILY_REFILLS - used)

    def _adjust(self, player, chips, *, tip=False):
        balance = player.stack + chips
        updated = self.db.execute("""
            UPDATE players SET stack=?, debt=?, tip_net=tip_net+?
            WHERE id=? AND stack-debt=? AND score=? AND tip_net=?""",
            (max(0, balance), max(0, -balance), chips if tip else 0,
             player.id, player.stack, player.score, player.tip_net))
        if not updated.rowcount:
            raise ValueError("余额已变化，请重新入桌")

    def refund(self, player, amount):
        """Credit a mage refund immediately without adding score or a refill."""
        if player.bot or type(amount) is not int or amount <= 0:
            raise ValueError("无效的筹码返还")
        with self.db:
            self._adjust(player, amount)
        player.stack += amount

    def fate_bet(self, player, amount):
        """Spend account chips without touching the frozen Hold'em stack or score."""
        if player.bot or type(amount) is not int or not 0 < amount <= player.stack:
            raise ValueError("无效的命运投注金额")
        with self.db:
            self._adjust(player, -amount)
        player.stack -= amount

    def snow_reward(self, sender, recipient, amount):
        """Both accounts must receive the throw reward or neither does."""
        if (sender.bot or recipient.bot or sender.id == recipient.id
                or type(amount) is not int or amount <= 0):
            raise ValueError("无效的互动奖励")
        with self.db:
            self._adjust(sender, amount)
            self._adjust(recipient, amount)
        sender.stack += amount
        recipient.stack += amount

    def refill(self, player):
        if player.stack > 0 or player.bot:
            raise ValueError("筹码用尽后才能补充")
        with self.db as db:
            if not db.in_transaction:
                db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            if not self.refills_left(player, refill_day(now)):
                raise ValueError("今日已补充 3 次，可以发送「求打赏」")
            self._adjust(player, REFILL)
            db.execute("INSERT INTO credits(player,amount,created) VALUES(?,?,datetime(?,'unixepoch'))",
                       (player.id, REFILL, now))
        player.stack += REFILL

    def tip(self, sender, recipient, amount):
        if sender.bot or recipient.bot or sender.id == recipient.id:
            raise ValueError("请向另一位玩家打赏")
        if type(amount) is not int or not 0 < amount <= sender.tip_limit:
            raise ValueError(f"请输入正整数，当前最多可打赏 {sender.tip_limit} 筹码")
        with self.db as db:
            self._adjust(sender, -amount, tip=True)
            self._adjust(recipient, amount, tip=True)
            db.execute("INSERT INTO tips(sender,recipient,amount) VALUES(?,?,?)",
                       (sender.id, recipient.id, amount))
        sender.stack -= amount
        sender.tip_net -= amount
        recipient.stack += amount
        recipient.tip_net += amount

    def last_hand(self):
        return self.db.execute("SELECT coalesce(max(id),0) FROM hands").fetchone()[0]

    def save(self, summary, phh, cards):
        with self.db as db:
            db.execute("INSERT INTO hands(id,summary,private_phh) VALUES(?,?,?)",
                       (summary["hand"], json.dumps(summary, ensure_ascii=False), phh))
            for seat in summary["results"]:
                pid, delta, stack = seat["id"], seat["delta"], seat["stack"]
                if pid < 0:
                    continue
                db.execute("""INSERT INTO results(hand,player,cards,delta,ending,invested)
                              VALUES(?,?,?,?,?,?)""",
                           (summary["hand"], pid, json.dumps(cards[pid]), delta, stack, seat["invested"]))
                hands, wins, rate, counted_score = round_stats(summary, seat)
                db.execute("""UPDATE players SET stack=?, debt=?, score=score+?, hands=hands+?,
                              wins=wins+?, rate_sum=rate_sum+?, counted_score=counted_score+? WHERE id=?""",
                           (max(0, stack), max(0, -stack), delta, hands, wins, rate, counted_score, pid))

    def history(self, pid):
        rows = self.db.execute("""
            SELECT h.ended,h.summary,r.cards,r.delta FROM results r JOIN hands h ON h.id=r.hand
            WHERE r.player=? ORDER BY h.id DESC LIMIT 40""", (pid,))
        return [dict(**json.loads(r["summary"]), date=r["ended"].replace(" ", "T")+"Z",
                     mine=json.loads(r["cards"]), delta=r["delta"]) for r in rows]

    def reset_rankings(self):
        """Start both boards together without changing profiles or tip allowances."""
        with self.db as db:
            db.execute("""
                INSERT OR REPLACE INTO ranking_base(player,last_hand,score,hands,wins,sent,times)
                SELECT p.id, (SELECT coalesce(max(id),0) FROM hands), p.score, p.hands, p.wins,
                       coalesce(sum(t.amount),0), count(t.sender)
                FROM players p LEFT JOIN tips t ON t.sender=p.id
                GROUP BY p.id""")

    def ranking(self):
        rows = self.db.execute("""
            SELECT p.*, p.score-coalesce(b.score,0) AS rank_score,
                   p.hands-coalesce(b.hands,0) AS rank_hands, p.wins-coalesce(b.wins,0) AS rank_wins
            FROM players p LEFT JOIN ranking_base b ON b.player=p.id
            WHERE p.score != coalesce(b.score,0) OR EXISTS (
                SELECT 1 FROM results r WHERE r.player=p.id AND r.hand>coalesce(b.last_hand,0)
            )
            ORDER BY rank_score DESC, rank_wins DESC, p.id LIMIT 50""")
        return [dict(self._player(r).profile(), score=r["rank_score"], hands=r["rank_hands"],
                     wins=r["rank_wins"]) for r in rows]

    def tip_ranking(self):
        rows = self.db.execute("""
            SELECT p.*, sum(t.amount)-coalesce(b.sent,0) AS sent,
                   count(*)-coalesce(b.times,0) AS times
            FROM players p JOIN tips t ON t.sender=p.id
            LEFT JOIN ranking_base b ON b.player=p.id
            GROUP BY p.id HAVING count(*)>coalesce(b.times,0)
            ORDER BY sent DESC, p.id LIMIT 50""")
        return [dict(self._player(r).profile(), sent=r["sent"], times=r["times"]) for r in rows]
