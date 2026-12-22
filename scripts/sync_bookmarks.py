"""本地一键同步 Chrome「创意审美设计」书签夹到 sources.json。

用法：
    python scripts/sync_bookmarks.py                 # 预览书签差异与探测到的 RSS
    python scripts/sync_bookmarks.py --apply         # 实际写入 sources.json
    python scripts/sync_bookmarks.py --folder 其他名  # 指定其他书签文件夹
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
SOURCES_FILE = ROOT / "sources.json"


def find_chrome_folder(folder_name: str) -> list[dict[str, str]]:
    patterns = [
        os.path.expanduser("~/Library/Application Support/Google/Chrome/*/Bookmarks"),
    ]
    for pattern in patterns:
        for path in glob.glob(pattern):
            try:
                data = json.loads(Path(path).read_text(encoding="utf-8"))
            except Exception:
                continue

            found: list[dict[str, str]] = []

            def walk(node: object) -> None:
                if isinstance(node, dict):
                    if node.get("type") == "folder" and node.get("name") == folder_name:
                        for child in node.get("children", []):
                            if child.get("type") == "url" and child.get("url"):
                                found.append({"name": child.get("name", ""), "url": child["url"]})
                    for v in node.values():
                        walk(v)
                elif isinstance(node, list):
                    for item in node:
                        walk(item)

            walk(data.get("roots", {}))
            if found:
                return found
    return []


def slugify(name: str, url: str) -> str:
    host = urlparse(url).netloc.lower().replace("www.", "")
    raw = re.sub(r"[^a-z0-9]+", "-", host.split(".")[0]).strip("-")
    return raw or "site"


def probe_rss(url: str) -> tuple[str, str]:
    """尝试探测站点 RSS/Atom 地址，返回 (type, feed_url_or_note)。"""
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/126.0.0.0"}
    with httpx.Client(headers=headers, timeout=10.0, follow_redirects=True) as client:
        try:
            resp = client.get(url)
            if resp.status_code == 403 and "Just a moment" in resp.text[:500]:
                return "manual_link", "站点启用 Cloudflare 验证，保留直达入口"
            soup = BeautifulSoup(resp.text[:120_000], "html.parser")
            for link in soup.find_all("link", attrs={"type": re.compile(r"application/(rss|atom)\+xml", re.I)}):
                href = link.get("href")
                if href and "comments" not in str(href).lower():
                    return "rss", urljoin(str(resp.url), str(href))
        except Exception:
            pass

        for suffix in ("/feed/", "/rss", "/feed", "/atom.xml"):
            cand = urljoin(url, suffix)
            try:
                r = client.get(cand)
                if r.status_code == 200 and ("<rss" in r.text[:2000] or "<feed" in r.text[:2000]):
                    return "rss", str(r.url)
            except Exception:
                continue

    return "manual_link", "暂未自动探测到 RSS，可手动补充或保留直达"


def main() -> None:
    parser = argparse.ArgumentParser(description="同步 Chrome 书签到 sources.json")
    parser.add_argument("--folder", default="创意审美设计", help="Chrome 书签文件夹名称")
    parser.add_argument("--apply", action="store_true", help="将新书签写入 sources.json")
    args = parser.parse_args()

    bookmarks = find_chrome_folder(args.folder)
    if not bookmarks:
        print(f"未在本地 Chrome 书签中找到文件夹「{args.folder}」")
        return

    cfg = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    existing_hosts = {urlparse(s["home_url"]).netloc.lower().replace("www.", "") for s in cfg["sources"]}
    existing_ids = {s["id"] for s in cfg["sources"]}

    added = []
    for bm in bookmarks:
        host = urlparse(bm["url"]).netloc.lower().replace("www.", "")
        if host in existing_hosts:
            continue
        stype, detail = probe_rss(bm["url"])
        sid = slugify(bm["name"], bm["url"])
        while sid in existing_ids:
            sid += "-2"
        existing_ids.add(sid)
        existing_hosts.add(host)

        entry: dict[str, str] = {
            "id": sid,
            "name": bm["name"].split("—")[0].split("|")[0].split(":")[0].strip()[:40] or host,
            "home_url": bm["url"],
            "type": stype,
            "default_category": "视觉艺术",
            "media_type": "article",
        }
        if stype == "rss":
            entry["feed_url"] = detail
        else:
            entry["note"] = detail
        added.append(entry)

    if not added:
        print(f"书签夹「{args.folder}」共 {len(bookmarks)} 项，已全部收录在 sources.json，无新增。")
        return

    print(f"发现 {len(added)} 个新书签：")
    for item in added:
        print(f"  + {item['name']} ({item['type']}) -> {item.get('feed_url') or item.get('home_url')}")

    if args.apply:
        cfg["sources"].extend(added)
        SOURCES_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已更新 {SOURCES_FILE}，git push 后云端自动生效。")
    else:
        print("\n当前仅预览，如需写入请加上 --apply 参数。")


if __name__ == "__main__":
    main()
