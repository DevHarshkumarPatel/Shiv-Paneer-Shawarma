"""Authoritative cart pricing.

The frontend previews totals for UX, but this module is the single source of
truth: it re-resolves every price and promo from the datastore on order create
so the client cannot tamper with amounts.

Cart line input shape (from the client):
    {"item_id": int, "base": str, "size": str, "quantity": int}

Topup (add-on) input shape, staff paths only:
    {"topup_id": int, "quantity": int}
"""
import re
from dataclasses import dataclass, field

from ..models import Branch, BranchMenu, Item, Promo, Coupon, DeliveryArea, Topup
from .branches import branch_price, item_on_sale, menu_overrides
from .builder import price_options

_digits = lambda s: re.sub(r"\D", "", s or "")   # noqa: E731


@dataclass
class PricedLine:
    item_id: int
    name: str
    variant_label: str
    base: str
    size: str
    unit_price: float
    quantity: int
    free_quantity: int
    line_total: float          # amount charged for this line (after item promo)
    gross: float               # quantity * unit_price (before promo)
    promo_label: str = ""
    options: list[str] = field(default_factory=list)   # builder recipe ids


@dataclass
class PricedTopup:
    topup_id: int
    name: str
    unit_price: float
    quantity: int
    per_quantity: bool
    line_total: float


@dataclass
class PricingResult:
    lines: list[PricedLine] = field(default_factory=list)
    subtotal: float = 0.0          # gross sum, before any discount
    promo_discount: float = 0.0
    coupon_code: str = ""
    coupon_discount: float = 0.0
    coupon_error: str = ""
    # Labels of the promos this coupon switched on, for the "you unlocked …"
    # line. A coupon-only code takes nothing off by itself, so without this the
    # checkout summary would have nothing to say about a code that worked.
    coupon_promos: list[str] = field(default_factory=list)
    # Add-ons (extra cheese, extra paneer). Charged at the owner's price and
    # deliberately outside every offer: a Buy-2-Get-1 must not give a paid
    # add-on away, and a percent coupon is a discount on the food, not on an
    # extra the customer asked for at the counter. They are their own line on
    # the bill for exactly that reason.
    topups: list[PricedTopup] = field(default_factory=list)
    topups_total: float = 0.0
    delivery_fee: float = 0.0
    delivery_area_id: int = 0
    delivery_area_name: str = ""
    delivery_area_required: bool = False   # delivery order with no valid area chosen
    # Lines dropped because the item or that exact base/size ran out. Reported
    # rather than silently removed: a cart in localStorage outlives the day it
    # was filled, and a total that quietly shrinks looks like a pricing bug.
    #
    # Structured, not just names, so the client can match the dead line exactly
    # and offer to remove it or swap it for a variant that is still on — a name
    # alone leaves the customer to work out which row to fix.
    unavailable: list[dict] = field(default_factory=list)
    total: float = 0.0

    def to_dict(self) -> dict:
        return {
            "lines": [
                {
                    "item_id": l.item_id, "name": l.name, "variant_label": l.variant_label,
                    "base": l.base, "size": l.size, "unit_price": l.unit_price,
                    "quantity": l.quantity, "free_quantity": l.free_quantity,
                    "line_total": l.line_total, "promo_label": l.promo_label,
                    "options": list(l.options),
                }
                for l in self.lines
            ],
            "topups": [
                {
                    "topup_id": t.topup_id, "name": t.name, "unit_price": t.unit_price,
                    "quantity": t.quantity, "per_quantity": t.per_quantity,
                    "line_total": t.line_total,
                }
                for t in self.topups
            ],
            "topups_total": round(self.topups_total, 2),
            "subtotal": round(self.subtotal, 2),
            "promo_discount": round(self.promo_discount, 2),
            "coupon_code": self.coupon_code,
            "coupon_discount": round(self.coupon_discount, 2),
            "coupon_error": self.coupon_error,
            "coupon_promos": list(self.coupon_promos),
            "delivery_fee": round(self.delivery_fee, 2),
            "delivery_area_id": self.delivery_area_id,
            "delivery_area_name": self.delivery_area_name,
            "delivery_area_required": self.delivery_area_required,
            "unavailable": list(self.unavailable),
            "unavailable_labels": [u["label"] for u in self.unavailable],
            "total": round(self.total, 2),
        }


def _index_promos(promos: list[Promo]) -> dict[tuple[str, int], Promo]:
    """Map each (scope, target id) -> promo. A promo may target several ids."""
    index: dict[tuple[str, int], Promo] = {}
    for p in promos:
        for tid in p.target_id_list():
            index[(p.scope, tid)] = p
    return index


def _load_active_promos(branch_id: int) -> tuple[dict[tuple[str, int], Promo], dict[int, Promo]]:
    """(promos every cart gets, promos held back behind a coupon by id), for
    the promos that run at this branch.

    A coupon-gated promo is deliberately kept out of the first map: the cart is
    priced without it, and it is only merged in once the code that unlocks it
    has been accepted.
    """
    auto: list[Promo] = []
    gated: dict[int, Promo] = {}
    for p in Promo.query(Promo.active == True):  # noqa: E712
        if not p.runs_at(branch_id):
            continue
        if p.coupon_only:
            gated[p.key.id()] = p
        else:
            auto.append(p)
    return _index_promos(auto), gated


def _match_variant(item: Item, base: str, size: str):
    """Resolve a cart line to one of the item's variants, or None.

    Stock is not decided here: it depends on the branch (see
    services/branches.py `branch_price`), which this function does not know.
    """
    for v in item.variants:
        if v.base == base and v.size == size:
            return v
    # Fall back to the first variant if the client sent nothing / a stale combo
    # but only when the item genuinely has a single variant.
    if len(item.variants) == 1:
        return item.variants[0]
    return None


def _apply_item_promo(promo: Promo | None, unit_price: float, qty: int) -> tuple[int, float, str]:
    """Return (free_quantity, promo_discount_amount, label).

    Note: b1g1 is NOT handled here. It is a store-wide, cross-item offer applied
    over the whole cart in `_apply_cart_b1g1`, not per line.
    """
    if not promo:
        return 0, 0.0, ""
    if promo.ptype == "b2g1":
        free = qty // 3          # buy 2, get 1 free -> every 3rd unit free
        return free, free * unit_price, promo.label or "Buy 2 Get 1 Free"
    if promo.ptype == "percent":
        disc = unit_price * (promo.value / 100.0) * qty
        return 0, disc, promo.label or f"{promo.value:g}% off"
    if promo.ptype == "flat":
        disc = min(promo.value, unit_price) * qty      # flat INR off each unit
        return 0, disc, promo.label or f"₹{promo.value:g} off"
    return 0, 0.0, ""


def _apply_cart_b1g1(result: PricingResult, promo: Promo, line_indices: list[int]) -> None:
    """Buy 1 Get 1 across the promo's eligible items, mix and match.

    Only the given lines (those covered by an active b1g1 promo for their item
    or category) take part. Their units are pooled: every 2 eligible units earn
    1 free, and the free ones are always the cheapest units in the pool, so the
    customer is billed the higher-priced eligible items. Mutates `result` in
    place.

    Cheapest-first, not pair-by-pair: with 159 + 179 + 179 the pool earns one
    free unit and it is the 159, not the second 179. Walking sorted pairs would
    free the 179 and leave the cheapest unit paying full price.
    """
    label = promo.label or "Buy 1 Get 1 Free"
    # Expand every eligible unit, remembering which line it came from.
    units = [
        (result.lines[idx].unit_price, idx)
        for idx in line_indices
        for _ in range(result.lines[idx].quantity)
    ]
    units.sort(key=lambda u: u[0])          # cheapest units are the free ones
    for pos in range(len(units) // 2):
        price, idx = units[pos]
        line = result.lines[idx]
        line.free_quantity += 1
        line.line_total -= price
        if not line.promo_label:
            line.promo_label = label
        result.promo_discount += price


def _price_lines(cart: list[dict], promos: dict[tuple[str, int], Promo],
                 items: dict[int, Item | None],
                 overrides: dict[int, BranchMenu], branch: Branch) -> PricingResult:
    """Price every cart line against one promo map.

    Split out of `price_cart` because the cart may have to be priced twice: once
    with the promos everybody gets, and again with a coupon's promos merged in
    once that code has been accepted. `items` is a cache shared by both passes
    so the second one costs no extra datastore reads.

    `overrides` is the branch's own rows (empty for Main): its stock, and —
    when it runs its own menu — its prices and the items it does not sell.
    Availability is enforced here because this is the one place both /quote
    and order creation resolve a line, so an item sold out at this branch is
    unsellable on both paths, not just greyed out in the menu.
    """
    result = PricingResult()

    # Buy-1-Get-1 is a cross-item offer: every line whose scoped promo is b1g1
    # is pooled together and settled once, after all lines are priced. Its scope
    # (whole store, a category, or a single item) is whatever the owner set on
    # the promo, exactly like the other promo types.
    b1g1_promo = None
    b1g1_lines: list[int] = []

    for raw in cart:
        item_id = int(raw.get("item_id"))
        qty = max(1, int(raw.get("quantity", 1)))
        if item_id not in items:
            items[item_id] = Item.get_by_id(item_id)
        item = items[item_id]
        if not item or not item.active:
            continue
        base, size = raw.get("base", ""), raw.get("size", "")
        variant_label = " · ".join(p for p in (base, size) if p)
        bm = overrides.get(item_id)
        if not item_on_sale(item, bm, branch):
            result.unavailable.append({
                "item_id": item_id, "base": base, "size": size, "name": item.name,
                "options": list(raw.get("options") or []),
                "variant_label": variant_label, "whole_item": True,
                "kind": "item", "label": item.name,
            })
            continue
        variant = _match_variant(item, base, size)
        unit_price, sellable_here = branch_price(item, variant, bm, branch) if variant else (0.0, False)
        if not sellable_here:
            result.unavailable.append({
                "item_id": item_id, "base": base, "size": size, "name": item.name,
                "options": list(raw.get("options") or []),
                "variant_label": variant_label, "whole_item": False,
                "kind": "item",
                "label": f"{item.name}{f' ({variant_label})' if variant_label else ''}",
            })
            continue

        # A custom wrap: the roti's price plus each ingredient's, and the recipe
        # written where every screen already shows a line's variant.
        options: list[str] = []
        label = variant.label()
        if item.builder:
            extra, names, options = price_options(raw.get("options"))
            unit_price += extra
            label = " · ".join(p for p in (variant.base, ", ".join(names)) if p)

        gross = unit_price * qty

        # Item-scoped promo wins over a category-scoped promo.
        promo = promos.get(("item", item_id)) or promos.get(("category", item.category_id))
        if promo and promo.ptype == "b1g1":
            # Eligible for the cross-item B1G1 pool; settled below, not per line.
            free_qty, line_discount, promo_label = 0, 0.0, ""
            b1g1_lines.append(len(result.lines))
            b1g1_promo = b1g1_promo or promo
        else:
            free_qty, line_discount, promo_label = _apply_item_promo(promo, unit_price, qty)
        line_total = gross - line_discount

        result.lines.append(PricedLine(
            item_id=item_id, name=item.name, variant_label=label,
            base=variant.base, size=variant.size, unit_price=unit_price,
            quantity=qty, free_quantity=free_qty, line_total=line_total,
            gross=gross, promo_label=promo_label, options=options,
        ))
        result.subtotal += gross
        result.promo_discount += line_discount

    if b1g1_lines:
        _apply_cart_b1g1(result, b1g1_promo, b1g1_lines)

    return result


def _price_topups(raw: list[dict], branch: Branch, main_id: int) -> tuple[list[PricedTopup], float, list[dict]]:
    """(priced add-ons, what they come to, the ones that are gone).

    A topup switched off or deleted while a ticket was open is reported the same
    way a sold-out item is, rather than dropped: staff promised the customer
    extra cheese, and a total that quietly shrinks by ₹20 looks like a bug at
    exactly the moment money changes hands.

    Each branch has its own add-on list, so one from another branch's counter
    is treated as not offered here.

    Duplicates of one topup are merged, so two taps of "Extra Cheese" bill as
    2 × rather than two identical lines nobody can tell apart.
    """
    wanted: dict[int, int] = {}
    for row in raw or []:
        tid = int(row.get("topup_id") or 0)
        if not tid:
            continue
        wanted[tid] = wanted.get(tid, 0) + max(1, int(row.get("quantity", 1)))

    priced: list[PricedTopup] = []
    gone: list[dict] = []
    total = 0.0
    for tid, qty in wanted.items():
        topup = Topup.get_by_id(tid)
        if not topup or not topup.active or not topup.belongs_to(branch.key.id(), main_id):
            gone.append({
                "kind": "topup", "topup_id": tid,
                "name": topup.name if topup else "Add-on",
                "label": topup.name if topup else "An add-on that is no longer offered",
            })
            continue
        billed_qty, amount = topup.charge_for(qty)
        priced.append(PricedTopup(
            topup_id=tid, name=topup.name, unit_price=float(topup.price),
            quantity=billed_qty, per_quantity=topup.charges_per_quantity(),
            line_total=round(amount, 2),
        ))
        total += amount
    priced.sort(key=lambda t: t.name.lower())
    return priced, total, gone


def _resolve_coupon(code: str, cart_value: float, customer_phone: str,
                    branch: Branch) -> tuple[Coupon | None, str]:
    """(usable coupon, reason it is not) for a code the customer typed.

    Everything here is checked before any coupon-gated promo is merged in, so a
    code that fails still leaves the cart priced exactly as it was.
    """
    coupon = Coupon.by_code(code)
    if not coupon:
        return None, "Coupon not found."
    ok, reason = coupon.is_valid_now()
    if not ok:
        return None, reason
    if not coupon.valid_at(branch.key.id()):
        return None, f"This code is not valid at {branch.name}."
    # A scratch-card code is minted for one phone number. Checked here, in the
    # one module both /quote and order creation price through, so a won code
    # cannot be passed to a friend on either path.
    if coupon.bound_phone and _digits(customer_phone)[-10:] != coupon.bound_phone:
        return None, ("This reward code only works for the phone number that won it — "
                      "enter that number at checkout.")
    if cart_value < coupon.min_order:
        return None, f"Add ₹{coupon.min_order - cart_value:.0f} more to use this coupon."
    return coupon, ""


def _coupon_discount(coupon: Coupon, cart_value: float) -> float:
    """What the code itself takes off. A "promo" code takes off nothing: its
    whole effect is the promos it unlocked, already priced into the lines."""
    if coupon.ctype == "percent":
        disc = cart_value * (coupon.value / 100.0)
        return min(disc, coupon.max_discount) if coupon.max_discount else disc
    if coupon.ctype == "flat":
        return min(coupon.value, cart_value)
    return 0.0


def price_cart(cart: list[dict], order_type: str, coupon_code: str = "",
               delivery_area_id: int = 0, customer_phone: str = "",
               topups: list[dict] | None = None,
               branch: Branch | None = None) -> PricingResult:
    """Price a cart at one branch. No branch means Main."""
    branch = branch or Branch.main()
    main_id = branch.key.id() if branch.is_main else Branch.main().key.id()
    auto_promos, gated_promos = _load_active_promos(branch.key.id())
    items: dict[int, Item | None] = {}
    overrides = menu_overrides(branch, [raw.get("item_id") for raw in cart])

    # First pass: the cart as anyone gets it, with no coupon in hand.
    result = _price_lines(cart, auto_promos, items, overrides, branch)
    after_promo = result.subtotal - result.promo_discount

    coupon = None
    if coupon_code:
        code = coupon_code.upper().strip()
        coupon, error = _resolve_coupon(code, after_promo, customer_phone, branch)
        if not coupon:
            result.coupon_error = error
        else:
            # The code holds up. Merge in the promos it unlocks and re-price, so
            # the coupon's own percent/flat cut is taken off the discounted
            # cart rather than the full one. The minimum-order test above ran on
            # the pre-unlock value on purpose: unlocking an offer must not drop
            # the cart under the minimum that just qualified it.
            unlocked = [gated_promos[pid] for pid in (coupon.promo_ids or []) if pid in gated_promos]
            if unlocked:
                merged = dict(auto_promos)
                merged.update(_index_promos(unlocked))
                result = _price_lines(cart, merged, items, overrides, branch)
                after_promo = result.subtotal - result.promo_discount
                result.coupon_promos = list(dict.fromkeys(p.display_label() for p in unlocked))
            result.coupon_code = code
            result.coupon_discount = _coupon_discount(coupon, after_promo)

    # Add-ons, priced after the coupon has been settled and never fed into it.
    # They join the bill as their own amount: no promo discounts one, and the
    # coupon's percentage is taken off the food, which is what the offer says.
    result.topups, result.topups_total, gone = _price_topups(topups or [], branch, main_id)
    result.unavailable.extend(gone)

    # Delivery fee comes from the customer-selected area. A delivery order
    # without a valid, active area is flagged so callers can require one. The
    # area must be this branch's own: otherwise a customer could post another
    # branch's cheaper "Near" id and be delivered to at its fee.
    if order_type == "delivery":
        area = DeliveryArea.get_by_id(int(delivery_area_id)) if delivery_area_id else None
        if area and area.active and area.belongs_to(branch.key.id(), main_id):
            result.delivery_fee = float(area.fee)
            result.delivery_area_id = area.key.id()
            result.delivery_area_name = area.name
        else:
            result.delivery_area_required = True

    result.total = (after_promo - result.coupon_discount
                    + result.topups_total + result.delivery_fee)
    return result
