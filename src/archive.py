"""按天归档存储、WebP 过期清理与前端全量历史索引生成。"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from src.config import (
    BEIJING_TZ,
    DAYS_DIR,
    THUMBS_DIR,
    WEB_DATA_FILE,
    WEB_THUMBS_DIR,
    beijing_now,
)


def save_day_archive(
    date_str: str,
    new_items: list[dict[str, Any]],
    *,
    days_dir: Path = DAYS_DIR,
) -> list[dict[str, Any]]:
    """将当日新条目安全合并写入 data/days/YYYY-MM-DD.json（幂等不重复）。"""
    days_dir.mkdir(parents=True, exist_ok=True)
    day_file = days_dir / f"{date_str}.json"

    existing_items: list[dict[str, Any]] = []
    if day_file.exists():
        try:
            existing_data = json.loads(day_file.read_text(encoding="utf-8"))
            existing_items = existing_data.get("items", []) if isinstance(existing_data, dict) else []
        except Exception:
            existing_items = []

    seen_urls = {it.get("url") for it in existing_items if it.get("url")}
    merged = list(existing_items)
    for it in new_items:
        url = it.get("url")
        if url and url not in seen_urls:
            seen_urls.add(url)
            entry = dict(it)
            entry["collected_date"] = date_str
            merged.append(entry)

    merged.sort(key=lambda x: x.get("published_at", ""), reverse=True)
    if merged:
        payload = {
            "date": date_str,
            "count": len(merged),
            "items": merged,
        }
        day_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return merged


def delete_item_from_archive(
    item_id: str,
    *,
    date_str: str = "",
    days_dir: Path = DAYS_DIR,
    thumbs_dir: Path = THUMBS_DIR,
) -> dict[str, Any] | None:
    """从归档中永久删除指定 item_id 及其本地 WebP 缩略图（不移除 seen.json，避免次日重新抓取）。"""
    target_id = (item_id or "").strip()
    if not target_id or not days_dir.exists():
        return None

    candidate_files = (
        [days_dir / f"{date_str}.json"]
        if date_str
        else sorted(days_dir.glob("????-??-??.json"), reverse=True)
    )

    removed_item: dict[str, Any] | None = None
    for day_file in candidate_files:
        if not day_file.exists():
            continue
        try:
            data = json.loads(day_file.read_text(encoding="utf-8"))
            items = data.get("items", []) if isinstance(data, dict) else []
        except Exception:
            continue

        remaining: list[dict[str, Any]] = []
        found_here = False
        for it in items:
            if it.get("id") == target_id and not found_here:
                removed_item = it
                found_here = True
            else:
                remaining.append(it)

        if found_here:
            if remaining:
                data["items"] = remaining
                data["count"] = len(remaining)
                day_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            else:
                day_file.unlink(missing_ok=True)

            thumb = thumbs_dir / f"{target_id}.webp"
            thumb.unlink(missing_ok=True)
            break

    return removed_item


def prune_old_thumbs(
    *,
    days_dir: Path = DAYS_DIR,
    thumbs_dir: Path = THUMBS_DIR,
    retention_days: int = 180,
    now_bj: datetime | None = None,
) -> int:
    """清理超过保留天数的旧 WebP 缓存，保持仓库轻量（前端会自动回退原 cover_url）。"""
    if not thumbs_dir.exists() or not days_dir.exists():
        return 0
    now = now_bj or beijing_now()
    cutoff_str = (now - timedelta(days=retention_days)).strftime("%Y-%m-%d")

    keep_files: set[str] = set()
    for day_file in days_dir.glob("*.json"):
        if day_file.stem >= cutoff_str:
            try:
                data = json.loads(day_file.read_text(encoding="utf-8"))
                for it in data.get("items", []):
                    tp = it.get("thumb_path") or ""
                    if tp.startswith("thumbs/"):
                        keep_files.add(Path(tp).name)
            except Exception:
                continue

    removed = 0
    for thumb in thumbs_dir.glob("*.webp"):
        if thumb.name not in keep_files:
            thumb.unlink(missing_ok=True)
            removed += 1
    return removed


def build_web_archive(
    sources_config: dict[str, Any],
    health: dict[str, Any],
    *,
    days_dir: Path = DAYS_DIR,
    thumbs_dir: Path = THUMBS_DIR,
    web_data_file: Path = WEB_DATA_FILE,
    web_thumbs_dir: Path = WEB_THUMBS_DIR,
) -> dict[str, Any]:
    """汇总全部历史归档为 web/public/data/archive.json，并同步 WebP 缩略图。"""
    days_dir.mkdir(parents=True, exist_ok=True)
    existing_thumbs = {p.name for p in thumbs_dir.glob("*.webp")} if thumbs_dir.exists() else set()

    all_items: list[dict[str, Any]] = []
    dates: list[str] = []
    day_counts: dict[str, int] = {}

    for day_file in sorted(days_dir.glob("????-??-??.json"), reverse=True):
        date_str = day_file.stem
        try:
            data = json.loads(day_file.read_text(encoding="utf-8"))
            items = data.get("items", [])
        except Exception:
            continue
        if not items:
            continue
        dates.append(date_str)
        day_counts[date_str] = len(items)
        for it in items:
            row = dict(it)
            row["collected_date"] = row.get("collected_date") or date_str
            # 确认本地缩略图文件仍存在，若已被清理则清空 thumb_path 让前端回退 cover_url
            tp = row.get("thumb_path") or ""
            if tp and Path(tp).name not in existing_thumbs:
                row["thumb_path"] = ""
            all_items.append(row)

    sources_meta = [
        {
            "id": s["id"],
            "name": s["name"],
            "home_url": s["home_url"],
            "type": s.get("type", "rss"),
            "media_type": s.get("media_type", "article"),
            "note": s.get("note", ""),
        }
        for s in sources_config.get("sources", [])
    ]

    archive_payload = {
        "generated_at": datetime.now(BEIJING_TZ).isoformat(),
        "total_items": len(all_items),
        "dates": dates,
        "day_counts": day_counts,
        "categories": sources_config.get("categories", []),
        "sources": sources_meta,
        "health": health,
        "items": all_items,
    }

    web_data_file.parent.mkdir(parents=True, exist_ok=True)
    web_data_file.write_text(
        json.dumps(archive_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    # 同步 WebP 缩略图到 web/public/thumbs/
    if web_thumbs_dir.exists():
        shutil.rmtree(web_thumbs_dir)
    web_thumbs_dir.mkdir(parents=True, exist_ok=True)
    if thumbs_dir.exists():
        for thumb in thumbs_dir.glob("*.webp"):
            shutil.copy2(thumb, web_thumbs_dir / thumb.name)

    return archive_payload
