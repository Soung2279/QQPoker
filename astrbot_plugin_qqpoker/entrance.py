"""Local-only choice of the public origin shared by the table and the QQ plugin."""

import re
from urllib.parse import urlsplit

import aiohttp

from .messages import LINK

ORIGIN_FILE = "public-origin.txt"
COOKIE = "__Host-poker"
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
PATH = re.compile(r"/play/[A-Za-z0-9_-]{32}")


def normalize_origin(value):
    value = value.strip().lower()
    if not re.fullmatch(r"https://[a-z0-9.-]+(?::[1-9][0-9]{0,4})?/?", value):
        raise ValueError("只填写 HTTPS 域名，可带端口，不要填写邀请路径、参数或密钥。")
    url = urlsplit(value)
    host = url.hostname or ""
    parts = host.split(".")
    if (len(host) > 253 or len(parts) < 2 or not all(map(LABEL.fullmatch, parts))
            or not re.fullmatch("[a-z]{2,63}", parts[-1])
            or parts[-1] in ("localhost", "local", "internal", "lan", "home")):
        raise ValueError("请填写有效的公网域名。")
    return "https://" + host + (f":{url.port}" if url.port not in (None, 443) else "")


def fixed_origin(directory):
    try:
        return normalize_origin((directory / ORIGIN_FILE).read_text("utf-8-sig"))
    except FileNotFoundError:
        return None


def allowed_link(directory, link):
    if not isinstance(link, str):
        return False
    try:
        origin = fixed_origin(directory)
    except (OSError, ValueError):
        return False  # Invalid configuration must not enable another provider.
    if origin:
        return link.startswith(origin + "/") and bool(PATH.fullmatch(link[len(origin):]))
    return bool(LINK.fullmatch(link))


async def check_page(session, link):
    """A real invitation returns a fresh, matching cookie, even for HEAD."""
    async with session.head(link, allow_redirects=False,
                            timeout=aiohttp.ClientTimeout(total=15)) as res:
        cookie = res.cookies.get(COOKIE)
        return res.status == 200 and cookie is not None and cookie.value == link.rsplit("/", 1)[1]
