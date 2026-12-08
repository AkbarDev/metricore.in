"""
AI datastack Data Access Layer for Metricore.
Loads and manages AI & Data Stack tools and sub-departments from app/data/ai_datastack.json.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Any

DATA_PATH = Path(__file__).resolve().parent / "data" / "ai_datastack.json"


def _read_data() -> Dict[str, Any]:
    if not DATA_PATH.exists():
        return {"items": [], "subcategories": [], "metadata": {}}
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"items": [], "subcategories": [], "metadata": {}}


def get_datastack_metadata() -> Dict[str, Any]:
    return _read_data().get("metadata", {})


def get_all_datastack_items() -> List[Dict[str, Any]]:
    return _read_data().get("items", [])


def get_datastack_item_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    for item in get_all_datastack_items():
        if item.get("slug") == slug:
            return item
    return None


def get_datastack_subcategories() -> List[Dict[str, Any]]:
    data = _read_data()
    items = data.get("items", [])
    defined_subs = data.get("subcategories", [])

    counts: Dict[str, int] = {}
    for item in items:
        sub = item.get("subcategory", "Other")
        counts[sub] = counts.get(sub, 0) + 1

    result: List[Dict[str, Any]] = []
    seen = set()
    for sub in defined_subs:
        slug = sub.get("slug", sub.get("label", ""))
        seen.add(slug)
        result.append({
            "slug": slug,
            "label": sub.get("label", slug),
            "icon": sub.get("icon", "🗄️"),
            "description": sub.get("description", ""),
            "count": counts.get(slug, 0),
        })

    for sub_name, cnt in counts.items():
        if sub_name not in seen:
            result.append({
                "slug": sub_name,
                "label": sub_name,
                "icon": "🗄️",
                "description": "",
                "count": cnt,
            })

    return result
