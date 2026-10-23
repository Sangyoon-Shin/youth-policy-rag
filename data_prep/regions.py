"""시도 코드(법정동 코드 앞 2자리) ↔ 이름.

강원·전북은 특별자치도 전환으로 코드가 바뀌어(42→51, 45→52) 두 값을 모두 같은 이름으로 본다.
"""
from __future__ import annotations

SIDO = {
    "11": "서울", "26": "부산", "27": "대구", "28": "인천", "29": "광주", "30": "대전",
    "31": "울산", "36": "세종", "41": "경기", "42": "강원", "51": "강원", "43": "충북",
    "44": "충남", "45": "전북", "52": "전북", "46": "전남", "47": "경북", "48": "경남", "50": "제주",
}

_ALIASES = {
    "서울특별시": "서울", "서울시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
    "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종", "세종시": "세종",
    "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북", "충청남도": "충남",
    "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남", "경상북도": "경북", "경상남도": "경남",
    "제주도": "제주", "제주특별자치도": "제주",
}

SIDO_NAMES = sorted(set(SIDO.values()))
NATIONAL_MIN_SIDO = 15   # 이 수 이상의 시도를 포함하면 전국 정책으로 본다


def normalize_sido(name: str | None) -> str | None:
    if not name:
        return None
    name = name.strip()
    if name in SIDO_NAMES:
        return name
    if name in _ALIASES:
        return _ALIASES[name]
    for full, short in _ALIASES.items():
        if name.startswith(short) or full.startswith(name):
            return short
    return None


def sido_codes_of(region_codes: list[str]) -> list[str]:
    return sorted({c[:2] for c in region_codes if len(c) >= 2})


def sido_names_of(region_codes: list[str]) -> list[str]:
    return sorted({SIDO[c] for c in sido_codes_of(region_codes) if c in SIDO})


def is_national(region_codes: list[str]) -> bool:
    if not region_codes:
        return True
    return len(set(sido_names_of(region_codes))) >= NATIONAL_MIN_SIDO


_SIDO_KEY = {}
for _code, _name in SIDO.items():
    _SIDO_KEY.setdefault(_name, _code)


def sido_key(name: str) -> str:
    """Chroma 메타데이터 키 (예: 서울 → in_11). 지역 필터를 검색 단계에서 걸기 위함."""
    return f"in_{_SIDO_KEY[name]}"


def region_label(region_codes: list[str]) -> str:
    if is_national(region_codes):
        return "전국"
    names = sido_names_of(region_codes)
    return ", ".join(names) if names else "확인 필요"
