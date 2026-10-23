"""프롬프트 2 — 후보 문서 선별

1. 코드 규칙: 정부24 후보 중 정책과 다른 지역 기관의 사업은 LLM 에 보이기 전에 제외 (data_prep.source_rules)
2. 프롬프트 2: 본문을 받기 전, 제목·기관·요약만 LLM 에 보여 색인할 문서를 고른다.
3. 정책 자체를 다룬 문서는 선별 결과와 무관하게 항상 포함한다. (같은 지역이어야 '자체 문서'로 본다)
"""
from __future__ import annotations

import re

from data_prep.models import Policy
from data_prep.source_rules import gov24_region_check, strip_region_suffix
from rag import prompts
from rag.llm_json import call_json


def _norm(s: str) -> str:
    return re.sub(r"[\s·･()\[\]「」'\"]", "", s or "").lower()


def is_policy_itself(policy: Policy, cand: dict) -> bool:
    name, title = _norm(strip_region_suffix(policy.search_name())), _norm(strip_region_suffix(cand["title"]))
    if not name or not title:
        return False
    if cand["source_type"] == "gov24":
        return name in title or title in name
    return title == name


def select(policy: Policy, question: str, candidates: list[dict]) -> dict:
    """→ {selected, dropped, forced, reasons, drop_reasons}"""
    empty = {"selected": [], "dropped": [], "forced": [], "reasons": {}, "drop_reasons": {}}
    if not candidates:
        return empty

    # 1. 지역 규칙 (코드)
    drop_reasons: dict[str, str] = {}
    pool = []
    for c in candidates:
        if c["source_type"] == "gov24":
            ok, why = gov24_region_check(policy, c.get("org", ""), c.get("org_type", ""))
            if not ok:
                drop_reasons[c["id"]] = why
                continue
        pool.append(c)

    # 2. 정책 자체 문서 (지역 규칙을 통과한 것 중에서)
    forced = [c["id"] for c in pool if is_policy_itself(policy, c)]

    # 3. 프롬프트 2
    data = {"selected": [], "reasons": {}}
    if pool:
        listing = "\n".join(
            f"- id: {c['id']} | 출처: {c['source_label']}" + (f" | 기관: {c['org']}" if c.get("org") else "")
            + f" | 제목: {c['title']} | 요약: {c['snippet'][:160]}"
            for c in pool
        )
        data = call_json(
            prompts.CANDIDATE_SELECT_SYSTEM,
            prompts.CANDIDATE_SELECT_USER.format(policy_summary=policy.summary(), question=question, candidates=listing),
            default={"selected": [], "reasons": {}},
            validate=lambda d: isinstance(d, dict) and isinstance(d.get("selected"), list),
            tag="candidate_select",
        )
    ids = {c["id"] for c in pool}
    chosen = {s for s in data["selected"] if s in ids} | set(forced)
    reasons = {k: str(v) for k, v in (data.get("reasons") or {}).items() if k in ids}
    for f in forced:
        reasons.setdefault(f, "정책 자체를 다룬 문서 (항상 포함)")
    for c in pool:
        if c["id"] not in chosen:
            drop_reasons.setdefault(c["id"], "관련성 낮음 (LLM 선별)")
    return {
        "selected": [c for c in candidates if c["id"] in chosen],
        "dropped": [c for c in candidates if c["id"] not in chosen],
        "forced": forced,
        "reasons": reasons,
        "drop_reasons": drop_reasons,
    }
