# 청년정책 RAG 길잡이

청년이 정책을 자연어로 물으면 **공식 정책 정보와 공공 문서를 찾아 읽고**, 답변 문장마다 **출처([근거 n])를 붙여** 답하는 RAG 웹 서비스입니다.

> 본 서비스는 공개된 정책 정보를 바탕으로 한 안내입니다. 실제 신청 자격과 제출 서류는 반드시 주관기관의 최신 공고를 확인하세요. 본 안내는 행정·법률·금융 전문가의 판단을 대신하지 않습니다.

---

## 1. 서비스 목적

**문제**
- 청년정책은 1,000건이 넘고, 나이·지역·소득·취업 상태 조건이 정책마다 달라 나에게 맞는 정책과 제출 서류를 찾기 어렵습니다.
- 정책 정보는 온통청년·정부24·기관 홈페이지에 흩어져 있고, 공고문 표현이 어렵습니다.
- LLM에 그냥 물으면 금액·기간·서류를 그럴듯하게 지어냅니다. 실제 정책 6개로 비교했을 때 **근거 없이 답하면 6문항 중 3개가 틀렸습니다.**

**해결**
- 공식 정책 정보 + 공공 문서를 **근거로만** 답하고, 어떤 문서에서 확인했는지 **화면에 보여 줍니다.**
- 근거에 없는 내용은 지어내지 않고 "제공된 문서에서 확인되지 않습니다"라고 답합니다.
- 설명은 상담하듯 쉽게 풀어 주되, 금액·조건·서류 같은 사실은 근거 그대로 전달합니다.

**할 수 있는 것**

| 기능 | 예시 | 하는 일 |
|---|---|---|
| 질문하기 | "국민취업지원제도 제출 서류 알려줘" | 정책을 골라 질문 → 근거가 붙은 답변 |
| 자격 판정 | 26세 · 서울 · 미취업자 · 연소득 1,800만 원 | 조건마다 충족 / 미충족 / 확인필요 + 근거 |
| 정책 찾기 | "경기도에서 창업 준비 중인 32살이야" | 자연어 조건에 맞는 정책만 골라 카드로 |
| 카테고리 · 홈 검색 | 응시료 · 월세 · 면접 · 교통 … / 정책 이름 | 분야별 10개씩 보기, 이름으로 바로 찾기 |

---

## 2. RAG 구현

### 질문 하나가 답변이 되기까지

![질문 처리 흐름 — 앱의 '동작 방식' 화면](docs/images/flow.png)

앱의 '동작 방식' 탭에 있는 그림입니다. 단계를 누르면 각 단계의 역할과 코드 위치가 나옵니다.

### 전체 구조

![RAG 워크플로우](docs/images/workflow.svg)

컬렉션을 둘로 나눴습니다. **정책 정보는 미리 전부 색인**하고, **외부 문서는 질문이 들어왔을 때 필요한 것만 수집**합니다.

### ① 정책 메타데이터 색인 (사전 준비)
1. 온통청년 청년정책 API에서 정책 목록을 받고, 신청이 끝난 정책은 뺍니다 (현재 1,182건).
2. 코드값(`0013003`)을 한글 라벨(미취업자)로 바꿔, 정책 1건을 색인 텍스트 1개(정책명·분야·대상·소득·자격·기간·방법·서류·기관)로 만듭니다.
3. `policy_meta` 컬렉션에 **정책번호를 ID로 upsert** → 다시 실행해도 청크 수가 늘지 않고, 바뀐 정책만 다시 임베딩합니다.
4. 나이·마감일·시도는 메타데이터로 저장해 검색 필터로 씁니다.

### ② 질문 시 문서 수집
| 단계 | 방식 | 하는 일 |
|---|---|---|
| 검색어 추출 | LLM (프롬프트 1) | 정책 요약 + 질문 → 외부 문서 검색어 최대 4개 (JSON). 정책명은 항상 첫 검색어 |
| 후보 검색 | API | 위키백과(제도 개념) · 정부24(같은 서비스의 구비서류·지원대상 등) — 제목·요약만 |
| 지역 규칙 | 코드 | 정책과 다른 지역 기관의 비슷한 이름 사업을 LLM에 보내기 전에 제외 |
| 문서 선별 | LLM (프롬프트 2) | 제목·요약만 보고 근거로 쓸 문서 선택. 정책 자체 문서는 항상 포함 |
| 보강 출처 | 규칙 + LLM | 나무위키(제도명과 제목이 같은 문서만), 신청·참고 사이트(LLM이 필요한 링크만 골라 최대 2단계·4페이지) |
| 청킹·색인 | 코드 | 출처별 청킹 → `policy_docs` (ID = `정책ID:문서ID:순번`, 정책끼리 덮어쓰지 않음) |

같은 질문·같은 검색어는 다시 수집하지 않습니다(수집 캐시). 버린 후보와 이유는 답변의 "문서 수집 과정 보기"에서 확인할 수 있습니다.

### ③ 검색과 답변 생성: LangGraph `retrieve → generate`
- **retrieve**: 선택한 정책의 정보를 항상 [근거 1]로 넣고, 외부 문서는 그 정책 범위 안에서 유사도 검색(top-k, 선택 시 MMR)합니다. 찾은 청크의 앞뒤 청크를 붙여 "단, ~는 제외" 같은 단서 조항이 잘리지 않게 하고, 중복 청크를 뺍니다.
- **generate (프롬프트 3)**: 정책 사실은 근거에 있는 것만 쓰고 `[근거 n]`을 붙입니다. 근거끼리 다르면 둘 다 제시하고, 나무위키는 공식 정보보다 낮게 취급합니다. 근거에 없으면 "확인되지 않습니다"라고 답합니다.
- **근거 표시**: 답변의 `[근거 n]`을 읽어 **실제로 인용된 근거만** 제목·출처 종류(배지)·원문 링크와 함께 보여 줍니다.

### 설계에서 고민한 것

| 고민 | 선택 | 결과 |
|---|---|---|
| 이름이 같은 다른 지역 사업이 근거로 섞임 | LLM 선별 전에 **코드로 지역 필터** | 다른 지역 문서 혼입률 75% → **0%**, 선별 적합률 23% → 75% |
| 청크가 크면 검색이 흐리고, 작으면 단서 조항이 잘림 | **250자 / 50자 중복 + 앞뒤 청크 ±1** | 1000/200 대비 답변 재현율 61% → 68%, 근거 재현율 97% → 99% |
| 정책마다 필요한 외부 문서가 다름 | 전부 미리 모으지 않고 **질문 시 수집 + 캐시** | 같은 질문 다시 묻기 평균 4.6초 |
| 검색 결과가 한 문서에 몰림 | 화면의 '근거 범위'에서 **MMR** 선택 | 서로 다른 문서 3개 → 4개 |
| 답변 품질 vs 비용 | 답변 생성만 `gpt-6.1-sol`, 보조 호출(질문당 3~4회)은 `gpt-5.4-nano` | 크레딧 사용을 줄이면서 답변 품질 확보 |

### RAG 사용 전후 비교 (실제 정책 6문항)

| 기준 | RAG 없이 | RAG 사용 |
|---|---|---|
| 사실 정확성 | 정확 0 · 부분/회피 3 · **틀림 3** | **정확 6** |
| 근거 제시 | 0 / 6 | **6 / 6** |
| 근거에 없는 내용 | 대부분 추측으로 채움 | **"확인되지 않습니다"** |

자세한 내용: [RAG 파이프라인 설계](docs/design.md) · [RAG 전후 비교](docs/rag_comparison.md) · [품질 지표](docs/metrics.md)

<details>
<summary><b>요구사항별 구현 위치 (필수 F2001~ · 심화 F2013~)</b></summary>

| 구분 | 번호 | 기능 | 구현 |
|---|---|---|---|
| 필수 | | 정책 로드, 1건 = 색인 텍스트 1개 (코드값 → 한글 라벨, 마감 정책 제외) | `data_prep/loaders.py`, `data_prep/index_text.py` |
| 필수 | | `policy_meta` 색인 (정책번호 upsert, 재실행해도 청크 수 불변) | `store/indexer.py` |
| 필수 | | 프롬프트 1 검색어 추출 (JSON, 정책명 항상 포함) | `rag/query_extract.py` |
| 필수 | | 후보 검색 → 프롬프트 2 선별 → 본문 수집, 정책 자체 문서 항상 포함, 수집 캐시 | `rag/candidate_select.py`, `rag/collect_pipeline.py` |
| 필수 | | 출처별 청킹 → `policy_docs` (크기·중복은 `config.yaml`) | `store/chunking.py` |
| 필수 | | 정책 정보 [근거 1] 고정 + 문서 유사도 검색, 병합·중복 제거, top-k 설정 | `rag/retrieve.py` |
| 필수 | | LangGraph `retrieve → generate`, 근거 없으면 "확인되지 않습니다" | `rag/graph.py`, `rag/prompts.py` |
| 필수 | | `[근거 n]` 파싱 → 인용된 근거만 표시, 인용 0건 안내 | `rag/citations.py` |
| 필수 | | 정책 선택, 정책별로 분리된 대화 | `web/app.js` |
| 필수 | | 자격 판정: 코드 규칙 + 서술형 조건 LLM 판정, 조건마다 근거 | `services/eligibility.py` |
| 필수 | | 조건 기반 정책 찾기 → 카드 → 그 정책 질문으로 | `services/explore.py` |
| 필수 | | 진행 상태(SSE), 색인 없음·키 누락 안내, 면책 문구 | `api/routes.py`, `web/` |
| 심화 | | HTML·CSS·JS 화면 직접 구현, 요청·응답 스키마 | `web/`, `api/schemas.py` |
| 심화 | | MMR 검색, 유사도 검색과 비교 | `rag/retrieve.py`, `scripts/compare_mmr.py` |
| 심화 | | RAG 사용 전후 답변 비교 | `scripts/compare_rag.py`, `docs/rag_comparison.md` |
| 심화 | | 위키백과·정부24·나무위키·기관 웹페이지 결합(공고문 PDF는 `data/pdf/`에 넣으면 포함), 출처 배지 | `collectors/`, `store/chunking.py` |

</details>

---

## 3. 기술 스택

| 영역 | 사용 기술 | 쓰는 곳 |
|---|---|---|
| 언어 | Python 3.12, JavaScript | 서버 / 화면 |
| LLM | OpenAI 호환 API (SSAFY GMS) | 답변 생성 `gpt-6.1-sol` · 검색어 추출·문서 선별·링크 선택·자격 판정 `gpt-5.4-nano` |
| 임베딩 | `text-embedding-3-small` | 정책 정보·외부 문서 벡터화 |
| RAG | LangChain, **LangGraph** | 프롬프트·검색기, `retrieve → generate` 그래프 |
| 벡터 DB | **ChromaDB** (cosine) | `policy_meta`(정책 1건 = 1청크) · `policy_docs`(외부 문서 청크) |
| 청킹 | langchain-text-splitters | 정부24는 항목 단위, 위키·웹 문서는 250자 / 50자 중복 |
| 서버 | **FastAPI** + Uvicorn | REST API, **SSE**로 진행 단계·답변·근거 전송 |
| 화면 | HTML · CSS · JavaScript (프레임워크 없음) | 해시 라우터 SPA, 진행률 표시, 파이프라인 그림 |
| 문서 처리 | pypdf, `html.parser` | 공고문 PDF 쪽 단위 추출, 웹 페이지 본문·링크 추출 |
| 실행 환경 | Docker, Docker Compose | 한 줄 실행, 데이터 폴더 보존 |
| 외부 데이터 | 온통청년 청년정책 API, 정부24 공공서비스 API, 위키백과 API, 나무위키, 기관 웹페이지 | 정책 정보 · 근거 문서 |

---

## 4. 실행 방법

### 키 설정
`.env.example`을 `.env`로 복사하고 값을 채웁니다. `.env`는 저장소에 올리지 않습니다.

| 이름 | 필수 | 설명 |
|---|---|---|
| `OPENAI_API_KEY` | ✅ | GMS 키 |
| `YOUTH_API_KEY` | ✅ | 온통청년 청년정책 API (처음 정책 수집에 필요) |
| `GOV24_API_KEY` | | 공공데이터포털 정부24 공공서비스. 없으면 정부24 출처만 건너뜀 |
| `WIKI_CONTACT_EMAIL` | | 위키백과 User-Agent 연락처 |
| `CHAT_MODEL` / `ANSWER_MODEL` | | 보조 호출 모델(기본 `gpt-5.4-nano`) / 답변 생성 모델(기본 `gpt-6.1-sol`) |

### 방법 A: Docker
```bash
cd youth-policy-rag
docker compose up -d --build      # 시작. 처음엔 빌드 + 정책 수집·색인으로 몇 분 걸림
docker compose logs -f            # 로그
docker compose down               # 중지
```

### 방법 B: 로컬 Python
```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python -m scripts.fetch_youth_policies   # 정책 수집
python -m scripts.build_meta_index       # 정책 메타데이터 색인
python -m uvicorn api.main:app --reload
```

→ http://localhost:8000 · 두 방법을 동시에 켜지 마세요(같은 8000 포트와 `chroma_db` 폴더를 씀).

### 확인용 명령
Docker로 실행 중이면 앞에 `docker exec youth-policy-rag`를 붙입니다.

| 명령 | 용도 |
|---|---|
| `python -m scripts.ask <정책ID> "<질문>" [--top-k 3] [--search-type mmr]` | 화면 없이 질문 |
| `python -m scripts.check_index --show 1` | 로드 수 = 색인 수, 색인 텍스트 1건 |
| `python -m scripts.show_collect_log --policy <정책ID>` | 검색어 · 색인된 문서 / 버린 후보 |
| `python -m scripts.reindex_docs [--wiki-size 500 --wiki-overlap 100]` | 청킹 설정을 바꿔 외부 문서 재색인 (다시 수집하지 않음) |
| `python -m scripts.print_graph` | LangGraph 노드 구조 |
| `python -m scripts.compare_mmr <정책ID> "<질문>"` | 유사도 검색 vs MMR |
| `python -m scripts.compare_rag --limit 40` | RAG 사용 전후 답변 비교 (LLM 호출 상한 40) |
| `python -m scripts.measure_latency --limit 50` | 응답 시간 측정 (LLM 호출 상한 50) |
| `python -m unittest discover -s tests` | 단위 테스트 |

설정값(청크 크기, top-k, 검색 방식, 수집 범위)은 `config.yaml`에 있습니다.
여러 명이 함께 쓸 때는 `.env`의 `ACCESS_CODE`(접속 코드), `RATE_LIMIT_PER_HOUR`(1인 시간당 횟수, 기본 20), `DAILY_LLM_REQUEST_CAP`(하루 전체 횟수, 기본 150)로 사용량을 제한할 수 있습니다.

---

## 5. 프로젝트 구조

```
core/        설정 · LLM/임베딩 · HTTP(간격·재시도·User-Agent) · 오류 · 로그
data_prep/   청년정책 도메인 코드: 정책 모델, 코드→라벨, 색인 텍스트, 지역·자격 규칙
collectors/  온통청년 · 정부24 · 위키백과 · 나무위키 · 웹페이지 · PDF 수집, 수집 캐시
store/       ChromaDB 컬렉션, 출처별 청킹, 색인
rag/         프롬프트, 검색어 추출, 문서 선별, 링크 탐색, 수집 파이프라인, 검색·병합, LangGraph, 인용 파싱
services/    질문 답변, 자격 판정, 정책 찾기, 카테고리
api/         FastAPI 라우트 · 요청/응답 스키마 · 사용량 제한
web/         index.html · style.css · app.js 외
scripts/     수집 · 색인 · 확인 · 평가 CLI
tests/       단위 테스트
docs/        요구사항 · 설계 · 검증 결과 · 증빙 캡처
```

---

## 6. 데이터 출처와 이용 조건

| 출처 | 제공 | 이용 조건 | 수집 방식 |
|---|---|---|---|
| 온통청년 청년정책 API | 한국고용정보원 | 이용허락범위 제한 없음 | API 일괄 |
| 정부24 공공서비스(혜택) API | 행정안전부 | 이용허락범위 제한 없음 | 질문 시 |
| 한국어 위키백과 | 위키미디어 재단 | CC BY-SA 4.0 (제목·원문 링크 표시) | 질문 시 |
| 나무위키 | 이용자 기여 | CC BY-NC-SA 2.0 KR (비영리, 제목·원문 링크 표시) | 질문 시, 제목 일치 문서만 |
| 정책 신청·참고 사이트 | 각 주관기관 | 기관별 공공누리·이용약관 | 질문 시, 공공기관 도메인만 · robots.txt 준수 |

외부 호출은 호스트별 1초 간격, 지수 백오프 재시도, User-Agent 연락처 표기를 지킵니다. 자세한 내용은 [docs/sources.md](docs/sources.md).

---

## 7. 검증

| 문서 | 내용 |
|---|---|
| [요구사항 정의서](docs/requirements.md) | 도메인 확정, 기능·비기능 요구사항 |
| [RAG 파이프라인 설계](docs/design.md) | 수집·청킹·검색·프롬프트·근거 표시 설계와 이유 |
| [검증 결과 보고서](docs/test_report.md) | 요구사항 대조표, 응답 시간, RAG 전후 비교 |
| [셀프 체크리스트](docs/self_checklist.md) | 27개 항목 결과와 증빙 캡처([docs/evidence/](docs/evidence/)) |

품질 지표는 답변 모델이 `gpt-5.4-nano`일 때 측정했습니다.
