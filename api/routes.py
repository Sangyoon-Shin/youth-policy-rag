"""API 라우트. 오류는 {error_code, message} 형식으로만 내보낸다.

POST /api/chat/stream 은 SSE 로 status → collect → answer → citations → done (또는 error) 순서로 보낸다.
"""
from __future__ import annotations

import json
import queue
import threading

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from api.schemas import ChatRequest, EligibilityRequest, ExploreRequest
from collectors import cache
from core import config, log
from core.errors import AppError
from data_prep import filters
from data_prep.disclaimer import DISCLAIMER
from api import security
from services import catalog, eligibility, explore, qa, topics
from store import chroma_store as cs

logger = log.get(__name__)
router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    keys = config.key_status()
    return {
        "meta_count": cs.count(cs.META),
        "docs_count": cs.count(cs.DOCS),
        "keys": {k: keys[k] for k in ("openai", "youth", "gov24")},
        "missing_keys": [config.KEY_ENV_NAMES[k] for k in ("openai",) if not keys[k]],
        "policy_source": config.get("data.policy_source"),
        "search_type": config.get("retrieval.search_type"),
        "disclaimer": DISCLAIMER,
        "usage": security.limiter.status(),          # 오늘 LLM 요청 수 / 하루 상한
    }


@router.get("/options")
def options():
    return {**eligibility.profile_options(), "categories": filters.CATEGORIES}


@router.get("/policies")
def policies(q: str = "", limit: int = 20):
    return catalog.search(q, max(1, min(limit, 100)))


@router.get("/topics")
def topic_list():
    return topics.list_topics()


@router.get("/topics/{key}/policies")
def topic_policies(key: str, page: int = 1, size: int = 10, sido: str = ""):
    r = topics.policies(key, page, max(1, min(size, 30)), sido or None)
    if r is None:
        raise AppError("BAD_REQUEST", "알 수 없는 카테고리입니다.", status=404)
    return r


@router.get("/policies/{policy_id}")
def policy_detail(policy_id: str):
    p = catalog.get(policy_id)
    if not p:
        raise AppError("POLICY_NOT_FOUND", status=404)
    return catalog.detail(p)


@router.get("/policies/{policy_id}/collect-log")
def collect_log(policy_id: str, limit: int = 5):
    """검색어·선별·버려진 후보. 프롬프트 내용은 담지 않는다."""
    return cache.read_log(policy_id, max(1, min(limit, 20)))


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
def chat_stream(req: ChatRequest):
    q: queue.Queue = queue.Queue()

    def work():
        try:
            r = qa.ask(req.policy_id, req.question.strip(), progress=lambda m: q.put(("status", {"message": m})),
                       options=req.options())
            q.put(("collect", r["collect"]))
            q.put(("answer", {k: r[k] for k in ("answer", "no_citation", "notices", "timing", "evidence_count")}))
            q.put(("citations", {"citations": r["citations"]}))
            q.put(("done", {}))
        except AppError as e:
            logger.info("chat 안내 오류: %s", e.code)
            q.put(("error", e.to_dict()))
        except Exception:
            logger.exception("chat 처리 실패 policy=%s", req.policy_id)
            q.put(("error", AppError("LLM_FAILED").to_dict()))
        finally:
            q.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream():
        while (item := q.get()) is not None:
            yield _sse(*item)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat")
def chat(req: ChatRequest):
    return qa.ask(req.policy_id, req.question.strip(), options=req.options())


@router.post("/explore")
def explore_route(req: ExploreRequest):
    return explore.explore(req.query.strip(), topic=req.topic)


@router.post("/eligibility")
def eligibility_route(req: EligibilityRequest):
    return eligibility.check(req.policy_id, req.profile.model_dump())
