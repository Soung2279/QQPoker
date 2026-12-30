"""QQPoker's end of the local AstrBot bridge. No browser talks to OneBot."""

import asyncio
import logging
import secrets
import time
from collections import OrderedDict, deque
from contextlib import suppress

import aiohttp

from astrbot_plugin_qqpoker.bridge import GROUP
from astrbot_plugin_qqpoker.messages import QQ

LOCAL = "http://127.0.0.1:8766"
OFFLINE = "暂时无法读取群成员，请检查 AstrBot 和 QQ 连接后重试"
NETWORK_ERRORS = (aiohttp.ClientError, OSError, TimeoutError, ValueError)
logger = logging.getLogger(__name__)


class GroupUnavailable(ValueError):
    """A failed group lookup is distinct from a confirmed non-member."""


class Photos:
    """Short-lived opaque URLs, also used for chat senders without a player account."""

    def __init__(self, session):
        self.session = session
        self.latest = {}
        self.entries = OrderedDict()
        self.limit = asyncio.Semaphore(8)

    def url(self, qq, refresh=False):
        if not isinstance(qq, str) or not QQ.fullmatch(qq):
            return None
        handle = self.latest.get(qq)
        if not handle or refresh:
            handle = self.latest[qq] = secrets.token_urlsafe(18)
            self.entries[handle] = (qq, None)
            if len(self.entries) > 512:
                expired, (old, _) = self.entries.popitem(last=False)
                if self.latest.get(old) == expired:
                    del self.latest[old]
        self.entries.move_to_end(handle)
        return "/api/avatar/" + handle

    async def get(self, handle):
        if handle not in self.entries:
            return None
        qq, cached = self.entries[handle]
        if cached:
            return cached
        async with self.limit:
            for url in (f"https://q1.qlogo.cn/g?b=qq&nk={qq}&s=100",
                        f"https://q.qlogo.cn/headimg_dl?dst_uin={qq}&spec=100&img_type=jpg"):
                try:
                    async with self.session.get(url, allow_redirects=False,
                                                timeout=aiohttp.ClientTimeout(total=3)) as res:
                        if res.status != 200 or res.content_type not in {
                                "image/png", "image/jpeg", "image/gif", "image/webp"}:
                            continue
                        data = bytearray()
                        async for chunk in res.content.iter_chunked(16384):
                            data.extend(chunk)
                            if len(data) > 256 * 1024:
                                break
                        if 0 < len(data) <= 256 * 1024:
                            image = (bytes(data), res.content_type)
                            if handle in self.entries:
                                self.entries[handle] = (qq, image)
                            return image
                except NETWORK_ERRORS:
                    continue
        return None


class QQBridge:
    def __init__(self, session, key_file, emit, base=LOCAL):
        self.session = session
        self.photos = Photos(session)
        self.key_file = key_file
        self.base = base
        self.emit = emit
        self.task = None
        self.reports = set()
        self.listening = False
        self.recent = deque(maxlen=30)
        self.sequence = 0

    def headers(self):
        key = self.key_file.read_text("ascii").strip()
        if len(key) < 32:
            raise ValueError("bridge.key")
        return {"Authorization": f"Bearer {key}"}

    async def status(self):
        try:
            async with self.session.get(self.base + "/status", headers=self.headers(),
                                        allow_redirects=False, timeout=aiohttp.ClientTimeout(total=1)) as res:
                res.raise_for_status()
                data = await res.json()
                return (isinstance(data, dict) and data.get("group") == GROUP
                        and data.get("adapter") is True)
        except NETWORK_ERRORS:
            return False

    async def member(self, qq):
        if not isinstance(qq, str) or not QQ.fullmatch(qq):
            raise ValueError("请输入正确的 QQ 号")
        try:
            async with self.session.post(self.base + "/members", headers=self.headers(),
                                         json=[qq], allow_redirects=False) as res:
                res.raise_for_status()
                result = await res.json()
        except NETWORK_ERRORS:
            raise GroupUnavailable(OFFLINE) from None
        if not isinstance(result, dict):
            raise GroupUnavailable(OFFLINE)
        name = result.get(qq)
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"没有在群 {GROUP} 中找到这个 QQ 号")
        return name.strip()[:64]

    async def roster(self):
        async with self.session.get(self.base + "/roster", headers=self.headers(),
                                    allow_redirects=False) as res:
            res.raise_for_status()
            data = await res.json()
        if not isinstance(data, dict) or data.get("group") != GROUP:
            raise ValueError(OFFLINE)
        names = data.get("members")
        if (not isinstance(names, dict) or not names
                or not all(QQ.fullmatch(q) and isinstance(n, str) and n.strip()
                           for q, n in names.items())):
            raise ValueError(OFFLINE)
        return {q: n.strip()[:64] for q, n in names.items()}

    def active(self, playing):
        if playing and self.task is None:
            self.task = asyncio.create_task(self.listen())
        elif not playing and self.task is not None:
            self.task.cancel()
            self.task = None
            self.listening = False
            self.recent.clear()

    def announce(self, hand):
        task = asyncio.create_task(self._announce(hand))
        self.reports.add(task)
        task.add_done_callback(self.reports.discard)

    async def _announce(self, hand):
        for delay in (0, 2, 5, 10, 20):
            if delay:
                await asyncio.sleep(delay)
            try:
                async with self.session.post(self.base + "/announce", headers=self.headers(),
                                             json={"hand": hand}, allow_redirects=False,
                                             timeout=aiohttp.ClientTimeout(total=12)) as res:
                    if res.status == 200:
                        return
                    if res.status != 503:
                        break
            except NETWORK_ERRORS:
                continue
        logger.warning("QQPoker 第 %d 手战报未送达，请检查 AstrBot / NapCat 连接。", hand)

    async def close(self):
        task = self.task
        self.active(False)
        if task:
            with suppress(asyncio.CancelledError):
                await task
        if self.reports:
            _, pending = await asyncio.wait(self.reports, timeout=3)
            for report in pending:
                report.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    def received(self, event):
        if not isinstance(event, dict) or event.get("group") != GROUP:
            return
        if event.get("listening") is True:
            self.listening = True
            self.emit(dict(type="chatStatus", live=True))
        elif self.listening and isinstance(event.get("text"), str):
            self.sequence += 1
            sent = event.get("time")
            name = event.get("name")
            line = dict(id=self.sequence, photo=self.photos.url(event.get("qq")),
                        name=name[:8] if isinstance(name, str) and name else "群成员",
                        time=sent if type(sent) is int and 0 < sent < 10**11 else int(time.time()),
                        text=event["text"][:16384])
            self.recent.append(line)
            self.emit(dict(type="chat", items=[line]))

    async def listen(self):
        task = asyncio.current_task()
        loop = asyncio.get_running_loop()
        while self.task is task:
            try:
                async with self.session.ws_connect(self.base + "/events", headers=self.headers(),
                                                   heartbeat=12) as ws:
                    deadline = loop.time()
                    while self.task is task:
                        if loop.time() >= deadline:
                            await ws.send_str("live")
                            deadline = loop.time() + 3
                        try:
                            msg = await ws.receive(timeout=max(.01, deadline - loop.time()))
                        except TimeoutError:
                            continue
                        if msg.type != aiohttp.WSMsgType.TEXT or self.task is not task:
                            break
                        self.received(msg.json())
            except NETWORK_ERRORS:
                pass
            finally:
                if self.task is task and self.listening:
                    self.listening = False
                    self.emit(dict(type="chatStatus", live=False))
            await asyncio.sleep(2)
