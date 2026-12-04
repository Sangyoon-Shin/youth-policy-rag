"""색인 점검

    python -m scripts.check_index                 # 건수
    python -m scripts.check_index --show 1        # 1번째 정책의 색인 텍스트
    python -m scripts.check_index --policy SAMPLE-002 --docs   # 그 정책의 외부 문서 청크 목록
"""
import argparse

from core import log
from data_prep.loaders import load_policies
from store import chroma_store as cs


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", type=int, help="n번째 정책 색인 텍스트 출력 (1부터)")
    ap.add_argument("--policy", help="정책 ID")
    ap.add_argument("--docs", action="store_true", help="정책의 policy_docs 청크 목록")
    args = ap.parse_args()

    loaded = load_policies()
    meta, docs = cs.count(cs.META), cs.count(cs.DOCS)
    print(f"로드 정책 수   : {len(loaded)}")
    print(f"policy_meta 청크: {meta}  → {'일치' if meta == len(loaded) else '불일치'}")
    print(f"policy_docs 청크: {docs}")

    col = cs.raw(cs.META)
    if args.show:
        got = col.get(include=["documents", "metadatas"])
        pairs = sorted(zip(got["ids"], got["documents"], got["metadatas"]))
        if 0 < args.show <= len(pairs):
            pid, text, m = pairs[args.show - 1]
            print(f"\n── [{pid}] 색인 텍스트 ──\n{text}\n\n── 메타데이터 ──")
            for k, v in m.items():
                print(f"  {k}: {v}")
    if args.policy:
        m = cs.get_meta(args.policy)
        print(f"\n── [{args.policy}] ──\n{m['text'] if m else '(없음)'}")
        if args.docs:
            got = cs.raw(cs.DOCS).get(where={"policy_id": args.policy}, include=["metadatas"])
            print(f"\n외부 문서 청크 {len(got['ids'])}개")
            for cid, md in sorted(zip(got["ids"], got["metadatas"])):
                print(f"  {cid}  [{md['source_label']}] {md['doc_title']} {md.get('field') or ''}")


if __name__ == "__main__":
    main()
