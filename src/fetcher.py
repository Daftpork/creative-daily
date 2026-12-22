"""多源抓取器：支持 RSS / Atom / 单页 OG 解析 + og:image 回补 + WebP 本地化缓存。"""

from __future__ import annotations

import asyncio
import calendar
import hashlib
import html
import io
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import feedparser
import httpx
from bs4 import BeautifulSoup
from PIL import Image

from src.config import THUMBS_DIR
from src.state import canonicalize_url

logger = logging.getLogger("creative_daily.fetcher")

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_SKIP_IMG_PATTERNS = (
    "pixel",
    "1x1",
    "feedburner.com/~",
    "feeds.feedburner.com",
    "gravatar.com",
    "doubleclick.net",
    "facebook.com/tr",
    "stats.wp.com",
    ".svg",
)


def make_item_id(url: str) -> str:
    return hashlib.sha1(canonicalize_url(url).encode("utf-8")).hexdigest()[:12]


def clean_text(raw: str, max_len: int = 0) -> str:
    if not raw:
        return ""
    if "<" in raw and ">" in raw:
        soup = BeautifulSoup(raw, "html.parser")
        text = soup.get_text(" ", strip=True)
    else:
        text = raw
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if max_len > 0 and len(text) > max_len:
        return text[:max_len].rstrip() + "…"
    return text


def _is_valid_image_url(url: str) -> bool:
    if not url:
        return False
    low = url.strip().lower()
    if not (low.startswith("http://") or low.startswith("https://")):
        return False
    return not any(p in low for p in _SKIP_IMG_PATTERNS)


def _extract_img_from_html(html_str: str, base_url: str = "") -> str | None:
    if not html_str:
        return None
    soup = BeautifulSoup(html_str, "html.parser")
    for img in soup.find_all("img"):
        # 跳过明显的 1x1 追踪像素
        w = str(img.get("width", "")).strip()
        h = str(img.get("height", "")).strip()
        if w in {"1", "0"} or h in {"1", "0"}:
            continue
        candidates = [
            img.get("data-src"),
            img.get("data-lazy-src"),
            img.get("data-original"),
            img.get("src"),
        ]
        srcset = img.get("srcset")
        if isinstance(srcset, str) and srcset.strip():
            # 取 srcset 里最后一项（通常分辨率最高）
            parts = [p.strip().split(" ")[0] for p in srcset.split(",") if p.strip()]
            if parts:
                candidates.insert(0, parts[-1])
        for cand in candidates:
            if not isinstance(cand, str) or not cand.strip():
                continue
            resolved = urljoin(base_url, cand.strip()) if base_url else cand.strip()
            if _is_valid_image_url(resolved):
                return resolved
    return None


def extract_cover_from_entry(entry: dict[str, Any], base_url: str = "") -> str | None:
    """按清晰度优先级从 RSS/Atom 条目中提取封面大图 URL。"""
    # 1. media:content（取最宽的一张）
    media_content = entry.get("media_content") or []
    best_url = None
    best_width = -1
    for media in media_content:
        url = media.get("url")
        if not _is_valid_image_url(url):
            continue
        medium = str(media.get("medium") or "").lower()
        mtype = str(media.get("type") or "").lower()
        if medium and medium != "image" and not mtype.startswith("image/"):
            continue
        try:
            width = int(media.get("width") or 0)
        except ValueError:
            width = 0
        if width >= best_width:
            best_width = width
            best_url = url
    if best_url:
        return best_url

    # 2. media:thumbnail
    media_thumbs = entry.get("media_thumbnail") or []
    for thumb in sorted(
        media_thumbs,
        key=lambda t: int(t.get("width") or 0) if str(t.get("width") or "").isdigit() else 0,
        reverse=True,
    ):
        url = thumb.get("url")
        if _is_valid_image_url(url):
            return url

    # 3. enclosures
    for enc in entry.get("enclosures") or []:
        etype = str(enc.get("type") or "").lower()
        href = enc.get("href") or enc.get("url")
        if (etype.startswith("image/") or not etype) and _is_valid_image_url(href):
            return href

    # 4. content / summary 中的 <img>
    for block in entry.get("content") or []:
        found = _extract_img_from_html(block.get("value") or "", base_url)
        if found:
            return found

    found = _extract_img_from_html(entry.get("summary") or "", base_url)
    if found:
        return found

    return None


def _parse_entry_time(entry: dict[str, Any]) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        ts = entry.get(key)
        if ts:
            try:
                return datetime.fromtimestamp(calendar.timegm(ts), tz=timezone.utc)
            except Exception:
                continue
    return None


def extract_og_metadata(html_text: str, base_url: str) -> dict[str, str]:
    soup = BeautifulSoup(html_text, "html.parser")
    result: dict[str, str] = {}

    def meta_val(*specs: tuple[str, str]) -> str:
        for attr, name in specs:
            tag = soup.find("meta", attrs={attr: name})
            if tag and tag.get("content"):
                return str(tag["content"]).strip()
        return ""

    og_image = meta_val(
        ("property", "og:image"),
        ("property", "og:image:secure_url"),
        ("name", "twitter:image"),
        ("name", "twitter:image:src"),
    )
    if og_image:
        resolved = urljoin(base_url, og_image)
        if _is_valid_image_url(resolved):
            result["image"] = resolved

    result["title"] = clean_text(
        meta_val(("property", "og:title"), ("name", "twitter:title"))
        or (soup.title.string if soup.title and soup.title.string else "")
    )
    result["description"] = clean_text(
        meta_val(("property", "og:description"), ("name", "description")),
        max_len=450,
    )
    canonical = soup.find("link", attrs={"rel": "canonical"})
    og_url = meta_val(("property", "og:url"))
    if og_url:
        result["url"] = urljoin(base_url, og_url)
    elif canonical and canonical.get("href"):
        result["url"] = urljoin(base_url, str(canonical["href"]).strip())
    return result


async def _fetch_og_image(client: httpx.AsyncClient, page_url: str) -> str | None:
    try:
        resp = await client.get(page_url, timeout=12.0, follow_redirects=True)
        if resp.status_code >= 400:
            return None
        meta = extract_og_metadata(resp.text[:180_000], str(resp.url))
        return meta.get("image")
    except Exception as exc:
        logger.debug("回补 og:image 失败 (%s): %s", page_url, exc)
        return None


async def fetch_rss_source(
    client: httpx.AsyncClient,
    source: dict[str, Any],
    seen: set[str],
    *,
    is_cold_start: bool,
    cold_start_days: int = 3,
    max_age_days: int = 14,
    max_per_source: int = 8,
    cutoff_floor: datetime | None = None,
    now_utc: datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    now = now_utc or datetime.now(timezone.utc)
    cutoff_days = cold_start_days if is_cold_start else max_age_days
    cutoff = now - timedelta(days=cutoff_days)
    if cutoff_floor is not None and cutoff_floor > cutoff:
        cutoff = cutoff_floor
    feed_url = source["feed_url"]

    try:
        resp = await client.get(feed_url, timeout=16.0, follow_redirects=True)
        resp.raise_for_status()
    except Exception as exc:
        logger.warning("[%s] 抓取失败: %s", source["name"], exc)
        return [], {
            "name": source["name"],
            "status": "error",
            "new_count": 0,
            "error": str(exc)[:180],
        }

    parsed = feedparser.parse(resp.content)
    entries = parsed.entries or []
    if not entries and parsed.bozo:
        err = f"Feed 解析失败: {parsed.bozo_exception}"
        logger.warning("[%s] %s", source["name"], err)
        return [], {
            "name": source["name"],
            "status": "error",
            "new_count": 0,
            "error": err[:180],
        }

    items: list[dict[str, Any]] = []
    undated_count = 0

    for entry in entries:
        if len(items) >= max_per_source:
            break
        raw_link = (entry.get("link") or "").strip()
        if not raw_link:
            continue
        link = urljoin(source["home_url"], raw_link)
        canon = canonicalize_url(link)
        if not canon or canon in seen:
            continue

        pub_dt = _parse_entry_time(entry)
        if pub_dt is not None:
            if pub_dt < cutoff:
                continue
        else:
            if is_cold_start and undated_count >= 2:
                continue
            undated_count += 1

        title_en = clean_text(entry.get("title") or "")
        if not title_en:
            continue

        # 提取正文/摘要上下文供大模型理解（不直接展示为导读）
        summary_html = ""
        if entry.get("summary"):
            summary_html = entry["summary"]
        elif entry.get("content"):
            summary_html = entry["content"][0].get("value") or ""
        raw_summary = clean_text(summary_html, max_len=500)

        raw_tags = [
            clean_text(t.get("term") or "")
            for t in (entry.get("tags") or [])
            if t.get("term")
        ][:6]

        cover_url = extract_cover_from_entry(entry, base_url=link)
        if not cover_url or source.get("fetch_og_image"):
            og_img = await _fetch_og_image(client, link)
            if og_img:
                cover_url = og_img

        items.append(
            {
                "id": make_item_id(canon),
                "url": canon,
                "title_en": title_en,
                "raw_summary": raw_summary,
                "raw_tags": raw_tags,
                "source_id": source["id"],
                "source_name": source["name"],
                "default_category": source.get("default_category", "视觉艺术"),
                "media_type": source.get("media_type", "article"),
                "published_at": pub_dt.isoformat() if pub_dt else now.isoformat(),
                "cover_url": cover_url or "",
                "thumb_path": "",
            }
        )

    status = "ok" if items else "empty"
    return items, {
        "name": source["name"],
        "status": status,
        "new_count": len(items),
        "error": "",
    }


async def fetch_page_og_source(
    client: httpx.AsyncClient,
    source: dict[str, Any],
    seen: set[str],
    now_utc: datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """抓取无 RSS 的策展单页（如 Le Cinéma Club 每周精选短片）。"""
    now = now_utc or datetime.now(timezone.utc)
    target_url = source.get("page_url") or source["home_url"]
    try:
        resp = await client.get(target_url, timeout=14.0, follow_redirects=True)
        resp.raise_for_status()
    except Exception as exc:
        logger.warning("[%s] 单页探测失败: %s", source["name"], exc)
        return [], {
            "name": source["name"],
            "status": "error",
            "new_count": 0,
            "error": str(exc)[:180],
        }

    meta = extract_og_metadata(resp.text[:200_000], str(resp.url))
    # 尝试寻找当周影片页链接（如 /now-showing/<slug>/）
    soup = BeautifulSoup(resp.text[:200_000], "html.parser")
    film_url = meta.get("url") or str(resp.url)
    for a in soup.find_all("a", href=True):
        href = str(a["href"])
        if "/now-showing/" in href and href.rstrip("/") != "/now-showing":
            film_url = urljoin(str(resp.url), href)
            break

    canon = canonicalize_url(film_url)
    if not canon or canon in seen or not meta.get("title"):
        return [], {
            "name": source["name"],
            "status": "empty",
            "new_count": 0,
            "error": "",
        }

    item = {
        "id": make_item_id(canon),
        "url": canon,
        "title_en": meta["title"],
        "raw_summary": meta.get("description", ""),
        "raw_tags": ["short film"],
        "source_id": source["id"],
        "source_name": source["name"],
        "default_category": source.get("default_category", "短片与动画"),
        "media_type": source.get("media_type", "video"),
        "published_at": now.isoformat(),
        "cover_url": meta.get("image", ""),
        "thumb_path": "",
    }
    return [item], {
        "name": source["name"],
        "status": "ok",
        "new_count": 1,
        "error": "",
    }


def _convert_bytes_to_webp(raw_bytes: bytes, max_width: int = 720, quality: int = 82) -> bytes:
    with Image.open(io.BytesIO(raw_bytes)) as img:
        # 多帧动图仅取首帧
        if getattr(img, "is_animated", False):
            img.seek(0)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            out_img = bg
        else:
            out_img = img.convert("RGB")

        w, h = out_img.size
        if w > max_width:
            new_h = max(1, int(round(h * (max_width / w))))
            out_img = out_img.resize((max_width, new_h), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        out_img.save(buf, format="WEBP", quality=quality, method=4)
        return buf.getvalue()


async def cache_thumbnail(
    client: httpx.AsyncClient,
    item: dict[str, Any],
    thumbs_dir: Path = THUMBS_DIR,
    *,
    max_width: int = 720,
) -> str:
    """下载封面图并转存为 <=720px WebP，失败时返回空字符串（前端回退原图或占位）。"""
    cover_url = (item.get("cover_url") or "").strip()
    if not cover_url:
        return ""
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{item['id']}.webp"
    dest = thumbs_dir / filename
    rel_path = f"thumbs/{filename}"
    if dest.exists() and dest.stat().st_size > 0:
        return rel_path

    for attempt in range(2):
        try:
            resp = await client.get(
                cover_url,
                timeout=25.0,
                follow_redirects=True,
            )
            if resp.status_code >= 400 or len(resp.content) < 200:
                return ""
            webp_bytes = await asyncio.to_thread(_convert_bytes_to_webp, resp.content, max_width)
            dest.write_bytes(webp_bytes)
            return rel_path
        except Exception as exc:
            if attempt == 0:
                await asyncio.sleep(0.8)
                continue
            logger.debug("缩略图缓存失败 (%s): %s", cover_url[:80], exc)
            return ""
    return ""


async def fetch_all_sources(
    sources: list[dict[str, Any]],
    seen: set[str],
    *,
    is_cold_start: bool,
    cold_start_days: int = 3,
    max_per_source: int = 8,
    download_thumbs: bool = True,
    thumbs_dir: Path = THUMBS_DIR,
    cutoff_floor: datetime | None = None,
    now_utc: datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """并发抓取所有活跃源并缓存 WebP 缩略图。"""
    feed_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/html;q=0.9, */*;q=0.8",
    }
    img_headers = {
        "User-Agent": USER_AGENT,
        # 刻意不声明 image/avif，让支持自动协商的 CDN 返回 WebP/JPEG/PNG，保证 Pillow 100% 解码
        "Accept": "image/webp,image/apng,image/jpeg,image/png,*/*;q=0.8",
    }
    health_map: dict[str, dict[str, Any]] = {}
    active_sources: list[dict[str, Any]] = []

    for src in sources:
        if src.get("type") == "manual_link":
            health_map[src["id"]] = {
                "name": src["name"],
                "status": "manual",
                "new_count": 0,
                "error": src.get("note", ""),
            }
        else:
            active_sources.append(src)

    all_items: list[dict[str, Any]] = []
    sem = asyncio.Semaphore(6)

    async with httpx.AsyncClient(headers=feed_headers, http2=False) as client:

        async def _run_source(src: dict[str, Any]) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
            async with sem:
                stype = src.get("type", "rss")
                if stype == "page_og":
                    items, h = await fetch_page_og_source(client, src, seen, now_utc=now_utc)
                else:
                    items, h = await fetch_rss_source(
                        client,
                        src,
                        seen,
                        is_cold_start=is_cold_start,
                        cold_start_days=cold_start_days,
                        max_per_source=max_per_source,
                        cutoff_floor=cutoff_floor,
                        now_utc=now_utc,
                    )
                return src["id"], items, h

        results = await asyncio.gather(*[_run_source(s) for s in active_sources])

        dedup_urls: set[str] = set()
        for src_id, items, h in results:
            health_map[src_id] = h
            for item in items:
                if item["url"] not in dedup_urls:
                    dedup_urls.add(item["url"])
                    all_items.append(item)

    if download_thumbs and all_items:
        thumb_sem = asyncio.Semaphore(5)
        async with httpx.AsyncClient(headers=img_headers, http2=False) as img_client:

            async def _cache_one(it: dict[str, Any]) -> None:
                async with thumb_sem:
                    it["thumb_path"] = await cache_thumbnail(img_client, it, thumbs_dir=thumbs_dir)

            await asyncio.gather(*[_cache_one(it) for it in all_items])

    # 按发布时间倒序排列
    all_items.sort(key=lambda x: x.get("published_at", ""), reverse=True)
    return all_items, health_map
