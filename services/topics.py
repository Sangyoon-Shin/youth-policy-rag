"""청년 눈높이 카테고리 (홈 화면 카테고리 카드)

온통청년 분류(일자리/주거/교육/복지문화/참여권리 > 중분류)는 '취약계층 및 금융지원'처럼 넓어서
청년이 실제로 찾는 단위(응시료, 월세, 면접정장 …)로 다시 묶는다.
정책명·지원내용·중분류·키워드에 단어가 들어 있으면 해당 카테고리로 본다. 한 정책이 여러 카테고리에 들어갈 수 있다.
category 는 정책 찾기의 분야 조건으로 넘길 대분류다.
"""
from __future__ import annotations

from data_prep import regions
from data_prep.loaders import today_int
from data_prep.models import Policy
from services import catalog

# key, 이름, 설명, 대분류, 정책명·지원내용 단어, 중분류 단어, 아이콘, 색
TOPICS: list[dict] = [
    {"key": "job", "label": "취업·면접", "desc": "구직활동, 면접정장, 취업 상담", "category": "일자리",
     "words": ["취업", "구직", "면접", "채용", "일자리"], "mclass": ["취업"], "icon": "briefcase", "tone": "sky"},
    {"key": "cert", "label": "자격증·응시료", "desc": "어학·자격시험 응시료, 자격 취득", "category": "교육",
     "words": ["응시료", "자격증", "자격취득", "어학", "토익", "시험"], "mclass": [], "icon": "badge", "tone": "lilac"},
    {"key": "intern", "label": "인턴·일경험", "desc": "공공·기업 인턴, 직무 체험", "category": "일자리",
     "words": ["인턴", "일경험", "직무체험", "현장실습"], "mclass": [], "icon": "id", "tone": "mint"},
    {"key": "startup", "label": "창업", "desc": "창업 자금, 공간, 교육", "category": "일자리",
     "words": ["창업", "스타트업", "소상공인"], "mclass": ["창업"], "icon": "rocket", "tone": "peach"},
    {"key": "rent", "label": "월세·전세", "desc": "월세 지원, 전월세 보증금, 이자", "category": "주거",
     "words": ["월세", "전세", "전월세", "임차", "보증금", "주거비"], "mclass": ["전월세"], "icon": "key", "tone": "sky"},
    {"key": "house", "label": "주택·이사", "desc": "공공임대, 기숙사, 이사비", "category": "주거",
     "words": ["임대주택", "공공임대", "행복주택", "기숙사", "이사", "주택"], "mclass": ["주택 및 거주지", "기숙사"],
     "icon": "home", "tone": "mint"},
    {"key": "money", "label": "자산·금융", "desc": "청년 적금·통장, 대출, 신용회복", "category": "복지문화",
     "words": ["적금", "통장", "자산", "대출", "금융", "신용", "저축", "이자"], "mclass": [], "icon": "coin", "tone": "peach"},
    {"key": "cash", "label": "수당·지원금", "desc": "구직수당, 생활지원금, 바우처", "category": "복지문화",
     "words": ["수당", "지원금", "장려금", "바우처", "생활비", "활동비"], "mclass": [], "icon": "gift", "tone": "rose"},
    {"key": "edu", "label": "교육·장학", "desc": "학자금, 장학금, 직업훈련", "category": "교육",
     "words": ["학자금", "장학", "교육비", "직업훈련", "아카데미", "부트캠프"], "mclass": ["교육비지원", "온·오프라인교육"],
     "icon": "book", "tone": "lilac"},
    {"key": "health", "label": "건강·마음", "desc": "심리상담, 건강검진, 마음건강", "category": "복지문화",
     "words": ["심리", "마음", "건강", "상담", "검진"], "mclass": ["건강"], "icon": "heart", "tone": "rose"},
    {"key": "culture", "label": "문화·여가", "desc": "문화패스, 공연·여행, 예술활동", "category": "복지문화",
     "words": ["문화", "예술", "공연", "여행", "체육", "독서"], "mclass": ["예술인지원", "문화활동"], "icon": "ticket", "tone": "sky"},
    {"key": "family", "label": "결혼·출산", "desc": "신혼부부, 출산·육아 지원", "category": "복지문화",
     "words": ["신혼", "결혼", "출산", "육아", "임신"], "mclass": [], "icon": "family", "tone": "peach"},
    {"key": "transport", "label": "교통", "desc": "교통비, 대중교통 할인", "category": "복지문화",
     "words": ["교통", "버스", "K-패스"], "mclass": [], "icon": "bus", "tone": "mint"},
    {"key": "voice", "label": "청년 참여·공간", "desc": "청년 공간, 정책 참여, 네트워크", "category": "참여권리",
     "words": ["청년공간", "센터", "참여", "네트워크", "위원회", "커뮤니티"], "mclass": ["청년참여"], "icon": "people", "tone": "lilac"},
]
BY_KEY = {t["key"]: t for t in TOPICS}

_cache: dict = {"stamp": None, "members": {}}


def _matches(topic: dict, p: Policy) -> bool:
    text = f"{p.name} {p.support_content[:300]}"
    if any(w in text for w in topic["words"]):
        return True
    return any(m in p.category_m for m in topic["mclass"])


def _members() -> dict[str, list[Policy]]:
    ps = catalog.all_policies()
    stamp = (len(ps), today_int())
    if _cache["stamp"] != stamp:
        today = stamp[1]
        # 신청 가능한 정책 먼저, 마감이 가까운 순, 같은 마감이면 이름순
        order = sorted(ps, key=lambda p: (p.apply_end is not None and p.apply_end < today,
                                          p.apply_end or 99991231, p.name))
        _cache["members"] = {t["key"]: [p for p in order if _matches(t, p)] for t in TOPICS}
        _cache["stamp"] = stamp
    return _cache["members"]


def public(t: dict, count: int | None = None) -> dict:
    out = {k: t[k] for k in ("key", "label", "desc", "category", "icon", "tone")}
    if count is not None:
        out["count"] = count
    return out


def list_topics() -> list[dict]:
    members = _members()
    return [public(t, len(members[t["key"]])) for t in TOPICS]


NATIONAL = "전국"


def _in_scope(p: Policy, scope: str) -> bool:
    """'전국' → 전국 단위 정책만 / 시도 → 그 시도 정책만 (전국 정책은 빼서 지역 사업이 묻히지 않게)"""
    national = regions.is_national(p.region_codes)
    if scope == NATIONAL:
        return national
    return not national and scope in regions.sido_names_of(p.region_codes)


def policies(key: str, page: int = 1, size: int = 10, sido: str | None = None) -> dict | None:
    t = BY_KEY.get(key)
    if not t:
        return None
    items = _members()[key]
    # sido 없음 = 전체(사이드바 검색용), '전국' = 전국 정책만, 시도 = 그 시도 정책만
    sido = NATIONAL if sido == NATIONAL else regions.normalize_sido(sido)
    if sido:
        items = [p for p in items if _in_scope(p, sido)]
    pages = max(1, -(-len(items) // size))
    page = max(1, min(page, pages))
    chunk = items[(page - 1) * size: page * size]
    return {"topic": public(t, len(items)), "page": page, "pages": pages, "total": len(items), "sido": sido,
            "items": [{**catalog.brief(p), "summary": (p.support_content or p.description)[:110],
                       "org": p.org_supervise, "region": regions.region_label(p.region_codes)} for p in chunk]}


def search_hint(key: str | None) -> tuple[str | None, str]:
    """정책 찾기용: (대분류, 검색어에 덧붙일 단어)"""
    t = BY_KEY.get(key or "")
    return (t["category"], f"{t['label']} {' '.join(t['words'][:3])}") if t else (None, "")
