import os
import asyncio
import inspect
import logging
from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect, Response, BackgroundTasks, Query, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from typing import List, Dict, Optional, Any
from datetime import timedelta, datetime, timezone
from sqlalchemy.orm import Session
from pydantic import BaseModel

try:
    import firebase_admin
    from firebase_admin import credentials as firebase_credentials, messaging as firebase_messaging
except ImportError:
    firebase_admin = None
    firebase_credentials = None
    firebase_messaging = None

import models, schemas, auth, recipe_service, price_service, route_learning
from categories import (
    DEFAULT_FALLBACK_CATEGORY,
    MIGRATION_15_CATEGORIES_KEY,
    MIGRATION_STORE_PRESETS_KEY,
    get_store_preset_order,
    migrate_item_category,
    normalize_category,
    normalize_category_order,
    resolve_store_preset,
)
from database import engine, get_db, SessionLocal
import json
import secrets
from pywebpush import webpush, WebPushException
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger("kaufpilot")

# Erstellt alle Tabellen in der Datenbank
models.Base.metadata.create_all(bind=engine)

# Spalten-Migration für SQLite sicherstellen
def ensure_columns():
    try:
        with engine.connect() as conn:
            existing_cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(users)").fetchall()]
            cols_to_add = [
                ("settings_push_async_events", "BOOLEAN DEFAULT 1"),
                ("settings_push_completed_items", "BOOLEAN DEFAULT 1"),
                ("settings_push_cleared_items", "BOOLEAN DEFAULT 1"),
                ("settings_push_shopping_started", "BOOLEAN DEFAULT 1"),
                ("settings_push_shopping_done", "BOOLEAN DEFAULT 0"),
                ("settings_push_members", "BOOLEAN DEFAULT 1"),
                ("settings_push_quiet_hours", "BOOLEAN DEFAULT 0"),
                ("settings_push_quiet_start", "VARCHAR DEFAULT '22:00'"),
                ("settings_push_quiet_end", "VARCHAR DEFAULT '07:00'"),
                ("settings_sound_enabled", "BOOLEAN DEFAULT 1"),
                ("settings_vibration_enabled", "BOOLEAN DEFAULT 1"),
                ("keep_screen_awake", "BOOLEAN DEFAULT 0"),
                ("haptic_feedback_enabled", "BOOLEAN DEFAULT 1"),
                ("show_restock_suggestions", "BOOLEAN DEFAULT 1"),
                ("show_price_estimate", "BOOLEAN DEFAULT 1"),
                ("include_deposit_in_estimate", "BOOLEAN DEFAULT 1"),
                ("route_learning_enabled", "BOOLEAN DEFAULT 0"),
            ]
            for col_name, col_type in cols_to_add:
                if col_name not in existing_cols:
                    conn.exec_driver_sql(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")
            
            # Item columns for offline sync & recency sorting
            existing_item_cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(items)").fetchall()]
            item_cols_to_add = [
                ("updated_at", "DATETIME"),
                ("added_at", "DATETIME"),
                ("is_deleted", "BOOLEAN DEFAULT 0"),
                ("scanned_barcode", "VARCHAR"),
            ]
            for col_name, col_type in item_cols_to_add:
                if col_name not in existing_item_cols:
                    conn.exec_driver_sql(f"ALTER TABLE items ADD COLUMN {col_name} {col_type}")

            # List columns for read-only sharing & recency sorting
            existing_list_cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(lists)").fetchall()]
            list_cols_to_add = [
                ("readonly_token", "VARCHAR"),
                ("readonly_enabled", "BOOLEAN DEFAULT 0"),
                ("store_preset", "VARCHAR"),
                ("category_order", "TEXT"),
                ("last_item_added_at", "DATETIME"),
            ]
            for col_name, col_type in list_cols_to_add:
                if col_name not in existing_list_cols:
                    conn.exec_driver_sql(f"ALTER TABLE lists ADD COLUMN {col_name} {col_type}")

            # Multipack slot migration for user_item_prices & crowd_price_aggregates
            existing_uip_cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(user_item_prices)").fetchall()]
            if existing_uip_cols and "pack_count" not in existing_uip_cols:
                conn.exec_driver_sql("""
                    CREATE TABLE user_item_prices_new (
                        id VARCHAR PRIMARY KEY,
                        user_id VARCHAR NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        price_key_type VARCHAR NOT NULL,
                        price_key VARCHAR NOT NULL,
                        pack_count INTEGER NOT NULL DEFAULT 1,
                        unit_price_eur FLOAT NOT NULL,
                        is_bulk_variant BOOLEAN NOT NULL DEFAULT 0,
                        created_at DATETIME,
                        updated_at DATETIME,
                        CONSTRAINT uq_user_item_price_key UNIQUE (user_id, price_key_type, price_key, pack_count)
                    )
                """)
                conn.exec_driver_sql("""
                    INSERT INTO user_item_prices_new (id, user_id, price_key_type, price_key, pack_count, unit_price_eur, is_bulk_variant, created_at, updated_at)
                    SELECT id, user_id, price_key_type, price_key, 1, unit_price_eur, is_bulk_variant, created_at, updated_at FROM user_item_prices
                """)
                conn.exec_driver_sql("DROP TABLE user_item_prices")
                conn.exec_driver_sql("ALTER TABLE user_item_prices_new RENAME TO user_item_prices")
                conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_user_item_prices_user_id ON user_item_prices (user_id)")
                conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_user_item_prices_price_key ON user_item_prices (price_key)")

            existing_cpa_cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(crowd_price_aggregates)").fetchall()]
            if existing_cpa_cols and "pack_count" not in existing_cpa_cols:
                conn.exec_driver_sql("""
                    CREATE TABLE crowd_price_aggregates_new (
                        id VARCHAR PRIMARY KEY,
                        price_key_type VARCHAR NOT NULL,
                        price_key VARCHAR NOT NULL,
                        pack_count INTEGER NOT NULL DEFAULT 1,
                        median_price_eur FLOAT NOT NULL,
                        contributor_count INTEGER NOT NULL DEFAULT 0,
                        source VARCHAR NOT NULL DEFAULT 'crowd',
                        computed_at DATETIME,
                        CONSTRAINT uq_crowd_price_type_key UNIQUE (price_key_type, price_key, pack_count)
                    )
                """)
                conn.exec_driver_sql("""
                    INSERT INTO crowd_price_aggregates_new (id, price_key_type, price_key, pack_count, median_price_eur, contributor_count, source, computed_at)
                    SELECT id, price_key_type, price_key, 1, median_price_eur, contributor_count, source, computed_at FROM crowd_price_aggregates
                """)
                conn.exec_driver_sql("DROP TABLE crowd_price_aggregates")
                conn.exec_driver_sql("ALTER TABLE crowd_price_aggregates_new RENAME TO crowd_price_aggregates")
                conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_crowd_price_aggregates_price_key ON crowd_price_aggregates (price_key)")
            
            # Altlasten: Einkaufsstart-Einträge aus activity_logs entfernen (gehören nicht in Artikel-Historie)
            try:
                conn.exec_driver_sql("DELETE FROM activity_logs WHERE action_type = 'started'")
            except Exception:
                pass

            # Initial Backfill: Bestehende abgehakte Artikel in purchase_events überführen
            try:
                pe_count = conn.exec_driver_sql("SELECT COUNT(*) FROM purchase_events").scalar()
                if pe_count == 0:
                    rows = conn.exec_driver_sql(
                        "SELECT id, list_id, item_name, created_at FROM activity_logs WHERE action_type = 'completed' AND item_name IS NOT NULL"
                    ).fetchall()
                    for r in rows:
                        _, l_id, i_name, c_at = r
                        if not i_name or not l_id:
                            continue
                        d_str = str(c_at)[:10]
                        a_key = i_name.strip().lower()
                        dup = conn.exec_driver_sql(
                            "SELECT id FROM purchase_events WHERE list_id = ? AND article_key = ? AND purchased_date = ?",
                            (l_id, a_key, d_str)
                        ).first()
                        if not dup:
                            conn.exec_driver_sql(
                                "INSERT INTO purchase_events (id, list_id, article_key, display_name, category, purchased_date, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (generate_uuid(), l_id, a_key, i_name.strip(), DEFAULT_FALLBACK_CATEGORY, d_str, c_at)
                            )
            except Exception as bf_err:
                print(f"Backfill purchase_events notice: {bf_err}")

            # Notification event_type & route optimization link columns
            existing_notif_cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(notifications)").fetchall()]
            if existing_notif_cols:
                if "event_type" not in existing_notif_cols:
                    conn.exec_driver_sql("ALTER TABLE notifications ADD COLUMN event_type VARCHAR DEFAULT 'general'")
                if "list_id" not in existing_notif_cols:
                    conn.exec_driver_sql("ALTER TABLE notifications ADD COLUMN list_id VARCHAR")
                if "suggestion_id" not in existing_notif_cols:
                    conn.exec_driver_sql("ALTER TABLE notifications ADD COLUMN suggestion_id VARCHAR")

            # One-time idempotent migration to 15 aisle-optimized categories
            run_15_category_migration(conn)
            # One-time idempotent migration of existing lists to store-specific aisle presets
            run_store_aisle_presets_migration_v1(conn)

            conn.commit()
    except Exception as e:
        print(f"ensure_columns error (ignored): {e}")


def run_15_category_migration(conn) -> bool:
    """
    Idempotent one-time migration of all persisted items, purchase_events,
    user_item_mappings, and template_items to the 15 target categories.
    Returns True if migration ran, False if already applied.
    """
    conn.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS schema_migrations (key VARCHAR PRIMARY KEY, applied_at DATETIME)"
    )
    already = conn.exec_driver_sql(
        "SELECT 1 FROM schema_migrations WHERE key = ?",
        (MIGRATION_15_CATEGORIES_KEY,),
    ).first()
    if already:
        return False

    # 1. items (active, completed, unavailable, deleted/history)
    item_rows = conn.exec_driver_sql("SELECT id, name, category FROM items").fetchall()
    for row_id, name, cat in item_rows:
        new_cat = migrate_item_category(cat, item_name=name)
        if new_cat != cat:
            conn.exec_driver_sql(
                "UPDATE items SET category = ? WHERE id = ?",
                (new_cat, row_id),
            )

    # 2. purchase_events
    pe_rows = conn.exec_driver_sql(
        "SELECT id, display_name, article_key, category FROM purchase_events"
    ).fetchall()
    for row_id, display_name, article_key, cat in pe_rows:
        new_cat = migrate_item_category(cat, item_name=display_name or article_key)
        if new_cat != cat:
            conn.exec_driver_sql(
                "UPDATE purchase_events SET category = ? WHERE id = ?",
                (new_cat, row_id),
            )

    # 3. user_item_mappings
    um_rows = conn.exec_driver_sql(
        "SELECT id, preferred_name, preferred_category, linked_taxonomy_id FROM user_item_mappings"
    ).fetchall()
    for row_id, pref_name, pref_cat, tax_id in um_rows:
        new_cat = migrate_item_category(pref_cat, item_name=pref_name, taxonomy_id=tax_id)
        if new_cat != pref_cat:
            conn.exec_driver_sql(
                "UPDATE user_item_mappings SET preferred_category = ? WHERE id = ?",
                (new_cat, row_id),
            )

    # 4. template_items
    ti_rows = conn.exec_driver_sql(
        "SELECT id, name, category, taxonomy_id FROM template_items"
    ).fetchall()
    for row_id, name, cat, tax_id in ti_rows:
        new_cat = migrate_item_category(cat, item_name=name, taxonomy_id=tax_id)
        if new_cat != cat:
            conn.exec_driver_sql(
                "UPDATE template_items SET category = ? WHERE id = ?",
                (new_cat, row_id),
            )

    conn.exec_driver_sql(
        "INSERT INTO schema_migrations (key, applied_at) VALUES (?, ?)",
        (MIGRATION_15_CATEGORIES_KEY, datetime.now(timezone.utc).isoformat()),
    )
    return True


def run_store_aisle_presets_migration_v1(conn) -> bool:
    """
    Idempotent one-time startup migration updating existing lists to their matched
    store-specific aisle preset order (or the updated generic fallback).
    Subsequent restarts never overwrite manual customizations or adopted optimizations.
    """
    conn.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS schema_migrations (key VARCHAR PRIMARY KEY, applied_at DATETIME)"
    )
    already = conn.exec_driver_sql(
        "SELECT 1 FROM schema_migrations WHERE key = ?",
        (MIGRATION_STORE_PRESETS_KEY,),
    ).first()
    if already:
        return False

    list_rows = conn.exec_driver_sql(
        "SELECT id, name, store_preset FROM lists"
    ).fetchall()
    for row_id, name, existing_preset in list_rows:
        resolved_preset = resolve_store_preset(existing_preset, name)
        preset_order = get_store_preset_order(resolved_preset, name)
        conn.exec_driver_sql(
            "UPDATE lists SET store_preset = ?, category_order = ? WHERE id = ?",
            (resolved_preset, json.dumps(preset_order, ensure_ascii=False), row_id),
        )

    conn.exec_driver_sql(
        "INSERT INTO schema_migrations (key, applied_at) VALUES (?, ?)",
        (MIGRATION_STORE_PRESETS_KEY, datetime.now(timezone.utc).isoformat()),
    )
    return True

ensure_columns()

_fastapi_extra_kwargs: Dict[str, Any] = {}
if "telemetry" in inspect.signature(FastAPI.__init__).parameters:
    # Disable FastAPI's automatic OpenTelemetry ASGI middleware so transitive
    # opentelemetry-api upgrades from firebase-admin cannot crash HTTP requests.
    _fastapi_extra_kwargs["telemetry"] = {
        "tracing": False,
        "metrics": False,
        "logs": False,
        "operation_spans": False,
        "auto_configure": False,
    }
app = FastAPI(title="Kaufpilot API", version="1.0.0", **_fastapi_extra_kwargs)

def _normalize_pem_env(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    return cleaned.replace("\\n", "\n")


VAPID_PRIVATE_KEY = _normalize_pem_env(os.getenv("VAPID_PRIVATE_KEY"))
VAPID_PUBLIC_KEY = _normalize_pem_env(os.getenv("VAPID_PUBLIC_KEY"))
VAPID_CLAIMS = {"sub": (os.getenv("VAPID_CLAIMS_SUB") or "mailto:admin@kaufpilot.app").strip() or "mailto:admin@kaufpilot.app"}
WEB_PUSH_TTL_SECONDS = 86400


def _derive_vapid_public_key(priv_pem: str) -> Optional[str]:
    try:
        from pywebpush import Vapid
        import base64
        from cryptography.hazmat.primitives import serialization

        v = Vapid.from_string(private_key=priv_pem)
        pub_der = v.public_key.public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        )
        return base64.urlsafe_b64encode(pub_der).decode("utf-8").rstrip("=")
    except Exception:
        return None


def init_vapid_keys():
    global VAPID_PRIVATE_KEY, VAPID_PUBLIC_KEY
    if VAPID_PRIVATE_KEY and not VAPID_PUBLIC_KEY:
        VAPID_PUBLIC_KEY = _derive_vapid_public_key(VAPID_PRIVATE_KEY)
    if VAPID_PRIVATE_KEY and VAPID_PUBLIC_KEY:
        return

    data_dir = (os.getenv("DATA_DIR") or ".").strip() or "."
    vapid_file = os.path.join(data_dir, ".vapid_keys.json")
    if os.path.exists(vapid_file):
        try:
            with open(vapid_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                loaded_priv = _normalize_pem_env(data.get("private_key"))
                loaded_pub = _normalize_pem_env(data.get("public_key"))
                if loaded_priv and not loaded_pub:
                    loaded_pub = _derive_vapid_public_key(loaded_priv)
                if loaded_priv and loaded_pub:
                    VAPID_PRIVATE_KEY = loaded_priv
                    VAPID_PUBLIC_KEY = loaded_pub
                    return
        except Exception as e:
            print(f"Could not read persisted VAPID keys from {vapid_file}: {e}")

    if not VAPID_PRIVATE_KEY or not VAPID_PUBLIC_KEY:
        try:
            from pywebpush import Vapid
            import base64
            from cryptography.hazmat.primitives import serialization

            os.makedirs(data_dir, exist_ok=True)
            v = Vapid()
            v.generate_keys()
            priv_pem = v.private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            ).decode("utf-8").strip()
            pub_der = v.public_key.public_bytes(
                encoding=serialization.Encoding.X962,
                format=serialization.PublicFormat.UncompressedPoint,
            )
            pub_b64 = base64.urlsafe_b64encode(pub_der).decode("utf-8").rstrip("=")
            VAPID_PRIVATE_KEY = priv_pem
            VAPID_PUBLIC_KEY = pub_b64
            tmp_file = f"{vapid_file}.tmp"
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump({"private_key": VAPID_PRIVATE_KEY, "public_key": VAPID_PUBLIC_KEY}, f)
            os.replace(tmp_file, vapid_file)
            print(f"Auto-generated persistent VAPID keys in {vapid_file}.")
        except Exception as e:
            print(f"Could not auto-generate VAPID keys: {e}")

init_vapid_keys()

def is_in_quiet_hours(user: models.User) -> bool:
    if not getattr(user, 'settings_push_quiet_hours', False):
        return False
    try:
        now = datetime.now()
        start_str = getattr(user, 'settings_push_quiet_start', '22:00') or '22:00'
        end_str = getattr(user, 'settings_push_quiet_end', '07:00') or '07:00'
        sh, sm = map(int, start_str.split(':'))
        eh, em = map(int, end_str.split(':'))
        current_time = now.hour * 60 + now.minute
        start_time = sh * 60 + sm
        end_time = eh * 60 + em
        if start_time <= end_time:
            return start_time <= current_time <= end_time
        else:
            return current_time >= start_time or current_time <= end_time
    except Exception:
        return False

def is_user_push_enabled(user: models.User, setting_name: str) -> bool:
    """Prüft, ob Push für einen Nutzer und ein bestimmtes Event aktiv ist. None/Default wird als True gewertet."""
    if not user:
        return False
    if getattr(user, 'settings_push_async_events', True) is False:
        return False
    if getattr(user, setting_name, True) is False:
        return False
    if is_in_quiet_hours(user):
        return False
    return True

PUSH_REQUEST_TIMEOUT_SECONDS = 5
FCM_REQUEST_TIMEOUT_SECONDS = 5
WS_SEND_TIMEOUT_SECONDS = 1.0
ws_logger = logging.getLogger("kaufpilot.realtime")

_fcm_init_attempted = False
_fcm_app = None
_fcm_warned_missing = False

def _reset_fcm_state():
    global _fcm_init_attempted, _fcm_app, _fcm_warned_missing
    _fcm_init_attempted = False
    _fcm_app = None
    _fcm_warned_missing = False

def _get_fcm_app():
    global _fcm_init_attempted, _fcm_app, _fcm_warned_missing
    if firebase_admin is None or firebase_credentials is None or firebase_messaging is None:
        if not _fcm_warned_missing:
            ws_logger.warning("firebase-admin package unavailable; Android FCM push disabled.")
            _fcm_warned_missing = True
        return None

    if _fcm_app is not None:
        return _fcm_app

    cred_path = (os.getenv("FIREBASE_CREDENTIALS_PATH") or "").strip()
    if not cred_path or not os.path.isfile(cred_path):
        if not _fcm_warned_missing:
            ws_logger.warning(
                "FIREBASE_CREDENTIALS_PATH unset or missing (%s); Android FCM push disabled.",
                cred_path or "<unset>",
            )
            _fcm_warned_missing = True
        return None

    if _fcm_init_attempted:
        return _fcm_app

    _fcm_init_attempted = True
    try:
        if firebase_admin._apps:
            _fcm_app = firebase_admin.get_app()
        else:
            cred = firebase_credentials.Certificate(cred_path)
            _fcm_app = firebase_admin.initialize_app(
                cred,
                options={"httpTimeout": FCM_REQUEST_TIMEOUT_SECONDS},
            )
        return _fcm_app
    except Exception as e:
        ws_logger.warning("Failed to initialize Firebase Admin SDK: %s", e)
        _fcm_app = None
        return None

def _remove_stale_fcm_token(fcm_token: str):
    if not fcm_token:
        return
    db = SessionLocal()
    try:
        db.query(models.FcmDeviceToken).filter(
            models.FcmDeviceToken.token == fcm_token
        ).delete(synchronize_session=False)
        db.commit()
    except Exception as e:
        db.rollback()
        ws_logger.warning("Failed to remove stale FCM token: %s", e)
    finally:
        db.close()

def send_fcm_wakeup(fcm_token: str, notification_id: str, event_type: str = "general") -> bool:
    """Dispatches a high-priority data-only FCM wake-up ping with zero sensitive shopping list data."""
    if not fcm_token or not notification_id:
        return False
    fcm_app = _get_fcm_app()
    if fcm_app is None or firebase_messaging is None:
        return False
    try:
        msg = firebase_messaging.Message(
            token=fcm_token,
            data={
                "type": "wakeup",
                "notification_id": str(notification_id),
                "event_type": str(event_type or "general"),
            },
            android=firebase_messaging.AndroidConfig(priority="high"),
        )
        firebase_messaging.send(msg, app=fcm_app)
        return True
    except Exception as ex:
        cls_name = type(ex).__name__
        err_msg = str(ex).upper()
        http_resp = getattr(ex, "http_response", None)
        status_code = getattr(http_resp, "status_code", None) if http_resp is not None else None
        if (
            cls_name in ("UnregisteredError", "SenderIdMismatchError", "InvalidArgumentError")
            or status_code in (400, 404, 410)
            or "UNREGISTERED" in err_msg
            or "REGISTRATION_TOKEN_NOT_REGISTERED" in err_msg
        ):
            _remove_stale_fcm_token(fcm_token)
        else:
            ws_logger.warning("FCM wakeup send error (%s): %s", cls_name, ex)
        return False

def dispatch_user_push_notifications(
    background_tasks: BackgroundTasks,
    db: Session,
    user_id: str,
    notif: models.Notification,
    event_type: str = "general",
) -> tuple[int, int]:
    """Queues background Web Push + Privacy-Mode FCM wake-ups without blocking HTTP write responses."""
    web_subs = db.query(models.PushSubscription).filter(models.PushSubscription.user_id == user_id).all()
    for sub in web_subs:
        background_tasks.add_task(
            send_push_notification,
            {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
            {
                "id": notif.id,
                "notification_id": notif.id,
                "title": notif.title,
                "body": notif.body,
                "url": notif.action_url,
            },
        )

    fcm_tokens = db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.user_id == user_id).all()
    effective_event_type = getattr(notif, "event_type", None) or event_type or "general"
    for dev in fcm_tokens:
        background_tasks.add_task(
            send_fcm_wakeup,
            dev.token,
            notif.id,
            effective_event_type,
        )
    return len(web_subs), len(fcm_tokens)

_get_fcm_app()

def _remove_stale_push_subscription(endpoint: str):
    if not endpoint:
        return
    db = SessionLocal()
    try:
        db.query(models.PushSubscription).filter(
            models.PushSubscription.endpoint == endpoint
        ).delete(synchronize_session=False)
        db.commit()
    except Exception as e:
        db.rollback()
        ws_logger.warning("Failed to remove stale push subscription: %s", e)
    finally:
        db.close()

def send_push_notification(subscription_info: dict, payload: dict) -> bool:
    if not VAPID_PRIVATE_KEY:
        init_vapid_keys()
    if not VAPID_PRIVATE_KEY:
        ws_logger.warning("VAPID private key is missing; Web Push notification skipped.")
        return False
    endpoint = (subscription_info or {}).get("endpoint")
    if not endpoint:
        return False
    try:
        enriched_payload = dict(payload or {})
        if "title" in enriched_payload:
            enriched_payload["title"] = _normalize_notification_title(str(enriched_payload.get("title") or "Kaufpilot")) or "Kaufpilot"
        if "body" in enriched_payload:
            enriched_payload["body"] = _strip_notification_emojis(str(enriched_payload.get("body") or ""))
        enriched_payload.setdefault("icon", "/kaufsync-icon-any-192.png")
        enriched_payload.setdefault("badge", "/kaufsync-badge-96.png")
        # Pass a fresh claims copy per call so pywebpush cannot mutate global VAPID_CLAIMS['aud'] across push providers.
        claims_copy = dict(VAPID_CLAIMS)
        webpush(
            subscription_info=subscription_info,
            data=json.dumps(enriched_payload),
            vapid_private_key=VAPID_PRIVATE_KEY,
            vapid_claims=claims_copy,
            ttl=WEB_PUSH_TTL_SECONDS,
            timeout=PUSH_REQUEST_TIMEOUT_SECONDS,
        )
        return True
    except WebPushException as ex:
        status_code = getattr(ex.response, "status_code", None) if ex.response is not None else None
        if status_code in (404, 410) and endpoint:
            _remove_stale_push_subscription(endpoint)
        ws_logger.warning("WebPushException (status=%s) for %s: %s", status_code, endpoint[:48], repr(ex))
        return False
    except Exception as e:
        ws_logger.warning("Error sending Web Push notification: %s", e)
        return False

# --- CORS KONFIGURATION ---
cors_origins_env = os.getenv("CORS_ORIGINS", "")
allowed_origins = [
    "http://localhost:5173",       # Vite Dev Server
    "https://localhost",           # Capacitor Android Default WebView Origin
    "capacitor://localhost",       # Capacitor iOS & alternativer Scheme
    "http://localhost",            # Lokaler Test
]
if cors_origins_env:
    for origin in cors_origins_env.split(","):
        stripped = origin.strip()
        if stripped and stripped not in allowed_origins:
            allowed_origins.append(stripped)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],  # Erlaubt alle Methoden (GET, POST, etc.)
    allow_headers=["*"],  # Erlaubt alle Header
)

# --- WEBSOCKET MANAGER ---
class ConnectionManager:
    def __init__(self):
        # Speichert aktive Verbindungen pro Einkaufsliste (list_id)
        self.active_connections: Dict[str, List[WebSocket]] = {}
        # Speichert aktive Verbindungen pro User (user_id)
        self.user_active_connections: Dict[str, List[WebSocket]] = {}
        self._bg_tasks: set = set()

    def _track_task(self, coro):
        try:
            loop = asyncio.get_running_loop()
            task = loop.create_task(coro)
            self._bg_tasks.add(task)
            task.add_done_callback(self._on_task_done)
            return task
        except RuntimeError:
            coro.close()
            return None

    def _on_task_done(self, task):
        self._bg_tasks.discard(task)
        try:
            exc = task.exception()
            if exc is not None:
                ws_logger.debug("Background WS broadcast error: %s", exc)
        except Exception:
            pass

    async def _send_json_bounded(self, websocket: WebSocket, message: dict, remove_fn):
        try:
            await asyncio.wait_for(websocket.send_json(message), timeout=WS_SEND_TIMEOUT_SECONDS)
        except Exception:
            remove_fn(websocket)
            try:
                await asyncio.wait_for(websocket.close(code=1001), timeout=0.25)
            except Exception:
                pass

    async def connect(self, websocket: WebSocket, list_id: str):
        await websocket.accept()
        if list_id not in self.active_connections:
            self.active_connections[list_id] = []
        self.active_connections[list_id].append(websocket)

    def disconnect(self, websocket: WebSocket, list_id: str):
        conns = self.active_connections.get(list_id)
        if conns and websocket in conns:
            conns.remove(websocket)
            if not conns:
                self.active_connections.pop(list_id, None)

    async def broadcast(self, list_id: str, message: dict):
        conns = list(self.active_connections.get(list_id, ()))
        if not conns:
            return
        await asyncio.gather(
            *(self._send_json_bounded(ws, message, lambda sock: self.disconnect(sock, list_id)) for ws in conns),
            return_exceptions=True
        )

    def dispatch(self, list_id: str, message: dict):
        if list_id in self.active_connections and self.active_connections[list_id]:
            self._track_task(self.broadcast(list_id, message))

    async def broadcast_to_list(self, list_id: str, message: dict):
        await self.broadcast(list_id, message)

    async def connect_user(self, websocket: WebSocket, user_id: str):
        await websocket.accept()
        if user_id not in self.user_active_connections:
            self.user_active_connections[user_id] = []
        self.user_active_connections[user_id].append(websocket)

    def disconnect_user(self, websocket: WebSocket, user_id: str):
        conns = self.user_active_connections.get(user_id)
        if conns and websocket in conns:
            conns.remove(websocket)
            if not conns:
                self.user_active_connections.pop(user_id, None)

    async def broadcast_user(self, user_id: str, message: dict):
        conns = list(self.user_active_connections.get(user_id, ()))
        if not conns:
            return
        await asyncio.gather(
            *(self._send_json_bounded(ws, message, lambda sock: self.disconnect_user(sock, user_id)) for ws in conns),
            return_exceptions=True
        )

    def dispatch_user(self, user_id: str, message: dict):
        if user_id in self.user_active_connections and self.user_active_connections[user_id]:
            self._track_task(self.broadcast_user(user_id, message))

ACTIVE_SHOPPER_TTL_SECONDS = 2 * 60 * 60
_active_shoppers_by_list: Dict[str, Dict[str, dict]] = {}


def set_active_shopper(list_id: str, user_id: str, display_name: str, active: bool):
    if not list_id or not user_id:
        return
    bucket = _active_shoppers_by_list.setdefault(str(list_id), {})
    if active:
        bucket[str(user_id)] = {
            "user_id": str(user_id),
            "display_name": (display_name or "Ein Gruppenmitglied").strip(),
            "started_at": datetime.now(timezone.utc).isoformat(),
            "_expires_at": datetime.now(timezone.utc).timestamp() + ACTIVE_SHOPPER_TTL_SECONDS,
        }
    else:
        bucket.pop(str(user_id), None)
        if not bucket:
            _active_shoppers_by_list.pop(str(list_id), None)


def get_active_shoppers_for_list(list_id: str) -> List[dict]:
    bucket = _active_shoppers_by_list.get(str(list_id))
    if not bucket:
        return []
    now_ts = datetime.now(timezone.utc).timestamp()
    stale = [uid for uid, info in bucket.items() if float(info.get("_expires_at", 0)) <= now_ts]
    for uid in stale:
        bucket.pop(uid, None)
    if not bucket:
        _active_shoppers_by_list.pop(str(list_id), None)
        return []
    return [
        {
            "user_id": info["user_id"],
            "display_name": info["display_name"],
            "started_at": info["started_at"],
        }
        for info in bucket.values()
    ]


def _to_utc_dt(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _serialize_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    utc_dt = _to_utc_dt(dt)
    if utc_dt is None:
        return None
    return utc_dt.isoformat().replace("+00:00", "Z")


def _de_sort_key(name: Optional[str]) -> tuple:
    s = (name or "").strip()
    folded = (
        s.casefold()
        .replace("ä", "a")
        .replace("ö", "o")
        .replace("ü", "u")
        .replace("ß", "ss")
    )
    return (folded, s.casefold(), s)


def _compute_list_recency(items) -> tuple[int, Optional[datetime]]:
    open_count = 0
    latest_added: Optional[datetime] = None
    for it in (items or []):
        if getattr(it, "is_deleted", False):
            continue
        if _normalize_item_status(getattr(it, "status", "active")) == "completed":
            continue
        open_count += 1
        ts = _to_utc_dt(getattr(it, "added_at", None) or getattr(it, "created_at", None))
        if ts is not None and (latest_added is None or ts > latest_added):
            latest_added = ts
    if open_count == 0:
        return 0, None
    return open_count, latest_added


def _refresh_list_recency_column(db: Session, db_list: Optional[models.List]) -> tuple[int, Optional[datetime]]:
    if db_list is None:
        return 0, None
    active_items = (
        db.query(models.Item)
        .filter(models.Item.list_id == db_list.id, models.Item.is_deleted == False)
        .all()
    )
    open_count, latest_added = _compute_list_recency(active_items)
    db_list.last_item_added_at = latest_added.replace(tzinfo=None) if latest_added is not None else None
    return open_count, latest_added


def sort_lists_by_recency(lists: List[models.List]) -> List[models.List]:
    def _key(lst: models.List):
        open_count = int(getattr(lst, "open_item_count", 0) or 0)
        if open_count <= 0:
            return (1, 0, 0.0, _de_sort_key(getattr(lst, "name", "")))
        ts = _to_utc_dt(getattr(lst, "last_item_added_at", None))
        has_no_ts = 1 if ts is None else 0
        neg_epoch = -ts.timestamp() if ts is not None else 0.0
        return (0, has_no_ts, neg_epoch, _de_sort_key(getattr(lst, "name", "")))

    return sorted(lists, key=_key)


def _attach_list_realtime_metadata(db_list: models.List) -> models.List:
    active_items = [it for it in (getattr(db_list, "items", None) or []) if not getattr(it, "is_deleted", False)]
    latest_ts = getattr(db_list, "created_at", None)
    for it in active_items:
        ts = getattr(it, "updated_at", None) or getattr(it, "created_at", None)
        if ts and (latest_ts is None or ts > latest_ts):
            latest_ts = ts
    open_count, last_added = _compute_list_recency(active_items)
    setattr(db_list, "open_item_count", open_count)
    setattr(db_list, "last_item_added_at", last_added)
    setattr(db_list, "updated_at", latest_ts)
    setattr(db_list, "active_shoppers", get_active_shoppers_for_list(db_list.id))
    return db_list


def _get_list_member_user_ids(
    db_list: Optional[models.List],
    extra_user_ids: Optional[set[str]] = None,
) -> set[str]:
    uids: set[str] = set(extra_user_ids or set())
    if db_list is not None:
        if getattr(db_list, "created_by", None):
            uids.add(str(db_list.created_by))
        for m in (getattr(db_list, "members", None) or []):
            if m and getattr(m, "id", None):
                uids.add(str(m.id))
    return uids


def _build_list_summary_payload(
    db: Session,
    db_list: models.List,
    action: str,
    extra: Optional[dict] = None,
) -> dict:
    active_items = (
        db.query(models.Item)
        .filter(models.Item.list_id == db_list.id, models.Item.is_deleted == False)
        .all()
    )
    open_count, last_added = _compute_list_recency(active_items)
    checked_count = len(active_items) - open_count
    latest_ts = getattr(db_list, "created_at", None)
    for it in active_items:
        ts = getattr(it, "updated_at", None) or getattr(it, "created_at", None)
        if ts and (latest_ts is None or ts > latest_ts):
            latest_ts = ts

    payload = {
        "list_id": db_list.id,
        "list_name": db_list.name,
        "store_preset": getattr(db_list, "store_preset", None),
        "category_order": db_list.category_order,
        "action": action,
        "open_items_count": open_count,
        "open_item_count": open_count,
        "checked_items_count": checked_count,
        "total_items_count": len(active_items),
        "last_item_added_at": _serialize_utc_iso(last_added),
        "updated_at": _serialize_utc_iso(latest_ts) or _serialize_utc_iso(datetime.now(timezone.utc)),
        "active_shoppers": get_active_shoppers_for_list(db_list.id),
    }
    if extra:
        payload.update(extra)
    return payload


def dispatch_list_event_to_members(
    db_list: Optional[models.List],
    event: str,
    payload: dict,
    extra_user_ids: Optional[set[str]] = None,
):
    for uid in _get_list_member_user_ids(db_list, extra_user_ids=extra_user_ids):
        manager.dispatch_user(uid, {"event": event, "payload": payload})


def dispatch_list_summary_to_members(
    db: Session,
    db_list: Optional[models.List],
    action: str,
    extra: Optional[dict] = None,
    extra_user_ids: Optional[set[str]] = None,
):
    if db_list is None:
        return
    summary = _build_list_summary_payload(db, db_list, action=action, extra=extra)
    dispatch_list_event_to_members(
        db_list,
        "LIST_SUMMARY_UPDATED",
        summary,
        extra_user_ids=extra_user_ids,
    )


manager = ConnectionManager()

# --- WEBSOCKET ENDPUNKTE (MIT AUTH & BERECHTIGUNGSPRÜFUNG) ---
@app.websocket("/ws/{list_id}")
async def websocket_endpoint(websocket: WebSocket, list_id: str, token: Optional[str] = Query(None)):
    db = SessionLocal()
    try:
        user = auth.get_user_from_token(token, db) if token else None
        if not user or user.status != "active":
            await websocket.close(code=4001, reason="Nicht authentifiziert")
            return

        db_list = db.query(models.List).filter(models.List.id == list_id).first()
        if not db_list or (db_list.created_by != user.id and user not in db_list.members):
            await websocket.close(code=4003, reason="Keine Berechtigung für diese Liste")
            return
    finally:
        # DB-Verbindung sofort freigeben, damit offene WebSockets niemals den Pool erschöpfen
        db.close()

    await manager.connect(websocket, list_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        manager.disconnect(websocket, list_id)


@app.websocket("/ws/user/{user_id}")
async def user_websocket_endpoint(websocket: WebSocket, user_id: str, token: Optional[str] = Query(None)):
    db = SessionLocal()
    try:
        user = auth.get_user_from_token(token, db) if token else None
        if not user or user.status != "active" or user.id != user_id:
            await websocket.close(code=4001, reason="Nicht authentifiziert")
            return
    finally:
        db.close()

    await manager.connect_user(websocket, user_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        manager.disconnect_user(websocket, user_id)

# --- REST ENDPUNKTE ---
@app.get("/api/health")
def health_check():
    return {"status": "ok", "message": "Kaufpilot Backend läuft!"}
    
# --- AUTHENTIFIZIERUNG ---

from fastapi import BackgroundTasks

@app.post("/api/auth/register", response_model=schemas.UserResponse)
def register(user_data: schemas.UserCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    # Prüfen ob Email schon existiert
    db_user = db.query(models.User).filter(models.User.email == user_data.email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="E-Mail bereits registriert")
        
    hashed_password = auth.get_password_hash(user_data.password)

    user_count = db.query(models.User).count()
    is_first_user = (user_count == 0)

    new_user = models.User(
        email=user_data.email, 
        password_hash=hashed_password, 
        display_name=user_data.display_name,
        is_admin=is_first_user,
        status="active" if is_first_user else "pending"
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    if new_user.status == "pending":
        admins = db.query(models.User).filter(
            models.User.is_admin == True,
            models.User.settings_push_admin_pending_users == True
        ).all()

        created_admin_notifs = []
        for admin in admins:
            # Create notification
            notification = create_and_prune_notification(
                db,
                user_id=admin.id,
                title="Neuer Nutzer wartet auf Freigabe",
                body=f"Der Nutzer {new_user.display_name} hat sich registriert und wartet auf Freigabe.",
                action_url="/admin",
                event_type="admin_pending_user",
            )
            created_admin_notifs.append((admin.id, notification))
        db.commit()
        for admin_id, notification in created_admin_notifs:
            dispatch_user_push_notifications(
                background_tasks, db, admin_id, notification, event_type="admin_pending_user"
            )

    return new_user

@app.post("/api/auth/login")
def login(login_data: schemas.LoginRequest, db: Session = Depends(get_db)):
    # User suchen
    user = db.query(models.User).filter(models.User.email == login_data.email).first()
    if not user or not auth.verify_password(login_data.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Falsche E-Mail oder Passwort")

    # Status prüfen (pending/locked)
    if user.status != "active":
        if user.status == "pending":
            raise HTTPException(status_code=403, detail="Dein Benutzerkonto wartet noch auf Freischaltung durch einen Administrator.")
        elif user.status == "locked":
            raise HTTPException(status_code=403, detail="Dein Benutzerkonto wurde gesperrt.")
        else:
            raise HTTPException(status_code=403, detail="Konto nicht aktiv.")
    
    # Token generieren
    access_token = auth.create_access_token(
        data={"sub": user.id}, 
        expires_delta=timedelta(minutes=auth.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    
    # NEU: Token direkt als JSON zurückgeben (nicht als Cookie)
    return {
        "access_token": access_token, 
        "token_type": "bearer",
        "user": {"id": user.id, "name": user.display_name, "status": user.status}
    }
# --- ADMIN ENDPUNKTE ---
def get_admin_user(current_user: models.User = Depends(auth.get_current_user)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Keine Admin-Rechte")
    return current_user

@app.get("/api/push/public-key")
def get_push_public_key():
    if not VAPID_PUBLIC_KEY:
        init_vapid_keys()
    return {"public_key": VAPID_PUBLIC_KEY}

@app.get("/api/admin/stats")
def get_admin_stats(db: Session = Depends(get_db), admin: models.User = Depends(get_admin_user)):
    list_count = db.query(models.List).count()
    user_count = db.query(models.User).count()
    item_count = db.query(models.Item).filter(models.Item.is_deleted == False).count()

    users = db.query(models.User).order_by(models.User.created_at.desc()).all()
    push_user_ids = {
        row[0] for row in db.query(models.PushSubscription.user_id).distinct().all() if row[0]
    } | {
        row[0] for row in db.query(models.FcmDeviceToken.user_id).distinct().all() if row[0]
    }
    user_list_ids_map: Dict[str, set] = {}
    for row in db.query(models.List.id, models.List.created_by).all():
        if row[1]:
            user_list_ids_map.setdefault(row[1], set()).add(row[0])
    for row in db.execute(models.list_members.select()).fetchall():
        uid, lid = row[0], row[1]
        if uid and lid:
            user_list_ids_map.setdefault(uid, set()).add(lid)

    return {
        "lists": list_count,
        "users": user_count,
        "items": item_count,
        "user_list": [
            {
                "id": u.id,
                "email": u.email,
                "display_name": u.display_name,
                "is_admin": u.is_admin,
                "status": u.status,
                "created_at": u.created_at.isoformat() if u.created_at else None,
                "list_count": len(user_list_ids_map.get(u.id, set())),
                "has_push": u.id in push_user_ids,
            }
            for u in users
        ],
    }

class AdminUserCreate(BaseModel):
    display_name: str
    email: str
    password: str
    is_admin: bool = False

@app.post("/api/admin/users")
def admin_create_user(payload: AdminUserCreate, db: Session = Depends(get_db), admin: models.User = Depends(get_admin_user)):
    clean_name = (payload.display_name or "").strip()
    clean_email = (payload.email or "").strip().lower()
    if len(clean_name) < 1:
        raise HTTPException(status_code=400, detail="Bitte einen Anzeigenamen angeben.")
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Bitte eine gültige E-Mail-Adresse angeben.")
    if not payload.password or len(payload.password) < 6:
        raise HTTPException(status_code=400, detail="Das Initialpasswort muss mindestens 6 Zeichen lang sein.")

    existing = db.query(models.User).filter(models.User.email.ilike(clean_email)).first()
    if existing:
        raise HTTPException(status_code=400, detail="E-Mail-Adresse wird bereits verwendet.")

    new_user = models.User(
        id=models.generate_uuid(),
        display_name=clean_name,
        email=clean_email,
        password_hash=auth.get_password_hash(payload.password),
        is_admin=bool(payload.is_admin),
        status="active",
        created_at=models.utc_now(),
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {
        "status": "ok",
        "message": f"Nutzer {new_user.display_name} wurde angelegt.",
        "user": {
            "id": new_user.id,
            "email": new_user.email,
            "display_name": new_user.display_name,
            "is_admin": new_user.is_admin,
            "status": new_user.status,
            "created_at": new_user.created_at.isoformat() if new_user.created_at else None,
            "list_count": 0,
            "has_push": False,
        },
    }

class UserRoleUpdate(BaseModel):
    is_admin: bool

@app.patch("/api/admin/users/{user_id}/role")
def change_user_role(user_id: str, payload: UserRoleUpdate, db: Session = Depends(get_db), admin: models.User = Depends(get_admin_user)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Du kannst deine eigenen Rechte nicht entziehen.")
    if not payload.is_admin and user.is_admin:
        admin_count = db.query(models.User).filter(models.User.is_admin == True).count()
        if admin_count <= 1:
            raise HTTPException(status_code=400, detail="Der letzte Administrator kann nicht herabgestuft werden.")
    user.is_admin = payload.is_admin
    db.commit()
    return {"status": "ok", "message": f"{user.display_name} ist nun {'Admin' if user.is_admin else 'kein Admin mehr'}."}

class UserStatusUpdate(BaseModel):
    status: str

@app.patch("/api/admin/users/{user_id}/status")
def change_user_status(user_id: str, payload: UserStatusUpdate, db: Session = Depends(get_db), admin: models.User = Depends(get_admin_user)):
    if payload.status not in ["pending", "active", "locked"]:
        raise HTTPException(status_code=400, detail="Ungültiger Status")
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
    if user.id == admin.id and payload.status != "active":
        raise HTTPException(status_code=400, detail="Du kannst dich nicht selbst sperren.")
    user.status = payload.status
    db.commit()
    return {"status": "ok", "message": f"Status von {user.display_name} geändert auf {payload.status}."}

@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(user_id: str, db: Session = Depends(get_db), admin: models.User = Depends(get_admin_user)):
    target_user = db.query(models.User).filter(models.User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
    if target_user.id == admin.id:
        raise HTTPException(status_code=400, detail="Du kannst deinen eigenen Account hier nicht löschen.")
    if target_user.is_admin:
        admin_count = db.query(models.User).filter(models.User.is_admin == True).count()
        if admin_count <= 1:
            raise HTTPException(status_code=400, detail="Der letzte Administrator kann nicht gelöscht werden.")
    display = target_user.display_name
    _permanently_delete_user_account(db, target_user)
    return {"status": "ok", "message": f"Nutzer {display} dauerhaft gelöscht."}

@app.post("/api/admin/users/{user_id}/reset-password")
def admin_generate_reset_token(user_id: str, db: Session = Depends(get_db), admin: models.User = Depends(get_admin_user)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")

    import secrets
    from datetime import datetime, timedelta

    # Invalide alte Tokens
    db.query(models.PasswordResetToken).filter(models.PasswordResetToken.user_id == user.id).update({"is_used": True})

    plain_token = secrets.token_urlsafe(32)

    token_entry = models.PasswordResetToken(
        user_id=user.id,
        token=auth.get_password_hash(plain_token),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24)
    )
    db.add(token_entry)
    db.commit()

    # Der Link enthält nun die user_id und den Token
    return {"status": "ok", "reset_link": f"/reset-password?user_id={user.id}&token={plain_token}"}


def _taxonomy_lookup_maps():
    catalog = price_service.get_taxonomy_catalog()
    by_id: Dict[str, dict] = {}
    by_name: Dict[str, dict] = {}
    all_names_and_aliases: set[str] = set()
    for entry in catalog:
        eid = str(entry.get("id") or "").strip().lower()
        name = str(entry.get("name") or "").strip()
        if eid:
            by_id[eid] = entry
        if name:
            nl = name.lower()
            by_name[nl] = entry
            all_names_and_aliases.add(nl)
        for alias in entry.get("aliases") or []:
            al = str(alias).strip().lower()
            if al:
                all_names_and_aliases.add(al)
                if al not in by_name:
                    by_name[al] = entry
    return catalog, by_id, by_name, all_names_and_aliases


def _extract_item_attributes(raw_tags: Optional[str], raw_note: Optional[str]) -> list[str]:
    meta_flags = {"dringend", "angebot", "wenn's passt", "wenns passt"}
    labels: list[str] = []
    if raw_tags:
        parsed = None
        try:
            parsed = json.loads(raw_tags)
        except Exception:
            parsed = [part.strip() for part in str(raw_tags).split(",") if part.strip()]
        if isinstance(parsed, dict):
            for field in ("variants", "custom_notes", "attributes"):
                vals = parsed.get(field)
                if isinstance(vals, list):
                    for v in vals:
                        s = str(v).strip()
                        if s and s.lower() not in meta_flags:
                            labels.append(s)
        elif isinstance(parsed, list):
            for v in parsed:
                s = str(v).strip()
                if s and s.lower() not in meta_flags:
                    labels.append(s)
    if raw_note:
        note_clean = str(raw_note).strip()
        if note_clean and note_clean.lower() not in meta_flags and len(note_clean) <= 40:
            labels.append(note_clean)
    # Deduplicate per item preserving order
    seen: set[str] = set()
    out: list[str] = []
    for lbl in labels:
        kl = lbl.lower()
        if kl not in seen:
            seen.add(kl)
            out.append(lbl)
    return out


@app.get("/api/admin/trends")
def get_admin_trends(db: Session = Depends(get_db), admin: models.User = Depends(get_admin_user)):
    """Purely global, anonymized trend & catalog expansion aggregations (zero user/list IDs)."""
    from collections import Counter, defaultdict

    _, tax_by_id, tax_by_name, all_known = _taxonomy_lookup_maps()

    all_items = db.query(models.Item).filter(models.Item.is_deleted == False).all()
    all_mappings = db.query(models.UserItemMapping).all()
    all_purchases = db.query(models.PurchaseEvent).all()

    # 1. Candidates for new icons & taxonomy (custom/non-taxonomy items appearing >= 2x)
    missing_counts: Counter = Counter()
    missing_display: Dict[str, str] = {}
    missing_cats: Dict[str, Counter] = defaultdict(Counter)

    for it in all_items:
        clean_name = (it.name or "").strip()
        kl = clean_name.lower()
        if len(kl) < 2 or kl in all_known:
            continue
        missing_counts[kl] += 1
        missing_display.setdefault(kl, clean_name)
        missing_cats[kl][normalize_category(it.category, clean_name)] += 1

    for m in all_mappings:
        if m.mapping_type != "article":
            continue
        clean_name = (m.preferred_name or "").strip()
        kl = clean_name.lower()
        if len(kl) < 2 or kl in all_known:
            continue
        missing_counts[kl] += 1
        missing_display.setdefault(kl, clean_name)
        missing_cats[kl][normalize_category(m.preferred_category, clean_name)] += 1

    missing_items = []
    for kl, cnt in missing_counts.most_common(25):
        if cnt < 2:
            continue
        suggested_cat = missing_cats[kl].most_common(1)[0][0] if missing_cats[kl] else DEFAULT_FALLBACK_CATEGORY
        missing_items.append({
            "name": missing_display[kl],
            "count": int(cnt),
            "suggested_category": suggested_cat,
        })
        if len(missing_items) >= 12:
            break

    # 2. Frequent category overrides on known taxonomy items
    override_counts: Counter = Counter()
    for m in all_mappings:
        if m.mapping_type != "article":
            continue
        tax = None
        if m.linked_taxonomy_id:
            tax = tax_by_id.get(str(m.linked_taxonomy_id).strip().lower())
        if not tax:
            tax = tax_by_name.get((m.lookup_key or "").strip().lower()) or tax_by_name.get((m.preferred_name or "").strip().lower())
        if not tax:
            continue
        default_cat = normalize_category(tax.get("category"), tax.get("name"))
        target_cat = normalize_category(m.preferred_category, tax.get("name"))
        if target_cat != default_cat:
            override_counts[(tax.get("name") or m.preferred_name, default_cat, target_cat)] += 1

    category_overrides = [
        {
            "item_name": item_name,
            "default_category": default_cat,
            "target_category": target_cat,
            "count": int(cnt),
        }
        for (item_name, default_cat, target_cat), cnt in override_counts.most_common(12)
    ]

    # 3. Popular attributes, variants & notes per item
    attr_counts_by_item: Dict[str, Counter] = defaultdict(Counter)
    attr_label_display: Dict[tuple[str, str], str] = {}
    attr_item_display: Dict[str, str] = {}
    attr_item_cat: Dict[str, str] = {}

    for it in all_items:
        clean_name = (it.name or "").strip()
        if not clean_name:
            continue
        attrs = _extract_item_attributes(it.tags, it.note)
        if not attrs:
            continue
        kl = clean_name.lower()
        attr_item_display.setdefault(kl, clean_name)
        attr_item_cat.setdefault(kl, normalize_category(it.category, clean_name))
        for lbl in attrs:
            ll = lbl.lower()
            attr_counts_by_item[kl][ll] += 1
            attr_label_display.setdefault((kl, ll), lbl)

    ranked_attr_items = sorted(
        attr_counts_by_item.items(),
        key=lambda kv: sum(kv[1].values()),
        reverse=True,
    )[:12]
    popular_attributes = []
    for kl, counter in ranked_attr_items:
        popular_attributes.append({
            "item_name": attr_item_display[kl],
            "category": attr_item_cat[kl],
            "attributes": [
                {"label": attr_label_display[(kl, ll)], "count": int(c)}
                for ll, c in counter.most_common(5)
            ],
        })

    # 4. Top purchased & out-of-stock hotspots
    purchased_counts: Counter = Counter()
    purchased_meta: Dict[str, tuple[str, str]] = {}
    seen_event_item_ids: set[str] = set()
    for ev in all_purchases:
        if ev.source_item_id:
            seen_event_item_ids.add(ev.source_item_id)
        clean_name = (ev.display_name or "").strip()
        if not clean_name:
            continue
        kl = clean_name.lower()
        purchased_counts[kl] += 1
        purchased_meta.setdefault(kl, (clean_name, normalize_category(ev.category, clean_name)))

    unavailable_counts: Counter = Counter()
    unavailable_meta: Dict[str, tuple[str, str]] = {}
    for it in all_items:
        clean_name = (it.name or "").strip()
        if not clean_name:
            continue
        kl = clean_name.lower()
        if it.status == "completed" and it.id not in seen_event_item_ids:
            purchased_counts[kl] += 1
            purchased_meta.setdefault(kl, (clean_name, normalize_category(it.category, clean_name)))
        elif it.status == "unavailable":
            unavailable_counts[kl] += 1
            unavailable_meta.setdefault(kl, (clean_name, normalize_category(it.category, clean_name)))

    top_purchased = [
        {"name": purchased_meta[kl][0], "category": purchased_meta[kl][1], "count": int(cnt)}
        for kl, cnt in purchased_counts.most_common(10)
    ]
    top_unavailable = [
        {"name": unavailable_meta[kl][0], "category": unavailable_meta[kl][1], "count": int(cnt)}
        for kl, cnt in unavailable_counts.most_common(10)
    ]

    return {
        "missing_items": missing_items,
        "category_overrides": category_overrides,
        "popular_attributes": popular_attributes,
        "top_purchased": top_purchased,
        "top_unavailable": top_unavailable,
    }


def _build_admin_prices_overview(db: Session, purge_expired: bool = True) -> dict:
    from collections import Counter

    now = datetime.now(timezone.utc)
    if purge_expired:
        purged = price_service.purge_expired_crowd_aggregates(db, now=now)
        if purged > 0:
            db.commit()

    catalog, tax_by_id, tax_by_name, _ = _taxonomy_lookup_maps()

    # Build display-name lookup for barcodes from user barcode mappings & items
    barcode_names: Dict[str, str] = {}
    for m in db.query(models.UserItemMapping).filter(models.UserItemMapping.mapping_type == "barcode").all():
        if m.lookup_key and m.preferred_name and m.lookup_key not in barcode_names:
            barcode_names[m.lookup_key] = m.preferred_name
    for it in db.query(models.Item).filter(models.Item.scanned_barcode != None, models.Item.is_deleted == False).all():
        clean_bc = "".join(ch for ch in (it.scanned_barcode or "") if ch.isdigit())
        if clean_bc and it.name and clean_bc not in barcode_names:
            barcode_names[clean_bc] = it.name

    aggregates = db.query(models.CrowdPriceAggregate).order_by(models.CrowdPriceAggregate.computed_at.desc()).all()
    active_medians = []
    active_article_keys: set[str] = set()
    global_median_article_count = 0

    for agg in aggregates:
        if not price_service.is_aggregate_fresh(agg, now=now):
            continue
        if agg.source == "crowd" and int(agg.contributor_count or 0) < price_service.MIN_CROWD_QUORUM:
            continue

        pk_type = agg.price_key_type
        pk = (agg.price_key or "").strip()
        pk_lower = pk.lower()
        p_count = int(getattr(agg, "pack_count", 1) or 1)

        if pk_type == "article":
            tax = tax_by_id.get(pk_lower) or tax_by_name.get(pk_lower)
            base_display = tax.get("name") if tax else pk.title()
            display_name = f"{base_display} · {p_count}er" if p_count > 1 else base_display
            if agg.source == "crowd":
                active_article_keys.add(pk_lower)
                if tax and tax.get("id"):
                    active_article_keys.add(str(tax["id"]).lower())
                if tax and tax.get("name"):
                    active_article_keys.add(str(tax["name"]).strip().lower())
                global_median_article_count += 1
        else:
            base_display = barcode_names.get(pk) or f"EAN {pk}"
            display_name = f"{base_display} · {p_count}er" if p_count > 1 else base_display
            if agg.source == "crowd":
                global_median_article_count += 1

        active_medians.append({
            "price_key_type": pk_type,
            "price_key": pk,
            "pack_count": p_count,
            "display_name": display_name,
            "median_price_eur": round(float(agg.median_price_eur), 2),
            "contributor_count": int(agg.contributor_count or 0),
            "source": agg.source,
            "updated_at": agg.computed_at.isoformat() if agg.computed_at else None,
        })

    reference_only_count = 0
    unpriced_tax_keys: set[str] = set()
    for entry in catalog:
        eid = str(entry.get("id") or "").strip().lower()
        ename = str(entry.get("name") or "").strip().lower()
        if eid in active_article_keys or ename in active_article_keys:
            continue
        ref = entry.get("reference_price_eur")
        if isinstance(ref, (int, float)) and ref > 0:
            reference_only_count += 1
        else:
            unpriced_tax_keys.add(ename)

    # Usage counts across purchased & active items to surface unpriced top items
    usage_counts: Counter = Counter()
    usage_meta: Dict[str, tuple[str, str]] = {}
    for ev in db.query(models.PurchaseEvent).all():
        n = (ev.display_name or "").strip()
        if n:
            kl = n.lower()
            usage_counts[kl] += 1
            usage_meta.setdefault(kl, (n, normalize_category(ev.category, n)))
    for it in db.query(models.Item).filter(models.Item.is_deleted == False).all():
        n = (it.name or "").strip()
        if n:
            kl = n.lower()
            usage_counts[kl] += 1
            usage_meta.setdefault(kl, (n, normalize_category(it.category, n)))

    unpriced_all_keys: set[str] = set(unpriced_tax_keys)
    unpriced_top_items = []
    for kl, cnt in usage_counts.most_common():
        tax = tax_by_name.get(kl)
        tax_id_lower = str(tax.get("id") or "").lower() if tax else ""
        tax_name_lower = str(tax.get("name") or "").strip().lower() if tax else kl
        has_global = (kl in active_article_keys) or (tax_id_lower in active_article_keys) or (tax_name_lower in active_article_keys)
        ref = tax.get("reference_price_eur") if tax else None
        has_ref = isinstance(ref, (int, float)) and ref > 0
        if not has_global and not has_ref:
            unpriced_all_keys.add(kl)
            if len(unpriced_top_items) < 15:
                name_disp, cat_disp = usage_meta[kl]
                unpriced_top_items.append({
                    "name": name_disp,
                    "category": cat_disp,
                    "usage_count": int(cnt),
                })

    return {
        "global_median_count": global_median_article_count,
        "reference_only_count": reference_only_count,
        "unpriced_count": len(unpriced_all_keys),
        "active_medians": active_medians,
        "unpriced_top_items": unpriced_top_items,
    }


@app.get("/api/admin/prices")
def get_admin_prices(db: Session = Depends(get_db), admin: models.User = Depends(get_admin_user)):
    return _build_admin_prices_overview(db, purge_expired=True)


@app.post("/api/admin/prices/recalculate")
def admin_recalculate_prices(db: Session = Depends(get_db), admin: models.User = Depends(get_admin_user)):
    summary = price_service.recalculate_all_crowd_aggregates(db)
    db.commit()
    overview = _build_admin_prices_overview(db, purge_expired=False)
    return {**summary, **overview}

class ResetPasswordConfirm(BaseModel):
    user_id: str
    token: str
    new_password: str

@app.post("/api/auth/reset-password")
def reset_password(payload: ResetPasswordConfirm, db: Session = Depends(get_db)):
    now_utc = datetime.now(timezone.utc)
    tokens = db.query(models.PasswordResetToken).filter(
        models.PasswordResetToken.user_id == payload.user_id,
        models.PasswordResetToken.is_used == False,
        models.PasswordResetToken.expires_at > now_utc
    ).all()

    valid_token = None
    for t in tokens:
        if auth.verify_password(payload.token, t.token):
            valid_token = t
            break

    if not valid_token:
        raise HTTPException(status_code=400, detail="Ungültiger oder abgelaufener Token")

    user = db.query(models.User).filter(models.User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")

    user.password_hash = auth.get_password_hash(payload.new_password)
    valid_token.is_used = True
    db.commit()

    return {"status": "ok", "message": "Passwort erfolgreich zurückgesetzt"}

# --- USER ENDPUNKTE ---

class UserUpdate(BaseModel):
    display_name: str
    settings_push_async_events: bool | None = None
    settings_push_new_items: bool | None = None
    settings_push_admin_pending_users: bool | None = None

class PasswordUpdate(BaseModel):
    old_password: str
    new_password: str

@app.get("/api/users/search", response_model=list[schemas.UserPublicResponse])
def search_users(
    q: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Sucht Benutzer nach E-Mail oder Anzeigename, exklusive dem aktuellen Benutzer."""
    if not q or len(q) < 2:
        return []

    search_term = f"%{q}%"
    users = db.query(models.User).filter(
        (models.User.id != current_user.id) &
        ((models.User.email.ilike(search_term)) | (models.User.display_name.ilike(search_term)))
    ).limit(10).all()

    return users

@app.get("/api/users/me", response_model=schemas.UserResponse)
def get_current_user_profile(current_user: models.User = Depends(auth.get_current_user)):
    """Gibt die Profildaten des aktuell eingeloggten Nutzers zurück."""
    return current_user

@app.put("/api/users/me", response_model=schemas.UserResponse)
def update_user_profile(
    user_update: schemas.UserUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Aktualisiert das Profil des Nutzers."""
    was_learning_enabled = bool(getattr(current_user, "route_learning_enabled", False))
    current_user.display_name = user_update.display_name
    fields = [
        'settings_push_async_events', 'settings_push_new_items', 'settings_push_completed_items',
        'settings_push_cleared_items', 'settings_push_shopping_started', 'settings_push_shopping_done',
        'settings_push_members', 'settings_push_quiet_hours', 'settings_push_quiet_start',
        'settings_push_quiet_end', 'settings_sound_enabled', 'settings_vibration_enabled',
        'settings_push_admin_pending_users', 'keep_screen_awake', 'haptic_feedback_enabled',
        'show_restock_suggestions', 'show_price_estimate', 'include_deposit_in_estimate',
        'route_learning_enabled'
    ]
    for f in fields:
        val = getattr(user_update, f, None)
        if val is not None:
            setattr(current_user, f, val)

    cleared_opt_lists: List[str] = []
    is_learning_now = bool(getattr(current_user, "route_learning_enabled", False))
    if was_learning_enabled and not is_learning_now:
        cleared_opt_lists = route_learning.clear_pending_suggestions_for_owner(db, current_user.id)

    db.commit()
    db.refresh(current_user)
    if was_learning_enabled and not is_learning_now:
        manager.dispatch_user(str(current_user.id), {
            "event": "ROUTE_OPTIMIZATION_RESOLVED",
            "payload": {"list_ids": cleared_opt_lists, "reason": "learning_disabled"},
        })
    return current_user

MAX_NOTIFICATIONS_PER_USER = 5


def _get_protected_route_opt_ids(db: Session, user_id: str, rows: List[models.Notification]) -> set[str]:
    """
    Identify active pending route_optimization notifications (at most 1 per list_id)
    so they are never evicted by history pruning.
    """
    pending_suggestions = (
        db.query(models.RouteOptimizationSuggestion)
        .filter(
            models.RouteOptimizationSuggestion.owner_user_id == user_id,
            models.RouteOptimizationSuggestion.status == "pending",
        )
        .all()
    )
    pending_by_id = {str(s.id): str(s.list_id) for s in pending_suggestions}
    if not pending_by_id:
        return set()

    protected_ids: set[str] = set()
    seen_list_ids: set[str] = set()
    for row in rows:
        if getattr(row, "event_type", None) != "route_optimization":
            continue
        sug_id = str(getattr(row, "suggestion_id", None) or "")
        if sug_id not in pending_by_id:
            continue
        lid = str(getattr(row, "list_id", None) or pending_by_id[sug_id])
        if lid in seen_list_ids:
            continue
        seen_list_ids.add(lid)
        protected_ids.add(str(row.id))
    return protected_ids


def prune_user_notifications(db: Session, user_id: str, keep: int = MAX_NOTIFICATIONS_PER_USER) -> int:
    """Keep the newest `keep` regular notifications while preserving pending route_optimization notifications."""
    rows = (
        db.query(models.Notification)
        .filter(models.Notification.user_id == user_id)
        .order_by(models.Notification.created_at.desc(), models.Notification.id.desc())
        .all()
    )
    protected_ids = _get_protected_route_opt_ids(db, user_id, rows)
    unprotected_rows = [row for row in rows if str(row.id) not in protected_ids]
    if len(unprotected_rows) <= keep:
        return 0
    for old_notif in unprotected_rows[keep:]:
        db.delete(old_notif)
    return len(unprotected_rows) - keep

def _strip_notification_emojis(text: str) -> str:
    if not text:
        return ""
    cleaned_chars = []
    for ch in text:
        cp = ord(ch)
        if (
            0x1F300 <= cp <= 0x1FAFF
            or 0x2600 <= cp <= 0x27BF
            or cp in (0xFE0E, 0xFE0F, 0x200D)
        ):
            continue
        cleaned_chars.append(ch)
    return " ".join("".join(cleaned_chars).split())


def _normalize_notification_title(title: str) -> str:
    clean = _strip_notification_emojis(title)
    if clean == "KaufSync Test":
        return "Kaufpilot Test"
    return clean

def _extract_list_id_from_action_url(action_url: Optional[str]) -> Optional[str]:
    if not action_url or not action_url.startswith("/list/"):
        return None
    tail = action_url[len("/list/"):].split("?")[0].strip("/")
    return tail or None

def create_and_prune_notification(
    db: Session,
    user_id: str,
    title: str,
    body: str,
    action_url: str | None = None,
    deduplicate: bool = True,
    event_type: str = "general"
) -> models.Notification:
    """Create (or replace/deduplicate) a notification for `user_id` with a fresh notification_id and enforce the 5-notification cap."""
    clean_title = _normalize_notification_title(title)
    clean_body = _strip_notification_emojis(body)
    if deduplicate:
        titles_to_replace = [clean_title]
        if clean_title == "Kaufpilot Test":
            titles_to_replace.extend(["KaufSync Test", "🛒 KaufSync Test", "🛒 Kaufpilot Test"])
        q = db.query(models.Notification).filter(
            models.Notification.user_id == user_id,
            models.Notification.title.in_(titles_to_replace),
        )
        if clean_title != "Kaufpilot Test":
            q = q.filter(models.Notification.action_url == action_url)
        q.delete(synchronize_session=False)

    notif = models.Notification(
        user_id=user_id,
        title=clean_title,
        body=clean_body,
        action_url=action_url,
        event_type=event_type or "general",
    )
    db.add(notif)
    db.flush()
    prune_user_notifications(db, user_id)
    return notif

@app.get("/api/notifications", response_model=list[schemas.NotificationResponse])
def get_notifications(unread_only: bool = False, db: Session = Depends(get_db), current_user: models.User = Depends(auth.get_current_user)):
    pruned = prune_user_notifications(db, current_user.id)
    if pruned > 0:
        db.commit()
    q = db.query(models.Notification).filter(models.Notification.user_id == current_user.id)
    if unread_only:
        q = q.filter(models.Notification.is_read == False)
    all_rows = q.order_by(models.Notification.created_at.desc(), models.Notification.id.desc()).all()
    protected_ids = _get_protected_route_opt_ids(db, current_user.id, all_rows)
    selected_rows: List[models.Notification] = []
    regular_count = 0
    for row in all_rows:
        if str(row.id) in protected_ids:
            selected_rows.append(row)
        elif regular_count < MAX_NOTIFICATIONS_PER_USER:
            selected_rows.append(row)
            regular_count += 1
    for row in selected_rows:
        row.title = _normalize_notification_title(row.title)
        row.body = _strip_notification_emojis(row.body)
    return selected_rows

@app.get("/api/notifications/{notification_id}", response_model=schemas.NotificationDetailResponse)
def get_notification_detail(notification_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(auth.get_current_user)):
    notification = db.query(models.Notification).filter(
        models.Notification.id == notification_id,
        models.Notification.user_id == current_user.id
    ).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    deep_link = notification.action_url or "/"
    return {
        "notification_id": notification.id,
        "title": _normalize_notification_title(notification.title),
        "body": _strip_notification_emojis(notification.body),
        "event_type": getattr(notification, "event_type", None) or "general",
        "list_id": getattr(notification, "list_id", None) or _extract_list_id_from_action_url(deep_link),
        "suggestion_id": getattr(notification, "suggestion_id", None),
        "deep_link_path": deep_link,
        "created_at": notification.created_at,
    }

@app.patch("/api/notifications/{notification_id}/read")
def read_notification(notification_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(auth.get_current_user)):
    notification = db.query(models.Notification).filter(models.Notification.id == notification_id, models.Notification.user_id == current_user.id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    notification.is_read = True
    db.commit()
    return {"status": "ok"}

@app.post("/api/notifications/mark-all-read")
def mark_all_notifications_read(db: Session = Depends(get_db), current_user: models.User = Depends(auth.get_current_user)):
    db.query(models.Notification).filter(models.Notification.user_id == current_user.id, models.Notification.is_read == False).update({"is_read": True})
    db.commit()
    return {"status": "ok"}

@app.delete("/api/notifications/clear-read")
def clear_read_notifications(db: Session = Depends(get_db), current_user: models.User = Depends(auth.get_current_user)):
    deleted = (
        db.query(models.Notification)
        .filter(models.Notification.user_id == current_user.id, models.Notification.is_read == True)
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"status": "ok", "deleted": deleted}

@app.delete("/api/notifications")
def clear_all_notifications(db: Session = Depends(get_db), current_user: models.User = Depends(auth.get_current_user)):
    rows = (
        db.query(models.Notification)
        .filter(models.Notification.user_id == current_user.id)
        .order_by(models.Notification.created_at.desc(), models.Notification.id.desc())
        .all()
    )
    protected_ids = _get_protected_route_opt_ids(db, current_user.id, rows)
    deleted = 0
    for row in rows:
        if str(row.id) not in protected_ids:
            db.delete(row)
            deleted += 1
    db.commit()
    return {"status": "ok", "deleted": deleted}

@app.post("/api/push/subscribe")
def subscribe_push(sub_data: schemas.PushSubscriptionCreate, db: Session = Depends(get_db), current_user: models.User = Depends(auth.get_current_user)):
    clean_endpoint = (sub_data.endpoint or "").strip()
    if not clean_endpoint:
        raise HTTPException(status_code=400, detail="Push-Endpunkt darf nicht leer sein")
    existing = db.query(models.PushSubscription).filter(
        models.PushSubscription.endpoint == clean_endpoint
    ).first()
    if not existing:
        new_sub = models.PushSubscription(
            user_id=current_user.id,
            endpoint=clean_endpoint,
            p256dh=sub_data.p256dh,
            auth=sub_data.auth
        )
        db.add(new_sub)
    else:
        existing.user_id = current_user.id
        existing.p256dh = sub_data.p256dh
        existing.auth = sub_data.auth
    db.commit()
    return {"status": "ok", "endpoint": clean_endpoint}

@app.delete("/api/push/unsubscribe")
def unsubscribe_push(
    endpoint: Optional[str] = Query(None),
    payload: Optional[dict] = Body(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    clean_endpoint = (endpoint or (payload or {}).get("endpoint") or "").strip()
    q = db.query(models.PushSubscription).filter(models.PushSubscription.user_id == current_user.id)
    if clean_endpoint:
        q = q.filter(models.PushSubscription.endpoint == clean_endpoint)
    deleted = q.delete(synchronize_session=False)
    db.commit()
    return {"status": "ok", "deleted": deleted}

@app.post("/api/push/fcm/register")
def register_fcm_token(
    payload: schemas.FcmTokenRegisterRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    clean_token = (payload.token or "").strip()
    if not clean_token:
        raise HTTPException(status_code=400, detail="FCM-Token darf nicht leer sein")
    platform = (payload.platform or "android").strip() or "android"

    existing = db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.token == clean_token).first()
    now = models.utc_now()
    if existing:
        existing.user_id = current_user.id
        existing.platform = platform
        existing.updated_at = now
    else:
        db.add(models.FcmDeviceToken(
            user_id=current_user.id,
            token=clean_token,
            platform=platform,
            created_at=now,
            updated_at=now,
        ))
    db.commit()
    return {"status": "ok"}

@app.delete("/api/push/fcm/unregister")
def unregister_fcm_token(
    token: Optional[str] = Query(None),
    payload: Optional[dict] = Body(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    clean_token = (token or (payload or {}).get("token") or "").strip()
    q = db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.user_id == current_user.id)
    if clean_token:
        q = q.filter(models.FcmDeviceToken.token == clean_token)
    deleted = q.delete(synchronize_session=False)
    db.commit()
    return {"status": "ok", "deleted": deleted}

@app.post("/api/push/test")
async def test_push_notification(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if not VAPID_PRIVATE_KEY or not VAPID_PUBLIC_KEY:
        init_vapid_keys()

    notif = create_and_prune_notification(
        db,
        user_id=current_user.id,
        title="Kaufpilot Test",
        body="Benachrichtigungen funktionieren einwandfrei!",
        action_url="/",
        event_type="test",
    )
    db.commit()

    web_subs = db.query(models.PushSubscription).filter(models.PushSubscription.user_id == current_user.id).all()
    web_push_sent = 0
    web_push_failed = 0
    web_payload = {
        "id": notif.id,
        "notification_id": notif.id,
        "title": notif.title,
        "body": notif.body,
        "url": notif.action_url,
    }
    for sub in web_subs:
        ok = send_push_notification(
            {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
            web_payload,
        )
        if ok:
            web_push_sent += 1
        else:
            web_push_failed += 1

    fcm_tokens = db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.user_id == current_user.id).all()
    for dev in fcm_tokens:
        background_tasks.add_task(send_fcm_wakeup, dev.token, notif.id, "test")

    manager.dispatch_user(str(current_user.id), {
        "event": "NEW_NOTIFICATION",
        "payload": {
            "id": notif.id,
            "notification_id": notif.id,
            "title": notif.title,
            "body": notif.body,
            "url": notif.action_url
        }
    })
    return {
        "status": "ok",
        "notification_id": notif.id,
        "subscriptions_count": len(web_subs),
        "web_push_sent": web_push_sent,
        "web_push_failed": web_push_failed,
        "vapid_configured": bool(VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY),
        "fcm_tokens_count": len(fcm_tokens),
        "message": "Testbenachrichtigung gesendet"
    }

@app.put("/api/users/me/password")
def change_password(
    password_data: PasswordUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Ändert das Passwort des Nutzers nach erfolgreicher Überprüfung des alten Passworts."""
    # Altes Passwort verifizieren
    if not auth.verify_password(password_data.old_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Das alte Passwort ist inkorrekt")
    
    # Neues Passwort hashen und speichern
    current_user.password_hash = auth.get_password_hash(password_data.new_password)
    db.commit()
    return {"status": "ok", "message": "Passwort erfolgreich geändert"}

def _permanently_delete_user_account(db: Session, target_user: models.User):
    """Permanently removes a user account: transfers shared lists, deletes sole-owner lists, anonymizes logs, and cleans up all user-owned records."""
    user_id = target_user.id

    # Eigene Listen behandeln (Übertragen oder Löschen)
    created_lists = db.query(models.List).filter(models.List.created_by == user_id).all()
    for l in created_lists:
        remaining_members = [m for m in l.members if m.id != user_id]
        if remaining_members:
            # An das dienstälteste verbleibende Mitglied übertragen
            longest_standing = min(remaining_members, key=lambda u: u.created_at or datetime.max)
            l.created_by = longest_standing.id
            route_learning.clear_pending_suggestions_for_owner(db, user_id, list_id=l.id)
        else:
            # Keine weiteren Mitglieder: Liste komplett löschen
            db.query(models.Item).filter(models.Item.list_id == l.id).delete(synchronize_session=False)
            db.query(models.ActivityLog).filter(models.ActivityLog.list_id == l.id).delete(synchronize_session=False)
            db.query(models.ListInvitation).filter(models.ListInvitation.list_id == l.id).delete(synchronize_session=False)
            db.query(models.ListJoinRequest).filter(models.ListJoinRequest.list_id == l.id).delete(synchronize_session=False)
            db.query(models.ListLoyaltyCard).filter(models.ListLoyaltyCard.list_id == l.id).delete(synchronize_session=False)
            db.query(models.ListPaybackLink).filter(models.ListPaybackLink.list_id == l.id).delete(synchronize_session=False)
            db.query(models.PurchaseEvent).filter(models.PurchaseEvent.list_id == l.id).delete(synchronize_session=False)
            db.query(models.SuggestionSnooze).filter(models.SuggestionSnooze.list_id == l.id).delete(synchronize_session=False)
            db.query(models.RouteCheckoffObservation).filter(models.RouteCheckoffObservation.list_id == l.id).delete(synchronize_session=False)
            db.query(models.RouteOptimizationSuggestion).filter(models.RouteOptimizationSuggestion.list_id == l.id).delete(synchronize_session=False)
            db.query(models.Notification).filter(models.Notification.list_id == l.id).delete(synchronize_session=False)
            db.delete(l)

    # Nutzer aus allen Mitgliedschaften austragen
    db.execute(models.list_members.delete().where(models.list_members.c.user_id == user_id))

    # Nutzer in verbleibenden Aktivitäts-Logs und Items anonymisieren
    db.query(models.ActivityLog).filter(models.ActivityLog.user_id == user_id).update(
        {models.ActivityLog.user_id: None}, synchronize_session=False
    )
    db.query(models.Item).filter(models.Item.last_modified_by == user_id).update(
        {models.Item.last_modified_by: None}, synchronize_session=False
    )

    # Verknüpfte Einträge des Nutzers löschen
    db.query(models.ListInvitation).filter(
        (models.ListInvitation.inviter_id == user_id) | (models.ListInvitation.invitee_id == user_id)
    ).delete(synchronize_session=False)
    db.query(models.ListJoinRequest).filter(models.ListJoinRequest.user_id == user_id).delete(synchronize_session=False)
    db.query(models.PasswordResetToken).filter(models.PasswordResetToken.user_id == user_id).delete(synchronize_session=False)
    db.query(models.Notification).filter(models.Notification.user_id == user_id).delete(synchronize_session=False)
    db.query(models.PushSubscription).filter(models.PushSubscription.user_id == user_id).delete(synchronize_session=False)
    db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.user_id == user_id).delete(synchronize_session=False)
    db.query(models.ListLoyaltyCard).filter(models.ListLoyaltyCard.user_id == user_id).delete(synchronize_session=False)
    db.query(models.ListPaybackLink).filter(models.ListPaybackLink.user_id == user_id).delete(synchronize_session=False)
    db.query(models.UserPaybackCard).filter(models.UserPaybackCard.user_id == user_id).delete(synchronize_session=False)
    db.query(models.UserItemMapping).filter(models.UserItemMapping.user_id == user_id).delete(synchronize_session=False)
    db.query(models.RouteCheckoffObservation).filter(models.RouteCheckoffObservation.actor_user_id == user_id).delete(synchronize_session=False)
    db.query(models.RouteOptimizationSuggestion).filter(models.RouteOptimizationSuggestion.owner_user_id == user_id).delete(synchronize_session=False)
    user_templates = db.query(models.ShoppingTemplate).filter(models.ShoppingTemplate.user_id == user_id).all()
    for tmpl in user_templates:
        db.delete(tmpl)
    user_prices = db.query(models.UserItemPrice).filter(models.UserItemPrice.user_id == user_id).all()
    affected_price_keys = {(up.price_key_type, up.price_key) for up in user_prices}
    db.query(models.UserItemPrice).filter(models.UserItemPrice.user_id == user_id).delete(synchronize_session=False)
    db.flush()
    for pk_type, pk_val in affected_price_keys:
        price_service.recompute_crowd_aggregate(db, pk_type, pk_val)

    db.delete(target_user)
    db.commit()


@app.delete("/api/users/me")
def delete_account(
    req: schemas.DeleteAccountRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Löscht das Benutzerkonto dauerhaft und unwiderruflich nach Passwortprüfung."""
    # 1. Passwort prüfen
    if not auth.verify_password(req.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Das eingegebene Passwort ist nicht korrekt.")

    # 2. Schutz vor Löschung des einzigen Administrators
    if current_user.is_admin:
        admin_count = db.query(models.User).filter(models.User.is_admin == True).count()
        if admin_count <= 1:
            raise HTTPException(
                status_code=400,
                detail="Du bist der einzige Administrator. Bitte ernenne zuerst einen anderen Administrator, bevor du dein Konto löschst."
            )

    _permanently_delete_user_account(db, current_user)
    return {"status": "ok", "message": "Konto wurde dauerhaft gelöscht."}
    
# --- GESCHÜTZTE DATEN-ENDPUNKTE ---

@app.post("/api/lists", response_model=schemas.ListResponse)
async def create_list(
    list_data: schemas.ListCreate, 
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user) # SCHUTZ
):
    list_name = (list_data.name or "").strip()
    if not list_name:
        raise HTTPException(status_code=400, detail="Listenname darf nicht leer sein.")

    # Check if a list with the same name already exists for the user
    existing_list = db.query(models.List).filter(
        models.List.name == list_name,
        ((models.List.created_by == current_user.id) | (models.List.members.any(id=current_user.id)))
    ).first()
    if existing_list:
        return existing_list

    resolved_preset = resolve_store_preset(getattr(list_data, "store_preset", None), list_name)
    default_order = get_store_preset_order(resolved_preset, list_name)
    initial_order = (
        normalize_category_order(list_data.category_order, default_order)
        if getattr(list_data, "category_order", None)
        else default_order
    )

    new_list = models.List(
        name=list_name,
        icon_name=list_data.icon_name or "mdi-cart",
        created_by=current_user.id,  # Liste an User binden
        store_preset=resolved_preset,
        category_order_json=json.dumps(initial_order, ensure_ascii=False),
    )
    db.add(new_list)
    db.commit()
    db.refresh(new_list)
    _attach_list_realtime_metadata(new_list)
    manager.dispatch_user(str(current_user.id), {
        "event": "LIST_UPDATED"
    })
    dispatch_list_summary_to_members(db, new_list, action="list_created")
    return new_list

@app.get("/api/lists", response_model=list[schemas.ListResponse])
def get_lists(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    # Lade Listen, die der User selbst erstellt hat ODER in die er eingeladen wurde
    lists = db.query(models.List).filter(
        (models.List.created_by == current_user.id) | 
        (models.List.members.any(id=current_user.id))
    ).all()
    for lst in lists:
        _attach_list_realtime_metadata(lst)
    return sort_lists_by_recency(lists)

@app.get("/api/lists/{list_id}", response_model=schemas.ListResponse)
def get_single_list(
    list_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Liste")
    _attach_list_realtime_metadata(db_list)
    return db_list

@app.get("/api/invitations", response_model=list[schemas.ListInvitationResponse])
def get_invitations(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Gibt alle offenen Einladungen für den aktuellen Benutzer zurück."""
    invitations = db.query(models.ListInvitation).filter(
        models.ListInvitation.invitee_id == current_user.id,
        models.ListInvitation.status == "pending"
    ).all()

    # Optional fields anreichern
    for inv in invitations:
        inv.list_name = inv.list.name
        inv.inviter_name = inv.inviter.display_name

    return invitations

@app.delete("/api/lists/{list_id}")
async def delete_list(
    list_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    # Berechtigung prüfen: Nur Ersteller oder Mitglieder dürfen Items anlegen
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Liste")
        
    # Nur der Ersteller darf die Liste komplett löschen
    if db_list.created_by != current_user.id:
        # Alternativ: Nur Mitgliedschaft aufheben
        if current_user in db_list.members:
            db_list.members.remove(current_user)
            db.query(models.ListLoyaltyCard).filter(
                models.ListLoyaltyCard.list_id == list_id,
                models.ListLoyaltyCard.user_id == current_user.id
            ).delete(synchronize_session=False)
            db.query(models.ListPaybackLink).filter(
                models.ListPaybackLink.list_id == list_id,
                models.ListPaybackLink.user_id == current_user.id
            ).delete(synchronize_session=False)
            db.commit()
            manager.dispatch_user(str(current_user.id), {
                "event": "LIST_DELETED",
                "payload": {"list_id": list_id, "action": "member_left"}
            })
            manager.dispatch_user(str(current_user.id), {
                "event": "LIST_UPDATED",
                "payload": {"list_id": list_id, "action": "member_left"}
            })
            dispatch_list_summary_to_members(db, db_list, action="member_left")
            return {"status": "ok", "message": "Liste verlassen"}
        raise HTTPException(status_code=403, detail="Keine Berechtigung")
        
    affected_user_ids = {str(db_list.created_by)} if db_list.created_by else set()
    affected_user_ids.update(str(m.id) for m in (db_list.members or []) if m and m.id)

    db_list.members.clear()
    db.flush()

    db.query(models.Item).filter(models.Item.list_id == list_id).delete(synchronize_session=False)
    db.query(models.ActivityLog).filter(models.ActivityLog.list_id == list_id).delete(synchronize_session=False)
    db.query(models.ListInvitation).filter(models.ListInvitation.list_id == list_id).delete(synchronize_session=False)
    db.query(models.ListJoinRequest).filter(models.ListJoinRequest.list_id == list_id).delete(synchronize_session=False)
    db.query(models.ListLoyaltyCard).filter(models.ListLoyaltyCard.list_id == list_id).delete(synchronize_session=False)
    db.query(models.ListPaybackLink).filter(models.ListPaybackLink.list_id == list_id).delete(synchronize_session=False)
    db.query(models.PurchaseEvent).filter(models.PurchaseEvent.list_id == list_id).delete(synchronize_session=False)
    db.query(models.SuggestionSnooze).filter(models.SuggestionSnooze.list_id == list_id).delete(synchronize_session=False)
    db.query(models.RouteCheckoffObservation).filter(models.RouteCheckoffObservation.list_id == list_id).delete(synchronize_session=False)
    db.query(models.RouteOptimizationSuggestion).filter(models.RouteOptimizationSuggestion.list_id == list_id).delete(synchronize_session=False)
    db.query(models.Notification).filter(models.Notification.list_id == list_id).delete(synchronize_session=False)
    db.delete(db_list)
    db.commit()
    _active_shoppers_by_list.pop(str(list_id), None)

    for uid in affected_user_ids:
        manager.dispatch_user(uid, {
            "event": "LIST_DELETED",
            "payload": {"list_id": list_id, "action": "list_deleted"}
        })
        manager.dispatch_user(uid, {
            "event": "ROUTE_OPTIMIZATION_RESOLVED",
            "payload": {"list_id": list_id, "reason": "list_deleted"}
        })
        manager.dispatch_user(uid, {
            "event": "LIST_UPDATED"
        })

    return {"status": "ok", "message": "Liste erfolgreich gelöscht"}


def _emit_route_learning_ws_events(
    owner_user_id: Optional[str],
    suggestion: Optional[models.RouteOptimizationSuggestion],
    notif: Optional[models.Notification],
    invalidated_pending: bool,
    list_id: str,
):
    """
    Notify the list owner in real time via WebSocket ONLY when an optimization suggestion is created
    or retracted. Strictly NEVER dispatches OS/Android FCM or PWA Web Push notifications.
    """
    if not owner_user_id:
        return
    owner_id = str(owner_user_id)
    if suggestion and notif:
        manager.dispatch_user(owner_id, {
            "event": "NEW_NOTIFICATION",
            "payload": {
                "id": notif.id,
                "notification_id": notif.id,
                "event_type": "route_optimization",
                "list_id": list_id,
                "suggestion_id": suggestion.id,
                "title": notif.title,
                "body": notif.body,
                "url": notif.action_url,
            },
        })
        manager.dispatch_user(owner_id, {
            "event": "ROUTE_OPTIMIZATION_CREATED",
            "payload": {
                "suggestion_id": suggestion.id,
                "list_id": list_id,
            },
        })
    elif invalidated_pending:
        manager.dispatch_user(owner_id, {
            "event": "ROUTE_OPTIMIZATION_RESOLVED",
            "payload": {
                "list_id": list_id,
                "reason": "session_invalidated",
            },
        })


@app.put("/api/lists/{list_id}/aisle-order", response_model=schemas.ListResponse)
def update_list_aisle_order(
    list_id: str,
    payload: schemas.ListAisleOrderUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """Update a list's aisle category order, apply a store template, or reset to market default."""
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Liste")

    is_template_or_reset = bool(payload.reset_to_default) or (
        payload.store_preset is not None and not payload.category_order
    )

    if payload.reset_to_default:
        if payload.store_preset is not None:
            target_preset = resolve_store_preset(payload.store_preset)
            new_order = get_store_preset_order(target_preset, None)
        else:
            target_preset = resolve_store_preset(db_list.store_preset, db_list.name)
            new_order = get_store_preset_order(target_preset, db_list.name)
        db_list.store_preset = target_preset
    elif payload.store_preset is not None and not payload.category_order:
        target_preset = resolve_store_preset(payload.store_preset)
        new_order = get_store_preset_order(target_preset, None)
        db_list.store_preset = target_preset
    elif payload.category_order:
        if payload.store_preset is not None:
            db_list.store_preset = resolve_store_preset(payload.store_preset)
        new_order = normalize_category_order(payload.category_order, db_list.category_order)
    else:
        new_order = db_list.category_order

    saved_order = db_list.set_category_order(new_order)
    invalidated = route_learning.resolve_pending_suggestion_on_manual_order_change(
        db,
        db_list,
        saved_order,
        force_invalidate=is_template_or_reset,
    )
    db.commit()
    db.refresh(db_list)
    _attach_list_realtime_metadata(db_list)

    ws_payload = {
        "list_id": db_list.id,
        "store_preset": db_list.store_preset,
        "category_order": saved_order,
    }
    manager.dispatch(db_list.id, {"event": "AISLE_ORDER_UPDATED", "payload": ws_payload})
    dispatch_list_summary_to_members(db, db_list, action="aisle_order_updated")
    if invalidated and db_list.created_by:
        manager.dispatch_user(str(db_list.created_by), {
            "event": "ROUTE_OPTIMIZATION_RESOLVED",
            "payload": {"list_id": db_list.id, "reason": "manual_update"},
        })
    return db_list


def _serialize_route_suggestion(
    sug: models.RouteOptimizationSuggestion,
    db_list: models.List,
) -> dict:
    return {
        "id": sug.id,
        "suggestion_id": sug.id,
        "list_id": sug.list_id,
        "list_name": db_list.name,
        "store_preset": getattr(db_list, "store_preset", None),
        "owner_user_id": sug.owner_user_id,
        "proposed_order": sug.proposed_order,
        "current_order_snapshot": sug.current_order_snapshot,
        "sample_sessions_count": int(sug.sample_sessions_count or 0),
        "status": sug.status,
        "created_at": sug.created_at,
        "resolved_at": sug.resolved_at,
    }


@app.get("/api/route-optimizations", response_model=List[schemas.RouteOptimizationSuggestionResponse])
def get_pending_route_optimizations(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """Return pending route optimization suggestions owned by the authenticated user."""
    if not getattr(current_user, "route_learning_enabled", False):
        return []

    rows = (
        db.query(models.RouteOptimizationSuggestion, models.List)
        .join(models.List, models.List.id == models.RouteOptimizationSuggestion.list_id)
        .filter(
            models.RouteOptimizationSuggestion.owner_user_id == current_user.id,
            models.RouteOptimizationSuggestion.status == "pending",
            models.List.created_by == current_user.id,
        )
        .order_by(models.RouteOptimizationSuggestion.created_at.desc())
        .all()
    )
    return [_serialize_route_suggestion(sug, lst) for sug, lst in rows]


@app.post("/api/route-optimizations/{suggestion_id}/apply", response_model=schemas.ListResponse)
def apply_route_optimization(
    suggestion_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """Apply a pending route optimization suggestion (strictly restricted to the list owner)."""
    sug = (
        db.query(models.RouteOptimizationSuggestion)
        .filter(models.RouteOptimizationSuggestion.id == suggestion_id)
        .first()
    )
    if not sug:
        raise HTTPException(status_code=404, detail="Optimierungsvorschlag nicht gefunden")

    db_list = db.query(models.List).filter(models.List.id == sug.list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    if db_list.created_by != current_user.id or sug.owner_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Nur der Listen-Ersteller darf diesen Laufweg übernehmen")

    saved_order = db_list.set_category_order(sug.proposed_order)
    sug.status = "applied"
    sug.resolved_at = models.utc_now()

    db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
        models.Notification.event_type == "route_optimization",
        models.Notification.suggestion_id == sug.id,
    ).delete(synchronize_session=False)

    db.commit()
    db.refresh(db_list)
    _attach_list_realtime_metadata(db_list)

    manager.dispatch(db_list.id, {
        "event": "AISLE_ORDER_UPDATED",
        "payload": {
            "list_id": db_list.id,
            "store_preset": db_list.store_preset,
            "category_order": saved_order,
        },
    })
    dispatch_list_summary_to_members(db, db_list, action="aisle_order_updated")
    manager.dispatch_user(str(current_user.id), {
        "event": "ROUTE_OPTIMIZATION_RESOLVED",
        "payload": {
            "suggestion_id": sug.id,
            "list_id": db_list.id,
            "status": "applied",
        },
    })
    return db_list


@app.post("/api/route-optimizations/{suggestion_id}/dismiss")
def dismiss_route_optimization(
    suggestion_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """Dismiss a pending route optimization suggestion and start per-list cooldown (owner-only)."""
    sug = (
        db.query(models.RouteOptimizationSuggestion)
        .filter(models.RouteOptimizationSuggestion.id == suggestion_id)
        .first()
    )
    if not sug:
        raise HTTPException(status_code=404, detail="Optimierungsvorschlag nicht gefunden")

    db_list = db.query(models.List).filter(models.List.id == sug.list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    if db_list.created_by != current_user.id or sug.owner_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Nur der Listen-Ersteller darf diesen Vorschlag verwerfen")

    sug.status = "dismissed"
    sug.resolved_at = models.utc_now()

    db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
        models.Notification.event_type == "route_optimization",
        models.Notification.suggestion_id == sug.id,
    ).delete(synchronize_session=False)

    db.commit()

    manager.dispatch_user(str(current_user.id), {
        "event": "ROUTE_OPTIMIZATION_RESOLVED",
        "payload": {
            "suggestion_id": sug.id,
            "list_id": db_list.id,
            "status": "dismissed",
        },
    })
    return {"status": "ok", "suggestion_id": sug.id}

# --- LOYALTY CARDS ENDPOINTS ---

def _cleanup_legacy_burger_buns_barcode_mappings():
    """One-time idempotent cleanup of corrupted auto-learned Burger Buns barcode mappings."""
    try:
        db = SessionLocal()
        try:
            db.query(models.UserItemMapping).filter(
                models.UserItemMapping.mapping_type == "barcode",
                models.UserItemMapping.preferred_name == "Burger Buns"
            ).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Legacy barcode mapping cleanup skipped: {e}")

_cleanup_legacy_burger_buns_barcode_mappings()

def _prune_legacy_notifications_backlog():
    """One-time startup pruning so every user has at most MAX_NOTIFICATIONS_PER_USER notifications."""
    try:
        db = SessionLocal()
        try:
            user_ids = [row[0] for row in db.query(models.Notification.user_id).distinct().all() if row[0]]
            total_pruned = 0
            for uid in user_ids:
                total_pruned += prune_user_notifications(db, uid)
            if total_pruned > 0:
                db.commit()
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Legacy notification pruning skipped: {e}")

_prune_legacy_notifications_backlog()

@app.get("/api/users/me/payback-card", response_model=schemas.PaybackCardWithLinksResponse)
def get_user_payback_card(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    card = db.query(models.UserPaybackCard).filter(
        models.UserPaybackCard.user_id == current_user.id
    ).first()
    links = db.query(models.ListPaybackLink).filter(
        models.ListPaybackLink.user_id == current_user.id,
        models.ListPaybackLink.enabled == True
    ).all()
    return {
        "card": card,
        "linked_list_ids": [lnk.list_id for lnk in links]
    }

@app.put("/api/users/me/payback-card", response_model=schemas.PaybackCardWithLinksResponse)
def upsert_user_payback_card(
    payload: schemas.PaybackCardUpsert,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    clean_val = (payload.code_value or "").strip()
    if not clean_val:
        raise HTTPException(status_code=400, detail="Kartennummer darf nicht leer sein")
    clean_fmt = (payload.code_format or "EAN_13").strip() or "EAN_13"

    card = db.query(models.UserPaybackCard).filter(
        models.UserPaybackCard.user_id == current_user.id
    ).first()
    if card:
        card.code_value = clean_val
        card.code_format = clean_fmt
        card.updated_at = models.utc_now()
    else:
        card = models.UserPaybackCard(
            user_id=current_user.id,
            code_value=clean_val,
            code_format=clean_fmt
        )
        db.add(card)
    db.commit()
    db.refresh(card)

    links = db.query(models.ListPaybackLink).filter(
        models.ListPaybackLink.user_id == current_user.id,
        models.ListPaybackLink.enabled == True
    ).all()
    return {
        "card": card,
        "linked_list_ids": [lnk.list_id for lnk in links]
    }

@app.delete("/api/users/me/payback-card")
def delete_user_payback_card(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db.query(models.ListPaybackLink).filter(
        models.ListPaybackLink.user_id == current_user.id
    ).delete(synchronize_session=False)
    db.query(models.UserPaybackCard).filter(
        models.UserPaybackCard.user_id == current_user.id
    ).delete(synchronize_session=False)
    db.commit()
    return {"status": "ok", "card": None, "linked_list_ids": []}

@app.put("/api/lists/{list_id}/payback-link")
def set_list_payback_link(
    list_id: str,
    payload: schemas.ListPaybackLinkUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung")

    if payload.enabled:
        card = db.query(models.UserPaybackCard).filter(
            models.UserPaybackCard.user_id == current_user.id
        ).first()
        if not card:
            raise HTTPException(status_code=400, detail="Bitte zuerst eine globale PAYBACK-Karte hinterlegen")

    link = db.query(models.ListPaybackLink).filter(
        models.ListPaybackLink.user_id == current_user.id,
        models.ListPaybackLink.list_id == list_id
    ).first()
    if link:
        link.enabled = bool(payload.enabled)
        link.updated_at = models.utc_now()
    else:
        link = models.ListPaybackLink(
            user_id=current_user.id,
            list_id=list_id,
            enabled=bool(payload.enabled)
        )
        db.add(link)
    db.commit()

    return {"status": "ok", "list_id": list_id, "enabled": bool(payload.enabled)}

@app.get("/api/loyalty-cards", response_model=List[schemas.LoyaltyCardResponse])
def get_user_loyalty_cards(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Liefert alle hinterlegten Bonuskarten des aktuell eingeloggten Nutzers."""
    cards = db.query(models.ListLoyaltyCard).filter(
        models.ListLoyaltyCard.user_id == current_user.id
    ).all()
    return cards

@app.get("/api/lists/{list_id}/loyalty-card", response_model=Optional[schemas.LoyaltyCardResponse])
def get_list_loyalty_card(
    list_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Liefert die für diese Liste hinterlegte persönliche Bonuskarte des Nutzers."""
    card = db.query(models.ListLoyaltyCard).filter(
        models.ListLoyaltyCard.user_id == current_user.id,
        models.ListLoyaltyCard.list_id == list_id
    ).first()
    return card

@app.put("/api/lists/{list_id}/loyalty-card", response_model=schemas.LoyaltyCardResponse)
def upsert_list_loyalty_card(
    list_id: str,
    payload: schemas.LoyaltyCardCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Hinterlegt oder aktualisiert die Bonuskarte für eine Liste (1:1 pro Nutzer & Liste)."""
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Liste")

    if not payload.code_value or not payload.code_value.strip():
        raise HTTPException(status_code=400, detail="Code-Wert darf nicht leer sein")

    code_format = (payload.code_format or "CODE_128").upper().strip()

    card = db.query(models.ListLoyaltyCard).filter(
        models.ListLoyaltyCard.user_id == current_user.id,
        models.ListLoyaltyCard.list_id == list_id
    ).first()

    now = datetime.now(timezone.utc)
    if card:
        card.code_value = payload.code_value.strip()
        card.code_format = code_format
        card.updated_at = now
    else:
        card = models.ListLoyaltyCard(
            id=models.generate_uuid(),
            user_id=current_user.id,
            list_id=list_id,
            code_value=payload.code_value.strip(),
            code_format=code_format,
            created_at=now,
            updated_at=now
        )
        db.add(card)

    db.commit()
    db.refresh(card)
    return card

@app.delete("/api/lists/{list_id}/loyalty-card")
def delete_list_loyalty_card(
    list_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Löscht die hinterlegte Bonuskarte für die angegebene Liste."""
    card = db.query(models.ListLoyaltyCard).filter(
        models.ListLoyaltyCard.user_id == current_user.id,
        models.ListLoyaltyCard.list_id == list_id
    ).first()
    if not card:
        return {"status": "ok", "message": "Keine Bonuskarte vorhanden"}

    db.delete(card)
    db.commit()
    return {"status": "ok", "message": "Bonuskarte gelöscht"}

# --- CONSUMPTION CYCLES & SUGGESTIONS ---

def format_cadence_text(median_days: int) -> str:
    m = round(median_days)
    if m <= 1:
        return "Täglich"
    if m < 6:
        return f"Alle ~{m} Tage"
    if 6 <= m <= 8:
        return "Wöchentlich"
    if 12 <= m <= 16:
        return "Meist alle 2 Wochen"
    if 19 <= m <= 23:
        return "Meist alle 3 Wochen"
    if 27 <= m <= 35:
        return "Meist monatlich"
    if m > 35 and m % 7 <= 2:
        return f"Alle ~{round(m / 7)} Wochen"
    return f"Alle ~{m} Tage"

def calculate_median(numbers: List[int]) -> int:
    if not numbers:
        return 0
    s = sorted(numbers)
    mid = len(s) // 2
    if len(s) % 2 != 0:
        return s[mid]
    return round((s[mid - 1] + s[mid]) / 2)

def _resolve_taxonomy_canonical(name_or_key: str) -> Optional[Dict[str, Any]]:
    """Resolves an item name, alias, or taxonomy ID to its canonical taxonomy entry."""
    if not name_or_key:
        return None
    key = name_or_key.strip()
    lower = key.lower()
    tax = recipe_service.get_taxonomy()
    if not tax:
        return None
    for entry in tax:
        if entry.get("id") == key or (entry.get("name") or "").lower() == lower:
            return entry
    for entry in tax:
        if any((a or "").lower() == lower for a in entry.get("aliases", [])):
            return entry
    return None

def record_purchase_event(db: Session, list_id: str, item_name: str, category: str = DEFAULT_FALLBACK_CATEGORY, source_item_id: Optional[str] = None):
    if not list_id or not item_name:
        return
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    article_key = item_name.strip().lower()
    canon = _resolve_taxonomy_canonical(item_name)

    existing = db.query(models.PurchaseEvent).filter(
        models.PurchaseEvent.list_id == list_id,
        models.PurchaseEvent.article_key == article_key,
        models.PurchaseEvent.purchased_date == today_str
    ).first()
    if not existing:
        pe = models.PurchaseEvent(
            list_id=list_id,
            article_key=article_key,
            display_name=(canon.get("name") if canon else None) or item_name.strip(),
            category=(canon.get("category") if canon else None) or normalize_category(category, item_name=item_name),
            icon=canon.get("icon") if canon else None,
            purchased_date=today_str,
            source_item_id=source_item_id
        )
        db.add(pe)

    # Clear active snoozes for this article (matching raw name, canonical taxonomy ID, and canonical name)
    snooze_keys = {article_key}
    if canon:
        if canon.get("id"):
            snooze_keys.add(canon["id"].lower())
        if canon.get("name"):
            snooze_keys.add(canon["name"].lower())
    db.query(models.SuggestionSnooze).filter(
        models.SuggestionSnooze.list_id == list_id,
        models.SuggestionSnooze.article_key.in_(list(snooze_keys))
    ).delete(synchronize_session=False)

def retract_purchase_event(db: Session, list_id: str, source_item_id: str):
    if not list_id or not source_item_id:
        return
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    db.query(models.PurchaseEvent).filter(
        models.PurchaseEvent.list_id == list_id,
        models.PurchaseEvent.source_item_id == source_item_id,
        models.PurchaseEvent.purchased_date == today_str
    ).delete(synchronize_session=False)

@app.get("/api/lists/{list_id}/purchases", response_model=List[schemas.PurchaseEventResponse])
def get_list_purchases(
    list_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung")

    events = db.query(models.PurchaseEvent).filter(
        models.PurchaseEvent.list_id == list_id
    ).order_by(models.PurchaseEvent.purchased_date.desc()).all()
    return events

@app.get("/api/lists/{list_id}/suggestions", response_model=List[schemas.DueSuggestionResponse])
def get_due_suggestions(
    list_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung")

    if hasattr(current_user, 'show_restock_suggestions') and not current_user.show_restock_suggestions:
        return []

    now = datetime.now(timezone.utc)
    today_str = now.strftime("%Y-%m-%d")

    active_items = db.query(models.Item).filter(
        models.Item.list_id == list_id,
        models.Item.status != "completed",
        models.Item.is_deleted == False
    ).all()
    active_keys = set()
    for item in active_items:
        if item.name:
            active_keys.add(item.name.strip().lower())
            canon_active = _resolve_taxonomy_canonical(item.name)
            if canon_active:
                if canon_active.get("id"):
                    active_keys.add(canon_active["id"].lower())
                if canon_active.get("name"):
                    active_keys.add(canon_active["name"].lower())

    snoozes = db.query(models.SuggestionSnooze).filter(
        models.SuggestionSnooze.list_id == list_id,
        models.SuggestionSnooze.snoozed_until > now
    ).all()
    snoozed_keys = set()
    for s in snoozes:
        sk = s.article_key.lower()
        snoozed_keys.add(sk)
        canon_sn = _resolve_taxonomy_canonical(s.article_key)
        if canon_sn:
            if canon_sn.get("id"):
                snoozed_keys.add(canon_sn["id"].lower())
            if canon_sn.get("name"):
                snoozed_keys.add(canon_sn["name"].lower())

    events = db.query(models.PurchaseEvent).filter(
        models.PurchaseEvent.list_id == list_id
    ).all()

    grouped = {}
    for ev in events:
        raw_ak = ev.article_key.lower()
        canon_ev = _resolve_taxonomy_canonical(ev.display_name or ev.article_key)
        group_key = canon_ev["id"].lower() if canon_ev and canon_ev.get("id") else raw_ak
        if group_key not in grouped:
            grouped[group_key] = {
                "article_key": ev.article_key,
                "canonical_keys": {raw_ak, group_key},
                "display_name": (canon_ev.get("name") if canon_ev else None) or ev.display_name,
                "category": (canon_ev.get("category") if canon_ev else None) or normalize_category(ev.category, item_name=ev.display_name or ev.article_key),
                "icon": (canon_ev.get("icon") if canon_ev else None) or ev.icon,
                "dates": set()
            }
        grouped[group_key]["dates"].add(ev.purchased_date)
        grouped[group_key]["canonical_keys"].add(raw_ak)
        if ev.display_name:
            grouped[group_key]["canonical_keys"].add(ev.display_name.strip().lower())
            if not canon_ev:
                grouped[group_key]["display_name"] = ev.display_name
        if ev.category and ev.category not in ("Sonstiges", DEFAULT_FALLBACK_CATEGORY) and not canon_ev:
            grouped[group_key]["category"] = normalize_category(ev.category, item_name=ev.display_name or ev.article_key)
        if ev.icon and not canon_ev:
            grouped[group_key]["icon"] = ev.icon

    today_date = datetime.strptime(today_str, "%Y-%m-%d").date()
    suggestions = []

    for ak, data in grouped.items():
        all_keys = data["canonical_keys"] | {data["display_name"].lower()}
        if all_keys & active_keys:
            continue
        if all_keys & snoozed_keys:
            continue

        unique_dates = sorted(list(data["dates"]))
        if len(unique_dates) < 3:
            continue

        recent_dates = unique_dates[-12:]
        intervals = []
        for i in range(len(recent_dates) - 1):
            d1 = datetime.strptime(recent_dates[i], "%Y-%m-%d").date()
            d2 = datetime.strptime(recent_dates[i + 1], "%Y-%m-%d").date()
            diff = (d2 - d1).days
            if 1 <= diff <= 180:
                intervals.append(diff)

        if len(intervals) < 2:
            continue

        median_cycle = max(1, calculate_median(intervals))
        last_date_str = recent_dates[-1]
        last_date = datetime.strptime(last_date_str, "%Y-%m-%d").date()
        days_since = (today_date - last_date).days

        if days_since < 1:
            continue

        if days_since < (median_cycle * 0.85):
            continue

        max_stale = max(median_cycle * 3, 60)
        if days_since > max_stale:
            continue

        urgency_score = days_since / median_cycle
        suggestions.append({
            "article_key": data["article_key"],
            "display_name": data["display_name"],
            "category": data["category"],
            "icon": data["icon"],
            "median_cycle_days": median_cycle,
            "days_since_last_purchase": days_since,
            "urgency_score": urgency_score,
            "last_purchased_at": last_date_str,
            "cadence_text": format_cadence_text(median_cycle)
        })

    suggestions.sort(key=lambda s: s["urgency_score"], reverse=True)
    return suggestions[:10]

@app.post("/api/lists/{list_id}/suggestions/snooze")
def snooze_suggestion(
    list_id: str,
    req: schemas.SnoozeRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung")

    days = req.days if req.days and req.days > 0 else 3
    snoozed_until = datetime.now(timezone.utc) + timedelta(days=days)
    ak = req.article_key.strip().lower()

    existing = db.query(models.SuggestionSnooze).filter(
        models.SuggestionSnooze.list_id == list_id,
        models.SuggestionSnooze.article_key == ak
    ).first()
    if existing:
        existing.snoozed_until = snoozed_until
    else:
        snooze = models.SuggestionSnooze(
            list_id=list_id,
            article_key=ak,
            snoozed_until=snoozed_until
        )
        db.add(snooze)
    db.commit()
    return {"status": "ok", "snoozed_until": snoozed_until.isoformat()}

# --- PERSONAL LEARNABLE ITEM MAPPINGS (STRICTLY PER-USER) ---

def _serialize_user_mappings(db: Session, user_id: str) -> List[Dict[str, Any]]:
    rows = db.query(models.UserItemMapping).filter(models.UserItemMapping.user_id == user_id).all()
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "mapping_type": r.mapping_type,
            "lookup_key": r.lookup_key,
            "preferred_name": r.preferred_name,
            "preferred_category": r.preferred_category,
            "preferred_icon": r.preferred_icon,
            "linked_taxonomy_id": r.linked_taxonomy_id,
        }
        for r in rows
    ]

def _upsert_single_user_mapping(db: Session, user_id: str, data: schemas.UserItemMappingUpsert) -> models.UserItemMapping:
    m_type = (data.mapping_type or "article").strip().lower()
    if m_type not in ("article", "barcode"):
        raise HTTPException(status_code=400, detail="Ungültiger Zuordnungstyp")
    l_key = (data.lookup_key or "").strip()
    if m_type == "article":
        l_key = l_key.lower()
    if not l_key:
        raise HTTPException(status_code=400, detail="lookup_key darf nicht leer sein")

    existing = db.query(models.UserItemMapping).filter(
        models.UserItemMapping.user_id == user_id,
        models.UserItemMapping.mapping_type == m_type,
        models.UserItemMapping.lookup_key == l_key
    ).first()

    norm_pref_cat = normalize_category(data.preferred_category, item_name=data.preferred_name, taxonomy_id=data.linked_taxonomy_id)
    if existing:
        existing.preferred_name = data.preferred_name.strip()
        existing.preferred_category = norm_pref_cat
        existing.preferred_icon = data.preferred_icon
        existing.linked_taxonomy_id = data.linked_taxonomy_id
        existing.updated_at = datetime.now(timezone.utc)
        return existing

    created = models.UserItemMapping(
        user_id=user_id,
        mapping_type=m_type,
        lookup_key=l_key,
        preferred_name=data.preferred_name.strip(),
        preferred_category=norm_pref_cat,
        preferred_icon=data.preferred_icon,
        linked_taxonomy_id=data.linked_taxonomy_id
    )
    db.add(created)
    return created

@app.get("/api/users/me/item-mappings", response_model=List[schemas.UserItemMappingResponse])
def get_my_item_mappings(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    return db.query(models.UserItemMapping).filter(
        models.UserItemMapping.user_id == current_user.id
    ).order_by(models.UserItemMapping.updated_at.desc()).all()

@app.put("/api/users/me/item-mappings", response_model=schemas.UserItemMappingResponse)
def upsert_my_item_mapping(
    payload: schemas.UserItemMappingUpsert,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    row = _upsert_single_user_mapping(db, current_user.id, payload)
    db.commit()
    db.refresh(row)
    return row

@app.post("/api/users/me/item-mappings/sync", response_model=List[schemas.UserItemMappingResponse])
def sync_my_item_mappings(
    req: schemas.UserItemMappingSyncRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    for item in req.mappings:
        _upsert_single_user_mapping(db, current_user.id, item)
    db.commit()
    return db.query(models.UserItemMapping).filter(
        models.UserItemMapping.user_id == current_user.id
    ).order_by(models.UserItemMapping.updated_at.desc()).all()

@app.delete("/api/users/me/item-mappings/{mapping_id}")
def delete_my_item_mapping(
    mapping_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    row = db.query(models.UserItemMapping).filter(
        models.UserItemMapping.id == mapping_id,
        models.UserItemMapping.user_id == current_user.id
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Zuordnung nicht gefunden")
    db.delete(row)
    db.commit()
    return {"status": "ok"}

@app.delete("/api/users/me/item-mappings")
def reset_my_item_mappings(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    deleted = db.query(models.UserItemMapping).filter(
        models.UserItemMapping.user_id == current_user.id
    ).delete(synchronize_session=False)
    db.commit()
    return {"status": "ok", "deleted": deleted}

# --- REUSABLE SHOPPING TEMPLATES (3.4) ---

def _validate_and_build_template_items(template_id: str, items_input: List[schemas.TemplateItemInput]):
    if not items_input or len(items_input) == 0:
        raise HTTPException(status_code=400, detail="Eine Vorlage benötigt mindestens einen Artikel.")
    rows = []
    for idx, item in enumerate(items_input):
        name = (item.name or "").strip()
        if not name:
            continue
        variants = [str(v).strip() for v in (item.variants or []) if str(v).strip()]
        meta_tags = [str(m).strip() for m in (item.meta_tags or []) if str(m).strip()]
        rows.append(models.TemplateItem(
            id=item.id or models.generate_uuid(),
            template_id=template_id,
            name=name,
            quantity=max(1.0, float(item.quantity or 1.0)),
            unit=(item.unit or "Stk").strip() or "Stk",
            category=normalize_category(item.category, item_name=name, taxonomy_id=item.taxonomy_id),
            icon=item.icon,
            taxonomy_id=item.taxonomy_id,
            variants_json=json.dumps(variants, ensure_ascii=False) if variants else None,
            meta_tags_json=json.dumps(meta_tags, ensure_ascii=False) if meta_tags else None,
            order_index=idx
        ))
    if not rows:
        raise HTTPException(status_code=400, detail="Eine Vorlage benötigt mindestens einen gültigen Artikel.")
    return rows

@app.get("/api/templates", response_model=List[schemas.ShoppingTemplateResponse])
def get_my_templates(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    return db.query(models.ShoppingTemplate).filter(
        models.ShoppingTemplate.user_id == current_user.id
    ).order_by(models.ShoppingTemplate.updated_at.desc()).all()

@app.post("/api/templates", response_model=schemas.ShoppingTemplateResponse)
def create_template(
    req: schemas.ShoppingTemplateUpsert,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    clean_name = (req.name or "").strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Bitte gib einen Namen für die Vorlage ein.")
    tmpl = models.ShoppingTemplate(
        id=models.generate_uuid(),
        user_id=current_user.id,
        name=clean_name,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc)
    )
    tmpl.items = _validate_and_build_template_items(tmpl.id, req.items)
    db.add(tmpl)
    db.commit()
    db.refresh(tmpl)
    return tmpl

@app.put("/api/templates/{template_id}", response_model=schemas.ShoppingTemplateResponse)
def update_template(
    template_id: str,
    req: schemas.ShoppingTemplateUpsert,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    tmpl = db.query(models.ShoppingTemplate).filter(
        models.ShoppingTemplate.id == template_id,
        models.ShoppingTemplate.user_id == current_user.id
    ).first()
    if not tmpl:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden.")
    clean_name = (req.name or "").strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Bitte gib einen Namen für die Vorlage ein.")

    tmpl.name = clean_name
    tmpl.updated_at = datetime.now(timezone.utc)
    tmpl.items.clear()
    db.flush()
    new_items = _validate_and_build_template_items(tmpl.id, req.items)
    tmpl.items.extend(new_items)
    db.commit()
    db.refresh(tmpl)
    return tmpl

@app.delete("/api/templates/{template_id}")
def delete_template(
    template_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    tmpl = db.query(models.ShoppingTemplate).filter(
        models.ShoppingTemplate.id == template_id,
        models.ShoppingTemplate.user_id == current_user.id
    ).first()
    if not tmpl:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden.")
    db.delete(tmpl)
    db.commit()
    return {"status": "ok"}

# --- READONLY PUBLIC SHARING ---

@app.get("/api/public/list/{readonly_token}", response_model=schemas.PublicListResponse)
def get_public_list(
    readonly_token: str,
    db: Session = Depends(get_db)
):
    """Öffentlich zugängliche Nur-Lesen-Ansicht einer Einkaufsliste."""
    if not readonly_token or len(readonly_token) < 10:
        raise HTTPException(status_code=404, detail="Ungültiger Freigabelink")

    db_list = db.query(models.List).filter(
        models.List.readonly_token == readonly_token,
        models.List.readonly_enabled == True
    ).first()

    if not db_list:
        raise HTTPException(
            status_code=404,
            detail="Diese Liste ist nicht öffentlich freigegeben oder der Link wurde deaktiviert."
        )

    # Nur aktive (nicht gelöschte) Items
    active_items = [
        item for item in db_list.items 
        if not getattr(item, "is_deleted", False)
    ]

    return {
        "id": db_list.id,
        "name": db_list.name,
        "icon_name": db_list.icon_name,
        "category_order": json.dumps(db_list.category_order, ensure_ascii=False),
        "created_at": db_list.created_at,
        "items": active_items
    }

@app.post("/api/lists/{list_id}/readonly-link", response_model=schemas.ReadonlyLinkResponse)
def manage_readonly_link(
    list_id: str,
    payload: Optional[schemas.ReadonlyLinkToggleRequest] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Aktiviert oder verwaltet den Nur-Lesen Link einer Liste (nur Besitzer/Admin)."""
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    if db_list.created_by != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Nur der Listenbesitzer kann den Nur-Lesen Link verwalten.")

    # Generiere Token falls noch keiner existiert
    if not db_list.readonly_token:
        db_list.readonly_token = secrets.token_urlsafe(24)

    if payload and payload.enabled is not None:
        db_list.readonly_enabled = payload.enabled
    else:
        db_list.readonly_enabled = not db_list.readonly_enabled

    db.commit()
    db.refresh(db_list)
    return {
        "readonly_token": db_list.readonly_token,
        "readonly_enabled": db_list.readonly_enabled
    }

@app.delete("/api/lists/{list_id}/readonly-link", response_model=schemas.ReadonlyLinkResponse)
def disable_readonly_link(
    list_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Deaktiviert den Nur-Lesen Link einer Liste."""
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    if db_list.created_by != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Nur der Listenbesitzer kann den Nur-Lesen Link verwalten.")

    db_list.readonly_enabled = False
    db.commit()
    db.refresh(db_list)
    return {
        "readonly_token": db_list.readonly_token,
        "readonly_enabled": False
    }

@app.get("/api/lists/invite/{invite_token}")
def preview_list_invite(
    invite_token: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Read-only Einladungs-Vorschau ohne Items/Mitglieder offenzulegen und ohne Beitrittsanfrage auszulösen."""
    clean_code = (invite_token or "").strip().upper()
    if not clean_code:
        return {
            "status": "invalid",
            "list_name": "",
            "owner_name": None,
            "list_id": None,
        }

    db_list = db.query(models.List).filter(models.List.share_code == clean_code).first()
    if not db_list:
        return {
            "status": "invalid",
            "list_name": "",
            "owner_name": None,
            "list_id": None,
        }

    owner_name = None
    if db_list.creator and db_list.creator.display_name:
        owner_name = db_list.creator.display_name
    elif db_list.created_by:
        owner = db.query(models.User).filter(models.User.id == db_list.created_by).first()
        if owner and owner.display_name:
            owner_name = owner.display_name

    if current_user.id == db_list.created_by or any(m.id == current_user.id for m in (db_list.members or [])):
        return {
            "status": "already_member",
            "list_name": db_list.name,
            "owner_name": owner_name,
            "list_id": db_list.id,
        }

    existing_req = db.query(models.ListJoinRequest).filter(
        models.ListJoinRequest.list_id == db_list.id,
        models.ListJoinRequest.user_id == current_user.id,
        models.ListJoinRequest.status == "pending",
    ).first()
    if existing_req:
        return {
            "status": "pending_approval",
            "list_name": db_list.name,
            "owner_name": owner_name,
            "list_id": None,
        }

    return {
        "status": "can_request",
        "list_name": db_list.name,
        "owner_name": owner_name,
        "list_id": None,
    }


@app.post("/api/lists/join")
async def join_list(
    join_data: schemas.JoinListRequest, 
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    clean_code = (join_data.share_code or "").strip().upper()
    if not clean_code:
        raise HTTPException(status_code=404, detail="Ungültiger Einladungs-Link")
    # Liste anhand des Codes suchen
    db_list = db.query(models.List).filter(models.List.share_code == clean_code).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Ungültiger Einladungs-Link")
        
    # Prüfen ob man schon Mitglied oder sogar Besitzer ist
    if current_user.id == db_list.created_by or any(m.id == current_user.id for m in db_list.members):
        return {
            "status": "already_member",
            "list_id": db_list.id,
            "list_name": db_list.name,
            "message": "Du bist bereits Mitglied dieser Liste."
        }

    # Prüfen ob bereits eine offene Anfrage vorliegt
    existing_req = db.query(models.ListJoinRequest).filter(
        models.ListJoinRequest.list_id == db_list.id,
        models.ListJoinRequest.user_id == current_user.id,
        models.ListJoinRequest.status == "pending"
    ).first()
    if existing_req:
        return {
            "status": "pending_approval",
            "list_id": db_list.id,
            "list_name": db_list.name,
            "message": "Deine Beitrittsanfrage wartet noch auf Freigabe durch den Besitzer."
        }

    # Neue Anfrage erstellen
    new_req = models.ListJoinRequest(
        list_id=db_list.id,
        user_id=current_user.id,
        status="pending"
    )
    db.add(new_req)
    db.commit()

    # Push Notification & WS an den Besitzer der Liste
    owner = db.query(models.User).filter(models.User.id == db_list.created_by).first()
    if owner and owner.id != current_user.id:
        notif = create_and_prune_notification(
            db,
            user_id=owner.id,
            title="Neue Beitrittsanfrage",
            body=f"{current_user.display_name} möchte der Liste '{db_list.name}' beitreten.",
            action_url="/profile?tab=notifications",
            event_type="join_request",
        )
        db.commit()
        if is_user_push_enabled(owner, 'settings_push_members'):
            dispatch_user_push_notifications(
                background_tasks, db, owner.id, notif, event_type="join_request"
            )
        manager.dispatch_user(str(owner.id), {
            "event": "JOIN_REQUEST_RECEIVED",
            "payload": {
                "id": notif.id,
                "notification_id": notif.id,
                "list_id": db_list.id,
                "list_name": db_list.name,
                "request_id": new_req.id,
                "user_name": current_user.display_name,
                "title": notif.title,
                "body": notif.body,
                "url": notif.action_url,
                "push_enabled": is_user_push_enabled(owner, 'settings_push_members')
            }
        })
        dispatch_list_summary_to_members(
            db,
            db_list,
            action="join_request_created",
            extra={"request_id": new_req.id},
            extra_user_ids={str(owner.id)},
        )

    return {
        "status": "pending_approval",
        "list_id": db_list.id,
        "list_name": db_list.name,
        "message": "Beitrittsanfrage gesendet. Der Besitzer der Liste muss dich freischalten."
    }

@app.get("/api/join-requests/incoming", response_model=List[schemas.IncomingJoinRequestResponse])
def get_incoming_join_requests(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Aggregierte offene Beitrittsanfragen für alle eigenen Listen des aktuellen Benutzers."""
    requests = (
        db.query(models.ListJoinRequest)
        .join(models.List, models.ListJoinRequest.list_id == models.List.id)
        .join(models.User, models.ListJoinRequest.user_id == models.User.id)
        .filter(
            models.ListJoinRequest.status == "pending",
            models.List.created_by == current_user.id
        )
        .order_by(models.ListJoinRequest.created_at.desc())
        .all()
    )

    return [
        {
            "id": r.id,
            "list_id": r.list_id,
            "list_name": r.list.name,
            "list_icon_name": r.list.icon_name,
            "user_id": r.user_id,
            "display_name": r.user.display_name or "Unbekannt",
            "email": r.user.email,
            "created_at": r.created_at
        }
        for r in requests
        if r.list is not None and r.user is not None
    ]

@app.get("/api/lists/{list_id}/join-requests")
def get_join_requests(
    list_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Nur der Besitzer kann Beitrittsanfragen einsehen")

    requests = db.query(models.ListJoinRequest).filter(
        models.ListJoinRequest.list_id == list_id,
        models.ListJoinRequest.status == "pending"
    ).all()

    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "display_name": r.user.display_name if r.user else "Unbekannt",
            "email": r.user.email if r.user else "",
            "created_at": r.created_at.isoformat() if r.created_at else None
        }
        for r in requests
    ]

@app.post("/api/lists/{list_id}/join-requests/{request_id}/approve")
async def approve_join_request(
    list_id: str,
    request_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Nur der Besitzer kann Beitrittsanfragen genehmigen")

    join_req = db.query(models.ListJoinRequest).filter(
        models.ListJoinRequest.id == request_id,
        models.ListJoinRequest.list_id == list_id
    ).first()
    if not join_req:
        raise HTTPException(status_code=404, detail="Anfrage nicht gefunden")
    if join_req.status == "approved":
        return {"status": "ok", "already_processed": True, "message": "Anfrage wurde bereits freigegeben"}
    if join_req.status != "pending":
        raise HTTPException(status_code=400, detail="Anfrage wurde bereits bearbeitet")

    target_user = db.query(models.User).filter(models.User.id == join_req.user_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="Benutzer nicht mehr vorhanden")

    if target_user not in db_list.members:
        db_list.members.append(target_user)

    join_req.status = "approved"
    # Zugehörige Beitrittsanfrage-Benachrichtigung beim Besitzer als gelesen markieren
    db.query(models.Notification).filter(
        models.Notification.user_id == db_list.created_by,
        models.Notification.title == "Neue Beitrittsanfrage",
        models.Notification.body.contains(db_list.name),
        models.Notification.is_read == False
    ).update({"is_read": True}, synchronize_session=False)
    db.commit()

    # Benachrichtigung an den freigeschalteten Nutzer
    notif = create_and_prune_notification(
        db,
        user_id=target_user.id,
        title="Beitritt freigegeben",
        body=f"Du wurdest für die Liste '{db_list.name}' freigeschaltet!",
        action_url=f"/list/{db_list.id}",
        event_type="join_approved",
    )
    db.commit()

    if is_user_push_enabled(target_user, 'settings_push_members'):
        dispatch_user_push_notifications(
            background_tasks, db, target_user.id, notif, event_type="join_approved"
        )
        manager.dispatch_user(str(target_user.id), {
            "event": "NEW_NOTIFICATION",
            "payload": {
                "id": notif.id,
                "notification_id": notif.id,
                "title": notif.title,
                "body": notif.body,
                "url": notif.action_url,
                "list_id": db_list.id
            }
        })

    dispatch_list_event_to_members(
        db_list,
        "JOIN_REQUEST_RESOLVED",
        {"list_id": db_list.id, "request_id": request_id, "status": "approved"},
        extra_user_ids={str(target_user.id)},
    )
    dispatch_list_event_to_members(
        db_list,
        "LIST_UPDATED",
        {"list_id": db_list.id, "type": "join_request_processed", "action": "join_approved"},
        extra_user_ids={str(target_user.id)},
    )
    dispatch_list_summary_to_members(
        db,
        db_list,
        action="join_request_resolved",
        extra={"request_id": request_id},
        extra_user_ids={str(target_user.id)},
    )
    manager.dispatch(str(db_list.id), {
        "event": "MEMBER_JOINED",
        "payload": {"user_id": target_user.id, "display_name": target_user.display_name}
    })

    return {"status": "ok", "message": f"{target_user.display_name} wurde zur Liste hinzugefügt"}

@app.post("/api/lists/{list_id}/join-requests/{request_id}/reject")
async def reject_join_request(
    list_id: str,
    request_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Nur der Besitzer kann Beitrittsanfragen ablehnen")

    join_req = db.query(models.ListJoinRequest).filter(
        models.ListJoinRequest.id == request_id,
        models.ListJoinRequest.list_id == list_id
    ).first()
    if not join_req:
        raise HTTPException(status_code=404, detail="Anfrage nicht gefunden")
    if join_req.status == "rejected":
        return {"status": "ok", "already_processed": True, "message": "Anfrage wurde bereits abgelehnt"}
    if join_req.status != "pending":
        raise HTTPException(status_code=400, detail="Anfrage wurde bereits bearbeitet")

    join_req.status = "rejected"
    db.query(models.Notification).filter(
        models.Notification.user_id == db_list.created_by,
        models.Notification.title == "Neue Beitrittsanfrage",
        models.Notification.body.contains(db_list.name),
        models.Notification.is_read == False
    ).update({"is_read": True}, synchronize_session=False)
    db.commit()

    manager.dispatch_user(str(db_list.created_by), {
        "event": "JOIN_REQUEST_RESOLVED",
        "payload": {"list_id": db_list.id, "request_id": request_id, "status": "rejected"}
    })
    manager.dispatch_user(str(db_list.created_by), {
        "event": "LIST_UPDATED",
        "payload": {"list_id": db_list.id, "type": "join_request_processed", "action": "join_rejected"}
    })
    dispatch_list_summary_to_members(
        db,
        db_list,
        action="join_request_resolved",
        extra={"request_id": request_id},
    )

    return {"status": "ok", "message": "Anfrage abgelehnt"}

@app.get("/api/users/me/known-contacts", response_model=List[schemas.KnownContactResponse])
def get_known_contacts(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Gibt alle aktiven Benutzer zurück, mit denen der aktuelle Benutzer bereits mindestens eine Liste teilt."""
    user_lists = db.query(models.List).filter(
        (models.List.created_by == current_user.id) |
        (models.List.members.any(models.User.id == current_user.id))
    ).all()

    contacts_map = {}
    for lst in user_lists:
        participants = {}
        if lst.creator and lst.creator.id != current_user.id and lst.creator.status == "active":
            participants[lst.creator.id] = lst.creator
        for m in (lst.members or []):
            if m and m.id != current_user.id and m.status == "active":
                participants[m.id] = m
        for uid, u in participants.items():
            if uid not in contacts_map:
                contacts_map[uid] = {
                    "id": u.id,
                    "display_name": u.display_name or "Mitglied",
                    "shared_list_count": 0
                }
            contacts_map[uid]["shared_list_count"] += 1

    return sorted(
        contacts_map.values(),
        key=lambda c: (-c["shared_list_count"], c["display_name"].lower())
    )

@app.post("/api/lists/{list_id}/members/direct")
async def direct_grant_member(
    list_id: str,
    grant_data: schemas.DirectGrantMemberRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Schaltet einen bekannten Haushaltskontakt direkt für eine Liste frei (1-Tap ohne Einladungslink)."""
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")
    if db_list.created_by != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Nur der Besitzer kann Kontakte direkt freischalten")

    target_user = db.query(models.User).filter(models.User.id == grant_data.user_id).first()
    if not target_user or target_user.status != "active":
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")

    if target_user.id == db_list.created_by or any(m.id == target_user.id for m in db_list.members):
        return {"status": "ok", "already_member": True, "message": f"{target_user.display_name} ist bereits Mitglied"}

    # Prüfen, ob bekannter Kontakt (mind. 1 gemeinsame Liste) oder offene Beitrittsanfrage für diese Liste existiert
    has_shared_list = db.query(models.List).filter(
        ((models.List.created_by == current_user.id) | (models.List.members.any(models.User.id == current_user.id))),
        ((models.List.created_by == target_user.id) | (models.List.members.any(models.User.id == target_user.id)))
    ).first() is not None
    has_pending_req = db.query(models.ListJoinRequest).filter(
        models.ListJoinRequest.list_id == list_id,
        models.ListJoinRequest.user_id == target_user.id,
        models.ListJoinRequest.status == "pending"
    ).first() is not None

    if not has_shared_list and not has_pending_req and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Benutzer gehört nicht zu deinen bekannten Kontakten")

    db_list.members.append(target_user)

    db.query(models.ListJoinRequest).filter(
        models.ListJoinRequest.list_id == list_id,
        models.ListJoinRequest.user_id == target_user.id,
        models.ListJoinRequest.status == "pending"
    ).update({"status": "approved"}, synchronize_session=False)

    db.query(models.ListInvitation).filter(
        models.ListInvitation.list_id == list_id,
        models.ListInvitation.invitee_id == target_user.id,
        models.ListInvitation.status == "pending"
    ).update({"status": "accepted"}, synchronize_session=False)

    db.query(models.Notification).filter(
        models.Notification.user_id == db_list.created_by,
        models.Notification.title == "Neue Beitrittsanfrage",
        models.Notification.body.contains(db_list.name),
        models.Notification.is_read == False
    ).update({"is_read": True}, synchronize_session=False)

    notif = create_and_prune_notification(
        db,
        user_id=target_user.id,
        title="Liste freigegeben",
        body=f"{current_user.display_name} hat „{db_list.name}“ für dich freigegeben.",
        action_url=f"/list/{db_list.id}",
        event_type="member_granted",
    )
    db.commit()

    if is_user_push_enabled(target_user, 'settings_push_members'):
        dispatch_user_push_notifications(
            background_tasks, db, target_user.id, notif, event_type="member_granted"
        )

    manager.dispatch_user(str(target_user.id), {
        "event": "NEW_NOTIFICATION",
        "payload": {
            "id": notif.id,
            "notification_id": notif.id,
            "title": notif.title,
            "body": notif.body,
            "url": notif.action_url,
            "list_id": db_list.id,
            "push_enabled": is_user_push_enabled(target_user, 'settings_push_members')
        }
    })
    dispatch_list_event_to_members(
        db_list,
        "JOIN_REQUEST_RESOLVED",
        {"list_id": db_list.id, "user_id": target_user.id, "status": "approved"},
        extra_user_ids={str(target_user.id)},
    )
    dispatch_list_event_to_members(
        db_list,
        "LIST_UPDATED",
        {"list_id": db_list.id, "type": "member_granted", "action": "member_granted"},
        extra_user_ids={str(target_user.id)},
    )
    dispatch_list_summary_to_members(
        db,
        db_list,
        action="member_granted",
        extra_user_ids={str(target_user.id)},
    )
    manager.dispatch(str(db_list.id), {
        "event": "MEMBER_JOINED",
        "payload": {"user_id": target_user.id, "display_name": target_user.display_name}
    })

    return {
        "status": "ok",
        "already_member": False,
        "member": {"id": target_user.id, "display_name": target_user.display_name},
        "message": f"{target_user.display_name} freigegeben"
    }

@app.post("/api/lists/{list_id}/invite", response_model=schemas.ListInvitationResponse)
async def invite_user(
    list_id: str,
    invite_data: schemas.InviteUserRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Lädt einen Benutzer in eine Liste ein."""
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    # Nur Mitglieder oder Besitzer dürfen einladen
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung")

    invitee = db.query(models.User).filter(models.User.id == invite_data.invitee_id).first()
    if not invitee:
        raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")

    # Prüfen, ob der Benutzer bereits Mitglied ist
    if invitee.id == db_list.created_by or invitee in db_list.members:
        raise HTTPException(status_code=400, detail="Benutzer ist bereits Mitglied dieser Liste")

    # Prüfen, ob es bereits eine offene Einladung gibt
    existing_invite = db.query(models.ListInvitation).filter(
        models.ListInvitation.list_id == list_id,
        models.ListInvitation.invitee_id == invitee.id,
        models.ListInvitation.status == "pending"
    ).first()

    if existing_invite:
        raise HTTPException(status_code=400, detail="Es gibt bereits eine offene Einladung für diesen Benutzer")

    new_invite = models.ListInvitation(
        list_id=list_id,
        inviter_id=current_user.id,
        invitee_id=invitee.id
    )

    db.add(new_invite)
    db.commit()
    db.refresh(new_invite)

    notif = create_and_prune_notification(
        db,
        user_id=invitee.id,
        title="Neue Listeneinladung",
        body=f"{current_user.display_name} hat dich zur Liste '{db_list.name}' eingeladen.",
        action_url="/profile?tab=notifications",
        event_type="invitation",
    )
    db.commit()

    if is_user_push_enabled(invitee, 'settings_push_members'):
        dispatch_user_push_notifications(
            background_tasks, db, invitee.id, notif, event_type="invitation"
        )

    manager.dispatch_user(str(invitee.id), {
        "event": "INVITATION_RECEIVED",
        "payload": {
            "id": notif.id,
            "notification_id": notif.id,
            "list_id": db_list.id,
            "list_name": db_list.name,
            "inviter_name": current_user.display_name,
            "title": notif.title,
            "body": notif.body,
            "url": notif.action_url,
            "push_enabled": is_user_push_enabled(invitee, 'settings_push_members')
        }
    })

    new_invite.list_name = db_list.name
    new_invite.inviter_name = current_user.display_name

    return new_invite

@app.post("/api/invitations/{invite_id}/respond")
async def respond_to_invitation(
    invite_id: str,
    action: str, # "accept" oder "decline"
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Nimmt eine Einladung an oder lehnt sie ab."""
    invite = db.query(models.ListInvitation).filter(
        models.ListInvitation.id == invite_id,
        models.ListInvitation.invitee_id == current_user.id
    ).first()

    if not invite:
        raise HTTPException(status_code=404, detail="Einladung nicht gefunden")

    if invite.status != "pending":
        raise HTTPException(status_code=400, detail="Einladung wurde bereits beantwortet")

    if action == "accept":
        invite.status = "accepted"
        db_list = db.query(models.List).filter(models.List.id == invite.list_id).first()
        if db_list and current_user not in db_list.members:
            db_list.members.append(current_user)
    elif action == "decline":
        invite.status = "declined"
    else:
        raise HTTPException(status_code=400, detail="Ungültige Aktion")

    db.commit()

    if action == "accept":
        db_list = db.query(models.List).filter(models.List.id == invite.list_id).first()
        dispatch_list_event_to_members(
            db_list,
            "LIST_UPDATED",
            {"list_id": invite.list_id, "action": "member_joined"},
            extra_user_ids={str(current_user.id)},
        )
        dispatch_list_summary_to_members(
            db,
            db_list,
            action="member_joined",
            extra_user_ids={str(current_user.id)},
        )

    return {"status": "ok", "message": f"Einladung {'angenommen' if action == 'accept' else 'abgelehnt'}"}

@app.post("/api/lists/{list_id}/items", response_model=schemas.ItemResponse)
async def create_item(
    list_id: str, 
    item_data: schemas.ItemCreate, 
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user) # SCHUTZ
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    # Berechtigung prüfen: Nur Ersteller oder Mitglieder dürfen Items anlegen
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Liste")
        
    now = datetime.now(timezone.utc)
    item_kwargs = {
        "list_id": list_id,
        "name": item_data.name,
        "category": normalize_category(item_data.category, item_name=item_data.name, taxonomy_id=item_data.taxonomy_id),
        "quantity": item_data.quantity,
        "unit": item_data.unit or "Stk",
        "note": item_data.note,
        "tags": item_data.tags,
        "scanned_barcode": item_data.scanned_barcode,
        "last_modified_by": current_user.id,
        "created_at": now,
        "added_at": now,
        "updated_at": now,
        "is_deleted": False
    }
    if item_data.id:
        existing = db.query(models.Item).filter(models.Item.id == item_data.id).first()
        if existing:
            for k, v in item_kwargs.items():
                if k == "created_at" and existing.created_at is not None:
                    continue
                setattr(existing, k, v)
            _refresh_list_recency_column(db, db_list)
            db.commit()
            db.refresh(existing)
            new_item = existing
        else:
            item_kwargs["id"] = item_data.id
            new_item = models.Item(**item_kwargs)
            db.add(new_item)
            _refresh_list_recency_column(db, db_list)
            db.commit()
            db.refresh(new_item)
    else:
        new_item = models.Item(**item_kwargs)
        db.add(new_item)
        _refresh_list_recency_column(db, db_list)
        db.commit()
        db.refresh(new_item)

    # LOG ACTIVITY
    log_entry = models.ActivityLog(
        list_id=list_id,
        user_id=current_user.id,
        action_type="added",
        item_name=new_item.name
    )
    db.add(log_entry)
    db.commit()

    # Push Notification für neue Items
    # Deduplicate members to prevent sending duplicate notifications to the creator
    members_list = db_list.members + ([db_list.creator] if db_list.creator else [])
    members = {member.id: member for member in members_list}.values()
    item_push_targets = []
    item_ws_notifications = []
    for member in members:
        if member.id != current_user.id:
            notif = create_and_prune_notification(
                db,
                user_id=member.id,
                title="Neuer Artikel",
                body=f"{current_user.display_name} hat {new_item.name} zu '{db_list.name}' hinzugefügt.",
                action_url=f"/list/{db_list.id}",
                event_type="item_added",
            )
            if is_user_push_enabled(member, 'settings_push_new_items'):
                item_push_targets.append((member.id, notif))
                item_ws_notifications.append((str(member.id), {
                    "id": notif.id,
                    "notification_id": notif.id,
                    "title": notif.title,
                    "body": notif.body,
                    "url": notif.action_url,
                    "list_id": db_list.id
                }))
    db.commit()
    for target_member_id, notif in item_push_targets:
        dispatch_user_push_notifications(
            background_tasks, db, target_member_id, notif, event_type="item_added"
        )

    for target_uid, ws_payload in item_ws_notifications:
        manager.dispatch_user(target_uid, {
            "event": "NEW_NOTIFICATION",
            "payload": ws_payload
        })

    # WEBSOCKET BROADCAST - Jetzt inklusive Kategorie
    item_payload = {
        "id": new_item.id,
        "name": new_item.name,
        "status": new_item.status,
        "quantity": new_item.quantity,
        "unit": new_item.unit,
        "category": new_item.category,
        "tags": new_item.tags,
        "created_at": _serialize_utc_iso(new_item.created_at),
        "added_at": _serialize_utc_iso(new_item.added_at or new_item.created_at),
    }
    manager.dispatch(list_id, {
        "event": "ITEM_UPDATED",
        "payload": {
            "list_id": list_id,
            "item": item_payload,
        }
    })
    dispatch_list_summary_to_members(
        db,
        db_list,
        action="item_created",
        extra={"item": item_payload},
    )

    manager.dispatch(list_id, {
        "event": "CHANGELOG_UPDATED",
        "payload": {}
    })

    return new_item

def _parse_tags_split(tags_raw: Optional[str]):
    """Splits stored JSON/comma tags into (variant_pills, meta_tags)."""
    urgency_set = {"dringend", "angebot", "wenn's passt"}
    variants, meta = [], []
    if not tags_raw:
        return variants, meta
    parsed = []
    if isinstance(tags_raw, list):
        parsed = [str(t).strip() for t in tags_raw if str(t).strip()]
    else:
        try:
            loaded = json.loads(tags_raw)
            if isinstance(loaded, list):
                parsed = [str(t).strip() for t in loaded if str(t).strip()]
        except Exception:
            parsed = [s.strip() for s in str(tags_raw).split(",") if s.strip()]
    for t in parsed:
        if t.lower() in urgency_set:
            if not any(m.lower() == t.lower() for m in meta):
                meta.append(t)
        else:
            if not any(v.lower() == t.lower() for v in variants):
                variants.append(t)
    return variants, meta

def _normalize_item_status(raw_status: Optional[str]) -> str:
    """Normalizes logical status enums (open/checked/unavailable) to canonical DB values."""
    s = (raw_status or "active").strip().lower()
    if s in ("open", "active"):
        return "active"
    if s in ("checked", "completed"):
        return "completed"
    if s == "unavailable":
        return "unavailable"
    return "active"


def _add_or_merge_target_item(
    db: Session,
    list_id: str,
    open_items: List[models.Item],
    *,
    name: str,
    category: Optional[str],
    quantity: float,
    unit: Optional[str],
    note: Optional[str],
    tags: Optional[str],
    taxonomy_id: Optional[str],
    user_id: str,
    status: str = "active",
    now: Optional[datetime] = None,
):
    """Creates a new item or merges onto a compatible existing open/unavailable item."""
    now = now or datetime.now(timezone.utc)
    in_name_lower = name.strip().lower()
    in_canon = _resolve_taxonomy_canonical(name)
    in_tax_id = taxonomy_id or (in_canon.get("id") if in_canon else None)
    in_variants, in_meta = _parse_tags_split(tags)
    in_variant_set = {v.lower() for v in in_variants}

    candidates = []
    for ex in open_items:
        ex_canon = _resolve_taxonomy_canonical(ex.name)
        ex_tax_id = ex_canon.get("id") if ex_canon else None
        if (in_tax_id and ex_tax_id and in_tax_id == ex_tax_id) or (ex.name.strip().lower() == in_name_lower):
            candidates.append(ex)

    merge_target = None
    for cand in candidates:
        c_vars, _ = _parse_tags_split(cand.tags)
        if {v.lower() for v in c_vars} == in_variant_set:
            merge_target = cand
            break
    if not merge_target and len(candidates) == 1:
        c_vars, _ = _parse_tags_split(candidates[0].tags)
        if len(c_vars) == 0 or len(in_variants) == 0:
            merge_target = candidates[0]

    if merge_target:
        c_vars, c_meta = _parse_tags_split(merge_target.tags)
        merged_tags = list(c_vars)
        for v in in_variants:
            if not any(x.lower() == v.lower() for x in merged_tags):
                merged_tags.append(v)
        for m in c_meta + in_meta:
            if not any(x.lower() == m.lower() for x in merged_tags):
                merged_tags.append(m)
        merge_target.quantity = (merge_target.quantity or 1.0) + (quantity or 1.0)
        merge_target.tags = json.dumps(merged_tags, ensure_ascii=False) if merged_tags else merge_target.tags
        if note and not merge_target.note:
            merge_target.note = note
        merge_target.last_modified_by = user_id
        merge_target.added_at = now
        merge_target.updated_at = now
        return merge_target, True

    new_item = models.Item(
        list_id=list_id,
        name=name,
        category=normalize_category(category, item_name=name),
        quantity=quantity or 1.0,
        unit=unit or "Stk",
        note=note,
        tags=tags,
        status=_normalize_item_status(status),
        last_modified_by=user_id,
        created_at=now,
        added_at=now,
        updated_at=now,
        is_deleted=False,
    )
    db.add(new_item)
    open_items.append(new_item)
    return new_item, False


@app.post("/api/lists/{list_id}/items/bulk", response_model=List[schemas.ItemResponse])
async def create_items_bulk(
    list_id: str,
    bulk_data: schemas.BulkItemCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Liste")

    open_items = db.query(models.Item).filter(
        models.Item.list_id == list_id,
        models.Item.status.in_(["active", "open", "unavailable"]),
        models.Item.is_deleted == False
    ).all()

    now = datetime.now(timezone.utc)
    created_items = []
    for item_data in bulk_data.items:
        res_item, _ = _add_or_merge_target_item(
            db,
            list_id,
            open_items,
            name=item_data.name,
            category=item_data.category,
            quantity=item_data.quantity,
            unit=item_data.unit,
            note=item_data.note,
            tags=item_data.tags,
            taxonomy_id=item_data.taxonomy_id,
            user_id=current_user.id,
            now=now,
        )
        created_items.append(res_item)

    _refresh_list_recency_column(db, db_list)
    db.commit()
    for it in created_items:
        db.refresh(it)

    try:
        recipe_info = f" aus '{bulk_data.recipe_title}'" if bulk_data.recipe_title else ""
        log_entry = models.ActivityLog(
            list_id=list_id,
            user_id=current_user.id,
            action_type="added",
            item_name=f"{len(created_items)} Artikel{recipe_info}"
        )
        db.add(log_entry)
        db.commit()
    except Exception as e:
        logger.error(f"Error logging activity for bulk items: {e}")

    # Push Notification gebündelt senden
    try:
        members_list = db_list.members + ([db_list.creator] if db_list.creator else [])
        members = {member.id: member for member in members_list if member}.values()
        bulk_push_targets = []
        bulk_ws_notifications = []
        for member in members:
            if member and member.id != current_user.id:
                notif = create_and_prune_notification(
                    db,
                    user_id=member.id,
                    title="Neue Artikel hinzugefügt",
                    body=f"{current_user.display_name} hat {len(created_items)} Artikel{recipe_info} zu '{db_list.name}' hinzugefügt.",
                    action_url=f"/list/{db_list.id}",
                    event_type="item_added",
                )
                if is_user_push_enabled(member, 'settings_push_new_items'):
                    bulk_push_targets.append((member.id, notif))
                    bulk_ws_notifications.append((str(member.id), {
                        "id": notif.id,
                        "notification_id": notif.id,
                        "title": notif.title,
                        "body": notif.body,
                        "url": notif.action_url,
                        "list_id": db_list.id
                    }))
        db.commit()
        for target_member_id, notif in bulk_push_targets:
            dispatch_user_push_notifications(
                background_tasks, db, target_member_id, notif, event_type="item_added"
            )
        for target_uid, ws_payload in bulk_ws_notifications:
            manager.dispatch_user(target_uid, {
                "event": "NEW_NOTIFICATION",
                "payload": ws_payload
            })
    except Exception as e:
        logger.error(f"Error sending push notifications for bulk items: {e}")

    try:
        # Einzelne WebSocket-Events für Live-Reaktivität
        for it in created_items:
            manager.dispatch(list_id, {
                "event": "ITEM_UPDATED",
                "payload": {
                    "list_id": list_id,
                    "item": {
                        "id": it.id,
                        "name": it.name,
                        "status": it.status,
                        "quantity": it.quantity,
                        "unit": it.unit,
                        "category": it.category,
                        "tags": it.tags,
                        "created_at": _serialize_utc_iso(it.created_at),
                        "added_at": _serialize_utc_iso(it.added_at or it.created_at),
                    }
                }
            })

        manager.dispatch(list_id, {
            "event": "CHANGELOG_UPDATED",
            "payload": {}
        })
        dispatch_list_summary_to_members(db, db_list, action="item_created")
    except Exception as e:
        logger.error(f"Error broadcasting WebSocket events for bulk items: {e}")

    return created_items

@app.post("/api/recipes/parse", response_model=schemas.RecipeParseResponse)
async def parse_recipe(
    request: schemas.RecipeParseRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    is_tiktok = recipe_service.is_tiktok_url(request.url)
    is_youtube = not is_tiktok and recipe_service.is_youtube_url(request.url)
    source_type = "tiktok" if is_tiktok else ("youtube" if is_youtube else "web")
    is_social = is_tiktok or is_youtube
    try:
        user_mappings = _serialize_user_mappings(db, current_user.id)
        result = await asyncio.to_thread(recipe_service.parse_recipe_url, request.url, user_mappings)
        return result
    except recipe_service.RecipeImportError as e:
        logger.warning(f"Recipe parse error [{e.code}]: {e.user_message}")
        raise HTTPException(
            status_code=e.status_code,
            detail={
                "code": e.code,
                "status": e.code,
                "failure_reason": e.code,
                "source_type": source_type,
                "message": e.user_message,
            }
        )
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_url" if is_social else "invalid_value",
                "status": "invalid_url" if is_social else "invalid_value",
                "failure_reason": "invalid_url" if is_social else "invalid_value",
                "source_type": source_type,
                "message": str(e),
            }
        )
    except Exception as e:
        logger.error(f"Fehler beim Verarbeiten des Rezepts: {e}", exc_info=True)
        code = "blocked_or_unavailable" if is_social else "timeout_or_network"
        if is_tiktok:
            msg = "TikTok konnte nicht abgerufen werden. Kopiere die Zutaten einfach in den Text-Import."
        elif is_youtube:
            msg = "YouTube konnte nicht abgerufen werden. Kopiere die Zutaten einfach in den Text-Import."
        else:
            msg = "Die Rezeptseite antwortet gerade nicht oder die Verbindung wurde unterbrochen. Bitte versuche es erneut oder nutze den Text-Import."
        raise HTTPException(
            status_code=504 if not is_social else 502,
            detail={
                "code": code,
                "status": code,
                "failure_reason": code,
                "source_type": source_type,
                "message": msg,
            }
        )


@app.post("/api/recipes/parse-text", response_model=schemas.RecipeParseResponse)
async def parse_recipe_text(
    request: schemas.RecipeTextParseRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    try:
        user_mappings = _serialize_user_mappings(db, current_user.id)
        result = await asyncio.to_thread(recipe_service.parse_recipe_text, request.text, request.title, user_mappings)
        return result
    except recipe_service.RecipeImportError as e:
        raise HTTPException(
            status_code=e.status_code,
            detail={"code": e.code, "message": e.user_message}
        )
    except Exception as e:
        logger.error(f"Fehler beim Verarbeiten des Text-Rezepts: {e}", exc_info=True)
        raise HTTPException(
            status_code=400,
            detail={"code": "parse_error", "message": "Zutaten konnten nicht verarbeitet werden."}
        )


@app.post("/api/lists/{list_id}/start-shopping")
async def start_shopping(
    list_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    # Berechtigung prüfen: Nur Ersteller oder Mitglieder dürfen Aktion ausführen
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Liste")

    # Mitglieder der Liste vollständig sammeln (inklusive Ersteller)
    members_dict = {m.id: m for m in (db_list.members or []) if m}
    if db_list.created_by and db_list.created_by not in members_dict:
        creator_user = db.query(models.User).filter(models.User.id == db_list.created_by).first()
        if creator_user:
            members_dict[creator_user.id] = creator_user

    user_display = current_user.display_name or "Ein Gruppenmitglied"

    # Push Notification & WebSocket Alert für Einkaufsstart an alle anderen Listenmitglieder
    start_push_targets = []
    ws_start_notifs = []
    for member in members_dict.values():
        if member.id != current_user.id:
            notif = create_and_prune_notification(
                db,
                user_id=member.id,
                title="Ich gehe einkaufen!",
                body=f"{user_display} ist jetzt für „{db_list.name}“ einkaufen. Brauchst du noch etwas?",
                action_url=f"/list/{db_list.id}",
                event_type="shopping_started",
            )
            if is_user_push_enabled(member, 'settings_push_shopping_started'):
                start_push_targets.append((member.id, notif))
                ws_start_notifs.append((str(member.id), {
                    "id": notif.id,
                    "notification_id": notif.id,
                    "title": notif.title,
                    "body": notif.body,
                    "url": notif.action_url,
                    "list_id": list_id
                }))
    db.commit()
    for target_member_id, notif in start_push_targets:
        dispatch_user_push_notifications(
            background_tasks, db, target_member_id, notif, event_type="shopping_started"
        )

    for target_uid, ws_payload in ws_start_notifs:
        manager.dispatch_user(target_uid, {
            "event": "NEW_NOTIFICATION",
            "payload": ws_payload
        })

    set_active_shopper(list_id, current_user.id, user_display, True)

    shopping_started_payload = {
        "list_id": list_id,
        "user_id": current_user.id,
        "user_name": user_display,
        "title": "Ich gehe einkaufen!",
        "body": f"{user_display} ist jetzt für „{db_list.name}“ einkaufen. Brauchst du noch etwas?",
        "url": f"/list/{db_list.id}",
        "active_shoppers": get_active_shoppers_for_list(list_id),
    }

    # Live WebSocket Broadcast an alle aktiven Teilnehmer der Liste + User-Übersichten
    manager.dispatch(list_id, {
        "event": "SHOPPING_STARTED",
        "payload": shopping_started_payload,
    })
    dispatch_list_event_to_members(db_list, "SHOPPING_STARTED", shopping_started_payload)
    dispatch_list_summary_to_members(db, db_list, action="shopping_started")

    return {"status": "ok"}

@app.post("/api/lists/{list_id}/finish-shopping")
async def finish_shopping(
    list_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Liste")

    members_dict = {m.id: m for m in (db_list.members or []) if m}
    if db_list.created_by and db_list.created_by not in members_dict:
        creator_user = db.query(models.User).filter(models.User.id == db_list.created_by).first()
        if creator_user:
            members_dict[creator_user.id] = creator_user

    user_display = current_user.display_name or "Ein Gruppenmitglied"

    finish_push_targets = []
    ws_finish_notifs = []
    for member in members_dict.values():
        if member.id != current_user.id and is_user_push_enabled(member, 'settings_push_shopping_done'):
            notif = create_and_prune_notification(
                db,
                user_id=member.id,
                title="Einkauf abgeschlossen",
                body=f"{user_display} hat den Einkauf für „{db_list.name}“ beendet.",
                action_url=f"/list/{db_list.id}",
                event_type="shopping_finished",
            )
            finish_push_targets.append((member.id, notif))
            ws_finish_notifs.append((str(member.id), {
                "id": notif.id,
                "notification_id": notif.id,
                "title": notif.title,
                "body": notif.body,
                "url": notif.action_url,
                "list_id": list_id
            }))
    db.commit()
    for target_member_id, notif in finish_push_targets:
        dispatch_user_push_notifications(
            background_tasks, db, target_member_id, notif, event_type="shopping_finished"
        )

    for target_uid, ws_payload in ws_finish_notifs:
        manager.dispatch_user(target_uid, {
            "event": "NEW_NOTIFICATION",
            "payload": ws_payload
        })

    set_active_shopper(list_id, current_user.id, user_display, False)

    shopping_finished_payload = {
        "list_id": list_id,
        "user_id": current_user.id,
        "user_name": user_display,
        "active_shoppers": get_active_shoppers_for_list(list_id),
    }

    manager.dispatch(list_id, {
        "event": "SHOPPING_FINISHED",
        "payload": shopping_finished_payload,
    })
    dispatch_list_event_to_members(db_list, "SHOPPING_FINISHED", shopping_finished_payload)
    dispatch_list_summary_to_members(db, db_list, action="shopping_ended")

    return {"status": "ok"}

@app.get("/api/lists/{list_id}/changelog", response_model=List[schemas.ActivityLogResponse])
async def get_list_changelog(
    list_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    # Verify user has access to list
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    # Check if user is member or creator
    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Kein Zugriff auf diese Liste")

    logs = db.query(models.ActivityLog).filter(
        models.ActivityLog.list_id == list_id,
        models.ActivityLog.action_type != "started"
    ).order_by(
        models.ActivityLog.created_at.desc()
    ).limit(50).all()

    # Add user_name
    for log in logs:
        user = db.query(models.User).filter(models.User.id == log.user_id).first() if log.user_id else None
        if user:
            log.user_name = user.display_name
        else:
            log.user_name = "Ehemaliges Mitglied"

    return logs


@app.put("/api/items/{item_id}", response_model=schemas.ItemResponse)
async def update_item(
    item_id: str, 
    item_data: schemas.ItemUpdate, 
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user) # SCHUTZ
):
    db_item = db.query(models.Item).filter(models.Item.id == item_id).first()
    if not db_item:
        raise HTTPException(status_code=404, detail="Item nicht gefunden")

    # Berechtigung prüfen: Nur Ersteller oder Mitglieder der Liste dürfen Items ändern
    if db_item.shopping_list.created_by != current_user.id and current_user not in db_item.shopping_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für dieses Item")
    
    now = datetime.now(timezone.utc)
    if item_data.name is not None: db_item.name = item_data.name
    if item_data.unit is not None: db_item.unit = item_data.unit
    old_status = _normalize_item_status(db_item.status)
    new_status_norm = _normalize_item_status(item_data.status) if item_data.status is not None else old_status
    if item_data.status is not None:
        db_item.status = new_status_norm
    if item_data.quantity is not None: db_item.quantity = item_data.quantity
    if item_data.note is not None: db_item.note = item_data.note
    if hasattr(item_data, 'category') and item_data.category is not None: db_item.category = normalize_category(item_data.category, item_name=db_item.name)
    if item_data.tags is not None: db_item.tags = item_data.tags
    if hasattr(item_data, 'scanned_barcode') and item_data.scanned_barcode is not None:
        db_item.scanned_barcode = item_data.scanned_barcode
    if (old_status == "completed" and new_status_norm != "completed") or bool(getattr(item_data, "touch_added_at", False)):
        db_item.added_at = now

    db_item.last_modified_by = current_user.id # Letzte Änderung an User binden
    _refresh_list_recency_column(db, db_item.shopping_list)
        
    db.commit()
    db.refresh(db_item)

    # LOG ACTIVITY (if status changed) - never record PurchaseEvent for unavailable
    if item_data.status is not None and old_status != new_status_norm:
        route_sug = None
        route_notif = None
        route_invalidated = False
        if new_status_norm == "completed":
            action = "completed"
            record_purchase_event(db, db_item.list_id, db_item.name, db_item.category, db_item.id)
            obs_ts = route_learning.parse_client_timestamp(getattr(item_data, "checked_at", None))
            route_sug, route_notif, route_invalidated = route_learning.record_route_observation(
                db,
                db_item.shopping_list,
                current_user.id,
                db_item.id,
                db_item.category,
                checked_at=obs_ts,
            )
        elif new_status_norm == "unavailable":
            action = "unavailable"
            if old_status == "completed":
                retract_purchase_event(db, db_item.list_id, db_item.id)
                if route_learning.retract_route_observation(db, db_item.list_id, db_item.id):
                    route_sug, route_notif, route_invalidated = route_learning.evaluate_route_learning_for_list(
                        db, db_item.shopping_list
                    )
        else:
            action = "reactivated"
            if old_status == "completed":
                retract_purchase_event(db, db_item.list_id, db_item.id)
                if route_learning.retract_route_observation(db, db_item.list_id, db_item.id):
                    route_sug, route_notif, route_invalidated = route_learning.evaluate_route_learning_for_list(
                        db, db_item.shopping_list
                    )
        log_entry = models.ActivityLog(
            list_id=db_item.list_id,
            user_id=current_user.id,
            action_type=action,
            item_name=db_item.name
        )
        db.add(log_entry)
        db.commit()
        if db_item.shopping_list:
            _emit_route_learning_ws_events(
                db_item.shopping_list.created_by,
                route_sug,
                route_notif,
                route_invalidated,
                db_item.list_id,
            )

        # Push Notification an Mitglieder nur bei Abhaken
        if new_status_norm == "completed":
            db_list = db_item.shopping_list
            members_list = db_list.members + ([db_list.creator] if db_list.creator else [])
            members = {member.id: member for member in members_list if member}.values()
            complete_push_targets = []
            item_complete_ws = []
            for member in members:
                if member.id != current_user.id and is_user_push_enabled(member, 'settings_push_completed_items'):
                    notif = create_and_prune_notification(
                        db,
                        user_id=member.id,
                        title="Artikel erledigt",
                        body=f"{current_user.display_name} hat '{db_item.name}' in '{db_list.name}' abgehakt.",
                        action_url=f"/list/{db_list.id}",
                        event_type="item_completed",
                    )
                    complete_push_targets.append((member.id, notif))
                    item_complete_ws.append((str(member.id), {
                        "id": notif.id,
                        "notification_id": notif.id,
                        "title": notif.title,
                        "body": notif.body,
                        "url": notif.action_url,
                        "list_id": db_list.id
                    }))
            db.commit()
            for target_member_id, notif in complete_push_targets:
                dispatch_user_push_notifications(
                    background_tasks, db, target_member_id, notif, event_type="item_completed"
                )
            for target_uid, ws_payload in item_complete_ws:
                manager.dispatch_user(target_uid, {
                    "event": "NEW_NOTIFICATION",
                    "payload": ws_payload
                })

        manager.dispatch(db_item.list_id, {
            "event": "CHANGELOG_UPDATED",
            "payload": {}
        })

    # WEBSOCKET BROADCAST - Jetzt inklusive Kategorie
    db_item.updated_at = datetime.now(timezone.utc)
    _refresh_list_recency_column(db, db_item.shopping_list)
    db.commit()
    db.refresh(db_item)

    updated_item_payload = {
        "id": db_item.id,
        "name": db_item.name,
        "status": db_item.status,
        "quantity": db_item.quantity,
        "unit": db_item.unit,
        "category": db_item.category,
        "tags": db_item.tags,
        "created_at": _serialize_utc_iso(db_item.created_at),
        "added_at": _serialize_utc_iso(db_item.added_at or db_item.created_at),
    }
    manager.dispatch(db_item.list_id, {
        "event": "ITEM_UPDATED",
        "payload": {
            "list_id": db_item.list_id,
            "item": updated_item_payload,
        }
    })
    item_action = "item_toggled" if (item_data.status is not None and old_status != new_status_norm) else "item_updated"
    dispatch_list_summary_to_members(
        db,
        db_item.shopping_list,
        action=item_action,
        extra={"item": updated_item_payload},
    )
    
    return db_item
    
@app.delete("/api/items/{item_id}")
async def delete_item(
    item_id: str, 
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user) # SCHUTZ
):
    db_item = db.query(models.Item).filter(models.Item.id == item_id).first()
    if not db_item:
        raise HTTPException(status_code=404, detail="Item nicht gefunden")

    # Berechtigung prüfen: Nur Ersteller oder Mitglieder der Liste dürfen Items ändern
    if db_item.shopping_list.created_by != current_user.id and current_user not in db_item.shopping_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für dieses Item")
    
    list_id = db_item.list_id
    item_name = db_item.name
    db_item.is_deleted = True
    db_item.updated_at = datetime.now(timezone.utc)
    _refresh_list_recency_column(db, db_item.shopping_list)
    db.commit()

    # LOG ACTIVITY
    log_entry = models.ActivityLog(
        list_id=list_id,
        user_id=current_user.id,
        action_type="deleted",
        item_name=item_name
    )
    db.add(log_entry)
    db.commit()

    # WEBSOCKET BROADCAST
    manager.dispatch(list_id, {
        "event": "ITEM_DELETED",
        "payload": {
            "list_id": list_id,
            "item_id": item_id
        }
    })
    dispatch_list_summary_to_members(
        db,
        db_item.shopping_list,
        action="item_deleted",
        extra={"item_id": item_id},
    )
    
    manager.dispatch(list_id, {
        "event": "CHANGELOG_UPDATED",
        "payload": {}
    })

    return {"status": "ok", "message": "Item gelöscht"}

@app.post("/api/lists/{list_id}/sync", response_model=schemas.ListSyncResponse)
async def sync_list(
    list_id: str,
    sync_data: schemas.ListSyncRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_list = db.query(models.List).filter(models.List.id == list_id).first()
    if not db_list:
        raise HTTPException(status_code=404, detail="Liste nicht gefunden")

    if db_list.created_by != current_user.id and current_user not in db_list.members:
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Liste")

    processed = 0
    now = datetime.now(timezone.utc)
    activity_logs_to_add = []
    new_item_names = []
    completed_item_names = []
    route_events_batch: List[tuple[datetime, int, str, str, str]] = []

    for mut_idx, mut in enumerate(sync_data.mutations):
        action = mut.action
        item_id = mut.item_id
        payload = mut.payload or {}
        mut_ts = now + timedelta(microseconds=mut_idx)

        if action == "ADD_ITEM":
            name = payload.get("name")
            if name:
                target_id = item_id or payload.get("id")
                existing = db.query(models.Item).filter(models.Item.id == target_id).first() if target_id else None
                if existing:
                    was_deleted = existing.is_deleted
                    existing.is_deleted = False
                    existing.name = name
                    existing.category = normalize_category(payload.get("category", existing.category), item_name=name, taxonomy_id=payload.get("taxonomy_id"))
                    existing.quantity = payload.get("quantity", existing.quantity or 1)
                    existing.unit = payload.get("unit", existing.unit or "Stk")
                    existing.note = payload.get("note", existing.note)
                    existing.status = _normalize_item_status(payload.get("status", "active"))
                    if existing.created_at is None:
                        existing.created_at = mut_ts
                    if existing.status != "completed":
                        existing.added_at = mut_ts
                    existing.updated_at = mut_ts
                    existing.last_modified_by = current_user.id
                    log_action = "reactivated" if was_deleted else "added"
                    activity_logs_to_add.append(models.ActivityLog(
                        list_id=list_id,
                        user_id=current_user.id,
                        action_type=log_action,
                        item_name=name
                    ))
                    if log_action == "added":
                        new_item_names.append(name)
                else:
                    norm_add_status = _normalize_item_status(payload.get("status", "active"))
                    new_item = models.Item(
                        id=target_id or models.generate_uuid(),
                        list_id=list_id,
                        name=name,
                        category=normalize_category(payload.get("category"), item_name=name, taxonomy_id=payload.get("taxonomy_id")),
                        quantity=payload.get("quantity", 1),
                        unit=payload.get("unit", "Stk"),
                        note=payload.get("note"),
                        tags=payload.get("tags"),
                        scanned_barcode=payload.get("scanned_barcode"),
                        status=norm_add_status,
                        last_modified_by=current_user.id,
                        created_at=mut_ts,
                        added_at=mut_ts,
                        updated_at=mut_ts,
                        is_deleted=False
                    )
                    db.add(new_item)
                    activity_logs_to_add.append(models.ActivityLog(
                        list_id=list_id,
                        user_id=current_user.id,
                        action_type="added",
                        item_name=name
                    ))
                    new_item_names.append(name)
                processed += 1

        elif action == "UPDATE_ITEM":
            if item_id:
                item = db.query(models.Item).filter(models.Item.id == item_id, models.Item.list_id == list_id).first()
                if item:
                    old_status = _normalize_item_status(item.status)
                    for field in ["name", "category", "quantity", "unit", "note", "tags", "scanned_barcode"]:
                        if field in payload and payload[field] is not None:
                            val = payload[field]
                            if field == "category":
                                val = normalize_category(val, item_name=payload.get("name") or item.name, taxonomy_id=payload.get("taxonomy_id"))
                            setattr(item, field, val)
                    if "status" in payload and payload["status"] is not None:
                        item.status = _normalize_item_status(payload["status"])
                    item.updated_at = mut_ts
                    item.last_modified_by = current_user.id
                    if (old_status == "completed" and _normalize_item_status(item.status) != "completed") or bool(payload.get("touch_added_at")):
                        item.added_at = mut_ts
                    if "status" in payload and item.status != old_status:
                        client_checked_ts = route_learning.parse_client_timestamp(
                            payload.get("checked_at") or mut.client_timestamp,
                            fallback=now,
                        )
                        if item.status == "completed":
                            log_action = "completed"
                            record_purchase_event(db, list_id, item.name, item.category, item.id)
                            completed_item_names.append(item.name)
                            route_events_batch.append((client_checked_ts, mut_idx, "check", item.id, item.category))
                        elif item.status == "unavailable":
                            log_action = "unavailable"
                            if old_status == "completed":
                                retract_purchase_event(db, list_id, item.id)
                                route_events_batch.append((client_checked_ts, mut_idx, "uncheck", item.id, item.category))
                        else:
                            log_action = "reactivated"
                            if old_status == "completed":
                                retract_purchase_event(db, list_id, item.id)
                                route_events_batch.append((client_checked_ts, mut_idx, "uncheck", item.id, item.category))
                        activity_logs_to_add.append(models.ActivityLog(
                            list_id=list_id,
                            user_id=current_user.id,
                            action_type=log_action,
                            item_name=item.name
                        ))
                    processed += 1

        elif action == "TOGGLE_STATUS":
            if item_id:
                item = db.query(models.Item).filter(models.Item.id == item_id, models.Item.list_id == list_id).first()
                if item:
                    old_status = _normalize_item_status(item.status)
                    default_next = "completed" if old_status in ("active", "unavailable") else "active"
                    new_status = _normalize_item_status(payload.get("status", default_next))
                    item.status = new_status
                    item.updated_at = mut_ts
                    item.last_modified_by = current_user.id
                    if old_status == "completed" and new_status != "completed":
                        item.added_at = mut_ts
                    if new_status != old_status:
                        client_checked_ts = route_learning.parse_client_timestamp(
                            payload.get("checked_at") or mut.client_timestamp,
                            fallback=now,
                        )
                        if new_status == "completed":
                            log_action = "completed"
                            record_purchase_event(db, list_id, item.name, item.category, item.id)
                            completed_item_names.append(item.name)
                            route_events_batch.append((client_checked_ts, mut_idx, "check", item.id, item.category))
                        elif new_status == "unavailable":
                            log_action = "unavailable"
                            if old_status == "completed":
                                retract_purchase_event(db, list_id, item.id)
                                route_events_batch.append((client_checked_ts, mut_idx, "uncheck", item.id, item.category))
                        else:
                            log_action = "reactivated"
                            if old_status == "completed":
                                retract_purchase_event(db, list_id, item.id)
                                route_events_batch.append((client_checked_ts, mut_idx, "uncheck", item.id, item.category))
                        activity_logs_to_add.append(models.ActivityLog(
                            list_id=list_id,
                            user_id=current_user.id,
                            action_type=log_action,
                            item_name=item.name
                        ))
                    processed += 1

        elif action == "DELETE_ITEM":
            if item_id:
                item = db.query(models.Item).filter(models.Item.id == item_id, models.Item.list_id == list_id).first()
                if item:
                    item.is_deleted = True
                    item.updated_at = now
                    activity_logs_to_add.append(models.ActivityLog(
                        list_id=list_id,
                        user_id=current_user.id,
                        action_type="deleted",
                        item_name=item.name
                    ))
                    processed += 1

        elif action == "CLEAR_COMPLETED":
            completed_items = db.query(models.Item).filter(
                models.Item.list_id == list_id,
                models.Item.status.in_(["completed", "checked"]),
                models.Item.is_deleted == False
            ).all()
            for it in completed_items:
                it.is_deleted = True
                it.updated_at = now
                activity_logs_to_add.append(models.ActivityLog(
                    list_id=list_id,
                    user_id=current_user.id,
                    action_type="deleted",
                    item_name=it.name
                ))
                processed += 1

    # Alle erfassten Aktivitäten in die Datenbank schreiben
    for log_entry in activity_logs_to_add:
        db.add(log_entry)

    latest_route_sug = None
    latest_route_notif = None
    any_route_invalidated = False
    if route_events_batch:
        route_events_batch.sort(key=lambda entry: (entry[0], entry[1]))
        for ev_ts, _, ev_kind, ev_item_id, ev_cat in route_events_batch:
            if ev_kind == "check":
                route_learning.record_route_observation(
                    db,
                    db_list,
                    current_user.id,
                    ev_item_id,
                    ev_cat,
                    checked_at=ev_ts,
                    evaluate=False,
                )
            else:
                route_learning.retract_route_observation(
                    db, list_id, ev_item_id, retracted_at=ev_ts
                )
        latest_route_sug, latest_route_notif, any_route_invalidated = (
            route_learning.evaluate_route_learning_for_list(db, db_list)
        )

    _refresh_list_recency_column(db, db_list)
    db.commit()

    if route_events_batch:
        _emit_route_learning_ws_events(
            db_list.created_by,
            latest_route_sug,
            latest_route_notif,
            any_route_invalidated,
            list_id,
        )

    if processed > 0:
        manager.dispatch(list_id, {
            "event": "LIST_SYNCED",
            "payload": { "list_id": list_id }
        })
        dispatch_list_summary_to_members(db, db_list, action="items_synced")
        if activity_logs_to_add:
            manager.dispatch(list_id, {
                "event": "CHANGELOG_UPDATED",
                "payload": {}
            })

    # Listenmitglieder für Benachrichtigungen ermitteln
    members_dict = {m.id: m for m in (db_list.members or []) if m}
    if db_list.created_by and db_list.created_by not in members_dict:
        creator_user = db.query(models.User).filter(models.User.id == db_list.created_by).first()
        if creator_user:
            members_dict[creator_user.id] = creator_user

    user_display = current_user.display_name or "Ein Gruppenmitglied"

    # Push & WebSocket Notifications für neue Artikel
    if new_item_names:
        title = "Neuer Artikel" if len(new_item_names) == 1 else "Neue Artikel hinzugefügt"
        body = f"{user_display} hat {new_item_names[0]} zu '{db_list.name}' hinzugefügt." if len(new_item_names) == 1 else f"{user_display} hat {len(new_item_names)} Artikel zu '{db_list.name}' hinzugefügt."
        sync_new_push_targets = []
        sync_new_ws = []
        for member in members_dict.values():
            if member.id != current_user.id and is_user_push_enabled(member, 'settings_push_new_items'):
                notif = create_and_prune_notification(
                    db,
                    user_id=member.id,
                    title=title,
                    body=body,
                    action_url=f"/list/{db_list.id}",
                    event_type="item_added",
                )
                sync_new_push_targets.append((member.id, notif))
                sync_new_ws.append((str(member.id), {
                    "id": notif.id,
                    "notification_id": notif.id,
                    "title": notif.title,
                    "body": notif.body,
                    "url": notif.action_url,
                    "list_id": db_list.id
                }))
        db.commit()
        for target_member_id, notif in sync_new_push_targets:
            dispatch_user_push_notifications(
                background_tasks, db, target_member_id, notif, event_type="item_added"
            )
        for target_uid, ws_payload in sync_new_ws:
            manager.dispatch_user(target_uid, {
                "event": "NEW_NOTIFICATION",
                "payload": ws_payload
            })

    # Push & WebSocket Notifications für abgehakte Artikel
    if completed_item_names:
        title = "Artikel erledigt"
        body = f"{user_display} hat '{completed_item_names[0]}' in '{db_list.name}' abgehakt." if len(completed_item_names) == 1 else f"{user_display} hat {len(completed_item_names)} Artikel in '{db_list.name}' abgehakt."
        sync_comp_push_targets = []
        sync_comp_ws = []
        for member in members_dict.values():
            if member.id != current_user.id and is_user_push_enabled(member, 'settings_push_completed_items'):
                notif = create_and_prune_notification(
                    db,
                    user_id=member.id,
                    title=title,
                    body=body,
                    action_url=f"/list/{db_list.id}",
                    event_type="item_completed",
                )
                sync_comp_push_targets.append((member.id, notif))
                sync_comp_ws.append((str(member.id), {
                    "id": notif.id,
                    "notification_id": notif.id,
                    "title": notif.title,
                    "body": notif.body,
                    "url": notif.action_url,
                    "list_id": db_list.id
                }))
        db.commit()
        for target_member_id, notif in sync_comp_push_targets:
            dispatch_user_push_notifications(
                background_tasks, db, target_member_id, notif, event_type="item_completed"
            )
        for target_uid, ws_payload in sync_comp_ws:
            manager.dispatch_user(target_uid, {
                "event": "NEW_NOTIFICATION",
                "payload": ws_payload
            })

    active_items = db.query(models.Item).filter(
        models.Item.list_id == list_id,
        models.Item.is_deleted == False
    ).all()

    deleted_ids = []
    if sync_data.last_synced_at:
        try:
            since = datetime.fromisoformat(sync_data.last_synced_at.replace("Z", "+00:00"))
            del_items = db.query(models.Item.id).filter(
                models.Item.list_id == list_id,
                models.Item.is_deleted == True,
                models.Item.updated_at >= since
            ).all()
            deleted_ids = [row[0] for row in del_items]
        except Exception:
            pass

    return {
        "server_time": now.isoformat(),
        "processed_count": processed,
        "items": active_items,
        "deleted_item_ids": deleted_ids
    }


@app.post("/api/items/transfer", response_model=schemas.ItemTransferResponse)
async def transfer_items(
    req: schemas.ItemTransferRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    """Transfers one or more items atomically between two lists, merging compatible open items."""
    if req.source_list_id == req.target_list_id:
        raise HTTPException(status_code=400, detail="Quell- und Zielliste müssen unterschiedlich sein.")
    if not req.item_ids:
        return {"status": "ok", "moved_count": 0, "skipped_count": 0, "moved_ids": [], "target_items": []}

    src_list = db.query(models.List).filter(models.List.id == req.source_list_id).first()
    tgt_list = db.query(models.List).filter(models.List.id == req.target_list_id).first()
    if not src_list or not tgt_list:
        raise HTTPException(status_code=404, detail="Quell- oder Zielliste nicht gefunden.")
    if (src_list.created_by != current_user.id and current_user not in src_list.members) or (
        tgt_list.created_by != current_user.id and current_user not in tgt_list.members
    ):
        raise HTTPException(status_code=403, detail="Keine Berechtigung für eine der Listen.")

    target_open_items = db.query(models.Item).filter(
        models.Item.list_id == req.target_list_id,
        models.Item.status.in_(["active", "open", "unavailable"]),
        models.Item.is_deleted == False
    ).all()

    now = datetime.now(timezone.utc)
    desired_status = _normalize_item_status(req.target_status)
    moved_ids = []
    skipped_ids = []
    resulting_target_items = []

    for item_id in req.item_ids:
        src_item = db.query(models.Item).filter(
            models.Item.id == item_id,
            models.Item.list_id == req.source_list_id,
            models.Item.is_deleted == False
        ).first()
        if not src_item:
            skipped_ids.append(item_id)
            continue
        # Concurrent check-off protection: if another member already bought it, skip safely
        if _normalize_item_status(src_item.status) == "completed":
            skipped_ids.append(item_id)
            continue

        tgt_item, _ = _add_or_merge_target_item(
            db,
            req.target_list_id,
            target_open_items,
            name=src_item.name,
            category=src_item.category,
            quantity=src_item.quantity or 1.0,
            unit=src_item.unit or "Stk",
            note=src_item.note,
            tags=src_item.tags,
            taxonomy_id=None,
            user_id=current_user.id,
            status=desired_status,
            now=now,
        )
        src_item.is_deleted = True
        src_item.updated_at = now
        src_item.last_modified_by = current_user.id

        db.add(models.ActivityLog(
            list_id=req.target_list_id,
            user_id=current_user.id,
            action_type="added",
            item_name=src_item.name
        ))
        moved_ids.append(item_id)
        resulting_target_items.append(tgt_item)

    if moved_ids:
        _refresh_list_recency_column(db, src_list)
        _refresh_list_recency_column(db, tgt_list)
    db.commit()
    for it in resulting_target_items:
        db.refresh(it)

    if moved_ids:
        manager.dispatch(req.source_list_id, {"event": "LIST_SYNCED", "payload": {"list_id": req.source_list_id}})
        manager.dispatch(req.target_list_id, {"event": "LIST_SYNCED", "payload": {"list_id": req.target_list_id}})
        manager.dispatch(req.target_list_id, {"event": "CHANGELOG_UPDATED", "payload": {}})
        dispatch_list_summary_to_members(db, src_list, action="items_transferred")
        dispatch_list_summary_to_members(db, tgt_list, action="items_transferred")

    return {
        "status": "ok",
        "moved_count": len(moved_ids),
        "skipped_count": len(skipped_ids),
        "moved_ids": moved_ids,
        "skipped_ids": skipped_ids,
        "target_items": resulting_target_items,
    }


# --- USER PRICE & CROWD INTELLIGENCE ENDPOINTS (4.x) ---

def _build_price_snapshot_for_user(db: Session, user_id: str):
    now = datetime.now(timezone.utc)
    purged = price_service.purge_expired_crowd_aggregates(db, now=now)
    if purged > 0:
        db.commit()

    user_prices = db.query(models.UserItemPrice).filter(
        models.UserItemPrice.user_id == user_id
    ).all()
    raw_crowd = db.query(models.CrowdPriceAggregate).filter(
        ((models.CrowdPriceAggregate.source == "crowd") & (models.CrowdPriceAggregate.contributor_count >= price_service.MIN_CROWD_QUORUM))
        | (models.CrowdPriceAggregate.source == "external_open_prices")
    ).all()
    crowd_prices = [agg for agg in raw_crowd if price_service.is_aggregate_fresh(agg, now=now)]
    return {
        "user_prices": user_prices,
        "crowd_prices": crowd_prices,
    }


def _normalize_price_key(price_key_type: str, raw_key: str) -> tuple[str, str]:
    p_type = (price_key_type or "").strip().lower()
    if p_type not in ("barcode", "article"):
        raise HTTPException(status_code=400, detail="Ungültiger Preisschlüssel-Typ")
    clean_key = (raw_key or "").strip().lower()
    if p_type == "barcode":
        clean_key = "".join(ch for ch in (raw_key or "") if ch.isdigit())
    if not clean_key:
        raise HTTPException(status_code=400, detail="Preisschlüssel darf nicht leer sein")
    return p_type, clean_key


def _normalize_pack_count(raw_pack_count: int) -> int:
    val = int(raw_pack_count if raw_pack_count is not None else 1)
    if val < 1 or val > 48:
        raise HTTPException(status_code=400, detail="Packungsgröße muss zwischen 1 und 48 liegen.")
    return val


@app.get("/api/prices/snapshot", response_model=schemas.PriceSnapshotResponse)
def get_price_snapshot(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    return _build_price_snapshot_for_user(db, current_user.id)


@app.put("/api/users/me/prices", response_model=schemas.PriceSnapshotResponse)
def upsert_my_price(
    req: schemas.UserItemPriceUpsert,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if req.unit_price_eur is None or req.unit_price_eur <= 0 or req.unit_price_eur > 9999:
        raise HTTPException(status_code=400, detail="Bitte einen gültigen Preis zwischen 0,01 € und 9999 € angeben.")
    p_type, p_key = _normalize_price_key(req.price_key_type, req.price_key)
    p_count = _normalize_pack_count(req.pack_count)
    rounded_price = round(float(req.unit_price_eur), 2)
    now = datetime.now(timezone.utc)

    existing = db.query(models.UserItemPrice).filter(
        models.UserItemPrice.user_id == current_user.id,
        models.UserItemPrice.price_key_type == p_type,
        models.UserItemPrice.price_key == p_key,
        models.UserItemPrice.pack_count == p_count,
    ).first()
    if existing:
        existing.unit_price_eur = rounded_price
        existing.is_bulk_variant = bool(req.is_bulk_variant)
        existing.updated_at = now
    else:
        db.add(models.UserItemPrice(
            id=models.generate_uuid(),
            user_id=current_user.id,
            price_key_type=p_type,
            price_key=p_key,
            pack_count=p_count,
            unit_price_eur=rounded_price,
            is_bulk_variant=bool(req.is_bulk_variant),
            created_at=now,
            updated_at=now,
        ))
    db.flush()
    price_service.recompute_crowd_aggregate(db, p_type, p_key, pack_count=p_count, now=now)
    db.commit()
    return _build_price_snapshot_for_user(db, current_user.id)


@app.delete("/api/users/me/prices", response_model=schemas.PriceSnapshotResponse)
def delete_my_price(
    price_key_type: str = Query(...),
    price_key: str = Query(...),
    pack_count: int = Query(1, ge=1, le=48),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    p_type, p_key = _normalize_price_key(price_key_type, price_key)
    p_count = _normalize_pack_count(pack_count)
    db.query(models.UserItemPrice).filter(
        models.UserItemPrice.user_id == current_user.id,
        models.UserItemPrice.price_key_type == p_type,
        models.UserItemPrice.price_key == p_key,
        models.UserItemPrice.pack_count == p_count,
    ).delete(synchronize_session=False)
    db.flush()
    price_service.recompute_crowd_aggregate(db, p_type, p_key, pack_count=p_count)
    db.commit()
    return _build_price_snapshot_for_user(db, current_user.id)


@app.post("/api/users/me/prices/sync", response_model=schemas.PriceSnapshotResponse)
def sync_my_prices(
    req: schemas.UserItemPriceSyncRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    now = datetime.now(timezone.utc)
    touched_keys = set()

    for d in req.deletes:
        p_type, p_key = _normalize_price_key(d.price_key_type, d.price_key)
        p_count = _normalize_pack_count(d.pack_count)
        db.query(models.UserItemPrice).filter(
            models.UserItemPrice.user_id == current_user.id,
            models.UserItemPrice.price_key_type == p_type,
            models.UserItemPrice.price_key == p_key,
            models.UserItemPrice.pack_count == p_count,
        ).delete(synchronize_session=False)
        touched_keys.add((p_type, p_key, p_count))

    for u in req.upserts:
        if u.unit_price_eur is None or u.unit_price_eur <= 0 or u.unit_price_eur > 9999:
            continue
        p_type, p_key = _normalize_price_key(u.price_key_type, u.price_key)
        p_count = _normalize_pack_count(u.pack_count)
        rounded_price = round(float(u.unit_price_eur), 2)
        existing = db.query(models.UserItemPrice).filter(
            models.UserItemPrice.user_id == current_user.id,
            models.UserItemPrice.price_key_type == p_type,
            models.UserItemPrice.price_key == p_key,
            models.UserItemPrice.pack_count == p_count,
        ).first()
        if existing:
            existing.unit_price_eur = rounded_price
            existing.is_bulk_variant = bool(u.is_bulk_variant)
            existing.updated_at = now
        else:
            db.add(models.UserItemPrice(
                id=models.generate_uuid(),
                user_id=current_user.id,
                price_key_type=p_type,
                price_key=p_key,
                pack_count=p_count,
                unit_price_eur=rounded_price,
                is_bulk_variant=bool(u.is_bulk_variant),
                created_at=now,
                updated_at=now,
            ))
        touched_keys.add((p_type, p_key, p_count))

    db.flush()
    for pk_type, pk_val, p_count in touched_keys:
        price_service.recompute_crowd_aggregate(db, pk_type, pk_val, pack_count=p_count, now=now)
    db.commit()
    return _build_price_snapshot_for_user(db, current_user.id)


@app.get("/api/prices/barcode/{barcode}")
def lookup_barcode_community_price(
    barcode: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    clean = "".join(ch for ch in (barcode or "") if ch.isdigit())
    if len(clean) < 8:
        return {"found": False}

    now = datetime.now(timezone.utc)
    existing = db.query(models.CrowdPriceAggregate).filter(
        models.CrowdPriceAggregate.price_key_type == "barcode",
        models.CrowdPriceAggregate.price_key == clean,
    ).first()
    if existing:
        if price_service.is_aggregate_fresh(existing, now=now) and (
            existing.source == "external_open_prices" or existing.contributor_count >= price_service.MIN_CROWD_QUORUM
        ):
            return {
                "found": True,
                "aggregate": schemas.CrowdPriceAggregateResponse.model_validate(existing).model_dump()
            }
        if not price_service.is_aggregate_fresh(existing, now=now):
            db.delete(existing)
            db.commit()

    # Check if a reference price is known via barcode mapping
    ref_price = None
    mapped = db.query(models.UserItemMapping).filter(
        models.UserItemMapping.mapping_type == "barcode",
        models.UserItemMapping.lookup_key == clean,
    ).first()
    if mapped:
        ref_price = price_service.get_taxonomy_reference_price(mapped.linked_taxonomy_id or mapped.preferred_name)

    ext_price = price_service.lookup_external_open_price(clean, ref_price=ref_price)
    if ext_price is None or not price_service.is_plausible_crowd_price(ext_price, ref_price):
        return {"found": False}

    agg = models.CrowdPriceAggregate(
        id=models.generate_uuid(),
        price_key_type="barcode",
        price_key=clean,
        median_price_eur=ext_price,
        contributor_count=1,
        source="external_open_prices",
        computed_at=now,
    )
    db.add(agg)
    db.commit()
    db.refresh(agg)
    return {
        "found": True,
        "aggregate": schemas.CrowdPriceAggregateResponse.model_validate(agg).model_dump()
    }

import pathlib

# --- ANDROID APP LINKS (DIGITAL ASSET LINKS) ---
@app.get("/.well-known/assetlinks.json")
def get_android_assetlinks():
    package_name = (os.getenv("ANDROID_APP_LINK_PACKAGE") or "com.kaufpilot.app").strip() or "com.kaufpilot.app"
    raw_fingerprints = os.getenv("ANDROID_APP_LINK_SHA256_FINGERPRINTS", "")
    fingerprints = [fp.strip() for fp in raw_fingerprints.split(",") if fp.strip()]
    return JSONResponse(
        content=[
            {
                "relation": ["delegate_permission/common.handle_all_urls"],
                "target": {
                    "namespace": "android_app",
                    "package_name": package_name,
                    "sha256_cert_fingerprints": fingerprints,
                },
            }
        ],
        media_type="application/json",
    )


# --- STATIC FILES & SPA FALLBACK ---
@app.get("/{full_path:path}")
async def serve_static(full_path: str):
    """
    Catch-all Route für das Ausliefern der Vue.js SPA und statischer Dateien.
    Alle Anfragen, die nicht von der API (/api/...) oder WebSockets (/ws/...)
    gefangen werden, landen hier.
    """
    # Verhindere, dass API oder WS Routen als statische Dateien oder index.html beantwortet werden
    if full_path.startswith("api/") or full_path.startswith("ws/"):
        raise HTTPException(status_code=404, detail="Not found")

    static_dir = pathlib.Path("static").resolve()
    # Sichere Pfad-Auflösung gegen Path-Traversal
    # .resolve() entfernt /../ und macht den Pfad absolut.
    file_path = (static_dir / full_path).resolve()

    # Sicherstellen, dass die Datei auch WIRKLICH im static_dir liegt
    try:
        file_path.relative_to(static_dir)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")

    # Prüfen, ob die Datei existiert (z.B. /assets/main.js) und kein Verzeichnis ist
    if full_path and file_path.is_file():
        return FileResponse(file_path)

    # Ansonsten immer die index.html ausliefern (Vue Router History-Modus Fallback)
    index_path = static_dir / "index.html"
    if index_path.is_file():
        return FileResponse(index_path)

    raise HTTPException(status_code=404, detail="Static files not found")