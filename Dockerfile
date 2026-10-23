# 청년정책 RAG 길잡이 — 서버 이미지
#   docker compose up -d --build     (docker-compose.yml 참고)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Seoul

# tzdata: 신청 마감 판정이 '오늘 날짜(서울)' 기준 / curl: 헬스체크
RUN apt-get update \
 && apt-get install -y --no-install-recommends tzdata curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 의존성 먼저 — 코드만 바뀌면 이 층은 캐시를 재사용
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# 윈도에서 편집한 스크립트의 CRLF 제거, 실행 전용 사용자
RUN sed -i 's/\r$//' docker/entrypoint.sh \
 && useradd --create-home --uid 1000 app \
 && mkdir -p chroma_db data logs \
 && chown -R app:app /app
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD curl -fsS http://localhost:8000/api/health > /dev/null || exit 1

ENTRYPOINT ["sh", "docker/entrypoint.sh"]
