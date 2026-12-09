from pydantic import BaseModel, Field, PlainSerializer
from typing import Optional, List, Annotated
from datetime import datetime, timezone

def _serialize_utc_datetime(dt: datetime) -> str:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

UtcDatetime = Annotated[datetime, PlainSerializer(_serialize_utc_datetime, return_type=str)]

# --- USER SCHEMAS ---
class UserCreate(BaseModel):
    email: str
    password: str
    display_name: str

# NEU: Für das Profil-Update
class UserUpdate(BaseModel):
    display_name: str
    settings_push_async_events: Optional[bool] = None
    settings_push_new_items: Optional[bool] = None
    settings_push_completed_items: Optional[bool] = None
    settings_push_cleared_items: Optional[bool] = None
    settings_push_shopping_started: Optional[bool] = None
    settings_push_shopping_done: Optional[bool] = None
    settings_push_members: Optional[bool] = None
    settings_push_quiet_hours: Optional[bool] = None
    settings_push_quiet_start: Optional[str] = None
    settings_push_quiet_end: Optional[str] = None
    settings_sound_enabled: Optional[bool] = None
    settings_vibration_enabled: Optional[bool] = None
    settings_push_admin_pending_users: Optional[bool] = None
    keep_screen_awake: Optional[bool] = None
    haptic_feedback_enabled: Optional[bool] = None
    show_restock_suggestions: Optional[bool] = None
    show_price_estimate: Optional[bool] = None
    include_deposit_in_estimate: Optional[bool] = None
    route_learning_enabled: Optional[bool] = None

# NEU: Für die Passwort-Änderung
class PasswordUpdate(BaseModel):
    old_password: str
    new_password: str

class DeleteAccountRequest(BaseModel):
    current_password: str

class UserResponse(BaseModel):
    id: str
    email: str
    display_name: str
    is_admin: Optional[bool] = False
    status: str
    settings_push_async_events: Optional[bool] = True
    settings_push_new_items: Optional[bool] = True
    settings_push_completed_items: Optional[bool] = True
    settings_push_cleared_items: Optional[bool] = True
    settings_push_shopping_started: Optional[bool] = True
    settings_push_shopping_done: Optional[bool] = False
    settings_push_members: Optional[bool] = True
    settings_push_quiet_hours: Optional[bool] = False
    settings_push_quiet_start: Optional[str] = "22:00"
    settings_push_quiet_end: Optional[str] = "07:00"
    settings_sound_enabled: Optional[bool] = True
    settings_vibration_enabled: Optional[bool] = True
    settings_push_admin_pending_users: Optional[bool] = False
    keep_screen_awake: Optional[bool] = False
    haptic_feedback_enabled: Optional[bool] = True
    show_restock_suggestions: Optional[bool] = True
    show_price_estimate: Optional[bool] = True
    include_deposit_in_estimate: Optional[bool] = True
    route_learning_enabled: Optional[bool] = False

    class Config:
        from_attributes = True

class UserPublicResponse(BaseModel):
    id: str
    display_name: str

    class Config:
        from_attributes = True

class NotificationResponse(BaseModel):
    id: str
    title: str
    body: str
    action_url: Optional[str] = None
    event_type: Optional[str] = "general"
    list_id: Optional[str] = None
    suggestion_id: Optional[str] = None
    is_read: bool
    created_at: UtcDatetime
    
    class Config:
        from_attributes = True

class NotificationDetailResponse(BaseModel):
    notification_id: str
    title: str
    body: str
    event_type: str = "general"
    list_id: Optional[str] = None
    suggestion_id: Optional[str] = None
    deep_link_path: str = "/"
    created_at: UtcDatetime

class PushSubscriptionCreate(BaseModel):
    endpoint: str
    p256dh: str
    auth: str

class FcmTokenRegisterRequest(BaseModel):
    token: str
    platform: Optional[str] = "android"

class LoginRequest(BaseModel):
    email: str
    password: str

# --- ITEM SCHEMAS ---
class ItemBase(BaseModel):
    name: str
    category: Optional[str] = "Sonstiges & Saison"
    quantity: float = 1.0
    unit: Optional[str] = "Stk"
    note: Optional[str] = None
    tags: Optional[str] = None

class ItemCreate(ItemBase):
    id: Optional[str] = None
    taxonomy_id: Optional[str] = None
    scanned_barcode: Optional[str] = None

class ItemUpdate(BaseModel):
    name: Optional[str] = None
    unit: Optional[str] = None
    status: Optional[str] = None
    quantity: Optional[float] = None
    note: Optional[str] = None
    category: Optional[str] = None
    tags: Optional[str] = None
    scanned_barcode: Optional[str] = None
    checked_at: Optional[str] = None
    touch_added_at: Optional[bool] = None

class ItemResponse(ItemBase):
    id: str
    list_id: str
    status: str
    scanned_barcode: Optional[str] = None
    created_at: Optional[UtcDatetime] = None
    added_at: Optional[UtcDatetime] = None
    updated_at: Optional[datetime] = None
    is_deleted: Optional[bool] = False
    
    class Config:
        from_attributes = True

# --- SYNC SCHEMAS ---
class ClientMutation(BaseModel):
    id: Optional[str] = None
    action: str  # 'ADD_ITEM', 'UPDATE_ITEM', 'DELETE_ITEM', 'TOGGLE_STATUS', 'CLEAR_COMPLETED'
    item_id: Optional[str] = None
    payload: Optional[dict] = None
    client_timestamp: Optional[str] = None

class ListSyncRequest(BaseModel):
    last_synced_at: Optional[str] = None
    mutations: List[ClientMutation] = []

class ListSyncResponse(BaseModel):
    server_time: str
    processed_count: int
    items: List[ItemResponse]
    deleted_item_ids: List[str] = []

# --- LIST SCHEMAS ---
class ListBase(BaseModel):
    name: str
    icon_name: Optional[str] = "mdi-cart"

class ListCreate(ListBase):
    store_preset: Optional[str] = None
    category_order: Optional[List[str]] = None

class ListResponse(ListBase):
    id: str
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by: str
    share_code: str
    readonly_token: Optional[str] = None
    readonly_enabled: Optional[bool] = False
    store_preset: Optional[str] = None
    category_order: Optional[List[str]] = None
    open_item_count: int = 0
    last_item_added_at: Optional[UtcDatetime] = None
    active_shoppers: List[dict] = []
    members: List[UserResponse] = []
    creator: Optional[UserResponse] = None
    items: List[ItemResponse] = []  # KORRIGIERT: List statt ListType
    
    class Config:
        from_attributes = True

# --- READONLY LINK SCHEMAS ---
class ReadonlyLinkToggleRequest(BaseModel):
    enabled: Optional[bool] = None

class ReadonlyLinkResponse(BaseModel):
    readonly_token: Optional[str] = None
    readonly_enabled: bool = False

# --- PUBLIC LIST SCHEMAS ---
class PublicItemResponse(BaseModel):
    id: str
    name: str
    category: Optional[str] = "Sonstiges & Saison"
    quantity: float = 1.0
    unit: Optional[str] = "Stk"
    note: Optional[str] = None
    status: str = "active"
    tags: Optional[str] = None

    class Config:
        from_attributes = True

class PublicListResponse(BaseModel):
    id: str
    name: str
    icon_name: Optional[str] = None
    category_order: Optional[str] = None
    created_at: datetime
    items: List[PublicItemResponse] = []

    class Config:
        from_attributes = True

# --- JOIN LIST SCHEMAS ---
class JoinListRequest(BaseModel):
    share_code: str

class IncomingJoinRequestResponse(BaseModel):
    id: str
    list_id: str
    list_name: str
    list_icon_name: Optional[str] = None
    user_id: str
    display_name: str
    email: Optional[str] = None
    created_at: UtcDatetime

    class Config:
        from_attributes = True

class KnownContactResponse(BaseModel):
    id: str
    display_name: str
    shared_list_count: int

class DirectGrantMemberRequest(BaseModel):
    user_id: str

# --- ACTIVITY LOG SCHEMAS ---
class ActivityLogResponse(BaseModel):
    id: str
    list_id: str
    user_id: Optional[str] = None
    action_type: str
    item_name: str
    created_at: UtcDatetime

    # Optional field for frontend display
    user_name: Optional[str] = None

    class Config:
        from_attributes = True

# --- INVITATION SCHEMAS ---
class InviteUserRequest(BaseModel):
    invitee_id: str

class ListInvitationResponse(BaseModel):
    id: str
    list_id: str
    inviter_id: str
    invitee_id: str
    status: str
    created_at: UtcDatetime

    # Optional fields for frontend display
    list_name: Optional[str] = None
    inviter_name: Optional[str] = None

    class Config:
        from_attributes = True

# --- RECIPE & BULK SCHEMAS ---
class RecipeParseRequest(BaseModel):
    url: str

class RecipeTextParseRequest(BaseModel):
    text: str
    title: Optional[str] = None

class RecipeIngredientParsed(BaseModel):
    id: Optional[str] = None
    name: str
    quantity: Optional[float] = None
    base_quantity: Optional[float] = None
    unit: Optional[str] = "Stk"
    display_quantity: Optional[str] = None
    display_amount: Optional[str] = None
    specification: Optional[str] = None
    recipe_quantity: Optional[float] = None
    recipe_unit: Optional[str] = None
    package_count_quantity: Optional[int] = 1
    recipe_measure_pill: Optional[str] = None
    tags: Optional[List[str]] = None
    category: str = "Sonstiges & Saison"
    icon: Optional[str] = None
    taxonomy_id: Optional[str] = None
    match_confidence: Optional[float] = 0.0
    is_pantry_staple: Optional[bool] = False
    is_staple: Optional[bool] = False
    is_alternative: Optional[bool] = False
    selected: bool = True
    original_lines: Optional[List[str]] = None
    was_merged: Optional[bool] = False
    raw: str = ""
    raw_line: Optional[str] = None
    original_name: Optional[str] = None
    matched: Optional[bool] = False

class RecipeParseResponse(BaseModel):
    title: str
    image: Optional[str] = None
    servings: float
    source: str
    source_type: Optional[str] = "web"
    url: str
    source_url: Optional[str] = None
    ingredients: List[RecipeIngredientParsed]
    raw_description: Optional[str] = None
    status: Optional[str] = "ok"
    failure_reason: Optional[str] = None

class BulkItemCreate(BaseModel):
    items: List[ItemCreate]
    recipe_title: Optional[str] = None

# --- LOYALTY CARD SCHEMAS ---
class LoyaltyCardCreate(BaseModel):
    code_value: str
    code_format: Optional[str] = "CODE_128"

class LoyaltyCardResponse(BaseModel):
    id: str
    user_id: str
    list_id: str
    code_value: str
    code_format: str
    created_at: UtcDatetime
    updated_at: UtcDatetime

    class Config:
        from_attributes = True

class PaybackCardUpsert(BaseModel):
    code_value: str
    code_format: Optional[str] = "EAN_13"

class PaybackCardResponse(BaseModel):
    id: str
    user_id: str
    code_value: str
    code_format: str
    created_at: UtcDatetime
    updated_at: UtcDatetime

    class Config:
        from_attributes = True

class PaybackCardWithLinksResponse(BaseModel):
    card: Optional[PaybackCardResponse] = None
    linked_list_ids: List[str] = []

class ListPaybackLinkUpdate(BaseModel):
    enabled: bool

# --- CONSUMPTION CYCLES & SUGGESTIONS SCHEMAS ---
class PurchaseEventResponse(BaseModel):
    id: str
    list_id: str
    article_key: str
    display_name: str
    category: str
    icon: Optional[str] = None
    purchased_date: str
    source_item_id: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True

class DueSuggestionResponse(BaseModel):
    article_key: str
    display_name: str
    category: str
    icon: Optional[str] = None
    median_cycle_days: int
    days_since_last_purchase: int
    urgency_score: float
    last_purchased_at: str
    cadence_text: str

class SnoozeRequest(BaseModel):
    article_key: str
    days: Optional[int] = None

# --- PERSONAL USER ITEM MAPPING SCHEMAS ---
class UserItemMappingUpsert(BaseModel):
    mapping_type: str  # "article" | "barcode"
    lookup_key: str
    preferred_name: str
    preferred_category: str = "Sonstiges & Saison"
    preferred_icon: Optional[str] = None
    linked_taxonomy_id: Optional[str] = None

class UserItemMappingSyncRequest(BaseModel):
    mappings: List[UserItemMappingUpsert]

class UserItemMappingResponse(BaseModel):
    id: str
    user_id: str
    mapping_type: str
    lookup_key: str
    preferred_name: str
    preferred_category: str
    preferred_icon: Optional[str] = None
    linked_taxonomy_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

# --- ITEM TRANSFER SCHEMAS (4.1) ---
class ItemTransferRequest(BaseModel):
    source_list_id: str
    target_list_id: str
    item_ids: List[str]
    target_status: Optional[str] = "active"

class ItemTransferResponse(BaseModel):
    status: str = "ok"
    moved_count: int = 0
    skipped_count: int = 0
    moved_ids: List[str] = []
    skipped_ids: List[str] = []
    target_items: List[ItemResponse] = []

# --- SHOPPING TEMPLATE SCHEMAS (3.4) ---
class TemplateItemInput(BaseModel):
    id: Optional[str] = None
    name: str
    quantity: float = 1.0
    unit: Optional[str] = "Stk"
    category: str = "Sonstiges & Saison"
    icon: Optional[str] = None
    taxonomy_id: Optional[str] = None
    variants: List[str] = []
    meta_tags: List[str] = []

class TemplateItemResponse(BaseModel):
    id: str
    name: str
    quantity: float
    unit: Optional[str] = "Stk"
    category: str
    icon: Optional[str] = None
    taxonomy_id: Optional[str] = None
    variants: List[str] = []
    meta_tags: List[str] = []

    class Config:
        from_attributes = True

class ShoppingTemplateUpsert(BaseModel):
    name: str
    items: List[TemplateItemInput]

class ShoppingTemplateResponse(BaseModel):
    id: str
    user_id: str
    name: str
    items: List[TemplateItemResponse] = []
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

# --- USER PRICE & CROWD MEDIAN SCHEMAS ---
class UserItemPriceUpsert(BaseModel):
    price_key_type: str  # "barcode" | "article"
    price_key: str
    pack_count: int = Field(default=1, ge=1, le=48)
    unit_price_eur: float
    is_bulk_variant: bool = False

class UserItemPriceDeleteKey(BaseModel):
    price_key_type: str
    price_key: str
    pack_count: int = Field(default=1, ge=1, le=48)

class UserItemPriceSyncRequest(BaseModel):
    upserts: List[UserItemPriceUpsert] = []
    deletes: List[UserItemPriceDeleteKey] = []

class UserItemPriceResponse(BaseModel):
    id: str
    price_key_type: str
    price_key: str
    pack_count: int = 1
    unit_price_eur: float
    is_bulk_variant: bool
    updated_at: datetime

    class Config:
        from_attributes = True

class CrowdPriceAggregateResponse(BaseModel):
    price_key_type: str
    price_key: str
    pack_count: int = 1
    median_price_eur: float
    contributor_count: int
    source: str
    computed_at: datetime

    class Config:
        from_attributes = True

class PriceSnapshotResponse(BaseModel):
    user_prices: List[UserItemPriceResponse] = []
    crowd_prices: List[CrowdPriceAggregateResponse] = []


# --- AISLE ORDER & ROUTE LEARNING SCHEMAS ---
class ListAisleOrderUpdate(BaseModel):
    category_order: Optional[List[str]] = None
    store_preset: Optional[str] = None
    reset_to_default: Optional[bool] = False


class RouteOptimizationSuggestionResponse(BaseModel):
    id: str
    suggestion_id: str
    list_id: str
    list_name: str
    store_preset: Optional[str] = None
    owner_user_id: str
    proposed_order: List[str]
    current_order_snapshot: List[str]
    sample_sessions_count: int
    status: str
    created_at: UtcDatetime
    resolved_at: Optional[UtcDatetime] = None

    class Config:
        from_attributes = True



