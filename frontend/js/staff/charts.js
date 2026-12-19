/* Tiny SVG charts for the owner's reports: a donut and a column chart.
 *
 * No chart library — the rest of the site has no build step and no framework,
 * and these two shapes are a few dozen lines each.
 *
 * Rules kept (dataviz method): slice/series colours come in a fixed order and
 * follow the item, never its rank on screen; "Other" is always the neutral
 * grey; a 2px white gap separates slices and columns; columns have 4px rounded
 * tops on a shared baseline; labels and values are in text ink, never in the
 * series colour; every mark has a hover/tap tooltip bigger than the mark.
 */
const Charts = (() => {
  // Categorical slots 1–6, validated order (blue, orange, aqua, yellow,
  // magenta, green); grey for "Other".
  const SLOTS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"];
  const OTHER = "#b8c1d3";
  const BAR = "#264F9E";       // single series: the brand blue
  const BAR_HI = "#E53935";    // the best day, called out in the red accent

  const tip = () => document.getElementById("chartTip");

  function showTip(evt, html) {
    const t = tip();
    if (!t) return;
    t.innerHTML = html;
    t.classList.remove("hidden");
    const pt = evt.touches ? evt.touches[0] : evt;
    const w = t.offsetWidth, h = t.offsetHeight;
    let x = pt.clientX + 14, y = pt.clientY - h - 12;
    if (x + w > window.innerWidth - 8) x = pt.clientX - w - 14;
    if (y < 8) y = pt.clientY + 18;
    t.style.left = `${x}px`;
    t.style.top = `${y}px`;
  }
  const hideTip = () => { const t = tip(); if (t) t.classList.add("hidden"); };
  document.addEventListener("scroll", hideTip, { passive: true });

  function bindTips(root) {
    root.querySelectorAll("[data-tip]").forEach((m) => {
      const on = (e) => showTip(e, m.getAttribute("data-tip"));
      m.addEventListener("mousemove", on);
      m.addEventListener("mouseleave", hideTip);
      m.addEventListener("touchstart", on, { passive: true });
    });
  }

  const colorFor = (slice, i) => (slice.other ? OTHER : SLOTS[i % SLOTS.length]);

  /* Donut. `slices` = [{label, value, other?}], already in display order. */
  function donut(el, slices, { unit = "", center = "" } = {}) {
    const total = slices.reduce((s, x) => s + x.value, 0);
    if (!total) { el.innerHTML = `<div class="chart-empty">Nothing sold in these dates</div>`; return; }
    const R = 80, r = 50, C = 100;
    let a0 = -Math.PI / 2;
    const paths = slices.map((s, i) => {
      const frac = s.value / total;
      const a1 = a0 + frac * Math.PI * 2;
      const big = a1 - a0 > Math.PI ? 1 : 0;
      const p = (rad, ang) => `${C + rad * Math.cos(ang)},${C + rad * Math.sin(ang)}`;
      const d = frac >= 0.9999
        ? `M${C},${C - R} A${R},${R} 0 1 1 ${C - 0.01},${C - R} L${C - 0.01},${C - r} A${r},${r} 0 1 0 ${C},${C - r} Z`
        : `M${p(R, a0)} A${R},${R} 0 ${big} 1 ${p(R, a1)} L${p(r, a1)} A${r},${r} 0 ${big} 0 ${p(r, a0)} Z`;
      a0 = a1;
      const pct = Math.round(frac * 1000) / 10;
      return `<path d="${d}" fill="${colorFor(s, i)}" stroke="#fff" stroke-width="2"
        data-tip="<b>${UI.esc(s.label)}</b><br>${s.value}${unit} · ${pct}%"></path>`;
    }).join("");
    el.innerHTML = `<svg viewBox="0 0 200 200" class="donut" role="img" aria-label="${UI.esc(center)}">
      ${paths}
      <text x="100" y="96" text-anchor="middle" class="donut-num">${total}</text>
      <text x="100" y="116" text-anchor="middle" class="donut-cap">${UI.esc(center)}</text>
    </svg>`;
    bindTips(el);
  }

  /* Legend rows for a donut: swatch, name, count, share. Doubles as the
     table view of the chart. */
  function legend(slices, unit = "") {
    const total = slices.reduce((s, x) => s + x.value, 0) || 1;
    return `<ol class="chart-legend">${slices.map((s, i) => `
      <li><span class="sw" style="background:${colorFor(s, i)}"></span>
        <span class="nm">${UI.esc(s.label)}</span>
        <span class="vl">${s.value}${unit}</span>
        <span class="pc">${Math.round((s.value / total) * 100)}%</span></li>`).join("")}</ol>`;
  }

  const nice = (v) => {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    const n = v / p;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
  };

  /* Columns. `points` = [{label, value, tip, hi?}]. One series, one axis. */
  function bars(el, points, { money = (v) => v } = {}) {
    if (!points.length || !points.some((p) => p.value)) {
      el.innerHTML = `<div class="chart-empty">No sales in these dates</div>`;
      return;
    }
    // Drawn at the box's real width so the axis text stays its own size
    // instead of scaling with the page.
    const W = Math.max(300, Math.round(el.clientWidth || 640)), H = W < 500 ? 220 : 260;
    const L = 52, B = 26, T = 10, Rp = 6;
    const max = nice(Math.max(...points.map((p) => p.value)));
    const plotW = W - L - Rp, plotH = H - T - B;
    const slot = plotW / points.length;
    const bw = Math.max(2, Math.min(38, slot - 2));
    const y = (v) => T + plotH - (v / max) * plotH;
    const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => {
      const v = max * f, yy = y(v);
      return `<line x1="${L}" x2="${W - Rp}" y1="${yy}" y2="${yy}" class="grid"/>
        <text x="${L - 6}" y="${yy + 4}" text-anchor="end" class="ax">${money(v)}</text>`;
    }).join("");
    // One date label per ~56px, so they never run into each other.
    const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(plotW / 56))));
    const cols = points.map((p, i) => {
      const x = L + i * slot + (slot - bw) / 2;
      const top = y(p.value), h = Math.max(0, T + plotH - top);
      const rr = Math.min(4, bw / 2, h);
      const d = h <= 0 ? "" : `M${x},${T + plotH} V${top + rr} Q${x},${top} ${x + rr},${top} H${x + bw - rr} Q${x + bw},${top} ${x + bw},${top + rr} V${T + plotH} Z`;
      const lab = i % every === 0
        ? `<text x="${x + bw / 2}" y="${H - 8}" text-anchor="middle" class="ax">${UI.esc(p.label)}</text>` : "";
      return `<g><rect x="${L + i * slot}" y="${T}" width="${slot}" height="${plotH}" fill="transparent" data-tip="${p.tip}"></rect>
        ${d ? `<path d="${d}" fill="${p.hi ? BAR_HI : BAR}" pointer-events="none"></path>` : ""}${lab}</g>`;
    }).join("");
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="bars" role="img" aria-label="Sales chart">
      ${grid}<line x1="${L}" x2="${W - Rp}" y1="${T + plotH}" y2="${T + plotH}" class="base"/>${cols}</svg>`;
    bindTips(el);
  }

  return { donut, legend, bars, hideTip };
})();
