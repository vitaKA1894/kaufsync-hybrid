import json
import time
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from main import app
import models
import auth
from database import SessionLocal

client = TestClient(app)


def test_admin_dashboard_users_trends_and_prices():
    db = SessionLocal()
    ts = int(time.time() * 1000)
    admin_email = f"adm_{ts}@test.local"
    member_email = f"mem_{ts}@test.local"
    created_email = f"created_{ts}@test.local"
    try:
        admin = models.User(
            email=admin_email,
            display_name="AdminOne",
            password_hash=auth.get_password_hash("secret123"),
            is_admin=True,
            status="active",
        )
        member = models.User(
            email=member_email,
            display_name="MemberTwo",
            password_hash=auth.get_password_hash("secret123"),
            is_admin=False,
            status="active",
        )
        db.add_all([admin, member])
        db.commit()
        db.refresh(admin)
        db.refresh(member)

        h_admin = {"Authorization": f"Bearer {auth.create_access_token({'sub': admin.id})}"}
        h_member = {"Authorization": f"Bearer {auth.create_access_token({'sub': member.id})}"}

        # 1. Create active user directly via POST /api/admin/users
        create_resp = client.post(
            "/api/admin/users",
            json={
                "display_name": "NeuAktiv",
                "email": created_email,
                "password": "password99",
                "is_admin": False,
            },
            headers=h_admin,
        )
        assert create_resp.status_code == 200, create_resp.text
        created_user_id = create_resp.json()["user"]["id"]
        assert create_resp.json()["user"]["status"] == "active"

        # Duplicate email blocked with 400
        dup_resp = client.post(
            "/api/admin/users",
            json={
                "display_name": "Dup",
                "email": created_email,
                "password": "password99",
                "is_admin": False,
            },
            headers=h_admin,
        )
        assert dup_resp.status_code == 400

        # Non-admin blocked
        assert client.get("/api/admin/stats", headers=h_member).status_code == 403

        # 2. Setup shared list + private list owned by created_user, plus items/mappings/prices
        shared_list = models.List(name="Shared AdminTest", created_by=created_user_id)
        shared_list.members.append(member)
        private_list = models.List(name="Private AdminTest", created_by=created_user_id)
        db.add_all([shared_list, private_list])
        db.flush()
        shared_id = shared_list.id
        private_id = private_list.id

        item_shared = models.Item(
            list_id=shared_list.id,
            name="Milch",
            category="Kühlregal & Molkerei",
            status="unavailable",
            tags=json.dumps({"variants": ["1,5 %"]}),
        )
        item_priv = models.Item(
            list_id=private_list.id,
            name=f"SpezialFrucht_{ts}",
            category="Obst & Gemüse",
            status="active",
        )
        db.add_all([item_shared, item_priv])
        db.commit()

        # Enriched stats include list_count & has_push
        stats = client.get("/api/admin/stats", headers=h_admin).json()
        u_row = next(u for u in stats["user_list"] if u["id"] == created_user_id)
        assert u_row["list_count"] == 2
        assert u_row["has_push"] is False

        # Self-deletion blocked
        assert client.delete(f"/api/admin/users/{admin.id}", headers=h_admin).status_code == 400

        # Delete created_user -> shared list transfers to member, private list is deleted
        del_resp = client.delete(f"/api/admin/users/{created_user_id}", headers=h_admin)
        assert del_resp.status_code == 200, del_resp.text

        db.expire_all()
        assert db.query(models.User).filter(models.User.id == created_user_id).first() is None
        transferred = db.query(models.List).filter(models.List.id == shared_id).first()
        assert transferred is not None and transferred.created_by == member.id
        assert db.query(models.List).filter(models.List.id == private_id).first() is None

        # 3. Anonymized Trends
        trends = client.get("/api/admin/trends", headers=h_admin)
        assert trends.status_code == 200
        trends_json = trends.json()
        serialized = json.dumps(trends_json)
        assert admin_email not in serialized and member_email not in serialized
        assert "Shared AdminTest" not in serialized
        assert isinstance(trends_json["missing_items"], list)
        assert isinstance(trends_json["top_unavailable"], list)

        # 4. Prices & recalculation
        client.put(
            "/api/users/me/prices",
            json={"price_key_type": "article", "price_key": f"adm_price_{ts}", "unit_price_eur": 3.49},
            headers=h_member,
        )
        recalc = client.post("/api/admin/prices/recalculate", headers=h_admin)
        assert recalc.status_code == 200
        rdata = recalc.json()
        assert rdata["global_median_count"] >= 1
        assert any(m["price_key"] == f"adm_price_{ts}" and m["median_price_eur"] == 3.49 for m in rdata["active_medians"])
    finally:
        # Clean up test records
        for u_email in (admin_email, member_email, created_email):
            u = db.query(models.User).filter(models.User.email == u_email).first()
            if u:
                lists = db.query(models.List).filter(models.List.created_by == u.id).all()
                for l in lists:
                    db.query(models.Item).filter(models.Item.list_id == l.id).delete(synchronize_session=False)
                    db.execute(models.list_members.delete().where(models.list_members.c.list_id == l.id))
                    db.delete(l)
                db.query(models.UserItemPrice).filter(models.UserItemPrice.user_id == u.id).delete(synchronize_session=False)
                db.delete(u)
        db.query(models.CrowdPriceAggregate).filter(models.CrowdPriceAggregate.price_key == f"adm_price_{ts}").delete(synchronize_session=False)
        db.commit()
        db.close()
