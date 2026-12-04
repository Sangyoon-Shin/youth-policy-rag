/* 연결선 위를 흐르는 빛 (motion-ui M62 animated-beam-connections 이식)
   노드 가장자리끼리 3차 베지어 곡선으로 잇고, 선마다 userSpaceOnUse 그라디언트를 둔다.
   그라디언트 시작·끝을 곡선 위 꼬리·머리 점(getPointAtLength)으로 매 프레임 옮기면 빛이 흐른다.
   원본은 2단이지만 여기서는 단계 수(stage)만큼 한 주기를 나눠, 앞 단 빛이 도착하면 다음 단이 출발한다.

   Flow.mount({ root, svg, defs, nodes, edges, columns, onSelect }) → { select(key), destroy() }
     nodes: { key: { x, y, kind, icon, title, sub } }   x·y 는 0~1 비율
     edges: [[from, to, stage, lag]] */
(() => {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const KIND_COLOR = { io: "#4fa6e8", llm: "#7d8ff0", code: "#2fae7a", src: "#e39a4f", db: "#3d93d6" };
  const STAGE_SEC = 0.95;   // 단계 하나에 걸리는 시간

  function mk(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    parent.appendChild(e);
    return e;
  }

  function mount({ root, svg, defs, nodes, edges: edgeDefs, columns = [], icons = {}, onSelect }) {
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    root.querySelectorAll(".flow-node, .flow-col").forEach((e) => e.remove());
    svg.querySelectorAll("path, circle").forEach((e) => e.remove());
    defs.innerHTML = "";

    columns.forEach(([x, label]) => {
      const c = document.createElement("div");
      c.className = "flow-col"; c.style.left = `${x * 100}%`; c.textContent = label;
      root.appendChild(c);
    });

    for (const key in nodes) {
      const n = nodes[key];
      n.color = KIND_COLOR[n.kind] || KIND_COLOR.io;
      const d = document.createElement("button");
      d.type = "button";
      d.className = "flow-node";
      d.style.left = `${n.x * 100}%`; d.style.top = `${n.y * 100}%`;
      d.style.setProperty("--c", n.color);
      d.innerHTML = `<span class="fchip"><svg viewBox="0 0 24 24">${icons[n.icon] || ""}</svg></span><span class="ftext"><b>${n.title}</b><small>${n.sub}</small></span><i class="fdot"></i>`;
      root.appendChild(d);
      n.el = d; n.key = key;
    }

    const stages = Math.max(...edgeDefs.map((e) => e[2])) + 1;
    const edges = edgeDefs.map(([f, t, stage, lag = 0], i) => {
      const c = nodes[t].color;
      const id = `fg${i}`;
      const g = mk("linearGradient", { id, gradientUnits: "userSpaceOnUse" }, defs);
      [[0, c, 0], [0.7, c, 0.85], [0.94, c, 1], [1, "#fff", 1]].forEach(([o, col, op]) => mk("stop", { offset: o, "stop-color": col, "stop-opacity": op }, g));
      const base = mk("path", { class: "fbase" }, svg);
      const beam = mk("path", { class: "fbeam", stroke: `url(#${id})` }, svg);
      const head = mk("circle", { class: "fhead", r: 3.4, fill: "#fff", stroke: c, "stroke-width": 2, style: `filter:drop-shadow(0 0 5px ${c})` }, svg);
      return { f: nodes[f], t: nodes[t], g, base, beam, head, stage, lag, len: 1, arrived: false };
    });

    /* 포커스: 노드에 올리거나 고르면 이어진 선만 진하게 */
    let speed = 1, selected = null;
    function focus(n) {
      root.classList.toggle("focus", !!n);
      speed = n ? 1.6 : 1;
      edges.forEach((e) => {
        const on = !!n && (e.f === n || e.t === n);
        [e.base, e.beam, e.head].forEach((el) => el.classList.toggle("hot", on));
      });
      Object.values(nodes).forEach((m) => m.el.classList.toggle("dim", !!n && m !== n && !edges.some((e) => (e.f === n && e.t === m) || (e.t === n && e.f === m))));
    }
    function select(key) {
      const next = nodes[key] || null;
      selected = next === selected ? null : next;      // 같은 단계를 한 번 더 누르면 선택 취소
      Object.values(nodes).forEach((m) => m.el.classList.toggle("selected", m === selected));
      focus(selected);
      if (onSelect) onSelect(selected ? key : null);
    }
    for (const key in nodes) {
      const n = nodes[key];
      n.el.addEventListener("mouseenter", () => focus(n));
      n.el.addEventListener("mouseleave", () => focus(selected));
      n.el.addEventListener("focus", () => focus(n));
      n.el.addEventListener("blur", () => focus(selected));
      n.el.addEventListener("click", () => select(key));
    }

    function layout() {
      const r = root.getBoundingClientRect();
      const box = (n) => { const b = n.el.getBoundingClientRect(); return { l: b.left - r.left, r: b.right - r.left, y: b.top - r.top + b.height / 2 }; };
      edges.forEach((e) => {
        const A = box(e.f), B = box(e.t), sx = A.r + 4, ex = B.l - 4, dx = (ex - sx) * 0.55;   // 수평 접선으로 나가고 들어오는 곡선
        const d = `M${sx},${A.y} C${sx + dx},${A.y} ${ex - dx},${B.y} ${ex},${B.y}`;
        e.base.setAttribute("d", d); e.beam.setAttribute("d", d);
        e.len = e.base.getTotalLength();
      });
    }
    layout();
    const ro = new ResizeObserver(layout);
    ro.observe(root);

    function ping(n) {
      n.el.classList.remove("ping"); void n.el.offsetWidth; n.el.classList.add("ping");
      setTimeout(() => n.el.classList.remove("ping"), 700);
    }

    /* 한 주기 = 단계 수 × STAGE_SEC. 단계 s 의 빛은 주기의 [s/stages, (s+1)/stages) 구간에서 달린다 */
    const span = 1 / stages;
    let ph = 0, prev = performance.now(), raf = 0, running = false;
    const first = Object.values(nodes).filter((n) => !edges.some((e) => e.t === n));
    function draw(now) {
      const dt = Math.min(0.05, (now - prev) / 1000); prev = now;
      const last = ph; ph = (ph + (dt / (stages * STAGE_SEC)) * speed) % 1;
      if (ph < last) { edges.forEach((e) => (e.arrived = false)); first.forEach(ping); }
      edges.forEach((e) => {
        const tail = Math.min(e.len * 0.45, 70);
        const local = (ph - e.stage * span - e.lag * span) / (span * 0.84);
        const k = Math.max(0, Math.min(1, local));
        const s = k * (e.len + tail), hd = Math.min(e.len, s), tl = Math.max(0, Math.min(e.len, s - tail));
        if (local >= 1 && !e.arrived) { e.arrived = true; ping(e.t); }
        const a = e.base.getPointAtLength(tl), b = e.base.getPointAtLength(hd);
        e.g.setAttribute("x1", a.x); e.g.setAttribute("y1", a.y); e.g.setAttribute("x2", b.x + 0.01); e.g.setAttribute("y2", b.y + 0.01);
        const vis = local > 0 && hd - tl > 0.5;
        e.beam.style.visibility = vis ? "visible" : "hidden";
        e.head.setAttribute("cx", b.x); e.head.setAttribute("cy", b.y);
        e.head.style.visibility = vis && s <= e.len ? "visible" : "hidden";
      });
      if (running) raf = requestAnimationFrame(draw);
    }
    function start() { if (running || reduced) return; running = true; prev = performance.now(); raf = requestAnimationFrame(draw); }
    function stop() { running = false; cancelAnimationFrame(raf); }

    // 화면에 보일 때만 움직인다
    const io = new IntersectionObserver(([en]) => (en.isIntersecting ? start() : stop()), { threshold: 0.05 });
    io.observe(root);
    if (reduced) edges.forEach((e) => { e.beam.style.visibility = "hidden"; e.head.style.visibility = "hidden"; });

    return { select, layout, destroy() { stop(); io.disconnect(); ro.disconnect(); } };
  }

  window.Flow = { mount };
})();
