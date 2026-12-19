"""Owner reports: what sold, who came back, and earning against expense.

Two screens share this router (frontend/staff/reports.html):

- **Sales report**: best sellers among shawarmas and among bowls, repeat
  customers (how many, and the rupees they spent), millet vs whole wheat
  rotis, all over a date range the owner picks.
- **Earning & expense**: sales per day (the page groups them into weeks and
  months), the best and worst day, the expense ledger the owner types in, and
  a downloadable sheet laid out like the owner's paper notebook.

Owner only. Everything is per branch, or across all branches when the owner's
picker says so; expenses are written against one branch.
"""
from collections import defaultdict
from datetime import date, datetime
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from ..deps import require_owner
from ..models import Branch, Order
from ..models.expense import Expense
from ..services.branches import in_scope, scope, write_branch
from ..services.phones import norm_phone
from ..services.sales import (
    SCAN_CAP, ItemKinds, day_range, each_day, orders_between, tally, utc_window,
)

router = APIRouter(prefix="/api/admin/reports", tags=["admin-reports"])

# A pie with more slices than this is unreadable; the rest fold into "Other".
TOP_N = 6


def _top(items: list[dict], kind: str) -> list[dict]:
    rows = sorted((r for r in items if r["kind"] == kind),
                  key=lambda r: (-r["quantity"], -r["sales"], r["name"]))
    if len(rows) <= TOP_N:
        return rows
    head, tail = rows[:TOP_N - 1], rows[TOP_N - 1:]
    other = {"name": f"Other ({len(tail)})", "kind": kind, "other": True,
             "quantity": sum(r["quantity"] for r in tail),
             "sales": round(sum(r["sales"] for r in tail), 2)}
    return head + [other]


def _repeat(orders, start: date, scope_id) -> dict:
    """Customers in the range who have ordered at least twice, counting their
    orders from before the range too: someone back today after a visit last
    month is a repeat customer today."""
    in_range: dict[str, dict] = {}
    for o in orders:
        phone = norm_phone(o.customer.phone if o.customer else "")
        if not phone:
            continue
        rec = in_range.setdefault(phone, {"orders": 0, "spend": 0.0})
        rec["orders"] += 1
        rec["spend"] += o.total or 0.0

    if in_range:
        before, _ = utc_window(start, start)
        main_id = Branch.main().key.id()
        seen = 0
        for o in Order.query(Order.created_at < before).order(-Order.created_at):
            if seen >= SCAN_CAP:
                break
            seen += 1
            if o.status == "cancelled" or not in_scope(o, scope_id, main_id):
                continue
            phone = norm_phone(o.customer.phone if o.customer else "")
            if phone in in_range:
                in_range[phone]["orders"] += 1

    repeat = [r for r in in_range.values() if r["orders"] >= 2]
    total = sum(o.total or 0.0 for o in orders)
    amount = sum(r["spend"] for r in repeat)
    return {
        "customers": len(in_range),
        "repeat_customers": len(repeat),
        "repeat_amount": round(amount, 2),
        "repeat_share": round(amount / total * 100, 1) if total else 0.0,
    }


def _days(start: date, end: date, by_day: dict) -> list[dict]:
    """Every day in the range, including the ones with no orders: a chart that
    skips a closed Monday makes Tuesday look like Monday."""
    out = []
    for d in each_day(start, end):
        r = by_day.get(d.isoformat()) or {"orders": 0, "sales": 0.0, "shawarma": 0,
                                          "bowl": 0, "millet": 0, "wheat": 0}
        out.append({"day": d.isoformat(), **r})
    return out


def _best_worst(days: list[dict]) -> tuple[dict | None, dict | None]:
    """Highest and lowest takings among days that had any sale at all; a day
    the shop was shut is not its worst day."""
    open_days = [d for d in days if d["orders"]]
    if not open_days:
        return None, None
    best = max(open_days, key=lambda d: (d["sales"], d["day"]))
    worst = min(open_days, key=lambda d: (d["sales"], d["day"]))
    return ({"day": best["day"], "sales": best["sales"]},
            {"day": worst["day"], "sales": worst["sales"]})


def _expenses(start: date, end: date, scope_id) -> list[Expense]:
    main_id = Branch.main().key.id()
    rows = Expense.query(Expense.day >= start, Expense.day <= end).fetch(5000)
    if scope_id is not None:
        rows = [e for e in rows if (e.branch_id or main_id) == scope_id]
    rows.sort(key=lambda e: (e.day, e.created_at or datetime.min))
    return rows


@router.get("/summary")
def summary(_owner=Depends(require_owner), frm: str | None = None, to: str | None = None,
            branch: str = ""):
    """Everything both report screens draw, from one scan of the range."""
    start, end = day_range(frm, to)
    scope_id = scope(_owner, branch)
    orders, truncated = orders_between(start, end, scope_id)
    t = tally(orders, ItemKinds())
    days = _days(start, end, t["by_day"])
    best, worst = _best_worst(days)

    exp_by_day: dict[str, float] = defaultdict(float)
    for e in _expenses(start, end, scope_id):
        exp_by_day[e.day.isoformat()] += e.amount
    for d in days:
        d["expense"] = round(exp_by_day.get(d["day"], 0.0), 2)
    expense_total = round(sum(exp_by_day.values()), 2)

    return {
        "from": start.isoformat(), "to": end.isoformat(),
        "totals": {**t["total"], "expense": expense_total,
                   "difference": round(t["total"]["sales"] - expense_total, 2)},
        "days": days,
        "best_day": best, "worst_day": worst,
        "top_shawarma": _top(t["items"], "shawarma"),
        "top_bowl": _top(t["items"], "bowl"),
        "repeat": _repeat(orders, start, scope_id),
        "roti": {"millet": t["total"]["millet"], "wheat": t["total"]["wheat"]},
        "truncated": truncated,
    }


# ------------------------------------------------------------- expenses ---

class ExpensePayload(BaseModel):
    day: date
    item: str = Field(min_length=1, max_length=80)
    amount: float = Field(gt=0, le=10_000_000)
    note: str = Field(default="", max_length=120)


@router.get("/expenses")
def list_expenses(_owner=Depends(require_owner), frm: str | None = None, to: str | None = None,
                  branch: str = ""):
    start, end = day_range(frm, to)
    rows = _expenses(start, end, scope(_owner, branch))
    # Names used before, most used first, so the add form can offer them.
    counts: dict[str, int] = defaultdict(int)
    for e in Expense.query().fetch(2000, projection=[Expense.item]):
        counts[e.item.strip()] += 1
    names = sorted(counts, key=lambda n: (-counts[n], n.lower()))[:40]
    return {"expenses": [e.to_dict() for e in reversed(rows)], "names": names,
            "total": round(sum(e.amount for e in rows), 2)}


@router.post("/expenses", status_code=status.HTTP_201_CREATED)
def add_expense(body: ExpensePayload, _owner=Depends(require_owner), branch: str = ""):
    b = write_branch(_owner, branch)
    e = Expense(day=body.day, item=body.item.strip(), amount=round(body.amount, 2),
                note=body.note.strip(), branch_id=b.key.id(), created_by=_owner.email)
    e.put()
    return e.to_dict()


def _own_expense(expense_id: int) -> Expense:
    e = Expense.get_by_id(expense_id)
    if not e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Expense not found.")
    return e


@router.put("/expenses/{expense_id}")
def edit_expense(expense_id: int, body: ExpensePayload, _owner=Depends(require_owner)):
    e = _own_expense(expense_id)
    e.day, e.item, e.amount, e.note = body.day, body.item.strip(), round(body.amount, 2), body.note.strip()
    e.put()
    return e.to_dict()


@router.delete("/expenses/{expense_id}")
def delete_expense(expense_id: int, _owner=Depends(require_owner)):
    _own_expense(expense_id).key.delete()
    return {"ok": True}


# ---------------------------------------------------------------- sheet ---

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/sheet.xlsx")
def sheet(_owner=Depends(require_owner), frm: str | None = None, to: str | None = None,
          branch: str = ""):
    """The owner's notebook as a spreadsheet: one row per day.

    Date | What was bought | Total expense | Total sales | Difference |
    Shawarma | Bowl | Millet | Wheat — the same columns as the paper ledger,
    with a totals row at the bottom.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    start, end = day_range(frm, to)
    scope_id = scope(_owner, branch)
    orders, _ = orders_between(start, end, scope_id)
    t = tally(orders, ItemKinds())
    days = _days(start, end, t["by_day"])
    bought: dict[str, list[Expense]] = defaultdict(list)
    for e in _expenses(start, end, scope_id):
        bought[e.day.isoformat()].append(e)

    label = "All branches"
    if scope_id is not None:
        b = Branch.get_by_id(scope_id)
        label = b.name if b else "Main"

    wb = Workbook()
    ws = wb.active
    ws.title = "Earning & Expense"
    blue = PatternFill("solid", fgColor="264F9E")
    pale = PatternFill("solid", fgColor="E8EEFA")
    thin = Side(style="thin", color="C9D4E8")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws.append([f"Shiv Paneer Shawarma — {label}"])
    ws.append([f"Earning & expense, {start.strftime('%d %b %Y')} to {end.strftime('%d %b %Y')}"])
    ws["A1"].font = Font(bold=True, size=14, color="264F9E")
    ws["A2"].font = Font(italic=True, color="4A5878")
    ws.append([])
    head = ["Date", "Expense items", "Total expense (₹)", "Total sales (₹)", "Difference (₹)",
            "Shawarma", "Bowl", "Millet", "Wheat"]
    ws.append(head)
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = blue
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = box

    first = 5
    for d in days:
        exp = bought.get(d["day"], [])
        spent = round(sum(e.amount for e in exp), 2)
        items = ", ".join(f"{e.item} ₹{e.amount:g}" + (f" ({e.note})" if e.note else "") for e in exp)
        ws.append([datetime.strptime(d["day"], "%Y-%m-%d").date(), items, spent, d["sales"],
                   None, d["shawarma"], d["bowl"], d["millet"], d["wheat"]])
        r = ws.max_row
        ws.cell(r, 5, f"=D{r}-C{r}")
    last = ws.max_row

    ws.append(["Total", "", f"=SUM(C{first}:C{last})", f"=SUM(D{first}:D{last})",
               f"=SUM(E{first}:E{last})", f"=SUM(F{first}:F{last})", f"=SUM(G{first}:G{last})",
               f"=SUM(H{first}:H{last})", f"=SUM(I{first}:I{last})"])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
        c.fill = pale

    for row in ws.iter_rows(min_row=first, max_row=ws.max_row):
        for c in row:
            c.border = box
            if c.column == 1 and isinstance(c.value, date):
                c.number_format = "DD-MM-YYYY"
            if c.column in (3, 4, 5):
                c.number_format = "#,##0.00"
            if c.column == 2:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    for col, w in zip("ABCDEFGHI", (12, 46, 16, 16, 16, 10, 8, 8, 8)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"

    buf = BytesIO()
    wb.save(buf)
    name = f"earning-expense-{start.isoformat()}-to-{end.isoformat()}.xlsx"
    return Response(buf.getvalue(), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
