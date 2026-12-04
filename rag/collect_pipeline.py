"""수집 파이프라인

검색어 추출 → 캐시 확인 → 후보 검색 → 선별 → 본문 수집 → 청킹·색인
그래프 실행 전에 ensure_collected() 를 부른다.
"""
from __future__ import annotations

from typing import Callable

from collectors import cache, gov24, namuwiki, pdf_loader, webpage, wikipedia
from core import config, log
from data_prep.models import Policy
from rag import link_browse
from rag.candidate_select import select
from rag.query_extract import extract_queries, is_namu, namu_title
from store.indexer import index_docs

logger = log.get(__name__)
Progress = Callable[[str], None]

SOURCES = {"wiki": wikipedia, "gov24": gov24}   # 검색 → 선별을 거치는 출처 (나무위키는 제목 일치로만 받는다)


def _enabled_sources() -> list[str]:
    names = config.get("collect.sources", ["wiki"])
    return [n for n in names if n in SOURCES and (n != "gov24" or gov24.available())]


def _collect_pdfs(policy: Policy, known: dict) -> list[dict]:
    docs = [d for d in pdf_loader.load_for_policy(policy.policy_id) if d["doc_id"] not in known]
    for d in docs:
        d["collected_at"] = cache.now()
        cache.save_doc(d)
        cache.record_doc(policy.policy_id, d)
    return docs


def _collect_ref_sites(policy: Policy, question: str, emit: Progress, result: dict) -> list[dict]:
    """정책 신청사이트·참고사이트에서 시작해 질문에 필요한 링크를 LLM 이 골라 따라간다 (rag/link_browse.py).
    같은 (정책, 질문)은 한 번만 탐색한다 — 'browse:질문' 을 수집 완료 검색어로 기록."""
    if "web" not in config.get("collect.sources", []) or not link_browse.start_urls(policy):
        return []
    key = "browse:" + question
    if cache.normalize_query(key) in cache.cached_queries(policy.policy_id):
        return []
    known = cache.policy_docs(policy.policy_id)
    docs, seen_text = [], set()
    try:
        pages = link_browse.browse(policy, question, emit)
    except Exception as e:          # 일시 오류는 기록하지 않아 다음 질문 때 다시 시도
        logger.warning("[%s] 링크 따라가기 실패: %s", policy.policy_id, e)
        return []
    for pg in pages:
        h = hash(pg["text"])
        if len(pg["text"]) < 300 or h in seen_text:      # 빈 페이지(자바스크립트 전용·로그인)·같은 내용은 버린다
            continue
        seen_text.add(h)
        d = webpage.to_doc(pg, policy.name)
        if d["doc_id"] in known:
            continue
        d["collected_at"] = cache.now()
        cache.save_doc(d)
        docs.append(d)
        result["selected"].append({"id": d["doc_id"], "title": d["title"], "source_label": d["source_label"],
                                   "org": "", "org_type": "", "snippet": d["text"][:200], "reason": pg["why"]})
        result["forced"].append(d["doc_id"])
    if docs:
        emit("색인 중")
        result["indexed_chunks"] += index_docs(policy, docs)
        for d in docs:
            cache.record_doc(policy.policy_id, d)
    cache.mark_queries(policy.policy_id, [key], [d["doc_id"] for d in docs])
    return docs


def ensure_collected(policy: Policy, question: str, progress: Progress | None = None) -> dict:
    emit = progress or (lambda m: None)
    pid = policy.policy_id
    result = {"queries": [], "new_queries": [], "cached": False, "selected": [], "dropped": [],
              "forced": [], "indexed_chunks": 0, "errors": [], "doc_titles": []}

    emit("검색어 추출 중")
    queries = cache.question_queries(pid, question)
    if queries is None:
        queries = extract_queries(policy, question)
        cache.save_question_queries(pid, question, queries)
        logger.info("[%s] 검색어(프롬프트1): %s", pid, queries)
    else:
        logger.info("[%s] 같은 질문의 검색어 재사용: %s", pid, queries)
    result["queries"] = queries

    done = cache.cached_queries(pid)
    new = [q for q in queries if cache.normalize_query(q) not in done]
    result["new_queries"] = new
    known_docs = cache.policy_docs(pid)

    # 심화: 공고문 PDF 는 정책 단위로 한 번만 색인
    pdf_docs = _collect_pdfs(policy, known_docs)
    if pdf_docs:
        emit(f"공고문 PDF {len(pdf_docs)}쪽 색인 중")
        result["indexed_chunks"] += index_docs(policy, pdf_docs)

    ref_docs = _collect_ref_sites(policy, question, emit, result)
    if ref_docs:
        known_docs = cache.policy_docs(pid)

    if not new:
        result["cached"] = not ref_docs
        result["doc_titles"] = sorted({d["title"] for d in cache.policy_docs(pid).values()})
        emit(f"이미 수집된 문서 {len(known_docs)}건 사용")
        logger.info("[%s] 모든 검색어가 캐시에 있음 — 수집 생략", pid)
        return result

    emit("문서 후보 검색 중")
    per_query = int(config.get("collect.max_candidates_per_query", 5))
    candidates: dict[str, dict] = {}
    for q in [q for q in new if not is_namu(q)]:
        for name in _enabled_sources():
            try:
                for c in SOURCES[name].search(q, per_query):
                    candidates.setdefault(c["id"], c)
            except Exception as e:
                logger.warning("[%s] %s 검색 실패 q=%s: %s", pid, name, q, e)
                result["errors"].append(f"{name} 검색 실패")
    fresh = [c for c in candidates.values() if c["id"] not in known_docs]

    emit("문서 선별 중")
    sel = select(policy, question, fresh)
    result["forced"] += sel["forced"]
    result["selected"] += [{"id": c["id"], "title": c["title"], "source_label": c["source_label"],
                           "org": c.get("org", ""), "org_type": c.get("org_type", ""), "snippet": c.get("snippet", "")[:200],
                           "reason": sel["reasons"].get(c["id"], "")} for c in sel["selected"]]
    result["dropped"] = [{"id": c["id"], "title": c["title"], "source_label": c["source_label"],
                          "org": c.get("org", ""), "drop_reason": sel.get("drop_reasons", {}).get(c["id"], "")}
                         for c in sel["dropped"]]
    result["candidates"] = len(candidates)

    # 나무위키: 정책명(전국 정책)·질문에 이름이 그대로 나온 제도와 제목이 같은 문서만. 선별 없이 포함한다
    namu_docs = []
    for q in [q for q in new if is_namu(q)]:
        emit(f"나무위키 '{namu_title(q)}' 확인 중")
        try:
            d = namuwiki.fetch_title(namu_title(q), query=q)
        except Exception as e:
            logger.warning("[%s] 나무위키 수집 실패 %s: %s", pid, q, e)
            result["errors"].append("나무위키 수집 실패")
            continue
        if d and d["doc_id"] not in known_docs and all(x["doc_id"] != d["doc_id"] for x in namu_docs):
            namu_docs.append(d)
            result["forced"].append(d["doc_id"])
            result["selected"].append({"id": d["doc_id"], "title": d["title"], "source_label": d["source_label"],
                                       "org": "", "org_type": "", "snippet": d["text"][:200],
                                       "reason": "정책명·질문에 나온 제도와 제목이 같은 문서"})

    docs = []
    total = len(sel["selected"])
    for i, c in enumerate(sel["selected"], start=1):
        emit(f"문서 수집 중 ({i}/{total})")
        try:
            doc = SOURCES[c["source_type"]].fetch(c)
        except Exception as e:
            logger.warning("[%s] 본문 수집 실패 %s: %s", pid, c["id"], e)
            result["errors"].append(f"{c['source_label']} 본문 수집 실패")
            continue
        if doc:
            doc["collected_at"] = cache.now()
            cache.save_doc(doc)
            docs.append(doc)

    for d in namu_docs:
        d["collected_at"] = cache.now()
        cache.save_doc(d)
        docs.append(d)

    if docs:
        emit("색인 중")
        result["indexed_chunks"] += index_docs(policy, docs)
        for d in docs:
            cache.record_doc(pid, d)

    # 오류 없이 끝난 검색어만 '수집 완료'로 기록 → 실패한 건 다음 질문 때 다시 시도
    if not result["errors"]:
        cache.mark_queries(pid, new, [d["doc_id"] for d in docs])

    result["doc_titles"] = sorted({d["title"] for d in cache.policy_docs(pid).values()})
    cache.append_log({
        "policy_id": pid, "question": question, "queries": queries, "new_queries": new,
        "candidates": len(candidates), "selected": result["selected"], "dropped": result["dropped"],
        "forced": result["forced"], "indexed_chunks": result["indexed_chunks"], "errors": result["errors"],
    })
    logger.info("[%s] 선별 %d / 버림 %d / 강제포함 %s / 청크 %d", pid, len(result["selected"]),
                len(result["dropped"]), result["forced"], result["indexed_chunks"])
    return result
