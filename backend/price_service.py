"""
Outlier-protected crowd pricing aggregation and open community barcode lookup.
"""
import json
import os
import statistics
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional
import urllib.request
from sqlalchemy.orm import Session

import models

MIN_CROWD_QUORUM = 1
WINDOW_DAYS = 120
MIN_PLAUSIBLE_EUR = 0.05
MAX_PLAUSIBLE_EUR = 500.0
EXTERNAL_CACHE_TTL_SEC = 6 * 3600

_TAXONOMY_ITEMS: Optional[list] = None
_TAXONOMY_PRICE_INDEX: Optional[Dict[str, float]] = None
_EXTERNAL_BARCODE_CACHE: Dict[str, tuple[float, Optional[float]]] = {}


def get_taxonomy_catalog() -> list:
    global _TAXONOMY_ITEMS
    if _TAXONOMY_ITEMS is not None:
        return _TAXONOMY_ITEMS
    tax_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "taxonomy.json")
    try:
        with open(tax_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        _TAXONOMY_ITEMS = data if isinstance(data, list) else []
    except Exception:
        _TAXONOMY_ITEMS = []
    return _TAXONOMY_ITEMS


def _load_taxonomy_price_index() -> Dict[str, float]:
    global _TAXONOMY_PRICE_INDEX
    if _TAXONOMY_PRICE_INDEX is not None:
        return _TAXONOMY_PRICE_INDEX

    idx: Dict[str, float] = {}
    for it in get_taxonomy_catalog():
        ref = it.get("reference_price_eur")
        if isinstance(ref, (int, float)) and ref > 0:
            if it.get("id"):
                idx[str(it["id"]).lower()] = float(ref)
            if it.get("name"):
                idx[str(it["name"]).strip().lower()] = float(ref)
            for alias in it.get("aliases") or []:
                a_key = str(alias).strip().lower()
                if a_key and a_key not in idx:
                    idx[a_key] = float(ref)
    _TAXONOMY_PRICE_INDEX = idx
    return idx


def get_taxonomy_reference_price(price_key: str) -> Optional[float]:
    if not price_key:
        return None
    idx = _load_taxonomy_price_index()
    return idx.get(str(price_key).strip().lower())


def is_plausible_crowd_price(unit_price: float, ref_price: Optional[float] = None, pack_count: int = 1) -> bool:
    p_count = max(1, int(pack_count or 1))
    max_cap = 9999.0 if p_count > 1 else MAX_PLAUSIBLE_EUR
    if unit_price is None or unit_price < MIN_PLAUSIBLE_EUR or unit_price > max_cap:
        return False
    if ref_price is not None and ref_price > 0:
        expected_ref = ref_price * p_count
        if unit_price < (0.25 * expected_ref) or unit_price > (4.0 * expected_ref):
            return False
    return True


def _normalize_dt_naive(dt: datetime) -> datetime:
    if dt is None:
        return datetime.min
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def is_aggregate_fresh(agg: models.CrowdPriceAggregate, now: Optional[datetime] = None) -> bool:
    if not agg:
        return False
    now = now or datetime.now(timezone.utc)
    cutoff_naive = _normalize_dt_naive(now) - timedelta(days=WINDOW_DAYS)
    return _normalize_dt_naive(agg.computed_at) >= cutoff_naive


def purge_expired_crowd_aggregates(db: Session, now: Optional[datetime] = None) -> int:
    """Removes cached global/external aggregates older than WINDOW_DAYS (120 days)."""
    now = now or datetime.now(timezone.utc)
    cutoff_naive = _normalize_dt_naive(now) - timedelta(days=WINDOW_DAYS)
    removed = 0
    for agg in db.query(models.CrowdPriceAggregate).all():
        if _normalize_dt_naive(agg.computed_at) < cutoff_naive:
            db.delete(agg)
            removed += 1
    if removed:
        db.flush()
    return removed


def recompute_crowd_aggregate(
    db: Session,
    price_key_type: str,
    price_key: str,
    pack_count: int = 1,
    now: Optional[datetime] = None,
) -> Optional[models.CrowdPriceAggregate]:
    """
    Recomputes the anonymized global median price for (price_key_type, price_key, pack_count)
    using prices updated within the last 120 days, within plausibility bounds,
    active once >= MIN_CROWD_QUORUM (1) distinct users have contributed.
    For pack_count == 1, legacy is_bulk_variant == True flags remain excluded.
    """
    now = now or datetime.now(timezone.utc)
    cutoff_naive = _normalize_dt_naive(now) - timedelta(days=WINDOW_DAYS)
    p_count = max(1, min(48, int(pack_count or 1)))

    ref_price = get_taxonomy_reference_price(price_key) if price_key_type == "article" else None

    query = db.query(models.UserItemPrice).filter(
        models.UserItemPrice.price_key_type == price_key_type,
        models.UserItemPrice.price_key == price_key,
        models.UserItemPrice.pack_count == p_count,
    )
    if p_count == 1:
        query = query.filter(models.UserItemPrice.is_bulk_variant == False)
    rows = query.all()

    per_user_latest: Dict[str, tuple[datetime, float]] = {}
    for row in rows:
        row_dt = _normalize_dt_naive(row.updated_at or row.created_at)
        if row_dt < cutoff_naive:
            continue
        val = float(row.unit_price_eur or 0.0)
        if not is_plausible_crowd_price(val, ref_price, pack_count=p_count):
            continue
        prev = per_user_latest.get(row.user_id)
        if prev is None or row_dt >= prev[0]:
            per_user_latest[row.user_id] = (row_dt, val)

    distinct_users = len(per_user_latest)
    existing = db.query(models.CrowdPriceAggregate).filter(
        models.CrowdPriceAggregate.price_key_type == price_key_type,
        models.CrowdPriceAggregate.price_key == price_key,
        models.CrowdPriceAggregate.pack_count == p_count,
    ).first()

    if distinct_users < MIN_CROWD_QUORUM:
        # Remove inactive crowd aggregate (keep fresh external_open_prices if that was set)
        if existing and existing.source == "crowd":
            db.delete(existing)
            db.flush()
            return None
        return existing

    latest_sample_dt = max(dt for dt, _ in per_user_latest.values()).replace(tzinfo=timezone.utc)
    median_val = round(float(statistics.median(val for _, val in per_user_latest.values())), 2)
    if existing:
        existing.median_price_eur = median_val
        existing.contributor_count = distinct_users
        existing.source = "crowd"
        existing.computed_at = latest_sample_dt
        db.flush()
        return existing

    agg = models.CrowdPriceAggregate(
        id=models.generate_uuid(),
        price_key_type=price_key_type,
        price_key=price_key,
        pack_count=p_count,
        median_price_eur=median_val,
        contributor_count=distinct_users,
        source="crowd",
        computed_at=latest_sample_dt,
    )
    db.add(agg)
    db.flush()
    return agg


def recalculate_all_crowd_aggregates(db: Session, now: Optional[datetime] = None) -> dict:
    """Recomputes all global medians per (key_type, key, pack_count) and purges expired aggregates."""
    now = now or datetime.now(timezone.utc)
    expired_purged = purge_expired_crowd_aggregates(db, now=now)

    key_triples = set(
        db.query(
            models.UserItemPrice.price_key_type,
            models.UserItemPrice.price_key,
            models.UserItemPrice.pack_count,
        ).distinct().all()
    )
    crowd_triples = set(
        db.query(
            models.CrowdPriceAggregate.price_key_type,
            models.CrowdPriceAggregate.price_key,
            models.CrowdPriceAggregate.pack_count,
        )
        .filter(models.CrowdPriceAggregate.source == "crowd")
        .distinct()
        .all()
    )
    all_triples = key_triples | crowd_triples

    active_count = 0
    for pk_type, pk_val, p_count in all_triples:
        agg = recompute_crowd_aggregate(db, pk_type, pk_val, pack_count=p_count or 1, now=now)
        if agg and agg.source == "crowd":
            active_count += 1
    return {"recalculated": active_count, "expired_purged": expired_purged}


def lookup_external_open_price(
    barcode: str,
    timeout_sec: float = 2.5,
    ref_price: Optional[float] = None,
) -> Optional[float]:
    """
    Best-effort lookup against Open Food Facts Open Prices API for Germany/EUR.
    Fails silently on timeouts, rate limits, or network errors.
    Rejects outliers outside [0.25 * ref, 4.0 * ref] or (0.05, 500.0) EUR.
    """
    clean = "".join(ch for ch in (barcode or "") if ch.isdigit())
    if len(clean) < 8:
        return None

    now_ts = time.time()
    cache_key = f"{clean}:{ref_price or ''}"
    cached = _EXTERNAL_BARCODE_CACHE.get(cache_key)
    if cached and (now_ts - cached[0]) < EXTERNAL_CACHE_TTL_SEC:
        return cached[1]

    url = (
        f"https://prices.openfoodfacts.org/api/v1/prices"
        f"?product_code={clean}&currency=EUR&size=12"
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "KaufSync/1.2 (PriceLookup; contact@kaufsync.de)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            if resp.status != 200:
                _EXTERNAL_BARCODE_CACHE[cache_key] = (now_ts, None)
                return None
            payload = json.loads(resp.read().decode("utf-8"))
        items = payload.get("items") or []
        prices = []
        for entry in items:
            if (entry.get("currency") or "").upper() != "EUR":
                continue
            p = entry.get("price")
            if isinstance(p, (int, float)) and is_plausible_crowd_price(float(p), ref_price):
                prices.append(float(p))
        result = round(float(statistics.median(prices)), 2) if prices else None
        _EXTERNAL_BARCODE_CACHE[cache_key] = (now_ts, result)
        return result
    except Exception:
        _EXTERNAL_BARCODE_CACHE[cache_key] = (now_ts, None)
        return None
