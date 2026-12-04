"""사용자에게 보여줄 오류 코드와 메시지. 상세 원인은 서버 로그에만 남긴다."""
from __future__ import annotations

MESSAGES = {
    "INDEX_EMPTY": "정책 데이터가 색인되지 않았습니다. `python -m scripts.build_meta_index`를 실행하세요.",
    "KEY_MISSING": "필요한 API 키가 설정되지 않았습니다.",
    "POLICY_NOT_FOUND": "선택한 정책을 찾을 수 없습니다. 정책을 다시 선택해 주세요.",
    "BAD_REQUEST": "요청 형식이 올바르지 않습니다.",
    "LLM_FAILED": "답변 생성 중 문제가 발생했습니다. 잠시 후 다시 시도해 주세요.",
    "EXTERNAL_FAILED": "외부 문서 서버에 연결하지 못했습니다. 정책 정보만으로 답변합니다.",
    "INTERNAL": "처리 중 알 수 없는 문제가 발생했습니다. 잠시 후 다시 시도해 주세요.",
    "UNAUTHORIZED": "접속 코드가 필요합니다.",
    "RATE_LIMITED": "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.",
}


class AppError(Exception):
    """사용자에게 그대로 보여줘도 안전한 오류."""

    def __init__(self, code: str, message: str | None = None, status: int = 400):
        self.code = code
        self.message = message or MESSAGES.get(code, MESSAGES["INTERNAL"])
        self.status = status
        super().__init__(f"{code}: {self.message}")

    def to_dict(self) -> dict:
        return {"error_code": self.code, "message": self.message}


def missing_key_error(names: list[str]) -> AppError:
    # 키 이름만 안내한다. 값은 절대 넣지 않는다.
    return AppError("KEY_MISSING", f"다음 환경변수가 .env 에 없습니다: {', '.join(names)}", status=503)
