"""Pydantic request/response schemas."""
from pydantic import BaseModel, EmailStr, Field


# ---- Auth ----
class LoginRequest(BaseModel):
    email: EmailStr
    password: str


# ---- User provisioning (setup-key gated) ----
class UserCreate(BaseModel):
    name: str = ""
    email: EmailStr
    password: str = Field(min_length=6)
    role: str = "staff"          # owner | staff
    active: bool = True


class UserUpdate(BaseModel):
    name: str = ""
    role: str = "staff"
    active: bool = True


class PasswordUpdate(BaseModel):
    password: str = Field(min_length=6)


# ---- Cart / pricing ----
class CartLine(BaseModel):
    item_id: int
    base: str = ""
    size: str = ""
    quantity: int = Field(ge=1, default=1)
    # Ingredient ids, for a Make Your Own Shawarma line only (services/builder.py).
    options: list[str] = Field(default_factory=list, max_length=20)


class CartTopup(BaseModel):
    """One add-on on a ticket. `quantity` is ignored for a flat-charge topup —
    the server pins it to 1, because the price does not depend on it."""

    topup_id: int
    quantity: int = Field(ge=1, default=1)


class QuoteRequest(BaseModel):
    cart: list[CartLine]
    topups: list[CartTopup] = []
    order_type: str = "takeaway"   # dine_in | takeaway | delivery
    coupon_code: str = ""
    delivery_area_id: int = 0      # required (non-zero) for delivery orders
    # Needed to price a scratch-card code, which only its winner may redeem.
    phone: str = ""


# ---- Orders ----
class CustomerPayload(BaseModel):
    name: str = ""
    phone: str = ""
    address: str = ""
    lat: float | None = None
    lng: float | None = None


class CreateOrderRequest(BaseModel):
    cart: list[CartLine]
    order_type: str
    coupon_code: str = ""
    delivery_area_id: int = 0
    customer: CustomerPayload = CustomerPayload()
    payment_method: str = "cash"   # "upi" or "cash"
    upi_reference: str = ""
    notes: str = ""


class StaffOrderRequest(CreateOrderRequest):
    """An order a staff member or the owner takes at the counter or on a call.

    Same cart, coupons and offers as the customer's own checkout — the extra
    fields are the two things only someone standing at the till has: whether the
    money is already in hand, and the add-ons the customer asked for across the
    counter. Both are kept off `CreateOrderRequest` on purpose — a customer can
    never mark their own order paid, and topups are a counter feature, so the
    website cannot post one either.
    """

    payment_collected: bool = False
    topups: list[CartTopup] = []


class OrderEditRequest(StaffOrderRequest):
    """A correction to an order that has already been placed.

    Exactly the counter's own payload, because the edit screen *is* the counter
    screen with an order loaded into it — same cart, same coupon, same offers,
    priced by the same module. It is a separate name only so the two endpoints
    can drift apart later without one of them quietly changing the other.

    `payment_collected` reads both ways here: ticked marks the money in hand,
    unticked on an order that was marked paid takes that back. Both are logged.
    """


class StatusUpdateRequest(BaseModel):
    status: str


class VerifyPaymentRequest(BaseModel):
    status: str = "paid"   # paid | failed


# ---- Menu admin ----
class VariantPayload(BaseModel):
    base: str = ""
    size: str = ""
    price: float
    available: bool = True


class CategoryPayload(BaseModel):
    name: str
    slug: str = ""
    offer_badge: str = ""
    sort_order: int = 0
    active: bool = True


class SubcategoryPayload(BaseModel):
    category_id: int
    name: str
    slug: str = ""
    sort_order: int = 0
    active: bool = True


class ItemPayload(BaseModel):
    category_id: int
    subcategory_id: int = 0
    name: str
    description: str = ""
    image_url: str = ""
    veg: bool = True
    tags: list[str] = []
    variants: list[VariantPayload]
    active: bool = True
    available: bool = True
    sort_order: int = 0


class AvailabilityPayload(BaseModel):
    """Quick stock toggle, so flipping "sold out" does not require resending the
    whole item (and cannot accidentally overwrite prices while doing it).

    `variants` is positional against Item.variants when present; omit it to
    change only the item-level switch.
    """

    available: bool = True
    variants: list[bool] | None = None


class ReorderPayload(BaseModel):
    order: list[int] = []   # item ids in their new display order


class PromoPayload(BaseModel):
    scope: str                    # item | category
    target_id: int = 0            # legacy single target; optional now
    target_ids: list[int] = []    # one or more item/category ids the promo applies to
    ptype: str          # b2g1 | b1g1 | percent | flat
    value: float = 0.0
    label: str = ""
    description: str = ""        # blank means "use the derived copy"
    conditions: str = ""
    active: bool = True
    branch_ids: list[int] = []    # empty = every branch


class TopupPayload(BaseModel):
    """Owner CRUD for an add-on. `per_quantity` false means one flat charge
    however many are asked for."""

    name: str
    price: float = Field(ge=0, default=0.0)
    per_quantity: bool = True
    description: str = ""
    active: bool = True
    sort_order: int = 0


class DeliveryAreaPayload(BaseModel):
    name: str
    fee: float = Field(ge=0, default=0.0)
    active: bool = True
    sort_order: int = 0


# ---- Store settings ----
class SettingsPayload(BaseModel):
    """A partial update: only the switches present in the body are written.

    Every field is optional because these switches live on two different admin
    screens. When the payload replaced the whole row, saving the ordering switch
    from the Settings tab quietly reset the scratch options the owner had set on
    the Scratch tab.
    """

    ordering_enabled: bool | None = None
    promo_banners_enabled: bool | None = None
    scratch_enabled: bool | None = None
    scratch_repeat_batch: bool | None = None
    # These three are shop-wide (the Setting row), not per branch.
    require_customer_name: bool | None = None
    require_customer_phone: bool | None = None
    print_payment_qr: bool | None = None


# ---- Scratch cards ----
class ScratchPrizePayload(BaseModel):
    kind: str = "coupon"           # coupon | miss
    coupon_id: int = 0             # the owner coupon this prize hands out
    label: str = ""                # blank = derived from the coupon
    # How many of this card the batch holds — 40 of a batch of 100. The odds are
    # derived from this; there is nothing else to set.
    quantity: int = Field(ge=1, default=1)
    validity_days: int = Field(ge=1, default=7)
    active: bool = True
    sort_order: int = 0


class ScratchDrawRequest(BaseModel):
    phone: str


# ---- Reviews ----
class ReviewQuestionPayload(BaseModel):
    text: str
    help_text: str = ""
    qtype: str = "rating"           # rating | nps | single | multi | yes_no | short_text | long_text
    options: list[str] = []
    scale_max: int = Field(ge=2, le=10, default=5)
    required: bool = False
    active: bool = True
    sort_order: int = 0


class ReviewAnswerPayload(BaseModel):
    question_id: int
    score: int | None = None        # rating / nps / yes_no (1|0)
    text: str = ""
    choices: list[str] = []


class ReviewSubmitRequest(BaseModel):
    order_public_id: str = ""
    name: str = ""
    phone: str = ""
    answers: list[ReviewAnswerPayload] = []


class ReviewSettingsPayload(BaseModel):
    """Kept apart from SettingsPayload so the store switches and the review page
    copy can be saved independently — a PUT of one must never reset the other."""

    reviews_enabled: bool = True
    review_title: str = ""
    review_intro: str = ""
    review_thanks: str = ""
    review_google_url: str = ""


class CouponPayload(BaseModel):
    code: str
    ctype: str          # percent | flat | promo ("promo" = unlocks promos, no ₹ off)
    value: float
    min_order: float = 0.0
    max_discount: float = 0.0
    active: bool = True
    usage_limit: int = 0
    # Promos this code switches on. They stop applying by themselves the moment
    # a coupon claims them, and come back if every coupon lets go.
    promo_ids: list[int] = []
    branch_ids: list[int] = []    # empty = every branch


# ---- Branches ----
class BranchPayload(BaseModel):
    name: str
    slug: str = ""                 # blank = derived from the name
    code: str = ""                 # order-id prefix; required for every branch but Main
    address: str = ""
    phone: str = ""
    timings: str = ""
    map_url: str = ""
    upi_vpa: str = ""
    upi_payee_name: str = ""
    upi_pn: str = ""
    upi_merchant_code: str = ""
    upi_merchant_aid: str = ""
    ordering_enabled: bool = True
    menu_same_as_main: bool = True
    active: bool = True
    sort_order: int = 0


class BranchVariantPayload(BaseModel):
    base: str = ""
    size: str = ""
    price: float | None = Field(default=None, ge=0)   # None = the master price
    available: bool = True


class BranchMenuPayload(BaseModel):
    """One item's differences at one branch. Variants matching the master in
    both price and stock are dropped on save, so the row only ever holds what
    is actually different."""

    hidden: bool = False
    variants: list[BranchVariantPayload] = []


class BranchStaffCreate(BaseModel):
    name: str = ""
    email: EmailStr
    password: str = Field(min_length=6)


class BranchStaffUpdate(BaseModel):
    name: str = ""
    active: bool = True
    branch_id: int
