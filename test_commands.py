import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import aiohttp

from astrbot_plugin_qqpoker.bridge import GROUP
from astrbot_plugin_qqpoker.commands import Command, PokerCommands, parse
from astrbot_plugin_qqpoker.records import highlights, stats, victory_tier
from store import Store
from table import Table
from test_game import finish_standard, start_standard

BOT = "12345000"
PLAYER = "12345678"
OTHER = "87654321"


def at(qq):
    return {"type": "at", "data": {"qq": qq}}


def text(s):
    return {"type": "text", "data": {"text": s}}


def event(*parts, **kwargs):
    return {**dict(message_type="group", group_id=GROUP, self_id=int(BOT),
                   user_id=int(PLAYER), message=list(parts)), **kwargs}


class CommandTest(unittest.TestCase):
    def test_only_real_mentions_in_one_group(self):
        for alias in ("德州", "poker", "POKER", "德州扑克", "德一把"):
            self.assertEqual(parse(event(at(BOT), text(" " + alias + " "))), Command("entry", PLAYER))
        for msg in (event(text("@bot 德州")), event(at(OTHER), text("德州")),
                    event(at(BOT), text("德州"), group_id=GROUP + 1),
                    event(at(BOT), text("德州"), user_id=BOT),
                    event(at(BOT), text("德州"), message_type="private"),
                    event(at(BOT), text("德州聊天")), event(at(BOT), text("德州"), at(PLAYER)),
                    event(at(BOT), text("德州"), {"type": "image", "data": {}})):
            self.assertIsNone(parse(msg))
        query = (at(BOT), text(" 查询德州战绩 "))
        for targets in ((at(int(OTHER)), text(" ")), (at(PLAYER),),
                        (), (at(BOT),), (at("all"),), (text("@玩家"),),
                        (at(OTHER), at(PLAYER)), (at(OTHER), at(OTHER))):
            self.assertEqual(parse(event(*query, *targets)).kind, "disabled")

    def test_winner_boundaries(self):
        results = [dict(id=i, rank=rank, delta=delta) for i, (rank, delta) in enumerate([
            ("四条", 5), ("同花顺", 5), ("皇家同花顺", 3000), ("", 2501),
            ("葫芦", 2500), ("高牌", 2499), ("四条", 0), ("四条", -5),
            ("四条", 5000)], 1)]
        hand = dict(results=results, small_blind=5)
        self.assertEqual([victory_tier(r, 5) for r in results], [
            "high", "special", "special", "medium", "low", "low", None, None, "high"])
        results.extend(dict(id=i, rank="", delta=n) for i, n in enumerate((4999, 5000, 5001), 10))
        members = set(range(1, 13)) - {9}
        for blind in (5, 10):
            hand["small_blind"] = blind
            self.assertEqual(highlights(hand, members), results[:3] + results[-2:])

    def test_migrate_fold_and_unmatched_raise_without_changing_score(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "poker.sqlite3"
        store = Store(path)
        table = Table(store)
        table.connect(store.login_qq(PLAYER, "A")[0])
        table.connect(store.login_qq(OTHER, "B")[0])
        start_standard(table)
        table.act("raise", 800)
        table.act("fold")
        self.assertEqual(stats(path, PLAYER), dict(name="A", hands=0, score=20, rate=0, average=0, diamonds=0))
        finish_standard(table)
        table.act("call")
        table.act("call")
        table.act("raise", 20)
        table.act("fold")
        self.assertEqual(stats(path, PLAYER), dict(name="A", hands=1, score=40, rate=100, average=20, diamonds=0))
        store.db.execute("DROP VIEW player_profiles")
        store.db.execute("ALTER TABLE players DROP COLUMN counted_score")
        store.db.execute("ALTER TABLE players DROP COLUMN rate_sum")
        store.db.execute("UPDATE players SET hands=2")
        store.db.commit()
        store.db.execute("ALTER TABLE results DROP COLUMN invested")
        store.db.close()
        migrated = Store(path)
        self.addCleanup(migrated.db.close)
        self.assertEqual(stats(path, PLAYER), dict(name="A", hands=1, score=40, rate=100, average=20, diamonds=0))
        self.assertEqual(stats(path, OTHER), dict(name="B", hands=1, score=-40, rate=-100, average=-20, diamonds=0))
        self.assertEqual([r[0] for r in migrated.db.execute("SELECT invested FROM results")],
                         [20, 20, 20, 20])

    def test_backfill_average_preserves_return_rate_reset(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "poker.sqlite3"
        store = Store(path)
        player, token = store.login_qq(PLAYER, "A")
        for hand, delta in enumerate((20, -10), 1):
            seat = dict(id=player.id, invested=10, delta=delta, stack=1010)
            store.save(dict(hand=hand, board=["As", "Kh", "Qd"], results=[seat]), "", {player.id: []})
        # The old database reset returns and scores immediately after the first hand.
        with store.db as db:
            db.execute("DROP VIEW player_profiles")
            db.execute("ALTER TABLE players DROP COLUMN counted_score")
            db.execute("UPDATE players SET rate_base=1, rate_sum=-100, score=9990")
            db.execute("CREATE VIEW player_profiles AS SELECT qq,name,hands,score,rate_sum AS rate FROM players")
        store.db.close()

        migrated = Store(path)
        self.addCleanup(migrated.db.close)
        profile = migrated.find(token).profile()
        expected = dict(name="A", hands=2, score=9990, rate=-100, average=5, diamonds=0)
        self.assertEqual({key: profile[key] for key in expected}, expected)
        self.assertEqual(stats(path, PLAYER), expected)

    def test_roster_refresh_keeps_scores_credits_and_sessions(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "poker.sqlite3"
        store = Store(path)
        self.addCleanup(store.db.close)
        store.sync_roster({PLAYER:"新玩家", OTHER:"没玩过"})
        self.assertEqual(stats(path, OTHER), dict(name="没玩过", hands=0, score=0, rate=0, average=0, diamonds=0))
        self.assertEqual(store.ranking(), [])
        player, token = store.login_qq(PLAYER, "新玩家")
        for i, (cost, net) in enumerate([(20, 5), (10, -10), (8, 0)], 1):
            seat = dict(id=player.id, invested=cost, delta=net, stack=995)
            store.save(dict(hand=i, board=["As","Kh","Qd"], results=[seat]), "", {player.id: []})
        store.sync_roster({PLAYER:"改名", OTHER:"没玩过"})
        store.sync_roster({PLAYER:"改名"})
        fresh = store.find(token)
        self.assertEqual((fresh.id, fresh.name, fresh.stack, fresh.hands, fresh.score, fresh.wins),
                         (player.id, "改名", 995, 3, -5, 1))
        self.assertEqual(fresh.profile()["rate"], 100)
        self.assertEqual(stats(path, PLAYER), dict(name="改名", hands=3, score=-5, rate=100, average=-5 / 3, diamonds=0))
        self.assertEqual(store.db.execute("SELECT count(*) FROM credits").fetchone()[0], 2)
        self.assertEqual(store.db.execute("SELECT count(*) FROM player_profiles").fetchone()[0], 2)


class CommandClientTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        session = await self.enterAsyncContext(aiohttp.ClientSession())
        self.commands = PokerCommands(root, "k" * 48, session, "http://127.0.0.1:0")

    async def test_offline_average_includes_zero_losses_and_older_hands(self):
        store = Store(self.commands.database)
        player, token = store.login_qq(PLAYER, "群名片")
        for i, (cost, net) in enumerate([(20, 5), (10, -10)] + [(8, 0)] * 40, 1):
            row = dict(id=player.id, invested=cost, delta=net, stack=1000)
            store.save(dict(hand=i, board=["As","Kh","Qd"], results=[row]), "", {player.id: []})
        self.assertEqual(store.find(token).profile()["average"], -5 / 42)
        self.assertAlmostEqual(store.find(token).profile()["rate"], 300 / 42)
        self.assertEqual(store.ranking()[0]["rate"], stats(self.commands.database, PLAYER)["rate"])
        store.db.close()
        command = Command("stats", PLAYER, PLAYER)
        self.assertEqual(await self.commands.query(command),
                         "♠ 群名片 的德州战绩\n场次数：42 场\n当前总得分：-5\n场均收益：-0.12\n得分平均回报率：7.14%\n可用钻石：0 颗")
        self.assertIn("还没有", await self.commands.query(Command("stats", OTHER, OTHER)))

    async def test_query_limit_is_per_sender_including_simultaneous_messages(self):
        c = self.commands
        c.lookup = AsyncMock(return_value=dict(name="玩家", hands=1, score=10, rate=100, average=10, diamonds=0))
        a, b = Command("stats", PLAYER, OTHER), Command("stats", OTHER, PLAYER)
        clock = Mock()
        with patch("astrbot_plugin_qqpoker.commands.time", clock):
            clock.monotonic.return_value = 100
            self.assertIn("只 @", await c.query(Command("invalid", PLAYER)))
            first, second = await asyncio.gather(c.query(a), c.query(a))
            self.assertIn("100.00%", first)
            self.assertIn("60 秒", second)
            self.assertIn("100.00%", await c.query(b))
            clock.monotonic.return_value = 159.9
            self.assertIn("1 秒", await c.query(Command("stats", PLAYER, PLAYER)))
            clock.monotonic.return_value = 160
            self.assertIn("100.00%", await c.query(a))
        self.assertEqual(c.lookup.await_count, 3)

    async def test_ready_and_cold_invite(self):
        c = self.commands
        link = "https://poker.app.lhr.life/play/" + "a" * 32
        c.launch = Mock()
        c.current_link = AsyncMock(side_effect=[link, None, link])
        self.assertIn(link, await c.entry())
        c.launch.assert_not_called()
        with patch("astrbot_plugin_qqpoker.commands.asyncio.sleep", new_callable=AsyncMock):
            self.assertIn(link, await c.entry())
        c.launch.assert_called_once_with()
