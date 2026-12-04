"""FastAPI 앱 — 화면(web/)과 API(/api)를 분리해 서빙한다.

    uvicorn api.main:app --reload --port 8000
    → http://localhost:8000

배포(도커) 시: .env 의 ACCESS_CODE 로 접속 코드, RATE_LIMIT_PER_HOUR · DAILY_LLM_REQUEST_CAP 으로 사용량 제한,
DAILY_REFRESH_HOUR 로 매일 정책 갱신 (api/security.py, api/scheduler.py)
"""
from __future__ import annotations

import hmac

from fastapi import Body, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from api import scheduler, security
from api.routes import router
from core import config, log
from core.errors import AppError

logger = log.get(__name__)
WEB = config.ROOT / "web"

app = FastAPI(title="청년정책 RAG 길잡이", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
app.include_router(router)
app.middleware("http")(security.guard)       # 접속 코드 · 사용량 제한 (가장 바깥에서 먼저 확인)


@app.on_event("startup")
def _startup():
    if not security.access_code():
        logger.warning("ACCESS_CODE 가 비어 있어 접속 코드 없이 열려 있습니다. 공유 배포라면 .env 에 설정하세요.")
    scheduler.start()


@app.exception_handler(AppError)
async def app_error(_: Request, e: AppError):
    return JSONResponse(e.to_dict(), status_code=e.status)


@app.exception_handler(RequestValidationError)
async def bad_request(_: Request, e: RequestValidationError):
    logger.info("요청 검증 실패: %s", e.errors()[:3])
    return JSONResponse(AppError("BAD_REQUEST").to_dict(), status_code=422)


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, e: StarletteHTTPException):
    code = {404: "NOT_FOUND", 405: "BAD_REQUEST"}.get(e.status_code, "BAD_REQUEST")
    message = "요청한 주소를 찾을 수 없습니다." if e.status_code == 404 else AppError("BAD_REQUEST").message
    return JSONResponse({"error_code": code, "message": message}, status_code=e.status_code)


@app.exception_handler(Exception)
async def unknown_error(request: Request, e: Exception):
    # 스택트레이스는 서버 로그에만. 화면에는 코드와 안내 문구만.
    logger.exception("처리되지 않은 오류: %s %s", request.method, request.url.path)
    return JSONResponse(AppError("INTERNAL").to_dict(), status_code=500)


@app.middleware("http")
async def no_stale_frontend(request: Request, call_next):
    # 화면 파일(HTML·JS·CSS)은 매번 서버에 새 버전인지 확인하게 한다.
    # 그대로 두면 브라우저가 예전 index.html 을 캐시에서 쓰고 새 app.js 와 섞여 화면이 깨진다.
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


pdf_dir = config.path("pdf_dir")
pdf_dir.mkdir(parents=True, exist_ok=True)
app.mount("/pdf", StaticFiles(directory=pdf_dir), name="pdf")
app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(WEB / "index.html")


@app.get("/login", include_in_schema=False)
def login_page():
    return FileResponse(WEB / "login.html")


@app.post("/api/login", include_in_schema=False)
def login(request: Request, code: str = Body(..., embed=True, max_length=100)):
    ip = security.client_ip(request)
    if security.limiter.login_blocked(ip):
        return JSONResponse({"error_code": "RATE_LIMITED", "message": "여러 번 틀렸어요. 10분 뒤에 다시 시도해 주세요."}, status_code=429)
    if not security.access_code() or not hmac.compare_digest(code.strip().encode(), security.access_code().encode()):
        security.limiter.login_failed(ip)
        return JSONResponse({"error_code": "UNAUTHORIZED", "message": "접속 코드가 맞지 않습니다."}, status_code=401)
    resp = JSONResponse({"ok": True})
    resp.set_cookie(security.COOKIE, security.make_token(), max_age=security.COOKIE_DAYS * 86400,
                    httponly=True, samesite="lax", secure=request.url.scheme == "https")
    return resp


@app.post("/api/logout", include_in_schema=False)
def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(security.COOKIE)
    return resp
