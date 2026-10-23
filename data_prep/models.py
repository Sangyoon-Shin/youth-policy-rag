"""정책(Policy) 내부 스키마. 외부 응답은 각 매핑 모듈에서 이 형태로 바꾼다."""
from __future__ import annotations

import re

from pydantic import BaseModel, Field


class Policy(BaseModel):
    policy_id: str
    name: str
    keywords: list[str] = Field(default_factory=list)
    description: str = ""
    support_content: str = ""
    category_l: str = ""
    category_m: str = ""
    min_age: int = 0               # 제한 없으면 0
    max_age: int = 99              # 제한 없으면 99
    age_limited: bool = False
    region_codes: list[str] = Field(default_factory=list)   # 법정 시군구 코드(5자리)
    job_codes: list[str] = Field(default_factory=list)
    school_codes: list[str] = Field(default_factory=list)
    marriage_code: str | None = None
    major_codes: list[str] = Field(default_factory=list)
    income_type: str | None = None   # 코드 (youth_mapping.INCOME_TYPE 참고)
    income_min: int | None = None    # 만원
    income_max: int | None = None    # 만원
    income_etc: str = ""
    extra_qualification: str = ""
    excluded_targets: str = ""
    apply_method: str = ""
    screening_method: str = ""
    documents: str = ""
    apply_period_text: str = ""
    apply_start: int | None = None   # YYYYMMDD
    apply_end: int = 99991231        # 상시면 99991231
    biz_start: int | None = None
    biz_end: int | None = None
    apply_url: str = ""
    ref_urls: list[str] = Field(default_factory=list)
    org_supervise: str = ""
    org_operate: str = ""
    etc: str = ""
    source: str = "온통청년"
    source_url: str = ""
    fetched_at: str                  # ISO date
    is_sample: bool = False

    def is_closed(self, today: int) -> bool:
        return self.apply_end < today

    def search_name(self) -> str:
        """외부 검색에 쓸 정책명 — [샘플], (가상) 같은 표식은 뗀다."""
        return re.sub(r"\[샘플\]|\(가상[^)]*\)", "", self.name).strip()

    def summary(self) -> str:
        """프롬프트에 넣는 짧은 요약."""
        return (f"정책명: {self.name}\n분야: {self.category_l} > {self.category_m}\n"
                f"지원 내용: {self.support_content[:300]}\n주관기관: {self.org_supervise}")
