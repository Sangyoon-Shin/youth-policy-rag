"""수집 캐시

- (policy_id, query) 단위로 수집 이력을 남겨, 같은 검색어는 다시 수집하지 않는다.
- 받은 문서 원본은 docs/{doc_id}.json 으로 저장해, 청킹 설정을 바꿔 재색인할 때 다시 받지 않는다.
- 수집 로그(collect_log.jsonl)는 검색어·선별·버려진 후보를 보여주는 데 쓴다.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

from core import config

_lock = threading.RLock()


def _dir() -> Path:
    d = config.path("cache_dir")
    (d / "docs").mkdir(parents=True, exist_ok=True)
    return d


def _cache_file() -> Path:
    return _dir() / "collect_cache.json"


def _load() -> dict:
    f = _cache_file()
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _save(data: dict) -> None:
    f = _cache_file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def normalize_query(q: str) -> str:
    return re.sub(r"\s+", " ", q).strip().lower()


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def question_queries(policy_id: str, question: str) -> list[str] | None:
    """같은 질문에 대해 전에 추출한 검색어. LLM 출력이 흔들려도 같은 질문은 재수집하지 않게 한다."""
    with _lock:
        return _load().get(policy_id, {}).get("questions", {}).get(normalize_query(question))


def save_question_queries(policy_id: str, question: str, queries: list[str]) -> None:
    with _lock:
        data = _load()
        entry = data.setdefault(policy_id, {"queries": {}, "docs": {}})
        entry.setdefault("questions", {})[normalize_query(question)] = queries
        _save(data)


def cached_queries(policy_id: str) -> set[str]:
    with _lock:
        return set(_load().get(policy_id, {}).get("queries", {}).keys())


def mark_queries(policy_id: str, queries: list[str], doc_ids: list[str]) -> None:
    with _lock:
        data = _load()
        entry = data.setdefault(policy_id, {"queries": {}, "docs": {}})
        for q in queries:
            entry["queries"][normalize_query(q)] = {"at": now(), "doc_ids": doc_ids}
        _save(data)


def record_doc(policy_id: str, doc: dict) -> None:
    with _lock:
        data = _load()
        entry = data.setdefault(policy_id, {"queries": {}, "docs": {}})
        entry["docs"][doc["doc_id"]] = {
            "title": doc["title"], "source_type": doc["source_type"], "source_label": doc["source_label"],
            "url": doc.get("url", ""), "query": doc.get("query", ""), "collected_at": now(),
        }
        _save(data)


def policy_docs(policy_id: str) -> dict[str, dict]:
    with _lock:
        return dict(_load().get(policy_id, {}).get("docs", {}))


def all_policies() -> dict:
    with _lock:
        return _load()


def clear_policy(policy_id: str | None = None) -> None:
    with _lock:
        data = _load()
        if policy_id is None:
            data = {}
        else:
            data.pop(policy_id, None)
        _save(data)


# ── 문서 원본 저장 ─────────────────────────────────────────────
def _doc_path(doc_id: str) -> Path:
    safe = re.sub(r"[^\w\-.가-힣]", "_", doc_id)
    return _dir() / "docs" / f"{safe}.json"


def save_doc(doc: dict) -> None:
    _doc_path(doc["doc_id"]).write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def load_doc(doc_id: str) -> dict | None:
    p = _doc_path(doc_id)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ── 수집 로그 ──────────────────────────────────────────────────
def append_log(entry: dict) -> None:
    entry = {"at": now(), **entry}
    with _lock, open(_dir() / "collect_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_log(policy_id: str | None = None, limit: int = 20) -> list[dict]:
    f = _dir() / "collect_log.jsonl"
    if not f.exists():
        return []
    rows = [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
    if policy_id:
        rows = [r for r in rows if r.get("policy_id") == policy_id]
    return rows[-limit:]
