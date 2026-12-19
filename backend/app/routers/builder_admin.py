"""Owner screen for the Make Your Own Shawarma ingredients (Menu & Offers →
Make your own): prices, names, on/off, each group's "up to N", and the
owner's own extra ingredients. See services/builder.py for how these are laid
over the built-in list, and models/builder_config.py for what is stored.

The whole screen is saved in one go (PUT replaces the stored changes), which
is safe here because nothing else writes this row.
"""
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..deps import require_owner
from ..models import BuilderConfig
from ..models.builder_config import ROW_ID
from ..services import builder

router = APIRouter(prefix="/api/admin/builder", tags=["admin-builder"])

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class OptionEdit(BaseModel):
    id: str = Field(default="", max_length=40)      # blank = a new ingredient
    group: str
    label: str = Field(min_length=1, max_length=40)
    price: float = Field(ge=0, le=1000)
    active: bool = True
    color: str = "#cccccc"


class GroupEdit(BaseModel):
    id: str
    max: int = Field(ge=1, le=builder.MAX_PICKS)


class BuilderPayload(BaseModel):
    groups: list[GroupEdit]
    options: list[OptionEdit] = Field(max_length=120)


def _view() -> dict:
    return {"groups": builder.effective_groups(), "defaults": builder.GROUPS,
            "max_picks": builder.MAX_PICKS}


@router.get("")
def get_config(_owner=Depends(require_owner)):
    return _view()


@router.put("")
def save_config(body: BuilderPayload, _owner=Depends(require_owner)):
    defaults = {o["id"]: o for g in builder.GROUPS for o in g["options"]}
    default_group = {g["id"]: g for g in builder.GROUPS}
    old_custom = {c["id"] for c in BuilderConfig.load()["custom"]}

    data = {"groups": {}, "options": {}, "custom": []}
    for g in body.groups:
        if g.id not in default_group:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown group {g.id}.")
        if g.max != default_group[g.id]["max"]:
            data["groups"][g.id] = {"max": g.max}

    seen = set()
    names = set()
    for o in body.options:
        if o.group not in default_group:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown group {o.group}.")
        label = o.label.strip()
        # Two "Honey Chilli" buttons on the builder would be one too many.
        if (o.group, label.lower()) in names:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                f"{label} is listed twice under {default_group[o.group]['title']}.")
        names.add((o.group, label.lower()))
        if o.id in defaults:
            d = defaults[o.id]
            if d["id"] in seen:
                continue
            seen.add(d["id"])
            change = {}
            if label != d["label"]:
                change["label"] = label
            if round(o.price, 2) != d["price"]:
                change["price"] = round(o.price, 2)
            if not o.active:
                change["active"] = False
            if change:
                data["options"][o.id] = change
            continue
        # The owner's own ingredient: keep its id if it already had one (old
        # orders and saved carts refer to it), else mint one.
        oid = o.id if o.id in old_custom else f"own-{o.group}-{secrets.token_hex(3)}"
        if oid in seen:
            continue
        seen.add(oid)
        if not HEX.match(o.color):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Pick a colour for {label}.")
        data["custom"].append({"id": oid, "group": o.group, "label": label,
                               "price": round(o.price, 2), "color": o.color.lower(),
                               "active": o.active})

    # A required group with nothing switched on would make every custom
    # shawarma impossible to order.
    eff = builder.effective_groups(data)
    for g in eff:
        if g["min"] and not any(o["available"] for o in g["options"]):
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                f"Keep at least one {g['title'].lower()} switched on — every shawarma needs one.")

    BuilderConfig(id=ROW_ID, data=data, updated_by=_owner.email).put()
    return _view()
