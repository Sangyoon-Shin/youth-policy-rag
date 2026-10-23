"""ChromaDB 컬렉션 생성·조회·카운트.

policy_meta : 정책 1건 = 1청크 (ID = policy_id)
policy_docs : 외부 문서 청크 (ID = policy_id:doc_id:seq)
"""
from __future__ import annotations

from functools import lru_cache

import chromadb
from chromadb.config import Settings
from langchain_chroma import Chroma

from core import config
from core.llm import get_embeddings

META = "policy_meta"
DOCS = "policy_docs"
_COLLECTION_META = {"hnsw:space": "cosine"}


@lru_cache(maxsize=1)
def client() -> chromadb.ClientAPI:
    path = config.path("chroma_dir")
    path.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))


def raw(name: str):
    """임베딩 없이 쓰는 원시 컬렉션 (get / count / delete). 키가 없어도 동작한다."""
    return client().get_or_create_collection(name, metadata=_COLLECTION_META)


def vectorstore(name: str) -> Chroma:
    """유사도 검색·추가용 LangChain 래퍼 (임베딩 필요)."""
    return Chroma(client=client(), collection_name=name, embedding_function=get_embeddings(),
                  collection_metadata=_COLLECTION_META)


def count(name: str) -> int:
    try:
        return raw(name).count()
    except Exception:
        return 0


def get_meta(policy_id: str) -> dict | None:
    got = raw(META).get(ids=[policy_id], include=["documents", "metadatas"])
    if not got["ids"]:
        return None
    return {"id": got["ids"][0], "text": got["documents"][0], "metadata": got["metadatas"][0]}


def reset(name: str) -> None:
    try:
        client().delete_collection(name)
    except Exception:
        pass
