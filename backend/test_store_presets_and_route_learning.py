import json
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import main
import models
import auth
from categories import (
    CATEGORIES,
    DEFAULT_CATEGORY_ORDER,
    MIGRATION_STORE_PRESETS_KEY,
    STORE_PRESETS,
    VALID_CATEGORIES,
    resolve_store_preset,
)
from database import Base, SessionLocal

client = TestClient(main.app)

TEST_EMAILS = [
    "migrate-owner@test.de",
    "route-owner@test.de",
    "route-member@test.de",
]


def _cleanup_test_entities(db, emails=TEST_EMAILS):
    users = db.query(models.User).filter(models.User.email.in_(emails)).all()
    user_ids = [u.id for u in users]
    if user_ids:
        lists = db.query(models.List).filter(models.List.created_by.in_(user_ids)).all()
        list_ids = [l.id for l in lists]
        if list_ids:
            for l in lists:
                l.members.clear()
            db.flush()
            db.query(models.Item).filter(models.Item.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.ActivityLog).filter(models.ActivityLog.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.ListInvitation).filter(models.ListInvitation.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.ListJoinRequest).filter(models.ListJoinRequest.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.ListLoyaltyCard).filter(models.ListLoyaltyCard.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.ListPaybackLink).filter(models.ListPaybackLink.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.PurchaseEvent).filter(models.PurchaseEvent.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.SuggestionSnooze).filter(models.SuggestionSnooze.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.RouteCheckoffObservation).filter(models.RouteCheckoffObservation.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.RouteOptimizationSuggestion).filter(models.RouteOptimizationSuggestion.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.Notification).filter(models.Notification.list_id.in_(list_ids)).delete(synchronize_session=False)
            db.query(models.List).filter(models.List.id.in_(list_ids)).delete(synchronize_session=False)
        db.query(models.Notification).filter(models.Notification.user_id.in_(user_ids)).delete(synchronize_session=False)
        db.query(models.RouteCheckoffObservation).filter(models.RouteCheckoffObservation.actor_user_id.in_(user_ids)).delete(synchronize_session=False)
        db.query(models.RouteOptimizationSuggestion).filter(models.RouteOptimizationSuggestion.owner_user_id.in_(user_ids)).delete(synchronize_session=False)
        db.query(models.User).filter(models.User.id.in_(user_ids)).delete(synchronize_session=False)
    db.commit()


def _create_verified_user(email: str, display_name: str, password: str = "Passwort123!"):
    db = SessionLocal()
    try:
        user = models.User(
            email=email,
            display_name=display_name,
            password_hash=auth.get_password_hash(password),
            is_admin=False,
            status="active",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        uid = user.id
    finally:
        db.close()

    token = auth.create_access_token(data={"sub": uid})
    return uid, {"Authorization": f"Bearer {token}"}


def test_12_store_presets_completeness_aliases_and_idempotent_migration(tmp_path):
    db = SessionLocal()
    try:
        _cleanup_test_entities(db)
    finally:
        db.close()

    # 1. Exact 15 categories preserved & every preset validates cleanly
    assert len(CATEGORIES) == 15
    assert len(STORE_PRESETS) == 12
    assert DEFAULT_CATEGORY_ORDER[-2] == "Tiefkühlkost"
    assert DEFAULT_CATEGORY_ORDER[-1] == "Sonstiges & Saison"

    for key, preset in STORE_PRESETS.items():
        order = preset["order"]
        assert len(order) == 15, f"Preset {key} must have 15 categories"
        assert set(order) == VALID_CATEGORIES, f"Preset {key} missing/extra categories"
        assert len(set(order)) == 15, f"Preset {key} contains duplicate categories"

    assert STORE_PRESETS["aldi"]["order"][4] == "Frühstück & Kaffee"
    assert STORE_PRESETS["aldi"]["order"][14] == "Tiefkühlkost"
    assert STORE_PRESETS["kaufland"]["order"][2] == "Trockenvorrat & Konserven"
    assert STORE_PRESETS["dm"]["order"][:2] == ["Drogerie & Pflege", "Haushalt & Putzen"]
    assert STORE_PRESETS["mueller"]["order"][:4] == [
        "Drogerie & Pflege",
        "Haushalt & Putzen",
        "Sonstiges & Saison",
        "Tierbedarf",
    ]
    assert STORE_PRESETS["metro"]["order"][:2] == ["Sonstiges & Saison", "Haushalt & Putzen"]
    assert STORE_PRESETS["metro"]["order"][-2:] == ["Fleisch, Wurst & Fisch", "Tiefkühlkost"]

    # 2. Brand alias matching & false-positive prevention
    assert resolve_store_preset(None, "Aldi Süd") == "aldi"
    assert resolve_store_preset(None, "dm Drogerie") == "dm"
    assert resolve_store_preset(None, "REWE Center") == "rewe"
    assert resolve_store_preset(None, "Lidl Plus") == "lidl"
    assert resolve_store_preset(None, "Edeka Meyer") == "edeka"
    assert resolve_store_preset(None, "Müller") == "mueller"
    assert resolve_store_preset(None, "mueller") == "mueller"
    assert resolve_store_preset(None, "Radmarkt") is None
    assert resolve_store_preset(None, "Wochenmarkt") is None

    # 3. Isolated one-time startup migration updates legacy lists once and never overwrites later edits
    mig_db_path = tmp_path / "mig_test.db"
    mig_engine = create_engine(f"sqlite:///{mig_db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=mig_engine)

    with mig_engine.connect() as conn:
        conn.exec_driver_sql(
            "INSERT INTO users (id, email, display_name, status) VALUES ('u1', 'm@x.de', 'M', 'active')"
        )
        conn.exec_driver_sql(
            "INSERT INTO lists (id, name, icon_name, created_by, share_code, category_order) VALUES "
            "('l_dm', 'dm Drogerie', 'dm', 'u1', 'AAAAAA', '[\"Getränke\"]'),"
            "('l_custom', 'Wochenmarkt', 'mdi-cart', 'u1', 'BBBBBB', NULL)"
        )
        ran = main.run_store_aisle_presets_migration_v1(conn)
        conn.commit()
        assert ran is True

        dm_row = conn.exec_driver_sql("SELECT store_preset, category_order FROM lists WHERE id='l_dm'").first()
        custom_row = conn.exec_driver_sql("SELECT store_preset, category_order FROM lists WHERE id='l_custom'").first()
        assert dm_row[0] == "dm"
        assert json.loads(dm_row[1]) == STORE_PRESETS["dm"]["order"]
        assert custom_row[0] is None
        assert json.loads(custom_row[1]) == DEFAULT_CATEGORY_ORDER

        # Manual customization after migration must survive a second startup migration check
        custom_manual = list(reversed(DEFAULT_CATEGORY_ORDER))
        conn.exec_driver_sql(
            "UPDATE lists SET category_order = ? WHERE id='l_dm'",
            (json.dumps(custom_manual, ensure_ascii=False),),
        )
        conn.commit()

        ran_again = main.run_store_aisle_presets_migration_v1(conn)
        assert ran_again is False
        after_row = conn.exec_driver_sql("SELECT category_order FROM lists WHERE id='l_dm'").first()
        assert json.loads(after_row[0]) == custom_manual

    mig_engine.dispose()

    # 4. Template apply & market reset via API
    uid, headers = _create_verified_user("migrate-owner@test.de", "Owner")
    try:
        res_dm = client.post("/api/lists", headers=headers, json={"name": "dm Drogerie"})
        assert res_dm.status_code == 200
        dm_id = res_dm.json()["id"]
        assert res_dm.json()["store_preset"] == "dm"
        assert res_dm.json()["category_order"] == STORE_PRESETS["dm"]["order"]

        r_tmpl = client.put(
            f"/api/lists/{dm_id}/aisle-order",
            headers=headers,
            json={"store_preset": "metro"},
        )
        assert r_tmpl.status_code == 200
        assert r_tmpl.json()["store_preset"] == "metro"
        assert r_tmpl.json()["category_order"] == STORE_PRESETS["metro"]["order"]

        custom_manual = list(reversed(DEFAULT_CATEGORY_ORDER))
        r_upd = client.put(
            f"/api/lists/{dm_id}/aisle-order",
            headers=headers,
            json={"category_order": custom_manual},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["category_order"] == custom_manual

        r_reset = client.put(
            f"/api/lists/{dm_id}/aisle-order",
            headers=headers,
            json={"reset_to_default": True},
        )
        assert r_reset.status_code == 200
        assert r_reset.json()["category_order"] == STORE_PRESETS["metro"]["order"]
    finally:
        db = SessionLocal()
        try:
            _cleanup_test_entities(db)
        finally:
            db.close()


def test_route_learning_toggle_filtering_owner_auth_and_zero_push(monkeypatch):
    db = SessionLocal()
    try:
        _cleanup_test_entities(db)
    finally:
        db.close()

    # Spy on push notifications to guarantee zero FCM or Web Push dispatch for route optimizations
    push_calls = []

    def _spy_dispatch(*args, **kwargs):
        notif_obj = args[3] if len(args) > 3 else kwargs.get("notif")
        push_calls.append({
            "event_type": kwargs.get("event_type"),
            "notif_event_type": getattr(notif_obj, "event_type", None),
        })

    monkeypatch.setattr(main, "dispatch_user_push_notifications", _spy_dispatch)

    owner_id, owner_headers = _create_verified_user("route-owner@test.de", "Owner")
    member_id, member_headers = _create_verified_user("route-member@test.de", "Partner")

    try:
        # Default OFF
        me = client.get("/api/users/me", headers=owner_headers).json()
        assert me["route_learning_enabled"] is False

        # Create Aldi Süd list -> automatically gets Aldi preset order
        res_list = client.post("/api/lists", headers=owner_headers, json={"name": "Aldi Süd"})
        assert res_list.status_code == 200
        list_obj = res_list.json()
        list_id = list_obj["id"]
        assert list_obj["store_preset"] == "aldi"
        assert list_obj["category_order"] == STORE_PRESETS["aldi"]["order"]

        # Add Partner as list member
        db = SessionLocal()
        try:
            lst = db.query(models.List).filter(models.List.id == list_id).first()
            partner = db.query(models.User).filter(models.User.id == member_id).first()
            lst.members.append(partner)
            db.commit()
        finally:
            db.close()

        # Helper to create 6 items across distinct categories
        cats_reverse_aldi = [
            "Tiefkühlkost",
            "Getränke",
            "Drogerie & Pflege",
            "Backen",
            "Kühlregal & Molkerei",
            "Obst & Gemüse",
        ]
        item_ids = {}
        for idx, cat in enumerate(cats_reverse_aldi):
            r_it = client.post(
                f"/api/lists/{list_id}/items",
                headers=owner_headers,
                json={"name": f"TestArtikel{idx}", "category": cat, "quantity": 1, "unit": "Stk"},
            )
            assert r_it.status_code == 200
            item_ids[cat] = r_it.json()["id"]

        # 1. With toggle OFF: checking off via /sync creates zero observations and zero suggestions
        t0 = datetime.now(timezone.utc) - timedelta(days=5)
        off_mutations = [
            {
                "action": "TOGGLE_STATUS",
                "item_id": item_ids[cat],
                "payload": {"status": "completed", "checked_at": (t0 + timedelta(minutes=i * 2)).isoformat()},
                "client_timestamp": (t0 + timedelta(minutes=i * 2)).isoformat(),
            }
            for i, cat in enumerate(cats_reverse_aldi)
        ]
        r_sync_off = client.post(f"/api/lists/{list_id}/sync", headers=owner_headers, json={"mutations": off_mutations})
        assert r_sync_off.status_code == 200
        assert client.get("/api/route-optimizations", headers=owner_headers).json() == []

        # Reactivate items and enable learning mode
        for it_id in item_ids.values():
            client.put(f"/api/items/{it_id}", headers=owner_headers, json={"status": "active"})

        upd_res = client.put(
            "/api/users/me",
            headers=owner_headers,
            json={"display_name": "Owner", "route_learning_enabled": True},
        )
        assert upd_res.status_code == 200
        assert upd_res.json()["route_learning_enabled"] is True

        # 2. Multi-person session (Owner + Member checking off within 45 min) -> DISCARDED
        t_multi = datetime.now(timezone.utc) - timedelta(days=4)
        client.post(
            f"/api/lists/{list_id}/sync",
            headers=owner_headers,
            json={
                "mutations": [
                    {
                        "action": "TOGGLE_STATUS",
                        "item_id": item_ids["Tiefkühlkost"],
                        "payload": {"status": "completed", "checked_at": t_multi.isoformat()},
                    },
                    {
                        "action": "TOGGLE_STATUS",
                        "item_id": item_ids["Getränke"],
                        "payload": {"status": "completed", "checked_at": (t_multi + timedelta(minutes=3)).isoformat()},
                    },
                    {
                        "action": "TOGGLE_STATUS",
                        "item_id": item_ids["Drogerie & Pflege"],
                        "payload": {"status": "completed", "checked_at": (t_multi + timedelta(minutes=6)).isoformat()},
                    },
                ]
            },
        )
        client.post(
            f"/api/lists/{list_id}/sync",
            headers=member_headers,
            json={
                "mutations": [
                    {
                        "action": "TOGGLE_STATUS",
                        "item_id": item_ids["Obst & Gemüse"],
                        "payload": {"status": "completed", "checked_at": (t_multi + timedelta(minutes=9)).isoformat()},
                    },
                ]
            },
        )

        # 3. Single-person session with < 4 categories (only 3 categories) -> IGNORED
        for it_id in item_ids.values():
            client.put(f"/api/items/{it_id}", headers=owner_headers, json={"status": "active"})
        t_small = datetime.now(timezone.utc) - timedelta(days=3)
        client.post(
            f"/api/lists/{list_id}/sync",
            headers=owner_headers,
            json={
                "mutations": [
                    {
                        "action": "TOGGLE_STATUS",
                        "item_id": item_ids[cat],
                        "payload": {"status": "completed", "checked_at": (t_small + timedelta(minutes=i * 2)).isoformat()},
                    }
                    for i, cat in enumerate(cats_reverse_aldi[:3])
                ]
            },
        )
        assert client.get("/api/route-optimizations", headers=owner_headers).json() == []

        # 4. First valid single-shopper offline session (with accidental uncheck retracting Obst & Gemüse)
        for it_id in item_ids.values():
            client.put(f"/api/items/{it_id}", headers=owner_headers, json={"status": "active"})
        t_s1 = datetime.now(timezone.utc) - timedelta(days=2)
        s1_mutations = [
            {
                "action": "TOGGLE_STATUS",
                "item_id": item_ids["Obst & Gemüse"],
                "payload": {"status": "completed", "checked_at": t_s1.isoformat()},
            },
            {
                "action": "TOGGLE_STATUS",
                "item_id": item_ids["Obst & Gemüse"],
                "payload": {"status": "active", "checked_at": (t_s1 + timedelta(seconds=20)).isoformat()},
            },
        ] + [
            {
                "action": "TOGGLE_STATUS",
                "item_id": item_ids[cat],
                "payload": {"status": "completed", "checked_at": (t_s1 + timedelta(minutes=2 + i * 2)).isoformat()},
            }
            for i, cat in enumerate(cats_reverse_aldi)
        ]
        client.post(f"/api/lists/{list_id}/sync", headers=owner_headers, json={"mutations": s1_mutations})
        assert client.get("/api/route-optimizations", headers=owner_headers).json() == []

        # 5. Second valid single-shopper session in same reversed order (spaced > 45 min) -> triggers suggestion!
        for it_id in item_ids.values():
            client.put(f"/api/items/{it_id}", headers=owner_headers, json={"status": "active"})
        push_calls.clear()
        t_s2 = datetime.now(timezone.utc) - timedelta(hours=2)
        s2_mutations = [
            {
                "action": "TOGGLE_STATUS",
                "item_id": item_ids[cat],
                "payload": {"status": "completed", "checked_at": (t_s2 + timedelta(minutes=i * 2)).isoformat()},
            }
            for i, cat in enumerate(cats_reverse_aldi)
        ]
        client.post(f"/api/lists/{list_id}/sync", headers=owner_headers, json={"mutations": s2_mutations})

        # Strictly ZERO route optimization pushes
        for call in push_calls:
            assert call["event_type"] != "route_optimization"
            assert call["notif_event_type"] != "route_optimization"

        # Owner gets exactly 1 suggestion and 1 route_optimization notification
        owner_opts = client.get("/api/route-optimizations", headers=owner_headers).json()
        assert len(owner_opts) == 1
        sug = owner_opts[0]
        assert sug["list_id"] == list_id
        assert sug["sample_sessions_count"] == 2
        assert sug["proposed_order"].index("Tiefkühlkost") < sug["proposed_order"].index("Obst & Gemüse")

        # Protected from 5-notification pruning cap when regular logs arrive
        db = SessionLocal()
        try:
            for n_i in range(7):
                main.create_and_prune_notification(
                    db,
                    user_id=owner_id,
                    title="Neuer Artikel",
                    body=f"Artikel {n_i}",
                    action_url=f"/list/{list_id}/{n_i}",
                    event_type="item_added",
                )
            db.commit()
        finally:
            db.close()

        notifs = client.get("/api/notifications", headers=owner_headers).json()
        route_notifs = [n for n in notifs if n.get("event_type") == "route_optimization"]
        assert len(route_notifs) == 1
        assert route_notifs[0]["suggestion_id"] == sug["id"]
        assert "Aldi Süd" in route_notifs[0]["title"]

        # Non-owner member sees ZERO suggestions and receives 403 on apply/dismiss
        assert client.get("/api/route-optimizations", headers=member_headers).json() == []
        assert client.post(f"/api/route-optimizations/{sug['id']}/apply", headers=member_headers).status_code == 403
        assert client.post(f"/api/route-optimizations/{sug['id']}/dismiss", headers=member_headers).status_code == 403

        # Owner applies suggestion -> list updates, suggestion & route notification disappear
        res_apply = client.post(f"/api/route-optimizations/{sug['id']}/apply", headers=owner_headers)
        assert res_apply.status_code == 200
        assert res_apply.json()["category_order"] == sug["proposed_order"]
        assert client.get(f"/api/lists/{list_id}", headers=member_headers).json()["category_order"] == sug["proposed_order"]
        assert client.get("/api/route-optimizations", headers=owner_headers).json() == []

        # 6. Dismiss + Cooldown & Toggle OFF clearing
        client.put(
            f"/api/lists/{list_id}/aisle-order",
            headers=owner_headers,
            json={"reset_to_default": True},
        )
        db = SessionLocal()
        try:
            temp_sug = models.RouteOptimizationSuggestion(
                list_id=list_id,
                owner_user_id=owner_id,
                proposed_order_json=json.dumps(list(reversed(DEFAULT_CATEGORY_ORDER))),
                current_order_snapshot_json=json.dumps(STORE_PRESETS["aldi"]["order"]),
                sample_sessions_count=3,
                status="pending",
            )
            db.add(temp_sug)
            db.flush()
            temp_sug_id = temp_sug.id
            db.add(
                models.Notification(
                    user_id=owner_id,
                    title="Laufweg-Optimierung für „Aldi Süd“",
                    body="Erkannt",
                    action_url=f"/profile?tab=notifications&optimization={temp_sug_id}",
                    event_type="route_optimization",
                    list_id=list_id,
                    suggestion_id=temp_sug_id,
                )
            )
            db.commit()
        finally:
            db.close()

        assert len(client.get("/api/route-optimizations", headers=owner_headers).json()) == 1

        res_dismiss = client.post(f"/api/route-optimizations/{temp_sug_id}/dismiss", headers=owner_headers)
        assert res_dismiss.status_code == 200
        assert client.get("/api/route-optimizations", headers=owner_headers).json() == []

        # New session immediately after dismiss stays blocked by 14d/3-sessions cooldown
        for it_id in item_ids.values():
            client.put(f"/api/items/{it_id}", headers=owner_headers, json={"status": "active"})
        t_cool = datetime.now(timezone.utc)
        client.post(
            f"/api/lists/{list_id}/sync",
            headers=owner_headers,
            json={
                "mutations": [
                    {
                        "action": "TOGGLE_STATUS",
                        "item_id": item_ids[cat],
                        "payload": {"status": "completed", "checked_at": (t_cool + timedelta(minutes=i * 2)).isoformat()},
                    }
                    for i, cat in enumerate(cats_reverse_aldi)
                ]
            },
        )
        assert client.get("/api/route-optimizations", headers=owner_headers).json() == []

        # Recreate pending suggestion to verify toggle OFF clears pending suggestions without altering list order
        db = SessionLocal()
        try:
            temp_sug2 = models.RouteOptimizationSuggestion(
                list_id=list_id,
                owner_user_id=owner_id,
                proposed_order_json=json.dumps(list(reversed(DEFAULT_CATEGORY_ORDER))),
                current_order_snapshot_json=json.dumps(STORE_PRESETS["aldi"]["order"]),
                sample_sessions_count=4,
                status="pending",
            )
            db.add(temp_sug2)
            db.flush()
            temp_sug2_id = temp_sug2.id
            db.add(
                models.Notification(
                    user_id=owner_id,
                    title="Laufweg-Optimierung für „Aldi Süd“",
                    body="Erkannt",
                    action_url=f"/profile?tab=notifications&optimization={temp_sug2_id}",
                    event_type="route_optimization",
                    list_id=list_id,
                    suggestion_id=temp_sug2_id,
                )
            )
            db.commit()
        finally:
            db.close()

        assert len(client.get("/api/route-optimizations", headers=owner_headers).json()) == 1

        client.put(
            "/api/users/me",
            headers=owner_headers,
            json={"display_name": "Owner", "route_learning_enabled": False},
        )
        assert client.get("/api/route-optimizations", headers=owner_headers).json() == []
        assert client.get(f"/api/lists/{list_id}", headers=owner_headers).json()["category_order"] == STORE_PRESETS["aldi"]["order"]
        after_notifs = client.get("/api/notifications", headers=owner_headers).json()
        assert all(n.get("event_type") != "route_optimization" for n in after_notifs)
    finally:
        db = SessionLocal()
        try:
            _cleanup_test_entities(db)
        finally:
            db.close()
