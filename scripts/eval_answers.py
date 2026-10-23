"""답변 품질 평가 (LLM 심사관) — 청킹·Top-k·검색 방식 실험

    python -m scripts.eval_answers prepare                       # ① 문서 수집(실서비스 색인) + 정답 사실 작성
    python -m scripts.eval_answers run --label c1000             # ② 현재 config 로 평가
    python -m scripts.eval_answers run --label c250 --chunk 250/50 --gov24-field 250/50
    python -m scripts.eval_answers run --label c250-k10 --chunk 250/50 --top-k 10
    python -m scripts.eval_answers run --label c250-nb1 --chunk 250/50 --neighbors 1

① prepare: 평가 질문마다 평소처럼 문서를 수집해 두고(코퍼스 고정), 심사관 모델(eval.judge_model)이 그 정책의
   '전체' 문서(정책 정보 + 수집 문서 원문)를 읽어 완전한 답에 필요한 사실 목록을 만든다 → data/eval/answer_gold.json
   예외·제외 조건('단, ~는 제외')은 type=exception 으로 따로 표시한다. 사람이 열어 보고 고칠 수 있다.
② run: 실서비스 색인을 복사한 실험용 색인(eval.chroma_dir)에서 외부 문서만 지정한 청킹으로 다시 색인하고,
   질문마다 retrieve → generate 를 실행한 뒤 심사관이 사실별로 판정한다.

지표
- 근거 재현율   : 정답 사실 중 검색된 근거에 들어 있는 비율 (검색 성능)
- 답변 재현율   : 정답 사실 중 답변에 들어 있는 비율 (최종 품질)
- 예외 재현율   : type=exception 사실만 따로 본 답변 재현율 (멀리 떨어진 '단서 조항'을 놓치는지)
- 충실도        : 답변 주장 중 근거로 뒷받침되는 비율 (환각이 적을수록 높음)
- 근거 길이     : LLM 에 넣은 근거 글자 수 평균 (비용·속도)
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
from datetime import datetime
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from collectors import cache
from core import config, log
from core.llm import get_judge
from rag.llm_json import parse_json

ROOT = config.ROOT
SET_FILE = ROOT / "data" / "eval" / "answer_set.json"
GOLD_FILE = ROOT / "data" / "eval" / "answer_gold.json"
OUT_DIR = ROOT / "docs" / "eval"
METRICS = ROOT / "docs" / "metrics.md"
DOC_LIMIT, CORPUS_LIMIT = 12000, 40000

GOLD_SYSTEM = """너는 청년정책 답변 평가용 정답지를 만드는 심사관이다.
[문서 전체]는 이 정책에 대해 시스템이 가진 모든 자료다. [질문]에 완전하고 정확하게 답하려면 반드시 들어가야 할 사실을
문서에서만 골라 2~8개의 짧은 문장으로 적는다.
- 문서에 없는 내용은 쓰지 않는다. 질문과 관계없는 사실은 넣지 않는다.
- 사실 하나에는 한 가지 내용만 (수치·기간·서류명은 원문 그대로).
- type: core(질문의 핵심 답) | condition(자격·기간·금액 같은 조건) | exception(제외 대상, '단, ~인 경우', 중단 사유 같은 예외)
- source: 그 사실이 나온 문서 이름 (예: "정책 정보", "정부24: 국민취업지원제도", "나무위키: 국민취업지원제도")
JSON 한 개만: {"facts": [{"fact": "...", "type": "core", "source": "정책 정보"}]}"""

EVAL_SYSTEM = """너는 RAG 답변 평가 심사관이다. 판정은 엄격하고 일관되게 한다.
1) [정답 사실] 각각에 대해
   - in_context: [검색된 근거]에 그 사실이 (표현이 달라도 같은 뜻으로) 들어 있는가
   - in_answer : [답변]에 그 사실이 들어 있는가 (수치가 다르면 false)
2) [답변]의 주장(문장 단위)을 세고, 그중 [검색된 근거]로 뒷받침되지 않는 주장 수를 센다.
   "제공된 문서에서 확인되지 않습니다" 같은 안내 문장은 주장으로 세지 않는다.
JSON 한 개만:
{"facts": [{"id": 1, "in_context": true, "in_answer": false}], "claims_total": 5, "claims_unsupported": 0, "unsupported": ["..."]}"""


def judge_json(system: str, user: str, validate) -> dict:
    last = None
    for _ in range(3):
        try:
            r = get_judge().invoke([SystemMessage(system), HumanMessage(user)])
            data = parse_json(r.content if isinstance(r.content, str) else str(r.content))
            if validate(data):
                return data
        except Exception as e:   # 파싱 실패·일시 오류는 다시 시도
            last = e
    raise RuntimeError(f"심사관 응답 실패: {last}")


def key_of(item: dict) -> str:
    return f"{item['policy_id']}|{item['question']}"


def doc_text(d: dict) -> str:
    if d.get("fields"):
        return "\n".join(f"[{k}] {v}" for k, v in d["fields"].items())
    return d.get("text", "")


def corpus(policy_id: str) -> tuple[str, list[str]]:
    from store import chroma_store as cs
    meta = cs.get_meta(policy_id)
    parts, names = [f"### 정책 정보\n{meta['text'] if meta else ''}"], ["정책 정보"]
    for doc_id in cache.policy_docs(policy_id):
        d = cache.load_doc(doc_id)
        if d:
            name = f"{d['source_label']}: {d['title']}"
            parts.append(f"### {name}\n{doc_text(d)[:DOC_LIMIT]}")
            names.append(name)
    return "\n\n".join(parts)[:CORPUS_LIMIT], names


# ── ① prepare ─────────────────────────────────────────────
def prepare(force: bool) -> None:
    from rag.collect_pipeline import ensure_collected
    from services import catalog
    items = json.loads(SET_FILE.read_text(encoding="utf-8"))
    gold = json.loads(GOLD_FILE.read_text(encoding="utf-8")) if GOLD_FILE.exists() else {}
    for i, it in enumerate(items, 1):
        p = catalog.get(it["policy_id"])
        if not p:
            print(f"[{i}] 정책 없음: {it['policy_id']}")
            continue
        ensure_collected(p, it["question"])
        k = key_of(it)
        if k in gold and not force:
            print(f"[{i}] {p.name} — 정답지 있음 (건너뜀)")
            continue
        text, names = corpus(p.policy_id)
        data = judge_json(GOLD_SYSTEM, f"[질문]\n{it['question']}\n\n[문서 전체]\n{text}",
                          lambda d: isinstance(d, dict) and isinstance(d.get("facts"), list) and d["facts"])
        gold[k] = {**it, "policy_name": p.name, "docs": names, "facts": data["facts"][:8],
                   "made_by": config.get("eval.judge_model"), "made_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
        GOLD_FILE.write_text(json.dumps(gold, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{i}] {p.name} | {it['question']} → 사실 {len(gold[k]['facts'])}개 (문서 {len(names) - 1}건)")


# ── ② run ─────────────────────────────────────────────────
def use_eval_index(fresh: bool) -> None:
    """실서비스 색인을 복사한 실험용 색인을 쓴다. 정책 메타는 그대로, 외부 문서만 다시 청킹한다."""
    src, dst = config.path("chroma_dir"), ROOT / config.get("eval.chroma_dir")
    if fresh and dst.exists():
        shutil.rmtree(dst)
    if not dst.exists():
        shutil.copytree(src, dst)
    config.override(**{"paths.chroma_dir": str(dst)})


def apply_overrides(a) -> dict:
    o = {}
    if a.chunk:
        size, overlap = (int(x) for x in a.chunk.split("/"))
        for st in ("wiki", "namu", "pdf"):
            o[f"chunking.{st}.chunk_size"], o[f"chunking.{st}.chunk_overlap"] = size, overlap
    if a.gov24_field:
        size, overlap = (int(x) for x in a.gov24_field.split("/"))
        o["chunking.gov24.max_field_chars"], o["chunking.gov24.chunk_overlap"] = size, overlap
    if a.neighbors is not None:
        o["retrieval.neighbor_window"] = a.neighbors
    if a.top_k:
        o["retrieval.top_k"] = a.top_k
    if a.search:
        o["retrieval.search_type"] = a.search
    config.override(**o)
    return o


def reindex(policy_ids: set[str]) -> int:
    from services import catalog
    from store import chroma_store as cs
    from store.indexer import index_docs
    cs.reset(cs.DOCS)
    total = 0
    for pid in policy_ids:
        docs = [d for d in (cache.load_doc(x) for x in cache.policy_docs(pid)) if d]
        if docs:
            total += index_docs(catalog.get(pid), docs)
    return total


def run(a) -> None:
    use_eval_index(a.fresh)
    overrides = apply_overrides(a)
    from rag.graph import run as rag_run
    from rag.retrieve import format_evidence

    gold = json.loads(GOLD_FILE.read_text(encoding="utf-8"))
    items = list(gold.values())
    chunks = reindex({it["policy_id"] for it in items})
    print(f"[{a.label}] 설정 {overrides or '(config 그대로)'} → 외부 문서 청크 {chunks}개")

    rows = []
    for i, it in enumerate(items, 1):
        t0 = time.perf_counter()
        state = rag_run(it["policy_id"], it["question"])
        gen_sec = time.perf_counter() - t0
        context = format_evidence(state["evidence"])
        facts = it["facts"]
        listing = "\n".join(f"{n}. ({f['type']}) {f['fact']}" for n, f in enumerate(facts, 1))
        verdict = judge_json(
            EVAL_SYSTEM,
            f"[질문]\n{it['question']}\n\n[정답 사실]\n{listing}\n\n[검색된 근거]\n{context}\n\n[답변]\n{state['answer']}",
            lambda d: isinstance(d, dict) and isinstance(d.get("facts"), list))
        by_id = {int(f.get("id", 0)): f for f in verdict["facts"] if isinstance(f, dict)}
        per = [{**f, "in_context": bool(by_id.get(n, {}).get("in_context")), "in_answer": bool(by_id.get(n, {}).get("in_answer"))}
               for n, f in enumerate(facts, 1)]
        claims = max(1, int(verdict.get("claims_total") or 1))
        unsup = min(claims, int(verdict.get("claims_unsupported") or 0))
        rows.append({"policy_name": it["policy_name"], "question": it["question"], "facts": per,
                     "claims_total": claims, "claims_unsupported": unsup, "unsupported": verdict.get("unsupported", []),
                     "context_chars": len(context), "evidence": len(state["evidence"]),
                     "answer": state["answer"], "gen_sec": round(gen_sec, 2)})
        ctx = sum(f["in_context"] for f in per) / len(per)
        ans = sum(f["in_answer"] for f in per) / len(per)
        print(f"  [{i:2}] 근거 {ctx:4.0%} 답변 {ans:4.0%} 충실 {1 - unsup / claims:4.0%} | {it['policy_name'][:18]} — {it['question'][:24]}")

    summary = summarize(rows)
    summary.update(label=a.label, overrides=overrides, chunks=chunks, judge=config.get("eval.judge_model"),
                   generator=config.get("llm.chat_model"), at=datetime.now().strftime("%Y-%m-%d %H:%M"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"answers_{a.label}.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2),
                                                     encoding="utf-8")
    write_metrics(summary)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def summarize(rows: list[dict]) -> dict:
    facts = [f for r in rows for f in r["facts"]]
    exc = [f for f in facts if f["type"] == "exception"]
    rate = lambda xs, k: round(sum(x[k] for x in xs) / len(xs), 3) if xs else None
    return {
        "questions": len(rows), "facts": len(facts), "exception_facts": len(exc),
        "context_recall": rate(facts, "in_context"), "answer_recall": rate(facts, "in_answer"),
        "exception_context_recall": rate(exc, "in_context"), "exception_answer_recall": rate(exc, "in_answer"),
        "faithfulness": round(1 - sum(r["claims_unsupported"] for r in rows) / sum(r["claims_total"] for r in rows), 3),
        "avg_context_chars": round(sum(r["context_chars"] for r in rows) / len(rows)),
        "avg_gen_sec": round(sum(r["gen_sec"] for r in rows) / len(rows), 2),
    }


HEADER = """
## 답변 품질 실험 (LLM 심사관)

평가 스크립트: `python -m scripts.eval_answers run --label <이름> [--chunk 250/50] [--top-k 10] [--neighbors 1] [--search mmr]`
정답지: `data/eval/answer_gold.json` (심사관 모델이 정책의 전체 문서를 읽고 만든 사실 목록 · 사람이 검토 가능) · 세부 결과: `docs/eval/answers_<이름>.json`

| 실행 | 일시 | 설정 | 외부 청크 | 근거 재현율 ↑ | 답변 재현율 ↑ | 예외 근거 재현율 ↑ | 예외 답변 재현율 ↑ | 충실도 ↑ | 근거 길이(자) | 생성(s) |
|---|---|---|---|---|---|---|---|---|---|---|
"""


def write_metrics(s: dict) -> None:
    text = METRICS.read_text(encoding="utf-8") if METRICS.exists() else "# RAG 성능 지표 기록\n"
    if "## 답변 품질 실험" not in text:
        text = text.rstrip() + "\n" + HEADER
    pct = lambda v: "-" if v is None else f"{v:.0%}"
    cfg = ", ".join(f"{k.split('.', 1)[1]}={v}" for k, v in s["overrides"].items()) or "기본값"
    row = (f"| {s['label']} | {s['at']} | {cfg} | {s['chunks']} | {pct(s['context_recall'])} | {pct(s['answer_recall'])} | "
           f"{pct(s['exception_context_recall'])} | {pct(s['exception_answer_recall'])} | {pct(s['faithfulness'])} | "
           f"{s['avg_context_chars']:,} | {s['avg_gen_sec']} |\n")
    # 답변 품질 표의 마지막 줄 뒤에 붙인다
    head, _, tail = text.partition("## 답변 품질 실험")
    lines = tail.split("\n")
    last = max(i for i, ln in enumerate(lines) if ln.startswith("|"))
    lines.insert(last + 1, row.rstrip("\n"))
    METRICS.write_text(head + "## 답변 품질 실험" + "\n".join(lines), encoding="utf-8")


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("prepare")
    p1.add_argument("--force", action="store_true", help="정답지를 다시 만든다")
    p2 = sub.add_parser("run")
    p2.add_argument("--label", required=True)
    p2.add_argument("--chunk", help="위키·나무위키·PDF 청크 크기/중복 (예: 250/50)")
    p2.add_argument("--gov24-field", help="정부24 필드 최대 길이/중복 (예: 250/50)")
    p2.add_argument("--top-k", type=int)
    p2.add_argument("--search", choices=["similarity", "mmr"])
    p2.add_argument("--neighbors", type=int, help="찾은 청크의 앞뒤 몇 개를 붙일지")
    p2.add_argument("--fresh", action="store_true", help="실험용 색인을 실서비스 색인에서 다시 복사")
    a = ap.parse_args()
    if a.cmd == "prepare":
        prepare(a.force)
    else:
        run(a)


if __name__ == "__main__":
    main()
