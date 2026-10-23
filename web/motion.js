/* 모션 유틸 — JS 는 CSS 변수만 바꾸고, 움직임 계산은 CSS 가 한다.
   움직임 줄이기 설정 · 터치 기기에서는 3D 기울기를 끈다. */
(() => {
  "use strict";
  const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = () => matchMedia("(hover: hover) and (pointer: fine)").matches;

  /* 3D 기울기 카드: --rx, --ry(회전), --gx, --gy(광택 위치) */
  function tilt(el, max = 8) {
    if (!el || el.dataset.tiltBound) return;
    el.dataset.tiltBound = "1";
    let raf = 0;
    const move = (e) => {
      if (reduced() || !finePointer()) return;
      const r = el.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width;
      const y = (e.clientY - r.top) / r.height;
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        el.style.setProperty("--ry", `${((x - 0.5) * 2 * max).toFixed(2)}deg`);
        el.style.setProperty("--rx", `${((0.5 - y) * 2 * max).toFixed(2)}deg`);
        el.style.setProperty("--gx", `${(x * 100).toFixed(1)}%`);
        el.style.setProperty("--gy", `${(y * 100).toFixed(1)}%`);
        el.classList.add("is-tilting");
      });
    };
    const leave = () => {
      cancelAnimationFrame(raf);
      el.classList.remove("is-tilting");
      el.style.setProperty("--rx", "0deg");
      el.style.setProperty("--ry", "0deg");
    };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerleave", leave);
  }

  /* 화면에 들어올 때 나타나기: [data-reveal] → .in, 순서대로 조금씩 늦게 */
  let io = null;
  function reveal(root = document) {
    const els = [...root.querySelectorAll("[data-reveal]:not(.in)")];
    if (reduced() || !("IntersectionObserver" in window)) { els.forEach((e) => e.classList.add("in")); return; }
    io ||= new IntersectionObserver((entries) => {
      entries.forEach((en) => { if (en.isIntersecting) { en.target.classList.add("in"); io.unobserve(en.target); } });
    }, { threshold: 0.08 });
    els.forEach((e, i) => { e.style.setProperty("--d", `${Math.min(i, 8) * 60}ms`); io.observe(e); });
  }

  /* 탭 아래 미끄러지는 표시: --tab-x, --tab-w */
  function slideIndicator(nav) {
    const active = nav.querySelector(".tab.active");
    if (!active) return;
    nav.style.setProperty("--tab-x", `${active.offsetLeft}px`);
    nav.style.setProperty("--tab-w", `${active.offsetWidth}px`);
  }

  window.Motion = { tilt, reveal, slideIndicator, reduced };
})();
