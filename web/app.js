/* 청년정책 길잡이 — 프론트엔드. 서버와는 /api 의 JSON·SSE 로만 통신한다.
   화면: #/home(카테고리) · #/chat · #/elig · #/explore · #/how(동작 방식)
   대화 기록은 메모리에만 둔다. 새로고침하거나 서버를 다시 켜면 비어 있는 상태로 시작한다. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  const SUGGESTIONS = ["제출 서류 알려줘", "신청 자격이 어떻게 돼?", "신청 방법과 기간은?", "소득 기준은 얼마야?"];
  const EXPLORE_EXAMPLES = [
    "나 26살 미취업 청년인데, 신청할 수 있는 정책 알려줘",
    "서울 사는 29살 직장인이야",
    "경기도에서 창업 준비 중인 32살이야",
    "부산 사는 대학생 24살",
  ];
  const SOURCE_NAMES = { policy_meta: "정책 정보", wiki: "위키백과", namu: "나무위키", web: "참고 사이트", gov24: "정부24", pdf: "공고문 PDF" };
  const VIEWS = ["home", "chat", "elig", "explore", "how"];
  const SIDE_VIEWS = ["chat", "elig"];

  const state = {
    policy: null,        // 선택한 정책 상세
    histories: {},       // 정책별 대화 (메모리 전용)
    busy: false,
    options: null,
    health: null,
    topics: [],
    topic: null,         // 확정한 카테고리 key
    view: "home",
  };

  // 예전 버전이 브라우저에 남긴 대화 기록·마지막 정책을 지운다
  try { ["ypr.histories.v1", "ypr.lastPolicy.v1"].forEach((k) => localStorage.removeItem(k)); } catch { /* noop */ }

  /* ── 유틸 ─────────────────────────────── */
  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function safeUrl(u) {
    if (!u) return "";
    try {
      const url = new URL(u, location.origin);
      return ["http:", "https:"].includes(url.protocol) ? url.href : "";
    } catch { return ""; }
  }

  async function api(path, body) {
    const res = await fetch(path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (res.status === 401) { location.href = "/login"; throw new Error("접속 코드가 필요합니다."); }   // 배포 시 접속 코드
    let data = null;
    try { data = await res.json(); } catch { /* 본문 없음 */ }
    if (!res.ok) {
      const err = new Error((data && data.message) || "요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.");
      err.code = data && data.error_code;
      throw err;
    }
    return data;
  }

  /* 아주 작은 마크다운 렌더러: 제목, 목록, 굵게, [근거 n] — 먼저 이스케이프하므로 HTML 삽입은 불가 */
  function renderMarkdown(text) {
    const lines = esc(text).split(/\r?\n/);
    let html = "", list = null, para = [];
    const inline = (s) => s
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      // [보이는 글](https://…) — 이미 escape 된 문자열이라 http(s) 주소만 링크로 바꾼다
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
      .replace(/\[근거\s*([\d,\s]+)\]/g, (_, nums) =>
        nums.split(/[,\s]+/).filter(Boolean).map((n) => `<span class="cite" title="근거 ${n}">근거 ${n}</span>`).join(""));
    const flushPara = () => { if (para.length) { html += `<p>${inline(para.join("<br>"))}</p>`; para = []; } };
    const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
    for (const raw of lines) {
      const line = raw.trim();
      let m;
      if (!line) { flushPara(); closeList(); continue; }
      if ((m = line.match(/^#{1,6}\s+(.*)$/))) { flushPara(); closeList(); html += `<h4>${inline(m[1])}</h4>`; continue; }
      if ((m = line.match(/^[-*•]\s+(.*)$/))) {
        flushPara(); if (list !== "ul") { closeList(); html += "<ul>"; list = "ul"; }
        html += `<li>${inline(m[1])}</li>`; continue;
      }
      if ((m = line.match(/^\d+[.)]\s+(.*)$/))) {
        flushPara(); if (list !== "ol") { closeList(); html += "<ol>"; list = "ol"; }
        html += `<li>${inline(m[1])}</li>`; continue;
      }
      closeList(); para.push(line);
    }
    flushPara(); closeList();
    return html;
  }

  function sourceBadge(type, label) {
    return `<span class="src src-${esc(type)}">${esc(label || SOURCE_NAMES[type] || type)}</span>`;
  }

  function citationList(citations) {
    return `<ul class="cite-list">${citations.map((c) => {
      const url = safeUrl(c.url);
      const extra = c.page ? ` · ${c.page}쪽` : (c.field ? ` · ${esc(c.field)}` : "");
      const link = url ? `<a href="${esc(url)}" target="_blank" rel="noopener">원문 ↗</a>` : `<span class="muted small">원문 링크 없음</span>`;
      return `<li><span class="cite-n">[근거 ${c.n}]</span><span class="cite-title">${esc(c.title)}</span>${sourceBadge(c.source_type, c.source_label)}<span class="muted small">${extra}</span>${link}</li>`;
    }).join("")}</ul>`;
  }

  /* 아이콘 (stroke 1.8) */
  const P = (d) => `<path d="${d}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>`;
  const ICONS = {
    briefcase: P("M4 8h16v11H4zM9 8V5.5h6V8M4 13h16"),
    badge: P("M12 3l2.2 1.6 2.7-.1.8 2.6 2.2 1.6-.9 2.6.9 2.6-2.2 1.6-.8 2.6-2.7-.1L12 21l-2.2-1.6-2.7.1-.8-2.6-2.2-1.6.9-2.6-.9-2.6 2.2-1.6.8-2.6 2.7.1zM9 12l2 2 4-4"),
    id: P("M4 6h16v12H4zM8 10.5a1.5 1.5 0 1 0 0 .01M6.5 15c.4-1.2 1.4-1.8 2.5-1.8s2.1.6 2.5 1.8M14 10h3.5M14 13h3.5"),
    rocket: P("M12 15l-3-3c1-4 4-7 9-8-1 5-4 8-8 9zM9 12l-3 1-2 4 4-2 1-3M15 9h.01M7 17l-2 2"),
    key: P("M14.5 9.5a4 4 0 1 0 0 .01M12 12l-7 7M8 16l2 2M6 18l2 2"),
    home: P("M4 11l8-6 8 6v9H4zM10 20v-5h4v5"),
    coin: P("M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM14.5 9.5c-.5-.8-1.4-1.2-2.5-1.2-1.4 0-2.5.8-2.5 1.9 0 2.6 5 1.4 5 4 0 1.1-1.1 1.9-2.5 1.9-1.1 0-2-.4-2.5-1.2M12 6.5v1.8M12 15.7v1.8"),
    gift: P("M4 10h16v4H4zM5 14h14v6H5zM12 10v10M12 10c-2 0-4-1-4-3s3-2 4 3c1-5 4-5 4-3s-2 3-4 3"),
    book: P("M4 5.5c3-1 5.5-.8 8 1 2.5-1.8 5-2 8-1V19c-3-1-5.5-.8-8 1-2.5-1.8-5-2-8-1zM12 6.5V20"),
    heart: P("M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"),
    ticket: P("M4 7h16v3a2 2 0 0 0 0 4v3H4v-3a2 2 0 0 0 0-4zM14 7v10"),
    family: P("M8 8a2 2 0 1 0 0 .01M16 8a2 2 0 1 0 0 .01M5 20v-5a3 3 0 0 1 6 0v5M13 20v-5a3 3 0 0 1 6 0v5"),
    bus: P("M6 4h12a1 1 0 0 1 1 1v12H5V5a1 1 0 0 1 1-1zM5 11h14M8 17v2M16 17v2M8 14h.01M16 14h.01"),
    people: P("M9 8a3 3 0 1 0 0 .01M3.5 19c.6-3 2.8-4.5 5.5-4.5s4.9 1.5 5.5 4.5M16 6.5a2.5 2.5 0 1 1 0 5M17.5 14.5c1.7.4 2.7 1.9 3 4.5"),
    chat: P("M5 5h14v10H9l-4 4zM9 9.5h6M9 12h4"),
    doc: P("M7 3h7l4 4v14H7zM10 12h5M10 15.5h5"),
    sparkle: P("M12 4l1.8 5.2L19 11l-5.2 1.8L12 18l-1.8-5.2L5 11l5.2-1.8z"),
    building: P("M5 20V8l7-4 7 4v12M9 20v-5h6v5M9 10h.01M12 10h.01M15 10h.01M3 20h18"),
    pin: P("M12 21s-6-6-6-11a6 6 0 0 1 12 0c0 5-6 11-6 11zM12 8a2 2 0 1 0 0 4 2 2 0 0 0 0-4"),
    filter: P("M4 5h16l-6 7.5V19l-4-2v-4.5z"),
    layers: P("M12 4l8 4-8 4-8-4zM4 12l8 4 8-4M4 16l8 4 8-4"),
    search: P("M11 5a6 6 0 1 0 0 12 6 6 0 0 0 0-12zM15.5 15.5L20 20"),
    answer: P("M5 5h14v10H9l-4 4zM9 10l2 2 4-4"),
    check: P("M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM8.5 12.2l2.4 2.3 4.6-4.8"),
    cal: P("M4 5.5h16v14H4zM4 10h16M9 3.5v4M15 3.5v4"),
  };
  const svgIcon = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;

  /* ── 상태 표시 / 헬스 ─────────────────── */
  async function loadHealth() {
    try {
      const h = await api("/api/health");
      state.health = h;
      $("#metaCount").textContent = h.meta_count.toLocaleString();
      $("#docsTotal").textContent = h.docs_count.toLocaleString();
      const pill = $("#indexPill");
      $("#indexPillText").textContent = `정책 ${h.meta_count.toLocaleString()}건 색인`;
      pill.className = "index-pill " + (h.meta_count > 0 && !h.missing_keys.length ? "ok" : "bad");
      if (h.disclaimer) $("#disclaimerText").textContent = h.disclaimer;

      const msgs = [];
      if (h.missing_keys.length) msgs.push(`API 키가 설정되지 않았습니다: <code>${h.missing_keys.map(esc).join("</code>, <code>")}</code> — <code>.env</code> 파일을 확인하세요.`);
      if (h.meta_count === 0) msgs.push("정책 데이터가 색인되지 않았습니다. <code>python -m scripts.build_meta_index</code>를 실행하세요.");
      const banner = $("#banner");
      banner.innerHTML = msgs.join("<br>");
      banner.hidden = msgs.length === 0;
    } catch {
      $("#indexPillText").textContent = "서버 연결 실패";
      $("#indexPill").className = "index-pill bad";
    }
  }

  /* ── 화면 이동 (해시 라우터 + 상단 내비게이션) ─── */
  function parseHash() {
    const [view, anchor] = location.hash.replace(/^#\/?/, "").split("/");
    return { view: VIEWS.includes(view) ? view : "home", anchor: anchor || "" };
  }

  function go(view, anchor = "") {
    const next = `#/${view}${anchor ? "/" + anchor : ""}`;
    if (location.hash === next) route(); else location.hash = next;
  }

  function route() {
    const { view, anchor } = parseHash();
    const changed = view !== state.view;
    state.view = view;
    document.body.dataset.view = view;
    $$(".view").forEach((v) => { v.hidden = v.dataset.view !== view; });
    $("#layout").classList.toggle("with-side", SIDE_VIEWS.includes(view));
    $$(".nav-link").forEach((a) => {
      const on = a.dataset.view === view && (a.dataset.anchor || "") === anchor;
      a.classList.toggle("active", on);
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    slideNav();
    closeSidebar();
    Motion.reveal();
    if (view === "how") mountFlow();
    if (view === "explore") renderExploreTopics();
    if (anchor) {
      const el = document.getElementById(anchor);
      if (el) requestAnimationFrame(() => el.scrollIntoView({ behavior: Motion.reduced() ? "auto" : "smooth", block: "start" }));
    } else if (changed) {
      scrollTo({ top: 0, behavior: "auto" });
    }
    if (view === "chat" && state.policy) setTimeout(() => $("#chatInput").focus(), 0);
  }
  addEventListener("hashchange", route);

  function slideNav() {
    const nav = $("#nav");
    const active = $(".nav-link.active", nav);
    nav.classList.toggle("has-active", !!active);
    if (!active) return;
    nav.style.setProperty("--nav-x", `${active.offsetLeft}px`);
    nav.style.setProperty("--nav-w", `${active.offsetWidth}px`);
    if (nav.scrollWidth > nav.clientWidth) active.scrollIntoView({ block: "nearest", inline: "center" });
  }
  addEventListener("resize", slideNav);
  document.fonts?.ready.then(slideNav);   // 웹폰트가 늦게 오면 메뉴 폭이 바뀌므로 다시 잰다

  document.addEventListener("click", (e) => {
    if (e.target.closest('[data-action="focus-search"]')) openSearch();
  });

  function openSearch() {
    if (!SIDE_VIEWS.includes(state.view)) go("chat");
    if (matchMedia("(max-width: 820px)").matches) { $("#sidebar").classList.add("open"); $("#scrim").hidden = false; }
    setTimeout(() => search.focus(), 30);
  }

  /* ── 정책 선택 (자동완성) ─────────────── */
  const search = $("#policySearch");
  const list = $("#policyList");
  let searchTimer = null, activeIdx = -1, options = [], shown = 6;
  const PAGE = 6;   // 검색 결과는 카드 안에 6개씩 펼친다 (작은 스크롤 상자 대신)

  async function refreshOptions() {
    const q = search.value.trim();
    try {
      // 검색어가 없고 카테고리를 정했으면 그 분야 정책부터 보여준다
      if (!q && state.topic) options = (await api(`/api/topics/${encodeURIComponent(state.topic)}/policies?size=30`)).items;
      else options = await api(`/api/policies?q=${encodeURIComponent(q)}&limit=30`);
    } catch { options = []; }
    activeIdx = -1;
    shown = PAGE;
    renderOptions();
    openList(true);
  }
  function renderOptions() {
    const head = options.length ? `<li class="opt-head">${options.length >= 30 ? "30개 이상" : `${options.length}개`} 중 ${Math.min(shown, options.length)}개</li>` : "";
    const rows = options.slice(0, shown).map((p, i) => `<li role="option" data-i="${i}">
        <div class="opt-name">${esc(p.name)}</div>
        <div class="opt-meta">${esc(p.category_m || p.category_l || "")}${p.apply_period_text ? `<span>${esc(p.apply_period_text)}</span>` : ""}</div></li>`).join("");
    const more = options.length > shown ? `<li class="opt-more" data-more>더 보기 (${options.length - shown}개 남음)</li>` : "";
    list.innerHTML = options.length ? head + rows + more : `<li class="empty">검색 결과가 없습니다</li>`;
  }
  function openList(open) { list.hidden = !open; search.setAttribute("aria-expanded", String(open)); }
  function highlight(i) {
    $$("li[data-i]", list).forEach((li) => li.classList.toggle("active", Number(li.dataset.i) === i));
    const el = $(`li[data-i="${i}"]`, list); if (el) el.scrollIntoView({ block: "nearest" });
  }
  search.addEventListener("focus", refreshOptions);
  search.addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(refreshOptions, 150); });
  search.addEventListener("keydown", (e) => {
    if (list.hidden) return;
    if (e.key === "ArrowDown") {
      activeIdx = Math.min(activeIdx + 1, options.length - 1);
      if (activeIdx >= shown) { shown += PAGE; renderOptions(); }
      highlight(activeIdx); e.preventDefault();
    }
    else if (e.key === "ArrowUp") { activeIdx = Math.max(activeIdx - 1, 0); highlight(activeIdx); e.preventDefault(); }
    else if (e.key === "Enter" && options[Math.max(activeIdx, 0)]) { selectPolicy(options[Math.max(activeIdx, 0)].policy_id); e.preventDefault(); }
    else if (e.key === "Escape") openList(false);
  });
  list.addEventListener("mousedown", (e) => {
    if (e.target.closest("[data-more]")) { e.preventDefault(); shown += PAGE; renderOptions(); return; }
    const li = e.target.closest("li[data-i]");
    if (li) { e.preventDefault(); selectPolicy(options[Number(li.dataset.i)].policy_id); }
  });
  search.addEventListener("blur", () => setTimeout(() => openList(false), 120));

  /* ── 홈 정책 이름 검색 ─────────────── */
  const homeSearch = $("#homeSearch");
  const homeList = $("#homeList");
  let homeTimer = null, homeOpts = [], homeIdx = -1;

  async function refreshHome() {
    const q = homeSearch.value.trim();
    if (!q) { homeList.hidden = true; homeSearch.setAttribute("aria-expanded", "false"); return; }
    try { homeOpts = await api(`/api/policies?q=${encodeURIComponent(q)}&limit=10`); } catch { homeOpts = []; }
    if (homeSearch.value.trim() !== q) return;          // 그 사이 입력이 바뀌었으면 버린다
    homeIdx = -1;
    homeList.innerHTML = homeOpts.length ? homeOpts.map((p, i) => `<li role="option" data-i="${i}">
        <div class="opt-name">${esc(p.name)}</div>
        <div class="opt-meta">${esc(p.category_m || p.category_l || "")}${p.apply_period_text ? `<span>${esc(p.apply_period_text)}</span>` : ""}</div></li>`).join("")
      : `<li class="empty">'${esc(q)}' 이름의 정책을 찾지 못했어요</li>`;
    homeList.hidden = false;
    homeSearch.setAttribute("aria-expanded", "true");
  }
  async function pickHome(i) {
    const p = homeOpts[i];
    if (!p) return;
    homeList.hidden = true;
    if (await selectPolicy(p.policy_id)) go("chat");
  }
  homeSearch.addEventListener("input", () => { clearTimeout(homeTimer); homeTimer = setTimeout(refreshHome, 150); });
  homeSearch.addEventListener("focus", () => { if (homeSearch.value.trim()) refreshHome(); });
  homeSearch.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!homeOpts.length) return;
      homeIdx = e.key === "ArrowDown" ? Math.min(homeIdx + 1, homeOpts.length - 1) : Math.max(homeIdx - 1, 0);
      $$("li[data-i]", homeList).forEach((li) => li.classList.toggle("active", Number(li.dataset.i) === homeIdx));
      e.preventDefault();
    }
    else if (e.key === "Enter") { e.preventDefault(); pickHome(Math.max(homeIdx, 0)); }
    else if (e.key === "Escape") homeList.hidden = true;
  });
  homeList.addEventListener("mousedown", (e) => {
    const li = e.target.closest("li[data-i]");
    if (li) { e.preventDefault(); pickHome(Number(li.dataset.i)); }
  });
  homeSearch.addEventListener("blur", () => setTimeout(() => { homeList.hidden = true; }, 120));

  async function selectPolicy(policyId, { quiet = false } = {}) {
    openList(false);
    try {
      const d = await api(`/api/policies/${encodeURIComponent(policyId)}`);
      state.policy = d;
      search.value = d.name;
      search.blur();
      renderPolicyCard();
      renderChat();
      renderEligForm();
      closeSidebar();
      return true;
    } catch (err) {
      if (!quiet) Toast.show({ type: "error", title: "정책을 열지 못했어요", message: err.message, duration: 4500 });
      return false;
    }
  }

  function renderPolicyCard() {
    const p = state.policy;
    $("#policyCard").hidden = !p;
    $("#docsSection").hidden = !p;
    if (!p) return;
    $("#pcCategory").textContent = [p.category_l, p.category_m].filter(Boolean).join(" › ") || "분야 정보 없음";
    $("#pcSample").hidden = !p.is_sample;
    $("#pcName").textContent = p.name;
    $("#pcSupport").textContent = p.support_content || p.description || "";
    $("#pcAge").textContent = p.target.age;
    $("#pcRegion").textContent = p.target.region;
    $("#pcJob").textContent = p.target.job;
    $("#pcIncome").textContent = p.target.income;
    $("#pcPeriod").textContent = p.apply_period_text || "-";
    $("#pcOrg").textContent = p.org_supervise || "-";
    const link = safeUrl(p.source_url || p.apply_url);
    $("#pcLink").hidden = !link;
    if (link) $("#pcLink").href = link;
    renderDocs(p.collected_docs || []);
  }

  function renderDocs(docs) {
    $("#docsCount").textContent = docs.length ? `${docs.length}건` : "";
    $("#docsEmpty").hidden = docs.length > 0;
    $("#docsList").innerHTML = docs.map((d) => {
      const url = safeUrl(d.url);
      const title = url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(d.title)}</a>` : esc(d.title);
      const type = d.source_type || "wiki";
      return `<li>${sourceBadge(type, d.source_label)}<span>${title}</span></li>`;
    }).join("");
  }

  async function refreshPolicyDetail() {
    if (!state.policy) return;
    try {
      const d = await api(`/api/policies/${encodeURIComponent(state.policy.policy_id)}`);
      state.policy = d;
      renderDocs(d.collected_docs || []);
    } catch { /* 무시 */ }
    loadHealth();
  }

  /* ── 카테고리 ─────────────────────────── */
  const topicGrid = $("#topicGrid");
  const topicDetail = $("#topicDetail");
  const topicStage = $("#topicStage");
  const topicView = { key: null, page: 1, sido: "전국", rect: null };   // '전국' = 전국 단위 정책만, 시도 = 그 지역 정책만

  function topicOf(key) { return state.topics.find((t) => t.key === key); }

  async function loadTopics() {
    try { state.topics = await api("/api/topics"); } catch { state.topics = []; }
    topicGrid.innerHTML = state.topics.map((t, i) => `
      <button type="button" class="topic-card tone-${esc(t.tone)}${t.key === state.topic ? " picked" : ""}" data-key="${esc(t.key)}" style="--i:${i}">
        <span class="topic-icon">${svgIcon(t.icon)}</span>
        <span class="topic-name">${esc(t.label)}</span>
        <span class="topic-desc">${esc(t.desc)}</span>
        <span class="topic-count">${t.count.toLocaleString()}개 정책</span>
      </button>`).join("") || `<div class="notice">카테고리를 불러오지 못했습니다.</div>`;
    renderTopicChips();
  }

  topicGrid.addEventListener("click", (e) => {
    const card = e.target.closest(".topic-card");
    if (card) openTopic(card.dataset.key, card);
  });

  /* 카드가 상세로 펼쳐짐: 상세 패널을 제자리에 그린 뒤 clip-path 를 카드 영역 → 전체로 넓힌다 (내용이 늘어나 보이지 않게) */
  function insetFor(rect, w, h, round) {
    const t = Math.max(0, rect.top), l = Math.max(0, rect.left);
    const r = Math.max(0, w - rect.left - rect.width), b = Math.max(0, h - rect.top - rect.height);
    return `inset(${t}px ${r}px ${b}px ${l}px round ${round}px)`;
  }

  async function openTopic(key, card) {
    const t = topicOf(key);
    if (!t) return;
    const sr = topicStage.getBoundingClientRect(), cr = card.getBoundingClientRect();
    topicView.rect = { top: cr.top - sr.top, left: cr.left - sr.left, width: cr.width, height: cr.height };
    topicView.key = key; topicView.page = 1; topicView.sido = topicView.sido || "전국";
    confirmTopic(key, { toast: true });

    topicDetail.className = `topic-detail tone-${t.tone}`;
    topicDetail.style.minHeight = `${topicGrid.offsetHeight}px`;
    topicDetail.innerHTML = topicHeader(t) + `<div class="topic-body"><div class="topic-list">${skeletonRows()}</div></div>`;
    topicDetail.hidden = false;
    topicGrid.hidden = true;
    if (!Motion.reduced()) {
      const w = topicDetail.offsetWidth, h = topicDetail.offsetHeight;
      topicDetail.animate([{ clipPath: insetFor(topicView.rect, w, h, 20) }, { clipPath: "inset(0px 0px 0px 0px round 24px)" }],
        { duration: 560, easing: "cubic-bezier(.2,.8,.2,1)" });
    }
    const top = topicStage.getBoundingClientRect().top;
    if (top < 70 || top > innerHeight * 0.4) scrollBy({ top: top - 90, behavior: Motion.reduced() ? "auto" : "smooth" });
    await loadTopicPage();
    $(".topic-back", topicDetail)?.focus({ preventScroll: true });
  }

  function closeTopic() {
    if (topicDetail.hidden) return;
    const key = topicView.key;
    const finish = () => {
      topicDetail.hidden = true;
      topicDetail.style.minHeight = "";
      topicGrid.hidden = false;
      topicGrid.querySelector(`[data-key="${key}"]`)?.focus({ preventScroll: true });
    };
    if (Motion.reduced() || !topicView.rect) { finish(); return; }
    const w = topicDetail.offsetWidth;
    // 접힐 때는 카드 위치 기준으로 다시 맞춘다 (높이는 그리드 높이)
    topicDetail.style.minHeight = "";
    topicDetail.classList.add("closing");
    const h = topicDetail.offsetHeight;
    const anim = topicDetail.animate([{ clipPath: "inset(0px 0px 0px 0px round 24px)" }, { clipPath: insetFor(topicView.rect, w, h, 20) }],
      { duration: 420, easing: "cubic-bezier(.4,0,.2,1)" });
    anim.onfinish = () => { topicDetail.classList.remove("closing"); finish(); };
  }

  function topicHeader(t) {
    const sidos = (state.options && state.options.sido) || [];
    return `<div class="topic-head">
        <button type="button" class="topic-back" data-act="close" aria-label="카테고리 목록으로">
          <svg viewBox="0 0 24 24" aria-hidden="true">${P("M15 5l-7 7 7 7")}</svg>
        </button>
        <span class="topic-icon big">${svgIcon(t.icon)}</span>
        <div class="topic-title">
          <h3>${esc(t.label)}</h3>
          <p>${esc(t.desc)}</p>
        </div>
        <span class="confirmed" title="정책 찾기에도 이 분야가 적용돼요">✓ 분야 확정</span>
      </div>
      <div class="topic-tools">
        <label class="sido-pick"><span>지역</span>
          <select data-act="sido">${["전국", ...sidos].map((s) => `<option${s === topicView.sido ? " selected" : ""}>${esc(s)}</option>`).join("")}</select>
        </label>
        <span class="topic-total muted small" data-ref="total"></span>
        <span class="pb-spacer"></span>
        <button type="button" class="ghost-btn" data-act="explore">이 분야로 맞춤 추천 →</button>
      </div>`;
  }

  function skeletonRows() {
    return Array.from({ length: 4 }, () => `<div class="topic-row skeleton"><span></span><span></span></div>`).join("");
  }

  async function loadTopicPage() {
    const key = topicView.key;
    const body = $(".topic-body", topicDetail);
    if (!body) return;
    const listEl = $(".topic-list", body);
    listEl.classList.add("loading");
    try {
      const qs = new URLSearchParams({ page: topicView.page, size: 10 });
      if (topicView.sido) qs.set("sido", topicView.sido);
      const r = await api(`/api/topics/${encodeURIComponent(key)}/policies?${qs}`);
      if (topicView.key !== key) return;
      topicView.page = r.page;
      $('[data-ref="total"]', topicDetail).textContent = `${r.total.toLocaleString()}개 · ${r.page}/${r.pages}쪽`;
      body.innerHTML = (r.items.length ? `<div class="topic-list">${r.items.map((p, i) => `
          <button type="button" class="topic-row" data-id="${esc(p.policy_id)}" style="--i:${i}">
            <span class="row-main">
              <strong>${esc(p.name)}</strong>
              <span class="row-sum">${esc(p.summary || "")}</span>
            </span>
            <span class="row-meta">
              <span class="chip">${esc(p.region || "-")}</span>
              <span class="muted small">${esc(p.apply_period_text || "기간 정보 없음")}</span>
            </span>
            <span class="row-go" aria-hidden="true">질문하기 →</span>
          </button>`).join("")}</div>`
        : `<div class="notice">이 지역에서만 시행하는 정책이 없어요. '전국'을 고르면 전국 단위 정책을 볼 수 있어요.</div>`)
        + pager(r.page, r.pages);
    } catch (err) {
      body.innerHTML = `<div class="notice error">${esc(err.message)}</div>`;
    }
  }

  function pager(page, pages) {
    if (pages <= 1) return "";
    const from = Math.max(1, Math.min(page - 2, pages - 4)), to = Math.min(pages, from + 4);
    let html = `<nav class="pager" aria-label="쪽 이동"><button type="button" data-page="${page - 1}" ${page <= 1 ? "disabled" : ""} aria-label="이전 쪽">‹</button>`;
    for (let i = from; i <= to; i++) html += `<button type="button" data-page="${i}" class="${i === page ? "on" : ""}" ${i === page ? 'aria-current="page"' : ""}>${i}</button>`;
    return html + `<button type="button" data-page="${page + 1}" ${page >= pages ? "disabled" : ""} aria-label="다음 쪽">›</button></nav>`;
  }

  topicDetail.addEventListener("click", async (e) => {
    const act = e.target.closest("[data-act]")?.dataset.act;
    if (act === "close") { closeTopic(); return; }
    if (act === "explore") { go("explore"); setTimeout(() => $("#exploreInput").focus(), 50); return; }
    const pg = e.target.closest("[data-page]");
    if (pg && !pg.disabled) {
      topicView.page = Number(pg.dataset.page);
      await loadTopicPage();
      topicDetail.scrollIntoView({ behavior: Motion.reduced() ? "auto" : "smooth", block: "start" });
      return;
    }
    const row = e.target.closest(".topic-row[data-id]");
    if (row && await selectPolicy(row.dataset.id)) go("chat");
  });
  topicDetail.addEventListener("change", (e) => {
    if (e.target.dataset.act === "sido") { topicView.sido = e.target.value; topicView.page = 1; loadTopicPage(); }
  });
  topicDetail.addEventListener("keydown", (e) => { if (e.key === "Escape") closeTopic(); });

  function confirmTopic(key, { toast = false } = {}) {
    const prev = state.topic;
    state.topic = key || null;
    $$(".topic-card", topicGrid).forEach((c) => c.classList.toggle("picked", c.dataset.key === state.topic));
    renderTopicChips();
    renderExploreTopics();
    if (toast && key && key !== prev) {
      Toast.show({ type: "success", title: `'${topicOf(key).label}' 분야로 정했어요`, message: "정책 찾기와 정책 검색에도 이 분야가 먼저 적용돼요.", duration: 3000 });
    }
  }

  function renderTopicChips() {
    const t = topicOf(state.topic);
    const side = $("#sideTopic");
    side.hidden = !t;
    side.innerHTML = t ? `<span class="topic-chip tone-${esc(t.tone)}">${svgIcon(t.icon)}${esc(t.label)}<button type="button" data-clear-topic aria-label="분야 해제">×</button></span>` : "";
  }
  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-clear-topic]")) confirmTopic(null);
  });

  /* ── 질문하기 ────────────────────────── */
  const messagesEl = $("#messages");
  const input = $("#chatInput");

  function history() {
    const id = state.policy.policy_id;
    return (state.histories[id] ||= []);
  }

  function renderChat() {
    const has = !!state.policy;
    $("#chatEmpty").hidden = has;
    $("#chat").hidden = !has;
    if (!has) return;
    $("#chatTitle").textContent = state.policy.name;
    messagesEl.innerHTML = "";
    history().forEach((m) => messagesEl.appendChild(m.role === "user" ? userBubble(m.text) : botCard(m)));
    $("#suggestions").innerHTML = SUGGESTIONS.map((s) => `<button type="button" class="sugg">${esc(s)}</button>`).join("");
    $("#suggestions").hidden = history().length > 0;
    scrollBottom();
  }

  function userBubble(text) {
    const el = document.createElement("div");
    el.className = "msg-user";
    el.textContent = text;
    return el;
  }

  function botCard(m) {
    const wrap = document.createElement("div");
    wrap.className = "msg-bot";
    const card = document.createElement("div");
    card.className = "bot-card";
    wrap.appendChild(card);
    fillBot(card, m);
    return wrap;
  }

  function traceHtml(c) {
    if (!c || !c.queries || !c.queries.length) return "";
    // 버린 후보는 화면에 두지 않는다. 검증(명세 4.2)용으로는 scripts/show_collect_log.py · /api/policies/{id}/collect-log 에 남는다
    const sel = c.selected.map((s) => `<li>${sourceBadge(s.id.split("-")[0], s.source_label)} ${esc(s.title)}${c.forced.includes(s.id) ? " <strong>(항상 포함)</strong>" : ""}${s.reason ? ` — <span class="muted">${esc(s.reason)}</span>` : ""}</li>`).join("");
    const kw = (q) => q.startsWith("namu:") ? `<span class="kw kw-namu">나무위키 · ${esc(q.slice(5))}</span>` : `<span class="kw">${esc(q)}</span>`;
    return `<details class="fold"><summary>문서 수집 과정 보기</summary><div class="fold-body trace">
      <h5>검색어</h5><div>${c.queries.map(kw).join("")}</div>
      ${c.cached ? `<p class="muted">이전에 수집한 검색어라 새로 수집하지 않았습니다.</p>` : `
      <h5>후보 ${c.candidates ?? "-"}건 중 색인한 문서 (${c.selected.length})</h5>${sel ? `<ul>${sel}</ul>` : `<p class="muted">새로 색인한 문서 없음</p>`}`}
    </div></details>`;
  }

  function fillBot(card, m) {
    if (m.error) {
      card.innerHTML = `<div class="notice error">${esc(m.error)}</div>`;
      return;
    }
    const docs = m.collect && m.collect.doc_titles ? m.collect.doc_titles.length : 0;
    // 수집이 끝나면 수집된 문서 제목을 함께 보여준다
    const titles = (list) => list.slice(0, 4).map(esc).join(" · ") + (list.length > 4 ? ` 외 ${list.length - 4}건` : "");
    const cachedLine = m.collect && m.collect.cached ? (docs ? `<div class="cached">이미 수집된 문서 ${docs}건 사용 — ${titles(m.collect.doc_titles)}</div>` : "")
      : (m.collect && m.collect.selected && m.collect.selected.length ? `<div class="cached">새 문서 ${m.collect.selected.length}건 수집 · 색인 — ${titles(m.collect.selected.map((x) => x.title))}</div>` : "");
    const notices = (m.notices || []).map((n) => `<div class="msg-notice">${esc(n)}</div>`).join("");
    const cites = m.citations && m.citations.length
      ? `<details class="fold" open><summary>답변에 사용한 근거 ${m.citations.length}건</summary><div class="fold-body">${citationList(m.citations)}</div></details>`
      : "";
    card.innerHTML = `${cachedLine}<div class="answer">${renderMarkdown(m.answer || "")}</div>${notices}${cites}${traceHtml(m.collect)}`;
  }

  function scrollBottom() { messagesEl.scrollTop = messagesEl.scrollHeight; }

  /* 서버 진행 메시지 → 진행률(%) */
  const STAGE_PCT = [
    [/^검색어 추출/, 8], [/^참고 사이트/, 14], [/^링크 따라가는 중/, 16], [/^공고문 PDF/, 30], [/^이미 수집된/, 55], [/^문서 후보 검색/, 20], [/^문서 선별/, 36],
    [/^문서 수집 중 \((\d+)\/(\d+)\)/, (m) => 42 + (22 * Number(m[1])) / Math.max(1, Number(m[2]))],
    [/^색인/, 68], [/^근거 검색/, 78], [/^답변 생성/, 86],
  ];
  function pctOf(message) {
    for (const [re, v] of STAGE_PCT) {
      const m = message.match(re);
      if (m) return typeof v === "function" ? v(m) : v;
    }
    return null;
  }

  async function sendQuestion(text, effort) {
    const q = text.trim();
    if (!q || state.busy || !state.policy) return;
    const policyId = state.policy.policy_id;
    const policyName = state.policy.name;
    const hist = history();
    hist.push({ role: "user", text: q });
    $("#suggestions").hidden = true;
    messagesEl.appendChild(userBubble(q));

    const wrap = document.createElement("div");
    wrap.className = "msg-bot";
    wrap.innerHTML = `<div class="bot-card waiting"><div class="status"><span class="ring-slot"></span><span class="status-copy"><span class="status-text shimmer">요청 보내는 중</span><ul class="steps"></ul></span></div></div>`;
    messagesEl.appendChild(wrap);
    scrollBottom();
    const card = $(".bot-card", wrap);
    const steps = $(".steps", wrap);
    const statusText = $(".status-text", wrap);

    // 진행률은 채팅 카드 안의 원형 링으로만 보여준다
    const ring = Ring.create(44);
    $(".ring-slot", wrap).appendChild(ring.el);
    const follow = Ring.follower((v) => ring.set(v));
    const progress = (pct) => follow.to(pct);
    progress(3);

    setBusy(true);
    const msg = { role: "bot" };
    const ctrl = new AbortController();
    state.abort = ctrl;
    const body = { policy_id: policyId, question: q };
    if (effort && effort.top_k) body.top_k = effort.top_k;
    if (effort && effort.search_type) body.search_type = effort.search_type;
    try {
      const res = await fetch("/api/chat/stream", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body), signal: ctrl.signal,
      });
      if (res.status === 401) { location.href = "/login"; return; }
      if (!res.ok || !res.body) {
        let data = null; try { data = await res.json(); } catch { /* noop */ }
        throw new Error((data && data.message) || "요청을 처리하지 못했습니다.");
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, idx); buf = buf.slice(idx + 2);
          const ev = (block.match(/^event: (.*)$/m) || [])[1];
          const dataLine = (block.match(/^data: (.*)$/m) || [])[1];
          if (!ev || !dataLine) continue;
          const data = JSON.parse(dataLine);
          if (ev === "status") {
            $$("li", steps).forEach((li) => li.classList.add("done"));
            const li = document.createElement("li"); li.textContent = data.message; steps.appendChild(li);
            statusText.textContent = data.message + "…";
            const pct = pctOf(data.message);
            if (pct !== null) progress(pct);
          } else if (ev === "collect") msg.collect = data;
          else if (ev === "answer") { Object.assign(msg, data); progress(96); }
          else if (ev === "citations") msg.citations = data.citations;
          else if (ev === "error") msg.error = data.message;
        }
      }
      if (!msg.answer && !msg.error) msg.error = "답변을 받지 못했습니다. 잠시 후 다시 시도해 주세요.";
    } catch (err) {
      msg.error = err.name === "AbortError" ? "답변을 멈췄습니다." : (err.message || "서버에 연결하지 못했습니다.");
    }
    state.abort = null;
    follow.finish();
    // 다른 화면에 가 있을 때만 알림으로 알려준다
    if (state.view !== "chat") {
      if (msg.error) Toast.show({ type: "error", title: "답변을 받지 못했어요", message: msg.error, duration: 4500 });
      else Toast.show({ type: "success", title: "답변이 도착했어요", message: policyName, duration: 3000 });
    }
    await new Promise((r) => setTimeout(r, msg.error ? 0 : 280));   // 링이 100% 가 되는 걸 잠깐 보여준다
    follow.stop();

    (state.histories[policyId] ||= []).push(msg);
    // 응답을 기다리는 동안 다른 정책으로 바꿨다면 그 화면에는 그리지 않는다 (대화 분리)
    if (state.policy && state.policy.policy_id === policyId) {
      card.classList.remove("waiting");
      fillBot(card, msg);
      scrollBottom();
      refreshPolicyDetail();
    }
    setBusy(false);
  }

  function setBusy(b) {
    state.busy = b;
    bar.setBusy(b);
  }

  /* 프롬프트 바: '/' 빠른 질문, '+' 바로가기, 근거 범위 단계 */
  const COMMANDS = [
    { key: "docs", name: "/서류", text: "제출 서류 알려줘", icon: svgIcon("doc") },
    { key: "elig", name: "/자격", text: "신청 자격이 어떻게 돼?", icon: svgIcon("check") },
    { key: "period", name: "/기간", text: "신청 기간과 신청 방법은?", icon: svgIcon("cal") },
    { key: "income", name: "/소득", text: "소득 기준은 얼마야?", icon: svgIcon("coin") },
    { key: "summary", name: "/요약", text: "이 정책을 한눈에 요약해줘", icon: svgIcon("sparkle") },
  ];
  const SHORTCUTS = [
    ...COMMANDS.slice(0, 3).map((c) => ({ ...c, name: c.text, description: c.name })),
    { key: "go-elig", name: "자격 판정하기", description: "내 조건으로 조건별 판정", icon: svgIcon("check"), action: "elig" },
    { key: "go-explore", name: "조건으로 정책 찾기", description: "나이·지역으로 맞는 정책", icon: svgIcon("search"), action: "explore" },
  ];
  const EFFORTS = [
    { key: "brief", label: "간결", top_k: 3, description: "외부 문서 근거 3개만 써서 빠르게 답해요." },
    { key: "default", label: "기본", top_k: 5, description: "외부 문서 근거 5개로 답해요. (설정 기본값)" },
    { key: "deep", label: "꼼꼼", top_k: 8, description: "외부 문서 근거 8개까지 넓게 살펴봐요." },
    { key: "diverse", label: "다양", search_type: "mmr", description: "MMR 검색으로 서로 다른 문서에서 고르게 근거를 모아요." },
  ];
  const bar = new window.PromptBar({
    root: $("#promptBar"), field: $("#pbField"), input, menu: $("#pbMenu"),
    plusBtn: $("#pbPlus"), effortBtn: $("#pbEffort"), effortLabel: $("#pbEffortLabel"),
    sendBtn: $("#sendBtn"), glyph: $("#pbGlyph"), glyphPath: $("#pbGlyphPath"), sparkCanvas: $("#pbSparks"),
    commands: COMMANDS, shortcuts: SHORTCUTS, efforts: EFFORTS, defaultEffort: "default", maxRows: 5,
    onSend: (text, { effort }) => sendQuestion(text, effort),
    onStop: () => state.abort?.abort(),
    onShortcut: (row) => go(row.action),
  });
  $("#suggestions").addEventListener("click", (e) => { const b = e.target.closest(".sugg"); if (b) sendQuestion(b.textContent, bar.effort); });
  $("#clearChat").addEventListener("click", () => {
    if (!state.policy || state.busy) return;
    if (!confirm("이 정책의 대화 기록을 지울까요?")) return;
    delete state.histories[state.policy.policy_id];
    renderChat();
    Toast.show({ title: "대화를 지웠어요", duration: 2000 });
  });

  /* 응답이 하나로 오는 요청(자격 판정·정책 찾기)용 진행 표시: 결과 자리에 원형 링 + 단계 문구를 시간에 맞춰 넘긴다 */
  function timedProgress(out, stages) {
    out.innerHTML = `<div class="glass-card loading-block"><span class="ring-slot"></span><span class="status-copy"><span class="status-text shimmer"></span><span class="muted small">${esc(stages[0][3] || "")}</span></span></div>`;
    const ring = Ring.create(44);
    $(".ring-slot", out).appendChild(ring.el);
    const follow = Ring.follower((v) => ring.set(v));
    const text = $(".status-text", out);
    const step = ([pct, t]) => { follow.to(pct); text.textContent = t + "…"; };
    step(stages[0]);
    const timers = stages.slice(1).map((st) => setTimeout(() => step(st), st[2]));
    return { done() { timers.forEach(clearTimeout); follow.stop(); } };
  }

  /* ── 자격 판정 ────────────────────────── */
  const eligForm = $("#eligForm");

  function fillSelect(name, values) {
    const sel = $(`select[name="${name}"]`, eligForm);
    sel.innerHTML = `<option value="">선택 안 함</option>` + values.map((v) => `<option>${esc(v)}</option>`).join("");
  }

  function renderEligForm() {
    const has = !!state.policy;
    $("#eligNoPolicy").hidden = has;
    eligForm.hidden = !has;
    $("#eligResult").innerHTML = "";
    if (has) $("#eligPolicyName").textContent = state.policy.name;
  }

  const RES_CLASS = { "충족": "res-ok", "미충족": "res-no", "확인필요": "res-check" };
  const RES_ICON = { "충족": "✓", "미충족": "✕", "확인필요": "?" };

  eligForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.policy) return;
    const fd = new FormData(eligForm);
    const profile = {};
    for (const [k, v] of fd.entries()) {
      if (v === "") continue;
      profile[k] = ["age", "income_annual"].includes(k) ? Number(v) : v;
    }
    const out = $("#eligResult");
    const btn = $("#eligBtn");
    btn.disabled = true;
    const tp = timedProgress(out, [[8, "규칙으로 판정할 조건 확인 중", 0, "서술형 조건은 문서를 찾아 판정하므로 조금 걸릴 수 있어요."], [35, "자격 관련 문서 찾는 중", 1200], [62, "서술형 조건 판정 중", 6000], [80, "결과 정리 중", 14000]]);
    try {
      const r = await api("/api/eligibility", { policy_id: state.policy.policy_id, profile });
      const cls = r.overall.includes("가능") ? "ok" : (r.overall.includes("아닐") ? "no" : "check");
      const rows = r.rows.map((row) => `<tr>
        <td><strong>${esc(row.condition)}</strong><br><span class="by">${row.judged_by === "LLM" ? "문서 근거 판정" : "규칙 판정"}</span></td>
        <td>${esc(row.user_value)}</td>
        <td>${esc(row.policy_rule)}</td>
        <td><span class="res ${RES_CLASS[row.result] || "res-check"}">${RES_ICON[row.result] || "?"} ${esc(row.result)}</span>${row.note ? `<span class="note">${esc(row.note)}</span>` : ""}</td>
        <td>${(row.evidence || []).map((n) => `<span class="cite">근거 ${n}</span>`).join("")}</td>
      </tr>`).join("");
      out.innerHTML = `<div class="glass-card result-card">
        <div class="verdict ${cls}"><span class="verdict-icon">${cls === "ok" ? "✓" : cls === "no" ? "✕" : "?"}</span>${esc(r.overall)}</div>
        <div class="table-wrap"><table class="rows">
          <thead><tr><th>조건</th><th>내 정보</th><th>정책 기준</th><th>결과</th><th>근거</th></tr></thead>
          <tbody>${rows}</tbody></table></div>
        ${r.citations.length ? `<details class="fold" open><summary>판정에 사용한 근거 ${r.citations.length}건</summary><div class="fold-body">${citationList(r.citations)}</div></details>` : ""}
        <div class="msg-notice">${esc(r.disclaimer)}</div>
      </div>`;
      tp.done();
      refreshPolicyDetail();
    } catch (err) {
      tp.done();
      out.innerHTML = `<div class="notice error">${esc(err.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  });

  /* ── 정책 찾기 ────────────────────────── */
  $("#exploreExamples").innerHTML = EXPLORE_EXAMPLES.map((s) => `<button type="button" class="sugg">${esc(s)}</button>`).join("");
  $("#exploreExamples").addEventListener("click", (e) => {
    const b = e.target.closest(".sugg"); if (!b) return;
    $("#exploreInput").value = b.textContent; $("#exploreForm").requestSubmit();
  });
  const COND_LABEL = { age: (v) => `만 ${v}세`, sido: (v) => v, job_status: (v) => v, category: (v) => `분야: ${v}`, income_annual: (v) => `연소득 ${v}만원`, keywords: (v) => `키워드: ${v.join(", ")}` };

  function renderExploreTopics() {
    const box = $("#exploreTopics");
    if (!state.topics.length) { box.innerHTML = ""; return; }
    box.innerHTML = `<span class="topic-pick-label">관심 분야</span>` + state.topics.map((t) =>
      `<button type="button" class="topic-chip tone-${esc(t.tone)}${t.key === state.topic ? " on" : ""}" data-topic="${esc(t.key)}" aria-pressed="${t.key === state.topic}">${svgIcon(t.icon)}${esc(t.label)}</button>`).join("");
  }
  $("#exploreTopics").addEventListener("click", (e) => {
    const b = e.target.closest("[data-topic]");
    if (b) confirmTopic(b.dataset.topic === state.topic ? null : b.dataset.topic);
  });

  $("#exploreForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    let q = $("#exploreInput").value.trim();
    const t = topicOf(state.topic);
    if (!q && t) q = `${t.label} 관련 정책 알려줘`;
    if (!q) { $("#exploreInput").focus(); return; }
    const out = $("#exploreResult");
    const btn = $("#exploreBtn");
    btn.disabled = true;
    const tp = timedProgress(out, [[10, "조건 해석 중", 0], [40, "후보 정책 검색 중", 1500], [70, "조건에 맞는 정책 선별 중", 3500]]);
    try {
      const r = await api("/api/explore", { query: q, topic: state.topic });
      const conds = Object.entries(r.conditions).filter(([k]) => COND_LABEL[k]).map(([k, v]) => `<span class="cond">${esc(COND_LABEL[k](v))}</span>`).join("");
      const topicCond = t ? `<span class="cond cond-topic">카테고리: ${esc(t.label)}</span>` : "";
      const cards = r.results.map((p, i) => `<button type="button" class="policy-tile tilt" data-id="${esc(p.policy_id)}" style="animation-delay:${i * 70}ms">
        <span class="tilt-inner">
          <span class="policy-head"><span class="chip">${esc([p.category_l, p.category_m].filter(Boolean).join(" › "))}</span>${p.is_sample ? `<span class="chip chip-sample">샘플</span>` : ""}</span>
          <h3>${esc(p.name)}</h3>
          <p class="reason">${esc(p.reason)}</p>
          <span class="period">신청기간 ${esc(p.apply_period_text || "-")}</span>
          <span class="go">이 정책에 질문하기 →</span>
        </span></button>`).join("");
      out.innerHTML = `<div class="cond-row">해석한 조건 ${topicCond}${conds || (topicCond ? "" : `<span class="muted">특정 조건 없음</span>`)}</div>
        ${r.results.length ? `<div class="cards">${cards}</div>` : `<div class="notice warn">${esc(r.notice || "조건에 맞는 정책을 찾지 못했습니다.")}</div>`}`;
      tp.done();
    } catch (err) {
      tp.done();
      out.innerHTML = `<div class="notice error">${esc(err.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  });
  $("#exploreResult").addEventListener("click", async (e) => {
    const card = e.target.closest(".policy-tile"); if (!card) return;
    if (await selectPolicy(card.dataset.id)) go("chat");
  });

  /* ── 동작 방식 (연결선 위를 흐르는 빛) ─── */
  const FLOW_NODES = {
    q:      { x: 0.065, y: 0.3,  kind: "io",   icon: "chat",     title: "질문 입력",  sub: "정책 + 질문" },
    p:      { x: 0.065, y: 0.72, kind: "db",   icon: "doc",      title: "정책 정보",  sub: "온통청년 색인" },
    kw:     { x: 0.19,  y: 0.5,  kind: "llm",  icon: "sparkle",  title: "검색어 추출", sub: "프롬프트 1" },
    wiki:   { x: 0.315, y: 0.28, kind: "src",  icon: "book",     title: "위키·나무위키", sub: "개념 · 제도명 문서" },
    gov:    { x: 0.315, y: 0.72, kind: "src",  icon: "building", title: "정부24",     sub: "공공서비스" },
    region: { x: 0.44,  y: 0.72, kind: "code", icon: "pin",      title: "지역 규칙",  sub: "타지역 제외" },
    select: { x: 0.565, y: 0.5,  kind: "llm",  icon: "filter",   title: "문서 선별",  sub: "프롬프트 2" },
    index:  { x: 0.69,  y: 0.5,  kind: "db",   icon: "layers",   title: "수집·색인",  sub: "청킹 → Chroma" },
    retr:   { x: 0.815, y: 0.5,  kind: "db",   icon: "search",   title: "근거 검색",  sub: "top-k" },
    gen:    { x: 0.94,  y: 0.5,  kind: "llm",  icon: "answer",   title: "답변 생성",  sub: "프롬프트 3" },
  };
  const FLOW_EDGES = [
    ["q", "kw", 0], ["p", "kw", 0, 0.12],
    ["kw", "wiki", 1], ["kw", "gov", 1, 0.12],
    ["gov", "region", 2],
    ["region", "select", 3], ["wiki", "select", 3, 0.05],
    ["select", "index", 4], ["index", "retr", 5], ["retr", "gen", 6],
  ];
  const FLOW_COLUMNS = [[0.065, "입력"], [0.19, "검색어"], [0.315, "후보 검색"], [0.44, "필터"], [0.565, "선별"], [0.69, "색인"], [0.815, "검색"], [0.94, "생성"]];
  const KIND_LABEL = { io: "입력", llm: "LLM 호출", code: "코드 규칙", src: "외부 출처", db: "벡터 DB" };
  // 단계 설명 — 한 줄 요약(what) + 핵심 1~2개(detail)
  const STEP_INFO = {
    q:      { what: "정책을 고르고 질문하면 서버로 전달되고, 진행 상황이 실시간으로 보입니다.",
              detail: ["근거 범위(간결·기본·꼼꼼·다양)로 검색할 근거 수·방식을 고름"], file: "api/routes.py · web/app.js" },
    p:      { what: "온통청년 정책을 정책당 1건씩 미리 색인해 두고, 답변에는 항상 [근거 1]로 넣습니다.",
              detail: ["바뀐 정책만 다시 임베딩"], file: "scripts/build_meta_index.py" },
    kw:     { what: "LLM이 질문을 보고 외부 문서에서 찾아볼 검색어를 최대 4개 만듭니다.",
              detail: ["정책명은 항상 첫 검색어", "같은 질문은 캐시 사용 — 다시 수집하지 않음"], file: "rag/query_extract.py" },
    wiki:   { what: "위키백과에서 제도 개념 문서를, 나무위키에서 제목이 같은 제도 문서를 찾습니다.",
              detail: ["나무위키는 참고용 — 공식 정보와 다르면 공식 정보 우선"], file: "collectors/wikipedia.py · namuwiki.py" },
    gov:    { what: "정부24에서 같은 서비스의 구비서류·지원대상 같은 상세 항목을 찾습니다.",
              detail: ["항목 단위로 저장해 '제출 서류' 질문에 정확히 답함"], file: "collectors/gov24.py" },
    region: { what: "정책 지역과 다른 지역 기관의 문서는 LLM에 보내기 전에 코드로 걸러냅니다.",
              detail: ["다른 지역 문서 혼입 75% → 0%"], file: "data_prep/source_rules.py" },
    select: { what: "LLM이 제목·요약만 보고 근거로 쓸 문서를 고릅니다.",
              detail: ["버린 후보는 답변의 '문서 수집 과정 보기'에서 확인"], file: "rag/candidate_select.py" },
    index:  { what: "고른 문서와 기관 참고 사이트를 250자 단위로 나눠 벡터 DB에 저장합니다.",
              detail: ["정부24는 항목 단위로 나눔"], file: "store/chunking.py · store/indexer.py" },
    retr:   { what: "정책 정보와, 질문에 가장 가까운 문서 조각 top-k를 근거로 모읍니다.",
              detail: ["기본 5개 · '다양'은 MMR", "찾은 조각의 앞뒤를 붙여 단서 조항까지 전달"], file: "rag/retrieve.py" },
    gen:    { what: "근거에 있는 내용만으로 답하고, 문장마다 [근거 n]을 붙입니다.",
              detail: ["근거에 없으면 '확인되지 않습니다'"], file: "rag/graph.py" },
  };
  let flow = null;
  function mountFlow() {
    if (flow) { requestAnimationFrame(() => flow.layout()); return; }
    flow = Flow.mount({
      root: $("#flow"), svg: $("#flowSvg"), defs: $("#flowDefs"),
      nodes: FLOW_NODES, edges: FLOW_EDGES, columns: FLOW_COLUMNS, icons: ICONS,
      onSelect: showStep,
    });
    $("#stepGrid").innerHTML = Object.keys(FLOW_NODES).map((k, i) => {
      const n = FLOW_NODES[k];
      return `<button type="button" class="step-card kind-${n.kind}" data-step="${k}" style="--i:${i}">
        <span class="step-no">${String(i + 1).padStart(2, "0")}</span>
        <strong>${esc(n.title)}</strong>
        <span class="step-kind">${KIND_LABEL[n.kind]}</span>
        <span class="step-what">${esc(STEP_INFO[k].what)}</span>
      </button>`;
    }).join("");
    showStep(null);
  }
  function showStep(key) {
    if (!key) {                                        // 선택 없음 → 전체 흐름 한 줄 요약
      $("#stepDetail").innerHTML = `<p class="sd-overview"><strong>질문 → 검색어 추출 → 문서 찾기·고르기 → 색인 → 근거 검색 → 답변</strong><br>
        <span class="muted">단계를 누르면 설명이 나오고, 한 번 더 누르면 닫혀요.</span></p>`;
      $$(".step-card").forEach((c) => c.classList.remove("on"));
      return;
    }
    const n = FLOW_NODES[key], s = STEP_INFO[key];
    $("#stepDetail").innerHTML = `<div class="sd-head kind-${n.kind}"><span class="sd-icon">${svgIcon(n.icon)}</span>
        <div><span class="step-kind">${KIND_LABEL[n.kind]}</span><h3>${esc(n.title)}</h3></div></div>
      <p>${esc(s.what)}</p>
      <ul>${s.detail.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>
      <code class="sd-file">${esc(s.file)}</code>`;
    $$(".step-card").forEach((c) => c.classList.toggle("on", c.dataset.step === key));
  }
  $("#stepGrid").addEventListener("click", (e) => {
    const c = e.target.closest("[data-step]");
    if (!c || !flow) return;
    const closing = c.classList.contains("on");        // 이미 고른 카드를 다시 누르면 선택 취소
    flow.select(c.dataset.step);
    if (!closing) $("#flow").closest(".flow-card").scrollIntoView({ behavior: Motion.reduced() ? "auto" : "smooth", block: "center" });
  });

  /* ── 모바일 사이드바 ──────────────────── */
  function closeSidebar() { $("#sidebar").classList.remove("open"); $("#scrim").hidden = true; }
  $("#sidebarToggle").addEventListener("click", () => {
    if (!SIDE_VIEWS.includes(state.view)) go("chat");
    $("#sidebar").classList.add("open"); $("#scrim").hidden = false;
  });
  $("#scrim").addEventListener("click", closeSidebar);

  /* ── 시작 ─────────────────────────────── */
  async function init() {
    route();
    await loadHealth();
    try {
      state.options = await api("/api/options");
      fillSelect("sido", state.options.sido);
      fillSelect("job_status", state.options.job_status);
      fillSelect("school", state.options.school);
      fillSelect("marital", state.options.marital);
    } catch { /* 옵션 없이도 동작 */ }
    await loadTopics();
    renderExploreTopics();
    if (parseHash().anchor) route();   // 카드가 그려진 뒤 '카테고리' 위치로 다시 이동
    const pid = new URLSearchParams(location.search).get("policy");   // ?policy=ID 로 바로 열기
    if (pid) await selectPolicy(pid, { quiet: true });
    renderChat();
    renderEligForm();
  }
  init();
})();
