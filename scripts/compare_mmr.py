"""같은 질문의 유사도 검색 vs MMR 근거 목록 비교

    python -m scripts.compare_mmr SAMPLE-002 "월세 지원 신청 자격이 뭐야?"

외부 문서가 없으면 먼저 scripts.ask 로 같은 정책에 질문해 문서를 수집하세요.
"""
import argparse

from core import config, log
from rag.retrieve import retrieve


def show(title, evidence):
    print(f"\n── {title}: 외부 근거 {len(evidence) - 1}건 ──")
    docs = set()
    for e in evidence[1:]:
        docs.add(e["title"])
        body = e["text"].split("\n", 1)[-1].replace("\n", " ")[:60]
        print(f"  [근거 {e['n']}] ({e['source_label']}) {e['title']} {e.get('field') or ''} | {body}")
    print(f"  → 서로 다른 문서 {len(docs)}개")
    return [e["chunk_id"] for e in evidence[1:]]


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("policy_id")
    ap.add_argument("question")
    args = ap.parse_args()
    k = int(config.get("retrieval.mmr_k", 10))
    print(f"설정: similarity k={k} / MMR fetch_k={config.get('retrieval.mmr_fetch_k')} → k={k}, "
          f"lambda={config.get('retrieval.mmr_lambda')}")
    a = show("유사도 검색", retrieve(args.policy_id, args.question, top_k=k, search_type="similarity"))
    b = show("MMR 검색", retrieve(args.policy_id, args.question, top_k=k, search_type="mmr"))
    print(f"\n공통 청크 {len(set(a) & set(b))}개 / 유사도에만 {len(set(a) - set(b))}개 / MMR에만 {len(set(b) - set(a))}개")


if __name__ == "__main__":
    main()
