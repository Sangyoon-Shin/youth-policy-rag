"""나무위키 수집 (CC BY-NC-SA 2.0 KR — 비영리·출처 표시·동일조건)

검색은 하지 않는다. 질문이나 정책에서 '국민취업지원제도'처럼 제도 이름을 정확히 언급했을 때만
같은 제목의 문서(/w/제목)를 받는다. robots.txt 가 /w/ 경로를 허용하고, 호출은 core.http 를 거친다(UA·간격·재시도).
나무위키는 이용자가 편집하는 문서라, 답변 프롬프트에서 정책 공식 정보와 다르면 공식 정보를 우선하게 한다.
"""
from __future__ import annotations

import hashlib
import html
import re
from urllib.parse import quote

from core import http, log

logger = log.get(__name__)

BASE = "https://namu.wiki/w/"
SOURCE_TYPE, SOURCE_LABEL = "namu", "나무위키"

_BLOCK = re.compile(r"</?(?:div|p|br|h[1-6]|li|ul|ol|table|tr|td|th|blockquote|dd|dt|dl)\b[^>]*>", re.I)
_END_MARK = "이 저작물은"


def page_url(title: str) -> str:
    return BASE + quote(title)


def doc_id(title: str) -> str:
    return "namu-" + hashlib.sha1(title.encode("utf-8")).hexdigest()[:12]


def extract_text(raw: str) -> tuple[str, str]:
    """HTML → (문서 제목, 본문). 본문은 첫 '[편집]' 제목부터 라이선스 문구 전까지."""
    title_m = re.search(r"<title>(.*?)</title>", raw, re.S)
    title = html.unescape(title_m.group(1)).replace(" - 나무위키", "").strip() if title_m else ""
    s = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", "", raw, flags=re.S | re.I)
    s = _BLOCK.sub("\n", s)
    s = re.sub(r"<[^>]+>", "", s)            # 링크·굵게 같은 인라인 태그는 글자만 남긴다
    s = html.unescape(s).replace("​", "")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.split("\n")]
    lines = [ln for ln in lines if ln]

    start = next((i for i, ln in enumerate(lines) if ln.endswith("[편집]")), None)
    if start is None:
        return title, ""
    end = next((i for i in range(start, len(lines)) if lines[i].startswith(_END_MARK)), len(lines))
    body = []
    for ln in lines[start:end]:
        if ln.endswith("[편집]"):                      # '1. 개요[편집]' → '## 1. 개요'
            body.append("\n## " + re.sub(r"\[\d+\]", "", ln[:-4]).strip())
            continue
        body.append(re.sub(r"\[\d+\]", "", ln))       # 각주 번호 표시는 지운다
    return title, "\n".join(body).strip()


def fetch_title(title: str, query: str = "") -> dict | None:
    """제목이 정확히 일치하는 문서. 없으면 None."""
    try:
        raw = http.get_text(page_url(title))
    except http.HttpError as e:
        if e.status == 404:
            logger.info("나무위키 문서 없음: %s", title)
            return None
        raise
    real_title, text = extract_text(raw)
    if len(text) < 200:                                # 빈 문서·분류 문서
        return None
    real_title = real_title or title
    return {
        "doc_id": doc_id(real_title),
        "source_type": SOURCE_TYPE,
        "source_label": SOURCE_LABEL,
        "title": real_title,
        "url": page_url(real_title),
        "text": text,
        "query": query or title,
    }
