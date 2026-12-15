"""
GenAI & Agentic Tools Data Access Layer for Metricore.
Loads and manages GenAI & Agentic tools organized by sub-category from app/data/genai_agentic_tools.json.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Any

DATA_PATH = Path(__file__).resolve().parent / "data" / "genai_agentic_tools.json"


def _read_data() -> Dict[str, Any]:
    if not DATA_PATH.exists():
        return {"items": [], "metadata": {}}
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"items": [], "metadata": {}}


def get_genai_metadata() -> Dict[str, Any]:
    return _read_data().get("metadata", {})


def get_all_genai_tools() -> List[Dict[str, Any]]:
    return _read_data().get("items", [])


def get_genai_tool_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    for item in get_all_genai_tools():
        if item.get("slug") == slug:
            return item
    return None


def get_genai_subcategories() -> List[Dict[str, Any]]:
    items = get_all_genai_tools()
    counts: Dict[str, int] = {}
    for item in items:
        sub = item.get("subcategory", "Other")
        counts[sub] = counts.get(sub, 0) + 1

    icons = {
        "Agentic AI Design": "📐",
        "SEO Agents": "🔍",
        "Social and Digital Ads Media": "📣",
        "AI Agents & MCP": "🔌",
        "Agent Frameworks": "🕸️",
        "LLMs & Foundation Models": "🧠",
        "RAG & Retrieval": "📚",
        "Vector Databases": "🗄️",
        "Observability": "📊",
        "Security & Guardrails": "🛡️",
    }
    return [
        {"slug": sub, "label": sub, "icon": icons.get(sub, "🤖"), "count": count}
        for sub, count in counts.items()
    ]

