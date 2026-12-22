"""去重状态与源健康记录管理。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from src.config import HEALTH_FILE, META_FILE, SEEN_FILE, STATE_DIR

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref",
}


def canonicalize_url(url: str) -> str:
    """规范化链接，去掉追踪参数、锚点与多余尾斜杠，提升去重稳定性。"""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/") or "/"
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(sorted(query_pairs))
    return urlunparse((scheme, netloc, path, "", query, ""))


def load_seen(path: Path = SEEN_FILE) -> set[str]:
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return {canonicalize_url(str(u)) for u in data if u}
    except Exception:
        return set()
    return set()


def save_seen(seen: set[str], path: Path = SEEN_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = sorted({canonicalize_url(u) for u in seen if u})
    path.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_meta(path: Path = META_FILE) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        return {}
    return {}


def save_meta(meta: dict[str, Any], path: Path = META_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_health(path: Path = HEALTH_FILE) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        return {}
    return {}


def update_health(
    existing: dict[str, Any],
    run_results: dict[str, dict[str, Any]],
    checked_at: str,
) -> dict[str, Any]:
    """合并本轮各源抓取结果，累计连续异常次数，方便画廊页脚一眼排查。"""
    merged: dict[str, Any] = dict(existing)
    for source_id, info in run_results.items():
        prev = existing.get(source_id, {})
        status = info.get("status", "ok")
        if status == "error":
            consecutive_errors = int(prev.get("consecutive_errors", 0)) + 1
            last_ok_at = prev.get("last_ok_at")
        elif status == "manual":
            consecutive_errors = 0
            last_ok_at = prev.get("last_ok_at")
        else:
            consecutive_errors = 0
            last_ok_at = checked_at

        merged[source_id] = {
            "name": info.get("name", prev.get("name", source_id)),
            "status": status,
            "new_count": int(info.get("new_count", 0)),
            "checked_at": checked_at,
            "last_ok_at": last_ok_at,
            "consecutive_errors": consecutive_errors,
            "error": info.get("error") or "",
        }
    return merged


def save_health(health: dict[str, Any], path: Path = HEALTH_FILE) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(health, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
