"""배포용 보호 장치 — 소수 인원이 쓰는 서버를 전제로 한 간단한 접근 제어와 사용량 제한.

1) 접속 코드 (ACCESS_CODE)
   - .env 에 ACCESS_CODE 를 넣으면 /login 에서 코드를 입력한 사람만 화면·API 를 쓸 수 있다.
   - 통과하면 서명된 쿠키(HttpOnly, 7일)를 준다. 서명 키는 SESSION_SECRET (없으면 ACCESS_CODE 로 대신).
   - ACCESS_CODE 가 비어 있으면 보호를 끈다 (로컬 개발용).
2) 사용량 제한 — LLM 을 부르는 요청(질문·자격 판정·정책 찾기)만 센다
   - 사람(IP)별 시간당 RATE_LIMIT_PER_HOUR 회 (기본 20)
   - 서버 전체 하루 DAILY_LLM_REQUEST_CAP 회 (기본 150) — GMS 크레딧이 바닥나지 않게
   - 메모리에 세므로 프로세스 1개(--workers 1) 기준이다. 서버를 다시 켜면 초기화된다.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time
from collections import defaultdict, deque
from datetime import date

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse

from core import log

logger = log.get(__name__)

COOKIE = "ypr_access"
COOKIE_DAYS = 7
LLM_PATHS = ("/api/chat", "/api/explore", "/api/eligibility")      # /api/chat/stream 포함
OPEN_PATHS = ("/login", "/api/login", "/api/health")               # 접속 코드 없이 열리는 주소


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def access_code() -> str:
    return (os.environ.get("ACCESS_CODE") or "").strip()


def _secret() -> bytes:
    return ((os.environ.get("SESSION_SECRET") or "").strip() or access_code()).encode("utf-8")


def make_token() -> str:
    """접속 코드를 바꾸면 기존 쿠키는 모두 무효가 된다 (서명에 코드가 들어감)."""
    expires = int(time.time()) + COOKIE_DAYS * 86400
    msg = f"{expires}:{hashlib.sha256(access_code().encode()).hexdigest()[:16]}"
    sig = hmac.new(_secret(), msg.encode(), hashlib.sha256).hexdigest()
    return f"{msg}:{sig}"


def valid_token(token: str | None) -> bool:
    if not token:
        return False
    try:
        expires, code_hash, sig = token.split(":")
    except ValueError:
        return False
    msg = f"{expires}:{code_hash}"
    good = hmac.new(_secret(), msg.encode(), hashlib.sha256).hexdigest()
    return (hmac.compare_digest(sig, good) and int(expires) > time.time()
            and code_hash == hashlib.sha256(access_code().encode()).hexdigest()[:16])


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ── 사용량 제한 ─────────────────────────────────────────────
class _Limiter:
    def __init__(self):
        self.lock = threading.Lock()
        self.per_ip: dict[str, deque] = defaultdict(deque)
        self.day = date.today()
        self.day_count = 0
        self.login_fail: dict[str, deque] = defaultdict(deque)

    def check_llm(self, ip: str) -> str | None:
        """허용되면 None, 막히면 사용자에게 보여줄 문장."""
        per_hour = _env_int("RATE_LIMIT_PER_HOUR", 20)
        daily_cap = _env_int("DAILY_LLM_REQUEST_CAP", 150)
        now = time.time()
        with self.lock:
            if date.today() != self.day:
                self.day, self.day_count = date.today(), 0
            q = self.per_ip[ip]
            while q and now - q[0] > 3600:
                q.popleft()
            if daily_cap > 0 and self.day_count >= daily_cap:
                return f"오늘 서비스 전체 질문 한도({daily_cap}회)를 모두 썼습니다. 내일 다시 이용해 주세요."
            if per_hour > 0 and len(q) >= per_hour:
                wait = int((3600 - (now - q[0])) // 60) + 1
                return f"질문이 너무 많아요. 약 {wait}분 뒤에 다시 시도해 주세요. (1시간에 {per_hour}회)"
            q.append(now)
            self.day_count += 1
            return None

    def login_blocked(self, ip: str) -> bool:
        now = time.time()
        with self.lock:
            q = self.login_fail[ip]
            while q and now - q[0] > 600:
                q.popleft()
            return len(q) >= 5                      # 10분에 5번 틀리면 잠시 막음

    def login_failed(self, ip: str) -> None:
        with self.lock:
            self.login_fail[ip].append(time.time())

    def status(self) -> dict:
        with self.lock:
            return {"today": self.day.isoformat(), "llm_requests_today": self.day_count,
                    "daily_cap": _env_int("DAILY_LLM_REQUEST_CAP", 150)}


limiter = _Limiter()


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error_code": code, "message": message}, status_code=status)


async def guard(request: Request, call_next):
    """접속 코드 확인 → LLM 요청 사용량 제한 → 다음 처리"""
    path = request.url.path
    if access_code() and not path.startswith(OPEN_PATHS) and not valid_token(request.cookies.get(COOKIE)):
        if path.startswith("/api/"):
            return _error(401, "UNAUTHORIZED", "접속 코드가 필요합니다. 다시 로그인해 주세요.")
        return RedirectResponse("/login", status_code=303)

    if request.method == "POST" and path.startswith(LLM_PATHS):
        msg = limiter.check_llm(client_ip(request))
        if msg:
            logger.info("사용량 제한 %s %s", client_ip(request), path)
            return _error(429, "RATE_LIMITED", msg)
    return await call_next(request)
