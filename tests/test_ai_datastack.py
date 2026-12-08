import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from starlette.testclient import TestClient
from app.main import app, rate_limiter
from app.ai_datastack import get_datastack_subcategories

client = TestClient(app)


def test_ai_datastack_subdepartments_configured():
    subs = get_datastack_subcategories()
    assert len(subs) == 8
    labels = [s["label"] for s in subs]
    assert "Data Ingestion & ETL" in labels
    assert "Warehouses & Lakehouses" in labels
    assert "Transformation & Modeling" in labels
    assert "Vector & Feature Stores" in labels
    assert "Orchestration & Scheduling" in labels
    assert "BI & Analytics" in labels
    assert "Quality & Governance" in labels
    assert "MLOps & AI Data Prep" in labels


def test_ai_datastack_page_and_nav():
    r = client.get("/ai-datastack/")
    assert r.status_code == 200
    assert "AI" in r.text
    assert "datastack" in r.text
    assert "Data Ingestion &amp; ETL" in r.text
    assert "Warehouses &amp; Lakehouses" in r.text

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "/ai-datastack/" in r_home.text


def test_ai_datastack_scoped_search_and_autosuggest():
    rate_limiter._requests.clear()
    if hasattr(rate_limiter, "_global_requests"):
        rate_limiter._global_requests.clear()

    r_search = client.get("/search?q=etl&cat=all&type=ai_datastack")
    assert r_search.status_code == 200
    assert "datastack" in r_search.text

    r_auto = client.get("/api/autosuggest?q=etl&cat=all&type=ai_datastack")
    assert r_auto.status_code == 200
    data = r_auto.json()
    assert "tools" in data and "categories" in data
