"""批量上下文翻译、客观中文摘要与单分类模块（含优雅降级）。"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import httpx

from src.config import DEFAULT_CATEGORIES

logger = logging.getLogger("creative_daily.enricher")

_EDITORIAL_PREFIX_RE = re.compile(
    r"^(?:摘要|内容摘要|中文摘要|简介|导读|编辑导读|推荐理由)\s*[:：]\s*"
)

SYSTEM_PROMPT_TEMPLATE = """你是一名专业的艺术、设计与影像内容编辑。请根据每条作品的英文标题、来源媒体、标签及正文片段，输出严格的 JSON 数组，不要输出任何额外说明或 Markdown 代码块之外的文字。

每条记录必须包含以下 4 个字段：
- "id": 原样返回输入的 id
- "title_zh": 自然、贴合艺术设计语感的中文标题（人名、品牌名、作品原名按行业习惯保留或音译，不要生硬机翻；如果原标题本身已是中文，则直接保留原中文标题，不要改写成英文）
- "category": 必须严格从以下 5 个分类中选唯一最贴切的 1 个：{categories}
- "summary_zh": 1～2 句纯客观中文内容摘要（约 40～75 字），只陈述作品、文章或短片本身讲了什么（主题、人物、媒介、画面或故事）。

严格约束：
1. 绝对不要写导读、推荐语或主观评价。严禁出现“值得一看”“推荐理由”“亮点在于”“不容错过”“极具启发”“适合参考”“这篇文章带你”“令人惊艳”等营销或评价措辞。
2. 如果正文片段信息较少，只据实概括已知信息，不要编造未出现的细节。
3. 必须返回合法 JSON 数组，元素个数与输入一致。"""


def _resolve_providers() -> list[dict[str, str]]:
    """按优先级解析可用的 OpenAI 兼容模型配置。"""
    providers: list[dict[str, str]] = []

    def add(key_env: str, base_env: str, model_env: str, default_base: str, default_model: str) -> None:
        api_key = os.getenv(key_env, "").strip()
        if not api_key:
            return
        base_url = (os.getenv(base_env) or default_base).strip().rstrip("/")
        model = (os.getenv(model_env) or default_model).strip()
        providers.append({"name": key_env, "api_key": api_key, "base_url": base_url, "model": model})

    add("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "https://api.openai.com/v1", "gpt-4o-mini")
    add(
        "LLM_FALLBACK_API_KEY",
        "LLM_FALLBACK_BASE_URL",
        "LLM_FALLBACK_MODEL",
        "https://api.openai.com/v1",
        "gpt-4o-mini",
    )
    # 兼容复用已有环境变量（如有）
    add("YUYU_API_KEY", "YUYU_BASE_URL", "YUYU_MODEL", "https://app.yylx.io/v1", "gpt-5.4-mini")
    add("LIAOBOTS_API_KEY", "LIAOBOTS_BASE_URL", "LIAOBOTS_MODEL", "https://ai.liaobots.work/v1", "gpt-5.4-mini")
    return providers


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("[")
    end = raw.rfind("]")
    if start != -1 and end != -1 and end > start:
        raw = raw[start : end + 1]
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise ValueError("LLM 返回不是 JSON 数组")
    return [x for x in parsed if isinstance(x, dict)]


def _sanitize_summary(text: str, fallback: str = "") -> str:
    s = re.sub(r"\s+", " ", (text or "").strip())
    s = _EDITORIAL_PREFIX_RE.sub("", s).strip()
    if not s:
        s = fallback
    if len(s) > 120:
        s = s[:118].rstrip("，、； ") + "…"
    return s


def _fallback_enrich_one(item: dict[str, Any], valid_categories: list[str]) -> dict[str, Any]:
    default_cat = item.get("default_category") or valid_categories[0]
    if default_cat not in valid_categories:
        default_cat = valid_categories[0]
    raw_sum = (item.get("raw_summary") or "").strip()
    if len(raw_sum) > 110:
        raw_sum = raw_sum[:108].rstrip() + "…"
    return {
        "title_zh": item.get("title_en", ""),
        "category": default_cat,
        "summary_zh": raw_sum,
    }


async def _call_provider_batch(
    client: httpx.AsyncClient,
    provider: dict[str, str],
    batch: list[dict[str, Any]],
    categories: list[str],
) -> dict[str, dict[str, Any]]:
    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(categories="、".join(categories))
    payload_items = [
        {
            "id": it["id"],
            "source": it["source_name"],
            "media_type": it["media_type"],
            "title_en": it["title_en"],
            "tags": it.get("raw_tags", []),
            "excerpt": it.get("raw_summary", "")[:420],
        }
        for it in batch
    ]

    model = provider["model"]
    base_url = provider["base_url"]
    use_completion_tokens = (
        "yylx.io" in base_url
        or "liaobots" in base_url
        or model.startswith(("gpt-5", "o1", "o3", "o4"))
    )
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(payload_items, ensure_ascii=False)},
        ],
        "temperature": 0.3,
    }
    if use_completion_tokens:
        body["max_completion_tokens"] = 2800
    else:
        body["max_tokens"] = 2800

    resp = await client.post(
        f"{base_url}/chat/completions",
        headers={
            "Authorization": f"Bearer {provider['api_key']}",
            "Content-Type": "application/json",
        },
        json=body,
        timeout=45.0,
    )
    resp.raise_for_status()
    # 直接解析响应文本，兼容部分网关返回 text/event-stream content-type 的情况
    data = json.loads(resp.text)
    content = data["choices"][0]["message"]["content"]
    arr = _extract_json_array(content)
    return {str(obj.get("id")): obj for obj in arr if obj.get("id")}


async def enrich_items(
    items: list[dict[str, Any]],
    *,
    categories: list[str] | None = None,
    batch_size: int = 12,
    skip_llm: bool = False,
) -> list[dict[str, Any]]:
    """批量补齐 title_zh、category、summary_zh，并清理临时抓取上下文。"""
    valid_cats = list(categories or DEFAULT_CATEGORIES)
    providers = [] if skip_llm else _resolve_providers()

    enriched_map: dict[str, dict[str, Any]] = {}
    if providers and items:
        async with httpx.AsyncClient() as client:
            for i in range(0, len(items), batch_size):
                batch = items[i : i + batch_size]
                batch_ok = False
                for provider in providers:
                    try:
                        res = await _call_provider_batch(client, provider, batch, valid_cats)
                        enriched_map.update(res)
                        batch_ok = True
                        logger.info(
                            "批量翻译与摘要成功 (%s, %d 条)",
                            provider["model"],
                            len(res),
                        )
                        break
                    except Exception as exc:
                        logger.warning(
                            "模型 %s (%s) 调用失败，尝试下一个: %s",
                            provider["name"],
                            provider["model"],
                            exc,
                        )
                if not batch_ok:
                    logger.warning("本批次所有模型均失败，自动降级为原标题与默认分类")
    elif not skip_llm and items:
        logger.info("未配置 LLM_API_KEY，自动降级为原标题、原文摘要与站点默认分类")

    cleaned_items: list[dict[str, Any]] = []
    for it in items:
        fb = _fallback_enrich_one(it, valid_cats)
        llm_out = enriched_map.get(it["id"], {})

        title_zh = str(llm_out.get("title_zh") or "").strip() or fb["title_zh"]
        cat = str(llm_out.get("category") or "").strip()
        if cat not in valid_cats:
            cat = fb["category"]
        summary_zh = _sanitize_summary(str(llm_out.get("summary_zh") or ""), fallback=fb["summary_zh"])

        cleaned_items.append(
            {
                "id": it["id"],
                "url": it["url"],
                "title_zh": title_zh,
                "title_en": it["title_en"],
                "summary_zh": summary_zh,
                "category": cat,
                "source_id": it["source_id"],
                "source_name": it["source_name"],
                "media_type": it.get("media_type", "article"),
                "published_at": it.get("published_at", ""),
                "thumb_path": it.get("thumb_path", ""),
                "cover_url": it.get("cover_url", ""),
            }
        )
    return cleaned_items
