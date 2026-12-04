from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from main import app
import models
import auth
import price_service
from database import SessionLocal

client = TestClient(app)


def _create_user(db, prefix: str):
    user = models.User(
        email=f"{prefix}_{datetime.now().timestamp()}@example.com",
        password_hash=auth.get_password_hash("password123"),
        display_name=prefix,
        status="active",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = auth.create_access_token(data={"sub": user.id})
    return user, {"Authorization": f"Bearer {token}"}


def test_user_prices_crowd_quorum_outliers_bulk_window_and_gdpr_delete():
    db = SessionLocal()
    try:
        u1, h1 = _create_user(db, "price_u1")
        u2, h2 = _create_user(db, "price_u2")
        u3, h3 = _create_user(db, "price_u3")
        u4, h4 = _create_user(db, "price_u4")
        u5, h5 = _create_user(db, "price_u5")

        # Default show_price_estimate is True
        me = client.get("/api/users/me", headers=h1)
        assert me.status_code == 200
        assert me.json()["show_price_estimate"] is True

        # Unique test article key to avoid cross-test interference
        test_key = f"test_quorum_item_{int(datetime.now().timestamp() * 1000)}"

        # 1. Global Median activates starting from 1 contributor (u1 sets 1.29 -> u5 sees 1.29 Global Median)
        client.put("/api/users/me/prices", json={"price_key_type": "article", "price_key": test_key, "unit_price_eur": 1.29}, headers=h1)
        snap_single = client.get("/api/prices/snapshot", headers=h5).json()
        single_row = next((c for c in snap_single["crowd_prices"] if c["price_key"] == test_key), None)
        assert single_row is not None and single_row["contributor_count"] == 1 and single_row["median_price_eur"] == 1.29

        # Personal isolation check (u1 sees own price, u5 has no personal override)
        snap_u1 = client.get("/api/prices/snapshot", headers=h1).json()
        assert any(p["price_key"] == test_key and p["unit_price_eur"] == 1.29 for p in snap_u1["user_prices"])
        assert all(p["price_key"] != test_key for p in snap_single["user_prices"])

        # 2. 2nd distinct user sets 1.49 -> midpoint median (1.29 + 1.49)/2 = 1.39
        client.put("/api/users/me/prices", json={"price_key_type": "article", "price_key": test_key, "unit_price_eur": 1.49}, headers=h2)
        snap_two = client.get("/api/prices/snapshot", headers=h5).json()
        two_row = next(c for c in snap_two["crowd_prices"] if c["price_key"] == test_key)
        assert two_row["contributor_count"] == 2 and two_row["median_price_eur"] == 1.39

        # 3. 3rd distinct user adds 1.39, 4th submits high number, 5th submits bulk-variant (18.99 -> excluded!)
        client.put("/api/users/me/prices", json={"price_key_type": "article", "price_key": test_key, "unit_price_eur": 1.39}, headers=h3)
        client.put("/api/users/me/prices", json={"price_key_type": "article", "price_key": test_key, "unit_price_eur": 115.00}, headers=h4)
        client.put("/api/users/me/prices", json={"price_key_type": "article", "price_key": test_key, "unit_price_eur": 18.99, "is_bulk_variant": True}, headers=h5)

        snap_after = client.get("/api/prices/snapshot", headers=h5).json()
        crowd_row = next(c for c in snap_after["crowd_prices"] if c["price_key"] == test_key)
        assert crowd_row["contributor_count"] == 4  # u1..u4 (u5 was bulk)
        assert crowd_row["median_price_eur"] == 1.44  # median([1.29, 1.39, 1.49, 115.0]) = (1.39 + 1.49)/2 = 1.44!
        assert crowd_row["source"] == "crowd"

        # Verify taxonomy reference plausibility bound rejects extreme outlier for known staple "milch" (ref 1.15 -> max 4.60)
        assert price_service.is_plausible_crowd_price(1.25, 1.15) is True
        assert price_service.is_plausible_crowd_price(115.0, 1.15) is False
        assert price_service.is_plausible_crowd_price(0.10, 1.15) is False

        # 4. 120-day sliding window: aging out all u1..u4 entries below 120 days removes crowd aggregate
        old_dt = datetime.now(timezone.utc) - timedelta(days=125)
        db.query(models.UserItemPrice).filter(
            models.UserItemPrice.price_key == test_key,
            models.UserItemPrice.user_id.in_([u1.id, u2.id, u3.id, u4.id])
        ).update({models.UserItemPrice.updated_at: old_dt}, synchronize_session=False)
        db.commit()
        price_service.recompute_crowd_aggregate(db, "article", test_key)
        db.commit()

        snap_aged = client.get("/api/prices/snapshot", headers=h5).json()
        assert all(c["price_key"] != test_key for c in snap_aged["crowd_prices"]), "Expired entries >120d must remove global aggregate"

        # 4. Deleting personal override + GDPR account deletion cleanup
        u1_id = u1.id
        del_user = client.request("DELETE", "/api/users/me", json={"current_password": "password123"}, headers=h1)
        assert del_user.status_code == 200
        assert db.query(models.UserItemPrice).filter(models.UserItemPrice.user_id == u1_id).count() == 0

        # 5. Settings opt-out toggle works (show_price_estimate & include_deposit_in_estimate)
        assert me.json()["include_deposit_in_estimate"] is True
        upd = client.put("/api/users/me", json={
            "display_name": "U2",
            "show_price_estimate": False,
            "include_deposit_in_estimate": False
        }, headers=h2)
        assert upd.status_code == 200
        assert upd.json()["show_price_estimate"] is False
        assert upd.json()["include_deposit_in_estimate"] is False

        # 6. Multipack slot isolation & community median bucketing (pack_count=1 vs pack_count=20)
        bier_key = "97212e47-7cd1-4752-9a08-755021641434"  # Bier ref=1.19
        assert price_service.is_plausible_crowd_price(17.99, 1.19, pack_count=20) is True
        assert price_service.is_plausible_crowd_price(17.99, 1.19, pack_count=1) is False

        client.put("/api/users/me/prices", json={
            "price_key_type": "article",
            "price_key": bier_key,
            "pack_count": 20,
            "unit_price_eur": 17.99
        }, headers=h2)
        client.put("/api/users/me/prices", json={
            "price_key_type": "article",
            "price_key": bier_key,
            "pack_count": 1,
            "unit_price_eur": 1.15
        }, headers=h2)
        snap_multi = client.get("/api/prices/snapshot", headers=h2).json()
        bier_20 = [p for p in snap_multi["user_prices"] if p["price_key"] == bier_key and p["pack_count"] == 20]
        bier_1 = [p for p in snap_multi["user_prices"] if p["price_key"] == bier_key and p["pack_count"] == 1]
        assert len(bier_20) == 1 and bier_20[0]["unit_price_eur"] == 17.99
        assert len(bier_1) == 1 and bier_1[0]["unit_price_eur"] == 1.15

        crowd_20 = [c for c in snap_multi["crowd_prices"] if c["price_key"] == bier_key and c["pack_count"] == 20]
        crowd_1 = [c for c in snap_multi["crowd_prices"] if c["price_key"] == bier_key and c["pack_count"] == 1]
        assert len(crowd_20) == 1 and crowd_20[0]["median_price_eur"] == 17.99
        assert len(crowd_1) == 1 and crowd_1[0]["median_price_eur"] == 1.15

        # Deleting pack_count=20 leaves pack_count=1 intact
        client.delete(f"/api/users/me/prices?price_key_type=article&price_key={bier_key}&pack_count=20", headers=h2)
        snap_after_del = client.get("/api/prices/snapshot", headers=h2).json()
        assert not any(p["price_key"] == bier_key and p["pack_count"] == 20 for p in snap_after_del["user_prices"])
        assert any(p["price_key"] == bier_key and p["pack_count"] == 1 for p in snap_after_del["user_prices"])
    finally:
        db.close()
