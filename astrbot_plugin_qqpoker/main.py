import asyncio
from contextlib import suppress
from pathlib import Path

import aiohttp
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Star, StarTools

from .bridge import GroupBridge, send_group
from .commands import PokerCommands, parse


class PokerFilter(filter.CustomFilter):
    def filter(self, event, cfg):
        if event.get_platform_name() != "aiocqhttp":
            return False
        command = parse(event.message_obj.raw_message)
        if command is None:
            return False
        event.set_extra("qqpoker_command", command)
        return True


class QQPoker(Star):
    bridge = None
    session = None
    opening = None

    def client(self):
        for platform in self.context.platform_manager.get_insts():
            if platform.meta().name == "aiocqhttp":
                bot = platform.get_client()
                # The adapter object exists even when NapCat is disconnected.
                if getattr(bot, "_wsr_api_clients", True):
                    return bot
        return None

    async def initialize(self):
        directory = StarTools.get_data_dir("astrbot_plugin_qqpoker")
        key = (directory / "bridge.key").read_text("ascii").strip()
        root = Path((directory / "project.txt").read_text("utf-8").strip())
        if not root.is_absolute() or not (root / "share.py").is_file():
            raise ValueError("请在 QQPoker 目录重新运行 install_astrbot.py")
        self.bridge = GroupBridge(self.client, key, root / "data/poker.sqlite3")
        await self.bridge.start()
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4))
        self.commands = PokerCommands(root, key, self.session)
        self.logger.info("QQPoker 已就绪：叫桌、战报和牌局消息桥。")

    @filter.custom_filter(PokerFilter, priority=1000)
    async def poker_command(self, event: AstrMessageEvent):
        """@机器人 德州 / poker / 德州扑克 / 德一把"""
        command = event.get_extra("qqpoker_command")
        if not command:
            return
        event.should_call_llm(False)
        event.stop_event()
        if command.kind == "disabled":
            return
        if command.kind == "entry":
            # Opening a tunnel can take minutes; one eventual reply serves the group.
            if self.opening is None or self.opening.done():
                self.opening = asyncio.create_task(self.reply(command))
        else:
            await self.reply(command)

    async def reply(self, command):
        try:
            if command.kind == "entry":
                text = await self.commands.entry()
            else:
                text = await self.commands.query(command)
            bot = self.client()
            if bot:
                await send_group(bot, text)
        except Exception as exc:
            self.logger.warning("QQPoker 群指令回复失败：%s", type(exc).__name__)

    async def terminate(self):
        if self.opening:
            self.opening.cancel()
            with suppress(asyncio.CancelledError):
                await self.opening
        if self.session:
            await self.session.close()
        if self.bridge:
            await self.bridge.close()
