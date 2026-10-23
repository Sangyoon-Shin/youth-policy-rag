"""근거 검색 및 병합

1. policy_meta 의 선택 정책 청크를 검색 없이 ID 로 조회 → 항상 [근거 1]
2. policy_docs 에서 where={policy_id} 로 범위를 좁혀 질문 유사도 검색 (similarity | mmr)
3. 병합 → chunk_id 중복 제거 + 본문 앞부분 해시로 근사 중복 제거
4. 근거 번호와 출처 유형 라벨 부여
"""
from __future__ import annotations

import hashlib
import re

from core import config, log
from store import chroma_store as cs

logger = log.get(__name__)


def _prefix_hash(text: str) -> str:
    n = int(config.get("retrieval.near_dup_prefix_chars", 200))
    body = text.split("\n", 1)[-1]          # '문서: 제목' 머리줄은 빼고 본문으로 비교
    return hashlib.md5(re.sub(r"\s+", " ", body)[:n].encode("utf-8")).hexdigest()


def search_docs(policy_id: str, question: str, top_k: int, search_type: str) -> list[tuple[str, str, dict]]:
    """→ [(chunk_id, text, metadata)]"""
    if cs.raw(cs.DOCS).count() == 0:
        return []
    vs = cs.vectorstore(cs.DOCS)
    where = {"policy_id": policy_id}
    if search_type == "mmr":
        docs = vs.max_marginal_relevance_search(
            question, k=int(config.get("retrieval.mmr_k", top_k)),
            fetch_k=int(config.get("retrieval.mmr_fetch_k", 30)),
            lambda_mult=float(config.get("retrieval.mmr_lambda", 0.5)), filter=where)
    else:
        docs = vs.similarity_search(question, k=top_k, filter=where)
    return [(d.id or "", d.page_content, d.metadata) for d in docs]


def expand_neighbors(hits: list[tuple[str, str, dict]], window: int) -> list[tuple[str, str, dict]]:
    """작은 청크로 찾고, 같은 문서의 앞뒤 청크(seq±window)를 붙여 한 근거로 돌려준다.
    작은 청크가 '단, ~는 제외' 같은 뒷문장을 놓치는 문제를 줄이기 위한 실험 옵션 (retrieval.neighbor_window)."""
    out, covered = [], set()
    for cid, text, m in hits:
        if cid in covered:
            continue
        pid, doc_id, seq = m.get("policy_id", ""), m.get("doc_id", ""), int(m.get("chunk_seq", 0))
        ids = [f"{pid}:{doc_id}:{s}" for s in range(max(0, seq - window), seq + window + 1)]
        got = cs.raw(cs.DOCS).get(ids=ids, include=["documents", "metadatas"])
        parts = sorted(zip(got["ids"], got["documents"], got["metadatas"]), key=lambda x: x[2].get("chunk_seq", 0))
        if not parts:
            out.append((cid, text, m))
            continue
        covered.update(i for i, _, _ in parts)
        head = parts[0][1].split("\n", 1)[0]                         # '문서: 제목' 머리줄은 한 번만
        body = "\n".join(p[1].split("\n", 1)[-1] for p in parts)
        out.append((cid, f"{head}\n{body}", m))
    return out


def retrieve(policy_id: str, question: str, top_k: int | None = None, search_type: str | None = None) -> list[dict]:
    top_k = top_k or int(config.get("retrieval.top_k", 5))
    search_type = search_type or config.get("retrieval.search_type", "similarity")

    evidence: list[dict] = []
    seen_ids: set[str] = set()
    seen_hash: set[str] = set()

    meta = cs.get_meta(policy_id)
    if meta:
        m = meta["metadata"]
        evidence.append({
            "n": 1, "chunk_id": meta["id"], "text": meta["text"], "source_type": "policy_meta",
            "source_label": m.get("source_label", "온통청년 정책정보"), "title": m.get("name", ""),
            "url": m.get("source_url", ""), "page": None, "field": None,
        })
        seen_ids.add(meta["id"])

    hits = search_docs(policy_id, question, top_k, search_type)
    window = int(config.get("retrieval.neighbor_window", 0))
    if window > 0:
        hits = expand_neighbors(hits, window)
    dropped = 0
    for cid, text, m in hits:
        h = _prefix_hash(text)
        if cid in seen_ids or h in seen_hash:
            dropped += 1
            continue
        seen_ids.add(cid)
        seen_hash.add(h)
        evidence.append({
            "n": len(evidence) + 1, "chunk_id": cid, "text": text, "source_type": m.get("source_type"),
            "source_label": m.get("source_label"), "title": m.get("doc_title"), "url": m.get("source_url", ""),
            "page": m.get("page") or None, "field": m.get("field") or None,
        })
    logger.info("[%s] retrieve(%s, k=%d): 외부 %d건 (중복 제거 %d)", policy_id, search_type, top_k,
                len(evidence) - (1 if meta else 0), dropped)
    return evidence


def format_evidence(evidence: list[dict]) -> str:
    blocks = []
    for ev in evidence:
        label = "정책 메타데이터" if ev["source_type"] == "policy_meta" else ev["source_label"]
        head = f"[근거 {ev['n']}] ({label}) {ev['title']}"
        if ev.get("field"):
            head += f" — {ev['field']}"
        if ev.get("page"):
            head += f" ({ev['page']}쪽)"
        blocks.append(f"{head}\n{ev['text']}")
    return "\n\n".join(blocks)
