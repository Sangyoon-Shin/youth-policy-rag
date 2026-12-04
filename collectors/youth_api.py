"""온통청년 청년정책 API 호출 → data/raw 저장. 필드 해석은 data_prep.youth_mapping 이 맡는다."""
from __future__ import annotations

from core import config, http, log
from data_prep import youth_mapping as ym

logger = log.get(__name__)


def available() -> bool:
    return bool(config.env("YOUTH_API_KEY"))


def fetch_page(page: int, size: int) -> dict:
    params = {ym.KEY_PARAM: config.env("YOUTH_API_KEY"), ym.PAGE_PARAM: page, ym.SIZE_PARAM: size, **ym.EXTRA_PARAMS}
    return http.get_json(ym.ENDPOINT, params, retry_status=(400, 403))


def fetch_all(page_size: int | None = None, max_pages: int | None = None) -> tuple[list[dict], dict]:
    """전체 페이지를 돌며 원본 항목을 모은다. (항목 목록, 첫 페이지 원본 응답)"""
    page_size = page_size or int(config.get("youth_api.page_size", 100))
    max_pages = max_pages or int(config.get("youth_api.max_pages", 60))
    items: list[dict] = []
    first: dict = {}
    total = None
    for page in range(1, max_pages + 1):
        payload = fetch_page(page, page_size)
        if page == 1:
            first = payload
        batch, total_count = ym.extract_items(payload)
        total = total or total_count
        items += batch
        logger.info("온통청년 %d쪽: %d건 (누적 %d / 전체 %s)", page, len(batch), len(items), total)
        if not batch or (total and len(items) >= total):
            break
    return items, first
