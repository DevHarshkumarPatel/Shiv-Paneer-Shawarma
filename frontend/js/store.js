/* Cart + order-type state, persisted in localStorage, with a simple pub/sub.
   A cart line is keyed by item_id + base + size so variants stack separately. */
const Store = (() => {
  const KEY = "sps_cart_v1";
  const MODE_KEY = "sps_mode_v1";
  const COUPON_KEY = "sps_coupon_v1";   // legacy: cleared on load, see below
  const subs = new Set();

  let state = load();

  /* A coupon is not part of the cart. It belongs to the order being placed
     right now, and is entered on the checkout page only — a code kept in
     localStorage came back weeks later and applied itself to a stranger of an
     order. Any code left over from that older build is dropped here. */
  function load() {
    try { localStorage.removeItem(COUPON_KEY); } catch { /* private mode */ }
    try {
      const raw = JSON.parse(localStorage.getItem(KEY) || "[]");
      const mode = localStorage.getItem(MODE_KEY) || "takeaway";
      return { lines: Array.isArray(raw) ? raw : [], mode };
    } catch { return { lines: [], mode: "takeaway" }; }
  }

  function persist() {
    localStorage.setItem(KEY, JSON.stringify(state.lines));
    localStorage.setItem(MODE_KEY, state.mode);
    subs.forEach((fn) => fn(state));
  }

  // A Make Your Own Shawarma line also carries its recipe (`options`): two
  // different builds stay two lines. Ordinary lines have none, so their keys
  // end in "|" and old saved carts still match.
  const lineKey = (l) => `${l.item_id}|${l.base}|${l.size}|${(l.options || []).join("+")}`;

  function add(line) {
    const key = lineKey(line);
    const existing = state.lines.find((l) => lineKey(l) === key);
    if (existing) existing.quantity += line.quantity;
    else state.lines.push({ ...line });
    persist();
  }

  function setQty(key, qty) {
    const l = state.lines.find((x) => lineKey(x) === key);
    if (!l) return;
    l.quantity = qty;
    if (l.quantity <= 0) state.lines = state.lines.filter((x) => lineKey(x) !== key);
    persist();
  }

  function remove(key) { state.lines = state.lines.filter((l) => lineKey(l) !== key); persist(); }

  /* Replace one line with a different variant, keeping its position and quantity.
     Used when something sells out and the customer takes the offered swap — as
     remove()+add() it would notify subscribers twice (re-quoting an intermediate
     cart) and send the line to the bottom of the list. */
  function swap(key, line) {
    const idx = state.lines.findIndex((l) => lineKey(l) === key);
    if (idx < 0) return;
    const next = { ...line, quantity: line.quantity || state.lines[idx].quantity };
    state.lines.splice(idx, 1, next);
    // If the customer already had that variant in the cart, fold the two into
    // one line rather than leaving two rows of the same thing.
    const dupe = state.lines.findIndex((l, i) => i !== idx && lineKey(l) === lineKey(next));
    if (dupe >= 0) {
      state.lines[idx].quantity += state.lines[dupe].quantity;
      state.lines.splice(dupe, 1);
    }
    persist();
  }

  function removeMany(keys) {
    const drop = new Set(keys);
    state.lines = state.lines.filter((l) => !drop.has(lineKey(l)));
    persist();
  }
  function clear() { state.lines = []; persist(); }
  function setMode(mode) { state.mode = mode; persist(); }

  const count = () => state.lines.reduce((s, l) => s + l.quantity, 0);
  // Cart lines reduced to what the backend /quote and /orders endpoints expect.
  const toCartPayload = () => state.lines.map((l) => ({ item_id: l.item_id, base: l.base, size: l.size, quantity: l.quantity, options: l.options || [] }));

  function subscribe(fn) { subs.add(fn); return () => subs.delete(fn); }

  return { get: () => state, add, setQty, remove, removeMany, swap, clear, setMode, count, lineKey, toCartPayload, subscribe };
})();
