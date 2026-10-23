"""색인 — 모두 upsert. 여러 번 실행해도 청크 수가 늘지 않는다."""
from __future__ import annotations

import hashlib
import json

from core import config, log
from data_prep.index_text import build_index_text, build_metadata
from data_prep.models import Policy
from store import chroma_store as cs
from store.chunking import chunk_document

logger = log.get(__name__)
BATCH = 100


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def _upsert(name: str, ids: list[str], texts: list[str], metas: list[dict]) -> None:
    vs = cs.vectorstore(name)
    for i in range(0, len(ids), BATCH):
        vs.add_texts(texts=texts[i:i + BATCH], metadatas=metas[i:i + BATCH], ids=ids[i:i + BATCH])


def save_processed(policies: list[Policy]) -> None:
    """색인한 정책 원본을 저장 — 서비스는 이 파일로 정책 상세를 조회한다."""
    out = config.path("processed_policies")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps([p.model_dump() for p in policies], ensure_ascii=False, indent=1), encoding="utf-8")


def index_policies(policies: list[Policy], progress=print) -> dict:
    """policy_meta 색인. 텍스트가 바뀐 정책만 다시 임베딩하고, 목록에서 빠진 정책은 지운다."""
    col = cs.raw(cs.META)
    existing = col.get(include=["metadatas"])
    old_hash = {i: (m or {}).get("text_hash") for i, m in zip(existing["ids"], existing["metadatas"])}

    ids, texts, metas = [], [], []
    for p in policies:
        text = build_index_text(p)
        meta = build_metadata(p)
        meta["text_hash"] = _hash(text + json.dumps(meta, ensure_ascii=False, sort_keys=True))
        if old_hash.get(p.policy_id) == meta["text_hash"]:
            continue
        ids.append(p.policy_id)
        texts.append(text)
        metas.append(meta)

    current = {p.policy_id for p in policies}
    stale = [i for i in old_hash if i not in current]
    if stale:
        col.delete(ids=stale)
    if ids:
        progress(f"임베딩·색인: {len(ids)}건 (변경 없음 {len(policies) - len(ids)}건 건너뜀)")
        _upsert(cs.META, ids, texts, metas)
    else:
        progress("모든 정책이 이미 최신 상태로 색인되어 있습니다.")
    save_processed(policies)
    return {"loaded": len(policies), "upserted": len(ids), "deleted": len(stale), "count": cs.count(cs.META)}


def index_docs(policy: Policy, docs: list[dict]) -> int:
    """policy_docs 색인. 같은 (정책, 문서)의 이전 청크를 먼저 지워 청크 수가 줄어든 경우도 정확히 맞춘다."""
    col = cs.raw(cs.DOCS)
    ids, texts, metas = [], [], []
    for doc in docs:
        col.delete(where={"$and": [{"policy_id": policy.policy_id}, {"doc_id": doc["doc_id"]}]})
        for cid, text, meta in chunk_document(doc, policy.policy_id, policy.name):
            ids.append(cid)
            texts.append(text)
            metas.append(meta)
    if ids:
        _upsert(cs.DOCS, ids, texts, metas)
    return len(ids)


def docs_count_for(policy_id: str) -> int:
    got = cs.raw(cs.DOCS).get(where={"policy_id": policy_id}, include=[])
    return len(got["ids"])
