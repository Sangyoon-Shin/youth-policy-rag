"""정책 Q&A: 사전 점검 → 수집 보장 → 그래프(retrieve → generate)"""
from __future__ import annotations

import time
from typing import Callable

from core import log
from rag.citations import to_citation
from rag.collect_pipeline import ensure_collected
from rag.graph import run
from services.guards import require_policy

logger = log.get(__name__)

NOTICE_NO_DOCS = "관련 문서를 찾지 못했습니다. 정책 정보만으로 답변합니다."
NOTICE_NO_CITATION = "이 답변에는 인용된 근거가 없습니다. 주관기관 공고를 확인하세요."
NOTICE_COLLECT_FAILED = "외부 문서 일부를 가져오지 못했습니다. 수집된 문서와 정책 정보로 답변합니다."


def collect_summary(c: dict) -> dict:
    """화면에 보여줄 수집 결과. 프롬프트·키는 담지 않는다."""
    return {
        "cached": c["cached"], "queries": c["queries"], "new_queries": c["new_queries"],
        "selected": c["selected"], "dropped": c["dropped"], "forced": c["forced"],
        "indexed_chunks": c["indexed_chunks"], "doc_titles": c["doc_titles"], "candidates": c.get("candidates", 0),
    }


def ask(policy_id: str, question: str, progress: Callable[[str], None] | None = None,
        options: dict | None = None) -> dict:
    emit = progress or (lambda m: None)
    policy = require_policy(policy_id)
    t0 = time.perf_counter()
    notices: list[str] = []

    try:
        collected = ensure_collected(policy, question, emit)
        if collected["errors"]:
            notices.append(NOTICE_COLLECT_FAILED)
    except Exception:
        logger.exception("[%s] 수집 단계 실패", policy_id)
        collected = {"cached": False, "queries": [], "new_queries": [], "selected": [], "dropped": [],
                     "forced": [], "indexed_chunks": 0, "doc_titles": [], "errors": ["collect"]}
        notices.append(NOTICE_COLLECT_FAILED)
    t1 = time.perf_counter()

    emit("근거 검색 중")
    emit("답변 생성 중")
    state = run(policy_id, question, options)
    t2 = time.perf_counter()

    evidence = state["evidence"]
    if not any(e["source_type"] != "policy_meta" for e in evidence):
        notices.append(NOTICE_NO_DOCS)
    if state["no_citation"]:
        notices.append(NOTICE_NO_CITATION)
    cited = set(state["cited"])
    logger.info("[%s] Q&A 완료: 수집 %.1fs / 생성 %.1fs / 인용 %s", policy_id, t1 - t0, t2 - t1, sorted(cited))
    return {
        "policy_id": policy_id,
        "answer": state["answer"],
        "citations": [to_citation(e) for e in evidence if e["n"] in cited],
        "evidence_count": len(evidence),
        "no_citation": state["no_citation"],
        "notices": notices,
        "collect": collect_summary(collected),
        "timing": {"collect_sec": round(t1 - t0, 2), "generate_sec": round(t2 - t1, 2)},
    }
