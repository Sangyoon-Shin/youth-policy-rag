"""정부24 공공서비스(혜택) API 수집 — 같은 정책을 다른 시스템에서 한 번 더 확인하는 교차 근거.

키(GOV24_API_KEY)가 없으면 available() 이 False 이고, 수집 파이프라인은 이 출처를 건너뛴다.
"""
from __future__ import annotations

from core import config, http, log
from collectors import gov24_mapping as gm

logger = log.get(__name__)
SOURCE_TYPE, SOURCE_LABEL = "gov24", "정부24"
_auth_failed = False   # 키가 거절되면(401/403) 이번 실행 동안 이 출처를 끈다


def available() -> bool:
    return bool(config.env("GOV24_API_KEY")) and not _auth_failed


def _get(path: str, params: dict) -> dict:
    global _auth_failed
    params = {gm.KEY_PARAM: config.env("GOV24_API_KEY"), "returnType": "JSON", **params}
    try:
        return http.get_json(gm.BASE_URL + path, params)
    except http.HttpError as e:
        if e.status in (401, 403):
            _auth_failed = True
            logger.warning("정부24 인증키가 거절되어(%s) 이번 실행에서는 정부24 수집을 건너뜁니다. "
                           "공공데이터포털 활용신청 승인·반영 여부를 확인하세요.", e.status)
        raise


def list_services(page: int = 1, per_page: int = 100, name_like: str | None = None) -> dict:
    params = {"page": page, "perPage": per_page}
    if name_like:
        params[gm.NAME_LIKE] = name_like
    return _get(gm.LIST_PATH, params)


# 서비스명에는 거의 나오지 않는 말 — 서비스명 LIKE 검색에서는 빼고 찾는다
_NOISE = {"사업", "지원사업", "제출서류", "제출", "서류", "구비서류", "신청", "신청방법", "방법", "자격", "요건",
          "자격요건", "대상", "기준", "한도", "안내", "제도"}
_ORG_SUFFIX = ("부", "청", "처", "공단", "재단", "공사", "센터", "진흥원")


def name_variants(query: str, max_n: int = 3) -> list[str]:
    """정부24 검색은 '서비스명에 검색어 전체가 그대로 들어 있는지'(LIKE)만 본다.
    '청년 국가기술자격 응시료 지원 사업'처럼 꼬리말·기관명·'제출서류' 같은 말이 붙으면 0건이 되므로
    점점 짧게 줄인 검색어를 순서대로 만든다. 예) → '청년 국가기술자격 응시료 지원' → '국가기술자격 응시료 지원' → '국가기술자격 응시료'"""
    words = query.split()
    core = [w for w in words if w not in _NOISE]
    core = [w for w in core if not (len(w) > 2 and w.endswith(_ORG_SUFFIX))] or core
    out = [query]
    for cand in (" ".join(core), " ".join(w for w in core if w != "청년"),
                 " ".join([w for w in core if w != "청년"][:2])):
        if cand and len(cand) >= 4 and cand not in out:
            out.append(cand)
    return out[: max_n + 1]


def search(query: str, limit: int = 5) -> list[dict]:
    if not available():
        return []
    items = []
    try:
        for q in name_variants(query):          # 결과가 나올 때까지 점점 짧게
            items = gm.extract_items(list_services(1, limit, name_like=q))
            if items:
                if q != query:
                    logger.info("정부24 '%s' 0건 → '%s' 로 %d건", query, q, len(items))
                break
    except http.HttpError as e:
        if e.status in (401, 403):
            return []          # 인증 문제는 '출처 없음'으로 처리 (재수집을 반복하지 않음)
        raise
    return [{
        "id": f"gov24-{it.get(gm.ID)}",
        "source_type": SOURCE_TYPE,
        "source_label": SOURCE_LABEL,
        "title": str(it.get(gm.NAME, "")),
        "snippet": str(it.get(gm.SUMMARY, ""))[:200],
        "url": gm.service_url(it),
        "query": query,
        "ref": it.get(gm.ID),
        "org": str(it.get(gm.ORG) or ""),
        "org_type": str(it.get(gm.ORG_TYPE) or ""),
        "list_item": it,
    } for it in items[:limit]]


def fetch(candidate: dict) -> dict | None:
    detail = gm.extract_items(_get(gm.DETAIL_PATH, {"page": 1, "perPage": 1, gm.ID_EQ: candidate["ref"]}))
    item = detail[0] if detail else candidate.get("list_item") or {}
    names = gm.DETAIL_FIELDS if detail else gm.LIST_FIELDS_FALLBACK
    fields = {k: str(item.get(k)).strip() for k in names if item.get(k) and str(item.get(k)).strip()}
    if not fields:
        return None
    return {
        "doc_id": candidate["id"],
        "source_type": SOURCE_TYPE,
        "source_label": SOURCE_LABEL,
        "title": str(item.get(gm.NAME) or candidate["title"]),
        "url": gm.service_url(item) or candidate.get("url", ""),
        "fields": fields,
        "query": candidate.get("query", ""),
    }
