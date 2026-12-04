<div align="center">

# 청년정책 RAG 길잡이

공식 정책 정보와 공공 문서를 근거로 답하는 청년정책 안내 서비스

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=flat-square&logo=langgraph&logoColor=white)
![ChromaDB](https://img.shields.io/badge/ChromaDB-FF6446?style=flat-square)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)

| 기간 | 인원 |
|:---:|:---:|
| 2026.10 | 개인 |

</div>

## 개요

청년정책을 자연어로 물으면 온통청년, 정부24 등의 공식 정보를 찾아 읽고, 답변 문장마다 출처를 붙여 안내합니다.
근거에서 확인되지 않는 내용은 추측하지 않고 "확인되지 않습니다"라고 답하며, 나이와 지역 등으로 신청 자격도 확인할 수 있습니다.

![home](docs/images/home.png)

## 실행

```bash
cp .env.example .env    # API 키 입력
docker compose up -d --build
```
