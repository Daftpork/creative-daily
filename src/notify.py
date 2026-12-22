"""Bark iPhone 推送模块：每天早 8 点送达，点击锁屏通知直达今日画廊。"""

from __future__ import annotations

import logging
import os
from collections import Counter
from typing import Any

import httpx

logger = logging.getLogger("creative_daily.notify")


def resolve_bark_endpoint() -> str | None:
    """支持直接配完整 BARK_URL，或配 BARK_KEY + 可选 BARK_SERVER。"""
    full_url = os.getenv("BARK_URL", "").strip().rstrip("/")
    if full_url:
        return full_url
    key = os.getenv("BARK_KEY", "").strip().strip("/")
    if not key:
        return None
    server = (os.getenv("BARK_SERVER") or "https://api.day.app").strip().rstrip("/")
    return f"{server}/{key}"


def build_bark_payload(
    date_str: str,
    items: list[dict[str, Any]],
    *,
    site_url: str = "",
    group: str = "创意画报",
    sound: str = "",
    icon: str = "",
) -> dict[str, Any]:
    """构建 Bark JSON 推送载荷。"""
    short_date = date_str[5:].replace("-", "/") if len(date_str) == 10 else date_str
    cat_counts = Counter(it.get("category", "未分类") for it in items)
    cat_summary = " · ".join(f"{cat} {cnt}" for cat, cnt in cat_counts.most_common(4))

    payload: dict[str, Any] = {
        "title": f"每日创意画报 · {short_date}",
        "body": f"今日收录 {len(items)} 条新内容\n{cat_summary}" if cat_summary else f"今日收录 {len(items)} 条新内容",
        "group": group or "创意画报",
        "isArchive": "1",
    }

    clean_site = site_url.strip().rstrip("/")
    if clean_site:
        payload["url"] = f"{clean_site}/?date={date_str}"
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
    group = os.getenv("BARK_GROUP", "创意画报").strip() or "创意画报"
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
