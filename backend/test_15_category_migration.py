from datetime import datetime, timezone
import json
from database import engine
import models
from main import run_15_category_migration
from categories import (
    MIGRATION_15_CATEGORIES_KEY,
    VALID_CATEGORIES,
    normalize_category,
)


def test_idempotent_15_category_migration_and_sync_normalization():
    with engine.connect() as conn:
        # Reset migration flag so we can test a fresh migration
        conn.exec_driver_sql(
            "DELETE FROM schema_migrations WHERE key = ?",
            (MIGRATION_15_CATEGORIES_KEY,),
        )

        # Ensure a test user and list exist
        user_id = "mig-test-user-1"
        list_id = "mig-test-list-1"
        conn.exec_driver_sql(
            "INSERT OR IGNORE INTO users (id, email, display_name, status) VALUES (?, ?, ?, ?)",
            (user_id, "mig@test.local", "MigUser", "active"),
        )
        conn.exec_driver_sql(
            "INSERT OR IGNORE INTO lists (id, name, icon_name, created_by, share_code) VALUES (?, ?, ?, ?, ?)",
            (list_id, "REWE Test", "mdi-cart", user_id, "MIG123"),
        )

        # Clean previous test rows
        conn.exec_driver_sql("DELETE FROM items WHERE list_id = ?", (list_id,))
        conn.exec_driver_sql("DELETE FROM purchase_events WHERE list_id = ?", (list_id,))
        conn.exec_driver_sql("DELETE FROM user_item_mappings WHERE user_id = ?", (user_id,))
        conn.exec_driver_sql("DELETE FROM shopping_templates WHERE user_id = ?", (user_id,))

        # Insert items with legacy categories
        sample_items = [
            # Priority 1: taxonomy lookup
            ("mig-i1", "Fischstäbchen", "Fleisch & Fisch", 2, "Pck.", "dringend", '["Dringend"]', "active"),
            ("mig-i2", "Hummus", "Vorratskammer", 1, "Stk", "ohne Sesam", '["Bio"]', "completed"),
            ("mig-i3", "Schokolade", "Getränke & Genussmittel", 3, "Stk", None, None, "active"),
            ("mig-i4", "Kräutermischung", "Obst & Gemüse", 1, "Stk", None, None, "unavailable"),
            # Priority 2: unknown free-text items -> legacy map
            ("mig-i5", "Unbekanntes Obst", "Obst & Gemüse", 1, "Stk", None, None, "active"),
            ("mig-i6", "Spezial-Brötchen XY", "Brot & Backwaren", 1, "Stk", None, None, "active"),
            ("mig-i7", "Metzger-Spezial XY", "Fleisch & Fisch", 1, "Stk", None, None, "active"),
            ("mig-i8", "Spezial-Joghurt XY", "Milchprodukte & Tiefkühlkost", 1, "Stk", None, None, "active"),
            ("mig-i9", "Spezial-Konserve XY", "Vorratskammer", 1, "Stk", None, None, "active"),
            ("mig-i10", "Spezial-Limo XY", "Getränke & Genussmittel", 1, "Stk", None, None, "active"),
            ("mig-i11", "Spezial-Reiniger XY", "Drogerie, Haushalt & Tierbedarf", 1, "Stk", None, None, "active"),
            ("mig-i12", "Spezial-Kram XY", "Sonstiges", 1, "Stk", None, None, "active"),
            # Priority 3: unknown category
            ("mig-i13", "Ganz Seltsam", "UralteKategorie", 1, "Stk", None, None, "active"),
        ]
        for iid, name, cat, qty, unit, note, tags, status in sample_items:
            conn.exec_driver_sql(
                "INSERT INTO items (id, list_id, name, category, quantity, unit, note, tags, status, is_deleted) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                (iid, list_id, name, cat, qty, unit, note, tags, status),
            )

        # Insert purchase_event, user_item_mapping, template_item with legacy categories
        conn.exec_driver_sql(
            "INSERT INTO purchase_events (id, list_id, article_key, display_name, category, purchased_date) VALUES (?, ?, ?, ?, ?, ?)",
            ("mig-pe1", list_id, "speiseeis", "Speiseeis", "Milchprodukte & Tiefkühlkost", "2026-11-01"),
        )
        conn.exec_driver_sql(
            "INSERT INTO user_item_mappings (id, user_id, mapping_type, lookup_key, preferred_name, preferred_category) VALUES (?, ?, ?, ?, ?, ?)",
            ("mig-um1", user_id, "article", "custom-x", "Custom X", "Drogerie, Haushalt & Tierbedarf"),
        )
        conn.exec_driver_sql(
            "INSERT INTO shopping_templates (id, user_id, name) VALUES (?, ?, ?)",
            ("mig-tpl1", user_id, "Wocheneinkauf"),
        )
        conn.exec_driver_sql(
            "INSERT INTO template_items (id, template_id, name, quantity, unit, category, order_index) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("mig-ti1", "mig-tpl1", "Mandeln", 1.0, "Stk", "Vorratskammer", 0),
        )

        # Run migration first time
        ran = run_15_category_migration(conn)
        assert ran is True

        rows = {
            r[0]: r for r in conn.exec_driver_sql(
                "SELECT id, category, quantity, unit, note, tags, status FROM items WHERE list_id = ?",
                (list_id,),
            ).fetchall()
        }
        assert rows["mig-i1"][1] == "Tiefkühlkost"
        assert rows["mig-i1"][2] == 2 and rows["mig-i1"][4] == "dringend" and rows["mig-i1"][5] == '["Dringend"]'
        assert rows["mig-i2"][1] == "Kühlregal & Molkerei" and rows["mig-i2"][6] == "completed"
        assert rows["mig-i3"][1] == "Süßigkeiten & Snacks"
        assert rows["mig-i4"][1] == "Öle, Saucen & Gewürze" and rows["mig-i4"][6] == "unavailable"
        assert rows["mig-i5"][1] == "Obst & Gemüse"
        assert rows["mig-i6"][1] == "Brot & Backwaren"
        assert rows["mig-i7"][1] == "Fleisch, Wurst & Fisch"
        assert rows["mig-i8"][1] == "Kühlregal & Molkerei"
        assert rows["mig-i9"][1] == "Trockenvorrat & Konserven"
        assert rows["mig-i10"][1] == "Getränke"
        assert rows["mig-i11"][1] == "Haushalt & Putzen"
        assert rows["mig-i12"][1] == "Sonstiges & Saison"
        assert rows["mig-i13"][1] == "Sonstiges & Saison"

        for r in rows.values():
            assert r[1] in VALID_CATEGORIES

        pe_cat = conn.exec_driver_sql("SELECT category FROM purchase_events WHERE id = 'mig-pe1'").scalar()
        assert pe_cat == "Tiefkühlkost"

        um_cat = conn.exec_driver_sql("SELECT preferred_category FROM user_item_mappings WHERE id = 'mig-um1'").scalar()
        assert um_cat == "Haushalt & Putzen"

        ti_cat = conn.exec_driver_sql("SELECT category FROM template_items WHERE id = 'mig-ti1'").scalar()
        assert ti_cat == "Backen"

        # User customizes an item category; running migration again MUST be a no-op
        conn.exec_driver_sql("UPDATE items SET category = 'Backen' WHERE id = 'mig-i5'")
        ran_again = run_15_category_migration(conn)
        assert ran_again is False
        assert conn.exec_driver_sql("SELECT category FROM items WHERE id = 'mig-i5'").scalar() == "Backen"

        # Cleanup
        conn.exec_driver_sql("DELETE FROM items WHERE list_id = ?", (list_id,))
        conn.exec_driver_sql("DELETE FROM purchase_events WHERE list_id = ?", (list_id,))
        conn.exec_driver_sql("DELETE FROM user_item_mappings WHERE user_id = ?", (user_id,))
        conn.exec_driver_sql("DELETE FROM template_items WHERE template_id = 'mig-tpl1'")
        conn.exec_driver_sql("DELETE FROM shopping_templates WHERE id = 'mig-tpl1'")
        conn.exec_driver_sql("DELETE FROM lists WHERE id = ?", (list_id,))
        conn.exec_driver_sql("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()

    # Stale client payload normalization
    assert normalize_category("Milchprodukte & Tiefkühlkost", item_name="Fischstäbchen") == "Tiefkühlkost"
    assert normalize_category("Vorratskammer", item_name="Unbekannt XYZ") == "Trockenvorrat & Konserven"
    assert normalize_category("Backen", item_name="Unbekannt XYZ") == "Backen"
