import json
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

import models
from categories import (
    GENERIC_DEFAULT_CATEGORY_ORDER,
    VALID_CATEGORIES,
    get_store_preset_order,
    normalize_category,
    normalize_category_order,
)

SESSION_GAP = timedelta(minutes=45)
UNDO_RETRACTION_WINDOW = timedelta(hours=2)
MIN_SESSION_DISTINCT_CATEGORIES = 4
MIN_VALID_SESSIONS = 2
MAX_RECENT_SESSIONS = 8
COOLDOWN_DURATION = timedelta(days=14)
COOLDOWN_NEW_SESSIONS = 3


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize naive or timezone-aware datetimes to timezone-aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_client_timestamp(raw_ts: Optional[str], fallback: Optional[datetime] = None) -> datetime:
    """Parse an ISO-8601 client timestamp string cleanly, falling back to current UTC time."""
    now_utc = ensure_utc(fallback) or datetime.now(timezone.utc)
    if not raw_ts or not isinstance(raw_ts, str):
        return now_utc
    cleaned = raw_ts.strip()
    if not cleaned:
        return now_utc
    try:
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        parsed = datetime.fromisoformat(cleaned)
        parsed_utc = ensure_utc(parsed) or now_utc
        if parsed_utc > now_utc + timedelta(minutes=5):
            return now_utc
        return parsed_utc
    except Exception:
        return now_utc


def group_observations_into_sessions(
    observations: List[models.RouteCheckoffObservation],
) -> Tuple[List[List[models.RouteCheckoffObservation]], bool]:
    """
    Split sorted observations into consecutive shopping sessions separated by > 45 min gaps.
    Returns (valid_single_shopper_sessions, latest_session_was_multi_person).
    Sessions with > 1 distinct actor_user_id or < 4 distinct categories are discarded.
    """
    if not observations:
        return [], False

    ordered = sorted(
        observations,
        key=lambda o: (ensure_utc(o.checked_at) or datetime.min.replace(tzinfo=timezone.utc), str(o.id or "")),
    )

    sessions: List[List[models.RouteCheckoffObservation]] = []
    current_session: List[models.RouteCheckoffObservation] = []
    prev_ts: Optional[datetime] = None

    for obs in ordered:
        obs_ts = ensure_utc(obs.checked_at) or datetime.now(timezone.utc)
        if prev_ts is not None and (obs_ts - prev_ts) > SESSION_GAP:
            if current_session:
                sessions.append(current_session)
            current_session = [obs]
        else:
            current_session.append(obs)
        prev_ts = obs_ts

    if current_session:
        sessions.append(current_session)

    valid_sessions: List[List[models.RouteCheckoffObservation]] = []
    latest_multi = False
    for idx, session in enumerate(sessions):
        distinct_actors = {str(o.actor_user_id) for o in session if o.actor_user_id}
        if len(distinct_actors) > 1:
            if idx == len(sessions) - 1:
                latest_multi = True
            continue
        distinct_cats = {
            normalize_category(o.category)
            for o in session
            if o.category
        }
        if len(distinct_cats) < MIN_SESSION_DISTINCT_CATEGORIES:
            continue
        valid_sessions.append(session)

    return valid_sessions, latest_multi


def _extract_session_category_sequence(session: List[models.RouteCheckoffObservation]) -> List[str]:
    """
    Derive a single session's category visiting sequence using median check-off position
    per category so occasional accidental backtracks do not dominate.
    """
    positions_by_cat: Dict[str, List[int]] = {}
    for pos, obs in enumerate(session):
        cat = normalize_category(obs.category)
        if cat not in VALID_CATEGORIES:
            continue
        positions_by_cat.setdefault(cat, []).append(pos)

    def _median_pos(indices: List[int]) -> float:
        s = sorted(indices)
        mid = len(s) // 2
        if len(s) % 2 == 1:
            return float(s[mid])
        return (s[mid - 1] + s[mid]) / 2.0

    ranked = sorted(
        positions_by_cat.items(),
        key=lambda kv: (_median_pos(kv[1]), kv[1][0]),
    )
    return [cat for cat, _ in ranked]


def compute_proposed_category_order(
    current_order: List[str],
    valid_sessions: List[List[models.RouteCheckoffObservation]],
) -> List[str]:
    """
    Aggregate recency-weighted rank and pairwise category order across recent valid sessions,
    preserving relative positions of categories absent from recent sessions.
    """
    base_order = normalize_category_order(current_order, GENERIC_DEFAULT_CATEGORY_ORDER)
    recent_sessions = valid_sessions[-MAX_RECENT_SESSIONS:]
    sequences = [_extract_session_category_sequence(s) for s in recent_sessions]
    sequences = [seq for seq in sequences if len(seq) >= MIN_SESSION_DISTINCT_CATEGORIES]
    if not sequences:
        return list(base_order)

    # Recency weights: newest session carries highest weight.
    weights = [1.0 + 0.35 * idx for idx in range(len(sequences))]

    total_weight_by_cat: Dict[str, float] = {}
    weighted_rel_sum: Dict[str, float] = {}
    pairwise_delta: Dict[Tuple[str, str], float] = {}

    for seq, weight in zip(sequences, weights):
        denom = max(1, len(seq) - 1)
        for pos, cat in enumerate(seq):
            total_weight_by_cat[cat] = total_weight_by_cat.get(cat, 0.0) + weight
            weighted_rel_sum[cat] = weighted_rel_sum.get(cat, 0.0) + weight * (pos / denom)
        for i in range(len(seq)):
            for j in range(i + 1, len(seq)):
                a, b = seq[i], seq[j]
                pairwise_delta[(a, b)] = pairwise_delta.get((a, b), 0.0) + weight
                pairwise_delta[(b, a)] = pairwise_delta.get((b, a), 0.0) - weight

    current_index = {cat: idx for idx, cat in enumerate(base_order)}
    observed_cats = sorted(
        total_weight_by_cat.keys(),
        key=lambda cat: (
            weighted_rel_sum[cat] / max(total_weight_by_cat[cat], 1e-6),
            current_index.get(cat, 999),
        ),
    )

    # Refine adjacent inversions using strong pairwise agreement across weighted sessions.
    for _ in range(len(observed_cats)):
        swapped = False
        for i in range(len(observed_cats) - 1):
            a, b = observed_cats[i], observed_cats[i + 1]
            # If weighted pairwise delta strongly favors b before a, swap them.
            if pairwise_delta.get((b, a), 0.0) > 0.5:
                observed_cats[i], observed_cats[i + 1] = b, a
                swapped = True
        if not swapped:
            break

    # Insert unobserved blocks anchored immediately after their preceding observed neighbor
    # (or before their following observed neighbor when leading) to preserve relative structure.
    observed_set = set(observed_cats)
    spine: List[str] = list(observed_cats)

    blocks: List[Tuple[Optional[str], Optional[str], List[str]]] = []
    current_block: List[str] = []
    last_observed: Optional[str] = None
    for cat in base_order:
        if cat in observed_set:
            if current_block:
                blocks.append((last_observed, cat, current_block))
                current_block = []
            last_observed = cat
        else:
            current_block.append(cat)
    if current_block:
        blocks.append((last_observed, None, current_block))

    # Track exact insertion offsets so multiple blocks keep their natural order.
    after_inserts: Dict[str, List[str]] = {c: [] for c in observed_cats}
    leading_inserts: List[str] = []

    for prev_obs, next_obs, block_cats in blocks:
        if prev_obs is not None:
            after_inserts[prev_obs].extend(block_cats)
        elif next_obs is not None:
            # Place leading unobserved categories right before next_obs if next_obs is not first?
            # Actually find index in final spine by attaching before next_obs.
            leading_inserts.extend(block_cats)

    # Rebuild full 15-category order cleanly:
    first_next_obs = blocks[0][1] if blocks and blocks[0][0] is None else None
    merged: List[str] = []
    for obs_cat in spine:
        if leading_inserts and obs_cat == first_next_obs:
            merged.extend(leading_inserts)
            leading_inserts = []
        merged.append(obs_cat)
        if after_inserts.get(obs_cat):
            merged.extend(after_inserts[obs_cat])
    if leading_inserts:
        merged = leading_inserts + merged

    return normalize_category_order(merged, base_order)


def order_shift_metrics(order_a: List[str], order_b: List[str]) -> Tuple[int, int]:
    """Return (moved_category_count, total_manhattan_position_delta) between two 15-category orders."""
    a_norm = normalize_category_order(order_a)
    b_norm = normalize_category_order(order_b)
    pos_b = {cat: idx for idx, cat in enumerate(b_norm)}
    moved = 0
    total_delta = 0
    for idx, cat in enumerate(a_norm):
        diff = abs(idx - pos_b.get(cat, idx))
        if diff > 0:
            moved += 1
            total_delta += diff
    return moved, total_delta


def is_meaningful_order_change(current_order: List[str], proposed_order: List[str]) -> bool:
    """Require at least 2 shifted categories and meaningful rank displacement (>= 4 positions)."""
    moved, total_delta = order_shift_metrics(current_order, proposed_order)
    return moved >= 2 and total_delta >= 4


def clear_pending_suggestions_for_owner(
    db: Session,
    owner_user_id: str,
    list_id: Optional[str] = None,
) -> List[str]:
    """
    Delete unresolved pending route optimization suggestions (and their in-app notifications)
    for `owner_user_id` (optionally scoped to `list_id`). Returns resolved list IDs.
    """
    q = db.query(models.RouteOptimizationSuggestion).filter(
        models.RouteOptimizationSuggestion.owner_user_id == owner_user_id,
        models.RouteOptimizationSuggestion.status == "pending",
    )
    if list_id:
        q = q.filter(models.RouteOptimizationSuggestion.list_id == list_id)
    pending_rows = q.all()
    if not pending_rows:
        # Also sweep any orphan route_optimization notifications for safety
        nq = db.query(models.Notification).filter(
            models.Notification.user_id == owner_user_id,
            models.Notification.event_type == "route_optimization",
        )
        if list_id:
            nq = nq.filter(models.Notification.list_id == list_id)
        nq.delete(synchronize_session=False)
        return []

    resolved_ids = [row.id for row in pending_rows]
    affected_list_ids = list({str(row.list_id) for row in pending_rows})

    db.query(models.Notification).filter(
        models.Notification.user_id == owner_user_id,
        models.Notification.event_type == "route_optimization",
        models.Notification.suggestion_id.in_(resolved_ids),
    ).delete(synchronize_session=False)

    if list_id:
        db.query(models.Notification).filter(
            models.Notification.user_id == owner_user_id,
            models.Notification.event_type == "route_optimization",
            models.Notification.list_id == list_id,
        ).delete(synchronize_session=False)
    else:
        db.query(models.Notification).filter(
            models.Notification.user_id == owner_user_id,
            models.Notification.event_type == "route_optimization",
        ).delete(synchronize_session=False)

    for row in pending_rows:
        db.delete(row)

    return affected_list_ids


def resolve_pending_suggestion_on_manual_order_change(
    db: Session,
    db_list: models.List,
    new_order: List[str],
    force_invalidate: bool = False,
) -> bool:
    """
    Auto-resolve or invalidate a pending suggestion when the list order is manually
    updated to match the suggestion or reset via store template.
    Returns True if any pending suggestion was cleared/resolved.
    """
    pending = (
        db.query(models.RouteOptimizationSuggestion)
        .filter(
            models.RouteOptimizationSuggestion.list_id == db_list.id,
            models.RouteOptimizationSuggestion.status == "pending",
        )
        .all()
    )
    if not pending:
        return False

    norm_new = normalize_category_order(new_order, get_store_preset_order(db_list.store_preset, db_list.name))
    changed = False
    now_utc = datetime.now(timezone.utc)

    for sug in pending:
        matches_proposed = (sug.proposed_order == norm_new)
        still_meaningful = is_meaningful_order_change(norm_new, sug.proposed_order)
        if force_invalidate or matches_proposed or not still_meaningful:
            db.query(models.Notification).filter(
                models.Notification.suggestion_id == sug.id,
                models.Notification.event_type == "route_optimization",
            ).delete(synchronize_session=False)
            if matches_proposed:
                sug.status = "applied"
                sug.resolved_at = now_utc
            else:
                db.delete(sug)
            changed = True

    return changed


def record_route_observation(
    db: Session,
    db_list: models.List,
    actor_user_id: str,
    item_id: Optional[str],
    category: str,
    checked_at: Optional[datetime] = None,
    evaluate: bool = True,
) -> Tuple[Optional[models.RouteOptimizationSuggestion], Optional[models.Notification], bool]:
    """
    Record a check-off observation if the list owner has `route_learning_enabled == True`,
    evaluate completed single-person sessions, and optionally create an in-app optimization
    suggestion for the list owner (NEVER returning push targets).
    Returns (created_suggestion, created_notification, invalidated_pending).
    """
    if not db_list or not db_list.created_by or not actor_user_id:
        return None, None, False

    owner = db.query(models.User).filter(models.User.id == db_list.created_by).first()
    if not owner or not getattr(owner, "route_learning_enabled", False):
        return None, None, False

    norm_cat = normalize_category(category)
    if norm_cat not in VALID_CATEGORIES:
        norm_cat = normalize_category(None)

    obs_ts = ensure_utc(checked_at) or datetime.now(timezone.utc)

    # Deduplicate rapid repeat observation for the same item within 60 seconds
    if item_id:
        recent_same = (
            db.query(models.RouteCheckoffObservation)
            .filter(
                models.RouteCheckoffObservation.list_id == db_list.id,
                models.RouteCheckoffObservation.item_id == item_id,
                models.RouteCheckoffObservation.actor_user_id == str(actor_user_id),
            )
            .order_by(models.RouteCheckoffObservation.checked_at.desc())
            .first()
        )
        if recent_same and abs((obs_ts - ensure_utc(recent_same.checked_at)).total_seconds()) <= 60:
            recent_same.category = norm_cat
            recent_same.checked_at = obs_ts
        else:
            db.add(
                models.RouteCheckoffObservation(
                    list_id=db_list.id,
                    actor_user_id=str(actor_user_id),
                    item_id=str(item_id),
                    category=norm_cat,
                    checked_at=obs_ts,
                )
            )
    else:
        db.add(
            models.RouteCheckoffObservation(
                list_id=db_list.id,
                actor_user_id=str(actor_user_id),
                item_id=None,
                category=norm_cat,
                checked_at=obs_ts,
            )
        )

    db.flush()
    if not evaluate:
        return None, None, False
    return evaluate_route_learning_for_list(db, db_list, owner)


def retract_route_observation(
    db: Session,
    list_id: str,
    item_id: Optional[str],
    retracted_at: Optional[datetime] = None,
) -> bool:
    """
    Undo recent check-off observation when an item is unchecked quickly so accidental taps
    do not distort learned category ordering.
    """
    if not list_id or not item_id:
        return False
    ref_ts = ensure_utc(retracted_at) or datetime.now(timezone.utc)
    recent_obs = (
        db.query(models.RouteCheckoffObservation)
        .filter(
            models.RouteCheckoffObservation.list_id == list_id,
            models.RouteCheckoffObservation.item_id == str(item_id),
        )
        .order_by(models.RouteCheckoffObservation.checked_at.desc())
        .first()
    )
    if not recent_obs:
        return False

    obs_ts = ensure_utc(recent_obs.checked_at) or ref_ts
    if (ref_ts - obs_ts) <= UNDO_RETRACTION_WINDOW:
        db.delete(recent_obs)
        db.flush()
        return True
    return False


def evaluate_route_learning_for_list(
    db: Session,
    db_list: models.List,
    owner: Optional[models.User] = None,
) -> Tuple[Optional[models.RouteOptimizationSuggestion], Optional[models.Notification], bool]:
    """
    Re-evaluate stored observations for `db_list`.
    Enforces single-person session filtering, minimum valid session count, meaningful rank delta,
    max 1 pending suggestion per list, and post-resolution cooldown rules.
    """
    if not db_list or not db_list.created_by:
        return None, None, False
    if owner is None:
        owner = db.query(models.User).filter(models.User.id == db_list.created_by).first()
    if not owner or not getattr(owner, "route_learning_enabled", False):
        return None, None, False

    observations = (
        db.query(models.RouteCheckoffObservation)
        .filter(models.RouteCheckoffObservation.list_id == db_list.id)
        .order_by(models.RouteCheckoffObservation.checked_at.asc())
        .all()
    )
    valid_sessions, latest_multi = group_observations_into_sessions(observations)

    existing_pending = (
        db.query(models.RouteOptimizationSuggestion)
        .filter(
            models.RouteOptimizationSuggestion.list_id == db_list.id,
            models.RouteOptimizationSuggestion.owner_user_id == owner.id,
            models.RouteOptimizationSuggestion.status == "pending",
        )
        .first()
    )

    if len(valid_sessions) < MIN_VALID_SESSIONS:
        # If a previously created pending suggestion lost backing because the current trip became multi-person, clear it.
        if existing_pending and latest_multi:
            clear_pending_suggestions_for_owner(db, owner.id, list_id=db_list.id)
            return None, None, True
        return None, None, False

    current_order = normalize_category_order(
        db_list.category_order,
        get_store_preset_order(db_list.store_preset, db_list.name),
    )
    proposed_order = compute_proposed_category_order(current_order, valid_sessions)

    if not is_meaningful_order_change(current_order, proposed_order):
        if existing_pending and latest_multi:
            clear_pending_suggestions_for_owner(db, owner.id, list_id=db_list.id)
            return None, None, True
        return None, None, False

    # Never create a second pending suggestion while one is already active for the list.
    if existing_pending:
        # Update proposed order snapshot silently if a new valid single-person session refined it,
        # without re-creating notifications.
        existing_pending.proposed_order_json = json.dumps(proposed_order, ensure_ascii=False)
        existing_pending.sample_sessions_count = len(valid_sessions)
        return None, None, False

    # Enforce per-list cooldown after most recent applied/dismissed suggestion
    latest_resolved = (
        db.query(models.RouteOptimizationSuggestion)
        .filter(
            models.RouteOptimizationSuggestion.list_id == db_list.id,
            models.RouteOptimizationSuggestion.owner_user_id == owner.id,
            models.RouteOptimizationSuggestion.status.in_(["applied", "dismissed"]),
        )
        .order_by(models.RouteOptimizationSuggestion.resolved_at.desc(), models.RouteOptimizationSuggestion.created_at.desc())
        .first()
    )
    if latest_resolved:
        resolved_ref = ensure_utc(latest_resolved.resolved_at) or ensure_utc(latest_resolved.created_at)
        now_utc = datetime.now(timezone.utc)
        if resolved_ref is not None:
            elapsed = now_utc - resolved_ref
            new_sessions_after = sum(
                1
                for sess in valid_sessions
                if (ensure_utc(sess[-1].checked_at) or now_utc) > resolved_ref
            )
            if elapsed < COOLDOWN_DURATION or new_sessions_after < COOLDOWN_NEW_SESSIONS:
                return None, None, False
            # After cooldown, avoid re-proposing the exact same dismissed proposal unless it changed meaningfully.
            if latest_resolved.status == "dismissed" and not is_meaningful_order_change(
                latest_resolved.proposed_order,
                proposed_order,
            ):
                return None, None, False

    suggestion = models.RouteOptimizationSuggestion(
        list_id=db_list.id,
        owner_user_id=owner.id,
        proposed_order_json=json.dumps(proposed_order, ensure_ascii=False),
        current_order_snapshot_json=json.dumps(current_order, ensure_ascii=False),
        sample_sessions_count=len(valid_sessions),
        status="pending",
    )
    db.add(suggestion)
    db.flush()

    # Replace any stale route_optimization notification for this same list so max 1 per list exists.
    db.query(models.Notification).filter(
        models.Notification.user_id == owner.id,
        models.Notification.event_type == "route_optimization",
        models.Notification.list_id == db_list.id,
    ).delete(synchronize_session=False)

    notif = models.Notification(
        user_id=owner.id,
        title=f"Laufweg-Optimierung für „{db_list.name}“",
        body="Basierend auf deinen letzten Einkäufen wurde eine kürzere Kategorie-Reihenfolge erkannt.",
        action_url=f"/profile?tab=notifications&optimization={suggestion.id}",
        event_type="route_optimization",
        list_id=db_list.id,
        suggestion_id=suggestion.id,
        is_read=False,
    )
    db.add(notif)
    db.flush()
    return suggestion, notif, False
