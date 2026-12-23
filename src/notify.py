"""Bark iPhone 推送模块：每天早 8 点送达，点击锁屏通知直达今日画廊。"""

from __future__ import annotations

import logging
import os
from collections import Counter
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("creative_daily.notify")


def normalize_bark_endpoint(raw: str, default_server: str = "https://api.day.app") -> str | None:
    """兼容各种常见的 Bark 粘贴格式：完整 URL、带示例后缀的 URL、缺 https:// 的地址或纯 Key。"""
    val = (raw or "").strip().strip("/")
    if not val:
        return None
    server = (default_server or "https://api.day.app").strip().rstrip("/")
    if not server.startswith(("http://", "https://")):
        server = f"https://{server}"

    if val.startswith(("http://", "https://")):
        candidate = val
    elif "/" in val and "." in val.split("/", 1)[0]:
        candidate = f"https://{val}"
    else:
        return f"{server}/{val}"

    parsed = urlparse(candidate)
    path_parts = [p for p in parsed.path.split("/") if p]
    if not path_parts:
        return None
    # Bark POST JSON 端点为 <scheme>://<host>/<device_key>（去掉用户误粘贴的示例路径）
    return f"{parsed.scheme}://{parsed.netloc}/{path_parts[0]}"


def resolve_bark_endpoint() -> str | None:
    """支持直接配 BARK_URL（完整地址或纯 Key），或配 BARK_KEY + 可选 BARK_SERVER。"""
    server = (os.getenv("BARK_SERVER") or "https://api.day.app").strip().rstrip("/")
    full_url = os.getenv("BARK_URL", "").strip()
    if full_url:
        return normalize_bark_endpoint(full_url, default_server=server)
    key = os.getenv("BARK_KEY", "").strip()
    if not key:
        return None
    return normalize_bark_endpoint(key, default_server=server)


def build_bark_payload(
    date_str: str,
    items: list[dict[str, Any]],
    *,
    site_url: str = "",
    group: str = "Pebble",
    sound: str = "",
    icon: str = "",
) -> dict[str, Any]:
    """构建 Bark JSON 推送载荷。"""
    short_date = date_str[5:].replace("-", "/") if len(date_str) == 10 else date_str
    cat_counts = Counter(it.get("category", "未分类") for it in items)
    cat_summary = " · ".join(f"{cat} {cnt}" for cat, cnt in cat_counts.most_common(4))

    payload: dict[str, Any] = {
        "title": f"Pebble · {short_date}",
        "body": f"今日收录 {len(items)} 条新内容\n{cat_summary}" if cat_summary else f"今日收录 {len(items)} 条新内容",
        "group": group or "Pebble",
        "isArchive": "1",
    }

    clean_site = site_url.strip().rstrip("/")
    if clean_site:
        payload["url"] = f"{clean_site}/?date={date_str}"
        if not icon.strip():
            payload["icon"] = f"{clean_site}/favicon.png"
    if sound.strip():
        payload["sound"] = sound.strip()
    if icon.strip():
        payload["icon"] = icon.strip()
    return payload


async def send_bark_notification(
    date_str: str,
    items: list[dict[str, Any]],
    *,
    dry_run: bool = False,
) -> bool:
    """发送 Bark 推送；无新条目时静默不打扰。"""
    if not items:
        logger.info("今日无新增内容，跳过 Bark 推送")
        return False

    site_url = os.getenv("SITE_URL", "").strip()
    group = os.getenv("BARK_GROUP", "Pebble").strip() or "Pebble"
    sound = os.getenv("BARK_SOUND", "").strip()
    icon = os.getenv("BARK_ICON", "").strip()
    payload = build_bark_payload(
        date_str,
        items,
        site_url=site_url,
        group=group,
        sound=sound,
        icon=icon,
    )

    if dry_run:
        logger.info("[DRY-RUN] Bark 推送预览: %s", payload)
        return True

    endpoint = resolve_bark_endpoint()
    if not endpoint:
        logger.warning("未配置 BARK_URL 或 BARK_KEY，跳过 Bark 推送")
        return False

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(endpoint, json=payload)
            resp.raise_for_status()
        logger.info("Bark 推送已发送（%d 条更新）", len(items))
        return True
    except Exception as exc:
        logger.error("Bark 推送失败: %s", exc)
        return False
