"""Friend session started from the desktop or QQ. Publish after HTTPS + WSS pass."""

import asyncio
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp

from friends import PORT, invitation
from astrbot_plugin_qqpoker.bridge import GROUP
from astrbot_plugin_qqpoker.entrance import (
    COOKIE, ORIGIN_FILE, allowed_link, check_page, fixed_origin, normalize_origin,
)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CLIENT = DATA / "cloudflared.exe"
CLIENT_SHA256 = "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"
LOCAL = "http://127.0.0.1:8765"
READY = DATA / "invite.txt"
PENDING = DATA / "invite.pending"
STOP = DATA / "stop-share.request"
CF = "Cloudflare"
LHR = "localhost.run"
FIXED = "固定 HTTPS 入口"
CF_HOST = re.compile(rb"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com\b")
LHR_HOST = re.compile(r"[a-z0-9-]+\.(?:app\.)?lhr\.life")
ERRORS = (OSError, TimeoutError, aiohttp.ClientError, ValueError)
CHECK_INTERVAL = 20
FULL_INTERVAL = 150
SETTLE = 18


async def local_status(session):
    try:
        async with session.get(LOCAL + "/api/status", timeout=aiohttp.ClientTimeout(total=3)) as r:
            status = await r.json()
            if status.get("game") == "QQPoker" and status.get("group") == GROUP:
                return status
    except ERRORS:
        pass
    return None


async def ensure_table(session):
    status = await local_status(session)
    if not status:
        print("正在启动本机牌桌…")
        with (DATA / "table.log").open("ab") as out:
            child = subprocess.Popen([sys.executable, "-X", "utf8", "server.py"],
                                     cwd=ROOT, stdout=out, stderr=out,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(20):
            await asyncio.sleep(.5)
            status = await local_status(session)
            if status or child.poll() is not None:
                break
    if not status:
        raise RuntimeError("牌桌未能启动，请检查 data/table.log。")
    if not status["astrbot"]:
        raise RuntimeError("AstrBot / NapCat 尚未连接。请先恢复 QQ 连接。")
    async with session.get(f"http://127.0.0.1:{PORT}/", allow_redirects=False) as r:
        if r.status != 404:
            raise RuntimeError("好友入口检查失败，未启动穿透。")


async def probe(session, url):
    """Check the public page, the group connection and a non-player WS handshake."""
    origin = "https://" + urlsplit(url).netloc
    async with session.get(url, allow_redirects=False) as page:
        cookie = page.cookies.get(COOKIE)
        if (page.status != 200 or not cookie or cookie.value != url.rsplit("/", 1)[1]
                or "QQPoker" not in await page.text()):
            return False
    async with session.get(origin + "/api/status", allow_redirects=False) as status:
        if status.status != 200 or await status.json() != {"group":GROUP, "astrbot":True}:
            return False
    async with session.ws_connect(origin + "/ws", origin=origin, compress=15) as ws:
        # No QQ number: this must return a login prompt, never create a guest.
        await ws.send_json({"type":"hello"})
        answer = await ws.receive_json(timeout=12)
        return (isinstance(answer, dict) and answer.get("type") == "loginError"
                and "QQ" in answer.get("message", ""))


async def check(session, link, full):
    try:
        async with asyncio.timeout(40):
            return await (probe(session, link) if full else check_page(session, link))
    except ERRORS + (TypeError,) as exc:
        print("公网检查未成功：", type(exc).__name__, flush=True)
        return False


def command(provider):
    if provider == CF:
        with CLIENT.open("rb") as exe:
            if hashlib.file_digest(exe, "sha256").hexdigest() != CLIENT_SHA256:
                raise RuntimeError("Cloudflare 客户端校验失败。")
        return [str(CLIENT), "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{PORT}"]
    # Anonymous tunnel, only the service's pinned public key; no user SSH credentials.
    ssh = Path(os.environ["SystemRoot"]) / "System32/OpenSSH/ssh.exe"
    return [str(ssh), "-F", "none", "-nT", "-o", "BatchMode=yes",
            "-o", "IdentityAgent=none", "-o", "IdentityFile=none",
            "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "UserKnownHostsFile=localhost.run.known_hosts",
            "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "ConnectTimeout=15",
            "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3", "-R", f"80:127.0.0.1:{PORT}",
            "nokey@localhost.run", "--", "--output", "json"]


def current_origin(provider, log):
    """Apply registrations and withdrawals in order, ignoring old-domain notices."""
    origin = None
    with log.open("rb") as stream:
        for line in stream:
            if provider == CF:
                if hosts := CF_HOST.findall(line):
                    origin = hosts[-1].decode("ascii")
                continue
            if b"run.localhost.tunnel." not in line:
                continue
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                continue  # The final line may still be in progress.
            if not isinstance(event, dict) or not LHR_HOST.fullmatch(str(event.get("subject"))):
                continue
            address = "https://" + event["subject"]
            if event.get("type") == "run.localhost.tunnel.registered":
                origin = address
            elif event.get("type") == "run.localhost.tunnel.removed" and origin == address:
                origin = None
    return origin


async def cancel_check(task):
    if task is not None:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def monitor(session, provider, *, process=None, log=None, fixed=None):
    """Keep watching the tunnel while an HTTPS or WebSocket request is in flight."""
    origin = link = task = None
    published = False
    log_size = -1
    missing = 0
    next_local = next_check = next_full = 0
    retry = 3
    deadline = time.monotonic() + 90
    try:
        while not STOP.exists() and (process is None or process.poll() is None):
            now = time.monotonic()
            candidate = fixed
            if not fixed:
                size = log.stat().st_size
                candidate = current_origin(provider, log) if size != log_size else origin
                log_size = size
            if candidate != origin:
                # Never allow an in-flight check for a retired address to publish.
                PENDING.touch()
                READY.unlink(missing_ok=True)
                await cancel_check(task)
                if origin:
                    print(f"{provider} 已撤销或更换域名，停止分发旧链接。", flush=True)
                origin, link, task = candidate, None, None
                deadline = now + (120 if origin else 15)
                next_check = now + (SETTLE if provider == LHR else 0)
                next_full, retry = 0, 3
                if origin:
                    link = origin + "/play/" + secrets.token_urlsafe(24)
                    if not allowed_link(DATA, link):
                        raise RuntimeError("穿透返回的域名不受支持。")
                    READY.write_text(link, "ascii")
                    print("正在验证公网网页、群连接和 WebSocket…", flush=True)
            if task is not None and task.done():
                ok, task = task.result(), None
                if ok:
                    if STOP.exists() or (process is not None and process.poll() is not None):
                        break
                    if not fixed and log.stat().st_size != log_size:
                        next_check = 0
                        continue
                    READY.touch()
                    if full:
                        next_full = now + FULL_INTERVAL
                    if PENDING.exists():
                        PENDING.unlink()
                        print(f"\n好友邀请链接：\n{link}\n\n本机牌桌：{LOCAL}/\n请保持本窗口运行。", flush=True)
                    published = True
                    next_check, deadline, retry = now + CHECK_INTERVAL, now + 120, 3
                else:
                    if not PENDING.exists():
                        print("公网检查失败，暂停分发链接，正在复测原地址。", flush=True)
                        PENDING.touch()
                    next_check = now + retry
                    retry = min(retry * 2, 30)
            if not fixed and now >= deadline:
                print(f"{provider} 持续无法连通，正在切换。", flush=True)
                break
            if now >= next_local:
                status = await local_status(session)
                missing = 0 if status else missing + 1
                if missing >= 3:
                    return "stop"
                if not status or not status.get("astrbot"):
                    PENDING.touch()
                    # A local QQ outage cannot be fixed by rotating the public domain.
                    deadline = now + 120
                    next_check = now + 5
                next_local = now + 3
            if link and task is None and now >= next_check:
                full = PENDING.exists() or now >= next_full
                if PENDING.exists():
                    # Only the friend gate may read pending codes while testing.
                    READY.touch()
                task = asyncio.create_task(check(session, link, full))
            await asyncio.sleep(.5)
        return "stop" if STOP.exists() else "reconnect" if published else "failed"
    finally:
        for file in (READY, PENDING):
            file.unlink(missing_ok=True)
        await cancel_check(task)


async def serve(session, provider):
    log = DATA / ("tunnel.log" if provider == CF else "tunnel-ssh.log")
    print(f"正在申请 {provider} 临时域名…", flush=True)
    with log.open("wb") as output:
        process = subprocess.Popen(command(provider), cwd=ROOT, stdout=output,
                                   stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    try:
        result = await monitor(session, provider, process=process, log=log)
        if result == "failed" and provider == CF and b"status 429" in log.read_bytes():
            print("Cloudflare 临时域名限流，稍后再试。", flush=True)
            return "limited"
        return result
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)


async def share(session):
    fixed = fixed_origin(DATA)
    await ensure_table(session)
    for file in (STOP, READY, PENDING):
        file.unlink(missing_ok=True)
    print(f"仅穿透好友入口 127.0.0.1:{PORT}。关闭此窗口或按 Ctrl+C 结束联机。")
    try:
        if fixed:
            print("使用已配置的固定 HTTPS 入口。请保持外部穿透客户端在线。", flush=True)
            await monitor(session, FIXED, fixed=fixed)
            return
        available = {CF: 0, LHR: 0}
        delays = {CF: 10, LHR: 10}
        while not STOP.exists():
            provider = min(available, key=available.get)
            if time.monotonic() < available[provider]:
                if not await local_status(session):
                    return
                for _ in range(5):
                    if STOP.exists() or time.monotonic() >= available[provider]:
                        break
                    await asyncio.sleep(1)
                continue
            try:
                result = await serve(session, provider)
                if result == "stop":
                    return
            except (OSError, RuntimeError) as error:
                print(f"{provider} 启动失败：{error}")
                result = "failed"
            delay = 300 if result == "limited" else 5 if result == "reconnect" else delays[provider]
            available[provider] = time.monotonic() + delay
            delays[provider] = 10 if result == "reconnect" else min(delays[provider] * 2, 120)
            print(f"{provider} 暂不可用，{delay} 秒后可重试。", flush=True)
    finally:
        STOP.unlink(missing_ok=True)
        print("好友入口已关闭。")


def configure():
    print("请先在花生壳、Cloudflare 正式隧道等客户端配置 HTTPS → http://127.0.0.1:8768")
    print("要求支持 WebSocket 并保留公网 Host，不要填写密钥或带 /play/ 的链接。")
    value = input("填写外网 HTTPS 地址；输入 auto 恢复临时线路；直接回车取消：").strip()
    path = DATA / ORIGIN_FILE
    if not value:
        return
    if value == "auto":
        path.unlink(missing_ok=True)
        print("已恢复临时线路。")
    else:
        try:
            origin = normalize_origin(value)
        except ValueError as error:
            raise RuntimeError(f"未更改配置：{error}") from None
        temp = path.with_suffix(".tmp")
        temp.write_text(origin + "\n", "ascii")
        temp.replace(path)
        print("已保存固定域名。请保持穿透客户端运行，启动好友联机或在群内叫桌。")


async def main():
    DATA.mkdir(exist_ok=True)
    if "--stop" in sys.argv:
        STOP.touch()
        return
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as session:
        if "--check" in sys.argv:
            url = invitation(DATA)
            if not url or not await check(session, url, True) or invitation(DATA) != url:
                raise RuntimeError("当前没有通过公网验证的好友链接。")
            print("公网网页、群连接和 WebSocket 验证通过。")
            return
        import msvcrt
        with (DATA / "share.lock").open("a+b") as lock:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                if "--configure" in sys.argv:
                    raise RuntimeError("请先停止好友联机，再切换入口。") from None
                # If the server just stopped, the existing tunnel can still be
                # alive during its health-check grace period. Wake the table,
                # then take over only if that tunnel has actually exited.
                if not await local_status(session):
                    await ensure_table(session)
                lock.seek(0)
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    print("好友联机正在运行。", invitation(DATA) or "请等待启动窗口完成验证。")
                    return
            if "--configure" in sys.argv:
                configure()
            else:
                await share(session)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except RuntimeError as error:
        sys.exit(str(error))
    except ERRORS as error:
        sys.exit("连接失败：" + type(error).__name__)
