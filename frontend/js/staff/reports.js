/* Owner reports (staff/reports.html).
 *
 * Two tabs over one date range:
 *   - Sales report: best-selling shawarmas and bowls (pies, as the owner asked,
 *     each with a ranked list that carries the exact numbers), repeat
 *     customers in number and rupees, millet vs whole wheat rotis.
 *   - Earning & Expense: daily / weekly / monthly sales, highest and lowest
 *     day, the expense ledger, and the "Generate sheet" download laid out like
 *     the paper notebook.
 *
 * One call (/api/admin/reports/summary) feeds both tabs, so switching tabs
 * costs nothing. Days are IST throughout; the server does the counting.
 */
(() => {
  const { money, esc, el, els, toast, istDateISO } = UI;
  const RANGE_KEY = "sps_report_range_v1";

  const state = {
    tab: "sales",
    range: "7",
    from: "", to: "",
    data: null,
    group: "day",          // day | week | month
    expenses: [], names: [], expTotal: 0,
    editing: null,         // expense id in the edit form
  };

  document.addEventListener("DOMContentLoaded", init);

  async function init() {
    const user = await Auth.requireAuth();
    el("#whoami").textContent = `${user.name || user.email} · ${user.role}`;
    if (user.role !== "owner") { location.href = "orders.html"; return; }
    el("#logoutBtn").addEventListener("click", async () => { await Auth.logout(); location.href = "login.html"; });

    try { Object.assign(state, JSON.parse(localStorage.getItem(RANGE_KEY) || "{}")); } catch { /* fresh */ }
    if (location.hash === "#money") state.tab = "money";

    els(".rp-tab").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
    els("#rangeChips .chip").forEach((c) => c.addEventListener("click", () => pickRange(c.dataset.range)));
    el("#applyRange").addEventListener("click", () => {
      const f = el("#fromDate").value, t = el("#toDate").value;
      if (!f || !t) return toast("Pick both dates", "err");
      if (f > t) return toast("The start date is after the end date", "err");
      state.from = f; state.to = t; save(); load();
    });

    // The column chart is drawn at its box's width; redraw when that changes.
    let rz = null;
    window.addEventListener("resize", () => {
      clearTimeout(rz);
      rz = setTimeout(() => { if (state.data && state.tab === "money") renderMoney(); }, 200);
    });

    setTab(state.tab, true);
    pickRange(state.range, true);
    load();
  }

  const save = () => {
    try {
      localStorage.setItem(RANGE_KEY, JSON.stringify({ range: state.range, from: state.from, to: state.to, group: state.group }));
    } catch { /* private mode */ }
  };

  /* ------------------------------------------------------------ ranges -- */

  const addDays = (iso, n) => {
    const d = new Date(`${iso}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  };

  function pickRange(r, quiet) {
    state.range = r;
    els("#rangeChips .chip").forEach((c) => c.classList.toggle("active", c.dataset.range === r));
    el("#customRange").classList.toggle("hidden", r !== "custom");
    const today = istDateISO(new Date());
    if (r === "today") { state.from = today; state.to = today; }
    else if (r === "month") { state.from = today.slice(0, 8) + "01"; state.to = today; }
    else if (r === "custom") {
      if (!state.from) { state.from = addDays(today, -13); state.to = today; }
      el("#fromDate").value = state.from; el("#toDate").value = state.to;
      if (!quiet) return;           // wait for "Show"
    } else { state.to = today; state.from = addDays(today, -(Number(r) - 1)); }
    save();
    if (!quiet) load();
  }

  const fmtDay = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });
  const fmtDayLong = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const qs = () => `frm=${state.from}&to=${state.to}`;

  function setTab(t, quiet) {
    state.tab = t;
    els(".rp-tab").forEach((b) => {
      const on = b.dataset.tab === t;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", String(on));
    });
    el("#tab-sales").classList.toggle("hidden", t !== "sales");
    el("#tab-money").classList.toggle("hidden", t !== "money");
    history.replaceState(null, "", t === "money" ? "#money" : location.pathname);
    Charts.hideTip();
    if (!quiet && state.data) render();
  }

  /* -------------------------------------------------------------- load -- */

  async function load() {
    el("#rangeNote").textContent = state.from === state.to
      ? fmtDayLong(state.from) : `${fmtDay(state.from)} – ${fmtDay(state.to)}`;
    const busy = `<div class="center-load"><div class="spinner"></div><div>Loading the report…</div></div>`;
    el("#tab-sales").innerHTML = busy;
    el("#tab-money").innerHTML = busy;
    try {
      const [data, exp] = await Promise.all([
        API.get(`/api/admin/reports/summary?${qs()}`),
        API.get(`/api/admin/reports/expenses?${qs()}`),
      ]);
      state.data = data;
      state.expenses = exp.expenses; state.names = exp.names; state.expTotal = exp.total;
      render();
    } catch (e) {
      const err = `<div class="empty"><div class="emoji">⚠️</div><p>${esc(e.message)}</p></div>`;
      el("#tab-sales").innerHTML = err;
      el("#tab-money").innerHTML = err;
    }
  }

  function render() {
    if (state.tab === "sales") renderSales(); else renderMoney();
  }

  const tile = (label, value, hint, tone = "") => `
    <div class="rp-tile ${tone}"><div class="v">${value}</div><div class="l">${esc(label)}</div>
      ${hint ? `<div class="h">${hint}</div>` : ""}</div>`;

  /* ------------------------------------------------------- sales report -- */

  function renderSales() {
    const d = state.data, t = d.totals, rep = d.repeat;
    const rotiTotal = d.roti.millet + d.roti.wheat;
    const mPct = rotiTotal ? Math.round((d.roti.millet / rotiTotal) * 100) : 0;
    el("#tab-sales").innerHTML = `
      ${d.truncated ? `<p class="rp-warn">Only the most recent orders in this range were read — pick fewer days for exact numbers.</p>` : ""}
      <div class="rp-tiles">
        ${tile("Sales", money(t.sales), `${t.orders} orders`, "hero")}
        ${tile("Shawarmas sold", t.shawarma, "")}
        ${tile("Bowls sold", t.bowl, "")}
        ${tile("Repeat customers", rep.repeat_customers, `of ${rep.customers} customers with a number`)}
        ${tile("Repeat customers spent", money(rep.repeat_amount), `${rep.repeat_share}% of sales`, "accent")}
      </div>

      <div class="rp-grid2">
        <div class="card rp-card"><h3>🌯 Best-selling shawarmas</h3>
          <div class="rp-pie"><div class="pie" id="pieShawarma"></div><div id="legShawarma"></div></div></div>
        <div class="card rp-card"><h3>🥣 Best-selling bowls</h3>
          <div class="rp-pie"><div class="pie" id="pieBowl"></div><div id="legBowl"></div></div></div>
      </div>

      <div class="card rp-card">
        <h3>🫓 Millet vs whole wheat roti</h3>
        ${rotiTotal ? `
        <div class="rp-split" role="img" aria-label="Millet ${d.roti.millet}, whole wheat ${d.roti.wheat}">
          <span class="millet" style="flex:${d.roti.millet || 0.0001}" title="Millet ${d.roti.millet}"></span>
          <span class="wheat" style="flex:${d.roti.wheat || 0.0001}" title="Whole wheat ${d.roti.wheat}"></span>
        </div>
        <div class="rp-split-legend">
          <span><i class="sw millet"></i> Millet <b>${d.roti.millet}</b> · ${mPct}%</span>
          <span><i class="sw wheat"></i> Whole wheat <b>${d.roti.wheat}</b> · ${100 - mPct}%</span>
        </div>` : `<div class="chart-empty">No rotis in these dates</div>`}
      </div>`;

    const slices = (rows) => rows.map((r) => ({ label: r.name, value: r.quantity, other: !!r.other }));
    const sh = slices(d.top_shawarma), bw = slices(d.top_bowl);
    Charts.donut(el("#pieShawarma"), sh, { center: "shawarmas" });
    el("#legShawarma").innerHTML = sh.length ? Charts.legend(sh) : "";
    Charts.donut(el("#pieBowl"), bw, { center: "bowls" });
    el("#legBowl").innerHTML = bw.length ? Charts.legend(bw) : "";
  }

  /* -------------------------------------------------- earning & expense -- */

  // Monday-start weeks, labelled by their first day.
  const weekStart = (iso) => {
    const d = new Date(`${iso}T00:00:00Z`);
    const back = (d.getUTCDay() + 6) % 7;
    return addDays(iso, -back);
  };

  function grouped() {
    const days = state.data.days;
    if (state.group === "day") return days.map((x) => ({ key: x.day, label: fmtDay(x.day), sales: x.sales, orders: x.orders, expense: x.expense }));
    const by = new Map();
    for (const x of days) {
      const key = state.group === "week" ? weekStart(x.day) : x.day.slice(0, 7);
      const g = by.get(key) || { key, sales: 0, orders: 0, expense: 0 };
      g.sales += x.sales; g.orders += x.orders; g.expense += x.expense;
      by.set(key, g);
    }
    return [...by.values()].map((g) => ({
      ...g,
      label: state.group === "week" ? `wk ${fmtDay(g.key)}`
        : new Date(`${g.key}-01T00:00:00Z`).toLocaleDateString("en-IN", { month: "short", year: "2-digit", timeZone: "UTC" }),
    }));
  }

  const short = (v) => (v >= 100000 ? `₹${(v / 100000).toFixed(1)}L` : v >= 1000 ? `₹${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}k` : `₹${Math.round(v)}`);

  function renderMoney() {
    const d = state.data, t = d.totals;
    const diffTone = t.difference >= 0 ? "good" : "bad";
    const branch = StaffBranch.current();
    el("#tab-money").innerHTML = `
      <div class="rp-tiles">
        ${tile("Total sales", money(t.sales), `${t.orders} orders`, "hero")}
        ${tile("Total expense", money(t.expense), `${state.expenses.length} entries`)}
        ${tile("Difference", money(t.difference), t.difference >= 0 ? "sales minus expense" : "spent more than sold", diffTone)}
        ${tile("Highest day", d.best_day ? money(d.best_day.sales) : "—", d.best_day ? fmtDayLong(d.best_day.day) : "no sales yet", "accent")}
        ${tile("Lowest day", d.worst_day ? money(d.worst_day.sales) : "—", d.worst_day ? fmtDayLong(d.worst_day.day) : "days with no sale are left out")}
      </div>

      <div class="card rp-card">
        <div class="row-between wrap">
          <h3 style="margin:0;">📈 Sales</h3>
          <div class="seg rp-group" id="groupSeg">
            ${["day", "week", "month"].map((g) => `<button data-g="${g}" class="${state.group === g ? "active" : ""}">${g === "day" ? "Daily" : g === "week" ? "Weekly" : "Monthly"}</button>`).join("")}
          </div>
        </div>
        <div class="rp-bars" id="salesBars"></div>
        <p class="text-sm text-muted" style="margin:0;"><i class="sw-inline hi"></i> highest ${state.group === "day" ? "day" : state.group}. Tap or hover a bar for its numbers.</p>
      </div>

      <div class="card rp-card">
        <div class="row-between wrap">
          <h3 style="margin:0;">🧾 Expenses</h3>
          <button class="btn btn-primary" id="sheetBtn">⬇️ Generate sheet</button>
        </div>
        ${branch ? expenseForm(branch) : `<p class="rp-warn">Pick a branch at the top to add an expense — every expense belongs to one branch.</p>`}
        ${expenseList()}
      </div>`;

    const rows = grouped();
    const top = rows.reduce((m, r) => (r.sales > m ? r.sales : m), 0);
    Charts.bars(el("#salesBars"), rows.map((r) => ({
      label: r.label, value: r.sales, hi: top > 0 && r.sales === top,
      tip: esc(`<b>${state.group === "day" ? fmtDayLong(r.key) : r.label}</b><br>Sales ${money(r.sales)} · ${r.orders} orders<br>Expense ${money(r.expense)}`),
    })), { money: short });

    els("#groupSeg button").forEach((b) => b.addEventListener("click", () => {
      state.group = b.dataset.g; save(); renderMoney();
    }));
    el("#sheetBtn").addEventListener("click", downloadSheet);
    bindExpenseForm();
  }

  function expenseForm(branch) {
    const e = state.editing ? state.expenses.find((x) => x.id === state.editing) : null;
    const today = istDateISO(new Date());
    const day = e ? e.day : (state.to < today ? state.to : today);
    return `
      <form class="rp-exp-form" id="expForm" autocomplete="off">
        <div class="field"><label>Date</label><input class="input" type="date" id="expDay" value="${esc(day)}" max="${today}" required /></div>
        <div class="field grow"><label>Item</label>
          <input class="input" id="expItem" list="expNames" placeholder="Paneer, Mayo, Gas…" value="${esc(e ? e.item : "")}" required maxlength="80" />
          <datalist id="expNames">${state.names.map((n) => `<option value="${esc(n)}"></option>`).join("")}</datalist></div>
        <div class="field"><label>Amount ₹</label><input class="input" type="number" id="expAmount" min="1" step="0.01" inputmode="decimal" value="${e ? e.amount : ""}" required /></div>
        <div class="field grow"><label>Note</label><input class="input" id="expNote" placeholder="5 kg, 2 packets…" value="${esc(e ? e.note : "")}" maxlength="120" /></div>
        <div class="rp-exp-actions">
          <button class="btn btn-primary" type="submit">${e ? "Save" : "＋ Add expense"}</button>
          ${e ? `<button class="btn btn-outline" type="button" id="expCancel">Cancel</button>` : ""}
        </div>
      </form>
      <p class="text-sm text-muted" style="margin:0 0 var(--sp-3);">For 📍 ${esc(branch.name)}. Names you used before come up as you type.</p>`;
  }

  function expenseList() {
    if (!state.expenses.length) return `<div class="chart-empty">No expenses in these dates yet</div>`;
    const byDay = new Map();
    for (const x of state.expenses) {
      if (!byDay.has(x.day)) byDay.set(x.day, []);
      byDay.get(x.day).push(x);
    }
    return `<div class="rp-exp-list">${[...byDay.entries()].map(([day, rows]) => `
      <div class="rp-exp-day">
        <div class="rp-exp-head"><strong>${esc(fmtDayLong(day))}</strong><span>${money(rows.reduce((s, r) => s + r.amount, 0))}</span></div>
        ${rows.map((r) => `
          <div class="rp-exp-row">
            <span class="it">${esc(r.item)}${r.note ? ` <em>${esc(r.note)}</em>` : ""}</span>
            <span class="am">${money(r.amount)}</span>
            <button class="btn btn-outline btn-sm" data-edit="${r.id}" aria-label="Edit ${esc(r.item)}">✏️</button>
            <button class="btn btn-danger btn-sm" data-del="${r.id}" aria-label="Delete ${esc(r.item)}">🗑️</button>
          </div>`).join("")}
      </div>`).join("")}
      <div class="rp-exp-total"><span>Total expense</span><strong>${money(state.expTotal)}</strong></div>
    </div>`;
  }

  function bindExpenseForm() {
    const form = el("#expForm");
    if (form) {
      form.addEventListener("submit", saveExpense);
      const c = el("#expCancel");
      if (c) c.addEventListener("click", () => { state.editing = null; renderMoney(); });
    }
    els("[data-edit]").forEach((b) => b.addEventListener("click", () => {
      state.editing = Number(b.dataset.edit);
      renderMoney();
      el("#expItem").focus();
      el("#expForm").scrollIntoView({ behavior: "smooth", block: "center" });
    }));
    els("[data-del]").forEach((b) => b.addEventListener("click", async () => {
      const x = state.expenses.find((r) => r.id === Number(b.dataset.del));
      if (!x || !confirm(`Delete ${x.item} ${money(x.amount)} on ${fmtDayLong(x.day)}?`)) return;
      try {
        await API.del(`/api/admin/reports/expenses/${x.id}`);
        toast("Expense deleted", "ok");
        load();
      } catch (e) { toast(e.message, "err"); }
    }));
  }

  async function saveExpense(ev) {
    ev.preventDefault();
    const body = {
      day: el("#expDay").value,
      item: el("#expItem").value.trim(),
      amount: Number(el("#expAmount").value),
      note: el("#expNote").value.trim(),
    };
    if (!body.day || !body.item || !(body.amount > 0)) return toast("Fill in the date, item and amount", "err");
    try {
      if (state.editing) await API.put(`/api/admin/reports/expenses/${state.editing}`, body);
      else await API.post(`/api/admin/reports/expenses`, body);
      toast(state.editing ? "Expense saved" : `${body.item} ${money(body.amount)} added`, "ok");
      state.editing = null;
      // An expense dated outside the range would vanish on reload; widen to it.
      if (body.day < state.from || body.day > state.to) {
        state.range = "custom";
        state.from = body.day < state.from ? body.day : state.from;
        state.to = body.day > state.to ? body.day : state.to;
        pickRange("custom", true);
      }
      await load();
      const item = el("#expItem");
      if (item) item.focus();
    } catch (e) { toast(e.message, "err"); }
  }

  async function downloadSheet() {
    const b = el("#sheetBtn");
    b.disabled = true;
    try {
      await API.download(`/api/admin/reports/sheet.xlsx?${qs()}`, `earning-expense-${state.from}-to-${state.to}.xlsx`);
      toast("Sheet downloaded", "ok");
    } catch (e) { toast(e.message, "err"); }
    b.disabled = false;
  }
})();
