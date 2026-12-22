"""邮件订阅采集：通过 IMAP 只读访问专用 Gmail，把 Newsletter 拆成画廊条目。

适用于拦截云机房 IP 或启用人机验证、但提供官方邮件订阅的站点
（mymind / Creative Review / Le Cinéma Club / BOOOOOOOM）。

安全约定：
- 只用 BODY.PEEK 读取，不改变邮件已读状态，不删除、不移动任何邮件。
- 退订、偏好设置、转发等链接一律不访问，避免误操作订阅状态。
- 追踪跳转链接只跟到目标站点域名为止，不请求目标页面本身；
  写入公开仓库的只有还原后的真实文章链接（已去掉 utm 等追踪参数）。
"""

from __future__ import annotations

import asyncio
import email
import hashlib
import imaplib
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from email import policy
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from src.state import canonicalize_url

logger = logging.getLogger("creative_daily.newsletter")

DEFAULT_IMAP_HOST = "imap.gmail.com"

# 命中这些词的链接绝不访问（防止误退订 / 改订阅偏好）
_DANGEROUS_WORDS = (
    "unsubscribe",
    "unsub",
    "opt-out",
    "optout",
    "opt_out",
    "preference",
    "manage subscription",
    "manage-subscription",
    "manage_subscription",
    "managesubscription",
    "manage your",
    "/manage",
    "update-profile",
    "update_profile",
    "/profile",
    "forward",
    "退订",
    "取消订阅",
    "管理订阅",
)

# 跳过订阅确认信 / 欢迎邮件，避免混入画廊
_SKIP_SUBJECT_RE = re.compile(
    r"(?i)^(welcome to |thanks? for subscribing|confirm your (email|subscription)|verify your email|please confirm)"
)

_GENERIC_LINK_TEXTS = {
    "read more",
    "read",
    "more",
    "watch",
    "watch now",
    "watch the film",
    "view",
    "view online",
    "view in browser",
    "click here",
    "here",
    "learn more",
    "continue reading",
    "see more",
    "find out more",
    "read the full story",
    "阅读全文",
    "查看更多",
}

# 社交媒体、应用商店等链接不是追踪跳转，直接跳过不请求
_NO_RESOLVE_HOSTS = [
    "instagram.com",
    "facebook.com",
    "twitter.com",
    "x.com",
    "linkedin.com",
    "youtube.com",
    "tiktok.com",
    "pinterest.com",
    "threads.net",
    "apple.com",
    "google.com",
    "vimeo.com",
    "spotify.com",
]

_BAD_IMG_WORDS = (
    "pixel",
    "track",
    "beacon",
    "spacer",
    "/open",
    "logo",
    "icon",
    "badge",
    "avatar",
    "emoji",
    "social",
    "facebook",
    "twitter",
    "instagram",
    "linkedin",
    "youtube",
    "tiktok",
)


def _mail_key(message_id: str) -> str:
    """把 Message-ID 哈希成去重键（不在公开仓库里暴露原始邮件标识）。"""
    digest = hashlib.sha1((message_id or "").encode("utf-8")).hexdigest()[:16]
    return canonicalize_url(f"mailmsg://gmail/{digest}")


def _clean(text: str, max_len: int = 0) -> str:
    t = re.sub(r"\s+", " ", (text or "")).strip()
    if max_len and len(t) > max_len:
        return t[:max_len].rstrip() + "…"
    return t


def _host_matches(host: str, targets: list[str]) -> bool:
    h = (host or "").lower().split(":")[0]
    for t in targets:
        t = t.lower()
        if h == t or h.endswith("." + t):
            return True
    return False


def normalize_destination(url: str) -> str:
    """规范化目标链接：open.substack.com 转回出版物域名，并去掉追踪参数。"""
    if not url:
        return ""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if host == "open.substack.com":
        m = re.match(r"^/pub/([^/]+)(/p/[^/?#]+)", parsed.path)
        if m:
            url = f"https://{m.group(1)}.substack.com{m.group(2)}"
    return canonicalize_url(url)


def destination_matches(url: str, source: dict[str, Any]) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    if not _host_matches(parsed.netloc, source.get("target_hosts", [])):
        return False
    pattern = source.get("link_pattern")
    if pattern and not re.search(pattern, parsed.path or "/"):
        return False
    return True


def is_dangerous_link(href: str, text: str = "") -> bool:
    """只检查链接的路径、参数和文字（不看域名，避免 list-manage.com 这类追踪域名误伤）。"""
    low_href = (href or "").strip().lower()
    low_text = (text or "").lower()
    if low_href.startswith(("mailto:", "tel:", "#")):
        return True
    parsed = urlparse(low_href)
    path_query = f"{parsed.path}?{parsed.query}" if parsed.netloc else low_href
    return any(w in path_query or w in low_text for w in _DANGEROUS_WORDS)


def _content_image(img: Any) -> str:
    """判断 <img> 是否为内容配图（排除追踪像素、Logo、社交图标等）。"""
    src = ""
    for attr in ("src", "data-src"):
        val = str(img.get(attr) or "").strip()
        if val:
            src = val
            break
    if not src.startswith(("http://", "https://")):
        return ""
    low = src.lower()
    if low.endswith(".svg") or any(w in low for w in _BAD_IMG_WORDS):
        return ""
    alt = str(img.get("alt") or "").lower()
    if "logo" in alt:
        return ""
    for attr, minimum in (("width", 200), ("height", 80)):
        raw = str(img.get(attr) or "").strip().replace("px", "")
        if raw.isdigit() and int(raw) < minimum:
            return ""
    return src


def _block_text(node: Any, max_len: int = 400) -> str:
    """取链接所在内容块的文字，作为大模型写摘要的上下文。"""
    block = node
    for _ in range(4):
        parent = block.parent
        if parent is None or parent.name in ("body", "html", "[document]"):
            break
        block = parent
        if len(block.get_text(" ", strip=True)) >= 80:
            break
    return _clean(block.get_text(" ", strip=True), max_len)


def _nearby_image(anchor: Any, href: str) -> str:
    """链接本身不含图时，向上查找同一内容块里的配图（不抢其他链接的图）。"""
    block = anchor
    for _ in range(4):
        block = block.parent
        if block is None or block.name in ("body", "html", "[document]"):
            return ""
        for img in block.find_all("img"):
            owner = img.find_parent("a", href=True)
            if owner is not None and str(owner["href"]).strip() != href:
                continue
            src = _content_image(img)
            if src:
                return src
    return ""


def extract_email_cards(html: str) -> list[dict[str, str]]:
    """把邮件 HTML 拆成候选卡片：链接、标题、配图、上下文（按出现顺序）。"""
    soup = BeautifulSoup(html or "", "html.parser")
    cards: dict[str, dict[str, str]] = {}
    order: list[str] = []
    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        text = _clean(a.get_text(" ", strip=True))
        if not href or is_dangerous_link(href, text):
            continue
        img_src = ""
        for img in a.find_all("img"):
            img_src = _content_image(img)
            if img_src:
                break
        if not img_src:
            img_src = _nearby_image(a, href)

        title = text if len(text) >= 8 and text.lower() not in _GENERIC_LINK_TEXTS else ""
        card = cards.get(href)
        if card is None:
            card = {"href": href, "title": "", "image": "", "context": ""}
            cards[href] = card
            order.append(href)
        if title and len(title) > len(card["title"]):
            card["title"] = title
        if img_src and not card["image"]:
            card["image"] = img_src
        ctx = _block_text(a)
        if len(ctx) > len(card["context"]):
            card["context"] = ctx
    return [cards[h] for h in order]


async def resolve_destination(
    client: httpx.AsyncClient,
    href: str,
    source: dict[str, Any],
    *,
    max_hops: int = 6,
) -> str:
    """跟随追踪跳转，直到落到目标站点域名为止（不请求目标页面本身）。"""
    targets = source.get("target_hosts", [])
    current = href
    for _ in range(max_hops + 1):
        host = urlparse(current).netloc
        if _host_matches(host, targets):
            dest = normalize_destination(current)
            return dest if destination_matches(dest, source) else ""
        if host.lower() == "open.substack.com":
            dest = normalize_destination(current)
            return dest if destination_matches(dest, source) else ""
        if is_dangerous_link(current) or _host_matches(host, _NO_RESOLVE_HOSTS):
            return ""
        try:
            resp = await client.get(current, follow_redirects=False, timeout=10.0)
        except Exception as exc:
            logger.debug("跳转还原失败: %s", exc)
            return ""
        location = resp.headers.get("location")
        if resp.status_code in (301, 302, 303, 307, 308) and location:
            current = urljoin(current, location)
            continue
        return ""
    return ""


def match_source(from_header: str, sources: list[dict[str, Any]]) -> dict[str, Any] | None:
    low = (from_header or "").lower()
    for src in sources:
        if any(k.lower() in low for k in src.get("from_contains", [])):
            return src
    return None


def _message_html_and_text(msg: email.message.EmailMessage) -> tuple[str, str]:
    html, text = "", ""
    try:
        part = msg.get_body(preferencelist=("html",))
        if part is not None:
            html = part.get_content()
    except Exception:
        html = ""
    try:
        part = msg.get_body(preferencelist=("plain",))
        if part is not None:
            text = part.get_content()
    except Exception:
        text = ""
    return html or "", text or ""


def _message_date(msg: email.message.EmailMessage, fallback: datetime) -> datetime:
    try:
        dt = parsedate_to_datetime(str(msg.get("date", "")))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return fallback


def _clean_subject(subject: str) -> str:
    s = _clean(subject)
    s = re.sub(r"^(re|fwd?|fw)\s*:\s*", "", s, flags=re.I)
    return s


def _body_excerpt(html: str, text: str, max_len: int = 500) -> str:
    if html:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["style", "script", "head"]):
            tag.decompose()
        raw = soup.get_text(" ", strip=True)
    else:
        raw = text
    raw = re.sub(r"(?i)view (this post )?(in|on the) (browser|web)", " ", raw)
    return _clean(raw, max_len)


def _make_item(
    source: dict[str, Any],
    url: str,
    title: str,
    image: str,
    context: str,
    published: datetime,
) -> dict[str, Any]:
    media_type = source.get("media_type", "article")
    if _host_matches(urlparse(url).netloc, source.get("video_hosts", [])):
        media_type = "video"
    return {
        "id": hashlib.sha1(url.encode("utf-8")).hexdigest()[:12],
        "url": url,
        "title_en": title,
        "raw_summary": context,
        "raw_tags": [],
        "source_id": source["id"],
        "source_name": source["name"],
        "default_category": source.get("default_category", "视觉艺术"),
        "media_type": media_type,
        "published_at": published.isoformat(),
        "cover_url": image,
        "thumb_path": "",
    }


async def parse_newsletter_message(
    client: httpx.AsyncClient,
    raw: bytes,
    source: dict[str, Any],
    seen: set[str],
    *,
    max_items: int = 6,
    now_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """把一封 Newsletter 拆成画廊条目。single：一封一条；multi：一封多条。"""
    now = now_utc or datetime.now(timezone.utc)
    msg = email.message_from_bytes(raw, policy=policy.default)
    html, text = _message_html_and_text(msg)
    subject = _clean_subject(str(msg.get("subject", "")))
    if _SKIP_SUBJECT_RE.search(subject):
        return []
    published = _message_date(msg, now)

    cards = extract_email_cards(html) if html else []
    if not cards and text:
        cards = [
            {"href": u, "title": "", "image": "", "context": ""}
            for u in re.findall(r"https?://[^\s<>\"')]+", text)
            if not is_dangerous_link(u)
        ]

    # 逐个还原跳转链接，按真实目标链接合并（同一篇文章的图片链接和标题链接合成一张卡）
    merged: dict[str, dict[str, str]] = {}
    order: list[str] = []
    resolved_cache: dict[str, str] = {}
    for card in cards[:40]:
        href = card["href"]
        if href not in resolved_cache:
            resolved_cache[href] = await resolve_destination(client, href, source)
        dest = resolved_cache[href]
        if not dest:
            continue
        slot = merged.get(dest)
        if slot is None:
            slot = {"title": "", "image": "", "context": ""}
            merged[dest] = slot
            order.append(dest)
        if len(card["title"]) > len(slot["title"]):
            slot["title"] = card["title"]
        if card["image"] and not slot["image"]:
            slot["image"] = card["image"]
        if len(card["context"]) > len(slot["context"]):
            slot["context"] = card["context"]

    items: list[dict[str, Any]] = []
    if source.get("mode", "multi") == "single":
        if not order:
            return []
        # 优先选带配图的链接（通常是正文主图或标题），避免选到导航栏链接
        dest = next((d for d in order if merged[d]["image"]), order[0])
        if dest in seen:
            return []
        first_image = ""
        if html:
            soup = BeautifulSoup(html, "html.parser")
            for img in soup.find_all("img"):
                first_image = _content_image(img)
                if first_image:
                    break
        title = subject or merged[dest]["title"]
        if not title:
            return []
        items.append(
            _make_item(
                source,
                dest,
                title,
                merged[dest]["image"] or first_image,
                _body_excerpt(html, text),
                published,
            )
        )
        return items

    for dest in order:
        if len(items) >= max_items:
            break
        slot = merged[dest]
        if dest in seen or not slot["title"]:
            continue
        items.append(_make_item(source, dest, slot["title"], slot["image"], slot["context"], published))
    return items


def _find_all_mail_box(conn: imaplib.IMAP4_SSL) -> str:
    """优先读取「所有邮件」，这样即使邮件被归档或分到推广标签也能读到。"""
    try:
        typ, boxes = conn.list()
        if typ == "OK":
            for raw in boxes or []:
                line = raw.decode("utf-8", errors="ignore") if isinstance(raw, bytes) else str(raw)
                if "\\All" in line:
                    m = re.search(r'"([^"]+)"\s*$', line) or re.search(r"\s(\S+)\s*$", line)
                    if m:
                        return f'"{m.group(1)}"'
    except Exception:
        pass
    return "INBOX"


def fetch_raw_messages(
    user: str,
    password: str,
    since: datetime,
    *,
    host: str = DEFAULT_IMAP_HOST,
    limit: int = 150,
) -> list[bytes]:
    """只读方式拉取指定日期之后的邮件原文（BODY.PEEK 不会标记已读）。"""
    messages: list[bytes] = []
    with imaplib.IMAP4_SSL(host, 993) as conn:
        conn.login(user, password)
        box = _find_all_mail_box(conn)
        typ, _ = conn.select(box, readonly=True)
        if typ != "OK":
            conn.select("INBOX", readonly=True)
        typ, data = conn.search(None, "SINCE", since.strftime("%d-%b-%Y"))
        if typ != "OK" or not data or not data[0]:
            return []
        ids = data[0].split()[-limit:]
        for mid in ids:
            typ, msg_data = conn.fetch(mid, "(BODY.PEEK[])")
            if typ != "OK":
                continue
            for part in msg_data or []:
                if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], bytes):
                    messages.append(part[1])
    return messages


async def fetch_newsletter_sources(
    client: httpx.AsyncClient,
    sources: list[dict[str, Any]],
    seen: set[str],
    *,
    lookback_days: int = 7,
    max_per_source: int = 8,
    now_utc: datetime | None = None,
    raw_messages: list[bytes] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], set[str]]:
    """读取专用邮箱里的 Newsletter，返回 (条目, 各源健康状态, 新增已处理邮件键)。"""
    now = now_utc or datetime.now(timezone.utc)
    health: dict[str, dict[str, Any]] = {}
    if not sources:
        return [], health, set()

    def _fail(msg: str) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], set[str]]:
        for src in sources:
            health[src["id"]] = {"name": src["name"], "status": "error", "new_count": 0, "error": msg}
        return [], health, set()

    if raw_messages is None:
        user = os.getenv("NEWSLETTER_IMAP_USER", "").strip()
        password = os.getenv("NEWSLETTER_IMAP_PASSWORD", "").replace(" ", "").strip()
        host = (os.getenv("NEWSLETTER_IMAP_HOST") or DEFAULT_IMAP_HOST).strip()
        if not user or not password:
            logger.warning("未配置 NEWSLETTER_IMAP_USER / NEWSLETTER_IMAP_PASSWORD，跳过邮件订阅源")
            return _fail("未配置订阅邮箱")
        try:
            raw_messages = await asyncio.to_thread(
                fetch_raw_messages, user, password, now - timedelta(days=lookback_days), host=host
            )
        except Exception as exc:
            logger.warning("读取订阅邮箱失败: %s", exc)
            return _fail(f"读取邮箱失败: {str(exc)[:120]}")

    per_source: dict[str, list[dict[str, Any]]] = {src["id"]: [] for src in sources}
    processed_keys: set[str] = set()
    mail_counts: dict[str, int] = {src["id"]: 0 for src in sources}

    for raw in raw_messages:
        try:
            msg = email.message_from_bytes(raw, policy=policy.default)
        except Exception:
            continue
        src = match_source(str(msg.get("from", "")), sources)
        if src is None:
            continue
        key = _mail_key(str(msg.get("message-id", "")) or hashlib.sha1(raw[:2000]).hexdigest())
        if key in seen:
            continue
        mail_counts[src["id"]] += 1
        try:
            items = await parse_newsletter_message(client, raw, src, seen, max_items=6, now_utc=now)
        except Exception as exc:
            logger.warning("[%s] 解析邮件失败: %s", src["name"], exc)
            continue
        processed_keys.add(key)
        bucket = per_source[src["id"]]
        known = {it["url"] for it in bucket}
        for it in items:
            if it["url"] not in known and len(bucket) < max_per_source:
                bucket.append(it)
                known.add(it["url"])

    all_items: list[dict[str, Any]] = []
    for src in sources:
        bucket = per_source[src["id"]]
        all_items.extend(bucket)
        health[src["id"]] = {
            "name": src["name"],
            "status": "ok" if bucket else "empty",
            "new_count": len(bucket),
            "error": "",
        }
        logger.info("[%s] 新邮件 %d 封 → 新内容 %d 条", src["name"], mail_counts[src["id"]], len(bucket))
    return all_items, health, processed_keys
