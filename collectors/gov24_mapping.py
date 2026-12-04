"""정부24 공공서비스(혜택) API 응답 필드 매핑.

엔드포인트·필드명은 data.go.kr Swagger 문서를 기준으로 했다.
Swagger 를 확인하면 **이 파일만** 고친다.
"""
from __future__ import annotations

import re
from datetime import date

from data_prep.models import Policy

BASE_URL = "https://api.odcloud.kr/api/gov24/v3"
LIST_PATH = "/serviceList"
DETAIL_PATH = "/serviceDetail"
KEY_PARAM = "serviceKey"                   # 또는 헤더 Authorization: Infuser {key}
NAME_LIKE = "cond[서비스명::LIKE]"
ID_EQ = "cond[서비스ID::EQ]"

ID = "서비스ID"
NAME = "서비스명"
SUMMARY = "서비스목적요약"
DETAIL_URL = "상세조회URL"
ORG = "소관기관명"
ORG_TYPE = "소관기관유형"      # 중앙행정기관 | 시군구 | 광역자치단체 …

# 청킹할 상세 필드 (필드 1개 = 청크 1개, 길면 재분할)
DETAIL_FIELDS = [
    "서비스목적", "지원대상", "선정기준", "지원내용", "신청방법", "신청기한",
    "구비서류", "본인확인필요구비서류", "공무원확인구비서류", "접수기관명", "문의처", "법령",
]
LIST_FIELDS_FALLBACK = ["서비스목적요약", "지원대상", "선정기준", "지원내용", "신청방법", "신청기한"]


def service_url(item: dict) -> str:
    url = item.get(DETAIL_URL) or ""
    if url:
        return url
    sid = item.get(ID)
    return f"https://www.gov.kr/portal/rcvfvrSvc/dtlEx/{sid}" if sid else ""


def extract_items(payload: dict) -> list[dict]:
    return payload.get("data") or []


# ── 대체 출처: 정부24 서비스를 정책 메타데이터로 사용 ──────────────────
_YOUTH_PATTERN = re.compile(r"청년|대학생|청소년|사회초년|만\s?(19|39|34)세")


def is_youth_service(item: dict) -> bool:
    text = " ".join(str(item.get(k, "")) for k in (NAME, "지원대상", SUMMARY))
    return bool(_YOUTH_PATTERN.search(text))


def _age_range(text: str) -> tuple[int, int]:
    m = re.search(r"만\s?(\d{2})\s?세\s?(?:이상)?\s?[~∼\-]\s?(?:만\s?)?(\d{2})\s?세", text or "")
    if m:
        return int(m.group(1)), int(m.group(2))
    return 0, 99


def to_policy(item: dict, fetched_at: str | None = None) -> Policy:
    target = str(item.get("지원대상", ""))
    lo, hi = _age_range(target)
    sid = str(item.get(ID, ""))
    return Policy(
        policy_id=f"gov24-{sid}",
        name=str(item.get(NAME, "")).strip(),
        description=str(item.get(SUMMARY, "") or item.get("서비스목적", "")),
        support_content=str(item.get("지원내용", "")),
        category_l=str(item.get("서비스분야", "")),
        category_m=str(item.get("지원유형", "")),
        min_age=lo, max_age=hi, age_limited=(lo, hi) != (0, 99),
        extra_qualification=target + ("\n선정기준: " + str(item["선정기준"]) if item.get("선정기준") else ""),
        apply_method=str(item.get("신청방법", "")),
        documents=str(item.get("구비서류", "")),
        apply_period_text=str(item.get("신청기한", "")),
        apply_url=service_url(item),
        org_supervise=str(item.get(ORG, "")),
        org_operate=str(item.get("접수기관", "") or item.get("부서명", "")),
        source="정부24",
        source_url=service_url(item),
        fetched_at=fetched_at or date.today().isoformat(),
    )
