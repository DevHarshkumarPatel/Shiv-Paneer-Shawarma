"""The owner's changes to the Make Your Own Shawarma ingredient list.

The built-in list (services/builder.py GROUPS) is the starting point; this one
row holds only what the owner changed on top of it: a price, a name, an
ingredient switched off, a group's "up to N", and ingredients they added.
Kept as changes rather than a full copy so a built-in ingredient added in code
later still appears without anyone re-saving the screen.

One list for every branch, like item names. (The roti's price is the menu
item's, and that is per branch already.)
"""
from google.cloud import ndb

ROW_ID = "main"


class BuilderConfig(ndb.Model):
    # {"groups": {gid: {"max": n}},
    #  "options": {option_id: {"label": str, "price": float, "active": bool}},
    #  "custom": [{"id", "group", "label", "price", "color", "active"}]}
    data = ndb.JsonProperty(default={})
    updated_by = ndb.StringProperty(default="")
    updated_at = ndb.DateTimeProperty(auto_now=True)

    @classmethod
    def load(cls) -> dict:
        row = cls.get_by_id(ROW_ID)
        d = dict(row.data or {}) if row else {}
        d.setdefault("groups", {})
        d.setdefault("options", {})
        d.setdefault("custom", [])
        return d
