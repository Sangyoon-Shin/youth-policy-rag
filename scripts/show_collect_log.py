"""수집 로그 보기 — 검색어, 선별된 문서, 버려진 후보, 강제 포함

    python -m scripts.show_collect_log [--policy SAMPLE-001] [--limit 5]
"""
import argparse

from collectors import cache
from core import log


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy")
    ap.add_argument("--limit", type=int, default=5)
    args = ap.parse_args()
    rows = cache.read_log(args.policy, args.limit)
    if not rows:
        print("수집 로그가 없습니다.")
    for r in rows:
        print(f"\n[{r['at']}] {r['policy_id']} — {r['question']}")
        print(f"  검색어(프롬프트1): {r['queries']}")
        print(f"  새로 수집한 검색어: {r['new_queries']}  / 후보 {r['candidates']}건")
        for s in r["selected"]:
            mark = " (정책 자체 문서·강제 포함)" if s["id"] in r["forced"] else ""
            print(f"    ✔ 색인 [{s['source_label']}] {s['title']}{mark} — {s.get('reason', '')}")
        for d in r["dropped"]:
            print(f"    ✘ 버림 [{d['source_label']}] {d['title']}")
        print(f"  색인 청크: {r['indexed_chunks']}  오류: {r['errors'] or '없음'}")


if __name__ == "__main__":
    main()
