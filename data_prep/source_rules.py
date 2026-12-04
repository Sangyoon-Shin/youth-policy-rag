"""외부 문서 후보의 지역 규칙"""
from __future__ import annotations

import re

from data_prep import regions
from data_prep.models import Policy

_LOCAL_TYPES = ("시군구", "광역자치단체", "시도", "기초자치단체")
_SIDO_TEXT = sorted({**{n: n for n in regions.SIDO_NAMES}, **regions._ALIASES}.items(), key=lambda x: -len(x[0]))


def sido_in(text: str) -> str | None:
    for full, short in _SIDO_TEXT:
        if full in (text or ""):
            return short
    return None


def sigungu_in(text: str) -> str | None:
    """'서울특별시 성북구' → 성북구, '미취업 청년 … 지원(성북구)' → 성북구"""
    text = re.sub(r"[()\[\]]", " ", text or "")
    text = re.sub(r"\S+(?:특별시|광역시|특별자치시|특별자치도|통합특별시)|\S+도(?=\s)", " ", text)
    m = re.search(r"(?<![가-힣])([가-힣]{1,4}(?:구|군|시))(?![가-힣])", text)
    return m.group(1) if m else None


def policy_area(p: Policy) -> tuple[bool, str | None, str | None]:
    """(전국 여부, 시도, 시군구)"""
    if regions.is_national(p.region_codes):
        return True, None, None
    text = f"{p.org_supervise} {p.name}"
    sido = sido_in(text) or (regions.sido_names_of(p.region_codes) or [None])[0]
    sgg = sigungu_in(p.org_supervise) or sigungu_in(p.name)
    return False, sido, sgg


def gov24_region_check(p: Policy, org: str, org_type: str) -> tuple[bool, str]:
    """→ (통과 여부, 제외 사유)"""
    if not org:
        return True, ""
    local = org_type in _LOCAL_TYPES or bool(sido_in(org))
    national, p_sido, p_sgg = policy_area(p)
    if national:
        return (False, f"전국 정책인데 지자체({org}) 사업") if local else (True, "")
    if not local:
        return True, ""
    c_sido, c_sgg = sido_in(org), sigungu_in(org)
    if p_sido and c_sido and p_sido != c_sido:
        return False, f"다른 지역({org}) 사업"
    if p_sgg and c_sgg and p_sgg != c_sgg:
        return False, f"다른 지역({org}) 사업"
    return True, ""


def strip_region_suffix(name: str) -> str:
    """검색용 정책명: '(성북구)', '2026년', '2026' 같은 꼬리표 제거 → 다른 시스템의 같은 사업 이름과 맞추기 쉽게"""
    name = re.sub(r"\((?:[^)]*(?:구|군|시|도))\)", " ", name)
    name = re.sub(r"(?:20\d{2}년?도?)\s*", " ", name)
    return re.sub(r"\s+", " ", name).strip()
