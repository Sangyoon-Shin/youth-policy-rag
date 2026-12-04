"""색인된 정책 목록 조회 (선택·자동완성용). build_meta_index 가 저장한 processed 파일을 읽는다."""
from __future__ import annotations

import json
import re
import threading

from collectors import cache
from core import config
from data_prep import regions, youth_mapping as ym
from data_prep.index_text import age_label
from data_prep.models import Policy

_lock = threading.Lock()
_state: dict = {"mtime": None, "policies": {}}


def _policies() -> dict[str, Policy]:
    f = config.path("processed_policies")
    if not f.exists():
        return {}
    mtime = f.stat().st_mtime
    with _lock:
        if _state["mtime"] != mtime:
            items = json.loads(f.read_text(encoding="utf-8"))
            _state["policies"] = {it["policy_id"]: Policy(**it) for it in items}
            _state["mtime"] = mtime
        return _state["policies"]


def get(policy_id: str) -> Policy | None:
    return _policies().get(policy_id)


def all_policies() -> list[Policy]:
    return list(_policies().values())


def brief(p: Policy) -> dict:
    return {"policy_id": p.policy_id, "name": p.name, "category_l": p.category_l, "category_m": p.category_m,
            "apply_period_text": p.apply_period_text, "is_sample": p.is_sample}


def search(q: str = "", limit: int = 20) -> list[dict]:
    ps = all_policies()
    q = (q or "").strip()
    if q:
        terms = [t for t in re.split(r"\s+", q.lower()) if t]

        def score(p: Policy) -> int:
            name = p.name.lower()
            hay = " ".join([name, p.category_l, p.category_m, " ".join(p.keywords), p.org_supervise]).lower()
            if not all(t in hay for t in terms):
                return -1
            return sum(3 if t in name else 1 for t in terms) + (5 if name.startswith(terms[0]) else 0)

        scored = [(score(p), p) for p in ps]
        ps = [p for s, p in sorted(scored, key=lambda x: (-x[0], x[1].name)) if s >= 0]
    else:
        ps = sorted(ps, key=lambda p: (p.is_sample, p.name))
    return [brief(p) for p in ps[:limit]]


def detail(p: Policy) -> dict:
    docs = cache.policy_docs(p.policy_id)
    return {
        **brief(p),
        "description": p.description,
        "support_content": p.support_content,
        "target": {
            "age": age_label(p),
            "region": regions.region_label(p.region_codes),
            "job": ym.labels(p.job_codes, ym.JOB),
            "school": ym.labels(p.school_codes, ym.SCHOOL),
            "income": ym.income_label(p),
        },
        "org_supervise": p.org_supervise,
        "org_operate": p.org_operate,
        "apply_url": p.apply_url,
        "source_url": p.source_url,
        "source": p.source,
        "collected_docs": [{"title": d["title"], "source_type": d["source_type"], "source_label": d["source_label"],
                            "url": d.get("url", "")}
                           for d in docs.values()],
    }
