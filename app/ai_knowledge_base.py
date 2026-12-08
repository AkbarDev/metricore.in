"""
AI Knowledge Base Data Access Layer for Metricore.
Loads and manages graphical and visual AI knowledge guides from app/data/ai_knowledge_base.json.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Any

DATA_PATH = Path(__file__).resolve().parent / "data" / "ai_knowledge_base.json"


def _read_data() -> Dict[str, Any]:
    if not DATA_PATH.exists():
        return {"items": [], "metadata": {}}
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"items": [], "metadata": {}}


def get_kb_metadata() -> Dict[str, Any]:
    return _read_data().get("metadata", {})


def get_all_kb_items() -> List[Dict[str, Any]]:
    return _read_data().get("items", [])


def get_kb_item_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    for item in get_all_kb_items():
        if item.get("slug") == slug:
            return item
    return None


def get_kb_topics() -> List[Dict[str, Any]]:
    items = get_all_kb_items()
    counts: Dict[str, int] = {}
    for item in items:
        topic = item.get("topic", "General AI")
        counts[topic] = counts.get(topic, 0) + 1

    icons = {
        "LLM Architecture": "🧠",
        "Prompt Engineering": "✍️",
        "RAG & Agents": "🤖",
        "MLOps & Deployment": "⚙️",
        "Generative Media": "🎨",
        "AI Foundations": "📘",
    }
    return [
        {"slug": topic, "label": topic, "icon": icons.get(topic, "📊"), "count": count}
        for topic, count in counts.items()
    ]

