"""링크 따라가기 — 정책 신청사이트·참고사이트에서 시작해, 질문에 필요한 링크를 LLM 이 골라 따라간다.

사이트마다 구조가 달라('신청방법 → 신청 사이트 → 공고 상세', '탭 ttab1=0~3' …) 규칙으로 다 맞출 수 없으므로
페이지의 링크 글자 목록을 LLM 에 보여 주고 다음에 열 링크를 고르게 한다.

- 시작: 정책의 신청 사이트(aplyUrlAddr) + 참고사이트 1·2
- 단계마다 LLM 1회(답변 모델과 같은 저렴한 모델), 최대 collect.browse.max_depth 단계 · max_pages 페이지
- 공공기관 도메인·robots.txt·1초 간격 규칙은 collectors/webpage.py 그대로
- 같은 (정책, 질문)은 다시 탐색하지 않는다 (수집 캐시에 'browse:질문' 으로 기록 — rag/collect_pipeline.py)
"""
from __future__ import annotations

from typing import Callable

from collectors import webpage
from core import config, log
from data_prep.models import Policy
from rag import prompts
from rag.llm_json import call_json

logger = log.get(__name__)


def start_urls(policy: Policy) -> list[str]:
    urls = []
    for u in [policy.apply_url, *policy.ref_urls]:
        u = (u or "").strip()
        if u.startswith("http") and u not in urls and webpage.allowed_domain(u):
            urls.append(u)
    return urls


def _fetch(url: str) -> dict | None:
    try:
        return webpage.fetch_page(url)
    except Exception as e:          # 접속 실패·차단은 그 페이지만 건너뛴다
        logger.info("페이지 실패 %s: %s", url, e)
        return None


def _pick(policy: Policy, question: str, pages: list[dict], links: list[tuple[str, str]], max_open: int) -> tuple[list[int], str]:
    read = "\n\n".join(f"- {pg['title'][:40]} ({pg['url']})\n{pg['text'][:700]}" for pg in pages)
    listing = "\n".join(f"[{i}] {label} — {u.split('//', 1)[-1][:90]}" for i, (u, label) in enumerate(links, 1))
    data = call_json(
        prompts.BROWSE_SELECT_SYSTEM.format(max_open=max_open),
        prompts.BROWSE_SELECT_USER.format(policy_summary=policy.summary(), question=question, pages=read, links=listing),
        default={"enough": True, "open": []},
        validate=lambda d: isinstance(d, dict) and isinstance(d.get("open", []), list),
        tag="browse_select",
    )
    if data.get("enough"):
        return [], ""
    picks = []
    for n in data.get("open", []):
        try:
            n = int(n)
        except (TypeError, ValueError):
            continue
        if 1 <= n <= len(links) and n not in picks:
            picks.append(n)
    return picks[:max_open], str(data.get("why") or "")[:60]


def browse(policy: Policy, question: str, emit: Callable[[str], None]) -> list[dict]:
    """→ 읽은 페이지 [{url, title, text, links, depth, why}]"""
    c = config.get("collect.browse") or {}
    max_pages, max_depth = int(c.get("max_pages", 4)), int(c.get("max_depth", 2))
    max_links, max_open = int(c.get("links_per_step", 40)), int(c.get("open_per_step", 2))

    frontier = {u: "정책 신청·참고 사이트" for u in start_urls(policy)}
    visited: set[str] = set()
    pages: list[dict] = []
    for depth in range(max_depth + 1):
        new_pages = []
        for url, why in frontier.items():
            if len(pages) >= max_pages or url in visited:
                continue
            visited.add(url)
            emit(f"링크 따라가는 중 ({len(pages) + 1}/{max_pages})")
            page = _fetch(url)
            if page:
                page.update(depth=depth, why=why)
                pages.append(page)
                new_pages.append(page)
        if depth == max_depth or len(pages) >= max_pages or not new_pages:
            break

        links: list[tuple[str, str]] = []
        for pg in new_pages:
            for u, label in pg["links"]:
                if u not in visited and label and all(u != x for x, _ in links):
                    links.append((u, label))
        if not links:
            break
        links = links[:max_links]
        picks, why = _pick(policy, question, pages, links, max_open)
        logger.info("[%s] 링크 선택(단계 %d): %s %s", policy.policy_id, depth + 1, [links[n - 1][1] for n in picks], why)
        if not picks:
            break
        frontier = {links[n - 1][0]: f"'{links[n - 1][1]}' 링크" + (f" — {why}" if why else "") for n in picks}
    return pages
