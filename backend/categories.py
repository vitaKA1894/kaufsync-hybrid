import json
import os
import re
from typing import Any, Dict, List, Optional

CATEGORIES: List[Dict[str, Any]] = [
    {"name": "Obst & Gemüse", "color": "#22C55E", "defaultOrder": 1},
    {"name": "Brot & Backwaren", "color": "#D97706", "defaultOrder": 2},
    {"name": "Kühlregal & Molkerei", "color": "#38BDF8", "defaultOrder": 3},
    {"name": "Fleisch, Wurst & Fisch", "color": "#EF4444", "defaultOrder": 4},
    {"name": "Trockenvorrat & Konserven", "color": "#F59E0B", "defaultOrder": 5},
    {"name": "Öle, Saucen & Gewürze", "color": "#EA580C", "defaultOrder": 6},
    {"name": "Backen", "color": "#FBBF24", "defaultOrder": 7},
    {"name": "Frühstück & Kaffee", "color": "#A16207", "defaultOrder": 8},
    {"name": "Drogerie & Pflege", "color": "#A855F7", "defaultOrder": 9},
    {"name": "Haushalt & Putzen", "color": "#14B8A6", "defaultOrder": 10},
    {"name": "Tierbedarf", "color": "#84CC16", "defaultOrder": 11},
    {"name": "Getränke", "color": "#2563EB", "defaultOrder": 12},
    {"name": "Süßigkeiten & Snacks", "color": "#EC4899", "defaultOrder": 13},
    {"name": "Tiefkühlkost", "color": "#67E8F9", "defaultOrder": 14},
    {"name": "Sonstiges & Saison", "color": "#94A3B8", "defaultOrder": 15},
]

# Generic fallback order places frozen goods near checkout (pos 14) before Sonstiges & Saison.
GENERIC_DEFAULT_CATEGORY_ORDER: List[str] = [c["name"] for c in CATEGORIES]
DEFAULT_CATEGORY_ORDER: List[str] = list(GENERIC_DEFAULT_CATEGORY_ORDER)
CATEGORY_COLORS: Dict[str, str] = {c["name"]: c["color"] for c in CATEGORIES}
VALID_CATEGORIES = set(DEFAULT_CATEGORY_ORDER)
DEFAULT_FALLBACK_CATEGORY = "Sonstiges & Saison"

_REWE_EDEKA_ORDER: List[str] = list(GENERIC_DEFAULT_CATEGORY_ORDER)

_NETTO_PENNY_ORDER: List[str] = [
    "Obst & Gemüse",
    "Brot & Backwaren",
    "Fleisch, Wurst & Fisch",
    "Kühlregal & Molkerei",
    "Trockenvorrat & Konserven",
    "Öle, Saucen & Gewürze",
    "Backen",
    "Frühstück & Kaffee",
    "Drogerie & Pflege",
    "Haushalt & Putzen",
    "Tierbedarf",
    "Getränke",
    "Süßigkeiten & Snacks",
    "Tiefkühlkost",
    "Sonstiges & Saison",
]

_DM_ROSSMANN_ORDER: List[str] = [
    "Drogerie & Pflege",
    "Haushalt & Putzen",
    "Tierbedarf",
    "Sonstiges & Saison",
    "Frühstück & Kaffee",
    "Süßigkeiten & Snacks",
    "Trockenvorrat & Konserven",
    "Öle, Saucen & Gewürze",
    "Backen",
    "Getränke",
    "Brot & Backwaren",
    "Kühlregal & Molkerei",
    "Obst & Gemüse",
    "Fleisch, Wurst & Fisch",
    "Tiefkühlkost",
]

_METRO_SELGROS_ORDER: List[str] = [
    "Sonstiges & Saison",
    "Haushalt & Putzen",
    "Drogerie & Pflege",
    "Trockenvorrat & Konserven",
    "Öle, Saucen & Gewürze",
    "Backen",
    "Frühstück & Kaffee",
    "Süßigkeiten & Snacks",
    "Tierbedarf",
    "Getränke",
    "Obst & Gemüse",
    "Brot & Backwaren",
    "Kühlregal & Molkerei",
    "Fleisch, Wurst & Fisch",
    "Tiefkühlkost",
]

STORE_PRESETS: Dict[str, Dict[str, Any]] = {
    "aldi": {
        "id": "aldi",
        "label": "Aldi",
        "order": [
            "Obst & Gemüse",
            "Brot & Backwaren",
            "Fleisch, Wurst & Fisch",
            "Kühlregal & Molkerei",
            "Frühstück & Kaffee",
            "Trockenvorrat & Konserven",
            "Öle, Saucen & Gewürze",
            "Backen",
            "Sonstiges & Saison",
            "Drogerie & Pflege",
            "Haushalt & Putzen",
            "Tierbedarf",
            "Getränke",
            "Süßigkeiten & Snacks",
            "Tiefkühlkost",
        ],
    },
    "dm": {
        "id": "dm",
        "label": "dm",
        "order": list(_DM_ROSSMANN_ORDER),
    },
    "edeka": {
        "id": "edeka",
        "label": "Edeka",
        "order": list(_REWE_EDEKA_ORDER),
    },
    "kaufland": {
        "id": "kaufland",
        "label": "Kaufland",
        "order": [
            "Obst & Gemüse",
            "Brot & Backwaren",
            "Trockenvorrat & Konserven",
            "Öle, Saucen & Gewürze",
            "Backen",
            "Frühstück & Kaffee",
            "Kühlregal & Molkerei",
            "Fleisch, Wurst & Fisch",
            "Drogerie & Pflege",
            "Haushalt & Putzen",
            "Tierbedarf",
            "Sonstiges & Saison",
            "Getränke",
            "Süßigkeiten & Snacks",
            "Tiefkühlkost",
        ],
    },
    "lidl": {
        "id": "lidl",
        "label": "Lidl",
        "order": [
            "Obst & Gemüse",
            "Brot & Backwaren",
            "Fleisch, Wurst & Fisch",
            "Kühlregal & Molkerei",
            "Trockenvorrat & Konserven",
            "Öle, Saucen & Gewürze",
            "Backen",
            "Frühstück & Kaffee",
            "Drogerie & Pflege",
            "Haushalt & Putzen",
            "Tierbedarf",
            "Sonstiges & Saison",
            "Getränke",
            "Süßigkeiten & Snacks",
            "Tiefkühlkost",
        ],
    },
    "metro": {
        "id": "metro",
        "label": "Metro",
        "order": list(_METRO_SELGROS_ORDER),
    },
    "mueller": {
        "id": "mueller",
        "label": "Müller",
        "order": [
            "Drogerie & Pflege",
            "Haushalt & Putzen",
            "Sonstiges & Saison",
            "Tierbedarf",
            "Süßigkeiten & Snacks",
            "Frühstück & Kaffee",
            "Trockenvorrat & Konserven",
            "Öle, Saucen & Gewürze",
            "Backen",
            "Getränke",
            "Brot & Backwaren",
            "Kühlregal & Molkerei",
            "Obst & Gemüse",
            "Fleisch, Wurst & Fisch",
            "Tiefkühlkost",
        ],
    },
    "netto": {
        "id": "netto",
        "label": "Netto",
        "order": list(_NETTO_PENNY_ORDER),
    },
    "penny": {
        "id": "penny",
        "label": "Penny",
        "order": list(_NETTO_PENNY_ORDER),
    },
    "rewe": {
        "id": "rewe",
        "label": "REWE",
        "order": list(_REWE_EDEKA_ORDER),
    },
    "rossmann": {
        "id": "rossmann",
        "label": "Rossmann",
        "order": list(_DM_ROSSMANN_ORDER),
    },
    "selgros": {
        "id": "selgros",
        "label": "Selgros",
        "order": list(_METRO_SELGROS_ORDER),
    },
}

STORE_PRESET_PATTERNS: List[tuple[str, re.Pattern[str]]] = [
    ("aldi", re.compile(r"\baldi(?:\s*(?:sued|nord|markt|s))?\b")),
    ("edeka", re.compile(r"\bedeka\b")),
    ("kaufland", re.compile(r"\bkaufland\b")),
    ("lidl", re.compile(r"\blidl\b")),
    ("metro", re.compile(r"\bmetro\b")),
    ("mueller", re.compile(r"\b(?:mueller|muller)\b")),
    ("netto", re.compile(r"\bnetto\b")),
    ("penny", re.compile(r"\bpenny\b")),
    ("rewe", re.compile(r"\brewe\b")),
    ("rossmann", re.compile(r"\brossmann\b")),
    ("selgros", re.compile(r"\bselgros\b")),
    ("dm", re.compile(r"(?:^|\b)dm(?:\b|\s*[-_]?\s*drogerie)")),
]

MIGRATION_15_CATEGORIES_KEY = "migration_15_categories_v1_done"
MIGRATION_STORE_PRESETS_KEY = "migration_store_aisle_presets_v1_done"


def _norm_store_text(value: Optional[str]) -> str:
    raw = (value or "").strip().lower()
    raw = (
        raw.replace("ä", "ae")
        .replace("ö", "oe")
        .replace("ü", "ue")
        .replace("ß", "ss")
    )
    raw = re.sub(r"[-_/]+", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def resolve_store_preset(
    store_preset: Optional[str] = None,
    list_name: Optional[str] = None,
) -> Optional[str]:
    """Resolve canonical store_preset ID from explicit preset key/label or list name."""
    explicit = _norm_store_text(store_preset)
    if explicit:
        if explicit in ("default", "standard", "generic"):
            return None
        if explicit in STORE_PRESETS:
            return explicit
        for preset_id, pattern in STORE_PRESET_PATTERNS:
            if pattern.search(explicit):
                return preset_id

    norm_list = _norm_store_text(list_name)
    if norm_list:
        if norm_list in STORE_PRESETS:
            return norm_list
        for preset_id, pattern in STORE_PRESET_PATTERNS:
            if pattern.search(norm_list):
                return preset_id
    return None


def get_store_preset_order(
    preset_or_name: Optional[str] = None,
    list_name: Optional[str] = None,
) -> List[str]:
    """Return a fresh copy of the 15-category aisle order for the resolved store preset or fallback."""
    preset_id = resolve_store_preset(preset_or_name, list_name)
    if preset_id and preset_id in STORE_PRESETS:
        return list(STORE_PRESETS[preset_id]["order"])
    return list(GENERIC_DEFAULT_CATEGORY_ORDER)


def get_store_preset_label(preset_id: Optional[str]) -> str:
    """Return human-readable German label for a store preset key."""
    resolved = resolve_store_preset(preset_id)
    if resolved and resolved in STORE_PRESETS:
        return STORE_PRESETS[resolved]["label"]
    return "Standard"


def is_valid_category_order(order: Any) -> bool:
    """Return True if `order` contains all 15 valid categories exactly once."""
    return (
        isinstance(order, list)
        and len(order) == len(DEFAULT_CATEGORY_ORDER)
        and set(order) == VALID_CATEGORIES
    )


def normalize_category_order(
    order: Any,
    fallback_order: Optional[List[str]] = None,
) -> List[str]:
    """Normalize a partial or persisted category order list into a full 15-category list."""
    base_fallback = list(fallback_order) if is_valid_category_order(fallback_order) else list(GENERIC_DEFAULT_CATEGORY_ORDER)
    if not isinstance(order, list) or len(order) == 0:
        return base_fallback
    seen: set[str] = set()
    normalized: List[str] = []
    for entry in order:
        mapped = normalize_category(str(entry) if entry is not None else None)
        if mapped in VALID_CATEGORIES and mapped not in seen:
            seen.add(mapped)
            normalized.append(mapped)
    for cat in base_fallback:
        if cat not in seen:
            seen.add(cat)
            normalized.append(cat)
    return normalized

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
