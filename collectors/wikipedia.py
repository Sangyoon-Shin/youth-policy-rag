"""한국어 위키백과 수집 (CC BY-SA 4.0)

검색은 제목·요약만, 본문은 선별된 문서만 받는다. 모든 호출은 core.http 를 거친다(UA·간격·재시도).
"""
from __future__ import annotations

import html
import re

from core import http

API_URL = "https://ko.wikipedia.org/w/api.php"
SOURCE_TYPE, SOURCE_LABEL = "wiki", "위키백과"


def page_url(pageid: int | str) -> str:
    return f"https://ko.wikipedia.org/?curid={pageid}"


def search(query: str, limit: int = 5) -> list[dict]:
    data = http.get_json(API_URL, {
        "action": "query", "list": "search", "srsearch": query, "srlimit": limit,
        "format": "json", "formatversion": 2,
    })
    out = []
    for item in data.get("query", {}).get("search", []):
        out.append({
            "id": f"wiki-{item['pageid']}",
            "source_type": SOURCE_TYPE,
            "source_label": SOURCE_LABEL,
            "title": item["title"],
            "snippet": html.unescape(re.sub(r"<[^>]+>", "", item.get("snippet", ""))),
            "url": page_url(item["pageid"]),
            "query": query,
            "ref": item["pageid"],
        })
    return out


def fetch(candidate: dict) -> dict | None:
    pageid = candidate["ref"]
    data = http.get_json(API_URL, {
        "action": "query", "prop": "extracts", "explaintext": 1, "pageids": pageid,
        "format": "json", "formatversion": 2,
    })
    pages = data.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing"):
        return None
    page = pages[0]
    text = (page.get("extract") or "").strip()
    # 각주·외부 링크 같은 꼬리 섹션은 근거로 쓸모가 적어 잘라낸다
    text = re.split(r"\n=+ (?:각주|같이 보기|외부 링크|참고 문헌) =+\n", text)[0].strip()
    if not text:
        return None
    return {
        "doc_id": candidate["id"],
        "source_type": SOURCE_TYPE,
        "source_label": SOURCE_LABEL,
        "title": page.get("title", candidate["title"]),
        "url": page_url(pageid),
        "text": text,
        "query": candidate.get("query", ""),
    }
