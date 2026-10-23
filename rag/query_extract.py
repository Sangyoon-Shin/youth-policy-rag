"""프롬프트 1 — 검색어 추출. 정책명은 LLM 결과와 무관하게 항상 맨 앞에 넣는다.

반환 목록에는 일반 검색어(위키백과·정부24 검색용)와 'namu:제도명'(나무위키 같은 제목 문서용)이 함께 들어간다.
나무위키 대상: ① 전국 단위 정책의 정책명 ② 질문에 정식 이름이 그대로 나온 제도 (프롬프트 1 의 programs)
"""
from __future__ import annotations

from core import config
from data_prep import regions
from data_prep.models import Policy
from data_prep.source_rules import strip_region_suffix
from rag import prompts
from rag.llm_json import call_json

NAMU_PREFIX = "namu:"


def is_namu(q: str) -> bool:
    return q.startswith(NAMU_PREFIX)


def namu_title(q: str) -> str:
    return q[len(NAMU_PREFIX):]


def _valid(d) -> bool:
    return isinstance(d, dict) and isinstance(d.get("queries"), list)


def extract_queries(policy: Policy, question: str) -> list[str]:
    max_q = int(config.get("collect.max_queries", 4))
    data = call_json(
        prompts.QUERY_EXTRACT_SYSTEM.format(max_queries=max_q),
        prompts.QUERY_EXTRACT_USER.format(policy_summary=policy.summary(), question=question),
        default={"queries": [], "programs": []}, validate=_valid, tag="query_extract",
    )
    name = strip_region_suffix(policy.search_name())   # '(성북구)', '2026년' 같은 꼬리표 제거
    queries = [name]
    seen = {name.replace(" ", "")}
    for q in data["queries"]:
        q = str(q).strip()
        key = q.replace(" ", "")
        if q and key not in seen:
            seen.add(key)
            queries.append(q)
    queries = queries[: max_q + 1]   # 정책명 + LLM 검색어 최대 max_queries 개

    if "namu" in config.get("collect.sources", []):
        programs = [name] if regions.is_national(policy.region_codes) else []
        # 질문에 글자 그대로 나온 이름만 인정한다 (LLM 이 지어낸 이름 방지)
        compact_q = question.replace(" ", "")
        programs += [str(p).strip() for p in (data.get("programs") or [])[:2]
                     if str(p).strip() and str(p).replace(" ", "") in compact_q]
        seen_p: set[str] = set()
        for p in programs:
            if p.replace(" ", "") not in seen_p:
                seen_p.add(p.replace(" ", ""))
                queries.append(NAMU_PREFIX + p)
    return queries
