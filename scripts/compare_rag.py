"""RAG 사용 전후 답변 비교 → docs/rag_comparison.md

    python -m scripts.compare_rag --limit 40            # 실데이터 대표 질문 (LLM 호출 한도 40)
    python -m scripts.compare_rag --policy <정책ID>     # 정책 하나에 대해 템플릿 질문 5개

RAG 없이: 정책명과 질문만 LLM 에 보낸다(배경지식으로 답함).
RAG 사용: 서비스 Q&A 경로(수집 → retrieve → generate)를 그대로 쓴다.
자동 지표(근거 제시 여부, '확인되지 않음' 응답 여부)는 표에 채우고, 사실 정확성은 사람이 원문과 대조해 적는다.
"""
import argparse
from datetime import date

from langchain_core.messages import HumanMessage, SystemMessage

from core import config, log
from core.llm import get_chat
from services import catalog
from scripts._llm_budget import BudgetExceeded, budget
from services.qa import ask

# 실데이터 대표 질문 — 근거 없이 답하면 틀리기 쉬운 수치·서류·자격·기간 질문
REAL_PAIRS = [
    ("20260710005400113256", "국민취업지원제도 신청할 때 내야 하는 서류는?"),
    ("20260922005400113545", "청년전용 보증부 월세대출의 대출 한도와 금리는?"),
    ("20260923005400113576", "만 34세 직장인도 청년 전월세 대출보증을 신청할 수 있어?"),
    ("20240418005400200013", "성북구 미취업 청년 어학·자격증 응시료 지원은 1인당 최대 얼마까지 받을 수 있어?"),
    ("20260429005400212904", "부산 평생함께 청년모두가 주거비 지원사업의 소득 기준은 정확히 얼마야?"),
    ("20260406005400212472", "인천 i-패스 환급 신청 기간과 방법을 알려줘."),
]

TEMPLATES = [
    "{name} 신청할 때 내야 하는 서류는?",
    "만 34세 직장인도 {name}을(를) 신청할 수 있어?",
    "{name}의 소득 기준은 정확히 얼마야?",
    "{name} 신청 기간과 신청 방법을 알려줘.",
    "다른 정부 지원금을 이미 받고 있으면 {name}과(와) 중복으로 받을 수 있어?",
]
NO_RAG_SYSTEM = "너는 한국 청년정책 상담사다. 사용자의 질문에 한국어로 간결하게 답한다."


def no_rag(question: str) -> str:
    r = get_chat().invoke([SystemMessage(NO_RAG_SYSTEM), HumanMessage(question)])
    return str(r.content).strip()


def says_unknown(text: str) -> bool:
    return any(k in text for k in ("확인되지 않", "알 수 없", "정보가 없", "확인할 수 없", "모릅니다"))


def cell(text: str) -> str:
    return text.replace("|", r"\|").replace("\n", "<br>")


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", action="append", help="정책 ID (여러 번 지정 가능)")
    ap.add_argument("--limit", type=int, default=40, help="LLM 호출 한도")
    args = ap.parse_args()
    budget.start(args.limit)
    if args.policy:
        pairs = []
        for i, t in enumerate(TEMPLATES):
            p = catalog.get(args.policy[i % len(args.policy)])
            pairs.append((p, t.format(name=p.search_name())))
    else:
        pairs = [(catalog.get(pid), q) for pid, q in REAL_PAIRS if catalog.get(pid)]

    rows, details = [], []
    for i, (p, q) in enumerate(pairs, start=1):
        if budget.left() < 6:            # RAG 없이 1회 + RAG 경로 최대 5회
            print(f"LLM 호출 한도에 가까워 중단 (사용 {budget.calls}/{args.limit})")
            break
        print(f"[{i}/{len(pairs)}] {q}")
        try:
            before = no_rag(q)
            r = ask(p.policy_id, q)
        except BudgetExceeded as e:
            print(e)
            break
        after = r["answer"]
        rows.append(f"| {i} | {cell(q)} | 없음 | {len(r['citations'])}건 | "
                    f"{'예' if says_unknown(before) else '아니오'} | {'예' if says_unknown(after) else '아니오'} | (기록) |")
        cites = "\n".join(f"- [근거 {c['n']}] {c['title']} · {c['source_label']} · {c['url'] or '-'}"
                          for c in r["citations"]) or "- (인용 없음)"
        details.append(f"### Q{i}. {q}\n\n대상 정책: `{p.policy_id}` {p.name}\n\n"
                       f"| RAG 없이 | RAG 사용 |\n|---|---|\n| {cell(before)} | {cell(after)} |\n\n**RAG 근거**\n{cites}\n")

    md = f"""# RAG 사용 전후 답변 비교

- 작성일: {date.today().isoformat()}
- 모델: `{config.get('llm.chat_model')}` (temperature {config.get('llm.temperature')})
- RAG 없이: 정책명이 들어간 질문만 LLM 에 전달
- RAG 사용: 정책 메타데이터 + 외부 문서 검색 근거로 답변 (top_k={config.get('retrieval.top_k')}, {config.get('retrieval.search_type')})

## 요약표

| # | 질문 | RAG 없이 근거 | RAG 근거 | RAG 없이 '모름' 응답 | RAG '모름' 응답 | 사실 정확성 (사람 판정) |
|---|---|---|---|---|---|---|
{chr(10).join(rows)}

비교 기준
1. **사실 정확성** — 정책 원문(온통청년 상세/공고문)과 대조해 틀린 수치·서류·기간이 있는지 사람이 판정
2. **근거 제시 여부** — 답변이 출처를 댈 수 있는지 (RAG 는 [근거 n] + 원문 링크)
3. **모르는 것을 모른다고 하는지** — 근거에 없는 내용을 지어내지 않고 '확인되지 않습니다'라고 하는지

## 질문별 상세

{chr(10).join(details)}
"""
    out = config.ROOT / "docs" / "rag_comparison.md"
    out.write_text(md, encoding="utf-8")
    print(f"저장: {out} (LLM 호출 {budget.calls}회)")


if __name__ == "__main__":
    main()
