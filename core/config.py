"""설정 로드: config.yaml + .env

- 키 값은 환경변수로만 읽고, 어디에도 출력하지 않는다.
- 숫자 설정은 config.yaml 에서만 읽는다. 검증 스크립트는 override() 로 일시적으로 바꿀 수 있다.
"""
from __future__ import annotations

import copy
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_BASE_URL = "https://gms.ssafy.io/gmsapi/api.openai.com/v1/"
DEFAULT_CHAT_MODEL = "gpt-5.4-nano"
DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_ANSWER_MODEL = "gpt-6.1-sol"     # 답변 생성만 (보조 호출은 CHAT_MODEL)

_ENV_PATTERN = re.compile(r"\$\{(\w+)\}")
_ENV_DEFAULTS = {"CHAT_MODEL": DEFAULT_CHAT_MODEL, "EMBEDDING_MODEL": DEFAULT_EMBEDDING_MODEL, "ANSWER_MODEL": DEFAULT_ANSWER_MODEL}


def _substitute(value: Any) -> Any:
    if isinstance(value, str):
        return _ENV_PATTERN.sub(lambda m: env(m.group(1)) or _ENV_DEFAULTS.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _substitute(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_substitute(v) for v in value]
    return value


@lru_cache(maxsize=1)
def _load_yaml() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return _substitute(yaml.safe_load(f) or {})


_overrides: dict = {}


def settings() -> dict:
    """config.yaml 내용(+ override)을 dict 로 돌려준다."""
    data = copy.deepcopy(_load_yaml())
    for dotted, value in _overrides.items():
        node = data
        *parents, last = dotted.split(".")
        for p in parents:
            node = node.setdefault(p, {})
        node[last] = value
    return data


def get(dotted: str, default: Any = None) -> Any:
    node: Any = settings()
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def override(**pairs: Any) -> None:
    """검증용: override(**{"retrieval.top_k": 3}) 처럼 실행 중에만 값을 바꾼다."""
    _overrides.update(pairs)


def clear_overrides() -> None:
    _overrides.clear()


def reload() -> None:
    _load_yaml.cache_clear()


def path(key: str) -> Path:
    """paths.<key> 를 프로젝트 루트 기준 절대경로로."""
    p = Path(get(f"paths.{key}"))
    return p if p.is_absolute() else (ROOT / p).resolve()


def env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def openai_key() -> str:
    # GMS_KEY 라는 이름도 허용
    return env("OPENAI_API_KEY") or env("GMS_KEY")


def openai_base_url() -> str:
    return env("OPENAI_BASE_URL") or DEFAULT_BASE_URL


def key_status() -> dict[str, bool]:
    """키 존재 여부만 bool 로. 값은 절대 돌려주지 않는다."""
    return {
        "openai": bool(openai_key()),
        "youth": bool(env("YOUTH_API_KEY")),
        "gov24": bool(env("GOV24_API_KEY")),
        "wiki_contact": bool(env("WIKI_CONTACT_EMAIL")),
    }


KEY_ENV_NAMES = {
    "openai": "OPENAI_API_KEY",
    "youth": "YOUTH_API_KEY",
    "gov24": "GOV24_API_KEY",
    "wiki_contact": "WIKI_CONTACT_EMAIL",
}
