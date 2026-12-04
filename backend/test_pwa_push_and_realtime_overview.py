import json
import os
import sys
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import main
import models
import auth
from database import SessionLocal

client = TestClient(main.app)


def _cleanup_users(db, emails):
    users = db.query(models.User).filter(models.User.email.in_(emails)).all()
    for user in users:
        main._permanently_delete_user_account(db, user)
    db.commit()


def test_persistent_vapid_keys_survive_restarts(monkeypatch, tmp_path):
    orig_priv = main.VAPID_PRIVATE_KEY
    orig_pub = main.VAPID_PUBLIC_KEY
    try:
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.delenv("VAPID_PRIVATE_KEY", raising=False)
        monkeypatch.delenv("VAPID_PUBLIC_KEY", raising=False)
        main.VAPID_PRIVATE_KEY = None
        main.VAPID_PUBLIC_KEY = None

        main.init_vapid_keys()
        first_priv = main.VAPID_PRIVATE_KEY
        first_pub = main.VAPID_PUBLIC_KEY
        assert first_priv and first_pub

        vapid_file = tmp_path / ".vapid_keys.json"
        assert vapid_file.exists()
        saved = json.loads(vapid_file.read_text(encoding="utf-8"))
        assert saved["public_key"] == first_pub

        # Simulate container restart (clear in-memory globals, reload from DATA_DIR)
        main.VAPID_PRIVATE_KEY = None
        main.VAPID_PUBLIC_KEY = None
        main.init_vapid_keys()
        assert main.VAPID_PRIVATE_KEY == first_priv
        assert main.VAPID_PUBLIC_KEY == first_pub
    finally:
        main.VAPID_PRIVATE_KEY = orig_priv
        main.VAPID_PUBLIC_KEY = orig_pub


def test_dual_channel_webpush_claims_isolation_and_prune(monkeypatch):
    db = SessionLocal()
    test_emails = ["webpush-owner@test.local", "webpush-member@test.local"]
    main._reset_fcm_state()
    try:
        _cleanup_users(db, test_emails)

        owner = models.User(
            email="webpush-owner@test.local",
            display_name="OwnerPWA",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
        )
        member = models.User(
            email="webpush-member@test.local",
            display_name="MemberMobile",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
        )
        db.add_all([owner, member])
        db.commit()
        db.refresh(owner)
        db.refresh(member)

        owner_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': owner.id})}"}
        member_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': member.id})}"}

        # 1. Register TWO different PWA WebPush providers + ONE Android FCM token for the same user
        sub_chrome = "https://fcm.googleapis.com/fcm/send/chrome-sub-1"
        sub_firefox = "https://updates.push.services.mozilla.com/wpush/v2/ff-sub-2"
        assert client.post("/api/push/subscribe", json={"endpoint": sub_chrome, "p256dh": "k1", "auth": "a1"}, headers=owner_headers).status_code == 200
        assert client.post("/api/push/subscribe", json={"endpoint": sub_firefox, "p256dh": "k2", "auth": "a2"}, headers=owner_headers).status_code == 200
        assert client.post("/api/push/fcm/register", json={"token": "owner-fcm-1", "platform": "android"}, headers=owner_headers).status_code == 200

        # Also test endpoint reassignment when member logs into same browser endpoint
        assert client.post("/api/push/subscribe", json={"endpoint": sub_chrome, "p256dh": "k1b", "auth": "a1b"}, headers=member_headers).status_code == 200
        assert db.query(models.PushSubscription).filter(models.PushSubscription.endpoint == sub_chrome).count() == 1
        assert client.post("/api/push/subscribe", json={"endpoint": sub_chrome, "p256dh": "k1", "auth": "a1"}, headers=owner_headers).status_code == 200

        # 2. Verify pywebpush receives fresh isolated claims + non-zero TTL + parallel FCM wakeup
        webpush_calls = []
        fcm_calls = []

        def fake_webpush(subscription_info, data, vapid_private_key, vapid_claims, ttl=0, timeout=None, **kwargs):
            # Simulate pywebpush mutating passed claims dict in-place
            vapid_claims["aud"] = "MUTATED_AUD"
            webpush_calls.append({
                "endpoint": subscription_info["endpoint"],
                "data": json.loads(data),
                "ttl": ttl,
                "claims_sub": vapid_claims.get("sub"),
            })
            return None

        class FakeMsg:
            def __init__(self, token=None, data=None, android=None, notification=None):
                self.token = token
                self.data = data
                self.android = android
                self.notification = notification

        class FakeMessaging:
            Message = FakeMsg
            AndroidConfig = lambda priority="high": {"priority": priority}

            @staticmethod
            def send(msg, app=None):
                fcm_calls.append(msg)
                return "ok"

        monkeypatch.setattr(main, "webpush", fake_webpush)
        monkeypatch.setattr(main, "_get_fcm_app", lambda: object())
        monkeypatch.setattr(main, "firebase_messaging", FakeMessaging)

        test_res = client.post("/api/push/test", headers=owner_headers)
        assert test_res.status_code == 200
        body = test_res.json()
        assert body["subscriptions_count"] == 2
        assert body["web_push_sent"] == 2
        assert body["web_push_failed"] == 0
        assert body["fcm_tokens_count"] == 1
        assert body["vapid_configured"] is True

        assert len(webpush_calls) == 2
        assert {c["endpoint"] for c in webpush_calls} == {sub_chrome, sub_firefox}
        assert all(c["ttl"] >= 3600 for c in webpush_calls), "WebPush must use non-zero TTL for closed/backgrounded PWAs"
        assert "aud" not in main.VAPID_CLAIMS, "Global VAPID_CLAIMS must never be mutated across requests"
        assert len(fcm_calls) == 1 and fcm_calls[0].token == "owner-fcm-1"

        # 3. Simulate 410 Gone on sub_firefox: must prune sub_firefox while keeping sub_chrome & FCM token
        class Resp410:
            status_code = 410

        def failing_webpush(subscription_info, data, vapid_private_key, vapid_claims, ttl=0, timeout=None, **kwargs):
            if subscription_info["endpoint"] == sub_firefox:
                raise main.WebPushException("Gone", response=Resp410())
            return None

        monkeypatch.setattr(main, "webpush", failing_webpush)
        test_res_2 = client.post("/api/push/test", headers=owner_headers)
        assert test_res_2.status_code == 200
        body_2 = test_res_2.json()
        assert body_2["web_push_sent"] == 1
        assert body_2["web_push_failed"] == 1

        db.expire_all()
        remaining = db.query(models.PushSubscription).filter(models.PushSubscription.user_id == owner.id).all()
        assert [s.endpoint for s in remaining] == [sub_chrome]
        assert db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.user_id == owner.id).count() == 1

        # 4. Browser-only unsubscribe does not touch owner's Android FCM token
        unsub_res = client.delete(f"/api/push/unsubscribe?endpoint={sub_chrome}", headers=owner_headers)
        assert unsub_res.status_code == 200
        assert unsub_res.json()["deleted"] == 1
        assert db.query(models.PushSubscription).filter(models.PushSubscription.user_id == owner.id).count() == 0
        assert db.query(models.FcmDeviceToken).filter(models.FcmDeviceToken.user_id == owner.id).count() == 1
    finally:
        main._reset_fcm_state()
        _cleanup_users(db, test_emails)
        db.close()


def test_user_scoped_realtime_fanout_for_meine_listen(monkeypatch):
    db = SessionLocal()
    test_emails = ["rt-owner@test.local", "rt-member@test.local", "rt-outsider@test.local"]
    try:
        _cleanup_users(db, test_emails)

        owner = models.User(
            email="rt-owner@test.local",
            display_name="Anna",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
        )
        member = models.User(
            email="rt-member@test.local",
            display_name="Ben",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
            settings_push_new_items=False,  # Ensure live UI updates STILL fire when push alerts are disabled!
        )
        outsider = models.User(
            email="rt-outsider@test.local",
            display_name="Carla",
            password_hash=auth.get_password_hash("pass123"),
            status="active",
        )
        db.add_all([owner, member, outsider])
        db.commit()
        db.refresh(owner)
        db.refresh(member)
        db.refresh(outsider)

        owner_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': owner.id})}"}
        member_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': member.id})}"}
        outsider_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': outsider.id})}"}

        dispatched_user_events = []
        orig_dispatch_user = main.manager.dispatch_user

        def capture_dispatch_user(uid, msg):
            dispatched_user_events.append((str(uid), msg))
            return orig_dispatch_user(uid, msg)

        monkeypatch.setattr(main.manager, "dispatch_user", capture_dispatch_user)

        # 1. Create list -> emits LIST_UPDATED + LIST_SUMMARY_UPDATED to creator
        list_res = client.post("/api/lists", json={"name": "Edeka Live"}, headers=owner_headers)
        assert list_res.status_code == 200
        list_id = list_res.json()["id"]
        assert any(
            uid == owner.id and m["event"] == "LIST_SUMMARY_UPDATED" and m["payload"]["action"] == "list_created"
            for uid, m in dispatched_user_events
        )

        # 2. Outsider requests join -> owner receives JOIN_REQUEST_RECEIVED + join_request_created; approve -> both notified
        dispatched_user_events.clear()
        share_code = list_res.json()["share_code"]
        join_res = client.post("/api/lists/join", json={"share_code": share_code}, headers=member_headers)
        assert join_res.status_code == 200
        assert any(uid == owner.id and m["event"] == "JOIN_REQUEST_RECEIVED" for uid, m in dispatched_user_events)
        assert any(
            uid == owner.id and m["event"] == "LIST_SUMMARY_UPDATED" and m["payload"]["action"] == "join_request_created"
            for uid, m in dispatched_user_events
        )

        req_row = db.query(models.ListJoinRequest).filter(models.ListJoinRequest.list_id == list_id).first()
        dispatched_user_events.clear()
        app_res = client.post(f"/api/lists/{list_id}/join-requests/{req_row.id}/approve", headers=owner_headers)
        assert app_res.status_code == 200
        assert any(uid == owner.id and m["event"] == "JOIN_REQUEST_RESOLVED" for uid, m in dispatched_user_events)
        assert any(uid == member.id and m["event"] == "JOIN_REQUEST_RESOLVED" for uid, m in dispatched_user_events)

        # 3. Item added by owner -> BOTH owner and member (even with settings_push_new_items=False!) receive LIST_SUMMARY_UPDATED
        dispatched_user_events.clear()
        add_res = client.post(
            f"/api/lists/{list_id}/items",
            json={"name": "Haferdrink", "quantity": 1, "unit": "Stk", "category": "Milch & Käse"},
            headers=owner_headers,
        )
        assert add_res.status_code == 200
        item_id = add_res.json()["id"]
        for expected_uid in (owner.id, member.id):
            assert any(
                uid == expected_uid
                and m["event"] == "LIST_SUMMARY_UPDATED"
                and m["payload"]["list_id"] == list_id
                and m["payload"]["action"] == "item_created"
                and m["payload"]["open_items_count"] == 1
                and m["payload"]["item"]["id"] == item_id
                for uid, m in dispatched_user_events
            )
        assert all(uid != outsider.id for uid, _ in dispatched_user_events)

        # 4. Sync check-off + bulk add via /sync -> fans out items_synced with updated counts to ALL members
        dispatched_user_events.clear()
        sync_res = client.post(
            f"/api/lists/{list_id}/sync",
            json={
                "mutations": [
                    {"id": "m1", "action": "TOGGLE_STATUS", "item_id": item_id, "payload": {"status": "completed"}},
                    {"id": "m2", "action": "ADD_ITEM", "payload": {"name": "Äpfel", "quantity": 4, "unit": "Stk", "category": "Obst & Gemüse"}},
                    {"id": "m3", "action": "ADD_ITEM", "payload": {"name": "Butter", "quantity": 1, "unit": "Stk", "category": "Milch & Käse"}},
                ]
            },
            headers=member_headers,
        )
        assert sync_res.status_code == 200
        for expected_uid in (owner.id, member.id):
            assert any(
                uid == expected_uid
                and m["event"] == "LIST_SUMMARY_UPDATED"
                and m["payload"]["action"] == "items_synced"
                and m["payload"]["open_items_count"] == 2
                and m["payload"]["checked_items_count"] == 1
                for uid, m in dispatched_user_events
            )

        # 5. Start & finish shopping -> updates active_shoppers on GET /api/lists/{id} and fans out to users
        dispatched_user_events.clear()
        assert client.post(f"/api/lists/{list_id}/start-shopping", headers=member_headers).status_code == 200
        assert any(
            uid == owner.id and m["event"] == "SHOPPING_STARTED" and len(m["payload"]["active_shoppers"]) == 1
            for uid, m in dispatched_user_events
        )
        single_res = client.get(f"/api/lists/{list_id}", headers=owner_headers)
        assert single_res.status_code == 200
        assert len(single_res.json()["active_shoppers"]) == 1
        assert single_res.json()["active_shoppers"][0]["display_name"] == "Ben"
        assert client.get(f"/api/lists/{list_id}", headers=outsider_headers).status_code == 403

        dispatched_user_events.clear()
        assert client.post(f"/api/lists/{list_id}/finish-shopping", headers=member_headers).status_code == 200
        assert any(
            uid == owner.id and m["event"] == "SHOPPING_FINISHED" and m["payload"]["active_shoppers"] == []
            for uid, m in dispatched_user_events
        )

        # 6. Delete list -> emits LIST_DELETED to all affected users
        dispatched_user_events.clear()
        del_res = client.delete(f"/api/lists/{list_id}", headers=owner_headers)
        assert del_res.status_code == 200
        for expected_uid in (owner.id, member.id):
            assert any(
                uid == expected_uid and m["event"] == "LIST_DELETED" and m["payload"]["list_id"] == list_id
                for uid, m in dispatched_user_events
            )
    finally:
        main._active_shoppers_by_list.clear()
        _cleanup_users(db, test_emails)
        db.close()
