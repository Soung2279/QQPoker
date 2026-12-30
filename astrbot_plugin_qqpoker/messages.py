"""Reduce OneBot segments to display text before crossing the local bridge."""

import re

QQ = re.compile(r"[1-9][0-9]{4,11}")
LINK = re.compile(r"https://[a-z0-9-]+\.(?:trycloudflare\.com|(?:app\.)?lhr\.life)/play/[A-Za-z0-9_-]{32}")
CQ = re.compile(r"\[CQ:([a-zA-Z0-9_.-]+)(?:,[^\]]*)?\]")
LABELS = {
    "image": "图片", "mface": "图片", "video": "视频", "short_video": "视频",
    "record": "语音", "voice": "语音", "audio": "语音", "face": "表情",
    "bface": "表情", "sface": "表情", "file": "文件", "reply": "回复",
    "forward": "合并转发", "node": "转发", "at": "提及", "share": "分享",
    "json": "小程序", "miniapp": "小程序", "xml": "卡片", "lightapp": "小程序",
    "music": "音乐", "contact": "名片", "location": "位置", "redbag": "红包",
    "poke": "戳一戳", "dice": "骰子", "rps": "猜拳", "markdown": "富文本",
}


def placeholder(kind):
    return "[" + LABELS.get(str(kind).lower(), "消息") + "]"


def plain_text(message):
    if isinstance(message, str):
        # Older CQ string format. Decode escaped text only after removing CQ data.
        text = CQ.sub(lambda m: placeholder(m[1]), message)
        text = text.replace("&#91;", "[").replace("&#93;", "]").replace("&amp;", "&")
    elif isinstance(message, list):
        parts = []
        for part in message:
            kind = part.get("type") if isinstance(part, dict) else None
            if kind == "text" and isinstance(part.get("data"), dict):
                value = part["data"].get("text")
                if isinstance(value, str):
                    parts.append(value)
                    continue
            parts.append(placeholder(kind))
        text = "".join(parts)
    else:
        text = ""
    return text[:16384] or "[消息]"
