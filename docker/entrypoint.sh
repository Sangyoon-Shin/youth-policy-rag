#!/bin/sh
# 컨테이너 시작: 정책 색인이 없으면 처음 한 번 수집·색인하고 서버를 띄운다.
set -e

if [ ! -f data/processed/policies.json ]; then
  echo "[시작] 정책 데이터가 없어 처음 한 번 수집·색인합니다 (임베딩 비용이 조금 듭니다)"
  python -m scripts.fetch_youth_policies
  python -m scripts.build_meta_index
fi

# --workers 1: 사용량 제한·수집 캐시가 프로세스 메모리·로컬 파일 기준이라 한 프로세스로 돌린다
# --proxy-headers: 리버스 프록시·터널 뒤에서 실제 접속 IP 로 사용량을 센다
exec python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips="*"
