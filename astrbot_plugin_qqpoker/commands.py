"""Mention-only group commands and the local QQPoker control client."""

import asyncio
import math
import os
import sqlite3
import subprocess
import time
from dataclasses import dataclass

import aiohttp

from .bridge import GROUP
from .entrance import allowed_link, check_page
from .messages import QQ
from .records import stats

LOCAL = "http://127.0.0.1:8765"
ENTRY = {"德州", "poker", "德州扑克", "德一把"}
QUERY = "查询德州战绩"
GROUP_STATS_ENABLED = False
NETWORK_ERRORS = (aiohttp.ClientError, OSError, TimeoutError, ValueError)


@dataclass(frozen=True)
class Command:
    kind: str
    sender: str
    target: str = ""


def parse(raw):
    """Inspect real OneBot at segments, never names or synthesized '@' text."""
    if (not isinstance(raw, dict) or raw.get("message_type") != "group"
            or str(raw.get("group_id")) != str(GROUP) or not isinstance(raw.get("message"), list)):
        return None
    bot, sender = str(raw.get("self_id")), str(raw.get("user_id"))
    if not QQ.fullmatch(bot) or not QQ.fullmatch(sender) or sender == bot:
        return None
    mentions = []
    parts = []
    for seg in raw["message"]:
        if not isinstance(seg, dict) or not isinstance(seg.get("data"), dict):
            return None
        data = seg["data"]
        if seg.get("type") == "at":
            mentions.append(str(data.get("qq")))
        elif seg.get("type") == "text" and isinstance(data.get("text"), str):
            if len(mentions) != 1 and data["text"].strip():
                return None
            parts.append(data["text"])
        else:
            return None
    if not mentions or mentions[0] != bot:
        return None
    text = "".join(parts).strip().lower()
    if text in ENTRY and len(mentions) == 1:
        return Command("entry", sender)
    if text.startswith(QUERY):
        if not GROUP_STATS_ENABLED:
            # Consume the old command without passing it on to the LLM.
            return Command("disabled", sender)
        if (text == QUERY and len(mentions) == 2 and mentions[1] != bot
                and QQ.fullmatch(mentions[1])):
            return Command("stats", sender, mentions[1])
        return Command("invalid", sender)
    return None


class PokerCommands:
    def __init__(self, root, key, session, base=LOCAL):
        self.root = root
        self.database = root / "data/poker.sqlite3"
        self.headers = {"Authorization": f"Bearer {key}"}
        self.session = session
        self.base = base
        self.cooldowns = {}

    async def local_link(self):
        async with self.session.get(self.base + "/api/invite", allow_redirects=False) as res:
            res.raise_for_status()
            data = await res.json()
        url = data.get("url") if isinstance(data, dict) else None
        return url if allowed_link(self.database.parent, url) else None

    async def current_link(self):
        try:
            async with self.session.get(self.base + "/api/status", allow_redirects=False) as res:
                res.raise_for_status()
                status = await res.json()
            if (not isinstance(status, dict) or status.get("game") != "QQPoker"
                    or status.get("group") != GROUP or status.get("running") is not True
                    or status.get("astrbot") is not True):
                return None
            url = await self.local_link()
            # The tunnel may disappear or change address while this request is in flight.
            if url and await check_page(self.session, url) and url == await self.local_link():
                return url
        except NETWORK_ERRORS:
            pass
        return None

    def launch(self):
        # No input from QQ enters the command, working directory or environment.
        python = self.root / ".venv/Scripts/python.exe"
        script = self.root / "share.py"
        if not python.is_file() or not script.is_file():
            raise FileNotFoundError("QQPoker 项目路径无效")
        env = os.environ.copy()
        for key in ("PYTHONHOME", "PYTHONPATH", "QQPOKER_DB", "QQPOKER_PORT"):
            env.pop(key, None)
        with (self.root / "data/astrbot-share.log").open("ab") as log:
            return subprocess.Popen(
                [str(python), "-X", "utf8", "-u", str(script)], cwd=self.root, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    async def entry(self):
        url = await self.current_link()
        if not url:
            try:
                child = await asyncio.to_thread(self.launch)
                deadline = time.monotonic() + 300
                while time.monotonic() < deadline:
                    await asyncio.sleep(1.5)
                    url = await self.current_link()
                    # A zero exit can also mean another share.py owns the lock.
                    if url or child.poll() not in (None, 0):
                        break
            except OSError:
                pass
        if not url:
            return "暂时无法取得德州牌桌的外网链接，请稍后再试。"
        return f"♠ 德州扑克 · 点击入桌\n{url}\n若入口失效，请重新 @机器人 德州。"

    async def lookup(self, qq):
        try:
            async with self.session.post(self.base + "/api/qq/stats", headers=self.headers,
                                         json=qq, allow_redirects=False) as res:
                if res.status == 200:
                    return await res.json()
        except NETWORK_ERRORS:
            pass
        # An offline table should not have to open an Internet tunnel for stats.
        if not self.database.exists():
            return None
        return await asyncio.to_thread(stats, self.database, qq)

    async def query(self, command):
        if command.kind != "stats":
            return "请在「查询德州战绩」后只 @ 一位玩家，不能查询机器人。"
        now = time.monotonic()
        self.cooldowns = {q: end for q, end in self.cooldowns.items() if end > now}
        if command.sender in self.cooldowns:
            wait = math.ceil(self.cooldowns[command.sender] - now)
            return f"战绩查询冷却中，请 {wait} 秒后再试。"
        self.cooldowns[command.sender] = now + 60
        try:
            row = await self.lookup(command.target)
        except (sqlite3.Error, OSError):
            self.cooldowns.pop(command.sender, None)
            return "暂时无法读取牌局记录，请稍后再试。"
        if not row:
            return "这位玩家还没有德州牌局记录。"
        return (f"♠ {row['name']} 的德州战绩\n场次数：{row['hands']} 场\n"
                f"当前总得分：{row['score']}\n场均收益：{row['average']:.2f}\n"
                f"得分平均回报率：{row['rate']:.2f}%\n可用钻石：{row['diamonds']} 颗")
