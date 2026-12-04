"""조건 기반 정책 탐색

1. LLM 으로 자연어 조건 파싱
2. policy_meta where 필터 (나이 범위, 마감 제외, 대분류) + 유사도 검색 candidate_k 건
3. 파이썬 후처리: 지역·취업상태 코드 필터
4. LLM 이 조건에 맞는 정책만 선별 + 이유 한 줄
5. LLM 결과를 코드로 다시 검증 (하드 조건 위반 제거) → 최대 max_results
"""
from __future__ import annotations

import json
from typing import Callable

from core import config, log
from data_prep import filters, regions, youth_mapping as ym
from data_prep.index_text import age_label
from data_prep.loaders import today_int
from rag import prompts
from rag.llm_json import call_json
from services import catalog, topics
from services.guards import require_ready
from store import chroma_store as cs

logger = log.get(__name__)


def parse_conditions(query: str) -> dict:
    data = call_json(prompts.PARSE_CONDITIONS_SYSTEM, query, default={}, validate=lambda d: isinstance(d, dict),
                     tag="parse_conditions")
    cond = filters.normalize_conditions(data)
    cond["keywords"] = [str(k) for k in (data.get("keywords") or []) if k]
    return cond


def explore(query: str, progress: Callable[[str], None] | None = None, topic: str | None = None) -> dict:
    emit = progress or (lambda m: None)
    require_ready()
    today = today_int()

    emit("조건 해석 중")
    cond = parse_conditions(query)
    # 홈에서 카테고리를 골랐으면 분야를 그것으로 확정한다 (검색어에도 반영)
    topic_category, topic_words = topics.search_hint(topic)
    if topic_category:
        cond["category"] = topic_category

    emit("후보 정책 검색 중")
    k = int(config.get("explore.candidate_k", 30))
    where = filters.build_where(cond, today)
    # 분야는 하드 필터가 아니라 검색어로 반영한다 (LLM 의 분야 추정이 틀려도 후보가 사라지지 않게)
    search_text = " ".join([query, topic_words, cond.get("category") or ""] + cond["keywords"])
    hits = cs.vectorstore(cs.META).similarity_search(search_text, k=k, filter=where)

    candidates, removed = [], 0
    for d in hits:
        if filters.violations(d.metadata, cond, today):
            removed += 1
            continue
        candidates.append(d)
    logger.info("탐색 조건=%s 후보 %d (후처리 제외 %d)", cond, len(candidates), removed)

    results = []
    if candidates:
        emit("조건에 맞는 정책 선별 중")
        listing = []
        for d in candidates:
            p = catalog.get(d.metadata["policy_id"])
            if not p:
                continue
            listing.append(f"- policy_id: {p.policy_id} | {p.name} | 분야: {p.category_l}>{p.category_m} | "
                           f"연령: {age_label(p)} | 지역: {regions.region_label(p.region_codes)} | "
                           f"취업상태: {ym.labels(p.job_codes, ym.JOB)} | 지원:{p.support_content[:120]} | 설명: {p.description[:120]}")
        data = call_json(
            prompts.EXPLORE_SELECT_SYSTEM,
            prompts.EXPLORE_SELECT_USER.format(query=query + (f" (관심 분야: {topic_words.split()[0]})" if topic_words else ""), conditions=json.dumps(cond, ensure_ascii=False),
                                               candidates="\n".join(listing)),
            default={"matches": []},
            validate=lambda d: isinstance(d, dict) and isinstance(d.get("matches"), list),
            tag="explore_select",
        )
        by_id = {d.metadata["policy_id"]: d for d in candidates}
        for m in data["matches"]:
            pid = str(m.get("policy_id", "")) if isinstance(m, dict) else ""
            d = by_id.get(pid)
            if not d or any(r["policy_id"] == pid for r in results):
                continue
            # 5. LLM 결과 재검증 — 하드 조건 위반은 LLM 이 골라도 버린다
            if filters.violations(d.metadata, cond, today):
                logger.warning("LLM 이 조건 위반 정책을 골라 제거: %s", pid)
                continue
            p = catalog.get(pid)
            results.append({**catalog.brief(p), "reason": str(m.get("reason", ""))[:120]})
            if len(results) >= int(config.get("explore.max_results", 8)):
                break

    shown = {k: v for k, v in cond.items() if v not in (None, [], "")}
    return {"conditions": shown, "results": results, "candidate_count": len(candidates),
            "notice": None if results else "조건에 맞는 정책을 찾지 못했습니다. 조건을 바꿔 다시 검색해 보세요."}
