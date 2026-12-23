"""Build a source-only archive from an explicit allowlist."""
from pathlib import Path
from datetime import datetime
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
FILES = (
    "AGENTS.md", "start.bat",
    "tomo.svg", "tomoai.svg", "LICENSE.txt", "about.js", "wechat-public-account.png", "video-channel.png",
    ".gitignore", "README.md", "config.example.json", "index.html", "news.html",
    "core.py", "server.py", "chapters.py", "news.py", "integrations.py", "model_routes.py", "model-settings.js",
    "channel_publish.py", "studio_cli.py", "mcp_server.py", "xvideo_desktop.ps1", "share.py",
)

if __name__ == "__main__":
    dest = ROOT / "dist" / datetime.now().strftime("TOMOAI-source-%Y%m%d-%H%M%S.zip")
    dest.parent.mkdir(exist_ok=True)
    with ZipFile(dest, "x", ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, "TOMOAI/" + name)
    print(dest)
