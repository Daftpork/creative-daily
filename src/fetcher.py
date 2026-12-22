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


def _extract_lead_paragraphs(soup: BeautifulSoup, max_len: int = 460) -> str:
    """从文章页提取前几段有意义的正文，作为无 RSS 站点的大模型摘要上下文。"""
    chunks: list[str] = []
    total = 0
    for p in soup.find_all("p"):
        text = clean_text(p.get_text(" ", strip=True))
        if len(text) < 20:
            continue
        chunks.append(text)
        total += len(text)
        if total >= max_len or len(chunks) >= 3:
            break
    joined = " ".join(chunks)
    if len(joined) > max_len:
        return joined[:max_len].rstrip() + "…"
    return joined


def _strip_title_affixes(title: str, prefix: str = "", suffix: str = "") -> str:
    t = (title or "").strip()
    if prefix and t.startswith(prefix):
        t = t[len(prefix) :].strip()
    if suffix and t.endswith(suffix):
        t = t[: -len(suffix)].strip()
    return t


async def fetch_html_list_source(
    client: httpx.AsyncClient,
    source: dict[str, Any],
    seen: set[str],
    *,
    max_per_source: int = 6,
    now_utc: datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], set[str]]:
    """抓取无 RSS 但服务端直出文章列表的站点（如 Recent Design、WePresent、Creative Review、TOPYS）。

    首次采集该源（列表中无任何链接命中 seen）时，仅取前 init_limit 条新内容，
    同时把列表里其余更早的链接记入 extra_seen，避免次日把旧文倒灌进来。
    """
    now = now_utc or datetime.now(timezone.utc)
    list_url = source.get("list_url") or source["home_url"]
    link_re = re.compile(source["link_pattern"], re.I)
    prefer_img_pat = source.get("prefer_img_pattern") or ""
    strip_prefix = source.get("strip_title_prefix") or ""
    strip_suffix = source.get("strip_title_suffix") or ""
    init_limit = int(source.get("init_limit", 3))
    sort_by_numeric_id = bool(source.get("sort_by_numeric_id", False))

    try:
        resp = await client.get(list_url, timeout=16.0, follow_redirects=True)
        resp.raise_for_status()
    except Exception as exc:
        logger.warning("[%s] 列表页抓取失败: %s", source["name"], exc)
        return (
            [],
            {
                "name": source["name"],
                "status": "error",
                "new_count": 0,
                "error": str(exc)[:180],
            },
            set(),
        )

    base_url = str(resp.url)
    soup = BeautifulSoup(resp.text, "html.parser")

    # 收集列表候选链接（同时尽量顺手捕获列表卡片上的主图与文字）
    candidates: list[dict[str, Any]] = []
    seen_in_page: set[str] = set()
    for a in soup.find_all("a", href=True):
        raw_href = str(a["href"]).strip()
        abs_url = urljoin(base_url, raw_href)
        path_part = httpx.URL(abs_url).path
        m = link_re.search(raw_href) or link_re.search(path_part)
        if not m:
            continue
        canon = canonicalize_url(abs_url)
        if not canon or canon in seen_in_page:
            continue
        seen_in_page.add(canon)

        # 顺手检查卡片本身是否已带图和标题
        card = a.find_parent("article") or a
        card_img = _extract_img_from_html(str(card), base_url=base_url)
        card_text = clean_text(a.get_text(" ", strip=True), max_len=140)
        num_id = 0
        if sort_by_numeric_id and m.groups():
            try:
                num_id = int(m.group(1))
            except ValueError:
                num_id = 0

        candidates.append(
            {
                "url": canon,
                "card_img": card_img or "",
                "card_text": card_text,
                "num_id": num_id,
            }
        )

    if sort_by_numeric_id:
        candidates.sort(key=lambda c: c["num_id"], reverse=True)

    candidates = candidates[:24]
    if not candidates:
        return (
            [],
            {"name": source["name"], "status": "empty", "new_count": 0, "error": ""},
            set(),
        )

    is_source_first_run = not any(c["url"] in seen for c in candidates)
    extra_seen: set[str] = set()
    to_fetch: list[dict[str, Any]] = []

    if is_source_first_run:
        to_fetch = candidates[:init_limit]
        for older in candidates[init_limit:]:
            extra_seen.add(older["url"])
    else:
        for cand in candidates:
            if cand["url"] in seen:
                continue
            to_fetch.append(cand)
            if len(to_fetch) >= max_per_source:
                break

    items: list[dict[str, Any]] = []
    for cand in to_fetch:
        url = cand["url"]
        title = cand["card_text"]
        cover_url = cand["card_img"]
        raw_summary = ""
        pub_at = now.isoformat()

        try:
            dresp = await client.get(url, timeout=14.0, follow_redirects=True)
            if dresp.status_code < 400:
                dhtml = dresp.text[:260_000]
                dsoup = BeautifulSoup(dhtml, "html.parser")
                meta = extract_og_metadata(dhtml, str(dresp.url))

                if meta.get("title"):
                    title = meta["title"]
                elif dsoup.find("h1"):
                    title = clean_text(dsoup.find("h1").get_text(" ", strip=True))

                # 优先取指定规则图片（如 Creative Review 的 ArticleImage），避免拿到站点 SVG Logo
                if prefer_img_pat:
                    for img in dsoup.find_all("img"):
                        for attr in ("src", "data-src", "data-lazy-src"):
                            val = str(img.get(attr) or "").strip()
                            if val and prefer_img_pat in val:
                                resolved = urljoin(str(dresp.url), val)
                                if _is_valid_image_url(resolved):
                                    cover_url = resolved
                                    break
                        if cover_url and prefer_img_pat in cover_url:
                            break
                if not cover_url and meta.get("image"):
                    cover_url = meta["image"]
                if not cover_url:
                    cover_url = _extract_img_from_html(dhtml, base_url=str(dresp.url)) or ""

                # 编辑手写的 og:description 足够具体时优先用它，过短时回退正文首段（如 TOPYS / Creative Review）
                og_desc = meta.get("description", "")
                lead_p = _extract_lead_paragraphs(dsoup, max_len=460)
                raw_summary = og_desc if len(og_desc) >= 40 else (lead_p or og_desc)

                # 尝试解析 article:published_time
                pub_tag = dsoup.find("meta", attrs={"property": "article:published_time"})
                if pub_tag and pub_tag.get("content"):
                    pub_at = str(pub_tag["content"]).strip()
        except Exception as exc:
            logger.debug("[%s] 详情页提取失败 (%s): %s", source["name"], url, exc)

        title = _strip_title_affixes(clean_text(title), strip_prefix, strip_suffix)
        if not title:
            continue

        items.append(
            {
                "id": make_item_id(url),
                "url": url,
                "title_en": title,
                "raw_summary": raw_summary,
                "raw_tags": [],
                "source_id": source["id"],
                "source_name": source["name"],
                "default_category": source.get("default_category", "设计与插画"),
                "media_type": source.get("media_type", "article"),
                "published_at": pub_at,
                "cover_url": cover_url or "",
                "thumb_path": "",
            }
        )

    status = "ok" if items else "empty"
    return (
        items,
        {"name": source["name"], "status": status, "new_count": len(items), "error": ""},
        extra_seen,
    )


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
    newsletter_sources: list[dict[str, Any]] = []

    for src in sources:
        if src.get("type") == "manual_link":
            health_map[src["id"]] = {
                "name": src["name"],
                "status": "manual",
                "new_count": 0,
                "error": src.get("note", ""),
            }
        elif src.get("type") == "newsletter":
            newsletter_sources.append(src)
        else:
            active_sources.append(src)

    all_items: list[dict[str, Any]] = []
    sem = asyncio.Semaphore(6)

    async with httpx.AsyncClient(headers=feed_headers, http2=False) as client:

        async def _run_source(
            src: dict[str, Any],
        ) -> tuple[str, list[dict[str, Any]], dict[str, Any], set[str]]:
            async with sem:
                stype = src.get("type", "rss")
                if stype == "page_og":
                    items, h = await fetch_page_og_source(client, src, seen, now_utc=now_utc)
                    return src["id"], items, h, set()
                if stype == "html_list":
                    items, h, extra = await fetch_html_list_source(
                        client,
                        src,
                        seen,
                        max_per_source=max_per_source,
                        now_utc=now_utc,
                    )
                    return src["id"], items, h, extra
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
                return src["id"], items, h, set()

        results = await asyncio.gather(*[_run_source(s) for s in active_sources])

        dedup_urls: set[str] = set()
        for src_id, items, h, extra_seen in results:
            health_map[src_id] = h
            if extra_seen:
                seen.update(extra_seen)
            for item in items:
                if item["url"] not in dedup_urls:
                    dedup_urls.add(item["url"])
                    all_items.append(item)

        if newsletter_sources:
            from src.newsletter import fetch_newsletter_sources

            nl_items, nl_health, nl_keys = await fetch_newsletter_sources(
                client,
                newsletter_sources,
                seen,
                max_per_source=max_per_source,
                now_utc=now_utc,
            )
            health_map.update(nl_health)
            seen.update(nl_keys)
            for item in nl_items:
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
