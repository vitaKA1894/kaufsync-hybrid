import json
import os
import re
from typing import Any, Dict, List, Optional

CATEGORIES: List[Dict[str, Any]] = [
    {"name": "Obst & Gemüse", "color": "#22C55E", "defaultOrder": 1},
    {"name": "Brot & Backwaren", "color": "#D97706", "defaultOrder": 2},
    {"name": "Fleisch, Wurst & Fisch", "color": "#EF4444", "defaultOrder": 3},
    {"name": "Kühlregal & Molkerei", "color": "#38BDF8", "defaultOrder": 4},
    {"name": "Trockenvorrat & Konserven", "color": "#F59E0B", "defaultOrder": 5},
    {"name": "Öle, Saucen & Gewürze", "color": "#EA580C", "defaultOrder": 6},
    {"name": "Backen", "color": "#FBBF24", "defaultOrder": 7},
    {"name": "Frühstück & Kaffee", "color": "#A16207", "defaultOrder": 8},
    {"name": "Süßigkeiten & Snacks", "color": "#EC4899", "defaultOrder": 9},
    {"name": "Getränke", "color": "#2563EB", "defaultOrder": 10},
    {"name": "Tiefkühlkost", "color": "#67E8F9", "defaultOrder": 11},
    {"name": "Drogerie & Pflege", "color": "#A855F7", "defaultOrder": 12},
    {"name": "Haushalt & Putzen", "color": "#14B8A6", "defaultOrder": 13},
    {"name": "Tierbedarf", "color": "#84CC16", "defaultOrder": 14},
    {"name": "Sonstiges & Saison", "color": "#94A3B8", "defaultOrder": 15},
]

DEFAULT_CATEGORY_ORDER: List[str] = [c["name"] for c in CATEGORIES]
CATEGORY_COLORS: Dict[str, str] = {c["name"]: c["color"] for c in CATEGORIES}
VALID_CATEGORIES = set(DEFAULT_CATEGORY_ORDER)
DEFAULT_FALLBACK_CATEGORY = "Sonstiges & Saison"

LEGACY_CATEGORY_MAP: Dict[str, str] = {
    "Obst & Gemüse": "Obst & Gemüse",
    "Brot & Backwaren": "Brot & Backwaren",
    "Fleisch & Fisch": "Fleisch, Wurst & Fisch",
    "Milchprodukte & Tiefkühlkost": "Kühlregal & Molkerei",
    "Vorratskammer": "Trockenvorrat & Konserven",
    "Getränke & Genussmittel": "Getränke",
    "Drogerie, Haushalt & Tierbedarf": "Haushalt & Putzen",
    "Sonstiges": "Sonstiges & Saison",
}

MIGRATION_15_CATEGORIES_KEY = "migration_15_categories_v1_done"

_TAXONOMY_BY_ID: Optional[Dict[str, Dict[str, Any]]] = None
_TAXONOMY_BY_NAME: Optional[Dict[str, Dict[str, Any]]] = None


def _norm_name(value: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def _ensure_taxonomy_index() -> None:
    global _TAXONOMY_BY_ID, _TAXONOMY_BY_NAME
    if _TAXONOMY_BY_ID is not None and _TAXONOMY_BY_NAME is not None:
        return
    tax_path = os.path.join(os.path.dirname(__file__), "assets", "taxonomy.json")
    by_id: Dict[str, Dict[str, Any]] = {}
    by_name: Dict[str, Dict[str, Any]] = {}
    if os.path.exists(tax_path):
        with open(tax_path, "r", encoding="utf-8") as f:
            items = json.load(f)
        for item in items:
            tid = item.get("id")
            if tid:
                by_id[tid] = item
            name_key = _norm_name(item.get("name"))
            if name_key:
                by_name[name_key] = item
            for alias in item.get("aliases") or []:
                alias_key = _norm_name(alias)
                if alias_key and alias_key not in by_name:
                    by_name[alias_key] = item
    _TAXONOMY_BY_ID = by_id
    _TAXONOMY_BY_NAME = by_name


def lookup_taxonomy_category(
    item_name: Optional[str] = None,
    taxonomy_id: Optional[str] = None,
) -> Optional[str]:
    _ensure_taxonomy_index()
    assert _TAXONOMY_BY_ID is not None and _TAXONOMY_BY_NAME is not None
    if taxonomy_id and taxonomy_id in _TAXONOMY_BY_ID:
        cat = _TAXONOMY_BY_ID[taxonomy_id].get("category")
        if cat in VALID_CATEGORIES:
            return cat
    key = _norm_name(item_name)
    if key and key in _TAXONOMY_BY_NAME:
        cat = _TAXONOMY_BY_NAME[key].get("category")
        if cat in VALID_CATEGORIES:
            return cat
    return None


def normalize_category(
    category: Optional[str],
    item_name: Optional[str] = None,
    taxonomy_id: Optional[str] = None,
    prefer_taxonomy: bool = True,
) -> str:
    """
    Normalize a category name to one of the 15 target categories.
    - If already one of the 15 valid categories (and not preferring taxonomy override for legacy migration), keep it.
    - Priority 1: Exact taxonomy lookup via taxonomy_id or normalized name/alias.
    - Priority 2: Legacy 8-category fallback mapping.
    - Priority 3: Safety fallback 'Sonstiges & Saison'.
    """
    if not prefer_taxonomy and category in VALID_CATEGORIES:
        return category

    if category in VALID_CATEGORIES and not taxonomy_id and not item_name:
        return category

    if prefer_taxonomy:
        tax_cat = lookup_taxonomy_category(item_name=item_name, taxonomy_id=taxonomy_id)
        if tax_cat and (category not in VALID_CATEGORIES):
            return tax_cat

    if category in VALID_CATEGORIES:
        return category

    # Legacy or unknown category: try Priority 1 (taxonomy) then Priority 2 (legacy map) then Priority 3
    tax_cat = lookup_taxonomy_category(item_name=item_name, taxonomy_id=taxonomy_id)
    if tax_cat:
        return tax_cat

    if category in LEGACY_CATEGORY_MAP:
        return LEGACY_CATEGORY_MAP[category]

    return DEFAULT_FALLBACK_CATEGORY


def migrate_item_category(
    category: Optional[str],
    item_name: Optional[str] = None,
    taxonomy_id: Optional[str] = None,
) -> str:
    """
    One-time migration mapping for existing items:
    - Priority 1: Exact taxonomy lookup via taxonomy_id or normalized name/alias.
    - Priority 2: Legacy 8-category lookup table.
    - Priority 3: Safety fallback 'Sonstiges & Saison' (or keep valid new category if no taxonomy match).
    """
    tax_cat = lookup_taxonomy_category(item_name=item_name, taxonomy_id=taxonomy_id)
    if tax_cat:
        return tax_cat
    if category in LEGACY_CATEGORY_MAP:
        return LEGACY_CATEGORY_MAP[category]
    if category in VALID_CATEGORIES:
        return category
    return DEFAULT_FALLBACK_CATEGORY
