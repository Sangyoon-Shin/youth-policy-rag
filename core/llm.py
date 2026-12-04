"""LLM / 임베딩 팩토리. GMS(OpenAI 호환) base_url 을 사용한다."""
from __future__ import annotations

from functools import lru_cache

from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from core import config
from core.errors import missing_key_error


def _require_key() -> str:
    key = config.openai_key()
    if not key:
        raise missing_key_error(["OPENAI_API_KEY"])
    return key


@lru_cache(maxsize=4)
def _chat(model: str, temperature) -> ChatOpenAI:
    kwargs = dict(model=model, api_key=_require_key(), base_url=config.openai_base_url(), timeout=90, max_retries=2)
    if temperature is not None:
        kwargs["temperature"] = temperature
    return ChatOpenAI(**kwargs)


def get_chat() -> ChatOpenAI:
    return _chat(config.get("llm.chat_model"), config.get("llm.temperature"))


def get_answer_chat() -> ChatOpenAI:
    """답변 생성 전용 — llm.answer_model 이 있으면 그 모델, 없으면 get_chat() 과 같다."""
    model = config.get("llm.answer_model")
    if not model:
        return get_chat()
    return _chat(model, config.get("llm.answer_temperature"))


def get_judge() -> ChatOpenAI:
    """평가 전용 심사관 모델 (scripts/eval_answers.py). 답변 모델보다 큰 모델을 쓴다."""
    return _chat(config.get("eval.judge_model"), None)


@lru_cache(maxsize=2)
def _embeddings(model: str) -> OpenAIEmbeddings:
    return OpenAIEmbeddings(
        model=model,
        api_key=_require_key(),
        base_url=config.openai_base_url(),
        chunk_size=100,
        check_embedding_ctx_length=False,  # 한국어 텍스트를 토큰 배열이 아닌 문자열로 보냄
    )


def get_embeddings() -> OpenAIEmbeddings:
    return _embeddings(config.get("llm.embedding_model"))
