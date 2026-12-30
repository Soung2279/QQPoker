"""Install only this plugin and its shared, local bridge key."""

import argparse
import secrets
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLUGIN = "astrbot_plugin_qqpoker"


def install(data):
    if not (data / "plugins").is_dir():
        raise SystemExit("未找到 AstrBot 数据目录，请用 --data 指定含 plugins 的目录。")
    directory = data / "plugins" / PLUGIN
    private = data / "plugin_data" / PLUGIN
    local = ROOT / "data" / "bridge.key"
    remote = private / "bridge.key"
    keys = {file.read_text("ascii").strip() for file in (local, remote) if file.exists()}
    if len(keys) > 1 or (keys and len(next(iter(keys))) < 32):
        raise SystemExit("两端密钥不匹配或格式有误，未改动配置。")
    key = keys.pop() if keys else secrets.token_urlsafe(48)
    for file in (local, remote):
        file.parent.mkdir(parents=True, exist_ok=True)
        if not file.exists():
            file.write_text(key, "ascii")
    directory.mkdir(exist_ok=True)
    (private / "project.txt").write_text(str(ROOT), "utf-8")
    for name in ("metadata.yaml", "bridge.py", "messages.py", "entrance.py",
                 "records.py", "commands.py", "main.py"):
        shutil.copy2(ROOT / PLUGIN / name, directory / name)
    print(f"已安装到 {directory}。首次请重启 AstrBot，更新时请重载 QQPoker 插件。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path.home() / ".astrbot" / "data")
    install(parser.parse_args().data)
