"""온통청년 청년정책 API 응답 → Policy 매핑.

2026-10-22 실제 응답(data/raw/sample_response.json, 3,470건)으로 필드명·응답 구조를 확인했다.
코드값 라벨은 실데이터 분포와 맞는지 확인했으며, 코드정의서(docs/youth_api_code.xlsx)로 최종 대조한다.
API 형식이 바뀌면 **이 파일만** 고친다. 다른 모듈은 Policy 필드와 아래 라벨 함수만 사용한다.

실데이터에서 확인한 점
- sprtTrgtAgeLmtYn 플래그는 연령 값과 일관되지 않다(Y 인데 19~39세인 정책 다수) → 숫자 값만 쓴다. 0 은 제한 없음.
- aplyPrdSeCd: 0057001 특정기간(aplyYmd 있음) / 0057002 상시 / 0057003 마감 (둘 다 aplyYmd 없음).
  마감 정책은 사업기간도 대부분 이미 끝났다. 상시라도 사업 종료일이 지났으면 마감으로 본다.
- lclsfNm 은 옛 분류(금융･복지･문화 등)와 새 분류가 섞여 있고 "일자리,교육"처럼 여러 개가 붙기도 한다 → 5개로 정규화.
- zipCd 는 시군구 코드 콤마 목록. 전국 정책은 16~17개 시도 전부를 나열한다.
"""
from __future__ import annotations

import re
from datetime import date

from data_prep.models import Policy

# ── 엔드포인트 (확인됨) ─────────────────────────────────────────────
ENDPOINT = "https://www.youthcenter.go.kr/go/ythip/getPlcy"
KEY_PARAM = "apiKeyNm"
PAGE_PARAM = "pageNum"
SIZE_PARAM = "pageSize"
EXTRA_PARAMS = {"rtnType": "json"}
DETAIL_URL = "https://www.youthcenter.go.kr/youthPolicy/ythPlcyTotalSearch/ythPlcyDetail/{policy_id}"


def extract_items(payload: dict) -> tuple[list[dict], int | None]:
    """응답 {result: {pagging: {totCount}, youthPolicyList: [...]}} 에서 목록과 전체 건수."""
    result = payload.get("result") or payload
    items = result.get("youthPolicyList") or result.get("youthPolicy") or []
    paging = result.get("pagging") or result.get("paging") or {}
    total = paging.get("totCount") or result.get("totalCnt")
    return items, int(total) if total else None


# ── 코드 → 한글 라벨 (실데이터 분포로 확인, 코드정의서로 최종 대조) ─────────────────────
JOB = {
    "0013001": "재직자", "0013002": "자영업자", "0013003": "미취업자", "0013004": "프리랜서",
    "0013005": "일용근로자", "0013006": "(예비)창업자", "0013007": "단기근로자", "0013008": "영농종사자",
    "0013009": "기타", "0013010": "제한없음",
}
SCHOOL = {
    "0049001": "고졸 미만", "0049002": "고교 재학", "0049003": "고졸 예정", "0049004": "고교 졸업",
    "0049005": "대학 재학", "0049006": "대졸 예정", "0049007": "대학 졸업", "0049008": "석·박사",
    "0049009": "기타", "0049010": "제한없음",
}
MARRIAGE = {"0055001": "기혼", "0055002": "미혼", "0055003": "제한없음"}
INCOME_TYPE = {"0043001": "무관", "0043002": "연소득", "0043003": "기타"}
MAJOR = {
    "0011001": "인문계열", "0011002": "사회계열", "0011003": "상경계열", "0011004": "이학계열",
    "0011005": "공학계열", "0011006": "예체능계열", "0011007": "농산업계열", "0011008": "기타",
    "0011009": "제한없음",
}
APPLY_PERIOD_TYPE = {"0057001": "특정기간", "0057002": "상시", "0057003": "마감"}

JOB_NO_LIMIT = "0013010"
SCHOOL_NO_LIMIT = "0049010"
INCOME_NONE, INCOME_ANNUAL, INCOME_OTHER = "0043001", "0043002", "0043003"

# 사용자 입력(자격 판정·탐색)용 선택지 → 코드
JOB_CHOICES = {v: k for k, v in JOB.items() if v not in ("제한없음",)}
SCHOOL_CHOICES = {v: k for k, v in SCHOOL.items() if v not in ("제한없음",)}


def labels(codes: list[str], table: dict[str, str]) -> str:
    if not codes:
        return "제한없음"
    names = [table.get(c, c) for c in codes]
    return "제한없음" if "제한없음" in names else ", ".join(names)


def income_label(p: Policy) -> str:
    if p.income_type == INCOME_ANNUAL and (p.income_min or p.income_max):
        lo = f"{p.income_min:,}만원 이상" if p.income_min else ""
        hi = f"{p.income_max:,}만원 이하" if p.income_max else ""
        return f"연소득 {' '.join(x for x in (lo, hi) if x)}"
    if p.income_type == INCOME_OTHER:
        # 소득 기타 칸에 공고 URL 만 들어 있는 경우가 있어 문장일 때만 보여준다
        return p.income_etc if p.income_etc and not p.income_etc.startswith("http") else "기타 (공고 확인)"
    if p.income_type == INCOME_NONE:
        return "무관"
    return p.income_etc if p.income_etc and not p.income_etc.startswith("http") else "제한없음"


# ── 변환 유틸 ──────────────────────────────────────────────────
def _s(v) -> str:
    return str(v).strip() if v not in (None, "null") else ""


def _split(v) -> list[str]:
    return [x.strip() for x in re.split(r"[,\s]+", _s(v)) if x.strip()]


def _int(v) -> int | None:
    try:
        n = int(float(_s(v)))
        return n if n > 0 else None
    except ValueError:
        return None


def _ymd(v) -> int | None:
    digits = re.sub(r"\D", "", _s(v))
    return int(digits[:8]) if len(digits) >= 8 else None


CLOSED = 19000101   # 마감 정책의 apply_end (항상 '지난 날짜')


def parse_apply_period(text: str, period_type: str, biz_end: int | None = None) -> tuple[int | None, int]:
    """'20250101 ~ 20251231' → (20250101, 20251231).
    마감 코드 → CLOSED, 상시 → 사업 종료일(없으면 99991231). 여러 구간이면 첫 시작~마지막 끝."""
    dates = re.findall(r"\d{4}[-.]?\d{2}[-.]?\d{2}", text or "")
    nums = [int(re.sub(r"\D", "", d)) for d in dates]
    kind = APPLY_PERIOD_TYPE.get(period_type)
    if kind == "마감":
        return (nums[0] if nums else None), CLOSED
    if nums and kind != "상시":
        return nums[0], nums[-1]
    return (nums[0] if nums else None), (biz_end or 99991231)


def _fmt_ymd(n: int) -> str:
    s = str(n)
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}"


def apply_period_label(text: str, period_type: str, end: int) -> str:
    kind = APPLY_PERIOD_TYPE.get(period_type, "")
    dates = re.findall(r"\d{8}", text or "")
    if dates and kind != "상시":
        return f"{_fmt_ymd(int(dates[0]))} ~ {_fmt_ymd(int(dates[-1]))}"
    if kind == "상시":
        return "상시" + (f" (사업기간 ~{_fmt_ymd(end)})" if end != 99991231 else "")
    return kind or "공고 확인"


_CATEGORY_RULES = [("일자리", "일자리"), ("주거", "주거"), ("교육", "교육"), ("복지", "복지문화"), ("문화", "복지문화"),
                   ("참여", "참여권리"), ("권리", "참여권리")]


def normalize_category(raw: str) -> str:
    """'금융･복지･문화' → 복지문화, '교육･직업훈련' → 교육, '일자리,교육' → 일자리"""
    for part in [x.strip() for x in (raw or "").split(",") if x.strip()]:
        for needle, name in _CATEGORY_RULES:
            if needle in part:
                return name
    return (raw or "").split(",")[0].strip()


def _first_unique(raw: str) -> str:
    parts = list(dict.fromkeys(x.strip() for x in (raw or "").split(",") if x.strip()))
    return ", ".join(parts)


def to_policy(item: dict, fetched_at: str | None = None) -> Policy:
    period_type = _s(item.get("aplyPrdSeCd"))
    apply_text = _s(item.get("aplyYmd"))
    biz_end = _ymd(item.get("bizPrdEndYmd"))
    start, end = parse_apply_period(apply_text, period_type, biz_end)
    # 연령: 플래그(sprtTrgtAgeLmtYn)는 값과 어긋나는 경우가 많아 숫자 값만 쓴다
    min_age = _int(item.get("sprtTrgtMinAge")) or 0
    max_age = _int(item.get("sprtTrgtMaxAge")) or 99
    if min_age <= 1:
        min_age = 0
    pid = _s(item.get("plcyNo"))
    return Policy(
        policy_id=pid,
        name=_s(item.get("plcyNm")),
        keywords=[k for k in re.split(r"[,#]", _s(item.get("plcyKywdNm"))) if k.strip()],
        description=_s(item.get("plcyExplnCn")),
        support_content=_s(item.get("plcySprtCn")),
        category_l=normalize_category(_s(item.get("lclsfNm"))),
        category_m=_first_unique(_s(item.get("mclsfNm"))),
        min_age=min_age,
        max_age=max_age,
        age_limited=min_age > 0 or max_age < 99,
        region_codes=_split(item.get("zipCd")),
        job_codes=_split(item.get("jobCd")),
        school_codes=_split(item.get("schoolCd")),
        marriage_code=_s(item.get("mrgSttsCd")) or None,
        major_codes=_split(item.get("plcyMajorCd")),
        income_type=_s(item.get("earnCndSeCd")) or None,
        income_min=_int(item.get("earnMinAmt")),
        income_max=_int(item.get("earnMaxAmt")),
        income_etc=_s(item.get("earnEtcCn")),
        extra_qualification=_s(item.get("addAplyQlfcCndCn")),
        excluded_targets=_s(item.get("ptcpPrpTrgtCn")),
        apply_method=_s(item.get("plcyAplyMthdCn")),
        screening_method=_s(item.get("srngMthdCn")),
        documents=_s(item.get("sbmsnDcmntCn")),
        apply_period_text=apply_period_label(apply_text, period_type, end),
        apply_start=start,
        apply_end=end,
        biz_start=_ymd(item.get("bizPrdBgngYmd")),
        biz_end=biz_end,
        apply_url=_s(item.get("aplyUrlAddr")),
        ref_urls=[u for u in (_s(item.get("refUrlAddr1")), _s(item.get("refUrlAddr2"))) if u],
        org_supervise=_s(item.get("sprvsnInstCdNm")),
        org_operate=_s(item.get("operInstCdNm")),
        etc=_s(item.get("etcMttrCn")),
        source="온통청년",
        source_url=DETAIL_URL.format(policy_id=pid) if pid else "",
        fetched_at=fetched_at or date.today().isoformat(),
    )
