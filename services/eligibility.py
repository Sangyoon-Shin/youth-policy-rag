"""자격 판정기 (도메인 특화 기능)

1. 규칙 판정(코드): 연령·지역·취업상태·학력·혼인·숫자 소득·신청기간
2. 서술형 판정(LLM): 추가자격조건·참여제한·서술형 소득 기준을 근거와 함께
3. 종합: 미충족 하나라도 → '대상이 아닐 가능성이 높음' / 확인필요 → '주관기관 확인 필요' / 모두 충족 → '신청 가능해 보임'

프로필은 저장하지 않고 요청 단위로만 쓴다.
"""
from __future__ import annotations

from typing import Callable

from core import log
from data_prep import eligibility_rules as er
from data_prep.disclaimer import DISCLAIMER
from data_prep.loaders import today_int
from rag import prompts
from rag.citations import to_citation
from rag.collect_pipeline import ensure_collected
from rag.llm_json import call_json
from rag.retrieve import format_evidence, retrieve
from services.guards import require_policy

logger = log.get(__name__)


def _profile_items(p: er.Profile) -> dict[str, str | None]:
    return {"나이": f"만 {p.age}세" if p.age else None, "거주지": " ".join(x for x in (p.sido, p.sigungu) if x) or None,
            "취업 상태": p.job_status, "연소득": f"{p.income_annual:,}만원" if p.income_annual is not None else None,
            "학력": p.school, "혼인": p.marital}


def _profile_text(p: er.Profile) -> str:
    return "\n".join(f"- {k}: {v if v else '입력 안 함'}" for k, v in _profile_items(p).items())


# LLM 이 '미취업이니 취업경험도 없을 것'처럼 추론해 단정할 때 note 에 남는 말들
_HEDGES = ("가능성", "대체로", "추정", "아마", "보통", "일반적으로", "것으로 보", "수 있", "확인이 필요", "확인 필요", "불확실")

_NOT_APPLY = ("해당하지 않", "걸리지 않", "적용되지 않", "적용 대상이 아", "제한 대상이 아")


def guard(c: dict, items: dict[str, str | None]) -> tuple[str, str, str]:
    """LLM 판정 검증 → (result, 표시할 내 정보, note).
    충족·미충족은 입력된 프로필 항목 하나로 확정될 때만 인정하고, 나머지는 모두 확인필요로 내린다."""
    result = c.get("result") if c.get("result") in (er.MET, er.NOT_MET, er.CHECK) else er.CHECK
    note = str(c.get("note") or "공고문으로 확인하세요.")
    basis = str(c.get("basis") or "").strip()
    value = items.get(basis)
    shown = f"{basis}: {value}" if value else "판단할 프로필 정보 없음"
    if result != er.CHECK and (not value or any(h in note for h in _HEDGES)):
        return er.CHECK, shown, note
    # '제한에 걸리지 않는다'고 설명하면서 미충족으로 낸 경우 → 결과와 설명이 어긋나므로 확인필요로 둔다
    if result == er.NOT_MET and any(w in note for w in _NOT_APPLY):
        return er.CHECK, shown, note
    return result, shown, note


def check(policy_id: str, profile: dict, progress: Callable[[str], None] | None = None) -> dict:
    emit = progress or (lambda m: None)
    policy = require_policy(policy_id)
    prof = er.Profile.from_dict(profile or {})

    emit("규칙 기반 조건 판정 중")
    rows = [r.to_dict() for r in er.judge(policy, prof, today_int())]

    narrative = er.narrative_conditions(policy)
    question = f"{policy.search_name()} 신청 자격 요건과 제외 대상"
    evidence: list[dict] = []
    if narrative:
        try:
            ensure_collected(policy, question, emit)
        except Exception:
            logger.exception("[%s] 자격 판정용 수집 실패", policy_id)
        emit("서술형 조건 판정 중")
        evidence = retrieve(policy_id, question + " " + " ".join(narrative.values()))
        conds = "\n".join(f"- {k}: {v}" for k, v in narrative.items())
        valid_n = {e["n"] for e in evidence}
        data = call_json(
            prompts.ELIGIBILITY_SYSTEM,
            prompts.ELIGIBILITY_USER.format(profile=_profile_text(prof), conditions=conds,
                                            evidence=format_evidence(evidence)),
            default={"conditions": []},
            validate=lambda d: isinstance(d, dict) and isinstance(d.get("conditions"), list),
            tag="eligibility",
        )
        found = [c for c in data["conditions"] if isinstance(c, dict) and c.get("condition")][:6]
        items = _profile_items(prof)
        for c in found:
            result, user_value, note = guard(c, items)
            if result != c.get("result"):
                logger.info("[%s] LLM 판정 '%s' %s → %s (프로필로 확정 불가)", policy_id, c["condition"], c.get("result"), result)
            ev = [n for n in (c.get("evidence") or []) if isinstance(n, int) and n in valid_n] or [1]
            rows.append({"condition": str(c["condition"])[:30], "user_value": user_value,
                         "policy_rule": str(c.get("rule") or "")[:120], "result": result,
                         "note": note, "evidence": ev, "judged_by": "LLM"})
        if not found and (policy.extra_qualification or policy.excluded_targets):
            # LLM 이 조건을 못 뽑았어도 명시된 자격·제외 조건은 '확인필요'로 남긴다 (보수적으로)
            for name in ("추가 신청자격 조건", "참여 제한 대상"):
                if name in narrative:
                    rows.append({"condition": name, "user_value": "프로필 기준", "policy_rule": narrative[name][:120],
                                 "result": er.CHECK, "note": "공고문으로 확인하세요.", "evidence": [1], "judged_by": "LLM"})
    else:
        evidence = retrieve(policy_id, question)   # 규칙 판정만 있으면 [근거 1](정책 메타)만 인용된다

    used = sorted({n for r in rows for n in r["evidence"]})
    return {
        "policy_id": policy_id,
        "policy_name": policy.name,
        "overall": er.overall(rows),
        "rows": rows,
        "citations": [to_citation(e) for e in evidence if e["n"] in used],
        "disclaimer": DISCLAIMER,
    }


def profile_options() -> dict:
    from data_prep import regions, youth_mapping as ym
    return {"sido": regions.SIDO_NAMES, "job_status": list(ym.JOB_CHOICES), "school": list(ym.SCHOOL_CHOICES),
            "marital": ["미혼", "기혼"]}
