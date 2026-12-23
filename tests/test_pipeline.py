"""专属验收测试集：覆盖抓取/取图/WebP/翻译摘要降级/多日归档/去重冷启动/单源隔离/Bark 与防退化。"""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from PIL import Image

from src.archive import build_web_archive, delete_item_from_archive, prune_old_thumbs, save_day_archive
from src.config import DEFAULT_CATEGORIES, ROOT
from src.enricher import SYSTEM_PROMPT_TEMPLATE, enrich_items
from src.fetcher import (
    _convert_bytes_to_webp,
    extract_cover_from_entry,
    extract_og_metadata,
    fetch_all_sources,
    fetch_html_list_source,
    fetch_rss_source,
)
from src.notify import build_bark_payload, normalize_bark_endpoint, send_bark_notification
from src.state import canonicalize_url, update_health


def _make_png_bytes(width: int = 1200, height: int = 800) -> bytes:
    img = Image.new("RGB", (width, height), (40, 90, 160))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_tc1_webp_resize_and_extract_og_image() -> None:
    """TC-1: 大图自动等比缩放至 <=720px WebP，且能准确解析文章页 og:image。"""
    webp_bytes = _convert_bytes_to_webp(_make_png_bytes(1440, 900), max_width=720)
    with Image.open(io.BytesIO(webp_bytes)) as out:
        assert out.format == "WEBP"
        assert out.size == (720, 450)

    html = """
    <html><head>
      <meta property="og:title" content="Sculptural Glass Vessels" />
      <meta property="og:image" content="/uploads/hero-wide.jpg" />
      <meta property="og:description" content="A series of hand-blown vessels." />
    </head></html>
    """
    meta = extract_og_metadata(html, "https://elephant.art/article-1/")
    assert meta["image"] == "https://elephant.art/uploads/hero-wide.jpg"
    assert meta["title"] == "Sculptural Glass Vessels"

    # RSS 条目内图片提取跳过 1x1 追踪像素
    entry = {
        "summary": '<img src="https://stats.wp.com/1x1.gif" width="1" height="1" />'
        '<img src="https://example.com/art/cover.jpg" width="1000" height="600" />'
    }
    assert extract_cover_from_entry(entry, "https://example.com/") == "https://example.com/art/cover.jpg"


@pytest.mark.asyncio
async def test_tc2_enrich_bilingual_category_and_objective_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    """TC-2: 正常模型返回严格约束 5 分类与客观摘要（剥离导读前缀）；无 Key 时优雅降级。"""
    assert "不要写导读" in SYSTEM_PROMPT_TEMPLATE
    sample = [
        {
            "id": "abc123",
            "url": "https://www.thisiscolossal.com/2026/12/paper-birds/",
            "title_en": "Intricate Paper Birds Perched on Driftwood",
            "raw_summary": "Artist Diana Beltran Herrera cuts hundreds of colored paper feathers to recreate tropical birds.",
            "raw_tags": ["paper", "sculpture"],
            "source_id": "colossal",
            "source_name": "Colossal",
            "default_category": "视觉艺术",
            "media_type": "article",
            "published_at": "2026-12-21T10:00:00+00:00",
            "cover_url": "https://example.com/bird.jpg",
            "thumb_path": "thumbs/abc123.webp",
        }
    ]

    # 1. 无任何 LLM Key 时的降级验证
    for k in ("LLM_API_KEY", "LLM_FALLBACK_API_KEY", "YUYU_API_KEY", "LIAOBOTS_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    fb_out = await enrich_items(sample, categories=DEFAULT_CATEGORIES)
    assert len(fb_out) == 1
    assert fb_out[0]["title_zh"] == sample[0]["title_en"]
    assert fb_out[0]["category"] == "视觉艺术"
    assert "raw_summary" not in fb_out[0]
    assert "raw_tags" not in fb_out[0]

    # 2. 模拟正常模型返回（含越界分类与导读前缀清洗）
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")

    fake_resp = httpx.Response(
        200,
        text=json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                [
                                    {
                                        "id": "abc123",
                                        "title_zh": "栖于浮木上的精致纸雕飞鸟",
                                        "category": "视觉艺术",
                                        "summary_zh": "摘要：艺术家以彩纸剪裁数百片羽毛，还原栖息在浮木上的热带鸟类雕塑。",
                                    }
                                ],
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }
        ),
        request=httpx.Request("POST", "https://api.example.com/v1/chat/completions"),
    )

    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=fake_resp)):
        out = await enrich_items(sample, categories=DEFAULT_CATEGORIES)

    assert out[0]["title_zh"] == "栖于浮木上的精致纸雕飞鸟"
    assert out[0]["title_en"] == "Intricate Paper Birds Perched on Driftwood"
    assert out[0]["category"] in DEFAULT_CATEGORIES
    assert not out[0]["summary_zh"].startswith("摘要：")
    assert "彩纸剪裁" in out[0]["summary_zh"]


def test_tc3_multiday_archive_and_thumb_pruning(tmp_path: Path) -> None:
    """TC-3: 多日归档完整保留历史，汇总 archive.json 并同步/清理 WebP 缩略图。"""
    days_dir = tmp_path / "days"
    thumbs_dir = tmp_path / "thumbs"
    thumbs_dir.mkdir(parents=True)
    (thumbs_dir / "old1.webp").write_bytes(b"old")
    (thumbs_dir / "new1.webp").write_bytes(b"new")

    old_item = {
        "id": "old1",
        "url": "https://example.com/old",
        "title_zh": "旧期雕塑展",
        "title_en": "Old Sculpture",
        "summary_zh": "一座旧期雕塑展回顾。",
        "category": "视觉艺术",
        "source_id": "colossal",
        "source_name": "Colossal",
        "media_type": "article",
        "published_at": "2026-01-10T10:00:00+00:00",
        "thumb_path": "thumbs/old1.webp",
        "cover_url": "https://example.com/old.jpg",
    }
    new_item = {
        "id": "new1",
        "url": "https://example.com/new",
        "title_zh": "今日定格动画短片",
        "title_en": "Today Stop Motion",
        "summary_zh": "一部以黏土制作的短片。",
        "category": "短片与动画",
        "source_id": "shortoftheweek",
        "source_name": "Short of the Week",
        "media_type": "video",
        "published_at": "2026-12-22T02:00:00+00:00",
        "thumb_path": "thumbs/new1.webp",
        "cover_url": "https://example.com/new.jpg",
    }

    save_day_archive("2026-01-10", [old_item], days_dir=days_dir)
    save_day_archive("2026-12-22", [new_item], days_dir=days_dir)
    # 重复写入同一天应幂等去重
    merged = save_day_archive("2026-12-22", [new_item], days_dir=days_dir)
    assert len(merged) == 1

    removed = prune_old_thumbs(
        days_dir=days_dir,
        thumbs_dir=thumbs_dir,
        retention_days=180,
        now_bj=datetime(2026, 12, 22, 8, 0, tzinfo=timezone(timedelta(hours=8))),
    )
    assert removed == 1
    assert not (thumbs_dir / "old1.webp").exists()
    assert (thumbs_dir / "new1.webp").exists()

    sources_cfg = {
        "categories": DEFAULT_CATEGORIES,
        "sources": [{"id": "colossal", "name": "Colossal", "home_url": "https://www.thisiscolossal.com/", "type": "rss"}],
    }
    web_data = tmp_path / "public" / "data" / "archive.json"
    web_thumbs = tmp_path / "public" / "thumbs"
    archive = build_web_archive(
        sources_cfg,
        {},
        days_dir=days_dir,
        thumbs_dir=thumbs_dir,
        web_data_file=web_data,
        web_thumbs_dir=web_thumbs,
    )
    assert archive["dates"] == ["2026-12-22", "2026-01-10"]
    assert archive["total_items"] == 2
    by_id = {it["id"]: it for it in archive["items"]}
    # 被清理的旧缩略图自动置空 thumb_path，让前端无缝回退原 cover_url
    assert by_id["old1"]["thumb_path"] == ""
    assert by_id["new1"]["thumb_path"] == "thumbs/new1.webp"
    assert (web_thumbs / "new1.webp").exists()

    # 手动删除 new1 后：当日文件被清理、对应缩略图删除，且不影响其他日期历史
    removed_item = delete_item_from_archive("new1", date_str="2026-12-22", days_dir=days_dir, thumbs_dir=thumbs_dir)
    assert removed_item is not None and removed_item["id"] == "new1"
    assert not (days_dir / "2026-12-22.json").exists()
    assert not (thumbs_dir / "new1.webp").exists()
    assert (days_dir / "2026-01-10.json").exists()


@pytest.mark.asyncio
async def test_tc5_cold_start_window_dedup_and_error_isolation() -> None:
    """TC-5: 首次冷启动按 3 天截断；二次运行去重为 0；单源 500 不中断其余源。"""
    now = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Test Feed</title>
      <item>
        <title>Fresh Artwork</title>
        <link>https://example.com/fresh/?utm_source=rss</link>
        <pubDate>Mon, 21 Dec 2026 12:00:00 +0000</pubDate>
        <description><![CDATA[<p>Fresh piece</p><img src="https://example.com/fresh.jpg"/>]]></description>
      </item>
      <item>
        <title>Five Day Old Artwork</title>
        <link>https://example.com/five-days-ago/</link>
        <pubDate>Thu, 17 Dec 2026 12:00:00 +0000</pubDate>
        <description>Should not backfill on day 2</description>
      </item>
      <item>
        <title>Ancient Artwork</title>
        <link>https://example.com/ancient/</link>
        <pubDate>Tue, 01 Dec 2026 12:00:00 +0000</pubDate>
        <description>Very old piece</description>
      </item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        if "broken.example" in str(request.url):
            return httpx.Response(500, text="Server Error")
        return httpx.Response(200, content=rss_xml.encode("utf-8"))

    transport = httpx.MockTransport(handler)
    good_src = {
        "id": "good",
        "name": "Good Site",
        "home_url": "https://example.com/",
        "type": "rss",
        "feed_url": "https://good.example/feed/",
        "default_category": "视觉艺术",
        "media_type": "article",
    }
    bad_src = {
        "id": "bad",
        "name": "Broken Site",
        "home_url": "https://broken.example/",
        "type": "rss",
        "feed_url": "https://broken.example/feed/",
        "default_category": "视觉艺术",
        "media_type": "article",
    }

    async with httpx.AsyncClient(transport=transport) as client:
        items1, h1 = await fetch_rss_source(client, good_src, set(), is_cold_start=True, cold_start_days=3, now_utc=now)
        bad_items, h_bad = await fetch_rss_source(client, bad_src, set(), is_cold_start=True, cold_start_days=3, now_utc=now)

        assert len(items1) == 1
        assert items1[0]["title_en"] == "Fresh Artwork"
        assert items1[0]["url"] == "https://example.com/fresh"  # utm_source 被规范化去掉
        assert h1["status"] == "ok"
        assert bad_items == []
        assert h_bad["status"] == "error"

        # 连续第二次运行（携带 seen + cutoff_floor）不应把 4~14 天前的旧文倒灌进来，新增应严格为 0
        seen = {canonicalize_url(it["url"]) for it in items1}
        floor = now - timedelta(days=3)
        items2, h2 = await fetch_rss_source(
            client, good_src, seen, is_cold_start=False, cutoff_floor=floor, now_utc=now
        )
        assert items2 == []
        assert h2["status"] == "empty"

    # 验证 health 累计错误计数
    health = update_health({}, {"bad": h_bad, "good": h1}, "2026-12-22T08:00:00+08:00")
    assert health["bad"]["consecutive_errors"] == 1
    health2 = update_health(health, {"bad": h_bad}, "2026-12-23T08:00:00+08:00")
    assert health2["bad"]["consecutive_errors"] == 2


@pytest.mark.asyncio
async def test_tc6_bark_payload_and_anti_regression() -> None:
    """TC-6: 验证 Bark 推送结构与静默逻辑 + 防退化（无本地弹窗、仅工作日触发）。"""
    items = [
        {"category": "视觉艺术", "title_zh": "A"},
        {"category": "短片与动画", "title_zh": "B"},
        {"category": "短片与动画", "title_zh": "C"},
    ]
    payload = build_bark_payload(
        "2026-12-22",
        items,
        site_url="https://user.github.io/creative-daily/",
        group="Pebble",
    )
    assert payload["title"] == "Pebble · 12/22"
    assert "今日收录 3 条新内容" in payload["body"]
    assert "短片与动画 2" in payload["body"]
    assert payload["url"] == "https://user.github.io/creative-daily/?date=2026-12-22"
    assert payload["group"] == "Pebble"

    # 验证各种常见 Bark 粘贴格式均可自动规范化
    assert normalize_bark_endpoint("MyBareKey123") == "https://api.day.app/MyBareKey123"
    assert normalize_bark_endpoint("api.day.app/MyBareKey123") == "https://api.day.app/MyBareKey123"
    assert (
        normalize_bark_endpoint("https://api.day.app/MyBareKey123/这里改成你自己的推送内容")
        == "https://api.day.app/MyBareKey123"
    )
    assert (
        normalize_bark_endpoint("https://bark.example.com/Key999/")
        == "https://bark.example.com/Key999"
    )

    # 当天无更新时静默跳过
    sent = await send_bark_notification("2026-12-22", [], dry_run=False)
    assert sent is False

    # 防退化：源码中不含 webbrowser.open 或 Flask 本地弹窗
    for py_file in (ROOT / "src").glob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        assert "webbrowser.open" not in text
        assert "from flask" not in text

    # 防退化：GitHub Actions 仅周一至周五早 7 点窗口触发（避开 UTC 00:00 高峰 + 兜底双 cron）
    wf_text = (ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8")
    assert 'cron: "51 22 * * 0-4"' in wf_text
    assert 'cron: "23 23 * * 0-4"' in wf_text
    assert "--skip-if-ran-today" in wf_text
    assert "actions/deploy-pages@v4" in wf_text
    assert "notify-bark:" in wf_text


@pytest.mark.asyncio
async def test_html_list_source_numeric_sort_and_anti_backfill() -> None:
    """新增 html_list 源支持按数字 ID 倒序、首次只收 init_limit 条并把旧链接标记为 seen 防次日倒灌。"""
    list_html = """
    <html><body>
      <a href="/article/34750">旧置顶文</a>
      <a href="/article/34838">最新文章 A</a>
      <a href="/article/34837">最新文章 B</a>
      <a href="/article/34836">较早文章 C</a>
    </body></html>
    """
    detail_html = """
    <html><head>
      <meta property="og:title" content="最新文章标题 | TOPYS创意内容平台" />
      <meta property="og:image" content="https://img-sz.topys.cn/2026-12-22/cover.jpg" />
    </head><body>
      <p>这是一段超过二十个字的中文正文介绍，用来提供客观摘要上下文信息。</p>
    </body></html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if "/article/" in str(request.url):
            return httpx.Response(200, text=detail_html)
        return httpx.Response(200, text=list_html)

    src = {
        "id": "topys",
        "name": "TOPYS",
        "home_url": "https://www.topys.cn/",
        "type": "html_list",
        "list_url": "https://www.topys.cn/",
        "link_pattern": r"/article/(\d+)$",
        "sort_by_numeric_id": True,
        "strip_title_suffix": " | TOPYS创意内容平台",
        "init_limit": 2,
        "default_category": "设计与插画",
        "media_type": "article",
    }

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        seen: set[str] = set()
        items1, h1, extra1 = await fetch_html_list_source(client, src, seen)
        assert h1["status"] == "ok"
        assert [it["url"] for it in items1] == [
            "https://www.topys.cn/article/34838",
            "https://www.topys.cn/article/34837",
        ]
        assert items1[0]["title_en"] == "最新文章标题"
        assert items1[0]["cover_url"] == "https://img-sz.topys.cn/2026-12-22/cover.jpg"
        assert "客观摘要上下文" in items1[0]["raw_summary"]
        assert "https://www.topys.cn/article/34836" in extra1
        assert "https://www.topys.cn/article/34750" in extra1

        # 合并 seen 后次日重跑：绝不倒灌 34836 / 34750
        seen.update(it["url"] for it in items1)
        seen.update(extra1)
        items2, h2, extra2 = await fetch_html_list_source(client, src, seen)
        assert items2 == []
        assert h2["status"] == "empty"
        assert extra2 == set()
