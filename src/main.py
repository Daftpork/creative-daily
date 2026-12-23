"""每日创意审美画报主入口。

用法：
    python -m src.main                # 完整流水线（抓取 → WebP 缓存 → 翻译摘要 → 归档导出 → Bark 推送）
    python -m src.main --no-notify    # 跑完归档导出但不发 Bark
    python -m src.main --dry-run      # 试跑：不发 Bark，且可选不写 seen 状态
    python -m src.main --build-only   # 仅根据已有 data/days/*.json 重建前端数据与缩略图
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

from src.archive import (
    build_web_archive,
    delete_item_from_archive,
    prune_old_thumbs,
    save_day_archive,
)
from src.config import DAYS_DIR, beijing_now, beijing_today, load_sources_config
from src.enricher import enrich_items
from src.fetcher import fetch_all_sources
from src.notify import send_bark_notification
from src.state import (
    load_health,
    load_meta,
    load_seen,
    save_health,
    save_meta,
    save_seen,
    update_health,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("creative_daily")


def _write_github_outputs(date_str: str, new_count: int, *, skipped: bool = False) -> None:
    gh_out = os.getenv("GITHUB_OUTPUT", "").strip()
    if not gh_out:
        return
    try:
        with Path(gh_out).open("a", encoding="utf-8") as fh:
            fh.write(f"date={date_str}\n")
            fh.write(f"new_count={new_count}\n")
            fh.write(f"skipped={'true' if skipped else 'false'}\n")
    except Exception as exc:
        logger.warning("写入 GITHUB_OUTPUT 失败: %s", exc)


async def run_pipeline(args: argparse.Namespace) -> dict:
    load_dotenv()
    sources_cfg = load_sources_config()
    categories = sources_cfg["categories"]
    sources = sources_cfg["sources"]
    today = args.date or beijing_today()
    checked_at = beijing_now().isoformat()

    if args.delete_id:
        removed = delete_item_from_archive(args.delete_id, date_str=args.date)
        if removed:
            # 确保已删条目的链接留在 seen.json 里，避免下次定时抓取又把它抓回来
            seen = load_seen()
            if removed.get("url"):
                seen.add(removed["url"])
                if not args.no_save_state:
                    save_seen(seen)
            logger.info("已永久删除条目：%s (%s)", removed.get("title_zh") or removed.get("title_en"), args.delete_id)
        else:
            logger.info("未在归档中找到条目 ID: %s（可能已被删除）", args.delete_id)
        health = load_health()
        archive = build_web_archive(sources_cfg, health)
        return {"deleted": bool(removed), "total_items": archive["total_items"], "notified": False}

    if args.notify_only:
        day_file = DAYS_DIR / f"{today}.json"
        if not day_file.exists():
            logger.info("未找到 %s 归档文件，跳过 Bark 推送", today)
            return {"date": today, "new_count": 0, "total_items": 0, "notified": False}
        data = json.loads(day_file.read_text(encoding="utf-8"))
        items = data.get("items", [])
        notified = await send_bark_notification(today, items, dry_run=args.dry_run)
        return {"date": today, "new_count": len(items), "total_items": len(items), "notified": notified}

    if args.build_only:
        health = load_health()
        archive = build_web_archive(sources_cfg, health)
        logger.info(
            "仅构建前端索引完成：共 %d 天，%d 条历史内容",
            len(archive["dates"]),
            archive["total_items"],
        )
        _write_github_outputs(today, 0)
        return {"date": today, "new_count": 0, "total_items": archive["total_items"], "notified": False}

    seen = load_seen()
    meta = load_meta()

    if args.skip_if_ran_today and meta.get("last_scheduled_date") == today:
        logger.info("今日 (%s) 定时任务已完成，本次兜底调度直接跳过", today)
        _write_github_outputs(today, 0, skipped=True)
        return {"date": today, "new_count": 0, "skipped": True, "notified": False}

    cold_start = len(seen) == 0 and not meta.get("cutoff_floor")
    now_utc = datetime.now(timezone.utc)
    if meta.get("cutoff_floor"):
        try:
            cutoff_floor = datetime.fromisoformat(meta["cutoff_floor"])
        except Exception:
            cutoff_floor = now_utc - timedelta(days=args.days)
    else:
        cutoff_floor = now_utc - timedelta(days=args.days)

    logger.info(
        "开始采集 (%s) | 已见链接 %d 条 | 冷启动=%s",
        today,
        len(seen),
        cold_start,
    )

    raw_items, run_health = await fetch_all_sources(
        sources,
        seen,
        is_cold_start=cold_start,
        cold_start_days=args.days,
        max_per_source=args.max_per_source,
        download_thumbs=not args.no_thumbs,
        cutoff_floor=cutoff_floor,
        now_utc=now_utc,
    )
    logger.info("抓取完成：本轮新内容 %d 条", len(raw_items))

    enriched: list[dict] = []
    if raw_items:
        enriched = await enrich_items(
            raw_items,
            categories=categories,
            skip_llm=args.no_llm,
        )
        save_day_archive(today, enriched)
        for it in enriched:
            seen.add(it["url"])
    # 即使本轮没有新内容也保存（列表页旧链接、已处理邮件等标记都在 seen 里）
    if not args.no_save_state:
        save_seen(seen)

    if not args.no_save_state:
        meta_changed = False
        if not meta.get("cutoff_floor"):
            meta["cutoff_floor"] = cutoff_floor.isoformat()
            meta["initialized_at"] = now_utc.isoformat()
            meta_changed = True
        if args.mark_scheduled:
            meta["last_scheduled_date"] = today
            meta_changed = True
        if meta_changed:
            save_meta(meta)

    prev_health = load_health()
    merged_health = update_health(prev_health, run_health, checked_at)
    if not args.no_save_state:
        save_health(merged_health)

    pruned = prune_old_thumbs(retention_days=args.thumb_retention_days)
    if pruned:
        logger.info("清理过期 WebP 缩略图 %d 张", pruned)

    archive = build_web_archive(sources_cfg, merged_health)
    logger.info(
        "已导出全量前端归档：共 %d 天，累计 %d 条",
        len(archive["dates"]),
        archive["total_items"],
    )

    _write_github_outputs(today, len(enriched))

    notified = False
    if not args.no_notify:
        notified = await send_bark_notification(today, enriched, dry_run=args.dry_run)

    return {
        "date": today,
        "new_count": len(enriched),
        "total_items": archive["total_items"],
        "notified": notified,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="每日创意审美画报采集与构建工具")
    parser.add_argument("--date", default="", help="指定归档日期 YYYY-MM-DD（默认北京时间今天）")
    parser.add_argument("--days", type=int, default=3, help="首次冷启动回溯天数（默认 3）")
    parser.add_argument("--max-per-source", type=int, default=8, help="单源单次最多采集条数（默认 8）")
    parser.add_argument("--thumb-retention-days", type=int, default=180, help="WebP 本地缩略图保留天数")
    parser.add_argument("--dry-run", action="store_true", help="试跑模式（不发真实 Bark）")
    parser.add_argument("--no-notify", action="store_true", help="跳过 Bark 推送")
    parser.add_argument("--notify-only", action="store_true", help="仅针对指定日期归档发送 Bark 推送")
    parser.add_argument("--no-llm", action="store_true", help="跳过大模型翻译与摘要（使用降级模式）")
    parser.add_argument("--no-thumbs", action="store_true", help="跳过 WebP 封面下载缓存")
    parser.add_argument("--no-save-state", action="store_true", help="不写入 state/seen.json 与 health.json")
    parser.add_argument("--skip-if-ran-today", action="store_true", help="若今天已执行过定时采集则直接跳过（用于双定时兜底）")
    parser.add_argument("--mark-scheduled", action="store_true", help="记录今日已完成定时采集")
    parser.add_argument("--build-only", action="store_true", help="仅重建 web/public/data/archive.json 与缩略图")
    parser.add_argument("--delete-id", default="", help="永久删除指定条目 ID 及其缩略图，并重建归档索引")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    asyncio.run(run_pipeline(args))


if __name__ == "__main__":
    main()
