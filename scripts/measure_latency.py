"""평균 응답 시간 측정 → docs/eval/latency.json + docs/metrics.md

    python -m scripts.measure_latency --limit 50

- 첫 질문: 처음 묻는 질문 → 검색어 추출 · 후보 검색 · 선별 · 링크 탐색 · 수집 · 색인 · 답변까지 전부
- 다시 묻기: 같은 질문을 한 번 더 → 수집 캐시 사용, 근거 검색 · 답변 생성만
LLM(chat) 호출 수를 세어 --limit 에 닿으면 남은 질문은 건너뛴다. 실제 서비스 경로(services.qa.ask)를 그대로 쓴다.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import datetime

from core import config, log
from scripts._llm_budget import BudgetExceeded, budget
from services.qa import ask

QUESTIONS = [
    ("20260710005400113256", "구직촉진수당은 한 달에 얼마씩 받을 수 있어?"),
    ("20260922005400113545", "대출 금리가 어떻게 돼?"),
    ("20260923005400113576", "보증 신청은 어디서 해?"),
    ("20260918005400113434", "인턴 기간은 얼마나 돼?"),
    ("20260714005400113259", "신청 자격이 어떻게 돼?"),
    ("20260429005400212904", "지원 금액이 얼마야?"),
    ("20260326005400212286", "정장은 몇 번까지 빌릴 수 있어?"),
    ("20240418005400200013", "어떤 시험 응시료를 지원해?"),
    ("20260406005400212472", "환급 비율이 얼마야?"),
    ("20260527005400113224", "응시료를 얼마나 지원해 줘?"),
]


def one(pid: str, q: str) -> dict:
    before = budget.calls
    t0 = time.perf_counter()
    r = ask(pid, q)
    return {"total_sec": round(time.perf_counter() - t0, 2), "collect_sec": r["timing"]["collect_sec"],
            "generate_sec": r["timing"]["generate_sec"], "llm_calls": budget.calls - before,
            "cached": r["collect"]["cached"], "citations": len(r["citations"])}


def stats(xs: list[float]) -> dict:
    if not xs:
        return {}
    s = sorted(xs)
    return {"n": len(xs), "mean": round(statistics.mean(xs), 2), "median": round(statistics.median(xs), 2),
            "p90": round(s[min(len(s) - 1, int(len(s) * 0.9))], 2), "max": round(max(xs), 2)}


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=50, help="LLM 호출 한도")
    a = ap.parse_args()
    budget.start(a.limit)

    rows = []
    for i, (pid, q) in enumerate(QUESTIONS, 1):
        # 다시 묻기는 LLM 1회(답변)만 쓰므로, 첫 질문을 하려면 최대 5회 + 다시 묻기 1회 여유가 있어야 한다
        if budget.left() < 6:
            print(f"[{i}] LLM 호출 한도에 가까워 중단 (사용 {budget.calls}/{a.limit})")
            break
        try:
            first = one(pid, q)
            again = one(pid, q)
        except BudgetExceeded as e:
            print(f"[{i}] {e}")
            break
        rows.append({"policy_id": pid, "question": q, "first": first, "again": again})
        print(f"[{i:2}] 첫 질문 {first['total_sec']:5.1f}s (수집 {first['collect_sec']:4.1f} · 생성 {first['generate_sec']:4.1f} · LLM {first['llm_calls']}회)"
              f" | 다시 {again['total_sec']:4.1f}s (LLM {again['llm_calls']}회) | {q}")

    summary = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M"), "model": config.get("llm.chat_model"), "llm_calls": budget.calls,
        "first_total": stats([r["first"]["total_sec"] for r in rows]),
        "first_collect": stats([r["first"]["collect_sec"] for r in rows]),
        "first_generate": stats([r["first"]["generate_sec"] for r in rows]),
        "again_total": stats([r["again"]["total_sec"] for r in rows]),
        "first_llm_calls_avg": round(statistics.mean([r["first"]["llm_calls"] for r in rows]), 1) if rows else None,
    }
    out = config.ROOT / "docs" / "eval"
    out.mkdir(parents=True, exist_ok=True)
    (out / "latency.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))

    f, g = summary["first_total"], summary["again_total"]
    if f:
        m = config.ROOT / "docs" / "metrics.md"
        text = m.read_text(encoding="utf-8") if m.exists() else "# RAG 성능 지표 기록\n"
        if "## 응답 시간" not in text:
            text = text.rstrip() + ("\n\n## 응답 시간\n\n`python -m scripts.measure_latency` · 실제 서비스 경로(수집 → 검색 → 답변) · 세부: `docs/eval/latency.json`\n\n"
                                    "| 일시 | 질문 수 | 첫 질문 평균 | 첫 질문 중앙값 | 첫 질문 p90 | 첫 질문 최대 | 수집 평균 | 생성 평균 | 다시 묻기 평균 | 첫 질문 LLM 호출 평균 |\n"
                                    "|---|---|---|---|---|---|---|---|---|---|\n")
        text = text.rstrip("\n") + (f"\n| {summary['at']} | {f['n']} | {f['mean']}s | {f['median']}s | {f['p90']}s | {f['max']}s | "
                                    f"{summary['first_collect']['mean']}s | {summary['first_generate']['mean']}s | {g['mean']}s | "
                                    f"{summary['first_llm_calls_avg']}회 |\n")
        m.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
