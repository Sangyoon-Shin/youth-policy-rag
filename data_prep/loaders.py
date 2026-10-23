"""정책 로더. config 의 data.policy_source 로 출처를 바꾼다.

    sample : data/sample_policies.json (+ 사람이 옮긴 data/manual_policies.json)
    api    : 온통청년 API 원본(data/raw/youth_policies.json) → youth_mapping
    gov24  : 대체 출처 — 정부24 공공서비스 원본(data/raw/gov24_policies.json) → gov24_mapping

어떤 출처든 결과는 list[Policy] 로 같다. 나머지 파이프라인은 출처를 모른다.
"""
from __future__ import annotations

import json
from datetime import date

from core import config, log
from data_prep import youth_mapping
from data_prep.models import Policy

logger = log.get(__name__)


def today_int() -> int:
    return int(date.today().strftime("%Y%m%d"))


def _read_json(path) -> list | dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _load_sample() -> list[Policy]:
    items = list(_read_json(config.path("sample_policies")))
    manual = config.path("manual_policies")
    if manual.exists():
        items += list(_read_json(manual))
    return [Policy(**it) for it in items]


def _load_api() -> list[Policy]:
    raw = config.path("raw_policies")
    if not raw.exists():
        raise FileNotFoundError(f"{raw} 가 없습니다. 먼저 `python -m scripts.fetch_youth_policies` 를 실행하세요.")
    data = _read_json(raw)
    fetched_at = data.get("fetched_at") if isinstance(data, dict) else None
    items = data.get("items", []) if isinstance(data, dict) else data
    out = []
    for it in items:
        try:
            out.append(youth_mapping.to_policy(it, fetched_at))
        except Exception as e:  # 한 건 매핑 실패로 전체를 멈추지 않는다
            logger.warning("정책 매핑 실패 plcyNo=%s: %s", it.get("plcyNo"), e)
    return out


def _load_gov24() -> list[Policy]:
    from collectors import gov24_mapping

    raw = config.path("raw_gov24_policies")
    if not raw.exists():
        raise FileNotFoundError(f"{raw} 가 없습니다. 먼저 `python -m scripts.fetch_gov24_policies` 를 실행하세요.")
    data = _read_json(raw)
    return [gov24_mapping.to_policy(it, data.get("fetched_at")) for it in data.get("items", [])]


def load_policies(source: str | None = None, exclude_closed: bool | None = None) -> list[Policy]:
    source = source or config.get("data.policy_source", "sample")
    loader = {"sample": _load_sample, "api": _load_api, "gov24": _load_gov24}.get(source)
    if loader is None:
        raise ValueError(f"알 수 없는 policy_source: {source}")
    policies = loader()

    # 같은 ID 중복 제거 (뒤에 온 것이 우선)
    by_id = {p.policy_id: p for p in policies if p.policy_id and p.name}
    policies = list(by_id.values())

    if exclude_closed if exclude_closed is not None else config.get("data.exclude_closed", True):
        today = today_int()
        before = len(policies)
        policies = [p for p in policies if not p.is_closed(today)]
        logger.info("마감 정책 %d건 제외 (기준일 %s)", before - len(policies), today)
    logger.info("정책 로드: source=%s, %d건", source, len(policies))
    return policies
