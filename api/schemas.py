"""요청/응답 스키마 (화면과 서버 사이의 형식 정의)"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    policy_id: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=1, max_length=500)
    top_k: int | None = Field(default=None, ge=1, le=10)                   # 화면의 '근거 범위' 단계
    search_type: Literal["similarity", "mmr"] | None = None

    def options(self) -> dict:
        return {k: v for k, v in {"top_k": self.top_k, "search_type": self.search_type}.items() if v}


class ExploreRequest(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    topic: str | None = Field(default=None, max_length=30)                 # 홈에서 고른 카테고리 key


class ProfileIn(BaseModel):
    age: int | None = Field(default=None, ge=0, le=120)
    sido: str | None = None
    sigungu: str | None = None
    job_status: str | None = None
    income_annual: int | None = Field(default=None, ge=0, le=1_000_000)   # 만원
    school: str | None = None
    marital: str | None = None


class EligibilityRequest(BaseModel):
    policy_id: str = Field(min_length=1, max_length=100)
    profile: ProfileIn


class Citation(BaseModel):
    n: int
    title: str
    source_type: str
    source_label: str
    url: str = ""
    page: int | None = None
    field: str | None = None


class ErrorOut(BaseModel):
    error_code: str
    message: str
