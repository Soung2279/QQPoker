"""Read only committed QQPoker results. Shared by the table and the plugin."""

import json
import sqlite3
from contextlib import closing

ANNOUNCE_MIN_WIN = 5000


def round_stats(summary, result):
    """A settled hand counts once if the flop was dealt, including a later fold."""
    flop_size = 1 if summary.get("hex", {}).get("id") == "basic" else 3
    if len(summary["board"]) < flop_size:
        return 0, 0, 0.0, 0
    delta = result["delta"]
    return 1, int(delta > 0), 100.0 * result["invested"] / delta if delta else 0.0, delta


def player_name(name):
    return " ".join(name.split())[:64] or "群成员"


def readonly(database):
    return closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=2))


def stats(database, qq):
    with readonly(database) as db:
        row = db.execute("SELECT name,hands,score,rate,average,diamonds FROM player_profiles WHERE qq=?",
                         (qq,)).fetchone()
    if row is None:
        return None
    return dict(name=player_name(row[0]), hands=row[1], score=row[2], rate=row[3], average=row[4], diamonds=row[5])


def victory_tier(result, blind):
    """Only public showdown ranks may trigger a hand-specific celebration."""
    if result["delta"] <= 0:
        return None
    if result["rank"] in ("同花顺", "皇家同花顺"):
        return "special"
    if result["rank"] == "四条":
        return "high"
    return "medium" if result["delta"] > blind * 500 else "low"


def highlights(summary, members):
    return [r for r in summary["results"]
            if r["id"] in members and (r["delta"] >= ANNOUNCE_MIN_WIN or
                victory_tier(r, summary["small_blind"]) in ("high", "special"))]


def announcement(database, hand):
    """The POST only identifies a hand. Never accept a destination or message text."""
    with readonly(database) as db:
        rows = db.execute("""
            SELECT h.summary, p.id
            FROM hands h JOIN results r ON r.hand=h.id JOIN players p ON p.id=r.player
            WHERE h.id=? AND p.qq IS NOT NULL AND r.delta > 0
              AND h.ended >= datetime('now', '-3 minutes')
        """, (hand,)).fetchall()
    if not rows:
        return None
    summary = json.loads(rows[0][0])
    if "small_blind" not in summary:
        return None
    winners = highlights(summary, {r[1] for r in rows})
    if not winners:
        return None
    lines = ["♠ 德州战报"]
    for r in winners:
        rank = r["rank"] or "未摊牌获胜"
        lines.append(f"{player_name(r['name'])}｜{rank}，净赢 {r['delta']} 筹码")
    return "\n".join(lines)
