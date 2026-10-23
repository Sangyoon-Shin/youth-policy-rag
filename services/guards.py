"""서비스 공통 사전 점검: 키 누락 / 색인 0건 / 정책 없음"""
from __future__ import annotations

from core import config
from core.errors import AppError, missing_key_error
from data_prep.models import Policy
from services import catalog
from store import chroma_store as cs


def require_ready() -> None:
    if not config.key_status()["openai"]:
        raise missing_key_error(["OPENAI_API_KEY"])
    if cs.count(cs.META) == 0 or not catalog.all_policies():
        raise AppError("INDEX_EMPTY", status=503)


def require_policy(policy_id: str) -> Policy:
    require_ready()
    p = catalog.get(policy_id)
    if not p:
        raise AppError("POLICY_NOT_FOUND", status=404)
    return p
