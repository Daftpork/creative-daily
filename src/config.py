"""全局路径、时区与分类常量。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SOURCES_FILE = ROOT / "sources.json"
DATA_DIR = ROOT / "data"
DAYS_DIR = DATA_DIR / "days"
THUMBS_DIR = DATA_DIR / "thumbs"
STATE_DIR = ROOT / "state"
SEEN_FILE = STATE_DIR / "seen.json"
META_FILE = STATE_DIR / "meta.json"
HEALTH_FILE = STATE_DIR / "health.json"
WEB_PUBLIC_DIR = ROOT / "web" / "public"
WEB_DATA_FILE = WEB_PUBLIC_DIR / "data" / "archive.json"
WEB_THUMBS_DIR = WEB_PUBLIC_DIR / "thumbs"

BEIJING_TZ = timezone(timedelta(hours=8))

DEFAULT_CATEGORIES: list[str] = [
    "视觉艺术",
    "设计与插画",
    "摄影与时尚",
    "短片与动画",
    "影像与文化",
]


def beijing_now() -> datetime:
    return datetime.now(BEIJING_TZ)


def beijing_today() -> str:
    return beijing_now().strftime("%Y-%m-%d")


def load_sources_config(path: Path = SOURCES_FILE) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if "categories" not in data or not data["categories"]:
        data["categories"] = list(DEFAULT_CATEGORIES)
    return data
