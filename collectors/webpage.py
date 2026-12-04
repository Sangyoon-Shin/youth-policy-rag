"""정책 참고사이트 수집 — 온통청년 정책의 '참고사이트 1·2'(refUrlAddr1/2) 링크를 한 번만 따라가 본문을 받는다.

정부24·정책 정보에 '대출 한도'·'상환 방법' 같은 세부 내용이 없어도, 주관기관 안내 페이지에는 있는 경우가 많다.
- 공공기관 도메인만 받는다 (collect.ref_site_domains: go.kr, or.kr …). 블로그·SNS·쇼핑 링크는 받지 않는다.
- robots.txt 가 막은 주소는 받지 않는다. 호출은 core.http 를 거친다(UA·간격·재시도).
- 링크를 더 타고 들어가지 않는다 (한 단계만).
- 자바스크립트로만 내용을 그리는 페이지는 본문이 비어 있어 건너뛴다.
"""
from __future__ import annotations

import hashlib
import re
from html.parser import HTMLParser
from urllib import robotparser
from urllib.parse import urljoin, urlparse

from core import config, http, log

logger = log.get(__name__)
SOURCE_TYPE, SOURCE_LABEL = "web", "참고 사이트"

_SKIP = {"script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form", "select", "button", "iframe"}
_BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "table", "section", "article", "ul", "ol"}
_MAIN_HINT = re.compile(r"(^|[\s_-])(content|contents|cont|main|sub_?content|article|board_view|view)([\s_-]|$)", re.I)
_robots: dict[str, robotparser.RobotFileParser | None] = {}


def doc_id(url: str) -> str:
    return "web-" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def allowed_domain(url: str) -> bool:
    host = urlparse(url).netloc.lower().split(":")[0]
    if urlparse(url).scheme not in ("http", "https") or not host:
        return False
    return any(host == d or host.endswith("." + d) for d in config.get("collect.ref_site_domains", ["go.kr"]))


def robots_allows(url: str) -> bool:
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = robotparser.RobotFileParser()
        try:
            rp.parse(http.get_text(base + "/robots.txt", quick=True).splitlines())
            _robots[base] = rp
        except http.HttpError:
            _robots[base] = None          # robots.txt 가 없으면 제한 없음으로 본다
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(http.user_agent(), url)


class _Text(HTMLParser):
    """본문 텍스트 추출: 메뉴·머리말·꼬리말은 버리고, 'content'·'main' 같은 본문 영역이 있으면 그 안만 쓴다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.stack: list[tuple[str, bool]] = []   # (태그, 본문 영역 여부)
        self.main_depth = 0
        self.all: list[str] = []
        self.main: list[str] = []
        self.title = ""
        self._in_title = False
        self.links: list[tuple[str, str, bool]] = []   # (href, 링크 글자, 본문 영역 안인가)
        self._link: list | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        if tag == "a" and not self.skip:
            href = (a.get("href") or "").strip()
            m = re.search(r"location\.href\s*=\s*['\"]([^'\"]+)", a.get("onclick") or "")
            if (not href or href.startswith(("#", "javascript:"))) and m:
                href = m.group(1)
            self._link = [href, [], self.main_depth > 0] if href else None
        if tag in _SKIP:
            self.skip += 1
        is_main = tag in ("main", "article") or bool(_MAIN_HINT.search(f"{a.get('id', '')} {a.get('class', '')}"))
        if tag not in ("br", "img", "input", "meta", "link", "hr"):
            self.stack.append((tag, is_main))
            if is_main:
                self.main_depth += 1
        if tag in _BLOCK:
            self._push("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "a" and self._link:
            label = re.sub(r"\s+", " ", "".join(self._link[1])).strip()
            self.links.append((self._link[0], label, self._link[2]))
            self._link = None
        if tag in _SKIP and self.skip:
            self.skip -= 1
        # 짝이 맞지 않는 HTML 도 있으므로 같은 태그가 나올 때까지 거슬러 닫는다
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for _, was_main in self.stack[i:]:
                    if was_main:
                        self.main_depth -= 1
                del self.stack[i:]
                break
        if tag in _BLOCK:
            self._push("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data.strip()
        if self._link is not None:
            self._link[1].append(data)
        if not self.skip:
            self._push(data)

    def _push(self, s: str):
        self.all.append(s)
        if self.main_depth > 0:
            self.main.append(s)


def _clean(parts: list[str]) -> str:
    text = "".join(parts).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if len(ln) > 1)


def extract_text(raw: str) -> tuple[str, str]:
    """HTML → (페이지 제목, 본문)"""
    p = _Text()
    p.feed(raw)
    main, whole = _clean(p.main), _clean(p.all)
    body = main if len(main) >= 300 else whole     # 본문 영역을 못 찾으면 전체(메뉴 제외)
    return p.title, body[: int(config.get("collect.ref_site_max_chars", 20000))]




# ── 탭 페이지 찾기 ──────────────────────────────────────────
# 예) https://www.kosaf.go.kr/ko/tuition.do?pg=tuition19 의 본문에 있는
#     ?pg=tuition19&ttab1=0(소개) · ttab1=1(신청대상) · ttab1=2 · ttab1=3 처럼
#     '같은 주소 + 탭 번호만 다른' 링크를 같은 안내의 다른 탭으로 보고 함께 받는다.
_TAB_PARAM = re.compile(r"tab|step", re.I)   # 게시글 번호(seq·idx) 같은 링크는 탭으로 보지 않는다
_LINK = re.compile(r"""(?:href|location\.href)\s*=\s*["']([^"'#][^"']*)["'][^>]*>(.*?)</a>|location\.href\s*=\s*["']([^"']+)["']""",
                   re.I | re.S)


def _same_page_tab(base: str, cand: str) -> bool:
    """cand 가 base 와 같은 경로이고, 원래 쿼리 값은 그대로 두고 '탭 같은 이름'의 값만 다르거나 추가된 주소인가."""
    from urllib.parse import parse_qsl
    b, c = urlparse(base), urlparse(cand)
    if (b.netloc, b.path) != (c.netloc, c.path) or c.query == b.query:
        return False
    bq, cq = dict(parse_qsl(b.query)), dict(parse_qsl(c.query))
    for k, v in bq.items():
        if cq.get(k) != v and not _TAB_PARAM.search(k):
            return False                      # 탭이 아닌 값(pg=…)이 다르면 다른 페이지
    changed = [k for k in cq if bq.get(k) != cq[k]]
    return bool(changed) and all(_TAB_PARAM.search(k) for k in changed)


def find_tab_links(base: str, raw: str) -> list[tuple[str, str]]:
    """본문 HTML 에서 같은 페이지의 탭 링크 [(주소, 탭 이름)]"""
    out, seen = [], set()
    for m in _LINK.finditer(raw):
        href, label = (m.group(1) or m.group(3) or "").strip(), m.group(2) or ""
        if not href or href.lower().startswith(("javascript:", "mailto:", "tel:")):
            continue
        url = urljoin(base, href.replace("&amp;", "&"))
        if url in seen or not _same_page_tab(base, url):
            continue
        seen.add(url)
        name = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", label)).strip()[:30]
        out.append((url, name))
    return out[: int(config.get("collect.ref_site_max_tabs", 6))]


def _doc(url: str, title: str, text: str, policy_name: str, tab: str = "") -> dict:
    head = (title or urlparse(url).netloc)[:60]
    return {
        "doc_id": doc_id(url),
        "source_type": SOURCE_TYPE,
        "source_label": SOURCE_LABEL,
        "title": f"{head}{' — ' + tab if tab else ''} ({policy_name[:30]})",
        "url": url,
        "text": text,
        "query": "ref:" + url,
    }


def fetch_url(url: str, policy_name: str) -> list[dict]:
    """참고사이트 1개 → [본문 문서 + 같은 페이지의 탭 문서들]. 받을 수 없으면 빈 목록."""
    if not allowed_domain(url):
        logger.info("참고사이트 건너뜀(공공기관 도메인 아님): %s", url)
        return []
    if not robots_allows(url):
        logger.info("참고사이트 건너뜀(robots.txt 금지): %s", url)
        return []
    raw = http.get_text(url, quick=True)
    title, text = extract_text(raw)
    docs, seen_text = [], set()
    if len(text) >= 300:                         # 자바스크립트로만 그리는 페이지는 본문이 비어 건너뛴다
        docs.append(_doc(url, title, text, policy_name))
        seen_text.add(hashlib.md5(text.encode("utf-8")).hexdigest())
    else:
        logger.info("참고사이트 본문 없음(%d자): %s", len(text), url)

    for tab_url, tab_name in find_tab_links(url, raw):
        if not robots_allows(tab_url):
            continue
        try:
            t_title, t_text = extract_text(http.get_text(tab_url, quick=True))
        except http.HttpError as e:
            logger.info("탭 페이지 실패 %s: %s", tab_url, e)
            continue
        h = hashlib.md5(t_text.encode("utf-8")).hexdigest()
        if len(t_text) < 300 or h in seen_text:     # 빈 탭·첫 화면과 같은 탭은 버린다
            continue
        seen_text.add(h)
        docs.append(_doc(tab_url, t_title or title, t_text, policy_name, tab_name))
    if len(docs) > 1:
        logger.info("참고사이트 %s → 탭 포함 %d개 페이지", url, len(docs))
    return docs


# ── 링크 따라가기용 (rag/link_browse.py) ─────────────────────
_FILE_EXT = (".hwp", ".hwpx", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".jpg", ".png", ".gif")


def fetch_page(url: str) -> dict | None:
    """페이지 1개 → {url, title, text, links:[(주소, 링크 글자)]}. 받을 수 없으면 None.
    links 는 같은 기관 사이트 안의 공공기관 도메인 링크만, 본문 영역 링크를 앞에 둔다."""
    if not allowed_domain(url) or not robots_allows(url):
        return None
    raw = http.get_text(url, quick=True)
    p = _Text()
    p.feed(raw)
    main, whole = _clean(p.main), _clean(p.all)
    text = (main if len(main) >= 300 else whole)[: int(config.get("collect.ref_site_max_chars", 20000))]
    links, seen = [], {url}
    for href, label, in_main in sorted(p.links, key=lambda x: not x[2]):     # 본문 링크 먼저
        if href.lower().startswith(("javascript:", "mailto:", "tel:")):
            continue
        full = urljoin(url, href.replace("&amp;", "&")).split("#")[0]
        if full in seen or not allowed_domain(full) or urlparse(full).path.lower().endswith(_FILE_EXT):
            continue
        seen.add(full)
        links.append((full, label[:40]))
    for tab_url, tab_name in find_tab_links(url, raw):                     # 탭 링크도 후보로
        if tab_url not in seen:
            seen.add(tab_url)
            links.append((tab_url, tab_name or "탭"))
    return {"url": url, "title": p.title, "text": text, "links": links}


def to_doc(page: dict, policy_name: str, note: str = "") -> dict:
    return _doc(page["url"], page["title"], page["text"], policy_name, note)
