"""정책 메타데이터 색인 — 여러 번 실행해도 청크 수가 늘지 않는다(upsert).

    python -m scripts.build_meta_index
    python -m scripts.build_meta_index --source api
"""
import argparse

from core import log
from data_prep.loaders import load_policies
from store import chroma_store as cs
from store.indexer import index_policies


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["sample", "api", "gov24"], help="config 의 data.policy_source 대신 사용")
    args = ap.parse_args()

    policies = load_policies(args.source)
    print(f"로드한 정책: {len(policies)}건")
    result = index_policies(policies)
    print(f"색인 결과: {result}")
    print(f"policy_meta 청크 수: {cs.count(cs.META)}  (로드 수와 {'일치' if cs.count(cs.META) == len(policies) else '불일치'})")


if __name__ == "__main__":
    main()
