"""
Ecom GlobalSites Data Access Layer for Metricore.
Loads and manages top global e-commerce platforms and their offerings from app/data/ecom_globalsites.json.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Any

DATA_PATH = Path(__file__).resolve().parent / "data" / "ecom_globalsites.json"


def _read_data() -> Dict[str, Any]:
    if not DATA_PATH.exists():
        return {"sites": [], "metadata": {}}
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"sites": [], "metadata": {}}


def get_ecom_metadata() -> Dict[str, Any]:
    return _read_data().get("metadata", {})


def get_all_ecom_sites() -> List[Dict[str, Any]]:
    return _read_data().get("sites", [])


def get_ecom_site_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    for site in get_all_ecom_sites():
        if site.get("slug") == slug:
            return site
    return None


def get_ecom_regions() -> List[Dict[str, Any]]:
    sites = get_all_ecom_sites()
    counts: Dict[str, int] = {}
    for s in sites:
        region = s.get("region", "Global")
        counts[region] = counts.get(region, 0) + 1

    icons = {
        "North America & Europe": "🌎",
        "North America & Oceania": "🇺🇸",
        "Global Cross-Border": "🌐",
        "Asia-Pacific": "🌏",
        "Europe": "🇪🇺",
        "Latin America": "🇧🇷",
        "Middle East & Africa": "🌍",
    }
    return [
        {"slug": region, "label": region, "icon": icons.get(region, "🛒"), "count": count}
        for region, count in counts.items()
    ]

