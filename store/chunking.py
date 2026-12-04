"""출처 유형별 청킹

| 출처   | 방식                                   | 이유                                            |
| 정부24 | 필드 단위 (길면 max_field_chars 250/50 로 재분할) | 이미 항목별 구조. '구비서류' 질문에 그 필드가 통째로 걸리게 |
| 위키   | Recursive 250 / 50                      | 서술형 장문. 문단 경계를 살린다                        |
| 나무위키 | Recursive 250 / 50                    | 위키와 같은 서술형. '## 제목' 줄로 절이 나뉜다           |
| 참고사이트 | Recursive 250 / 50                | 공공기관 안내 페이지 본문(메뉴·머리말 제외)            |
| PDF    | 페이지별 → 250 / 50, 쪽 번호 유지          | 출처를 '파일명 + 쪽'으로 대기 위해                      |

값은 전부 config.yaml 의 chunking 에서 읽는다. 작은 청크의 문맥 손실은 검색 때 앞뒤 청크를 붙여 보충한다
(retrieval.neighbor_window — 근거: docs/design.md 4장 실험표).
"""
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
