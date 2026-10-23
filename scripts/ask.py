"""CLI 질의 테스트 (Phase 0 완료 기준)

    python -m scripts.ask SAMPLE-001 "제출 서류 알려줘"
    python -m scripts.ask SAMPLE-001 "제출 서류 알려줘" --top-k 3 --search-type mmr
"""
import argparse
import json

from core import log
from core.errors import AppError
from services.qa import ask


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("policy_id")
    ap.add_argument("question")
    ap.add_argument("--top-k", type=int)
    ap.add_argument("--search-type", choices=["similarity", "mmr"])
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    opts = {k: v for k, v in {"top_k": args.top_k, "search_type": args.search_type}.items() if v}
    try:
        r = ask(args.policy_id, args.question, progress=lambda m: print(f"  … {m}"), options=opts)
    except AppError as e:
        print(f"[{e.code}] {e.message}")
        return
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return
    c = r["collect"]
    print(f"\n검색어: {c['queries']}  (새로 수집: {c['new_queries'] or '없음 — 캐시 사용'})")
    for s in c["selected"]:
        print(f"  ✔ 선별 [{s['source_label']}] {s['title']} — {s['reason']}")
    for d in c["dropped"]:
        print(f"  ✘ 버림 [{d['source_label']}] {d['title']}")
    print(f"\n── 답변 ──\n{r['answer']}\n")
    print(f"── 답변에 사용한 근거 {len(r['citations'])}건 (검색된 근거 {r['evidence_count']}건) ──")
    for ct in r["citations"]:
        extra = f" {ct['page']}쪽" if ct.get("page") else (f" — {ct['field']}" if ct.get("field") else "")
        print(f"  [근거 {ct['n']}] {ct['title']}{extra} · {ct['source_label']} · {ct['url'] or '-'}")
    for n in r["notices"]:
        print(f"  {n}")
    print(f"\n처리 시간: 수집 {r['timing']['collect_sec']}s / 생성 {r['timing']['generate_sec']}s")


if __name__ == "__main__":
    main()
