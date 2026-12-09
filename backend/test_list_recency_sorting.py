from datetime import datetime, timedelta, timezone
import os
import sys
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import auth
import main
import models
from database import SessionLocal

client = TestClient(main.app)


def _cleanup_users(db, emails):
    users = db.query(models.User).filter(models.User.email.in_(emails)).all()
    for user in users:
        main._permanently_delete_user_account(db, user)
    db.commit()


def test_dynamic_recency_sorting_and_realtime_summary_lifecycle(monkeypatch):
    db = SessionLocal()
    test_emails = ["recency-owner@test.local", "recency-member@test.local"]
    try:
        _cleanup_users(db, test_emails)

        owner = models.User(
            email="recency-owner@test.local",
            display_name="Anna",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
        )
        member = models.User(
            email="recency-member@test.local",
            display_name="Ben",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
        )
        db.add_all([owner, member])
        db.commit()
        db.refresh(owner)
        db.refresh(member)

        owner_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': owner.id})}"}
        member_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': member.id})}"}

        dispatched = []
        orig_dispatch_user = main.manager.dispatch_user

        def capture_dispatch(uid, msg):
            dispatched.append((str(uid), msg))
            return orig_dispatch_user(uid, msg)

        monkeypatch.setattr(main.manager, "dispatch_user", capture_dispatch)

        # Create lists in non-alphabetical / mixed order; all empty initially -> alphabetical bottom order
        list_ids = {}
        for name in ["Netto", "dm", "REWE", "Kaufland", "Lidl", "Edeka"]:
            res = client.post("/api/lists", json={"name": name}, headers=owner_headers)
            assert res.status_code == 200
            body = res.json()
            assert body["open_item_count"] == 0
            assert body["last_item_added_at"] is None
            list_ids[name] = body["id"]

        # Share REWE with member
        rewe_row = db.query(models.List).filter(models.List.id == list_ids["REWE"]).first()
        rewe_row.members.append(member)
        db.commit()

        initial_order = [l["name"] for l in client.get("/api/lists", headers=owner_headers).json()]
        assert initial_order == ["dm", "Edeka", "Kaufland", "Lidl", "Netto", "REWE"]

        # Seed dm (yesterday) & Lidl (1 hour ago) with existing open items
        now = datetime.now(timezone.utc)
        dm_item_1 = models.Item(
            list_id=list_ids["dm"],
            name="Shampoo",
            status="active",
            created_at=now - timedelta(days=1),
            added_at=now - timedelta(days=1),
            updated_at=now - timedelta(days=1),
        )
        dm_item_2 = models.Item(
            list_id=list_ids["dm"],
            name="Seife",
            status="active",
            created_at=now - timedelta(days=1, minutes=10),
            added_at=now - timedelta(days=1, minutes=10),
            updated_at=now - timedelta(days=1, minutes=10),
        )
        lidl_item = models.Item(
            list_id=list_ids["Lidl"],
            name="Milch",
            status="active",
            created_at=now - timedelta(hours=1),
            added_at=now - timedelta(hours=1),
            updated_at=now - timedelta(hours=1),
        )
        db.add_all([dm_item_1, dm_item_2, lidl_item])
        db.commit()

        # Acceptance 1 & 2: Add new item to Edeka -> Edeka (1st), Lidl (2nd), dm (3rd); empty alphabetically below
        add_edeka = client.post(
            f"/api/lists/{list_ids['Edeka']}/items",
            json={"name": "Tomaten", "quantity": 4, "unit": "Stk"},
            headers=owner_headers,
        )
        assert add_edeka.status_code == 200
        edeka_item_id = add_edeka.json()["id"]
        assert add_edeka.json()["added_at"] is not None

        lists_after_edeka = client.get("/api/lists", headers=owner_headers).json()
        assert [l["name"] for l in lists_after_edeka] == ["Edeka", "Lidl", "dm", "Kaufland", "Netto", "REWE"]

        # Acceptance 4: Checking off a non-final article (Seife) in dm must NOT promote dm
        check_dm_nonfinal = client.put(
            f"/api/items/{dm_item_2.id}",
            json={"status": "completed"},
            headers=owner_headers,
        )
        assert check_dm_nonfinal.status_code == 200
        assert [l["name"] for l in client.get("/api/lists", headers=owner_headers).json()] == [
            "Edeka", "Lidl", "dm", "Kaufland", "Netto", "REWE"
        ]

        # Editing note on dm_item_1 must NOT promote dm either
        edit_note_res = client.put(
            f"/api/items/{dm_item_1.id}",
            json={"note": "Ohne Silikone"},
            headers=owner_headers,
        )
        assert edit_note_res.status_code == 200
        assert [l["name"] for l in client.get("/api/lists", headers=owner_headers).json()] == [
            "Edeka", "Lidl", "dm", "Kaufland", "Netto", "REWE"
        ]

        # Acceptance 3: Completing LAST open article in Edeka drops Edeka to bottom empty section
        complete_edeka = client.put(
            f"/api/items/{edeka_item_id}",
            json={"status": "completed"},
            headers=owner_headers,
        )
        assert complete_edeka.status_code == 200
        lists_after_edeka_done = client.get("/api/lists", headers=owner_headers).json()
        assert [l["name"] for l in lists_after_edeka_done] == ["Lidl", "dm", "Edeka", "Kaufland", "Netto", "REWE"]
        edeka_summary = next(l for l in lists_after_edeka_done if l["name"] == "Edeka")
        assert edeka_summary["open_item_count"] == 0
        assert edeka_summary["last_item_added_at"] is None

        # Unchecking / reactivating completed article promotes Edeka right back to #1
        uncheck_edeka = client.put(
            f"/api/items/{edeka_item_id}",
            json={"status": "active"},
            headers=owner_headers,
        )
        assert uncheck_edeka.status_code == 200
        assert [l["name"] for l in client.get("/api/lists", headers=owner_headers).json()[:3]] == [
            "Edeka", "Lidl", "dm"
        ]

        # Acceptance 5: Recipe/bulk import into shared REWE promotes REWE to #1 and broadcasts summary to member
        dispatched.clear()
        bulk_res = client.post(
            f"/api/lists/{list_ids['REWE']}/items/bulk",
            json={
                "recipe_title": "Pasta",
                "items": [
                    {"name": "Spaghetti", "quantity": 500, "unit": "g"},
                    {"name": "Passierte Tomaten", "quantity": 1, "unit": "Dose"},
                ],
            },
            headers=owner_headers,
        )
        assert bulk_res.status_code == 200
        assert any(
            uid == member.id
            and msg["event"] == "LIST_SUMMARY_UPDATED"
            and msg["payload"]["list_id"] == list_ids["REWE"]
            and msg["payload"]["open_item_count"] == 2
            and msg["payload"]["last_item_added_at"] is not None
            for uid, msg in dispatched
        )

        member_lists = client.get("/api/lists", headers=member_headers).json()
        assert [l["name"] for l in member_lists] == ["REWE"]
        owner_lists = client.get("/api/lists", headers=owner_headers).json()
        assert [l["name"] for l in owner_lists] == ["REWE", "Edeka", "Lidl", "dm", "Kaufland", "Netto"]

        # Edge case: Deleting newest article while older open article remains falls back cleanly to older timestamp
        add_second_dm = client.post(
            f"/api/lists/{list_ids['dm']}/items",
            json={"name": "Zahnpasta", "quantity": 1, "unit": "Stk"},
            headers=owner_headers,
        )
        assert add_second_dm.status_code == 200
        zahnpasta_id = add_second_dm.json()["id"]
        assert client.get("/api/lists", headers=owner_headers).json()[0]["name"] == "dm"

        del_res = client.delete(f"/api/items/{zahnpasta_id}", headers=owner_headers)
        assert del_res.status_code == 200
        after_del_order = [l["name"] for l in client.get("/api/lists", headers=owner_headers).json()]
        # dm reverts behind REWE, Edeka, Lidl while staying above empty Kaufland/Netto
        assert after_del_order == ["REWE", "Edeka", "Lidl", "dm", "Kaufland", "Netto"]

        # Re-adding existing open item (touch_added_at=True via sync UPDATE_ITEM) promotes dm to #1
        readd_sync = client.post(
            f"/api/lists/{list_ids['dm']}/sync",
            json={
                "mutations": [
                    {
                        "id": "readd-1",
                        "action": "UPDATE_ITEM",
                        "item_id": dm_item_1.id,
                        "payload": {"quantity": 2, "touch_added_at": True},
                    }
                ]
            },
            headers=owner_headers,
        )
        assert readd_sync.status_code == 200
        assert client.get("/api/lists", headers=owner_headers).json()[0]["name"] == "dm"

        # Deleting all items in dm moves it back to bottom empty section alphabetically
        assert client.delete(f"/api/items/{dm_item_1.id}", headers=owner_headers).status_code == 200
        final_order = [l["name"] for l in client.get("/api/lists", headers=owner_headers).json()]
        assert final_order == ["REWE", "Edeka", "Lidl", "dm", "Kaufland", "Netto"]
    finally:
        _cleanup_users(db, test_emails)
        db.close()


def test_legacy_items_without_added_at_fallback_and_transfer_promotion():
    db = SessionLocal()
    test_emails = ["legacy-recency@test.local"]
    try:
        _cleanup_users(db, test_emails)
        user = models.User(
            email="legacy-recency@test.local",
            display_name="Legacy",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': user.id})}"}

        r_penny = client.post("/api/lists", json={"name": "Penny"}, headers=headers).json()
        r_aldi = client.post("/api/lists", json={"name": "Aldi"}, headers=headers).json()
        r_bau = client.post("/api/lists", json={"name": "Baumarkt"}, headers=headers).json()

        now = datetime.now(timezone.utc)
        # Penny has legacy item with created_at only (added_at=None)
        penny_item = models.Item(
            list_id=r_penny["id"],
            name="Brötchen",
            status="active",
            created_at=now - timedelta(hours=2),
            added_at=None,
        )
        # Baumarkt has active legacy item with neither added_at nor created_at -> active Group 1, below timestamped
        bau_item = models.Item(
            list_id=r_bau["id"],
            name="Schrauben",
            status="active",
            created_at=None,
            added_at=None,
        )
        db.add_all([penny_item, bau_item])
        db.commit()
        # Simulate pre-migration legacy NULL timestamps via SQL UPDATE (bypasses ORM insert defaults)
        db.execute(
            text("UPDATE items SET added_at = NULL WHERE id = :pid"),
            {"pid": penny_item.id},
        )
        db.execute(
            text("UPDATE items SET created_at = NULL, added_at = NULL WHERE id = :bid"),
            {"bid": bau_item.id},
        )
        db.commit()
        db.expire_all()

        order = client.get("/api/lists", headers=headers).json()
        assert [l["name"] for l in order] == ["Penny", "Baumarkt", "Aldi"]
        assert order[0]["last_item_added_at"] is not None
        assert order[1]["open_item_count"] == 1
        assert order[1]["last_item_added_at"] is None
        assert order[2]["open_item_count"] == 0

        # Transfer Brötchen from Penny -> Aldi promotes Aldi to #1 and drops Penny to bottom empty section
        xfer = client.post(
            "/api/items/transfer",
            json={
                "source_list_id": r_penny["id"],
                "target_list_id": r_aldi["id"],
                "item_ids": [penny_item.id],
                "target_status": "active",
            },
            headers=headers,
        )
        assert xfer.status_code == 200
        after_xfer = [l["name"] for l in client.get("/api/lists", headers=headers).json()]
        assert after_xfer == ["Aldi", "Baumarkt", "Penny"]
    finally:
        _cleanup_users(db, test_emails)
        db.close()
