"""Make Your Own Shawarma: the ingredient list and how a custom wrap is priced.

A custom wrap is sold as a real menu Item ("Make Your Own Shawarma", flagged
`builder`), so everything a menu item gets it gets too: the owner's base price
per roti (editable in Menu & Offers like any item), per-branch price and stock,
sold-out, and the Shawarma category's Buy 1 Get 1. On top of that base price,
each ingredient the customer picks adds its own price from GROUPS below.

The recipe travels on the order line itself: the server writes it into the
line's `variant_label` ("Millets · Peri Peri Paneer, Onion, Mayo") and keeps the
ids in `options`. Every screen that already shows a line's variant (orders
board, kitchen ticket, bill, track page) therefore shows the recipe with no
change of its own.

Prices here are starting placeholders (Dec 2026, owner to confirm). The
client never sends a price: it sends ingredient ids, and the price is looked
up here, so a tampered cart cannot make extra cheese free.
"""
from fastapi import HTTPException, status

from ..models import Category, Item, Variant

ITEM_NAME = "Make Your Own Shawarma"
BASE_PRICE = 99.0
ROTIS = ("Whole Wheat", "Millets")

# Each group: id, title, how many may be picked, and the options with their
# price in rupees and the colour the builder page draws them in.
GROUPS = [
    {"id": "paneer", "title": "Paneer", "min": 1, "max": 1, "options": [
        {"id": "paneer-classic", "label": "Classic Paneer", "price": 0, "color": "#f4e6c4"},
        {"id": "paneer-tandoori", "label": "Tandoori Paneer", "price": 20, "color": "#e0813c"},
        {"id": "paneer-peri", "label": "Peri Peri Paneer", "price": 20, "color": "#d9532c"},
        {"id": "paneer-double", "label": "Double Paneer", "price": 40, "color": "#f7ecd2"},
    ]},
    {"id": "veggies", "title": "Veggies", "min": 0, "max": 5, "options": [
        {"id": "veg-onion", "label": "Onion", "price": 0, "color": "#c77dba"},
        {"id": "veg-capsicum", "label": "Capsicum", "price": 0, "color": "#3fa34d"},
        {"id": "veg-cabbage", "label": "Cabbage", "price": 0, "color": "#b9dc8a"},
        {"id": "veg-tomato", "label": "Tomato", "price": 0, "color": "#e53935"},
        {"id": "veg-lettuce", "label": "Lettuce", "price": 0, "color": "#7cc04a"},
        {"id": "veg-jalapeno", "label": "Jalapeño", "price": 10, "color": "#2e7d32"},
        {"id": "veg-corn", "label": "Sweet Corn", "price": 10, "color": "#f6c445"},
    ]},
    {"id": "sauces", "title": "Sauces", "min": 0, "max": 3, "options": [
        {"id": "sauce-mayo", "label": "Mayo", "price": 0, "color": "#fbf6e6"},
        {"id": "sauce-peri", "label": "Peri Peri Sauce", "price": 0, "color": "#e0442b"},
        {"id": "sauce-garlic", "label": "Chilli Garlic", "price": 0, "color": "#f08a3c"},
        {"id": "sauce-mint", "label": "Mint Chutney", "price": 0, "color": "#4caf50"},
        {"id": "sauce-tandoori", "label": "Tandoori Sauce", "price": 0, "color": "#c0502a"},
        {"id": "sauce-schezwan", "label": "Schezwan", "price": 10, "color": "#b71c1c"},
    ]},
    {"id": "cheese", "title": "Cheese", "min": 0, "max": 2, "options": [
        {"id": "cheese-grated", "label": "Grated Cheese", "price": 25, "color": "#ffd54f"},
        {"id": "cheese-slice", "label": "Cheese Slice", "price": 20, "color": "#ffca28"},
        {"id": "cheese-liquid", "label": "Liquid Cheese", "price": 30, "color": "#ffb300"},
    ]},
]

_BY_ID = {o["id"]: (g, o) for g in GROUPS for o in g["options"]}


def price_options(ids) -> tuple[float, list[str], list[str]]:
    """(extra price, labels in builder order, clean ids) for a recipe.

    Raises 400 for an unknown ingredient or a group over/under its limit:
    the builder page cannot produce either, so it is a stale or tampered cart.
    """
    ids = [str(i) for i in (ids or [])]
    seen: list[str] = []
    for i in ids:
        if i not in _BY_ID:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "That shawarma has an ingredient we no longer offer. Build it again.")
        if i not in seen:
            seen.append(i)
    extra, labels, clean = 0.0, [], []
    for g in GROUPS:
        picked = [o for o in g["options"] if o["id"] in seen]
        if len(picked) < g["min"]:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Pick your {g['title'].lower()} for the shawarma.")
        if len(picked) > g["max"]:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                f"At most {g['max']} {g['title'].lower()} on one shawarma.")
        for o in picked:
            extra += o["price"]
            labels.append(o["label"])
            clean.append(o["id"])
    return extra, labels, clean


def builder_item() -> Item:
    """The menu item custom wraps are sold as, created on first use.

    It goes into the first category whose name says "shawarma" (so Buy 1 Get 1
    and the shawarma counts apply), or the first category at all.
    """
    item = Item.query(Item.builder == True).get()  # noqa: E712
    if item:
        return item
    cats = sorted(Category.query(), key=lambda c: (c.sort_order, c.name))
    if not cats:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The menu is not set up yet.")
    cat = next((c for c in cats if "shawarma" in (c.name or "").lower()), cats[0])
    item = Item(
        category_id=cat.key.id(), name=ITEM_NAME, builder=True, veg=True,
        description="Pick your roti, paneer, veggies, sauces and cheese.",
        tags=list(ROTIS), sort_order=999,
        variants=[Variant(base=r, size="", price=BASE_PRICE) for r in ROTIS],
    )
    item.put()
    return item
