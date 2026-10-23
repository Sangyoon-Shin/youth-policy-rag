"""자격 판정 규칙 — 숫자·코드로 판정 가능한 조건은 LLM 이 아니라 코드가 판정한다.

결과값: 충족 | 미충족 | 확인필요
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from data_prep import regions, youth_mapping as ym
from data_prep.index_text import age_label
from data_prep.models import Policy

MET, NOT_MET, CHECK = "충족", "미충족", "확인필요"


@dataclass
class Profile:
    age: int | None = None
    sido: str | None = None
    sigungu: str | None = None
    job_status: str | None = None       # 라벨: 미취업자, 재직자 ...
    income_annual: int | None = None    # 만원
    school: str | None = None           # 라벨: 대학 졸업 ...
    marital: str | None = None          # 기혼 | 미혼

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        def num(v):
            try:
                return int(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                return None
        return cls(
            age=num(d.get("age")), sido=regions.normalize_sido(d.get("sido")) or None,
            sigungu=(d.get("sigungu") or None), job_status=d.get("job_status") or None,
            income_annual=num(d.get("income_annual")), school=d.get("school") or None,
            marital=d.get("marital") or None,
        )


@dataclass
class Row:
    condition: str
    user_value: str
    policy_rule: str
    result: str
    note: str = ""
    evidence: list[int] | None = None
    judged_by: str = "규칙"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["evidence"] = d["evidence"] or [1]   # 규칙 판정은 정책 메타데이터([근거 1]) 기준
        return d


def _code_rule(name: str, user_label: str | None, codes: list[str], table: dict, no_limit: str) -> Row:
    rule = ym.labels(codes, table)
    if not codes or no_limit in codes:
        return Row(name, user_label or "-", rule, MET, "제한 없음")
    if not user_label:
        return Row(name, "-", rule, CHECK, "입력하지 않아 판단할 수 없음")
    code = {v: k for k, v in table.items()}.get(user_label)
    ok = code in codes
    return Row(name, user_label, rule, MET if ok else NOT_MET)


def judge(p: Policy, prof: Profile, today: int) -> list[Row]:
    rows: list[Row] = []

    # 신청 기간
    if p.is_closed(today):
        rows.append(Row("신청 기간", f"오늘({today})", p.apply_period_text or str(p.apply_end), NOT_MET, "신청 기간이 지났습니다"))
    else:
        rows.append(Row("신청 기간", f"오늘({today})", p.apply_period_text or "상시", MET))

    # 연령
    rule = age_label(p)
    if p.min_age <= 0 and p.max_age >= 99:
        rows.append(Row("연령", str(prof.age or "-"), rule, MET, "제한 없음"))
    elif prof.age is None:
        rows.append(Row("연령", "-", rule, CHECK, "입력하지 않아 판단할 수 없음"))
    else:
        ok = p.min_age <= prof.age <= p.max_age
        rows.append(Row("연령", f"만 {prof.age}세", rule, MET if ok else NOT_MET,
                        "" if ok else "연령 기준을 벗어납니다"))

    # 지역
    rule = regions.region_label(p.region_codes)
    if regions.is_national(p.region_codes):
        rows.append(Row("거주 지역", prof.sido or "-", rule, MET, "전국 대상"))
    elif not prof.sido:
        rows.append(Row("거주 지역", "-", rule, CHECK, "입력하지 않아 판단할 수 없음"))
    else:
        ok = prof.sido in regions.sido_names_of(p.region_codes)
        note = "시군구 단위로 대상이 나뉠 수 있어 공고 확인 필요" if ok else "대상 지역이 아닙니다"
        rows.append(Row("거주 지역", " ".join(x for x in (prof.sido, prof.sigungu) if x), rule,
                        MET if ok else NOT_MET, note))

    rows.append(_code_rule("취업 상태", prof.job_status, p.job_codes, ym.JOB, ym.JOB_NO_LIMIT))
    rows.append(_code_rule("학력", prof.school, p.school_codes, ym.SCHOOL, ym.SCHOOL_NO_LIMIT))

    # 혼인
    m = ym.MARRIAGE.get(p.marriage_code or "", "제한없음")
    if m == "제한없음":
        rows.append(Row("혼인 여부", prof.marital or "-", "제한없음", MET, "제한 없음"))
    elif not prof.marital:
        rows.append(Row("혼인 여부", "-", m, CHECK, "입력하지 않아 판단할 수 없음"))
    else:
        rows.append(Row("혼인 여부", prof.marital, m, MET if prof.marital == m else NOT_MET))

    # 소득
    rule = ym.income_label(p)
    if p.income_type == ym.INCOME_ANNUAL and (p.income_min or p.income_max):
        if prof.income_annual is None:
            rows.append(Row("소득", "-", rule, CHECK, "입력하지 않아 판단할 수 없음"))
        else:
            ok = (p.income_min or 0) <= prof.income_annual <= (p.income_max or 10**9)
            rows.append(Row("소득", f"연 {prof.income_annual:,}만원", rule, MET if ok else NOT_MET))
    elif p.income_type == ym.INCOME_OTHER or (p.income_etc and p.income_type != ym.INCOME_NONE):
        # 서술형 소득 기준은 LLM 판정으로 넘긴다
        pass
    else:
        rows.append(Row("소득", f"연 {prof.income_annual:,}만원" if prof.income_annual else "-", rule, MET, "제한 없음"))
    return rows


def overall(rows: list[dict]) -> str:
    results = [r["result"] for r in rows]
    if NOT_MET in results:
        return "대상이 아닐 가능성이 높음"
    if CHECK in results:
        return "주관기관 확인 필요"
    return "조건상 신청 가능해 보임"


_QUAL_HINT = ("자격", "대상", "무주택", "거주", "이하", "이상", "혼인", "제외", "소득", "재산", "중위", "등록")


def narrative_conditions(p: Policy) -> dict[str, str]:
    """LLM 이 자격 조건을 찾아 판정할 원문 구역. 비어 있는 것은 뺀다.
    실데이터(온통청년)는 무주택·혼인기간 같은 조건이 '신청 방법' 칸에 서술형으로 들어 있는 경우가 많아 함께 넘긴다."""
    items = {
        "추가 신청자격 조건": p.extra_qualification,
        "참여 제한 대상": p.excluded_targets,
    }
    if p.income_type == ym.INCOME_OTHER or (p.income_etc and p.income_type != ym.INCOME_NONE):
        items["소득 기준(서술형)"] = p.income_etc
    if any(h in (p.apply_method or "") for h in _QUAL_HINT):
        items["신청 방법(자격 서술 포함)"] = p.apply_method[:1500]
    if any(h in (p.etc or "") for h in _QUAL_HINT):
        items["기타 사항"] = p.etc[:800]
    return {k: v for k, v in items.items() if v and v.strip() and v.strip() not in ("-", "없음")}
