"""조건 기반 탐색의 하드 조건 필터 — 도메인 규칙이므로 data_prep 에 둔다.

Chroma where 로 거를 수 있는 것(나이·마감·대분류)은 where 로,
리스트 기반(지역·취업상태)은 검색 후 여기서 거른다.
LLM 이 고른 결과도 마지막에 violations() 로 다시 검증한다.
"""
from __future__ import annotations

from data_prep import regions, youth_mapping as ym

CATEGORIES = ["일자리", "주거", "교육", "복지문화", "참여권리"]   # 온통청년 대분류명


def build_where(cond: dict, today: int) -> dict:
    """하드 조건(마감·나이·지역)만 where 로 건다. 분야는 LLM 추정이 틀릴 수 있어 검색어로만 쓴다."""
    clauses: list[dict] = [{"apply_end": {"$gte": today}}]
    age = cond.get("age")
    if isinstance(age, int):
        clauses += [{"min_age": {"$lte": age}}, {"max_age": {"$gte": age}}]
    sido = regions.normalize_sido(cond.get("sido"))
    if sido:
        clauses.append({"$or": [{"is_national": {"$eq": True}}, {regions.sido_key(sido): {"$eq": True}}]})
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}


def _codes(meta: dict, key: str) -> list[str]:
    return [c for c in str(meta.get(key) or "").split(",") if c]


def violations(meta: dict, cond: dict, today: int) -> list[str]:
    """정책 메타데이터가 조건을 어기는 이유 목록. 비어 있으면 통과."""
    out = []
    if int(meta.get("apply_end", 99991231)) < today:
        out.append("신청 마감")
    age = cond.get("age")
    if isinstance(age, int) and not (int(meta.get("min_age", 0)) <= age <= int(meta.get("max_age", 99))):
        out.append("연령 불일치")
    sido = regions.normalize_sido(cond.get("sido"))
    if sido and not meta.get("is_national"):
        names = {regions.SIDO.get(c) for c in _codes(meta, "sido_codes")}
        if sido not in names:
            out.append("지역 불일치")
    job = cond.get("job_status")
    job_code = {v: k for k, v in ym.JOB.items()}.get(_normalize_job(job)) if job else None
    if job_code:
        codes = _codes(meta, "job_codes")
        if codes and ym.JOB_NO_LIMIT not in codes and job_code not in codes:
            out.append("취업상태 불일치")
    return out


def _normalize_job(label: str | None) -> str | None:
    if not label:
        return None
    label = label.replace(" ", "")
    aliases = {"미취업": "미취업자", "구직자": "미취업자", "취준생": "미취업자", "직장인": "재직자",
               "재직": "재직자", "창업": "(예비)창업자", "예비창업자": "(예비)창업자", "자영업": "자영업자"}
    return aliases.get(label, label)


def normalize_conditions(cond: dict) -> dict:
    """LLM 이 파싱한 조건을 코드가 쓰는 형태로 정리."""
    out = dict(cond)
    try:
        out["age"] = int(cond["age"]) if cond.get("age") not in (None, "") else None
    except (TypeError, ValueError):
        out["age"] = None
    out["sido"] = regions.normalize_sido(cond.get("sido"))
    out["job_status"] = _normalize_job(cond.get("job_status"))
    if out.get("category") not in CATEGORIES:
        out["category"] = None
    return out
