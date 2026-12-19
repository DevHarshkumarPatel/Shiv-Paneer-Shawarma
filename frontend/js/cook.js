/* Make Your Own Shawarma (cook.html).
 *
 * The customer picks a roti, a paneer, veggies, sauces and cheese; every pick
 * lands on the roti as a drawn animation — pieces drop onto it, sauces are
 * poured from a bottle in a zigzag drizzle — and "Roll it" wraps it up and
 * puts it in the cart.
 *
 * What is drawn is SVG made here, not video: no files to download, sharp on
 * any screen, and every ingredient can come and go on its own.
 *
 * Prices on this page are a preview. The cart line carries only the item, the
 * roti and the ingredient ids; the server prices it again from those
 * (backend/app/services/builder.py) and writes the recipe onto the order.
 */
(() => {
  const { money, esc, el, els, toast } = UI;
  const NS = "http://www.w3.org/2000/svg";
  const CX = 200, CY = 236;                       // roti centre
  const IN_RX = 116, IN_RY = 72;                  // where toppings may land
  const reduced = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  const state = {
    data: null,
    item: null,
    roti: "",                 // variant base
    picks: {},                // group id -> [option ids]
    ordering: true,
    busy: false,
  };

  document.addEventListener("DOMContentLoaded", init);

  async function init() {
    paintCartCount();
    Store.subscribe(paintCartCount);
    await SiteBranch.ready();
    try {
      state.data = await API.get("/api/builder");
    } catch (e) {
      return fail(e.message);
    }
    if (!state.data.available) return fail(state.data.reason || "Not available right now.");
    state.item = state.data.item;
    state.ordering = state.data.ordering_enabled !== false;
    state.data.groups.forEach((g) => { state.picks[g.id] = []; });
    const firstRoti = state.item.variants.find((v) => v.available) || state.item.variants[0];
    state.roti = firstRoti ? firstRoti.base : "";
    drawRotiSpots();
    paintRoti();
    renderPanel();
    paintTotals();
    el("#ckAdd").addEventListener("click", rollIt);
    if (state.data.promo) {
      el("#ckOffer").textContent = `🎉 ${state.data.promo.label}`;
      el("#ckOffer").classList.remove("hidden");
    }
  }

  function fail(msg) {
    el("#groups").innerHTML = `<div class="empty"><div class="emoji">🌯</div><p>${esc(msg)}</p>
      <a class="btn btn-primary" href="menu.html">See the menu</a></div>`;
    el("#ckAdd").disabled = true;
  }

  function paintCartCount() {
    const n = Store.count();
    el("#headerCartCount").textContent = n;
  }

  /* --------------------------------------------------------------- panel -- */

  const groupsAll = () => [
    { id: "roti", title: "Roti", min: 1, max: 1, roti: true,
      options: state.item.variants.map((v) => ({
        id: v.base, label: v.base === "Millets" ? "Millet roti" : `${v.base} roti`,
        price: v.price, available: v.available, color: v.base === "Millets" ? "#b3854f" : "#e2b273",
      })) },
    ...state.data.groups,
  ];

  const EMOJI = { roti: "🫓", paneer: "🧀", veggies: "🥬", sauces: "🥫", cheese: "🧈" };

  function renderPanel() {
    const groups = groupsAll();
    el("#steps").innerHTML = groups.map((g, i) => `
      <a href="#g-${g.id}" class="ck-step" data-step="${g.id}"><span>${i + 1}</span>${esc(g.title)}</a>`).join("");
    el("#groups").innerHTML = groups.map((g, i) => `
      <section class="ck-group" id="g-${g.id}">
        <header>
          <h2><span class="n">${i + 1}</span> ${EMOJI[g.id] || ""} ${esc(g.title)}</h2>
          <span class="rule">${g.max === 1 ? "Pick one" : `Up to ${g.max}`}${g.min ? "" : " · optional"}</span>
        </header>
        <div class="ck-opts">
          ${g.options.map((o) => `
            <button class="ck-opt" type="button" data-group="${g.id}" data-opt="${esc(o.id)}"
                    ${o.available === false ? "disabled" : ""} aria-pressed="false">
              <span class="sw" style="--sw:${o.color}">${swatch(g.id, o)}</span>
              <span class="nm">${esc(o.label)}</span>
              <span class="pr">${g.roti ? money(o.price) : o.price ? `+${money(o.price)}` : "free"}</span>
              ${o.available === false ? `<span class="so">Sold out</span>` : ""}
            </button>`).join("")}
        </div>
      </section>`).join("");
    els(".ck-opt").forEach((b) => b.addEventListener("click", () => toggle(b.dataset.group, b.dataset.opt)));
    paintPressed();
  }

  // A tiny drawing of the ingredient itself on its button.
  function swatch(group, o) {
    const c = o.color;
    if (group === "sauces" || o.id === "cheese-liquid")
      return `<svg viewBox="0 0 24 24"><path d="M3 15c3-6 5 4 9-2s5 4 9-2" fill="none" stroke="${c}" stroke-width="3.5" stroke-linecap="round"/></svg>`;
    if (group === "roti")
      return `<svg viewBox="0 0 24 24"><ellipse cx="12" cy="12" rx="10" ry="7" fill="${c}"/><circle cx="8" cy="11" r="1" fill="#7a4d22" opacity=".5"/><circle cx="14" cy="14" r="1.2" fill="#7a4d22" opacity=".5"/></svg>`;
    return `<svg viewBox="0 0 24 24">${piece(o.id, c, 12, 12, 0, 1.05)}</svg>`;
  }

  function paintPressed() {
    els(".ck-opt").forEach((b) => {
      const on = b.dataset.group === "roti" ? state.roti === b.dataset.opt
        : (state.picks[b.dataset.group] || []).includes(b.dataset.opt);
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", String(on));
    });
    const done = (g) => (g === "roti" ? !!state.roti : (state.picks[g] || []).length > 0);
    els(".ck-step").forEach((s) => s.classList.toggle("done", done(s.dataset.step)));
  }

  function toggle(group, id) {
    if (group === "roti") {
      if (state.roti === id) return;
      state.roti = id;
      paintRoti(true);
    } else {
      const g = state.data.groups.find((x) => x.id === group);
      const list = state.picks[group];
      const at = list.indexOf(id);
      if (at >= 0) {
        if (g.min && list.length <= g.min) return toast(`Your shawarma needs a ${g.title.toLowerCase()} — pick another to swap`, "");
        list.splice(at, 1);
        removeLayer(id);
      } else if (g.max === 1) {
        if (list[0]) removeLayer(list[0]);
        list.splice(0, list.length, id);
        addLayer(group, id);
      } else if (list.length >= g.max) {
        return toast(`At most ${g.max} ${g.title.toLowerCase()} — take one off first`, "err");
      } else {
        list.push(id);
        addLayer(group, id);
      }
    }
    el("#stageHint").classList.add("gone");
    paintPressed();
    paintTotals();
  }

  /* -------------------------------------------------------------- totals -- */

  const optionOf = (id) => {
    for (const g of state.data.groups) {
      const o = g.options.find((x) => x.id === id);
      if (o) return o;
    }
    return null;
  };
  const pickedIds = () => state.data.groups.flatMap((g) => g.options.filter((o) => state.picks[g.id].includes(o.id)).map((o) => o.id));
  const rotiVariant = () => state.item.variants.find((v) => v.base === state.roti);

  function unitPrice() {
    const v = rotiVariant();
    return (v ? v.price : 0) + pickedIds().reduce((s, id) => s + (optionOf(id) || {}).price || 0, 0);
  }

  function missing() {
    if (!state.roti) return "Pick a roti";
    for (const g of state.data.groups) if (state.picks[g.id].length < g.min) return `Pick your ${g.title.toLowerCase()}`;
    return "";
  }

  function paintTotals() {
    el("#ckTotal").textContent = money(unitPrice());
    const need = missing();
    const btn = el("#ckAdd");
    if (!state.ordering) { btn.disabled = true; btn.textContent = "Ordering is closed right now"; }
    else if (need) { btn.disabled = true; btn.textContent = need; }
    else { btn.disabled = state.busy; btn.textContent = "Roll it & add to cart"; }
    const names = pickedIds().map((id) => optionOf(id).label);
    el("#recipe").innerHTML = `
      <span class="chip-r roti">${esc(state.roti === "Millets" ? "Millet roti" : `${state.roti} roti`)}</span>
      ${names.map((n) => `<span class="chip-r">${esc(n)}</span>`).join("")}`;
  }

  /* ------------------------------------------------------------- drawing -- */

  // Seeded random, so an ingredient always lands in the same places.
  function rng(seed) {
    let h = 2166136261;
    for (const ch of seed) { h ^= ch.charCodeAt(0); h = Math.imul(h, 16777619); }
    return () => {
      h += 0x6d2b79f5;
      let t = h;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  const inRoti = (r) => {
    const a = r() * Math.PI * 2, d = Math.sqrt(r());
    return [CX + Math.cos(a) * IN_RX * d, CY + Math.sin(a) * IN_RY * d];
  };

  function drawRotiSpots() {
    const r = rng("roti-spots");
    let out = "";
    for (let i = 0; i < 34; i++) {
      const [x, y] = [CX + (r() - 0.5) * 270, CY + (r() - 0.5) * 170];
      if (((x - CX) / 140) ** 2 + ((y - CY) / 90) ** 2 > 1) continue;
      out += `<ellipse cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" rx="${(2 + r() * 5).toFixed(1)}" ry="${(1.5 + r() * 3).toFixed(1)}" fill="#8a5a2b" opacity="${(0.25 + r() * 0.4).toFixed(2)}"/>`;
    }
    el("#rotiSpots").innerHTML = out;
  }

  function paintRoti(animate) {
    const shape = el("#rotiShape");
    shape.setAttribute("fill", state.roti === "Millets" ? "url(#rotiMillet)" : "url(#rotiWheat)");
    if (animate && !reduced) shape.animate([{ transform: "scale(.94)" }, { transform: "scale(1)" }],
      { duration: 380, easing: "cubic-bezier(.3,1.6,.5,1)", transformOrigin: `${CX}px ${CY}px` });
  }

  // One topping piece, centred on (x, y), as SVG markup.
  function piece(id, c, x, y, rot, s = 1) {
    const T = `transform="translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${rot.toFixed(0)}) scale(${s})"`;
    if (id.startsWith("paneer")) {
      const char = id === "paneer-classic" || id === "paneer-double" ? "" :
        `<path d="M-5 -2h10M-4 2h8" stroke="#7a2d12" stroke-width="1.6" stroke-linecap="round" opacity=".7"/>`;
      return `<g ${T}><rect x="-8" y="-7" width="16" height="14" rx="3" fill="${c}" stroke="#c8a76a" stroke-width="1.3"/>
        <rect x="-8" y="-7" width="16" height="4" rx="2" fill="#fff" opacity=".35"/>${char}</g>`;
    }
    switch (id) {
      case "veg-onion": return `<g ${T}><circle r="8" fill="none" stroke="${c}" stroke-width="2.6"/><circle r="4.2" fill="none" stroke="${c}" stroke-width="1.6" opacity=".8"/></g>`;
      case "veg-capsicum": return `<g ${T}><path d="M-9 3 Q0 -8 9 3" fill="none" stroke="${c}" stroke-width="4" stroke-linecap="round"/></g>`;
      case "veg-cabbage": return `<g ${T}><path d="M-8 0 Q-2 -3 8 1" fill="none" stroke="${c}" stroke-width="2.2" stroke-linecap="round"/></g>`;
      case "veg-tomato": return `<g ${T}><circle r="8.5" fill="${c}"/><circle r="5.5" fill="#ff8a80"/><circle cx="-2" cy="-1" r="1.2" fill="#fff59d"/><circle cx="2" cy="1.5" r="1.2" fill="#fff59d"/></g>`;
      case "veg-lettuce": return `<g ${T}><path d="M-10 0 Q-7 -8 0 -6 Q7 -9 10 -1 Q6 7 0 5 Q-6 8 -10 0Z" fill="${c}" stroke="#4e8a2a" stroke-width="1"/></g>`;
      case "veg-jalapeno": return `<g ${T}><circle r="6" fill="${c}"/><circle r="3.5" fill="#a5d6a7"/><circle cx="-1" r="0.9" fill="#fffde7"/><circle cx="1.3" cy="1" r="0.9" fill="#fffde7"/></g>`;
      case "veg-corn": return `<g ${T}><ellipse rx="3.6" ry="3" fill="${c}" stroke="#c79100" stroke-width=".8"/></g>`;
      case "cheese-grated": return `<g ${T}><path d="M-6 0 Q0 -2 6 0" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round"/></g>`;
      case "cheese-slice": return `<g ${T}><rect x="-28" y="-28" width="56" height="56" rx="4" fill="${c}" opacity=".88"/>
        <circle cx="-10" cy="-8" r="4" fill="#e0a800" opacity=".6"/><circle cx="12" cy="10" r="5" fill="#e0a800" opacity=".6"/><circle cx="6" cy="-14" r="2.5" fill="#e0a800" opacity=".6"/></g>`;
      default: return `<g ${T}><circle r="5" fill="${c}"/></g>`;
    }
  }

  const COUNTS = {
    "paneer-classic": 9, "paneer-tandoori": 9, "paneer-peri": 9, "paneer-double": 16,
    "veg-onion": 8, "veg-capsicum": 9, "veg-cabbage": 24, "veg-tomato": 6, "veg-lettuce": 6,
    "veg-jalapeno": 8, "veg-corn": 26, "cheese-grated": 70, "cheese-slice": 2,
  };
  const isPour = (group, id) => group === "sauces" || id === "cheese-liquid";
  const layerFor = (group, id) => (isPour(group, id) ? "#z-sauces" : `#z-${group}`);

  function addLayer(group, id) {
    const o = optionOf(id);
    const g = document.createElementNS(NS, "g");
    g.dataset.layer = id;
    el(layerFor(group, id)).appendChild(g);
    if (isPour(group, id)) return pour(g, id, o.color, id === "cheese-liquid" ? 9 : 6.5);
    const r = rng(id);
    const n = COUNTS[id] || 8;
    let html = "";
    for (let i = 0; i < n; i++) {
      const [x, y] = id === "cheese-slice" ? [CX + (i ? 34 : -30), CY + (i ? 6 : -4)] : inRoti(r);
      html += `<g class="pc">${piece(id, o.color, x, y, r() * 360)}</g>`;
    }
    g.innerHTML = html;
    if (reduced) return;
    g.querySelectorAll(".pc").forEach((p, i) => {
      p.animate(
        [{ transform: "translateY(-260px)", opacity: 0 }, { transform: "translateY(0)", opacity: 1 }],
        { duration: 560, delay: Math.min(i * (n > 30 ? 9 : 40), 500), easing: "cubic-bezier(.25,1.35,.5,1)", fill: "backwards" });
    });
  }

  function removeLayer(id) {
    const g = el(`[data-layer="${id}"]`);
    if (!g) return;
    if (reduced) return g.remove();
    g.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 220 }).onfinish = () => g.remove();
  }

  /* A sauce: the bottle comes in over the roti, tips, and draws a zigzag
     drizzle while it moves along it; a stream joins the nozzle to the line. */
  function drizzlePath(id) {
    const r = rng(id + "-drizzle");
    const passes = 5;
    const top = CY - IN_RY + 6, step = (IN_RY * 2 - 12) / (passes - 1);
    let d = "", px = 0, py = 0;
    for (let i = 0; i < passes; i++) {
      const y = top + i * step + (r() - 0.5) * 8;
      const half = Math.sqrt(Math.max(0, 1 - ((y - CY) / (IN_RY + 14)) ** 2)) * (IN_RX + 8);
      const x0 = i % 2 ? CX + half : CX - half;
      const x1 = i % 2 ? CX - half : CX + half;
      if (!i) d += `M${x0.toFixed(1)} ${y.toFixed(1)}`;
      else d += ` Q${(px + (i % 2 ? 26 : -26)).toFixed(1)} ${((py + y) / 2).toFixed(1)} ${x0.toFixed(1)} ${y.toFixed(1)}`;
      const wob = (r() - 0.5) * 16;
      d += ` C${(x0 + (x1 - x0) * 0.33).toFixed(1)} ${(y - 10 + wob).toFixed(1)} ${(x0 + (x1 - x0) * 0.66).toFixed(1)} ${(y + 10 - wob).toFixed(1)} ${x1.toFixed(1)} ${y.toFixed(1)}`;
      px = x1; py = y;
    }
    // Turned a little per sauce, so two sauces cross instead of overlapping.
    return { d, angle: (r() - 0.5) * 50 };
  }

  function rotatePt(x, y, deg) {
    const a = (deg * Math.PI) / 180, dx = x - CX, dy = y - CY;
    return [CX + dx * Math.cos(a) - dy * Math.sin(a), CY + dx * Math.sin(a) + dy * Math.cos(a)];
  }

  function pour(g, id, color, width) {
    const { d, angle } = drizzlePath(id);
    g.innerHTML = `
      <g transform="rotate(${angle.toFixed(1)} ${CX} ${CY})">
        <path d="${d}" fill="none" stroke="rgba(0,0,0,.18)" stroke-width="${width + 2}" stroke-linecap="round" stroke-linejoin="round" transform="translate(0 2)"/>
        <path class="dz" d="${d}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round"/>
        <path d="${d}" fill="none" stroke="#fff" stroke-width="${Math.max(1, width / 4)}" stroke-linecap="round" opacity=".35" transform="translate(-1 -1.5)"/>
      </g>`;
    if (reduced) return;
    const paths = [...g.querySelectorAll("path")];
    const main = g.querySelector(".dz");
    const L = main.getTotalLength();
    paths.forEach((p) => { p.style.strokeDasharray = `${L} ${L}`; p.style.strokeDashoffset = L; });

    const layer = el("#pour");
    const bottle = document.createElementNS(NS, "g");
    bottle.innerHTML = bottleSVG(color, optionOf(id).label);
    const stream = document.createElementNS(NS, "line");
    stream.setAttribute("stroke", color);
    stream.setAttribute("stroke-width", Math.max(3, width - 2));
    stream.setAttribute("stroke-linecap", "round");
    layer.append(stream, bottle);

    const LIFT = 92;
    const enter = 260, draw = 1500, leave = 260;
    const t0 = performance.now();
    const start = main.getPointAtLength(0);
    const [sx, sy] = rotatePt(start.x, start.y, angle);
    const place = (x, y, tilt) => bottle.setAttribute("transform", `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${tilt})`);
    function frame(now) {
      const e = now - t0;
      if (e < enter) {
        const k = e / enter;
        place(420 + (sx - 420) * k, -60 + (sy - LIFT + 60) * k, 60 * k + 100 * (1 - k));
        stream.setAttribute("opacity", 0);
      } else if (e < enter + draw) {
        const k = (e - enter) / draw;
        const ease = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;
        const pt = main.getPointAtLength(L * ease);
        const [x, y] = rotatePt(pt.x, pt.y, angle);
        paths.forEach((p) => { p.style.strokeDashoffset = L * (1 - ease); });
        place(x, y - LIFT, 60);
        stream.setAttribute("opacity", 1);
        stream.setAttribute("x1", x); stream.setAttribute("y1", y - LIFT + 30);
        stream.setAttribute("x2", x); stream.setAttribute("y2", y);
      } else if (e < enter + draw + leave) {
        const k = (e - enter - draw) / leave;
        const pt = main.getPointAtLength(L);
        const [x, y] = rotatePt(pt.x, pt.y, angle);
        paths.forEach((p) => { p.style.strokeDashoffset = 0; });
        stream.setAttribute("opacity", 0);
        place(x + (440 - x) * k, y - LIFT - 160 * k, 60 + 60 * k);
      } else {
        paths.forEach((p) => { p.style.strokeDasharray = ""; p.style.strokeDashoffset = ""; });
        bottle.remove(); stream.remove();
        return;
      }
      if (g.isConnected) requestAnimationFrame(frame);
      else { bottle.remove(); stream.remove(); }
    }
    requestAnimationFrame(frame);
  }

  // A squeeze bottle drawn nozzle-down at the origin; rotated as it pours.
  function bottleSVG(color, label) {
    return `<g transform="rotate(180)">
      <path d="M-4 -30 L4 -30 L3 -20 L-3 -20Z" fill="#fff" stroke="#9fb3d9" stroke-width="1"/>
      <rect x="-15" y="-20" width="30" height="64" rx="10" fill="${color}" stroke="rgba(0,0,0,.25)" stroke-width="1.5"/>
      <rect x="-15" y="2" width="30" height="20" fill="#264F9E"/>
      <text x="0" y="16" text-anchor="middle" font-size="8" font-weight="800" fill="#fff" font-family="Montserrat, sans-serif" transform="rotate(180 0 12)">${esc(label.split(" ")[0].slice(0, 7).toUpperCase())}</text>
      <rect x="-11" y="-14" width="5" height="50" rx="2.5" fill="#fff" opacity=".28"/>
    </g>`;
  }

  /* ---------------------------------------------------------------- roll -- */

  async function rollIt() {
    if (missing() || state.busy || !state.ordering) return;
    state.busy = true;
    paintTotals();
    const v = rotiVariant();
    const ids = pickedIds();
    const names = ids.map((id) => optionOf(id).label);
    if (!reduced) await rollAnimation(ids);
    Store.add({
      item_id: state.item.id, name: state.item.name, base: v.base, size: "",
      variant_label: [v.base, names.join(", ")].filter(Boolean).join(" · "),
      unit_price: unitPrice(), quantity: 1, options: ids,
    });
    done([state.roti === "Millets" ? "Millet roti" : `${v.base} roti`, ...names]);
  }

  function rollAnimation(ids) {
    const wrap = el("#wrapAll"), rolled = el("#rolled");
    const fill = ids.slice(0, 6).map((id) => optionOf(id).color);
    rolled.innerHTML = rolledSVG(state.roti === "Millets" ? "#b3854f" : "#e2b273", fill);
    const fold = wrap.animate(
      [{ transform: "none", opacity: 1 }, { transform: "scale(.22, .9) rotate(-12deg)", opacity: 0 }],
      { duration: 650, easing: "cubic-bezier(.6,0,.4,1)", fill: "forwards" });
    wrap.style.transformOrigin = `${CX}px ${CY}px`;
    return new Promise((res) => {
      fold.onfinish = () => {
        rolled.setAttribute("opacity", 1);
        rolled.animate([{ transform: "translateY(30px) scale(.6)", opacity: 0 }, { transform: "none", opacity: 1 }],
          { duration: 520, easing: "cubic-bezier(.25,1.4,.5,1)" }).onfinish = () => setTimeout(res, 450);
      };
    });
  }

  // The rolled wrap: a roti cone in a blue SPS sleeve, filling peeking out.
  function rolledSVG(roti, fill) {
    const bits = fill.map((c, i) => `<circle cx="${172 + i * 11}" cy="${112 + (i % 2) * 7}" r="9" fill="${c}"/>`).join("");
    return `<g>
      <ellipse cx="200" cy="330" rx="70" ry="12" fill="rgba(6,18,46,.25)"/>
      <path d="M150 120 Q200 96 250 120 L218 320 Q200 334 182 320Z" fill="${roti}" stroke="#a06b33" stroke-width="2"/>
      ${bits}
      <path d="M150 120 Q200 135 250 120" fill="none" stroke="#a06b33" stroke-width="2"/>
      <path d="M160 190 L240 190 L218 320 Q200 334 182 320Z" fill="#264F9E" stroke="#183873" stroke-width="2"/>
      <path d="M160 190 L240 190" stroke="#E53935" stroke-width="4"/>
      <text x="200" y="250" text-anchor="middle" fill="#fff" font-family="Montserrat, sans-serif" font-weight="900" font-size="22">SPS</text>
      <text x="200" y="270" text-anchor="middle" fill="#cfe0ff" font-family="Plus Jakarta Sans, sans-serif" font-weight="700" font-size="9">MADE BY YOU</text>
    </g>`;
  }

  function done(recipe) {
    const m = UI.modal({
      title: "🌯 Rolled and in your cart",
      bodyHTML: `<p style="margin-top:0;">${esc(recipe.join(" · "))}</p>
        <div class="row wrap" style="gap:var(--sp-2);margin-top:var(--sp-3);">
          <a class="btn btn-primary" href="menu.html#cart">Go to cart</a>
          <button class="btn btn-outline" id="ckAgain">Make another</button>
        </div>`,
    });
    m.backdrop.querySelector("#ckAgain").addEventListener("click", () => m.close());
    // However the dialog goes (button, ×, Escape, a tap outside), the counter
    // is cleared for the next one.
    const obs = new MutationObserver(() => {
      if (!m.backdrop.isConnected) { obs.disconnect(); reset(); }
    });
    obs.observe(document.body, { childList: true });
  }

  function reset() {
    state.busy = false;
    state.data.groups.forEach((g) => { state.picks[g.id] = []; });
    ["#z-paneer", "#z-veggies", "#z-cheese", "#z-sauces", "#pour"].forEach((s) => { el(s).innerHTML = ""; });
    const wrap = el("#wrapAll");
    wrap.getAnimations().forEach((a) => a.cancel());
    el("#rolled").setAttribute("opacity", 0);
    el("#rolled").innerHTML = "";
    el("#stageHint").classList.remove("gone");
    paintPressed();
    paintTotals();
    window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
  }
})();
