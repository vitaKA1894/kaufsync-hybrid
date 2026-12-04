import asyncio
import os
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from pywebpush import WebPushException

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import main
import models
import auth
from database import SessionLocal

client = TestClient(main.app)


class _HangingWebSocket:
    def __init__(self, delay=5.0):
        self.delay = delay
        self.closed = False

    async def send_json(self, _msg):
        await asyncio.sleep(self.delay)

    async def close(self, code=1001):
        self.closed = True


class _HealthyWebSocket:
    def __init__(self):
        self.messages = []

    async def send_json(self, msg):
        self.messages.append(msg)

    async def close(self, code=1001):
        pass


def _cleanup(db, emails):
    users = db.query(models.User).filter(models.User.email.in_(emails)).all()
    uids = [u.id for u in users]
    if uids:
        lists = db.query(models.List).filter(models.List.created_by.in_(uids)).all()
        lids = [l.id for l in lists]
        if lids:
            for l in lists:
                l.members.clear()
            db.flush()
            db.query(models.Item).filter(models.Item.list_id.in_(lids)).delete(synchronize_session=False)
            db.query(models.ListJoinRequest).filter(models.ListJoinRequest.list_id.in_(lids)).delete(synchronize_session=False)
            db.query(models.List).filter(models.List.id.in_(lids)).delete(synchronize_session=False)
        db.query(models.Notification).filter(models.Notification.user_id.in_(uids)).delete(synchronize_session=False)
        db.query(models.PushSubscription).filter(models.PushSubscription.user_id.in_(uids)).delete(synchronize_session=False)
        db.query(models.User).filter(models.User.id.in_(uids)).delete(synchronize_session=False)
    db.commit()


def test_sqlite_wal_nonblocking_ws_and_push_pruning():
    db = SessionLocal()
    emails = ["perf_owner@test.com"]
    try:
        _cleanup(db, emails)
        mode_row = db.execute(models.Item.__table__.select().limit(0))  # verify connection ok
        wal_mode = db.connection().exec_driver_sql("PRAGMA journal_mode;").scalar()
        assert str(wal_mode).lower() == "wal", f"Expected SQLite WAL mode, got {wal_mode}"

        owner = models.User(
            email="perf_owner@test.com",
            display_name="PerfOwner",
            password_hash=auth.get_password_hash("pw123456"),
            status="active",
        )
        db.add(owner)
        db.commit()
        db.refresh(owner)

        # Register a hung mobile socket + healthy socket before creating a list
        hanging_ws = _HangingWebSocket(delay=5.0)
        healthy_ws = _HealthyWebSocket()
        main.manager.user_active_connections[str(owner.id)] = [hanging_ws, healthy_ws]

        owner_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': owner.id})}"}
        t0 = time.perf_counter()
        create_resp = client.post("/api/lists", json={"name": "Zweite Testliste", "icon_name": "mdi-cart"}, headers=owner_headers)
        elapsed = time.perf_counter() - t0
        assert create_resp.status_code == 200
        assert elapsed < 1.5, f"POST /api/lists blocked by stalled WS ({elapsed:.2f}s)"

        # Bounded broadcast itself completes cleanly around WS_SEND_TIMEOUT_SECONDS and prunes dead socket
        asyncio.run(main.manager.broadcast_user(str(owner.id), {"event": "PING_TEST"}))
        assert {"event": "LIST_UPDATED"} in healthy_ws.messages
        assert {"event": "PING_TEST"} in healthy_ws.messages
        remaining = main.manager.user_active_connections.get(str(owner.id), [])
        assert hanging_ws not in remaining, "Stalled socket must be pruned automatically"
        assert hanging_ws.closed is True

        # Dead 410 PushSubscription must be pruned automatically when send_push_notification fails
        sub = models.PushSubscription(
            user_id=owner.id,
            endpoint="https://push.example.test/expired-410",
            p256dh="k1",
            auth="a1",
        )
        db.add(sub)
        db.commit()

        exc = WebPushException("Gone", response=SimpleNamespace(status_code=410))
        with patch("main.webpush", side_effect=exc) as mock_wp:
            main.VAPID_PRIVATE_KEY = "dummy-key"
            main.send_push_notification(
                {"endpoint": "https://push.example.test/expired-410", "keys": {"p256dh": "k1", "auth": "a1"}},
                {"title": "Test", "body": "Body"},
            )
            assert mock_wp.call_args.kwargs.get("timeout") == main.PUSH_REQUEST_TIMEOUT_SECONDS

        db.expire_all()
        assert db.query(models.PushSubscription).filter(
            models.PushSubscription.endpoint == "https://push.example.test/expired-410"
        ).count() == 0
    finally:
        main.manager.user_active_connections.clear()
        _cleanup(db, emails)
        db.close()


def test_invite_preview_explicit_join_idempotency_and_assetlinks():
    db = SessionLocal()
    emails = ["inv_owner@test.com", "inv_guest@test.com"]
    try:
        _cleanup(db, emails)
        owner = models.User(
            email="inv_owner@test.com",
            display_name="Marko",
            password_hash=auth.get_password_hash("pw123456"),
            status="active",
        )
        guest = models.User(
            email="inv_guest@test.com",
            display_name="Lena",
            password_hash=auth.get_password_hash("pw123456"),
            status="active",
        )
        db.add_all([owner, guest])
        db.commit()
        db.refresh(owner)
        db.refresh(guest)

        owner_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': owner.id})}"}
        guest_headers = {"Authorization": f"Bearer {auth.create_access_token({'sub': guest.id})}"}

        lst_resp = client.post("/api/lists", json={"name": "Samstagsmarkt", "icon_name": "mdi-cart"}, headers=owner_headers)
        assert lst_resp.status_code == 200
        lst = lst_resp.json()
        list_id = lst["id"]
        share_code = lst["share_code"]

        # Add a secret item that MUST NOT leak in invite preview
        db.add(models.Item(list_id=list_id, name="Geheimer Artikel", status="active"))
        db.commit()

        # Unauthenticated preview rejected
        unauth = client.get(f"/api/lists/invite/{share_code}")
        assert unauth.status_code == 401

        # Preview before joining returns can_request with NO join request created and NO items/list_id leaked
        prev1 = client.get(f"/api/lists/invite/{share_code.lower()}", headers=guest_headers)
        assert prev1.status_code == 200
        p1 = prev1.json()
        assert p1 == {
            "status": "can_request",
            "list_name": "Samstagsmarkt",
            "owner_name": "Marko",
            "list_id": None,
        }
        assert "items" not in p1 and "members" not in p1
        assert db.query(models.ListJoinRequest).filter(models.ListJoinRequest.list_id == list_id).count() == 0

        # Invalid token preview
        inv_prev = client.get("/api/lists/invite/NOPE99", headers=guest_headers)
        assert inv_prev.status_code == 200
        assert inv_prev.json()["status"] == "invalid"
        assert inv_prev.json()["list_id"] is None

        # Explicit join submission is idempotent on double-tap
        j1 = client.post("/api/lists/join", json={"share_code": share_code}, headers=guest_headers)
        j2 = client.post("/api/lists/join", json={"share_code": share_code}, headers=guest_headers)
        assert j1.status_code == 200 and j1.json()["status"] == "pending_approval"
        assert j2.status_code == 200 and j2.json()["status"] == "pending_approval"
        reqs = db.query(models.ListJoinRequest).filter(
            models.ListJoinRequest.list_id == list_id,
            models.ListJoinRequest.user_id == guest.id,
        ).all()
        assert len(reqs) == 1
        req_id = reqs[0].id

        # Preview now reports pending_approval (still without exposing list_id)
        prev2 = client.get(f"/api/lists/invite/{share_code}", headers=guest_headers)
        assert prev2.status_code == 200
        assert prev2.json()["status"] == "pending_approval"
        assert prev2.json()["list_id"] is None

        # Owner approval is fast and idempotent on repeated taps
        a1 = client.post(f"/api/lists/{list_id}/join-requests/{req_id}/approve", headers=owner_headers)
        a2 = client.post(f"/api/lists/{list_id}/join-requests/{req_id}/approve", headers=owner_headers)
        assert a1.status_code == 200
        assert a2.status_code == 200 and a2.json().get("already_processed") is True

        # Preview after approval reports already_member with list_id
        prev3 = client.get(f"/api/lists/invite/{share_code}", headers=guest_headers)
        assert prev3.status_code == 200
        assert prev3.json()["status"] == "already_member"
        assert prev3.json()["list_id"] == list_id

        # Digital Asset Links endpoint reads env dynamically without hardcoding fingerprints
        with patch.dict(os.environ, {
            "ANDROID_APP_LINK_PACKAGE": "com.kaufpilot.app",
            "ANDROID_APP_LINK_SHA256_FINGERPRINTS": "AA:BB:CC:11, DD:EE:FF:22 ",
        }):
            al_resp = client.get("/.well-known/assetlinks.json")
            assert al_resp.status_code == 200
            assert "application/json" in al_resp.headers["content-type"]
            body = al_resp.json()
            assert body == [
                {
                    "relation": ["delegate_permission/common.handle_all_urls"],
                    "target": {
                        "namespace": "android_app",
                        "package_name": "com.kaufpilot.app",
                        "sha256_cert_fingerprints": ["AA:BB:CC:11", "DD:EE:FF:22"],
                    },
                }
            ]
    finally:
        _cleanup(db, emails)
        db.close()
