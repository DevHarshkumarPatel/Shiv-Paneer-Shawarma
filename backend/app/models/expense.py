"""Expenses: what the shop spent, day by day.

The owner keeps a paper ledger: each day, what was bought ("2300 paneer,
150 mayo") against what was sold. This is that ledger's left-hand page. The
sales side is never typed in; it is read from the orders (services/sales.py).

One row per thing bought, not one row per day, so a day's list can be added to
as the shopping happens and a single wrong amount can be fixed on its own.
Expenses belong to a branch, like the orders they are set against.
"""
from google.cloud import ndb


class Expense(ndb.Model):
    day = ndb.DateProperty(required=True)            # IST calendar day it belongs to
    item = ndb.StringProperty(required=True)         # e.g. "Paneer", "Mayo", "Gas"
    amount = ndb.FloatProperty(required=True)        # rupees
    note = ndb.StringProperty(default="")            # e.g. "5 kg"
    branch_id = ndb.IntegerProperty()                # None = Main, like every pre-branch row
    created_by = ndb.StringProperty(default="")
    created_at = ndb.DateTimeProperty(auto_now_add=True)
    updated_at = ndb.DateTimeProperty(auto_now=True)

    def to_dict(self) -> dict:
        return {
            "id": self.key.id(),
            "day": self.day.isoformat(),
            "item": self.item,
            "amount": self.amount,
            "note": self.note,
            "branch_id": self.branch_id,
            "created_by": self.created_by,
        }
