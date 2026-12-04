"""답변 본문의 [근거 n] 파싱 → 실제로 인용된 근거만 남긴다."""
from __future__ import annotations

import re

_PATTERN = re.compile(r"\[근거\s*([\d\s,，]+)\]")


def cited_numbers(answer: str, valid: set[int] | None = None) -> list[int]:
    nums: list[int] = []
    for m in _PATTERN.finditer(answer or ""):
        for part in re.split(r"[,，\s]+", m.group(1)):
            if part.isdigit():
                n = int(part)
                if (valid is None or n in valid) and n not in nums:
                    nums.append(n)
    return sorted(nums)


def to_citation(ev: dict) -> dict:
    return {
        "n": ev["n"], "title": ev["title"], "source_type": ev["source_type"], "source_label": ev["source_label"],
        "url": ev.get("url", ""), "page": ev.get("page") or None, "field": ev.get("field") or None,
    }
