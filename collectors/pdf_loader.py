"""공고문 PDF 로더

data/pdf/{policy_id}__{파일명}.pdf 로 둔 파일을 정책별로 찾아 페이지별 텍스트로 읽는다.
출처는 '파일명 + 쪽'으로 표기한다.
"""
from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader

from core import config, log

logger = log.get(__name__)
SOURCE_TYPE, SOURCE_LABEL = "pdf", "공고문 PDF"


def files_for(policy_id: str) -> list[Path]:
    d = config.path("pdf_dir")
    if not d.exists():
        return []
    return sorted(d.glob(f"{policy_id}__*.pdf"))


def load(path: Path) -> list[dict]:
    """PDF 1개 → 페이지 단위 문서 목록."""
    display = path.name.split("__", 1)[-1]
    try:
        reader = PdfReader(str(path))
    except Exception as e:
        logger.warning("PDF 읽기 실패 %s: %s", path.name, e)
        return []
    docs = []
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            continue
        docs.append({
            "doc_id": f"pdf-{path.stem}-p{i}",
            "source_type": SOURCE_TYPE,
            "source_label": SOURCE_LABEL,
            "title": f"{display} ({i}쪽)",
            "url": f"/pdf/{path.name}#page={i}",
            "page": i,
            "text": text,
            "query": "",
        })
    return docs


def load_for_policy(policy_id: str) -> list[dict]:
    out = []
    for f in files_for(policy_id):
        out += load(f)
    return out
