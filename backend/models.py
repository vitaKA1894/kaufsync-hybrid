from sqlalchemy import Column, String, Integer, Float, Text, ForeignKey, DateTime, Table, Boolean, and_, UniqueConstraint
import json
from categories import get_store_preset_order, normalize_category_order
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
import uuid
import secrets
import string
from database import Base

def generate_uuid():
    return str(uuid.uuid4())

def utc_now():
    return datetime.now(timezone.utc)

# Generiert einen 6-stelligen Code aus Großbuchstaben und Zahlen
def generate_share_code():
    return ''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))

# Zwischentabelle: Speichert, welcher User in welcher Liste Mitglied ist
list_members = Table(
    'list_members',
    Base.metadata,
    Column('user_id', String, ForeignKey('users.id'), primary_key=True),
    Column('list_id', String, ForeignKey('lists.id'), primary_key=True)
)

class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=generate_uuid)
    email = Column(String, unique=True, index=True)
    password_hash = Column(String)
    display_name = Column(String)
    is_admin = Column(Boolean, default=False)
    status = Column(String, default="pending") # 'pending', 'active', 'locked'
    settings_push_async_events = Column(Boolean, default=True)
    settings_push_new_items = Column(Boolean, default=True)
    settings_push_completed_items = Column(Boolean, default=True)
    settings_push_cleared_items = Column(Boolean, default=True)
    settings_push_shopping_started = Column(Boolean, default=True)
    settings_push_shopping_done = Column(Boolean, default=False)
    settings_push_members = Column(Boolean, default=True)
    settings_push_quiet_hours = Column(Boolean, default=False)
    settings_push_quiet_start = Column(String, default="22:00")
    settings_push_quiet_end = Column(String, default="07:00")
    settings_sound_enabled = Column(Boolean, default=True)
    settings_vibration_enabled = Column(Boolean, default=True)
    settings_push_admin_pending_users = Column(Boolean, default=False)
    keep_screen_awake = Column(Boolean, default=False)
    haptic_feedback_enabled = Column(Boolean, default=True)
    show_restock_suggestions = Column(Boolean, default=True)
    show_price_estimate = Column(Boolean, default=True)
    include_deposit_in_estimate = Column(Boolean, default=True)
    route_learning_enabled = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)

class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    token = Column(String, index=True)
    expires_at = Column(DateTime)
    is_used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)

class Notification(Base):
    __tablename__ = "notifications"
    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    title = Column(String)
    body = Column(String)
    action_url = Column(String, nullable=True)
    event_type = Column(String, default="general")
    list_id = Column(String, nullable=True, index=True)
    suggestion_id = Column(String, nullable=True, index=True)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)

class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    endpoint = Column(String)
    p256dh = Column(String)
    auth = Column(String)
    created_at = Column(DateTime, default=utc_now)

class FcmDeviceToken(Base):
    __tablename__ = "fcm_device_tokens"
    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    platform = Column(String, default="android", nullable=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

class List(Base):
    __tablename__ = "lists"
    id = Column(String, primary_key=True, default=generate_uuid)
    name = Column(String)
    icon_name = Column(String)
    created_at = Column(DateTime, default=utc_now)
    created_by = Column(String, ForeignKey("users.id"), index=True)
    share_code = Column(String, unique=True, index=True, default=generate_share_code)
    readonly_token = Column(String, unique=True, index=True, nullable=True)
    readonly_enabled = Column(Boolean, default=False)
    store_preset = Column(String, nullable=True)
    category_order_json = Column("category_order", Text, nullable=True)
    last_item_added_at = Column(DateTime, nullable=True)
    
    # Beziehungen
    items = relationship("Item", back_populates="shopping_list", primaryjoin="and_(List.id==Item.list_id, Item.is_deleted==False)", cascade="all, delete-orphan")
    members = relationship("User", secondary=list_members, backref="shared_lists")
    creator = relationship("User", foreign_keys=[created_by])

    @property
    def category_order(self):
        fallback = get_store_preset_order(self.store_preset, self.name)
        if not self.category_order_json:
            return fallback
        try:
            parsed = json.loads(self.category_order_json)
            if isinstance(parsed, list) and len(parsed) > 0:
                return normalize_category_order(parsed, fallback)
        except Exception:
            pass
        return fallback

    def set_category_order(self, order):
        fallback = get_store_preset_order(self.store_preset, self.name)
        normalized = normalize_category_order(order, fallback)
        self.category_order_json = json.dumps(normalized, ensure_ascii=False)
        return normalized

class ActivityLog(Base):
    __tablename__ = "activity_logs"
    id = Column(String, primary_key=True, default=generate_uuid)
    list_id = Column(String, ForeignKey("lists.id"), index=True)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    action_type = Column(String) # 'added', 'completed', 'deleted', 'reactivated', 'started'
    item_name = Column(String)
    created_at = Column(DateTime, default=utc_now)

    # Beziehungen
    list = relationship("List")
    user = relationship("User", foreign_keys=[user_id])

    @property
    def user_name(self) -> str:
        if hasattr(self, '_user_name') and self._user_name is not None:
            return self._user_name
        if self.user and self.user.display_name:
            return self.user.display_name
        return "Ehemaliges Mitglied" if self.user_id else "Unbekannt"

    @user_name.setter
    def user_name(self, value: str):
        self._user_name = value

class Item(Base):
    __tablename__ = "items"
    id = Column(String, primary_key=True, default=generate_uuid)
    list_id = Column(String, ForeignKey("lists.id"), index=True)
    name = Column(String)
    category = Column(String, nullable=True)
    quantity = Column(Integer, default=1)
    unit = Column(String, default="Stk")
    note = Column(String, nullable=True)
    status = Column(String, default="active")
    tags = Column(String, nullable=True)
    scanned_barcode = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    added_at = Column(DateTime, nullable=True, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    is_deleted = Column(Boolean, default=False)
    last_modified_by = Column(String, ForeignKey("users.id"), nullable=True)
    
    shopping_list = relationship("List", back_populates="items")

class ListInvitation(Base):
    __tablename__ = "list_invitations"
    id = Column(String, primary_key=True, default=generate_uuid)
    list_id = Column(String, ForeignKey("lists.id"), index=True)
    inviter_id = Column(String, ForeignKey("users.id"), index=True)
    invitee_id = Column(String, ForeignKey("users.id"), index=True)
    status = Column(String, default="pending") # "pending", "accepted", "declined"
    created_at = Column(DateTime, default=utc_now)

    # Beziehungen
    list = relationship("List")
    inviter = relationship("User", foreign_keys=[inviter_id])
    invitee = relationship("User", foreign_keys=[invitee_id])

class ListJoinRequest(Base):
    __tablename__ = "list_join_requests"
    id = Column(String, primary_key=True, default=generate_uuid)
    list_id = Column(String, ForeignKey("lists.id"), index=True)
    user_id = Column(String, ForeignKey("users.id"), index=True)
    status = Column(String, default="pending") # "pending", "approved", "rejected"
    created_at = Column(DateTime, default=utc_now)

    list = relationship("List")
    user = relationship("User")

class ListLoyaltyCard(Base):
    __tablename__ = "list_loyalty_cards"
    __table_args__ = (
        UniqueConstraint('user_id', 'list_id', name='uq_user_list_loyalty'),
    )

    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    list_id = Column(String, ForeignKey("lists.id", ondelete="CASCADE"), index=True, nullable=False)
    code_value = Column(String, nullable=False)
    code_format = Column(String, nullable=False, default="CODE_128") # EAN_13, EAN_8, CODE_128, CODE_39, UPC_A, ITF, QR_CODE
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", backref="loyalty_cards")
    shopping_list = relationship("List", backref="loyalty_cards")

class UserPaybackCard(Base):
    __tablename__ = "user_payback_cards"

    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False)
    code_value = Column(String, nullable=False)
    code_format = Column(String, nullable=False, default="EAN_13")
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

class ListPaybackLink(Base):
    __tablename__ = "list_payback_links"
    __table_args__ = (
        UniqueConstraint('user_id', 'list_id', name='uq_user_list_payback'),
    )

    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    list_id = Column(String, ForeignKey("lists.id", ondelete="CASCADE"), index=True, nullable=False)
    enabled = Column(Boolean, default=False, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

class PurchaseEvent(Base):
    __tablename__ = "purchase_events"
    id = Column(String, primary_key=True, default=generate_uuid)
    list_id = Column(String, ForeignKey("lists.id", ondelete="CASCADE"), index=True, nullable=False)
    article_key = Column(String, index=True, nullable=False)
    display_name = Column(String, nullable=False)
    category = Column(String, default="Sonstiges & Saison")
    icon = Column(String, nullable=True)
    purchased_date = Column(String, index=True, nullable=False)  # YYYY-MM-DD
    source_item_id = Column(String, nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now)

    shopping_list = relationship("List", backref="purchase_events")

class SuggestionSnooze(Base):
    __tablename__ = "suggestion_snoozes"
    id = Column(String, primary_key=True, default=generate_uuid)
    list_id = Column(String, ForeignKey("lists.id", ondelete="CASCADE"), index=True, nullable=False)
    article_key = Column(String, index=True, nullable=False)
    snoozed_until = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=utc_now)

    shopping_list = relationship("List", backref="suggestion_snoozes")


class UserItemMapping(Base):
    __tablename__ = "user_item_mappings"
    __table_args__ = (
        UniqueConstraint('user_id', 'mapping_type', 'lookup_key', name='uq_user_mapping_type_key'),
    )

    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    mapping_type = Column(String, nullable=False)  # "article" | "barcode"
    lookup_key = Column(String, index=True, nullable=False)
    preferred_name = Column(String, nullable=False)
    preferred_category = Column(String, nullable=False, default="Sonstiges & Saison")
    preferred_icon = Column(String, nullable=True)
    linked_taxonomy_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", backref="item_mappings")


class ShoppingTemplate(Base):
    __tablename__ = "shopping_templates"

    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    name = Column(String, nullable=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    items = relationship(
        "TemplateItem",
        back_populates="template",
        order_by="TemplateItem.order_index",
        cascade="all, delete-orphan"
    )
    user = relationship("User", backref="shopping_templates")


class TemplateItem(Base):
    __tablename__ = "template_items"

    id = Column(String, primary_key=True, default=generate_uuid)
    template_id = Column(String, ForeignKey("shopping_templates.id", ondelete="CASCADE"), index=True, nullable=False)
    name = Column(String, nullable=False)
    quantity = Column(Float, default=1.0, nullable=False)
    unit = Column(String, default="Stk", nullable=False)
    category = Column(String, default="Sonstiges & Saison", nullable=False)
    icon = Column(String, nullable=True)
    taxonomy_id = Column(String, nullable=True)
    variants_json = Column(String, nullable=True)
    meta_tags_json = Column(String, nullable=True)
    order_index = Column(Integer, default=0, nullable=False)

    template = relationship("ShoppingTemplate", back_populates="items")

    @property
    def variants(self):
        if not self.variants_json:
            return []
        try:
            parsed = json.loads(self.variants_json)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []

    @property
    def meta_tags(self):
        if not self.meta_tags_json:
            return []
        try:
            parsed = json.loads(self.meta_tags_json)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []


class UserItemPrice(Base):
    __tablename__ = "user_item_prices"
    __table_args__ = (
        UniqueConstraint('user_id', 'price_key_type', 'price_key', 'pack_count', name='uq_user_item_price_key'),
    )

    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    price_key_type = Column(String, nullable=False)  # "barcode" | "article"
    price_key = Column(String, index=True, nullable=False)
    pack_count = Column(Integer, default=1, nullable=False)
    unit_price_eur = Column(Float, nullable=False)
    is_bulk_variant = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", backref="item_prices")


class CrowdPriceAggregate(Base):
    __tablename__ = "crowd_price_aggregates"
    __table_args__ = (
        UniqueConstraint('price_key_type', 'price_key', 'pack_count', name='uq_crowd_price_type_key'),
    )

    id = Column(String, primary_key=True, default=generate_uuid)
    price_key_type = Column(String, nullable=False)  # "barcode" | "article"
    price_key = Column(String, index=True, nullable=False)
    pack_count = Column(Integer, default=1, nullable=False)
    median_price_eur = Column(Float, nullable=False)
    contributor_count = Column(Integer, default=0, nullable=False)
    source = Column(String, default="crowd", nullable=False)  # "crowd" | "external_open_prices"
    computed_at = Column(DateTime, default=utc_now)


class RouteCheckoffObservation(Base):
    __tablename__ = "route_checkoff_observations"

    id = Column(String, primary_key=True, default=generate_uuid)
    list_id = Column(String, ForeignKey("lists.id", ondelete="CASCADE"), index=True, nullable=False)
    actor_user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    item_id = Column(String, index=True, nullable=True)
    category = Column(String, nullable=False)
    checked_at = Column(DateTime, default=utc_now, index=True, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    shopping_list = relationship("List", backref="route_observations")


class RouteOptimizationSuggestion(Base):
    __tablename__ = "route_optimization_suggestions"

    id = Column(String, primary_key=True, default=generate_uuid)
    list_id = Column(String, ForeignKey("lists.id", ondelete="CASCADE"), index=True, nullable=False)
    owner_user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    proposed_order_json = Column(Text, nullable=False)
    current_order_snapshot_json = Column(Text, nullable=False)
    sample_sessions_count = Column(Integer, default=0, nullable=False)
    status = Column(String, default="pending", index=True, nullable=False)  # "pending" | "applied" | "dismissed"
    created_at = Column(DateTime, default=utc_now, nullable=False)
    resolved_at = Column(DateTime, nullable=True)

    shopping_list = relationship("List", backref="route_suggestions")

    @property
    def proposed_order(self):
        try:
            parsed = json.loads(self.proposed_order_json)
            if isinstance(parsed, list):
                return normalize_category_order(parsed)
        except Exception:
            pass
        return []

    @property
    def current_order_snapshot(self):
        try:
            parsed = json.loads(self.current_order_snapshot_json)
            if isinstance(parsed, list):
                return normalize_category_order(parsed)
        except Exception:
            pass
        return []


