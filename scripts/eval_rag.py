"""RAG 수집·검색 성능 평가 → docs/eval/<label>.json + docs/metrics.md 에 한 줄 기록

    python -m scripts.eval_rag --label baseline
    python -m scripts.eval_rag --label v2-region-filter

평가 세트: data/eval/eval_set.json (정책 ID + 질문). 매 항목마다 그 정책의 수집 캐시와 외부 문서 청크를 지우고
'처음 질문하는 상황'에서 수집 → 검색 → 답변을 실행한다.

지표 (운영 코드의 규칙을 재사용하지 않고 독립적으로 판정한다)
- 노이즈 후보 비율      : 버려진 후보 / 전체 후보. 검색어가 엉뚱할수록 높다 (낮을수록 좋음)
- 타지역 문서 혼입률    : 선별된 정부24 문서 중 정책과 다른 지역 기관의 문서 비율 (낮을수록 좋음)
- 타지역 문서 인용 답변 : 다른 지역 문서를 실제로 인용한 답변 수 (0 이어야 함)
- 선별 문서 적합률      : 별도 LLM 심사관이 '이 정책 질문의 근거로 적합'하다고 본 선별 문서 비율 (높을수록 좋음)
- 외부 근거 인용률      : 정책 메타 외에 외부 문서를 1개 이상 인용한 답변 비율
- 평균 처리 시간        : 수집 / 생성 (초)
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime

from langchain_core.messages import HumanMessage, SystemMessage

from collectors import cache
from core import config, log
from data_prep import regions
from rag.collect_pipeline import ensure_collected
from rag.graph import run
from rag.llm_json import parse_json
from core.llm import get_chat
from services import catalog
from store import chroma_store as cs

JUDGE_SYSTEM = """너는 RAG 평가 심사관이다. 청년정책 질문에 답하기 위해 수집한 문서가 근거로 적합한지 판정한다.
적합: (1) 같은 정책·사업을 다룬 문서, (2) 질문에 나온 제도·개념을 일반적으로 설명하는 문서.
부적합: 다른 지역·다른 기관의 이름만 비슷한 사업, 질문과 무관한 문서, 다른 대상(예: 북한이탈주민)의 사업.
JSON 한 개만: {"relevant": true, "why": "한 줄"}"""

_SIDO_FULL = {**{v: v for v in regions.SIDO_NAMES}, **regions._ALIASES}


def _sido_of(text: str) -> str | None:
    for full, short in sorted(_SIDO_FULL.items(), key=lambda x: -len(x[0])):
        if full in text:
            return short
    return None


def _sigungu_of(text: str) -> str | None:
    m = re.search(r"([가-힣]{1,5}(?:구|군|시))(?:\s|$)", re.sub(r"^\S+(?:특별시|광역시|특별자치시|특별자치도|도)\s*", "", text))
    return m.group(1) if m else None


def region_mismatch(policy, org: str, org_type: str) -> bool | None:
    """정부24 문서 기관이 정책 지역과 다른가. 판정 불가(위키 등)면 None."""
    if not org:
        return None
    local = org_type in ("시군구", "광역자치단체", "시도") or bool(_sido_of(org))
    if regions.is_national(policy.region_codes):
        return local                                  # 전국 정책인데 지자체 사업 문서
    if not local:
        return False                                  # 지역 정책 + 중앙부처 문서는 지역 불일치 아님
    p_text = f"{policy.org_supervise} {policy.name}"
    p_sido = _sido_of(p_text) or (regions.sido_names_of(policy.region_codes) or [None])[0]
    c_sido = _sido_of(org)
    if p_sido and c_sido and p_sido != c_sido:
        return True
    p_sgg, c_sgg = _sigungu_of(p_text) or _sigungu_of(policy.name.replace("(", " ").replace(")", " ")), _sigungu_of(org)
    return bool(p_sgg and c_sgg and p_sgg != c_sgg)


def judge(policy, question: str, doc: dict) -> bool:
    user = (f"[정책]\n{policy.summary()}\n지역: {regions.region_label(policy.region_codes)}\n\n[질문]\n{question}\n\n"
            f"[문서]\n출처: {doc['source_label']} / 기관: {doc.get('org') or '-'}\n제목: {doc['title']}\n요약: {doc.get('snippet', '')}")
    for _ in range(2):
        try:
            r = get_chat().invoke([SystemMessage(JUDGE_SYSTEM), HumanMessage(user)])
            return bool(parse_json(str(r.content)).get("relevant"))
        except Exception:
            continue
    return False


def reset_policy(pid: str) -> None:
    cache.clear_policy(pid)
    cs.raw(cs.DOCS).delete(where={"policy_id": pid})


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--set", default=str(config.ROOT / "data" / "eval" / "eval_set.json"))
    args = ap.parse_args()
    items = json.loads(open(args.set, encoding="utf-8").read())

    rows = []
    for i, it in enumerate(items, 1):
        p = catalog.get(it["policy_id"])
        if not p:
            print(f"[{i}] 정책 없음 {it['policy_id']} — 건너뜀")
            continue
        reset_policy(p.policy_id)
        t0 = time.perf_counter()
        c = ensure_collected(p, it["question"])
        t1 = time.perf_counter()
        st = run(p.policy_id, it["question"])
        t2 = time.perf_counter()

        sel = c["selected"]
        mism = [s for s in sel if region_mismatch(p, s.get("org", ""), s.get("org_type", ""))]
        rel = [s for s in sel if judge(p, it["question"], s)]
        cited_titles = {e["title"] for e in st["evidence"] if e["n"] in st["cited"] and e["source_type"] != "policy_meta"}
        mism_cited = [s for s in mism if s["title"] in cited_titles]
        row = {
            "policy_id": p.policy_id, "name": p.name, "region": regions.region_label(p.region_codes), "question": it["question"],
            "queries": c["queries"], "candidates": c.get("candidates", 0), "selected": len(sel), "dropped": len(c["dropped"]),
            "selected_docs": [{"title": s["title"], "org": s.get("org", ""), "source": s["source_label"],
                               "mismatch": s in mism, "relevant": s in rel} for s in sel],
            "region_mismatch": len(mism), "relevant": len(rel), "mismatch_cited": len(mism_cited),
            "external_cited": len(cited_titles), "cited": st["cited"],
            "collect_sec": round(t1 - t0, 2), "generate_sec": round(t2 - t1, 2),
        }
        rows.append(row)
        print(f"[{i}/{len(items)}] {p.name[:28]:<28} 후보 {row['candidates']:>2} 선별 {row['selected']} "
              f"타지역 {row['region_mismatch']} 적합 {row['relevant']}/{row['selected']} 외부인용 {row['external_cited']}")

    def ratio(a, b):
        return round(a / b, 3) if b else None
    tot = lambda k: sum(r[k] for r in rows)
    gov_sel = sum(1 for r in rows for d in r["selected_docs"] if d["source"] == "정부24")
    summary = {
        "label": args.label, "at": datetime.now().isoformat(timespec="seconds"), "items": len(rows),
        "model": config.get("llm.chat_model"), "top_k": config.get("retrieval.top_k"),
        "avg_candidates": round(tot("candidates") / len(rows), 1),
        "noise_ratio": ratio(tot("dropped"), tot("candidates")),
        "selected_total": tot("selected"),
        "gov24_selected": gov_sel,
        "region_mismatch_rate": ratio(tot("region_mismatch"), gov_sel),
        "region_mismatch_docs": tot("region_mismatch"),
        "mismatch_cited_answers": sum(1 for r in rows if r["mismatch_cited"]),
        "relevance_rate": ratio(tot("relevant"), tot("selected")),
        "external_cited_rate": ratio(sum(1 for r in rows if r["external_cited"]), len(rows)),
        "avg_collect_sec": round(tot("collect_sec") / len(rows), 1),
        "avg_generate_sec": round(tot("generate_sec") / len(rows), 1),
    }
    out_dir = config.ROOT / "docs" / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{args.label}.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")

    md = config.ROOT / "docs" / "metrics.md"
    if not md.exists():
        md.write_text("# RAG 성능 지표 기록\n\n평가 스크립트: `python -m scripts.eval_rag --label <이름>` · 평가 세트: `data/eval/eval_set.json` (실제 정책 10건: 지역 5 · 전국 5)\n"
                      "세부 결과: `docs/eval/<이름>.json`\n\n"
                      "| 실행 | 일시 | 평균 후보 수 | 노이즈 후보 비율 ↓ | 선별 문서 | 타지역 문서 혼입률 ↓ | 타지역 문서 인용 답변 ↓ | 선별 문서 적합률 ↑ | 외부 근거 인용률 | 평균 수집(s) | 평균 생성(s) |\n"
                      "|---|---|---|---|---|---|---|---|---|---|---|\n", encoding="utf-8")
    pct = lambda v: "-" if v is None else f"{v * 100:.0f}%"
    line = (f"| {args.label} | {summary['at'][:16].replace('T', ' ')} | {summary['avg_candidates']} | {pct(summary['noise_ratio'])} | "
            f"{summary['selected_total']} | {pct(summary['region_mismatch_rate'])} ({summary['region_mismatch_docs']}/{gov_sel}) | "
            f"{summary['mismatch_cited_answers']}/{len(rows)} | {pct(summary['relevance_rate'])} | {pct(summary['external_cited_rate'])} | "
            f"{summary['avg_collect_sec']} | {summary['avg_generate_sec']} |\n")
    text = md.read_text(encoding="utf-8")
    # 표 바로 뒤(빈 줄 전)에 새 행을 넣는다
    head, sep, tail = text.partition("\n\n## ")
    md.write_text(head.rstrip("\n") + "\n" + line + (("\n## " + tail) if sep else ""), encoding="utf-8")
    print("\n" + json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
