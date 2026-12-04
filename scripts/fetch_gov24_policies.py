"""대체 출처 — 정부24 공공서비스(혜택) 중 청년 대상 서비스를 정책 메타데이터로 수집

    python -m scripts.fetch_gov24_policies
    python -m scripts.build_meta_index --source gov24
"""
import json
from datetime import date

from collectors import gov24, gov24_mapping as gm
from core import config, log


def main():
    log.utf8_stdout()
    if not gov24.available():
        print("GOV24_API_KEY 가 .env 에 없습니다.")
        return
    items, page = [], 1
    while True:
        payload = gov24.list_services(page=page, per_page=500)
        batch = gm.extract_items(payload)
        items += [it for it in batch if gm.is_youth_service(it)]
        total = payload.get("totalCount") or 0
        print(f"{page}쪽: {len(batch)}건 조회, 청년 대상 누적 {len(items)}건 / 전체 {total}")
        if not batch or page * 500 >= total:
            break
        page += 1
    out = {"fetched_at": date.today().isoformat(), "source": "정부24 공공서비스(혜택) API", "count": len(items), "items": items}
    path = config.path("raw_gov24_policies")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"저장: {path} ({len(items)}건)")


if __name__ == "__main__":
    main()
