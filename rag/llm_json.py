"""구조화(JSON) 출력 호출: 파싱 실패 시 1회 재시도, 그래도 실패하면 안전한 기본값."""
from __future__ import annotations

import json
import re
from typing import Any, Callable

from langchain_core.messages import HumanMessage, SystemMessage

from core import log
from core.llm import get_chat

logger = log.get(__name__)


def parse_json(text: str) -> Any:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def call_json(system: str, user: str, default: Any, validate: Callable[[Any], bool] = lambda x: True,
              tag: str = "llm") -> Any:
    messages = [SystemMessage(system), HumanMessage(user)]
    for attempt in range(2):
        try:
            resp = get_chat().invoke(messages)
            data = parse_json(resp.content if isinstance(resp.content, str) else str(resp.content))
            if validate(data):
                return data
            logger.warning("[%s] 형식 검증 실패 (시도 %d)", tag, attempt + 1)
        except (json.JSONDecodeError, ValueError) as e:
            logger.warning("[%s] JSON 파싱 실패 (시도 %d): %s", tag, attempt + 1, e)
        messages = messages[:2] + [HumanMessage("JSON 한 개만, 설명 없이 다시 출력해.")]
    logger.warning("[%s] 기본값으로 대체", tag)
    return default
