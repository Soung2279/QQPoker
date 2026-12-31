import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from pokerkit import HandHistory

from server import make_app
from store import Store
from table import RejoinRequired, Table


class TableTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(":memory:"))
        self.addCleanup(self.store.db.close)
        self.table = Table(self.store)

    def add(self):
        p, _ = self.store.login(None)
        return self.table.connect(p)

    def test_mode_request_waits_for_result_and_only_starts_one_vote(self):
        t = self.table
        a, b = self.add(), self.add()
        t.deadline = 1
        t.tick()
        late = self.add()
        before = t.view(a)
        self.assertEqual((before["phase"], before["hand"], before["pot"]), ("play", 1, 30))
        self.assertFalse(before["hexActive"])
        self.assertFalse(before["hexVotePending"])
        self.assertTrue(before["canRequestHexVote"])
        self.assertFalse(t.view(late)["canRequestHexVote"])
        request = dict(type="requestHexVote", hand=1, target=True)
        with self.assertRaises(ValueError):
            t.command(late, request)
        for stale in (dict(hand=0), dict(hand=True), dict(target=False), dict(target=1)):
            with self.assertRaises(ValueError):
                t.command(a, request | stale)
        t.command(a, request)
        with self.assertRaises(ValueError):
            t.command(b, request)
        queued = t.view(a)
        for key in ("phase", "hand", "actor", "legal", "version", "deadline", "pot", "seats"):
            self.assertEqual(queued[key], before[key])
        self.assertIsNone(queued["hexVote"])
        self.assertTrue(t.view(b)["hexVotePending"])
        self.assertFalse(t.view(b)["canRequestHexVote"])
        t.command(a, dict(type="move", hand=1, version=before["version"], move="fold"))
        result = t.view(b)
        self.assertEqual(result["phase"], "result")
        self.assertIsNone(result["hexVote"])
        self.assertTrue(result["hexVotePending"])
        t.deadline = 1
        t.tick()
        poll = t.view(b)
        self.assertEqual((poll["phase"], poll["hand"], poll["pot"]), ("voting", 1, 0))
        self.assertFalse(poll["hexVotePending"])
        self.assertFalse(poll["canRequestHexVote"])
        self.assertCountEqual([v["id"] for v in poll["hexVote"]["voters"]], [a.id, b.id, late.id])
        vote = dict(type="hexVote", voteId=poll["hexVote"]["id"])
        t.command(b, vote | dict(agree=False))
        self.assertEqual(t.view(a)["phase"], "voting")
        t.command(a, vote | dict(agree=True))
        t.command(late, vote | dict(agree=False))
        self.assertEqual(t.view(a)["hexVote"]["outcome"], "rejected")
        self.assertFalse(t.hex_active)
        t.deadline = 1
        t.tick()
        self.assertEqual((t.number, t.view(a)["phase"]), (2, "play"))
        self.assertTrue(t.view(a)["canRequestHexVote"])
        while t.hand.actor:
            t.act("fold")
        t.finish()
        self.assertEqual((t.number, t.view(a)["phase"]), (3, "play"))
        self.assertIsNone(t.view(a)["hexVote"])

    def test_hex_vote_blocks_actions_and_clears_all_bots_before_deal(self):
        t = self.table
        a, b = self.add(), self.add()
        for _ in range(3):
            t.command(a, dict(type="addBot"))
        t.command(a, dict(type="tipStart", target=b.id))
        self.assertTrue(t.view(a)["canRequestHexVote"])
        t.command(a, dict(type="requestHexVote", hand=0, target=True))
        first = t.view(a)
        self.assertEqual((first["phase"], first["pot"], first["hand"], first["tip"]), ("voting", 0, 0, None))
        self.assertTrue(first["hexVote"]["target"])
        self.assertFalse(first["hexActive"])
        self.assertEqual(first["hexVote"], t.view(b)["hexVote"])
        self.assertEqual([v["id"] for v in first["hexVote"]["voters"]], [a.id, b.id])
        vote = dict(type="hexVote", voteId=first["hexVote"]["id"], agree=True)
        late = self.add()
        self.assertTrue(t.view(late)["watchOnly"])
        with self.assertRaises(ValueError):
            t.command(late, vote)
        for kind in ("history", "ranking", "addBot", "leave", "edit", "away", "move", "refill", "requestHexVote"):
            with self.assertRaisesRegex(ValueError, "仅可投票"):
                t.command(a, dict(type=kind))
        with self.assertRaisesRegex(ValueError, "仅可投票"):
            t.react(a, dict(item="egg", target=b.id))
        with self.assertRaises(ValueError):
            t.command(a, vote | dict(agree=1))
        t.command(a, vote)
        self.assertTrue(t.view(b)["hexVote"]["voters"][0]["agree"])
        t.disconnect(a)
        t.connect(a)
        with self.assertRaises(ValueError):
            t.command(a, vote | dict(agree=False))
        t.command(b, vote)
        self.assertEqual(t.view(a)["hexVote"]["outcome"], "passed")
        self.assertTrue(t.view(a)["hexActive"])
        self.assertFalse(any(p.bot for p in t.people()))
        self.assertIsNone(t.hand)
        self.assertEqual((a.stack, b.stack, t.dealer), (1000, 1000, -1))
        t.deadline = 1
        t.tick()
        self.assertEqual(t.view(a)["phase"], "play")
        self.assertIsNone(t.view(a)["hex"])
        self.assertEqual(t.view(a)["hexCycle"], dict(normalHands=3, remaining=3))
        self.assertEqual(t.view(late)["hexCycle"], t.view(a)["hexCycle"])
        self.assertCountEqual(t.hand.players, [a, b])
        self.assertIs(t.hand.dealer, a)
        self.assertTrue(t.view(late)["hexActive"])
        with self.assertRaises(ValueError):
            t.command(b, dict(type="addBot"))
        t.command(a, dict(type="requestHexVote", hand=t.number, target=False))
        self.assertTrue(t.view(b)["hexVotePending"])
        self.assertEqual(t.view(a)["phase"], "play")
        t.act("fold")
        self.assertTrue(t.view(a)["hexActive"])
        t.finish()
        self.assertTrue(t.view(a)["hexActive"])
        self.assertIsNone(t.view(a)["hex"])
        self.assertFalse(t.view(a)["hexVote"]["target"])
        self.assertFalse(t.view(a)["hexVotePending"])
        self.assertIn(late.id, t.vote.voters)
        with self.assertRaises(ValueError):
            t.command(a, vote)
        back = vote | dict(voteId=t.vote.id)
        t.command(late, back | dict(agree=False))
        t.command(a, back)
        t.command(b, back | dict(agree=False))
        self.assertEqual(t.view(b)["hexVote"]["outcome"], "rejected")
        t.deadline = 1
        t.tick()
        self.assertTrue(t.hex_active)
        self.assertEqual(t.view(a)["phase"], "play")
        self.assertEqual(t.view(a)["hexCycle"]["remaining"], 2)
        self.assertIn(late, t.hand.players)

    def test_majority_in_both_directions_even_if_first_vote_is_no(self):
        t = self.table
        a, b, c = [self.add() for _ in range(3)]
        t.command(a, dict(type="addBot"))
        for target in (True, False):
            t.command(a, dict(type="requestHexVote", target=target))
            if t.hand:
                while t.hand.actor:
                    t.act("fold")
                t.finish()
            vote = dict(type="hexVote", voteId=t.vote.id)
            self.assertEqual(t.vote.round, 1)
            t.command(c, vote | dict(agree=False))
            self.assertIsNone(t.vote.outcome)
            self.assertEqual(t.view(a)["hexVote"], t.view(c)["hexVote"])
            self.assertFalse(next(row["agree"] for row in t.view(a)["hexVote"]["voters"] if row["id"] == c.id))
            with self.assertRaises(ValueError):
                t.command(c, vote | dict(agree=True))
            t.command(a, vote | dict(agree=True))
            self.assertNotEqual(t.hex_active, target)
            t.command(b, vote | dict(agree=True))
            self.assertEqual((t.vote.outcome, t.hex_active), ("passed", target))
            self.assertFalse(any(p.bot for p in t.people()))
            t.deadline = 1
            t.tick()
            self.assertIsNone(t.view(a)["hex"])
            self.assertEqual(t.view(a)["hexCycle"], dict(normalHands=3, remaining=3) if target else None)
        self.assertEqual((t.number, t.view(a)["phase"], t.hand.hex_id), (2, "play", None))

    def test_tie_revotes_keep_roster_and_do_not_deal_or_reuse_votes(self):
        t = self.table
        a, b, c = [self.add() for _ in range(3)]
        t.command(a, dict(type="addBot"))
        t.command(a, dict(type="requestHexVote"))
        late = self.add()
        for number in (1, 2):
            ballot = t.view(a)["hexVote"]
            self.assertEqual(ballot["round"], number)
            vote = dict(type="hexVote", voteId=ballot["id"])
            t.command(a, vote | dict(agree=True))
            t.command(b, vote | dict(agree=False))
            t.disconnect(b)
            t.connect(b)
            self.assertIs(t.vote.votes[b.id], False)
            if number == 1:
                t.deadline = 1
                t.tick()
            else:
                t.disconnect(c)
            self.assertEqual((t.vote.outcome, t.hex_active), ("tie", False))
            self.assertTrue(any(p.bot for p in t.people()))
            self.assertEqual(t.view(b)["phase"], "reveal")
            with self.assertRaises(ValueError):
                t.command(a, dict(type="leave"))
            t.deadline = 1
            t.tick()
            fresh = t.view(b)["hexVote"]
            self.assertNotEqual(fresh["id"], vote["voteId"])
            self.assertGreater(t.deadline, time.time()+14)
            self.assertTrue(fresh["target"])
            self.assertTrue(all(v["agree"] is None for v in fresh["voters"]))
            self.assertEqual((t.hand, t.intro, t.number, t.dealer, a.stack), (None, None, 0, -1, 1000))
            self.assertTrue(t.view(late)["watchOnly"])
            with self.assertRaises(ValueError):
                t.command(a, vote | dict(agree=False))
            with self.assertRaises(ValueError):
                t.command(late, dict(type="hexVote", voteId=t.vote.id, agree=True))
        self.assertCountEqual(t.vote.voters, [a.id,b.id])
        for p in (a,b):
            t.command(p, dict(type="hexVote", voteId=t.vote.id, agree=True))
        self.assertTrue(t.hex_active)
        self.assertFalse(any(p.bot for p in t.people()))

    def test_vote_excludes_managed_broke_and_queued_and_times_out_to_standard(self):
        t = self.table
        a, b, c, d = [self.add() for _ in range(4)]
        d.stack = 0
        t.start()
        t.command(b, dict(type="away"))
        t.disconnect(c)
        while t.hand.actor:
            t.act("fold")
        for _ in range(6):
            t.command(a, dict(type="addBot"))
        for p in (b, c, d):
            self.assertFalse(t.view(p)["canRequestHexVote"])
            with self.assertRaises(ValueError):
                t.command(p, dict(type="requestHexVote"))
        t.command(a, dict(type="requestHexVote"))
        self.assertEqual(t.view(a)["phase"], "result")
        t.finish()
        late = self.add()
        self.assertIn(late, t.queue)
        self.assertEqual(t.vote.voters, [a.id])
        for p in (b, c, d, late):
            with self.assertRaises(ValueError):
                t.command(p, dict(type="hexVote", voteId=t.vote.id, agree=True))
        t.deadline = 1
        with self.assertRaises(ValueError):
            t.command(a, dict(type="hexVote", voteId=t.vote.id, agree=True))
        t.tick()
        self.assertEqual(t.vote.outcome, "timeout")
        t.deadline = 1
        t.tick()
        self.assertFalse(t.hex_active)
        self.assertEqual(sum(p.bot for p in t.hand.players), 6)
        self.assertIn(b, t.hand.players)
        self.assertIn(c, t.hand.players)
        self.assertNotIn(late, t.hand.players)

    def test_solo_can_switch_back_after_approval_removes_last_bot(self):
        t = self.table
        a = self.add()
        t.command(a, dict(type="addBot"))
        t.command(a, dict(type="requestHexVote"))
        spectator = self.add()
        self.assertTrue(t.view(a)["hexVote"]["solo"])
        self.assertTrue(t.view(spectator)["watchOnly"])
        t.disconnect(spectator)
        t.leave(spectator)
        t.command(a, dict(type="hexVote", voteId=t.vote.id, agree=True))
        t.deadline = 1
        t.tick()
        self.assertEqual((t.people(), t.number, t.view(a)["phase"]), ([a], 0, "idle"))
        self.assertTrue(t.hex_active)
        self.assertTrue(t.view(a)["canRequestHexVote"])
        with self.assertRaises(ValueError):
            t.command(a, dict(type="addBot"))
        t.command(a, dict(type="requestHexVote"))
        self.assertFalse(t.view(a)["hexVote"]["target"])
        t.command(a, dict(type="hexVote", voteId=t.vote.id, agree=True))
        t.deadline = 1
        t.tick()
        self.assertEqual(t.view(a)["phase"], "idle")
        self.assertIsNone(t.vote)
        self.assertFalse(t.hex_active)
        t.command(a, dict(type="addBot"))
        self.assertEqual(t.view(a)["phase"], "starting")

    def test_vote_cancels_when_last_eligible_voter_disconnects(self):
        t = self.table
        a, b = self.add(), self.add()
        t.command(a, dict(type="requestHexVote"))
        old = t.vote.id
        t.disconnect(b)
        self.assertEqual(t.vote.voters, [a.id])
        t.disconnect(a)
        t.connect(a)
        self.assertEqual(t.view(a)["phase"], "idle")
        self.assertFalse(t.hex_active)
        self.assertIsNone(t.vote)
        t.command(a, dict(type="requestHexVote"))
        with self.assertRaises(ValueError):
            t.command(a, dict(type="hexVote", voteId=old, agree=True))
        self.assertEqual(t.view(a)["phase"], "voting")

    def test_frame_redemption_is_permanent_and_charged_once(self):
        t = self.table
        player, token = self.store.login_qq("111111", "小麦")
        with self.store.db as db:
            db.execute("UPDATE players SET score=60000, diamonds=33 WHERE id=?", (player.id,))
        p = t.connect(self.store.find(token))
        other = self.add()
        self.assertEqual(p.frame, "base")
        with self.assertRaises(ValueError):
            t.command(p, dict(type="equipFrame", frame="high"))
        for invalid in (None, [], "special"):
            with self.assertRaises(ValueError):
                t.command(p, dict(type="redeemFrame", frame=invalid))
        for frame, remaining in (("low", 30), ("medium", 25), ("high", 15), ("gilt", 0)):
            for _ in range(2):
                t.command(p, dict(type="redeemFrame", frame=frame, price=0))
                self.assertEqual((p.frame, p.diamonds), (frame, remaining))
                self.assertEqual(t.view(other)["seats"][0]["frame"], frame)
        with self.assertRaisesRegex(ValueError, "钻石不足"):
            t.command(other, dict(type="redeemFrame", frame="low"))
        self.assertEqual(t.view(other)["ownedFrames"], [])
        t.command(p, dict(type="equipFrame", frame="base"))
        t.command(p, dict(type="equipFrame", frame="medium"))
        saved = self.store.find(token)
        self.assertEqual(saved.owned_frames, ["low", "medium", "high", "gilt"])
        self.assertEqual((saved.frame, saved.diamonds, saved.score, saved.stack), ("medium", 0, 60000, 1000))
        self.assertEqual(self.store.ranking()[0]["frame"], "medium")

    def test_weekly_settlement_at_beijing_sunday_ten_and_restart(self):
        sunday = 1798941600  # 2027-01-03 10:00 UTC+8
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "weekly.db"
        with patch("table.time.time", return_value=sunday - 1) as clock:
            store = Store(path)
            self.addCleanup(store.db.close)
            table = Table(store)
            player, token = store.login_qq("111111", "小麦")
            exact_player, exact = store.login(None)
            below_player, below = store.login(None)
            zero_player, zero = store.login(None)
            debtor, negative = store.login(None)
            with store.db as db:
                db.executemany("UPDATE players SET stack=?, score=? WHERE id=?",
                               [(25321, 80, player.id), (10000, 120, exact_player.id), (9999, -30, below_player.id)])
                db.execute("UPDATE players SET stack=0 WHERE id=?", (zero_player.id,))
                db.execute("UPDATE players SET stack=0, debt=15000, diamonds=4 WHERE id=?", (debtor.id,))
            live = table.connect(store.find(token))
            waiting = table.connect(store.find(negative))
            before = [(p["id"], p["score"]) for p in store.ranking()]
            table.tick()
            self.assertEqual((live.stack, live.diamonds), (25321, 0))
            clock.return_value = sunday
            self.assertTrue(table.tick())
            self.assertEqual((live.stack, live.diamonds), (5000, 2))
            self.assertEqual(table.view(live)["seats"][0]["diamonds"], 2)
            self.assertEqual((store.find(exact).stack, store.find(exact).diamonds), (5000, 1))
            self.assertEqual((store.find(below).stack, store.find(below).diamonds), (5000, 0))
            self.assertEqual((store.find(zero).stack, store.find(zero).diamonds), (5000, 0))
            self.assertEqual((waiting.stack, waiting.diamonds), (5000, 4))
            self.assertEqual(store.find(negative).profile(), waiting.profile())
            self.assertIn(waiting, table.ready())
            self.assertEqual([(p["id"], p["score"]) for p in store.ranking()], before)
            self.assertTrue(store.set_chips(player.id, 5000, 10500))
            store.db.close()
            reopened = Store(path)
            self.addCleanup(reopened.db.close)
            Table(reopened)
            self.assertEqual(reopened.find(token).stack, 10500)
            clock.return_value = sunday + 7 * 86400 + 14 * 3600  # Monday 00:00
            Table(reopened)
            self.assertEqual(reopened.find(token).stack, 10500)
            clock.return_value = sunday + 14 * 86400 + 3600
            Table(reopened)
            self.assertEqual([r[0] for r in reopened.db.execute(
                "SELECT scheduled FROM weekly_settlements ORDER BY scheduled")],
                [sunday, sunday + 14 * 86400])
            saved = reopened.find(token)
            self.assertEqual((saved.stack, saved.diamonds, saved.score), (5000, 3, 80))

    def test_weekly_retry_allows_join_but_blocks_dealing(self):
        store = self.store
        sunday = 1798941600
        _, token = store.login(None)
        with store.db as db:
            db.execute("DELETE FROM weekly_settlements")
            db.execute("UPDATE players SET stack=25000")
            db.execute("""CREATE TRIGGER simulate_failure BEFORE UPDATE OF diamonds ON players
                          BEGIN SELECT raise(ABORT, 'busy'); END""")
        with patch("table.time.time", return_value=sunday + 3600) as clock:
            with self.assertRaises(sqlite3.IntegrityError):
                store.settle_diamonds(sunday)
            self.assertFalse(store.weekly_completed(sunday))
            store.db.execute("DROP TRIGGER simulate_failure")
            with patch.object(store, "settle_diamonds", side_effect=sqlite3.OperationalError("busy")), \
                    self.assertLogs(level="ERROR"):
                table = Table(store)
            live = table.connect(store.find(token))
            table.connect(store.login(None)[0])
            self.assertTrue(table.view(live)["settling"])
            table.start()
            self.assertIsNone(table.hand)
            clock.return_value += 1
            table.tick()
            self.assertFalse(table.view(live)["settling"])
            self.assertEqual((live.stack, live.diamonds), (5000, 2))
            clock.return_value += 3
            table.tick()
            self.assertIsNone(table.vote)
            self.assertIsNotNone(table.hand)

    def test_weekly_settlement_waits_for_active_hand(self):
        table = self.table
        small, big = self.add(), self.add()
        with self.store.db as db:
            db.execute("UPDATE players SET stack=10000")
        small.stack = big.stack = 10000
        table.start()
        with patch("table.time.time", return_value=table.weekly_due):
            table.deadline = table.weekly_due + 10
            table.tick()
            self.assertEqual((small.stack, big.stack), (10000, 10000))
            table.act("fold")
            self.assertEqual((small.stack, small.diamonds, small.score), (5000, 0, -10))
            self.assertEqual((big.stack, big.diamonds, big.score), (5000, 1, 10))
            self.assertEqual(table.view(big)["me"]["diamonds"], 1)
            self.assertEqual(self.store.history(big.id)[0]["delta"], 10)

    def test_refill_only_at_zero_keeps_score_and_survives_relogin(self):
        p, token = self.store.login(None)
        self.assertEqual(p.stack, 1000)
        self.table.connect(p)
        p.stack, p.score = 0, -1000
        self.store.db.execute("UPDATE players SET stack=0,score=-1000 WHERE id=?", (p.id,))
        self.assertEqual(self.table.view(p)["refillAmount"], 2000)
        self.table.command(p, {"type": "refill"})
        with self.assertRaises(ValueError):
            self.table.command(p, {"type": "refill"})
        saved = self.store.find(token)
        self.assertEqual((p.stack, saved.stack, saved.score), (2000, 2000, -1000))
        credits = self.store.db.execute("SELECT amount FROM credits WHERE player=? ORDER BY rowid", (p.id,))
        self.assertEqual([row[0] for row in credits], [1000, 2000])

    def test_hand_cap_across_streets_preserves_reserve_and_history(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        a.stack, b.stack, c.stack = 5200, 3800, 900
        t.start()
        view = t.view(a)
        self.assertEqual(view["handCap"], 3000)
        self.assertEqual(view["legal"]["max"], 3000)
        self.assertEqual({s["id"]: (s["available"], s["handLimit"]) for s in view["seats"] if s},
                         {a.id: (3000, 3000), b.id: (2980, 3000), c.id: (890, 900)})
        t.act("raise", 500)
        t.act("call")
        t.act("call")
        t.act("call")
        self.assertIs(t.hand.actor, b)
        self.assertEqual(t.view(b)["legal"]["max"], 2500)
        with self.assertRaises(ValueError):
            t.act("raise", 2501)
        t.act("raise", 2500)
        seat = next(s for s in t.view(a)["seats"] if s and s["id"] == b.id)
        self.assertEqual((seat["stack"], seat["available"], seat["handLimit"]), (800, 0, 3000))
        t.act("call")
        t.act("call")
        self.assertEqual(sum(p.stack for p in (a, b, c)), 9900)
        self.assertEqual(sum(w["amount"] for w in t.hand.summary["awards"]), 6900)
        for p, start in [(a, 5200), (b, 3800), (c, 900)]:
            row = self.store.db.execute("SELECT invested,ending,delta FROM results WHERE player=?",
                                        (p.id,)).fetchone()
            self.assertEqual(tuple(row), (min(start, 3000), start + p.score, p.score))
            self.assertEqual(p.stack, row["ending"])
        t.finish()
        self.assertEqual(t.hand.state.starting_stacks,
                         tuple(min(p.stack, 3000) for p in t.hand.players))

    def test_hand_limit_resets_after_loss_before_next_blind(self):
        for start, limit in [(4000, 1500), (8000, 3000)]:
            with self.subTest(start=start):
                t = Table(self.store)
                a, b = [t.connect(self.store.login(None)[0]) for _ in range(2)]
                a.stack, b.stack = start, 8000
                t.start()
                t.act("raise", 2500)
                t.act("call")
                seat = t.view(b)["seats"][0]
                self.assertEqual((seat["available"], seat["handLimit"]), (500, 3000))
                t.act("raise", 100)
                t.act("fold")
                seat = t.view(a)["seats"][0]
                self.assertEqual((seat["stack"], seat["available"], seat["handLimit"]),
                                 (start - 2500, limit, limit))
                t.finish()
                seat = t.view(a)["seats"][0]
                self.assertEqual((seat["available"], seat["handLimit"]), (limit - 20, limit))
                t.act("call")
                self.assertEqual(t.view(a)["legal"]["max"], limit)

    def test_streak_continues_over_reconnect_then_ends_on_loss(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        for count in range(1, 5):
            if t.hand.actor is a:
                t.act("raise", 40)
            t.act("fold")
            self.assertEqual(t.view(a)["seats"][0]["streak"], count)
            t.finish()
        t.disconnect(a)
        t.connect(a)
        self.assertEqual(t.view(b)["seats"][0]["streak"], 4)
        t.act("fold")
        self.assertEqual(t.view(a)["seats"][0]["streak"], 0)

    def test_side_pots_replay_and_record_privacy(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        a.stack, b.stack, c.stack = 200, 50, 100
        t.start()
        h = t.hand
        self.assertEqual(h.actor, a)
        t.act("raise", 200)
        t.act("call")
        t.act("call")
        totals = [sum(w["amount"] for w in h.summary["awards"] if w["pool"] == i) for i in [0, 1]]
        self.assertEqual(totals, [150, 100])
        self.assertEqual({r["id"]: r["invested"] for r in h.summary["results"]},
                         {a.id: 100, b.id: 50, c.id: 100})
        self.assertEqual(sum(p.stack for p in (a, b, c)), 350)
        phh, = self.store.db.execute("SELECT private_phh FROM hands").fetchone()
        self.assertEqual(list(HandHistory.loads(phh))[-1].stacks, h.state.stacks)
        self.assertNotIn("private_phh", self.store.history(a.id)[0])
        t.finish()
        if t.hand:
            self.assertNotEqual(t.hand.dealer, a)

    def test_queue_timeout_and_late_join(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        more = [self.add() for _ in range(9)]
        self.assertEqual(t.view(more[-1])["queue"], 1)
        self.assertTrue(all(s.get("cards") in (None, ["?", "?"]) for s in t.view(more[-1])["seats"]))
        t.leave(more[0])
        self.assertIn(more[-1], t.people())
        self.assertNotIn(more[-1], t.hand.players)
        t.deadline = 1
        t.tick()
        self.assertEqual(t.view(a)["phase"], "result")
        self.assertEqual(self.store.history(a.id)[0]["delta"], -10)
        self.assertTrue(all(not r["cards"] for r in self.store.history(b.id)[0]["results"]))
        t.finish()
        self.assertEqual(len(t.hand.players), 10)
        self.assertIn(more[-1], t.hand.players)
        while t.hand.actor:
            t.act("call")
        self.assertEqual(sum(p.score for p in t.people()), 0)

    def test_tenth_seat_with_nine_bots_and_human_priority(self):
        t = self.table
        player = self.add()
        for _ in range(9):
            t.command(player, dict(type="addBot"))
        self.assertEqual(len({p.avatar for p in t.people() if p.bot}), 9)
        with self.assertRaises(ValueError):
            t.command(player, dict(type="addBot"))
        with self.assertRaises(ValueError):
            t.command(player, dict(type="edit", name="玩家", avatar=9))
        t.start()
        self.assertEqual(len(t.hand.players), 10)
        newcomer = self.add()
        self.assertEqual(t.queue, [newcomer])
        while t.hand.actor:
            t.act("call")
        t.finish()
        self.assertIn(newcomer, t.hand.players)
        self.assertEqual(len(t.hand.players), 10)

    def test_rejected_action_keeps_turn(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        cmd = dict(type="move", hand=1, version=1, move="raise", amount=40)
        with self.assertRaises(ValueError):
            t.command(b, cmd)
        with self.assertRaises(ValueError):
            t.command(a, dict(cmd, amount=39))
        t.command(a, cmd)
        t.act("call")
        t.act("call")
        self.assertEqual(t.hand.actor, a)
        with self.assertRaises(ValueError):
            t.command(a, cmd)
        t.deadline = 1
        t.tick()
        self.assertEqual(t.hand.street, "转牌")

    def test_auto_folds_across_blinds_then_returns_with_current_cards(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        t.disconnect(b)
        t.offline[b.id] -= 13
        t.act("call")
        self.assertLess(t.action_deadline() - time.time(), 1)
        for loss in [20, 30, 50]:
            self.assertIs(t.hand.actor, b)
            t.auto_after = 1
            self.assertTrue(t.tick())
            self.assertIn(b.id, t.hand.folded)
            self.assertEqual((b.stack, b.score, a.score), (1000-loss, -loss, loss))
            t.finish()
            if t.hand.actor is a:
                t.act("call")
        self.assertEqual(len(self.store.history(b.id)), 3)
        self.assertEqual(b.hands, 0)
        self.assertIs(t.connect(b), b)
        self.assertIs(t.hand.actor, b)
        own = next(s for s in t.view(b)["seats"] if s and s["id"] == b.id)
        self.assertEqual(own["cards"], t.hand.cards[b.id])
        self.assertGreater(t.action_deadline() - time.time(), 24)
        self.assertTrue(t.view(b)["legal"])
        t.act("call")
        self.assertIs(t.hand.actor, a)

    def test_all_disconnected_freezes_clock_and_explicit_leave_releases_seat(self):
        t = self.table
        a, b = self.add(), self.add()
        with patch("table.time.time", return_value=100) as clock:
            t.start()
            original = t.deadline
            t.disconnect(a)
            self.assertEqual(t.action_deadline(), 112)
            clock.return_value = 103
            t.connect(a)
            self.assertEqual(t.action_deadline(), original)
            t.disconnect(a)
            t.disconnect(b)
            clock.return_value = 703
            self.assertFalse(t.tick())
            self.assertTrue(t.view(a)["paused"])
            t.connect(a)
            self.assertEqual(t.action_deadline(), original + 600)
            self.assertEqual(t.hand.version, 1)
            t.command(a, dict(type="leave"))
            t.act("fold")
            t.finish()
            self.assertIsNone(t.hand)
            self.assertEqual(t.deadline, 0)
            self.assertNotIn(a, t.seats)
            self.assertIn(b, t.seats)

    def test_reconnect_after_flop_uses_latest_progress_and_committed_profile(self):
        t = self.table
        player, token = self.store.login_qq("12345678", "群友")
        a = t.connect(player)
        b = self.add()
        t.start()
        cards = t.hand.cards[a.id].copy()
        t.act("call")
        t.disconnect(a)
        t.act("call")
        t.act("raise", 35)
        current = t.view(t.connect(self.store.find(token)))
        self.assertEqual((current["street"], len(current["board"]), current["legal"]["call"]),
                         ("翻牌", 3, 35))
        self.assertEqual(current["seats"][0]["cards"], cards)
        self.assertEqual(current["actor"], a.id)
        self.assertEqual(current["version"], 4)
        t.command(a, dict(type="move", hand=current["hand"], version=current["version"], move="fold"))
        self.assertEqual(t.view(a)["me"], self.store.find(token).profile())
        self.assertEqual((a.hands, a.score, a.profile()["rate"]), (1, -20, -100))
        self.assertEqual((b.hands, b.score, b.profile()["rate"]), (1, 20, 100))

    def test_away_does_not_restore_folded_cards_or_change_all_in(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        t.start()
        t.command(a, dict(type="away"))
        self.assertIsNone(t.view(a)["legal"])
        with self.assertRaises(ValueError):
            t.command(a, dict(type="move", hand=1, version=1, move="call"))
        t.auto_after = 1
        t.tick()
        t.command(a, dict(type="resume"))
        self.assertIn(a.id, t.hand.folded)
        self.assertEqual(t.view(a)["seats"][0]["cards"], t.hand.cards[a.id])
        self.assertFalse(t.view(b)["seats"][0]["cards"])
        self.assertIsNone(t.view(a)["legal"])
        t.act("raise", 1000)
        t.disconnect(b)
        t.act("call")
        self.assertNotIn(b.id, t.hand.folded)
        self.assertEqual(len(t.hand.board), 5)
        self.assertEqual((a.hands, b.hands, c.hands), (1, 1, 1))
        self.assertEqual(a.profile()["rate"], 0)
        self.assertEqual(sum(p.score for p in (a,b,c)), 0)

    def test_kick_folds_in_order_and_releases_only_after_settlement(self):
        t = self.table
        a, b, c, d = [self.add() for _ in range(4)]
        t.start()
        actor = t.hand.actor
        self.assertIs(actor, d)
        t.begin_tip(c, a.id)
        t.kick(a)
        self.assertIsNone(t.tip_pair)
        self.assertNotIn(a.id, t.online)
        self.assertIs(t.hand.actor, d)
        with self.assertRaises(RejoinRequired):
            t.connect(a, manual=True)
        with self.assertRaises(ValueError):
            t.command(a, dict(type="join"))
        t.kick(d)
        self.assertEqual(t.hand.folded, {a.id, d.id})
        self.assertIs(t.hand.actor, c)
        self.assertIn(a, t.seats)
        t.act("fold")
        self.assertTrue(t.hand.summary)
        self.assertNotIn(a, t.seats)
        self.assertNotIn(d, t.seats)
        self.assertEqual(sum(p.stack for p in (a, b, c, d)), 4000)
        t.finish()
        self.assertEqual(set(p.id for p in t.hand.players), {b.id, c.id})
        with self.assertRaises(RejoinRequired):
            t.connect(a)
        t.connect(a, manual=True)
        self.assertTrue(t.watching(a))

    def test_kick_all_in_preserves_pot_and_history(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        t.act("raise", 1000)
        t.kick(a)
        t.act("call")
        self.assertEqual(len(t.hand.board), 5)
        self.assertNotIn(a.id, t.hand.folded)
        self.assertNotIn(a, t.seats)
        self.assertEqual(a.stack + b.stack, 2000)
        self.assertEqual(len(self.store.history(a.id)), 1)

    def test_kick_waiting_and_watching_releases_queue_immediately(self):
        t = self.table
        self.add()
        self.add()
        t.start()
        watchers = [self.add() for _ in range(8)]
        first, second = self.add(), self.add()
        t.kick(first)
        self.assertEqual(t.queue, [second])
        t.kick(watchers[0])
        self.assertNotIn(watchers[0], t.seats)
        self.assertIn(second, t.seats)
        self.assertTrue(t.watching(second))
        self.assertFalse(t.leaving)
        self.assertEqual(t.hand.version, 1)

    def test_offline_limit_while_paused_and_manual_return(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        with patch("table.time.time", return_value=100) as clock:
            t.disconnect(a)
            t.disconnect(b)
            clock.return_value = 700
            self.assertFalse(t.tick())
            self.assertIsNotNone(t.paused_since)
            clock.return_value = 700.01
            self.assertTrue(t.tick())
            self.assertTrue(t.hand.summary)
            self.assertFalse(t.people())
            self.assertFalse(t.offline)
            self.assertFalse(t.forced)
            for p in (a, b):
                with self.assertRaises(RejoinRequired):
                    t.connect(p)
            t.finish()
            self.assertIsNone(t.hand)
            t.connect(a, manual=True)
            self.assertEqual(t.people(), [a])

    def test_offline_limit_spans_hands_resets_on_return_and_excludes_online_away(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        t.start()
        t.command(c, dict(type="away"))
        t.disconnect(b)
        t.offline[b.id] -= 590
        t.connect(b)
        t.disconnect(b)
        t.offline[b.id] -= 20
        t.act("fold")
        t.act("fold")
        t.finish()
        self.assertIn(b, t.hand.players)
        t.offline[b.id] -= 581
        t.tick()
        self.assertNotIn(b.id, t.room_sessions)
        self.assertIn(c.id, t.away)
        self.assertIn(c.id, t.online)

    def test_late_reconnect_before_timer_cannot_reclaim_an_expired_turn(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        t.disconnect(a)
        t.offline[a.id] -= 601
        with self.assertRaises(RejoinRequired):
            t.connect(a)
        self.assertIn(a.id, t.hand.folded)
        self.assertTrue(t.hand.summary)
        self.assertEqual(t.people(), [b])
        self.assertTrue(self.store.requires_rejoin(a.id))

    def test_reaction_limits_survive_a_rejoin(self):
        t = self.table
        a, b = self.add(), self.add()
        t.start()
        data = dict(target=b.id, item="egg")
        for invalid in (dict(data, target=a.id), dict(data, target=33),
                        dict(data, target=float(b.id)), dict(data, item="other")):
            with self.assertRaises(ValueError):
                t.react(a, invalid)
        with patch("table.time") as clock:
            clock.time.return_value = 100
            clock.monotonic.return_value = 1
            t.react(a, data)
            t.disconnect(a)
            t.connect(a)
            clock.monotonic.return_value = 1.999
            with self.assertRaisesRegex(ValueError, "冷却"):
                t.react(a, dict(data, item="tomato"))
            t.react(b, dict(target=a.id, item="flower"))
            clock.monotonic.return_value = 2
            t.react(a, data)
        t.disconnect(b)
        with self.assertRaisesRegex(ValueError, "在座"):
            t.react(a, data)

    def test_daily_refills_survive_qq_login_and_reset_at_beijing_midnight(self):
        t = self.table
        qq = "111111"
        p = t.connect(self.store.login_qq(qq, "小麦")[0])
        other = self.add()
        def bust(player):
            with self.store.db as db:
                db.execute("UPDATE players SET stack=0 WHERE id=?", (player.id,))
            player.stack = 0

        midnight = (int(time.time()) + 28800) // 86400 * 86400 + 57600
        with patch("table.time.time", return_value=midnight-1) as clock:
            for n in (3, 2, 1):
                bust(p)
                self.assertEqual(t.view(p)["refillsLeft"], n)
                t.command(p, dict(type="refill"))
                self.assertEqual((p.stack, p.score), (2000, 0))
                with self.assertRaises(ValueError):
                    t.command(p, dict(type="refill"))
            bust(p)
            t.leave(p)
            p = t.connect(self.store.login_qq(qq, "新群名片")[0])
            self.assertFalse(t.view(p)["canRefill"])
            with self.assertRaisesRegex(ValueError, "3 次"):
                t.command(p, dict(type="refill"))
            bust(other)
            self.assertEqual(t.view(other)["refillsLeft"], 3)
            clock.return_value = midnight
            self.assertTrue(t.tick())
            self.assertEqual(t.view(p)["refillsLeft"], 3)
            t.command(p, dict(type="refill"))
            self.assertEqual(p.stack, 2000)

    def test_exclusive_tip_and_replay_protection(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        start = dict(type="tipStart", target=b.id)
        with patch("table.time.monotonic", return_value=100) as clock:
            t.command(a, start)
            token = t.view(a)["tip"]["token"]
            self.assertIsNone(t.view(b)["tip"])
            for sender, target in [(b,a), (c,b), (a,c)]:
                with self.assertRaisesRegex(ValueError, "打赏进行中"):
                    t.command(sender, dict(type="tipStart", target=target.id))
            data = dict(item="tip", target=b.id, amount=3000, token=token)
            for invalid in (dict(data,target=c.id), dict(data,token=""), dict(data,target=[b.id,c.id]),
                            *(dict(data,amount=n) for n in (0, -1, True, 1.5, "1", 3001))):
                with self.assertRaises(ValueError):
                    t.react(a, invalid)
            self.assertEqual(t.react(a, data)["amount"], 3000)
            self.assertEqual((a.stack, b.stack, a.score, b.score), (-2000, 4000, 0, 0))
            self.assertEqual((a.tip_limit, b.tip_limit), (0, 6000))
            self.assertEqual(self.store.ranking(), [])
            with self.assertRaises(ValueError):
                self.store.tip(a, b, 1)
            with self.assertRaisesRegex(ValueError, "冷却"):
                t.react(a, dict(item="beg", target=a.id))
            clock.return_value += 1
            t.react(a, dict(item="beg", target=a.id))
            with self.assertRaisesRegex(ValueError, "打赏进行中"):
                t.command(c, start)
            clock.return_value += 2
            with self.assertRaises(ValueError):
                t.react(a, data)
            t.command(c, start)
            t.command(c, dict(type="tipCancel", target=b.id))
            t.command(b, dict(type="tipStart",target=c.id))
            t.disconnect(c)
            self.assertFalse(t.view(b)["tipBusy"])
            t.command(b, dict(type="tipStart",target=a.id))
            clock.return_value += 31
            t.tick()
            self.assertFalse(t.view(a)["tipBusy"])
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM tips").fetchone()[0], 1)

    def test_tip_during_hand_preserves_betting_and_settles_once(self):
        t = self.table
        player, token = self.store.login(None)
        a, b = t.connect(player), self.add()
        t.start()
        before = t.view(a)
        t.command(a, dict(type="tipStart", target=b.id))
        t.react(a, dict(item="tip", target=b.id, amount=1750, token=t.view(a)["tip"]["token"]))
        self.assertEqual(t.view(a)["legal"], before["legal"])
        self.assertEqual(t.view(a)["seats"][0]["available"], 990)
        self.assertFalse(t.view(a)["canRefill"])
        t.act("fold")
        self.assertEqual((a.stack, a.score, b.stack, b.score), (-760, -10, 2760, 10))
        self.assertEqual([(p["id"], p["score"]) for p in self.store.ranking()], [(b.id, 10), (a.id, -10)])
        self.assertEqual(self.store.find(token).profile(), a.profile())
        self.assertEqual(self.store.history(a.id)[0]["delta"], -10)
        t.command(a, dict(type="refill"))
        self.assertEqual((a.stack, a.score), (1240, -10))
        self.assertEqual(self.store.find(token).profile(), a.profile())

    def test_tip_ranking_counts_gross_sent_and_excludes_received_only(self):
        a, b, c = self.add(), self.add(), self.add()
        self.store.tip(a, b, 500)
        self.store.tip(b, a, 700)
        self.store.tip(a, c, 250)
        self.assertEqual([(p["id"], p["sent"], p["times"]) for p in self.store.tip_ranking()],
                         [(a.id, 750, 2), (b.id, 700, 1)])
        self.assertEqual(self.store.ranking(), [])

    def test_reset_rankings_preserves_profiles_and_counts_only_new_activity(self):
        s, t = self.store, self.table
        player, token = s.login(None)
        a, b = t.connect(player), self.add()
        s.tip(a, b, 500)
        t.start()
        t.act("call")
        t.act("call")
        t.act("raise", 35)
        t.act("fold")
        before = (a.profile(), a.tip_limit, s.history(a.id))
        s.reset_rankings()
        saved = s.find(token)
        self.assertEqual((saved.profile(), saved.tip_limit, s.history(a.id)), before)
        self.assertEqual((s.ranking(), s.tip_ranking()), ([], []))

        c, _ = s.login(None)
        s.tip(a, c, 10)
        s.tip(c, a, 25)
        self.assertEqual([(p["id"], p["sent"], p["times"]) for p in s.tip_ranking()],
                         [(c.id, 25, 1), (a.id, 10, 1)])
        self.assertEqual(s.ranking(), [])
        t.finish()
        t.act("fold")
        self.assertEqual([(p["id"], p["score"], p["hands"], p["wins"]) for p in s.ranking()],
                         [(a.id, 10, 0, 0), (b.id, -10, 0, 0)])
        t.finish()
        t.act("fold")
        self.assertEqual([(p["id"], p["score"]) for p in s.ranking()], [(a.id, 0), (b.id, 0)])
        s.reset_rankings()
        self.assertEqual((s.ranking(), s.tip_ranking()), ([], []))

    def test_migrate_tip_scores_once_preserves_reset_chips_and_allowance(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "legacy.sqlite3"
        legacy = Store(path)
        a, token = legacy.login_qq("12345678", "A")
        b, other = legacy.login(None)
        with legacy.db as db:
            db.execute("ALTER TABLE players DROP COLUMN tip_net")
            db.executemany("INSERT INTO tips(sender,recipient,amount) VALUES(?,?,?)",
                           [(a.id, b.id, 1400), (b.id, a.id, 100)])
            db.execute("UPDATE players SET score=8690,stack=0,debt=310 WHERE id=?", (a.id,))
            db.execute("UPDATE players SET score=1300,stack=2300 WHERE id=?", (b.id,))
        legacy.db.close()
        for _ in range(2):
            store = Store(path)
            try:
                sender, recipient = store.find(token), store.find(other)
                self.assertEqual((sender.score, sender.stack, sender.tip_limit), (9990, -310, 11690))
                self.assertEqual((recipient.score, recipient.stack, recipient.tip_limit), (0, 2300, 4300))
                self.assertEqual(store.db.execute("SELECT score FROM player_profiles").fetchone()[0], 9990)
                self.assertEqual([p["id"] for p in store.ranking()], [a.id])
                self.assertEqual([p["sent"] for p in store.tip_ranking()], [1400, 100])
            finally:
                store.db.close()

    def test_broke_spectator_can_request_and_receive_tip(self):
        t = self.table
        a, b, c = self.add(), self.add(), self.add()
        self.store.tip(c, a, 1000)
        t.start()
        self.assertTrue(t.watching(c))
        t.react(c, dict(target=c.id, item="beg"))
        with self.assertRaises(ValueError):
            t.react(c, dict(target=a.id, item="beg"))
        t.command(a, dict(type="tipStart",target=c.id))
        t.react(a, dict(item="tip", amount=1000, target=c.id, token=t.view(a)["tip"]["token"]))
        self.assertEqual(c.stack, 1000)
        self.assertNotIn(c, t.hand.players)
        t.act("fold")
        t.finish()
        self.assertIn(c, t.hand.players)

    def test_tip_rolls_back_if_recipient_balance_changed(self):
        a, b = self.add(), self.add()
        b.stack += 1
        with self.assertRaises(ValueError):
            self.store.tip(a, b, 300)
        self.assertEqual((a.stack, a.score), (1000, 0))
        self.assertEqual(tuple(self.store.db.execute("SELECT stack,score FROM players WHERE id=?",
                                                      (a.id,)).fetchone()), (1000, 0))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM tips").fetchone()[0], 0)
        self.assertEqual(self.store.tip_ranking(), [])
        self.assertEqual(a.tip_limit, 3000)
        self.assertEqual(self.store.db.execute("SELECT tip_net FROM players WHERE id=?", (a.id,)).fetchone()[0], 0)


def read_until(ws, test):
    for _ in range(15):
        msg = ws.receive_json()
        if test(msg):
            return msg
    raise AssertionError("snapshot missing")


class LocalAdminTest(unittest.TestCase):
    def test_manual_settlement_aborts_hand_and_restarts_once(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "poker.sqlite3"
        store = Store(path)
        player, token = store.login(None)
        other, offline = store.login_qq("12345678", "离线")
        with store.db as db:
            db.execute("UPDATE players SET stack=25321,diamonds=3 WHERE id=?", (player.id,))
            db.execute("UPDATE players SET debt=1500,score=-1500 WHERE id=?", (other.id,))
        store.db.close()
        app = make_app(path, bridge_url="http://127.0.0.1:0")
        origin = "http://127.0.0.1:8765"
        with TestClient(app, base_url=origin, client=("127.0.0.1", 51234)) as client:
            def stop_table():
                app.state.restarting = True

            with patch.object(app.state, "restart", side_effect=stop_table) as restart, \
                    client.websocket_connect("/ws") as ws:
                ws.send_json(dict(type="hello", token=token))
                ws.receive_json()
                ws.receive_json()
                ws.send_json(dict(type="addBot"))
                ws.receive_json()
                client.portal.call(app.state.table.start)
                data = client.get("/admin/players").json()
                self.assertEqual(data["hand"], 1)
                body = dict(instance=data["instance"], version=data["version"])
                url = "/admin/settle"
                self.assertEqual(client.post(url, json=body).status_code, 403)
                client.headers["Origin"] = origin
                self.assertEqual(client.post(url, json=body | {"instance": "old"}).status_code, 409)
                with patch.object(Store, "settle_diamonds", side_effect=sqlite3.OperationalError("busy")):
                    self.assertEqual(client.post(url, json=body).status_code, 503)
                restart.assert_not_called()
                self.assertEqual(client.get("/admin/players").json()["hand"], 1)
                self.assertEqual(client.post(url, json=body).status_code, 200)
                self.assertEqual(client.post(url, json=body).status_code, 503)
                restart.assert_called_once()
        saved = Store(path)
        self.addCleanup(saved.db.close)
        self.assertEqual(saved.last_hand(), 0)
        self.assertEqual(saved.db.execute("SELECT count(*) FROM weekly_settlements").fetchone()[0], 0)
        live = saved.find(token)
        self.assertEqual((live.stack, live.diamonds, live.hands, live.score), (5000, 5, 0, 0))
        p = saved.find(offline)
        self.assertEqual((p.stack, p.diamonds, p.score), (5000, 0, -1500))

    def test_kick_invalidates_automatic_reconnect_and_stale_admin_requests(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "poker.sqlite3"
        app = make_app(path, bridge_url="http://127.0.0.1:0")
        origin = "http://127.0.0.1:8765"
        with TestClient(app, base_url=origin, client=("127.0.0.1", 51234)) as client:
            with client.websocket_connect("/ws") as ws:
                ws.send_json(dict(type="hello"))
                token = ws.receive_json()["token"]
                pid = ws.receive_json()["me"]["id"]
                url = f"/admin/players/{pid}/kick"
                snapshot = client.get("/admin/players").json()
                body = dict(instance=snapshot["instance"], hand=None, session=snapshot["players"][0]["session"])
                self.assertEqual(client.post(url, json=body).status_code, 403)
                client.headers["Origin"] = origin
                for change in ({"hand": 1}, {"instance": "old"}, {"session": "old"}):
                    self.assertEqual(client.post(url, json=body | change).status_code, 409)
                self.assertEqual(client.post(url, json=body).status_code, 200)
                with self.assertRaises(WebSocketDisconnect) as closed:
                    ws.receive_json()
                self.assertEqual(closed.exception.code, 4002)
                self.assertEqual(client.post(url, json=body).status_code, 409)
            with client.websocket_connect("/ws") as ws:
                ws.send_json(dict(type="hello", token=token, manual=True))
                self.assertEqual(ws.receive_json()["token"], token)
                self.assertEqual(ws.receive_json()["me"]["id"], pid)
                self.assertEqual(client.post(url, json=body).status_code, 409)
                body["session"] = client.get("/admin/players").json()["players"][0]["session"]
                self.assertEqual(client.post(url, json=body).status_code, 200)
        with TestClient(make_app(path, bridge_url="http://127.0.0.1:0")) as client:
            with client.websocket_connect("/ws") as ws:
                ws.send_json(dict(type="hello", token=token))
                with self.assertRaises(WebSocketDisconnect) as closed:
                    ws.receive_json()
                self.assertEqual(closed.exception.code, 4002)

    def test_only_local_current_balance_can_trigger_restart(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "poker.sqlite3"
        store = Store(path)
        sender, token = store.login_qq("12345678", "玩家")
        recipient, _ = store.login(None)
        store.tip(sender, recipient, 1400)
        store.db.close()

        app = make_app(path, bridge_url="http://127.0.0.1:0")
        origin = "http://127.0.0.1:8765"
        with TestClient(app, base_url=origin, client=("127.0.0.1", 51234)) as client:
            with patch.object(app.state, "restart") as restart:
                url = f"/admin/players/{sender.id}"
                snapshot = client.get("/admin/players").json()
                self.assertEqual([p["stack"] for p in snapshot["players"]], [-400, 2400])
                self.assertNotIn("identity", snapshot["players"][0])
                body = dict(instance=snapshot["instance"], hand=None, expected=-400, amount=0)
                self.assertEqual(client.post(url, json=body).status_code, 403)
                client.headers["Origin"] = origin
                for change, status in [({"amount": -1}, 422), ({"amount": True}, 422),
                                       ({"expected": 10}, 409), ({"instance": "old"}, 409),
                                       ({"hand": 1}, 409)]:
                    self.assertEqual(client.post(url, json=body | change).status_code, status)
                restart.assert_not_called()
                self.assertEqual(client.post(url, json=body).status_code, 200)
                self.assertEqual(client.post(url, json=body).status_code, 409)
                restart.assert_called_once()

        reopened = Store(path)
        self.addCleanup(reopened.db.close)
        saved = reopened.find(token)
        self.assertEqual((saved.stack, saved.score, saved.tip_limit), (0, 0, 1600))
        self.assertEqual(reopened.db.execute("SELECT count(*) FROM credits").fetchone()[0], 2)


class WebSocketTest(unittest.TestCase):
    def test_join_during_startup_settlement(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "game.sqlite3"
        store = Store(path)
        p, token = store.login(None)
        store.set_chips(p.id, 1000, 21700)
        store.db.close()
        release = threading.Event()
        settle = Store.settle_diamonds

        def delayed(store, scheduled):
            if not release.wait(5):
                raise TimeoutError("Room did not open during settlement")
            return settle(store, scheduled)

        with patch("table.time.time", return_value=1798945200), patch.object(Store, "settle_diamonds", delayed):
            with TestClient(make_app(path, bridge_url="http://127.0.0.1:0")) as client, client.websocket_connect("/ws") as ws:
                ws.send_json(dict(type="hello", token=token))
                ws.receive_json()
                waiting = ws.receive_json()
                release.set()
                self.assertTrue(waiting["settling"])
                self.assertEqual(waiting["phase"], "idle")
                ready = read_until(ws, lambda s: not s["settling"])
                self.assertEqual((ready["me"]["stack"], ready["me"]["diamonds"]), (5000, 2))

    def test_two_sessions_reconnect_and_reopen_database(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "game.sqlite3"
            app = make_app(db)
            with TestClient(app) as client, client.websocket_connect("/ws") as b:
                with client.websocket_connect("/ws") as a:
                    a.send_json(dict(type="hello"))
                    token = a.receive_json()["token"]
                    me = a.receive_json()["me"]["id"]
                    b.send_json(dict(type="hello"))
                    b.receive_json()
                    first = read_until(a, lambda s: s["phase"] == "play")
                    other = read_until(b, lambda s: s["phase"] == "play")
                    own = first["seats"][0]["cards"]
                    self.assertEqual(other["seats"][0]["cards"], ["?", "?"])
                    self.assertEqual(first["actor"], me)
                    target = other["me"]["id"]
                    a.send_json(dict(type="reaction", target=target, item="flower", sender=target))
                    event = a.receive_json()
                    self.assertEqual(event, b.receive_json())
                    self.assertEqual((event["type"], event["sender"], event["target"], event["item"]),
                                     ("reaction", me, target, "flower"))
                with client.websocket_connect("/ws") as rejoined:
                    rejoined.send_json(dict(type="hello", token=token))
                    rejoined.receive_json()
                    new = rejoined.receive_json()
                    self.assertEqual(own, new["seats"][0]["cards"])
                    self.assertEqual(new["deadline"], first["deadline"])
                    self.assertGreater(new["reactionReadyAt"], new["now"])
                    rejoined.send_json(dict(type="reaction", target=target, item="egg"))
                    self.assertIn("冷却", rejoined.receive_json()["message"])
                    rejoined.send_json(dict(type="move", hand=1, version=1, move="fold"))
                    read_until(b, lambda s: s["phase"] == "result")
                    b.send_json(dict(type="history"))
                    history = read_until(b, lambda s: s["type"] == "history")
                    self.assertNotEqual(history["items"][0]["mine"], own)
            with TestClient(make_app(db)) as c, c.websocket_connect("/ws") as ws:
                ws.send_json(dict(type="hello", token=token))
                ws.receive_json()
                profile = ws.receive_json()["me"]
                self.assertEqual((profile["id"], profile["score"], profile["stack"]), (me, -10, 990))
