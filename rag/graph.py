"""LangGraph RAG: START → retrieve → generate → END"""
from __future__ import annotations

from functools import lru_cache
from typing import TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from core.llm import get_answer_chat
from rag import prompts
from rag.citations import cited_numbers
from rag.retrieve import format_evidence, retrieve


class RAGState(TypedDict, total=False):
    policy_id: str
    question: str
    options: dict          # {top_k, search_type} — 검증용 덮어쓰기
    evidence: list[dict]   # [{n, text, source_type, source_label, title, url, page, chunk_id}]
    answer: str
    cited: list[int]
    no_citation: bool


def retrieve_node(state: RAGState) -> dict:
    opts = state.get("options") or {}
    ev = retrieve(state["policy_id"], state["question"], opts.get("top_k"), opts.get("search_type"))
    return {"evidence": ev}


def generate_node(state: RAGState) -> dict:
    evidence = state["evidence"]
    if not evidence:
        return {"answer": "제공된 문서에서 확인되지 않습니다. 주관기관에 직접 문의해 주세요.", "cited": [], "no_citation": True}
    resp = get_answer_chat().invoke([
        SystemMessage(prompts.ANSWER_SYSTEM),
        HumanMessage(prompts.ANSWER_USER.format(evidence=format_evidence(evidence), question=state["question"])),
    ])
    answer = resp.content if isinstance(resp.content, str) else str(resp.content)
    cited = cited_numbers(answer, {e["n"] for e in evidence})
    return {"answer": answer.strip(), "cited": cited, "no_citation": not cited}


@lru_cache(maxsize=1)
def build_graph():
    g = StateGraph(RAGState)
    g.add_node("retrieve", retrieve_node)
    g.add_node("generate", generate_node)
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "generate")
    g.add_edge("generate", END)
    return g.compile()


def run(policy_id: str, question: str, options: dict | None = None) -> RAGState:
    return build_graph().invoke({"policy_id": policy_id, "question": question, "options": options or {}})
