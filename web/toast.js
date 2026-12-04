/* 토스트 알림 + 원형 진행률
   Toast.show({ title, message, type, duration })           → 몇 초 뒤 사라지는 알림
   Ring.create(size) → { el, set(pct) }  카드 안에 넣는 원형 진행률 */
(() => {
  "use strict";
  const box = () => document.getElementById("toasts");
  const ICONS = {
    info: '<path d="M12 8v.5M12 11v5" stroke-linecap="round"/><circle cx="12" cy="12" r="9"/>',
    success: '<circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.6 2.5L16 9.5" stroke-linecap="round" stroke-linejoin="round"/>',
    error: '<circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6" stroke-linecap="round"/>',
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /* ── 원형 진행률 ── */
  const R = 16, C = 2 * Math.PI * R;
  function createRing(size = 40) {
    const el = document.createElement("span");
    el.className = "ring";
    el.style.setProperty("--ring-size", `${size}px`);
    el.innerHTML = `<svg viewBox="0 0 40 40" aria-hidden="true">
        <circle class="ring-track" cx="20" cy="20" r="${R}"/>
        <circle class="ring-bar" cx="20" cy="20" r="${R}" stroke-dasharray="${C.toFixed(2)}" stroke-dashoffset="${C.toFixed(2)}"/>
      </svg><span class="ring-num">0</span>`;
    el.setAttribute("role", "progressbar");
    el.setAttribute("aria-valuemin", "0");
    el.setAttribute("aria-valuemax", "100");
    const bar = el.querySelector(".ring-bar"), num = el.querySelector(".ring-num");
    return {
      el,
      set(p) {
        const v = Math.max(0, Math.min(100, p));
        bar.setAttribute("stroke-dashoffset", (C * (1 - v / 100)).toFixed(2));
        num.textContent = Math.round(v);
        el.setAttribute("aria-valuenow", String(Math.round(v)));
      },
    };
  }

  /* 목표값을 향해 따라가고, 기다리는 동안 목표+여유 안에서 조금씩 더 차는 진행률 */
  function follower(onFrame) {
    let shown = 0, target = 0, cap = 0, raf = 0, last = performance.now(), stopped = false;
    const tick = (now) => {
      const dt = Math.min(0.1, (now - last) / 1000); last = now;
      if (shown < target) shown += Math.max(0.4, (target - shown) * 6 * dt);
      else if (shown < cap) shown += 1.6 * dt;   // 기다리는 동안 천천히
      shown = Math.min(shown, Math.max(target, cap));
      onFrame(shown);
      if (!stopped) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return {
      to(p) { target = Math.max(target, p); cap = Math.min(97, target + 9); },
      finish() { target = cap = 100; },
      stop() { stopped = true; cancelAnimationFrame(raf); onFrame(Math.max(shown, target)); },
    };
  }

  /* ── 토스트 ── */
  function make(type, title, message, extra = "") {
    const el = document.createElement("div");
    el.className = `toast toast-${type}`;
    el.setAttribute("role", type === "error" ? "alert" : "status");
    el.innerHTML = `<span class="toast-lead"><svg class="toast-icon" viewBox="0 0 24 24">${ICONS[type] || ICONS.info}</svg></span>
      <span class="toast-body"><strong class="toast-title">${esc(title)}</strong><span class="toast-msg">${esc(message || "")}</span>${extra}</span>
      <button type="button" class="toast-x" aria-label="알림 닫기">×</button>`;
    el.querySelector(".toast-x").addEventListener("click", () => close(el));
    box().appendChild(el);
    requestAnimationFrame(() => el.classList.add("in"));
    const all = box().querySelectorAll(".toast:not(.out)");
    if (all.length > 4) close(all[0]);
    return el;
  }
  function close(el) {
    if (!el || el.classList.contains("out")) return;
    el.classList.add("out");
    el.addEventListener("transitionend", () => el.remove(), { once: true });
    setTimeout(() => el.remove(), 500);
  }
  function autoClose(el, ms) {
    const bar = el.querySelector(".toast-timer");
    if (bar) bar.style.animationDuration = `${ms}ms`;
    let t = setTimeout(() => close(el), ms);
    el.addEventListener("mouseenter", () => { clearTimeout(t); el.classList.add("hold"); });
    el.addEventListener("mouseleave", () => { el.classList.remove("hold"); t = setTimeout(() => close(el), 1500); });
  }

  function show({ title, message = "", type = "info", duration = 3200 } = {}) {
    const el = make(type, title, message, `<i class="toast-timer"></i>`);
    autoClose(el, duration);
    return el;
  }

  window.Toast = { show };
  window.Ring = { create: createRing, follower };
})();
