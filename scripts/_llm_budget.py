"""측정 스크립트용 LLM 호출 계수기 — 크레딧 한도를 넘지 않게 호출 수를 세고, 한도에 닿으면 멈춘다.

    from scripts._llm_budget import budget
    budget.start(limit=50)
    ...
    budget.calls   # 지금까지 chat 호출 수
"""
from __future__ import annotations

from langchain_openai import ChatOpenAI


class BudgetExceeded(RuntimeError):
    pass


class _Budget:
    def __init__(self):
        self.calls = 0
        self.limit: int | None = None
        self._orig = None

    def start(self, limit: int) -> None:
        self.calls, self.limit = 0, limit
        if self._orig is None:
            self._orig = ChatOpenAI.invoke
            budget_ref = self

            def counted(model_self, *args, **kwargs):
                if budget_ref.limit is not None and budget_ref.calls >= budget_ref.limit:
                    raise BudgetExceeded(f"LLM 호출 한도 {budget_ref.limit}회 도달")
                budget_ref.calls += 1
                return budget_ref._orig(model_self, *args, **kwargs)

            ChatOpenAI.invoke = counted

    def left(self) -> int:
        return (self.limit or 0) - self.calls


budget = _Budget()
