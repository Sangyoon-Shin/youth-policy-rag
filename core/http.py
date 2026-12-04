"""공용 HTTP 클라이언트 (외부 API 예절)

- 같은 호스트에 대한 호출 사이에 request_interval_sec 이상 간격을 둔다.
- 429 / 5xx / 연결 오류는 지수 백오프로 max_retries 회까지 재시도한다. Retry-After 가 있으면 따른다.
- 위키백과 등 출처가 요구하는 식별 정보(User-Agent 연락처)를 붙인다.
- 요청 URL 을 로그에 남길 때 키 파라미터는 가린다.
"""
from __future__ import annotations

import threading
import time
from urllib.parse import urlparse

import requests

from core import config, log

logger = log.get(__name__)

_SECRET_PARAMS = {"serviceKey", "apiKeyNm", "openApiVlak", "api_key", "key"}
_last_call: dict[str, float] = {}
_ssl_failed: set[str] = set()   # 인증서 오류가 난 호스트 — 다시 시도해도 고쳐지지 않으므로 이번 실행 동안 건너뛴다
_down: set[str] = set()         # 웹페이지(quick) 요청에서 접속 불가·서버 오류였던 호스트 — 이번 실행 동안 건너뛴다
_lock = threading.Lock()


class HttpError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def user_agent() -> str:
    contact = config.env("WIKI_CONTACT_EMAIL")
    base = "YouthPolicyRAG/0.1 (personal project"
    return f"{base}; contact: {contact}) python-requests" if contact else f"{base}) python-requests"


def _wait_turn(host: str) -> None:
    interval = float(config.get("collect.request_interval_sec", 1.0))
    with _lock:
        now = time.monotonic()
        wait = _last_call.get(host, 0) + interval - now
        _last_call[host] = max(now, _last_call.get(host, 0) + interval)
    if wait > 0:
        time.sleep(wait)


def _safe_params(params: dict | None) -> dict:
    return {k: ("***" if k in _SECRET_PARAMS else v) for k, v in (params or {}).items()}


def _get(url: str, params: dict | None, headers: dict, retry_status: tuple[int, ...], quick: bool = False) -> requests.Response:
    """quick=True (링크 탐색으로 여는 기관 웹페이지): 짧게 기다리고 재시도하지 않는다.
    API 는 일시 오류가 잦아 재시도가 의미 있지만, 접속 안 되는 기관 페이지를 20초 × 4번 기다리면 답변이 수 분 늦어진다."""
    max_retries = 0 if quick else int(config.get("collect.max_retries", 3))
    backoff = float(config.get("collect.backoff_base_sec", 1.5))
    timeout = float(config.get("collect.page_timeout_sec", 8) if quick else config.get("collect.timeout_sec", 20))
    host = urlparse(url).netloc
    if host in _down:
        raise HttpError(f"{host} 접속 실패(이전 시도) — 건너뜀")
    hdrs = {"User-Agent": user_agent()}
    hdrs.update(headers)

    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        if host in _ssl_failed:
            raise HttpError(f"{host} 인증서 오류(이전 시도) — 건너뜀")
        _wait_turn(host)
        try:
            resp = requests.get(url, params=params, headers=hdrs, timeout=timeout)
            if resp.status_code == 200:
                return resp
            if quick and resp.status_code >= 500:
                _down.add(host)
                raise HttpError(f"HTTP {resp.status_code} from {host}", resp.status_code)
            if resp.status_code == 429 or resp.status_code >= 500 or resp.status_code in retry_status:
                retry_after = resp.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else backoff ** (attempt + 1)
                logger.warning("HTTP %s %s (%s) — %.1fs 후 재시도 %d/%d",
                               resp.status_code, host, _safe_params(params), delay, attempt + 1, max_retries)
                last_err = HttpError(f"HTTP {resp.status_code}")
                time.sleep(delay)
                continue
            raise HttpError(f"HTTP {resp.status_code} from {host}", resp.status_code)
        except requests.exceptions.SSLError as e:
            # 사이트 인증서 문제(중간 인증서 누락·만료 등)는 재시도해도 같으므로 한 번만 시도하고 건너뛴다
            _ssl_failed.add(host)
            logger.warning("인증서 오류 %s — 재시도 없이 건너뜀 (%s)", host, type(e).__name__)
            raise HttpError(f"{host} 인증서 오류") from e
        except (requests.ConnectionError, requests.Timeout) as e:
            last_err = e
            if quick:
                _down.add(host)
                logger.warning("접속 실패 %s (%s) — 재시도 없이 건너뜀", host, type(e).__name__)
                break
            delay = backoff ** (attempt + 1)
            logger.warning("요청 실패 %s (%s): %s — %.1fs 후 재시도", host, _safe_params(params), type(e).__name__, delay)
            time.sleep(delay)
    raise HttpError(f"{host} 호출 실패: {last_err}")


def get_json(url: str, params: dict | None = None, headers: dict | None = None,
             retry_status: tuple[int, ...] = ()) -> dict:
    """retry_status: 429·5xx 외에 재시도할 상태 코드 (예: 온통청년이 일시적으로 주는 400/403)"""
    resp = _get(url, params, {"Accept": "application/json", **(headers or {})}, retry_status)
    try:
        return resp.json()
    except ValueError as e:
        raise HttpError(f"JSON 아님: {urlparse(url).netloc}") from e


def get_text(url: str, params: dict | None = None, headers: dict | None = None, quick: bool = False) -> str:
    """HTML 문서용 (나무위키·기관 웹페이지). 404 는 HttpError(status=404) 로 올린다. quick 은 _get 설명 참고."""
    resp = _get(url, params, {"Accept": "text/html", **(headers or {})}, (), quick)
    # 헤더에 문자셋이 없으면 requests 가 ISO-8859-1 로 보므로, 본문으로 추정한 값(EUC-KR 등)을 쓴다
    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = resp.apparent_encoding or "utf-8"
    return resp.text
