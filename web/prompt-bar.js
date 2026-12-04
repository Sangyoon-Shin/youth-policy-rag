/* PromptBar — React Bits 'Prompt Bar' 를 React 없이 옮긴 입력창.
   - 보내기 화살표 ↔ 정지 사각형 모핑 (답변 중에는 정지 버튼)
   - '/' 빠른 질문 메뉴, '+' 바로가기 메뉴 (↑↓ 이동, Enter·Tab 선택, Esc 닫기)
   - 단계 슬라이더(근거 범위). 마지막 단계에서 반짝이 효과
*/
(() => {
  "use strict";

  const ARROW_UP = [12, 4.5, 18.5, 11, 14.25, 11, 14.25, 19.5, 9.75, 19.5, 9.75, 11, 5.5, 11];
  const SQUARE = [12, 6, 18, 6, 18, 12, 18, 18, 6, 18, 6, 12, 6, 6];
  const LINE = 22;
  const EDGE = 11;

  const mix = (a, b, t) => a + (b - a) * t;
  const pathAt = (t) => {
    let d = "";
    for (let i = 0; i < ARROW_UP.length; i += 2) {
      d += `${i ? "L" : "M"}${mix(ARROW_UP[i], SQUARE[i], t).toFixed(2)} ${mix(ARROW_UP[i + 1], SQUARE[i + 1], t).toFixed(2)}`;
    }
    return `${d}Z`;
  };
  const easeInOut = (x) => (x < 0.5 ? 8 * x ** 4 : 1 - (-2 * x + 2) ** 4 / 2);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  function parseToken(draft) {
    const m = /(^|\s)(\/)([\w가-힣ㄱ-ㅎㅏ-ㅣ-]*)$/.exec(draft);
    return m ? { query: m[3].toLowerCase(), start: m.index + m[1].length } : null;
  }

  class PromptBar {
    constructor(o) {
      Object.assign(this, o);
      this.busy = false;
      this.open = null;          // 'plus' | 'slash' | 'effort' | null
      this.cursor = 0;
      this.dismissed = false;
      this.t = 0;                // 0 = 화살표, 1 = 정지
      this.typing = { energy: 0, strokes: 0 };
      const saved = this.loadEffort();
      const di = this.efforts.findIndex((e) => e.key === (saved || this.defaultEffort));
      this.effortIndex = di >= 0 ? di : Math.floor((this.efforts.length - 1) / 2);
      this.glyphPath.setAttribute("d", pathAt(0));
      this.bind();
      this.applyEffort(false);
      this.autosize();
      this.updateSend();
    }

    /* ── 상태 ─────────────────────────── */
    get effort() { return this.efforts[this.effortIndex]; }
    get maxed() { return this.efforts.length > 1 && this.effortIndex === this.efforts.length - 1; }
    loadEffort() { try { return localStorage.getItem("ypr.effort.v1"); } catch { return null; } }
    saveEffort() { try { localStorage.setItem("ypr.effort.v1", this.effort.key); } catch { /* noop */ } }

    setBusy(b) {
      this.busy = b;
      this.root.toggleAttribute("data-busy", b);
      this.sendBtn.setAttribute("aria-label", b ? "답변 멈추기" : "보내기");
      this.morph(b ? 1 : 0);
      this.updateSend();
    }
    canSend() { return this.input.value.trim().length > 0; }
    updateSend() {
      const armed = this.busy || this.canSend();
      this.sendBtn.disabled = !armed;
      this.sendBtn.toggleAttribute("data-armed", armed);
    }
    setText(text) { this.input.value = text; this.autosize(); this.updateSend(); this.focus(); }
    focus() { this.input.focus({ preventScroll: true }); }

    /* ── 보내기 글리프 모핑 ───────────── */
    morph(target) {
      cancelAnimationFrame(this.morphRaf);
      const from = this.t;
      if (from === target) return;
      const dir = target > from ? 1 : -1;
      if (reduced()) { this.t = target; this.glyphPath.setAttribute("d", pathAt(target)); return; }
      const start = performance.now();
      const dur = this.morphDuration || 240;
      const step = (now) => {
        const k = Math.min(1, (now - start) / dur);
        this.t = mix(from, target, easeInOut(k));
        this.glyphPath.setAttribute("d", pathAt(this.t));
        const goo = Math.sin(this.t * Math.PI);
        const sx = 1 - 0.12 * goo;
        this.glyph.style.setProperty("--g-rot", `${dir * 8 * goo}deg`);
        this.glyph.style.setProperty("--g-sx", sx);
        this.glyph.style.setProperty("--g-sy", 1 / sx);
        if (k < 1) this.morphRaf = requestAnimationFrame(step);
      };
      this.morphRaf = requestAnimationFrame(step);
    }

    /* ── 입력 ─────────────────────────── */
    autosize() {
      const el = this.input;
      el.style.height = "0px";
      const max = LINE * (this.maxRows || 5);
      el.style.height = `${Math.min(el.scrollHeight, max)}px`;
      el.style.overflowY = el.scrollHeight > max ? "auto" : "hidden";
    }

    send() {
      if (!this.canSend() || this.busy) return;
      const text = this.input.value.trim();
      this.input.value = "";
      this.autosize();
      this.closeMenus();
      this.updateSend();
      this.onSend?.(text, { effort: this.effort });
    }

    /* ── 메뉴 ─────────────────────────── */
    list() {
      if (this.open === "plus") return this.shortcuts;
      if (this.open === "slash") {
        const q = this.token?.query || "";
        return this.commands.filter((c) => c.name.replace(/^\//, "").toLowerCase().startsWith(q) || c.text.includes(q));
      }
      return [];
    }

    refreshMenu() {
      this.token = this.dismissed ? null : parseToken(this.input.value);
      if (this.open !== "plus" && this.open !== "effort") this.open = this.token ? "slash" : null;
      this.renderMenu();
    }

    closeMenus() {
      this.open = null;
      this.renderMenu();
    }

    renderMenu() {
      const m = this.menu;
      this.plusBtn.toggleAttribute("data-on", this.open === "plus");
      this.plusBtn.setAttribute("aria-expanded", String(this.open === "plus"));
      this.effortBtn.toggleAttribute("data-on", this.open === "effort");
      this.effortBtn.setAttribute("aria-expanded", String(this.open === "effort"));
      if (!this.open) { m.hidden = true; m.innerHTML = ""; delete m.dataset.kind; return; }
      const fresh = m.dataset.kind !== this.open;
      m.hidden = false;
      m.dataset.kind = this.open;
      if (this.open === "effort") { this.renderEffort(); return; }

      const rows = this.list();
      this.cursor = Math.min(this.cursor, Math.max(0, rows.length - 1));
      m.setAttribute("role", "listbox");
      m.setAttribute("aria-label", this.open === "plus" ? "바로가기" : "빠른 질문");
      m.innerHTML = `<div class="pb-menu-title">${this.open === "plus" ? "바로가기" : "빠른 질문"}</div><span class="pb-glow" aria-hidden="true"></span>` +
        (rows.length ? rows.map((r, i) => `<button type="button" role="option" class="pb-row" data-i="${i}" aria-selected="${i === this.cursor}">
          ${r.icon ? `<span class="pb-row-icon">${r.icon}</span>` : ""}
          <span class="pb-row-name">${esc(r.name)}</span><span class="pb-row-desc">${esc(r.description || r.text || "")}</span></button>`).join("")
          : `<div class="pb-empty">“${esc(this.token?.query || "")}”에 맞는 빠른 질문이 없어요</div>`);
      this.moveGlow(fresh);
    }

    moveGlow(fresh) {
      const glow = this.menu.querySelector(".pb-glow");
      const row = this.menu.querySelector(`.pb-row[data-i="${this.cursor}"]`);
      if (!glow) return;
      this.menu.querySelectorAll(".pb-row").forEach((r) => r.setAttribute("aria-selected", String(Number(r.dataset.i) === this.cursor)));
      if (!row) { glow.style.opacity = "0"; return; }
      if (fresh) glow.style.transition = "none";
      glow.style.top = `${row.offsetTop}px`;
      glow.style.height = `${row.offsetHeight}px`;
      glow.style.opacity = "1";
      if (fresh) { void glow.offsetHeight; glow.style.transition = ""; }
    }

    pick(row) {
      if (!row) return;
      if (this.open === "plus" && row.action) {
        this.closeMenus();
        this.onShortcut?.(row);
        return;
      }
      const text = row.text || row.name;
      const head = this.token ? this.input.value.slice(0, this.token.start) : this.input.value;
      this.input.value = `${head}${text}`;
      this.dismissed = false;
      this.closeMenus();
      this.autosize();
      this.updateSend();
      this.focus();
    }

    /* ── 근거 범위 슬라이더 ───────────── */
    stepAt(i) { return `calc(${EDGE}px + (100% - ${EDGE * 2}px) * ${i / Math.max(1, this.efforts.length - 1)})`; }
    fillAt(i) { return i === this.efforts.length - 1 ? "100%" : `calc(${this.stepAt(i)} + 7px)`; }

    renderEffort() {
      const e = this.effort;
      this.menu.setAttribute("role", "dialog");
      this.menu.setAttribute("aria-label", "근거 범위");
      this.menu.innerHTML = `
        <div class="pb-effort-head"><span class="pb-effort-title">근거 범위</span><span class="pb-effort-level">${esc(e.label)}</span></div>
        <p class="pb-effort-desc">${esc(e.description)}</p>
        <div class="pb-effort-ends"><span>빠르게</span><span>다양하게</span></div>
        <div class="pb-effort-track" role="slider" tabindex="0" aria-label="근거 범위"
             aria-valuemin="0" aria-valuemax="${this.efforts.length - 1}" aria-valuenow="${this.effortIndex}" aria-valuetext="${esc(e.label)}"
             style="--pb-effort-x:${this.stepAt(this.effortIndex)};--pb-effort-fill:${this.fillAt(this.effortIndex)}">
          <span class="pb-effort-fill"></span>
          ${this.efforts.map((_, i) => `<i class="pb-effort-dot" style="left:${this.stepAt(i)}"></i>`).join("")}
          <span class="pb-effort-thumb"></span>
        </div>`;
      const track = this.menu.querySelector(".pb-effort-track");
      const fromPointer = (ev) => {
        const r = track.getBoundingClientRect();
        const k = (ev.clientX - r.left - EDGE) / Math.max(1, r.width - 2 * EDGE);
        this.setEffort(Math.round(k * (this.efforts.length - 1)));
      };
      track.addEventListener("pointerdown", (ev) => {
        if (ev.button !== 0) return;
        try { track.setPointerCapture(ev.pointerId); } catch { /* noop */ }
        fromPointer(ev);
      });
      track.addEventListener("pointermove", (ev) => { if (ev.buttons & 1) fromPointer(ev); });
      track.addEventListener("keydown", (ev) => {
        const step = ["ArrowRight", "ArrowUp"].includes(ev.key) ? 1 : ["ArrowLeft", "ArrowDown"].includes(ev.key) ? -1 : 0;
        if (step) { ev.preventDefault(); this.setEffort(this.effortIndex + step); }
        else if (ev.key === "Escape") { this.closeMenus(); this.focus(); }
      });
      return track;
    }

    setEffort(i) {
      const next = Math.max(0, Math.min(this.efforts.length - 1, i));
      if (next === this.effortIndex) return;
      this.effortIndex = next;
      this.applyEffort(true);
    }

    applyEffort(changed) {
      const e = this.effort;
      this.effortLabel.textContent = e.label;
      this.root.toggleAttribute("data-max", this.maxed);
      this.field.toggleAttribute("data-max", this.maxed);
      this.effortBtn.toggleAttribute("data-max", this.maxed);
      this.root.dataset.level = e.key;          // 단계마다 질문창 색감이 바뀐다 (style.css 의 [data-level])
      if (this.open === "effort") {
        const focused = document.activeElement?.classList.contains("pb-effort-track");
        const track = this.renderEffort();
        if (focused) track.focus({ preventScroll: true });
      }
      this.sparks(true);                        // 방울은 모든 단계에서, 색은 단계별 --pb-spark
      if (changed) { this.saveEffort(); this.onEffortChange?.(e); }
    }

    /* ── 반짝이 (모든 단계, 색은 단계별) ─── */
    sparks(on) {
      cancelAnimationFrame(this.sparkRaf);
      this.sparkRo?.disconnect();
      const canvas = this.sparkCanvas;
      const ctx = canvas.getContext("2d");
      ctx?.clearRect(0, 0, canvas.width, canvas.height);
      if (!on || reduced() || !ctx) return;
      const color = getComputedStyle(this.root).getPropertyValue("--pb-spark").trim() || "#9fd3ff";
      let w = 0, h = 0, due = 0, speed = 1, pulse = 0, last = performance.now();
      const parts = [];
      const resize = () => {
        const r = canvas.getBoundingClientRect();
        const dpr = Math.min(2, devicePixelRatio || 1);
        w = r.width; h = r.height;
        canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      };
      const spawn = (burst) => parts.push({
        x: Math.random() * w, y: burst ? h * (0.2 + Math.random() * 0.8) : h + 3, r: 0.9 + Math.random() * 1.2,
        vy: -(7 + Math.random() * 9), sway: (Math.random() - 0.5) * 10, phase: Math.random() * Math.PI * 2,
        life: burst ? Math.random() * 1.2 : 0, span: 2.4 + Math.random() * 2.4,
      });
      const tick = (now) => {
        const dt = Math.min(0.05, (now - last) / 1000); last = now;
        const typed = this.typing;
        typed.energy *= Math.exp(-dt / 0.8);
        pulse *= Math.exp(-dt / 0.16);
        if (typed.strokes > 0) { typed.strokes = 0; pulse = 1; }
        const energy = typed.energy;
        speed += (1 + energy * 6 - speed) * (1 - Math.exp(-dt / 0.15));
        due += dt;
        while (due > 0.14) { due -= 0.14; if (parts.length < 30) spawn(false); }
        ctx.clearRect(0, 0, w, h);
        ctx.fillStyle = color; ctx.shadowColor = color; ctx.shadowBlur = 6 + energy * 10 + pulse * 6;
        for (let i = parts.length - 1; i >= 0; i -= 1) {
          const p = parts[i];
          p.life += dt;
          if (p.life > p.span) { parts.splice(i, 1); continue; }
          const k = p.life / p.span;
          const tw = 0.7 + 0.3 * Math.sin((now / 160) * (1 + energy) + p.phase);
          p.y += p.vy * dt * speed;
          if (p.y < -4) { p.y = h + 3; p.x = Math.random() * w; }
          const edge = Math.min(1, Math.max(0, p.y / 14), Math.max(0, (h - p.y) / 14));
          ctx.globalAlpha = Math.min(1, Math.sin(k * Math.PI) * (0.9 + energy * 0.25) * tw) * edge;
          ctx.beginPath();
          ctx.arc(p.x + Math.sin((now / 900) * (1 + energy * 0.8) + p.phase) * p.sway, p.y, p.r * tw * (1 + energy * 0.35), 0, Math.PI * 2);
          ctx.fill();
        }
        this.sparkRaf = requestAnimationFrame(tick);
      };
      resize();
      for (let i = 0; i < 26; i += 1) spawn(true);
      this.sparkRo = new ResizeObserver(resize);
      this.sparkRo.observe(canvas);
      this.sparkRaf = requestAnimationFrame(tick);
    }

    /* ── 이벤트 ───────────────────────── */
    bind() {
      const noBlur = (b) => b.addEventListener("mousedown", (e) => e.preventDefault());
      [this.plusBtn, this.effortBtn, this.sendBtn].forEach(noBlur);

      this.input.addEventListener("input", () => {
        this.typing.energy = Math.min(1.6, this.typing.energy + 0.22);
        this.typing.strokes = Math.min(4, this.typing.strokes + 1);
        this.dismissed = false;
        if (this.open === "plus" || this.open === "effort") this.open = null;
        this.cursor = 0;
        this.autosize();
        this.updateSend();
        this.refreshMenu();
      });
      this.input.addEventListener("keydown", (e) => {
        const rows = this.list();
        if ((this.open === "plus" || this.open === "slash") && rows.length) {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            this.cursor = (this.cursor + (e.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length;
            this.moveGlow(false);
            return;
          }
          if ((e.key === "Enter" && !e.shiftKey && !e.isComposing) || e.key === "Tab") {
            e.preventDefault();
            this.pick(rows[this.cursor]);
            return;
          }
        }
        if (e.key === "Escape" && this.open) { e.preventDefault(); this.dismissed = true; this.closeMenus(); return; }
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); this.send(); }
      });

      this.menu.addEventListener("mousedown", (e) => { if (e.target.closest(".pb-row")) e.preventDefault(); });
      this.menu.addEventListener("pointerover", (e) => {
        const r = e.target.closest(".pb-row");
        if (r && Number(r.dataset.i) !== this.cursor) { this.cursor = Number(r.dataset.i); this.moveGlow(false); }
      });
      this.menu.addEventListener("click", (e) => {
        const r = e.target.closest(".pb-row");
        if (r) this.pick(this.list()[Number(r.dataset.i)]);
      });

      this.plusBtn.addEventListener("click", () => {
        this.open = this.open === "plus" ? null : "plus";
        this.cursor = 0;
        this.renderMenu();
        this.focus();
      });
      this.effortBtn.addEventListener("click", () => {
        this.open = this.open === "effort" ? null : "effort";
        this.renderMenu();
        if (this.open === "effort") this.menu.querySelector(".pb-effort-track")?.focus({ preventScroll: true });
      });

      let pressed = false;
      this.sendBtn.addEventListener("pointerdown", (e) => { if (e.button === 0 && !this.sendBtn.disabled) { pressed = true; this.sendBtn.toggleAttribute("data-pressed", true); } });
      ["pointerup", "pointercancel", "pointerleave"].forEach((ev) => this.sendBtn.addEventListener(ev, () => { if (pressed) { pressed = false; this.sendBtn.removeAttribute("data-pressed"); } }));
      this.sendBtn.addEventListener("click", () => { if (this.busy) this.onStop?.(); else this.send(); });

      this.field.addEventListener("click", (e) => { if (e.target === this.field) this.focus(); });
      document.addEventListener("pointerdown", (e) => { if (this.open && !this.root.contains(e.target)) this.closeMenus(); });
    }
  }

  window.PromptBar = PromptBar;
})();
