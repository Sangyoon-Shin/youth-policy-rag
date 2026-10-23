"""매일 정책 갱신 — DAILY_REFRESH_HOUR(0~23, 서울 시간)에 온통청년 정책을 다시 받아 색인한다.

- 새 정책은 추가, 마감된 정책은 색인에서 삭제, 내용이 바뀐 정책만 다시 임베딩 (store/indexer.py)
- 서버 프로세스 안의 스레드로 돈다 (ChromaDB 파일을 두 프로세스가 동시에 쓰지 않게)
- 환경변수를 비워 두면 동작하지 않는다
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import date, datetime, timedelta

from core import config, log

logger = log.get(__name__)
_started = False


def refresh_policies() -> dict:
    from collectors import youth_api
    from data_prep.loaders import load_policies
    from store.indexer import index_policies

    if not youth_api.available():
        logger.warning("정책 갱신 건너뜀: YOUTH_API_KEY 없음")
        return {}
    items, _ = youth_api.fetch_all()
    raw = config.path("raw_policies")
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps({"fetched_at": date.today().isoformat(), "source": "온통청년 청년정책 API",
                               "count": len(items), "items": items}, ensure_ascii=False), encoding="utf-8")
    result = index_policies(load_policies(), progress=lambda m: logger.info("%s", m))
    logger.info("정책 갱신 완료: 수집 %d건 → %s", len(items), result)
    return result


def _seconds_until(hour: int) -> float:
    now = datetime.now()
    nxt = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


def _loop(hour: int) -> None:
    while True:
        time.sleep(_seconds_until(hour))
        try:
            refresh_policies()
        except Exception:
            logger.exception("정책 갱신 실패 — 다음 날 다시 시도")


def start() -> None:
    global _started
    value = (os.environ.get("DAILY_REFRESH_HOUR") or "").strip()
    if _started or not value.isdigit() or not 0 <= int(value) <= 23:
        return
    _started = True
    threading.Thread(target=_loop, args=(int(value),), daemon=True, name="policy-refresh").start()
    logger.info("매일 %s시 정책 갱신 예약", value)
