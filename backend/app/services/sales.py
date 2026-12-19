"""Sales counting shared by the owner's numbers screens.

The Customers page "today" tiles, the Reports page and the Earning & Expense
sheet all ask the same questions of the same orders — how much was taken, how
many shawarmas and bowls went out, how many on millet roti and how many on
whole wheat — so the answers are worked out here, once.

Like the customers screen, nothing is rolled up ahead of time: every number is
read from the orders themselves, so an edited or cancelled order is reflected
the moment it changes.

Days are IST calendar days. Orders store naive UTC, so an IST day is the UTC
window [day 00:00 IST, next day 00:00 IST).
"""
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import HTTPException, status

from ..models import Branch, Category, Item, Order
from .branches import in_scope

IST_OFFSET = timedelta(hours=5, minutes=30)

# Ceiling on orders read in one request, so one screen load can never turn into
# an unbounded datastore bill. Hitting it is reported back as `truncated`.
SCAN_CAP = 6000

# Longest range a report may ask for in one go.
MAX_DAYS = 400

CANCELLED = "cancelled"


# ------------------------------------------------------------------ dates ---

def ist_today() -> date:
    return (datetime.utcnow() + IST_OFFSET).date()


def ist_date(dt: datetime) -> date:
    return (dt + IST_OFFSET).date()


def parse_day(s: str | None, default: date) -> date:
    if not s:
        return default
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Dates must be YYYY-MM-DD.")


def day_range(frm: str | None, to: str | None, default_days: int = 30) -> tuple[date, date]:
    """Inclusive IST [from, to], validated. Defaults to the last `default_days`."""
    end = parse_day(to, ist_today())
    start = parse_day(frm, end - timedelta(days=default_days - 1))
    if start > end:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The start date is after the end date.")
    if (end - start).days + 1 > MAX_DAYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Pick at most {MAX_DAYS} days at a time.")
    return start, end


def utc_window(start: date, end: date) -> tuple[datetime, datetime]:
    """[start 00:00 IST, end+1 00:00 IST) as naive UTC."""
    s = datetime(start.year, start.month, start.day) - IST_OFFSET
    e = datetime(end.year, end.month, end.day) - IST_OFFSET + timedelta(days=1)
    return s, e


def each_day(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


# ----------------------------------------------------------------- orders ---

def orders_between(start: date, end: date, scope_id, *, include_cancelled=False):
    """Orders placed in the IST days [start, end] for one branch (or all).

    Returns (orders, truncated). Newest first.
    """
    s, e = utc_window(start, end)
    q = Order.query(Order.created_at >= s, Order.created_at < e).order(-Order.created_at)
    main_id = Branch.main().key.id()
    out, seen, truncated = [], 0, False
    for o in q:
        if seen >= SCAN_CAP:
            truncated = True
            break
        seen += 1
        if not in_scope(o, scope_id, main_id):
            continue
        if not include_cancelled and o.status == CANCELLED:
            continue
        out.append(o)
    return out, truncated


# ------------------------------------------------------------ what it was ---

class ItemKinds:
    """Which menu items are shawarmas and which are bowls.

    Read from the live menu by item id, so renaming an item does not move its
    past sales. A line whose item has since been deleted falls back to what the
    order itself says.

    The rule, in the owner's terms:
      - a **bowl** is anything in a category whose name says "bowl";
      - a **shawarma** is anything rolled in a roti — a line with a whole wheat
        or millet base — plus anything in a category whose name says
        "shawarma" (so a roti-less special there still counts).
    Kullads and anything else are neither, and only show up in the money.
    """

    def __init__(self):
        cats = {c.key.id(): (c.name or "") for c in Category.query()}
        self.cat_of: dict[int, str] = {}
        for it in Item.query():
            self.cat_of[it.key.id()] = cats.get(it.category_id, "")

    def category(self, line) -> str:
        return self.cat_of.get(line.item_id or 0, "")

    def kind(self, line) -> str:
        cat = self.category(line).lower()
        if "bowl" in cat or "bowl" in (line.name or "").lower():
            return "bowl"
        if roti(line) or "shawarma" in cat:
            return "shawarma"
        return "other"


def roti(line) -> str:
    """'millet', 'wheat' or '' from the line's base."""
    b = (line.base or line.variant_label or "").lower()
    if "millet" in b:
        return "millet"
    if "wheat" in b:
        return "wheat"
    return ""


def _blank_day() -> dict:
    return {"orders": 0, "sales": 0.0, "shawarma": 0, "bowl": 0, "millet": 0, "wheat": 0}


def tally(orders, kinds: ItemKinds) -> dict:
    """Totals plus per-day and per-item counts for a list of orders.

    Counts are of things handed over: a Buy-1-Get-1 free shawarma is still a
    shawarma made, and still a roti used.
    """
    total = _blank_day()
    by_day: dict[str, dict] = defaultdict(_blank_day)
    items: dict[str, dict] = {}
    for o in orders:
        day = ist_date(o.created_at).isoformat() if o.created_at else ""
        rows = (total, by_day[day])
        for r in rows:
            r["orders"] += 1
            r["sales"] += o.total or 0.0
        for line in o.items or []:
            qty = line.quantity or 0
            kind = kinds.kind(line)
            rt = roti(line)
            for r in rows:
                if kind in ("shawarma", "bowl"):
                    r[kind] += qty
                if rt:
                    r[rt] += qty
            rec = items.setdefault(line.name, {"name": line.name, "kind": kind, "quantity": 0, "sales": 0.0})
            rec["quantity"] += qty
            rec["sales"] += line.line_total or 0.0
    for r in [total, *by_day.values()]:
        r["sales"] = round(r["sales"], 2)
    for rec in items.values():
        rec["sales"] = round(rec["sales"], 2)
    return {"total": total, "by_day": dict(by_day), "items": list(items.values())}
