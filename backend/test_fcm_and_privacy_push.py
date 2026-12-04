import os
import sys
from types import SimpleNamespace
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import main
from main import app
import models
import auth
from database import SessionLocal

client = TestClient(app)


class UnregisteredError(Exception):
    pass


def _cleanup_users(db, emails):
    users = db.query(models.User).filter(models.User.email.in_(emails)).all()
    for user in users:
        main._permanently_delete_user_account(db, user)
    db.commit()


def test_lazy_firebase_init_without_credentials(monkeypatch):
    monkeypatch.delenv("FIREBASE_CREDENTIALS_PATH", raising=False)
    main._reset_fcm_state()
    try:
        assert main._get_fcm_app() is None
        assert main.send_fcm_wakeup("token-abc", "notif-1", "test") is False
    finally:
        main._reset_fcm_state()


def test_fcm_token_lifecycle_privacy_payload_stale_prune_and_admin_stats(monkeypatch):
    db = SessionLocal()
    test_emails = ["fcm-owner@test.local", "fcm-member@test.local", "fcm-admin@test.local"]
    main._reset_fcm_state()
    try:
        _cleanup_users(db, test_emails)

        owner = models.User(
            email="fcm-owner@test.local",
            display_name="OwnerSecretName",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
        )
        member = models.User(
            email="fcm-member@test.local",
            display_name="MemberSecretName",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
        )
        admin = models.User(
            email="fcm-admin@test.local",
            display_name="AdminUser",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
            is_admin=True,
        )
        db.add_all([owner, member, admin])
        db.commit()
        db.refresh(owner)
        db.refresh(member)
        db.refresh(admin)

        owner_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': owner.id})}"}
        member_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': member.id})}"}
        admin_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': admin.id})}"}

        # 1. Empty token is rejected
        bad_reg = client.post("/api/push/fcm/register", json={"token": "   "}, headers=owner_headers)
        assert bad_reg.status_code == 400

        # 2. Register token on member -> then reassign same device token to owner
        r1 = client.post("/api/push/fcm/register", json={"token": "fcm-device-tok-1", "platform": "android"}, headers=member_headers)
        assert r1.status_code == 200
        r2 = client.post("/api/push/fcm/register", json={"token": "fcm-device-tok-1", "platform": "android"}, headers=owner_headers)
        assert r2.status_code == 200

        tok_rows = db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.token == "fcm-device-tok-1").all()
        assert len(tok_rows) == 1
        assert tok_rows[0].user_id == owner.id, "Re-registering an existing device token must reassign ownership"

        # 3. Admin stats sees owner as having push via FCM token even without Web PushSubscription
        stats_res = client.get("/api/admin/stats", headers=admin_headers)
        assert stats_res.status_code == 200
        stats_users = {u["email"]: u for u in stats_res.json()["user_list"]}
        assert stats_users["fcm-owner@test.local"]["has_push"] is True

        # 4. Shared list creation + privacy-mode FCM wake-up on sensitive item creation
        shared_list = models.List(name="Geheimer Wocheneinkauf", created_by=owner.id, members=[member])
        db.add(shared_list)
        db.commit()
        db.refresh(shared_list)

        sent_fcm_messages = []

        class FakeMessage:
            def __init__(self, token=None, data=None, android=None, notification=None, **kwargs):
                self.token = token
                self.data = data
                self.android = android
                self.notification = notification

        class FakeAndroidConfig:
            def __init__(self, priority=None, **kwargs):
                self.priority = priority

        class FakeMessagingModule:
            Message = FakeMessage
            AndroidConfig = FakeAndroidConfig

            @staticmethod
            def send(msg, app=None):
                sent_fcm_messages.append(msg)
                return "projects/test/messages/1"

        monkeypatch.setattr(main, "_get_fcm_app", lambda: object())
        monkeypatch.setattr(main, "firebase_messaging", FakeMessagingModule)

        add_item_res = client.post(
            f"/api/lists/{shared_list.id}/items",
            json={"name": "Streng Geheime Pralinen", "quantity": 2, "unit": "Stk", "category": "Süßes & Snacks"},
            headers=member_headers,
        )
        assert add_item_res.status_code == 200

        assert len(sent_fcm_messages) == 1, f"Expected 1 FCM wakeup for owner, got {len(sent_fcm_messages)}"
        fcm_msg = sent_fcm_messages[0]
        assert fcm_msg.token == "fcm-device-tok-1"
        assert fcm_msg.notification is None, "FCM message MUST NOT include top-level notification payload"
        assert fcm_msg.android.priority == "high"
        assert set(fcm_msg.data.keys()) == {"type", "notification_id", "event_type"}
        assert fcm_msg.data["type"] == "wakeup"
        assert fcm_msg.data["event_type"] == "item_added"

        serialized_payload = str(fcm_msg.data)
        for sensitive in ["Pralinen", "Geheimer", "Wocheneinkauf", "MemberSecretName", "OwnerSecretName"]:
            assert sensitive not in serialized_payload, f"Sensitive value {sensitive!r} leaked into FCM payload"

        # 5. Direct detail fetch for Android MessagingService works for owner and rejects member/unauth
        notif_id = fcm_msg.data["notification_id"]
        detail_res = client.get(f"/api/notifications/{notif_id}", headers=owner_headers)
        assert detail_res.status_code == 200
        detail_json = detail_res.json()
        assert detail_json["notification_id"] == notif_id
        assert detail_json["event_type"] == "item_added"
        assert "Streng Geheime Pralinen" in detail_json["body"]
        assert detail_json["list_id"] == shared_list.id
        assert detail_json["deep_link_path"] == f"/list/{shared_list.id}"

        assert client.get(f"/api/notifications/{notif_id}", headers=member_headers).status_code == 404
        assert client.get(f"/api/notifications/{notif_id}").status_code == 401

        # 6. POST /api/push/test reports fcm_tokens_count and sends wakeup
        sent_fcm_messages.clear()
        test_res = client.post("/api/push/test", headers=owner_headers)
        assert test_res.status_code == 200
        test_body = test_res.json()
        assert test_body["fcm_tokens_count"] == 1
        assert len(sent_fcm_messages) == 1
        assert sent_fcm_messages[0].data["event_type"] == "test"

        # 7. Stale token UNREGISTERED auto-pruning
        client.post("/api/push/fcm/register", json={"token": "fcm-stale-tok", "platform": "android"}, headers=owner_headers)

        class PruneMessagingModule:
            Message = FakeMessage
            AndroidConfig = FakeAndroidConfig

            @staticmethod
            def send(msg, app=None):
                raise UnregisteredError("Requested entity was not found (UNREGISTERED)")

        monkeypatch.setattr(main, "firebase_messaging", PruneMessagingModule)
        assert main.send_fcm_wakeup("fcm-stale-tok", notif_id, "test") is False
        db.expire_all()
        assert db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.token == "fcm-stale-tok").first() is None

        # 8. Unregister endpoint removes user's token
        unreg_res = client.delete("/api/push/fcm/unregister?token=fcm-device-tok-1", headers=owner_headers)
        assert unreg_res.status_code == 200
        assert unreg_res.json()["deleted"] == 1

        # 9. Account deletion removes remaining FCM tokens of user cleanly
        client.post("/api/push/fcm/register", json={"token": "fcm-member-tok", "platform": "android"}, headers=member_headers)
        del_res = client.request("DELETE", "/api/users/me", json={"current_password": "pass123"}, headers=member_headers)
        assert del_res.status_code == 200
        db.expire_all()
        assert db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.token == "fcm-member-tok").first() is None
    finally:
        main._reset_fcm_state()
        _cleanup_users(db, test_emails)
        db.close()
