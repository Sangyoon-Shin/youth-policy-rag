"""Policy → 색인 텍스트 / Chroma 메타데이터

사용자가 정책을 찾는 단서(이름·분야·대상·지원내용)를 앞에, 상세(서류·방법)를 뒤에 둔다.
코드값은 한글 라벨로 바꿔 넣는다 — 임베딩은 '0013003' 이 미취업자라는 걸 모른다.
"""
from __future__ import annotations

from data_prep import regions, youth_mapping as ym
from data_prep.models import Policy


def age_label(p: Policy) -> str:
    if p.min_age <= 0 and p.max_age >= 99:
        return "제한없음"
    lo = f"만 {p.min_age}세" if p.min_age > 0 else ""
    hi = f"만 {p.max_age}세" if p.max_age < 99 else ""
    return f"{lo}~{hi}" if lo and hi else (f"{lo} 이상" if lo else f"{hi} 이하")


def build_index_text(p: Policy) -> str:
    lines = [
        f"정책명: {p.name}",
        f"분야: {p.category_l} > {p.category_m}",
        f"키워드: {', '.join(p.keywords)}",
        f"정책 설명: {p.description}",
        f"지원 내용: {p.support_content}",
        f"지원 대상: 연령 {age_label(p)} / 지역: {regions.region_label(p.region_codes)} / "
        f"취업상태: {ym.labels(p.job_codes, ym.JOB)} / 학력: {ym.labels(p.school_codes, ym.SCHOOL)}",
        f"소득 조건: {ym.income_label(p)}",
        f"추가 자격 조건: {p.extra_qualification}",
        f"참여 제한 대상: {p.excluded_targets}",
        f"신청 기간: {p.apply_period_text}",
        f"신청 방법: {p.apply_method}",
        f"심사 방법: {p.screening_method}",
        f"제출 서류: {p.documents}",
        f"주관기관: {p.org_supervise} / 운영기관: {p.org_operate}",
    ]
    if p.etc:
        lines.append(f"기타: {p.etc}")
    # 빈 항목은 넣지 않는다 — '제출 서류: ' 같은 빈 줄이 있으면 LLM 이 '항목은 있으나 내용 없음'으로 오해한다
    return "\n".join(line for line in lines if line.split(":", 1)[-1].strip(" />"))


def build_metadata(p: Policy) -> dict:
    """Chroma 메타데이터는 스칼라만. 리스트는 콤마 문자열로 저장하고 파이썬에서 후처리한다.
    지역은 시도별 bool(in_11 …)도 넣어, 탐색 때 '전국 또는 해당 시도'를 검색 단계 where 로 거른다."""
    national = regions.is_national(p.region_codes)
    sido_flags = {} if national else {regions.sido_key(n): True for n in regions.sido_names_of(p.region_codes)}
    return {
        **sido_flags,
        "policy_id": p.policy_id,
        "name": p.name,
        "category_l": p.category_l,
        "category_m": p.category_m,
        "min_age": p.min_age,
        "max_age": p.max_age,
        "apply_end": p.apply_end,
        "region_codes": ",".join(p.region_codes),
        "sido_codes": ",".join(regions.sido_codes_of(p.region_codes)),
        "is_national": national,
        "job_codes": ",".join(p.job_codes),
        "school_codes": ",".join(p.school_codes),
        "source_type": "policy_meta",
        "source_label": "온통청년 정책정보" if p.source == "온통청년" else f"{p.source} 정책정보",
        "source_url": p.source_url or p.apply_url,
        "fetched_at": p.fetched_at,
        "is_sample": p.is_sample,
    }
