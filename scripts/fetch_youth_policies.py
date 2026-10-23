"""온통청년 청년정책 API → data/raw/youth_policies.json (Phase 1)

    python -m scripts.fetch_youth_policies            # 전체
    python -m scripts.fetch_youth_policies --probe    # 1쪽만 받아 sample_response.json 저장 (필드 확인용)

받은 뒤: config.yaml 의 data.policy_source 를 api 로 바꾸고 build_meta_index 실행.
"""
import argparse
import json
from datetime import date

from collectors import youth_api
from core import config, log


def main():
    log.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    args = ap.parse_args()
    if not youth_api.available():
        print("YOUTH_API_KEY 가 .env 에 없습니다. 온통청년 OPEN API 키를 발급받아 넣어 주세요.")
        return
    raw_dir = config.path("raw_policies").parent
    raw_dir.mkdir(parents=True, exist_ok=True)

    if args.probe:
        payload = youth_api.fetch_page(1, 3)
        (raw_dir / "sample_response.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"저장: {raw_dir / 'sample_response.json'} — 필드명을 data_prep/youth_mapping.py 와 대조하세요.")
        return

    items, first = youth_api.fetch_all()
    (raw_dir / "sample_response.json").write_text(json.dumps(first, ensure_ascii=False, indent=2)[:200000], encoding="utf-8")
    out = {"fetched_at": date.today().isoformat(), "source": "온통청년 청년정책 API", "count": len(items), "items": items}
    config.path("raw_policies").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"저장: {config.path('raw_policies')} ({len(items)}건)")


if __name__ == "__main__":
    main()
