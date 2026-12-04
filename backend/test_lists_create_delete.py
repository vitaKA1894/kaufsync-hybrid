import os
import sys
from datetime import datetime, timezone
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from main import app
import models
import auth
from database import SessionLocal

client = TestClient(app)


def _cleanup_test_entities(db, emails):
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
            db.query(models.List).filter(models.List.id.in_(list_ids)).delete(synchronize_session=False)
        db.query(models.User).filter(models.User.id.in_(user_ids)).delete(synchronize_session=False)
    db.commit()


def test_create_and_delete_lists_with_full_relations_and_rebranding_health():
    emails = ["lists_owner@test.com", "lists_member@test.com", "lists_stranger@test.com"]
    db = SessionLocal()
    try:
        _cleanup_test_entities(db, emails)

        owner = models.User(
            email="lists_owner@test.com",
            display_name="Owner",
            password_hash=auth.get_password_hash("pw123456"),
            status="active",
        )
        member = models.User(
            email="lists_member@test.com",
            display_name="Member",
            password_hash=auth.get_password_hash("pw123456"),
            status="active",
        )
        stranger = models.User(
            email="lists_stranger@test.com",
            display_name="Stranger",
            password_hash=auth.get_password_hash("pw123456"),
            status="active",
        )
        db.add_all([owner, member, stranger])
        db.commit()
        db.refresh(owner)
        db.refresh(member)
        db.refresh(stranger)

        owner_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': owner.id})}"}
        member_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': member.id})}"}
        stranger_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': stranger.id})}"}

        # Health endpoint carries Kaufpilot branding
        health_resp = client.get("/api/health")
        assert health_resp.status_code == 200
        assert "Kaufpilot" in health_resp.json()["message"]

        # Blank/whitespace list name rejected with 400
        blank_resp = client.post("/api/lists", json={"name": "   ", "icon_name": "mdi-cart"}, headers=owner_headers)
        assert blank_resp.status_code == 400

        # Arbitrary new list name created (trimmed)
        c1 = client.post("/api/lists", json={"name": "  Test123  ", "icon_name": ""}, headers=owner_headers)
        assert c1.status_code == 200
        created = c1.json()
        assert created["name"] == "Test123"
        assert created["icon_name"] == "mdi-cart"
        list_id = created["id"]

        # Duplicate create returns existing list without error
        c_dup = client.post("/api/lists", json={"name": "Test123", "icon_name": "mdi-cart"}, headers=owner_headers)
        assert c_dup.status_code == 200
        assert c_dup.json()["id"] == list_id

        # Attach every child relationship (including soft-deleted items, activity logs, invites, requests, cards, events)
        db_list = db.query(models.List).filter(models.List.id == list_id).first()
        db_list.members.append(member)
        db.add_all([
            models.Item(list_id=list_id, name="Milch", status="active", is_deleted=False),
            models.Item(list_id=list_id, name="Brot", status="completed", is_deleted=True),
            models.ActivityLog(list_id=list_id, user_id=owner.id, action_type="added", item_name="Milch"),
            models.ListInvitation(list_id=list_id, inviter_id=owner.id, invitee_id=stranger.id, status="pending"),
            models.ListJoinRequest(list_id=list_id, user_id=stranger.id, status="pending"),
            models.ListLoyaltyCard(user_id=owner.id, list_id=list_id, code_value="123456", code_format="CODE_128"),
            models.ListPaybackLink(user_id=owner.id, list_id=list_id, enabled=True),
            models.PurchaseEvent(
                list_id=list_id,
                article_key="milch",
                display_name="Milch",
                purchased_date="2026-12-04",
            ),
            models.SuggestionSnooze(
                list_id=list_id,
                article_key="milch",
                snoozed_until=datetime.now(timezone.utc),
            ),
        ])
        db.commit()

        # Stranger cannot delete
        forbidden = client.delete(f"/api/lists/{list_id}", headers=stranger_headers)
        assert forbidden.status_code == 403

        # Non-owner member deleting leaves membership rather than deleting owner's list
        leave_resp = client.delete(f"/api/lists/{list_id}", headers=member_headers)
        assert leave_resp.status_code == 200
        assert leave_resp.json()["message"] == "Liste verlassen"
        assert db.query(models.List).filter(models.List.id == list_id).first() is not None

        # Re-add member so owner deletion exercises shared list cleanup too
        db.expire_all()
        db_list = db.query(models.List).filter(models.List.id == list_id).first()
        db_member = db.query(models.User).filter(models.User.id == member.id).first()
        db_list.members.append(db_member)
        db.commit()

        # Owner deletes list -> all child rows removed cleanly
        del_resp = client.delete(f"/api/lists/{list_id}", headers=owner_headers)
        assert del_resp.status_code == 200
        assert del_resp.json()["message"] == "Liste erfolgreich gelöscht"
        db.expire_all()
        assert db.query(models.List).filter(models.List.id == list_id).first() is None
        assert db.query(models.Item).filter(models.Item.list_id == list_id).count() == 0
        assert db.query(models.ActivityLog).filter(models.ActivityLog.list_id == list_id).count() == 0
        assert db.query(models.ListInvitation).filter(models.ListInvitation.list_id == list_id).count() == 0
        assert db.query(models.ListJoinRequest).filter(models.ListJoinRequest.list_id == list_id).count() == 0

        # Re-creating a list with the same name after deletion succeeds with a fresh ID
        recreate_resp = client.post("/api/lists", json={"name": "Test123", "icon_name": "mdi-cart"}, headers=owner_headers)
        assert recreate_resp.status_code == 200
        assert recreate_resp.json()["id"] != list_id
    finally:
        _cleanup_test_entities(db, emails)
        db.close()
