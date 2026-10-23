"""로그 설정. 상세 오류(스택트레이스)는 logs/app.log 에만 남긴다."""
from __future__ import annotations

import logging
import sys

from core import config

_configured = False


def setup(level: int = logging.INFO) -> None:
    global _configured
    if _configured:
        return
    log_dir = config.path("log_dir")
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")

    file_handler = logging.FileHandler(log_dir / "app.log", encoding="utf-8")
    file_handler.setFormatter(fmt)
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(file_handler)
    root.addHandler(console)
    # 외부 라이브러리 소음 줄이기
    for noisy in ("httpx", "httpcore", "openai", "chromadb", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    _configured = True


def get(name: str) -> logging.Logger:
    setup()
    return logging.getLogger(name)


def utf8_stdout() -> None:
    """Windows 콘솔(cp949)에서 한글·기호 출력이 깨지지 않게."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
