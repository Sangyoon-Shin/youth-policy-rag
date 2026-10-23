"""외부 문서 재색인 (청크 크기·중복 길이 변경 → 청크 수 변화)

수집해 둔 문서 원본(data/cache/docs)을 다시 청킹해 policy_docs 를 새로 만든다. 외부 호출은 하지 않는다.

    python -m scripts.reindex_docs                                   # config.yaml 값으로
    python -m scripts.reindex_docs --wiki-size 500 --wiki-overlap 100   # 일시적으로 바꿔서
"""
import argparse

from collectors import cache
from core import config, log
from services import catalog
from store import chroma_store as cs
from store.indexer import index_docs


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--wiki-size", type=int)
    ap.add_argument("--wiki-overlap", type=int)
    args = ap.parse_args()
    if args.wiki_size:
        config.override(**{"chunking.wiki.chunk_size": args.wiki_size})
    if args.wiki_overlap is not None:
        config.override(**{"chunking.wiki.chunk_overlap": args.wiki_overlap})

    before = cs.count(cs.DOCS)
    print(f"위키 청킹: {config.get('chunking.wiki')}")
    cs.reset(cs.DOCS)
    total = 0
    for pid, entry in cache.all_policies().items():
        policy = catalog.get(pid)
        if not policy:
            continue
        docs = [d for d in (cache.load_doc(doc_id) for doc_id in entry.get("docs", {})) if d]
        n = index_docs(policy, docs)
        total += n
        print(f"  {pid}: 문서 {len(docs)}건 → 청크 {n}개")
    print(f"policy_docs 청크 수: {before} → {cs.count(cs.DOCS)}")


if __name__ == "__main__":
    main()
