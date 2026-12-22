"""邮件订阅采集测试：单篇/多篇拆分、跳转还原、退订链接防护、去重与未配置降级。"""

from __future__ import annotations

from datetime import datetime, timezone
from email.message import EmailMessage

import httpx
import pytest

from src.newsletter import (
    _mail_key,
    extract_email_cards,
    fetch_newsletter_sources,
    normalize_destination,
    parse_newsletter_message,
)

MYMIND = {
    "id": "mymind",
    "name": "mymind",
    "type": "newsletter",
    "mode": "single",
    "from_contains": ["mymind"],
    "target_hosts": ["officialmymind.substack.com"],
    "link_pattern": "^/p/[^/]+",
    "default_category": "视觉艺术",
    "media_type": "article",
}

BOOM = {
    "id": "booooooom",
    "name": "BOOOOOOOM",
    "type": "newsletter",
    "mode": "multi",
    "from_contains": ["booooooom"],
    "target_hosts": ["booooooom.com"],
    "video_hosts": ["tv.booooooom.com"],
    "link_pattern": r"^/\d{4}/\d{2}/\d{2}/[^/]+",
    "default_category": "视觉艺术",
    "media_type": "article",
}

NOW = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)


def _build_email(sender: str, subject: str, html: str, msg_id: str) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "reader@example.com"
    msg["Subject"] = subject
    msg["Date"] = "Mon, 21 Dec 2026 17:19:49 +0000"
    msg["Message-ID"] = msg_id
    msg.set_content("plain text fallback")
    msg.add_alternative(html, subtype="html")
    return msg.as_bytes()


SUBSTACK_HTML = """
<html><body>
  <a href="https://substack.com/redirect/logo"><img src="https://substackcdn.com/logo.png" width="48" height="48"></a>
  <h1><a href="https://substack.com/redirect/title-1">Aya Mura can't stop thinking about two red maple trees</a></h1>
  <a href="https://substack.com/redirect/hero-1"><img src="https://substack-post-media.s3.amazonaws.com/public/images/hero.jpeg" width="1100"></a>
  <p>Aya Mura is a Tokyo-based painter whose work keeps returning to the same pair of maple trees outside her studio.</p>
  <a href="https://substack.com/redirect/unsub-1">Unsubscribe</a>
  <a href="https://substack.com/redirect/pref-1">Manage subscription</a>
  <a href="https://instagram.com/officialmymind">Instagram</a>
</body></html>
"""

BOOM_HTML = """
<html><body>
  <table><tr><td>
    <a href="https://booooooom.us1.list-manage.com/track/click?u=1&id=img-a"><img src="https://mcusercontent.com/a/hero-a.jpg" width="560"></a>
    <h2><a href="https://booooooom.us1.list-manage.com/track/click?u=1&id=title-a">Painter Jane Doe's Luminous Night Gardens</a></h2>
    <p>Oil paintings of moonlit gardens lit by street lamps.</p>
  </td></tr>
  <tr><td>
    <a href="https://booooooom.us1.list-manage.com/track/click?u=1&id=tv-b"><img src="https://mcusercontent.com/a/still-b.jpg" width="560"></a>
    <h2><a href="https://booooooom.us1.list-manage.com/track/click?u=1&id=tv-b">Short Film: The Last Lighthouse Keeper</a></h2>
  </td></tr>
  <tr><td>
    <a href="https://booooooom.us1.list-manage.com/track/click?u=1&id=read-more">Read more</a>
    <a href="https://booooooom.us1.list-manage.com/unsubscribe?u=1&id=xyz">unsubscribe from this list</a>
    <a href="https://booooooom.us1.list-manage.com/profile?u=1&id=xyz">update your preferences</a>
    <img src="https://booooooom.us1.list-manage.com/track/open.php?u=1" width="1" height="1">
  </td></tr></table>
</body></html>
"""

REDIRECTS = {
    "https://substack.com/redirect/title-1": "https://officialmymind.substack.com/p/aya-mura?utm_source=substack&utm_medium=email",
    "https://substack.com/redirect/hero-1": "https://officialmymind.substack.com/p/aya-mura?utm_source=substack&utm_medium=email&utm_content=image",
    "https://substack.com/redirect/logo": "https://officialmymind.substack.com/?utm_source=substack",
    "https://booooooom.us1.list-manage.com/track/click?u=1&id=img-a": "https://www.booooooom.com/2026/12/20/jane-doe-night-gardens/?utm_source=newsletter",
    "https://booooooom.us1.list-manage.com/track/click?u=1&id=title-a": "https://www.booooooom.com/2026/12/20/jane-doe-night-gardens/?utm_campaign=weekly",
    "https://booooooom.us1.list-manage.com/track/click?u=1&id=tv-b": "https://tv.booooooom.com/2026/12/19/the-last-lighthouse-keeper/",
    "https://booooooom.us1.list-manage.com/track/click?u=1&id=read-more": "https://www.booooooom.com/2026/12/20/jane-doe-night-gardens/",
}


def _make_client(requested: list[str]) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested.append(url)
        low = url.lower()
        # 防护断言：退订 / 偏好设置 / 社交媒体链接绝不能被请求
        assert "unsub" not in low and "profile" not in low and "pref" not in low
        assert "instagram.com" not in low
        # 目标站点页面本身也不应被请求（只跟随到域名为止）
        assert "booooooom.com/20" not in low and "substack.com/p/" not in low
        if url in REDIRECTS:
            return httpx.Response(302, headers={"location": REDIRECTS[url]})
        return httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_normalize_destination_open_substack_and_tracking() -> None:
    assert (
        normalize_destination("https://open.substack.com/pub/officialmymind/p/aya-mura?r=abc&utm_source=x")
        == "https://officialmymind.substack.com/p/aya-mura"
    )
    assert (
        normalize_destination("https://www.booooooom.com/2026/12/20/slug/?utm_source=newsletter")
        == "https://www.booooooom.com/2026/12/20/slug"
    )


def test_extract_cards_skips_dangerous_links_and_tiny_images() -> None:
    cards = extract_email_cards(BOOM_HTML)
    hrefs = [c["href"] for c in cards]
    assert not any("unsubscribe" in h or "profile" in h for h in hrefs)
    by_href = {c["href"]: c for c in cards}
    assert by_href["https://booooooom.us1.list-manage.com/track/click?u=1&id=img-a"]["image"].endswith("hero-a.jpg")
    assert by_href["https://booooooom.us1.list-manage.com/track/click?u=1&id=title-a"]["title"].startswith("Painter Jane Doe")
    # 「Read more」这类通用文字不当标题
    assert by_href["https://booooooom.us1.list-manage.com/track/click?u=1&id=read-more"]["title"] == ""


@pytest.mark.asyncio
async def test_single_mode_substack_email() -> None:
    raw = _build_email(
        "mymind <officialmymind@substack.com>",
        "Aya Mura can’t stop thinking about two red maple trees",
        SUBSTACK_HTML,
        "<post-1@substack.com>",
    )
    requested: list[str] = []
    async with _make_client(requested) as client:
        items = await parse_newsletter_message(client, raw, MYMIND, set(), now_utc=NOW)
    assert len(items) == 1
    it = items[0]
    assert it["url"] == "https://officialmymind.substack.com/p/aya-mura"
    assert it["title_en"].startswith("Aya Mura")
    assert it["cover_url"].endswith("hero.jpeg")
    assert "maple trees" in it["raw_summary"]
    assert it["published_at"].startswith("2026-12-21")
    assert it["source_id"] == "mymind"


@pytest.mark.asyncio
async def test_multi_mode_merges_cards_and_marks_video() -> None:
    raw = _build_email(
        "BOOOOOOOM <hello@booooooom.com>",
        "Booooooom Secret Email Club #200",
        BOOM_HTML,
        "<weekly-200@booooooom.com>",
    )
    requested: list[str] = []
    async with _make_client(requested) as client:
        items = await parse_newsletter_message(client, raw, BOOM, set(), now_utc=NOW)
    assert [it["url"] for it in items] == [
        "https://www.booooooom.com/2026/12/20/jane-doe-night-gardens",
        "https://tv.booooooom.com/2026/12/19/the-last-lighthouse-keeper",
    ]
    assert items[0]["title_en"] == "Painter Jane Doe's Luminous Night Gardens"
    assert items[0]["cover_url"].endswith("hero-a.jpg")
    assert items[0]["media_type"] == "article"
    assert items[1]["media_type"] == "video"
    assert items[1]["cover_url"].endswith("still-b.jpg")


@pytest.mark.asyncio
async def test_fetch_newsletter_sources_dedup_and_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_mymind = _build_email(
        "mymind <officialmymind@substack.com>",
        "Aya Mura can’t stop thinking about two red maple trees",
        SUBSTACK_HTML,
        "<post-1@substack.com>",
    )
    raw_other = _build_email("Some Shop <deals@shop.example>", "50% off", "<p>sale</p>", "<x@shop>")
    requested: list[str] = []
    seen: set[str] = set()
    async with _make_client(requested) as client:
        items, health, keys = await fetch_newsletter_sources(
            client, [MYMIND, BOOM], seen, now_utc=NOW, raw_messages=[raw_mymind, raw_other]
        )
        assert [it["url"] for it in items] == ["https://officialmymind.substack.com/p/aya-mura"]
        assert health["mymind"]["status"] == "ok"
        assert health["booooooom"]["status"] == "empty"
        assert _mail_key("<post-1@substack.com>") in keys

        # 已处理过的邮件不再重复解析
        seen.update(keys)
        items2, health2, keys2 = await fetch_newsletter_sources(
            client, [MYMIND], seen, now_utc=NOW, raw_messages=[raw_mymind]
        )
        assert items2 == [] and keys2 == set()
        assert health2["mymind"]["status"] == "empty"

    # 欢迎订阅邮件自动跳过，不混入画廊
    raw_welcome = _build_email(
        "mymind <officialmymind@substack.com>",
        "Welcome to The Mind Palace",
        SUBSTACK_HTML,
        "<welcome-1@substack.com>",
    )
    async with _make_client([]) as client:
        assert await parse_newsletter_message(client, raw_welcome, MYMIND, set(), now_utc=NOW) == []

    # 未配置邮箱时标记为异常，不影响其他源
    monkeypatch.delenv("NEWSLETTER_IMAP_USER", raising=False)
    monkeypatch.delenv("NEWSLETTER_IMAP_PASSWORD", raising=False)
    async with httpx.AsyncClient() as client:
        items3, health3, _ = await fetch_newsletter_sources(client, [MYMIND], set(), now_utc=NOW)
    assert items3 == []
    assert health3["mymind"]["status"] == "error"
