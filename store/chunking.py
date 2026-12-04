"""출처 유형별 청킹"""
from __future__ import annotations

from langchain_text_splitters import RecursiveCharacterTextSplitter

from collectors.cache import now
from core import config

_SEPARATORS = ["\n\n", "\n", ". ", "다. ", " ", ""]


def _splitter(size: int, overlap: int) -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=overlap, separators=_SEPARATORS)


def _pieces(doc: dict) -> list[tuple[str, str]]:
    """문서 → [(field, text)]"""
    st = doc["source_type"]
    if st == "gov24":
        c = config.get("chunking.gov24")
        sp = _splitter(int(c["max_field_chars"]), int(c["chunk_overlap"]))
        out = []
        for field, value in doc.get("fields", {}).items():
            parts = [value] if len(value) <= int(c["max_field_chars"]) else sp.split_text(value)
            out += [(field, f"[{field}]\n{p}") for p in parts]
        return out
    c = config.get(f"chunking.{st}") or config.get("chunking.wiki")
    sp = _splitter(int(c["chunk_size"]), int(c["chunk_overlap"]))
    return [("", p) for p in sp.split_text(doc.get("text", ""))]


def chunk_document(doc: dict, policy_id: str, policy_name: str) -> list[tuple[str, str, dict]]:
    """→ [(chunk_id, text, metadata)]. chunk_id = policy_id:doc_id:seq (정책끼리 덮어쓰지 않음)"""
    collected_at = doc.get("collected_at") or now()
    out = []
    for seq, (field, text) in enumerate(_pieces(doc)):
        header = f"문서: {doc['title']}" + (f" — {field}" if field else "")
        out.append((
            f"{policy_id}:{doc['doc_id']}:{seq}",
            f"{header}\n{text}",
            {
                "policy_id": policy_id,
                "policy_name": policy_name,
                "doc_id": doc["doc_id"],
                "doc_title": doc["title"],
                "source_type": doc["source_type"],
                "source_label": doc["source_label"],
                "source_url": doc.get("url", ""),
                "page": int(doc.get("page") or 0),
                "field": field,
                "query": doc.get("query", ""),
                "chunk_seq": seq,
                "collected_at": collected_at,
            },
        ))
    return out
