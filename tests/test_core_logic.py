"""LLM·네트워크 없이 도는 단위 테스트

    python -m unittest discover -s tests -v
"""
import unittest

from core import config
from data_prep import eligibility_rules as er, filters, regions, youth_mapping as ym
from data_prep.index_text import build_index_text, build_metadata
from data_prep.models import Policy
from rag.citations import cited_numbers
from store.chunking import chunk_document

TODAY = 20261021


def policy(**kw) -> Policy:
    base = dict(policy_id="P1", name="테스트 정책", fetched_at="2026-10-21")
    base.update(kw)
    return Policy(**base)


class CitationTest(unittest.TestCase):
    def test_parse(self):
        text = "서류는 A입니다 [근거 1]. 또 [근거 3][근거3] 그리고 [근거 2, 5]. [근거 9]"
        self.assertEqual(cited_numbers(text, {1, 2, 3, 5}), [1, 2, 3, 5])

    def test_none(self):
        self.assertEqual(cited_numbers("제공된 문서에서 확인되지 않습니다."), [])


class RegionTest(unittest.TestCase):
    def test_national(self):
        self.assertTrue(regions.is_national([]))
        self.assertFalse(regions.is_national(["11110", "11140"]))
        self.assertEqual(regions.region_label(["11110"]), "서울")

    def test_normalize(self):
        self.assertEqual(regions.normalize_sido("서울특별시"), "서울")
        self.assertEqual(regions.normalize_sido("경기도"), "경기")
        self.assertIsNone(regions.normalize_sido("화성"))


class MappingTest(unittest.TestCase):
    def test_to_policy(self):
        p = ym.to_policy({
            "plcyNo": "R1", "plcyNm": "실험정책", "sprtTrgtMinAge": "19", "sprtTrgtMaxAge": "34",
            "zipCd": "11110,11140", "jobCd": "0013003", "aplyYmd": "20260101 ~ 20261231", "aplyPrdSeCd": "0057001",
            "earnCndSeCd": "0043002", "earnMaxAmt": "4000",
        }, "2026-10-21")
        self.assertEqual((p.min_age, p.max_age, p.apply_end), (19, 34, 20261231))
        self.assertEqual(p.region_codes, ["11110", "11140"])
        self.assertIn("4,000만원 이하", ym.income_label(p))

    def test_always_open(self):
        start, end = ym.parse_apply_period("", "0057002")
        self.assertEqual(end, 99991231)


class IndexTextTest(unittest.TestCase):
    def test_labels_not_codes(self):
        p = policy(job_codes=["0013003"], region_codes=["11110"], documents="신청서", min_age=19, max_age=34)
        text = build_index_text(p)
        for part in ("정책명: 테스트 정책", "미취업자", "서울", "제출 서류: 신청서", "만 19세~만 34세"):
            self.assertIn(part, text)
        self.assertNotIn("0013003", text)
        meta = build_metadata(p)
        self.assertTrue(all(isinstance(v, (str, int, float, bool)) for v in meta.values()))


class EligibilityTest(unittest.TestCase):
    def rows(self, p, **prof):
        return {r.condition: r.result for r in er.judge(p, er.Profile(**prof), TODAY)}

    def test_age_and_region(self):
        p = policy(min_age=19, max_age=34, region_codes=["11110"], job_codes=["0013003"])
        r = self.rows(p, age=26, sido="서울", job_status="미취업자")
        self.assertEqual((r["연령"], r["거주 지역"], r["취업 상태"]), (er.MET, er.MET, er.MET))
        r = self.rows(p, age=35, sido="부산", job_status="재직자")
        self.assertEqual((r["연령"], r["거주 지역"], r["취업 상태"]), (er.NOT_MET, er.NOT_MET, er.NOT_MET))
        r = self.rows(p)
        self.assertEqual(r["연령"], er.CHECK)

    def test_income_and_closed(self):
        p = policy(income_type=ym.INCOME_ANNUAL, income_max=3000, apply_end=20260101)
        r = self.rows(p, income_annual=3500)
        self.assertEqual((r["소득"], r["신청 기간"]), (er.NOT_MET, er.NOT_MET))

    def test_overall(self):
        self.assertEqual(er.overall([{"result": er.MET}, {"result": er.CHECK}]), "주관기관 확인 필요")
        self.assertEqual(er.overall([{"result": er.MET}, {"result": er.NOT_MET}]), "대상이 아닐 가능성이 높음")
        self.assertEqual(er.overall([{"result": er.MET}]), "조건상 신청 가능해 보임")


class FilterTest(unittest.TestCase):
    def test_violations(self):
        meta = build_metadata(policy(min_age=19, max_age=34, region_codes=["41111"], job_codes=["0013006"], apply_end=20261231))
        self.assertEqual(filters.violations(meta, {"age": 26, "sido": "경기", "job_status": "(예비)창업자"}, TODAY), [])
        v = filters.violations(meta, {"age": 40, "sido": "서울", "job_status": "미취업"}, TODAY)
        self.assertEqual(set(v), {"연령 불일치", "지역 불일치", "취업상태 불일치"})
        self.assertIn("신청 마감", filters.violations(meta, {}, 20270101))

    def test_where(self):
        # 마감 + 나이 2개 + 지역($or 전국/해당 시도). 분야는 하드 필터가 아님
        w = filters.build_where({"age": 26, "sido": "서울", "category": "일자리"}, TODAY)
        self.assertEqual(len(w["$and"]), 4)
        self.assertIn({"in_11": {"$eq": True}}, w["$and"][3]["$or"])
        meta = build_metadata(policy(region_codes=["11110"]))
        self.assertTrue(meta["in_11"])
        self.assertNotIn("in_11", build_metadata(policy(region_codes=[])))


class SourceRuleTest(unittest.TestCase):
    def test_region_check(self):
        from data_prep.source_rules import gov24_region_check, strip_region_suffix
        local = policy(name="미취업 청년 어학 및 자격증 응시료 지원(성북구)", org_supervise="서울특별시 성북구", region_codes=["11290"])
        national = policy(org_supervise="고용노동부", region_codes=[])
        self.assertFalse(gov24_region_check(local, "강원특별자치도 삼척시", "시군구")[0])
        self.assertFalse(gov24_region_check(local, "서울특별시 중랑구", "시군구")[0])
        self.assertTrue(gov24_region_check(local, "서울특별시 성북구", "시군구")[0])
        self.assertTrue(gov24_region_check(local, "고용노동부", "중앙행정기관")[0])
        self.assertFalse(gov24_region_check(national, "서울특별시 중랑구", "시군구")[0])
        self.assertTrue(gov24_region_check(national, "고용노동부", "중앙행정기관")[0])
        self.assertEqual(strip_region_suffix("2026년 청년 응시료 지원(성북구)"), "청년 응시료 지원")


class EligibilityGuardTest(unittest.TestCase):
    def test_guard(self):
        from services.eligibility import guard
        items = {"나이": "만 26세", "취업 상태": "미취업자", "연소득": None}
        # 미취업자라는 정보만으로 '취업경험 100일' 을 미충족으로 단정하면 확인필요로 내린다
        r = guard({"result": "미충족", "basis": None, "note": "미취업이면 대체로 미충족일 가능성"}, items)
        self.assertEqual(r[0], er.CHECK)
        r = guard({"result": "미충족", "basis": "취업 상태", "note": "미충족일 가능성이 큽니다"}, items)
        self.assertEqual(r[0], er.CHECK)
        r = guard({"result": "충족", "basis": "연소득", "note": "x"}, items)        # 입력 안 한 항목
        self.assertEqual(r[0], er.CHECK)
        # 설명은 '제한에 걸리지 않는다'인데 결과가 미충족 → 어긋나므로 확인필요
        r = guard({"result": "미충족", "basis": "나이", "note": "만 26세로 18세 제한에 걸리지 않습니다"}, items)
        self.assertEqual(r[0], er.CHECK)
        r = guard({"result": "충족", "basis": "나이", "note": "만 26세로 범위 안"}, items)
        self.assertEqual((r[0], r[1]), (er.MET, "나이: 만 26세"))


class NamuTest(unittest.TestCase):
    def test_extract(self):
        from collectors.namuwiki import extract_text
        raw = ("<html><title>국민취업지원제도 - 나무위키</title><div>목차</div>"
               "<h2>1. 개요<a>[편집]</a></h2><div>고용노동부<a>[1]</a> 제도이다.</div>"
               "<h2>2. 대상[2][편집]</h2><div>청년은 <b>예외</b>가 있다.</div><div>이 저작물은 CC BY-NC-SA</div></html>")
        title, text = extract_text(raw)
        self.assertEqual(title, "국민취업지원제도")
        self.assertIn("## 1. 개요\n고용노동부 제도이다.", text)
        self.assertIn("## 2. 대상\n청년은 예외가 있다.", text)
        self.assertNotIn("이 저작물은", text)

    def test_programs_must_be_in_question(self):
        from unittest import mock
        from rag import query_extract as qe
        p = policy(name="청년도약계좌", region_codes=[])
        fake = {"queries": ["중위소득"], "programs": ["국민취업지원제도", "청년내일저축계좌"]}
        with mock.patch.object(qe, "call_json", return_value=fake):
            qs = qe.extract_queries(p, "국민취업지원제도 받으면서 가입 돼?")
        self.assertIn("namu:청년도약계좌", qs)          # 전국 정책의 정책명
        self.assertIn("namu:국민취업지원제도", qs)       # 질문에 그대로 나온 제도
        self.assertNotIn("namu:청년내일저축계좌", qs)    # 질문에 없는 이름은 버린다


class SecurityTest(unittest.TestCase):
    def test_token_and_limits(self):
        import os
        from unittest import mock
        from api import security
        env = {"ACCESS_CODE": "청년2026", "SESSION_SECRET": "s", "RATE_LIMIT_PER_HOUR": "2", "DAILY_LLM_REQUEST_CAP": "3"}
        with mock.patch.dict(os.environ, env):
            t = security.make_token()
            self.assertTrue(security.valid_token(t))
            self.assertFalse(security.valid_token(t[:-1] + ("0" if t[-1] != "0" else "1")))   # 서명 변조
            self.assertFalse(security.valid_token("garbage"))
            lim = security._Limiter()
            self.assertIsNone(lim.check_llm("1.1.1.1"))
            self.assertIsNone(lim.check_llm("1.1.1.1"))
            self.assertIn("1시간", lim.check_llm("1.1.1.1"))      # 사람별 시간당 2회
            self.assertIsNone(lim.check_llm("2.2.2.2"))
            self.assertIn("오늘", lim.check_llm("3.3.3.3"))       # 서버 전체 하루 3회
        with mock.patch.dict(os.environ, {**env, "ACCESS_CODE": "바뀐코드"}):
            self.assertFalse(security.valid_token(t))              # 코드를 바꾸면 기존 쿠키 무효


class ChunkingTest(unittest.TestCase):
    def tearDown(self):
        config.clear_overrides()

    def test_ids_and_size(self):
        doc = {"doc_id": "wiki-1", "source_type": "wiki", "source_label": "위키백과", "title": "T", "url": "u",
               "text": ("가나다라마바사 " * 30 + "\n\n") * 20}
        a = chunk_document(doc, "P1", "정책")
        self.assertTrue(all(cid.startswith("P1:wiki-1:") for cid, _, _ in a))
        self.assertNotEqual(chunk_document(doc, "P2", "정책")[0][0], a[0][0])   # 정책끼리 덮어쓰지 않음
        config.override(**{"chunking.wiki.chunk_size": 100, "chunking.wiki.chunk_overlap": 20})   # 기본(250)보다 작게
        self.assertGreater(len(chunk_document(doc, "P1", "정책")), len(a))

    def test_gov24_field_chunks(self):
        doc = {"doc_id": "gov24-1", "source_type": "gov24", "source_label": "정부24", "title": "서비스",
               "fields": {"구비서류": "신청서, 등본", "지원대상": "청년"}}
        chunks = chunk_document(doc, "P1", "정책")
        self.assertEqual([m["field"] for _, _, m in chunks], ["구비서류", "지원대상"])


if __name__ == "__main__":
    unittest.main()
