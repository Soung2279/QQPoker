"""Offline 6–10 seat comparison. Deal fresh cards and settle only in memory."""

import argparse
import random
import sqlite3
import tomllib
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from hand import BLINDS, HAND_CAP, HEX_POOL, Hand
from hex_cards import FATE_TARGETS
from hex_rewards import WEALTH_CREDIT
from store import Store
from table import Table


def history(path, through):
    """Keep only ordinary stakes and decisions; ignore original cards and awards."""
    query = """
        SELECT id, private_phh, (SELECT sum(invested) FROM results WHERE hand=h.id)
        FROM hands h WHERE (? IS NULL OR id<=?)
          AND json_extract(summary,'$.hex') IS NULL
          AND json_array_length(summary,'$.results') BETWEEN 6 AND 10
          AND json_array_length(summary,'$.results')=(
              SELECT count(p.qq) FROM results r JOIN players p ON r.player=p.id WHERE r.hand=h.id)
        ORDER BY id"""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for number, phh, invested in db.execute(query, (through, through)):
            record = tomllib.loads(phh)
            stacks = record["starting_stacks"]
            if tuple(record["blinds_or_straddles"][:2]) != BLINDS or max(stacks) > HAND_CAP:
                continue
            moves = [parts for a in record["actions"] if a.startswith("p")
                     and (parts := a.split())[1] in ("cc", "cbr", "f")]
            yield number, stacks, moves, invested


def fixtures():
    """Portable mix of folds, check-downs, smaller pots and multiway all-ins."""
    for n in range(6, 11):
        for trial in range(40):
            stacks = [HAND_CAP] * n
            if trial % 3 == 0:
                stacks[0] = 1000
            yield n * 100 + trial, stacks, None, None


def opening_bets(h, number, rush):
    # A separate stress run replaces only Wealth with ~75% of seats shoving.
    if rush:
        while h.remaining > round(.75 * len(h.players)):
            yield "fold", None
        return
    target = 1 + number % 5
    while h.remaining > max(2, target):
        yield "fold", None
    bet = (BLINDS[1], 200, 600, 1500, h.cap, h.cap, h.cap, h.cap)[number % 8]
    if bet > BLINDS[1]:
        yield "raise", min(bet, h.legal()["max"])
    if target == 1:
        yield "fold", None


def bets(h, moves, number, rush, fate):
    if rush or moves is None:
        yield from opening_bets(h, number, rush)
    actions = iter(moves) if moves is not None else None
    while h.actor:
        if h.fate_queue:
            amount = min(h.fate_limit(), fate - sum(h.fate_paid.values()))
            yield "invest" if amount else "pass", amount
        elif rush:
            legal = h.legal()
            yield ("raise", legal["max"]) if legal["min"] else ("call", None)
        elif actions is None:
            yield "call", None
        else:
            action = next(actions, None)
            if not action or int(action[0][1:]) - 1 != h.state.actor_index:
                # Extra credit can reopen action for a formerly all-in seat.
                if h.hex_id != "wealth":
                    raise ValueError(f"Unexpected betting order in hand {number}")
                actions = None
                yield "call", None
            elif action[1] == "cbr":
                amount = int(action[2])
                if h.hex_id == "wealth":
                    legal = h.legal()
                    if not legal["min"]:
                        yield "call", None
                        continue
                    if amount == legal["max"] - WEALTH_CREDIT:
                        amount = legal["max"]
                    amount = min(max(amount, legal["min"]), legal["max"])
                yield "raise", amount
            else:
                yield "fold" if action[1] == "f" else "call", None


def snow(table, h, throws):
    table.seats = h.players
    table.online = {p.id: p for p in h.players}
    table.hand = h
    table.reaction_until.clear()
    with patch("table.time.monotonic", return_value=100) as clock:
        for _ in range(throws):
            clock.return_value += .6
            for i, p in enumerate(h.players):
                table.react(p, dict(target=h.players[i - 1].id, item="egg"))


def run(samples, args):
    store = Store(Path(":memory:"))
    table = Table(store)
    accounts = [store.login(None)[0] for _ in range(10)]
    totals = defaultdict(lambda: defaultdict(Counter))
    with closing(store.db):
        for number, stacks, moves, expected in samples:
            n = len(stacks)
            players = accounts[:n]
            # Full buy-ins also have a reserve to pay for the optional Fate round.
            initial = [s if s < HAND_CAP else 8000 for s in stacks]
            for mode in ("normal", *HEX_POOL, "rush"):
                random.seed(args.seed + number)
                for p, amount in zip(players, initial, strict=True):
                    p.stack = amount
                with store.db as db:
                    db.executemany("UPDATE players SET stack=?, debt=0 WHERE id=?",
                                   [(p.stack, p.id) for p in players])
                kind = {"normal": None, "rush": "wealth"}.get(mode, mode)
                h = Hand(store.last_hand() + 1, players, players[-1], kind)
                if h.opening:
                    h.begin()
                if kind == "snow":
                    snow(table, h, args.throws)
                for move, amount in bets(h, moves, number, mode == "rush", args.fate):
                    h.act(move, amount, away=move == "fold", store=store)
                h.settle(store)
                rows = h.summary["results"]
                paid = sum(r["invested"] for r in rows)
                if expected is None:
                    expected = paid
                assert kind == "wealth" or paid == expected, (number, mode, paid, expected)
                net = [p.stack - start for p, start in zip(players, initial, strict=True)]
                assert net == [r["delta"] + r.get("refund", 0) + r.get("snowReward", 0)
                               + r.get("dualReward", 0) - r.get("fatePaid", 0) for r in rows]
                assert sum(r["delta"] - r.get("bonus", 0) - r.get("covered", 0) for r in rows) == 0
                assert kind or sum(net) == 0
                for group in (n, 0):
                    totals[group][mode].update(hands=1, paid=paid, net=sum(net),
                                               positive=sum(max(x, 0) for x in net))
    return totals


def report(totals, check):
    if not totals:
        raise SystemExit("No matching hands")
    print("Seats  Samples    Standard   Wealth rush   Positive gains vs ordinary")
    missed = []
    for n in sorted(totals, key=lambda size: size or 11):
        results = totals[n]
        pool = Counter()
        for kind in HEX_POOL:
            pool.update(results[kind])
        rush = pool.copy()
        rush.subtract(results["wealth"])
        rush.update(results["rush"])
        base = results["normal"]
        normal_positive = len(HEX_POOL) * base["positive"]
        gains = f"{pool['positive']/normal_positive - 1:.2%}" if normal_positive else "n/a"
        standard = pool["net"] / pool["paid"]
        aggressive = rush["net"] / rush["paid"]
        if not (.10 <= standard <= .15 and .10 <= aggressive <= .15):
            missed.append(str(n or "All"))
        print(f"{n or 'All':>5} {base['hands']:>8} {standard:>11.2%} {aggressive:>13.2%} {gains:>17}")
    print("Mean net chips by mechanism (standard):")
    for kind in HEX_POOL:
        row = totals[0][kind]
        print(f"{kind:>10} {row['net']/row['hands']:>10.2f}")
    if check and (missed or not set(range(6, 11)).issubset(totals)):
        raise SystemExit("Missing seat sizes or outside 10–15%: " + ", ".join(missed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, help="Use a read-only local SQLite history instead of fixtures")
    parser.add_argument("--through", type=int, help="Last hand number to include")
    parser.add_argument("--throws", type=int, default=17, help="Throws per seat in Snow")
    parser.add_argument("--fate", type=int, default=1000, help="Optional whole-table Fate spend (0–4000)")
    parser.add_argument("--seed", type=int, default=20261231)
    parser.add_argument("--check", action="store_true", help="Require 10–15%% for both runs at all 5 sizes")
    args = parser.parse_args()
    if args.throws < 0 or not 0 <= args.fate <= FATE_TARGETS[-1]:
        parser.error(f"Require nonnegative throws and Fate spend between 0 and {FATE_TARGETS[-1]}")
    report(run(history(args.history, args.through) if args.history else fixtures(), args), args.check)
