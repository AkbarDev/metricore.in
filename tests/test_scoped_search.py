import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from starlette.testclient import TestClient
from app.main import app, rate_limiter

client = TestClient(app)


def test_autosuggest_all_four_primary_categories():
    rate_limiter._requests.clear()
    if hasattr(rate_limiter, "_global_requests"):
        rate_limiter._global_requests.clear()
    r_tools = client.get("/api/autosuggest?q=midjourney&type=tools")
    assert r_tools.status_code == 200
    assert any(t["name"] == "Midjourney" for t in r_tools.json()["tools"])

    r_stacks = client.get("/api/autosuggest?q=marketing&type=stacks")
    assert r_stacks.status_code == 200
    assert any("Marketing" in t["name"] for t in r_stacks.json()["tools"])

    r_google = client.get("/api/autosuggest?q=antigravity&type=google_stack")
    assert r_google.status_code == 200
    assert any("Antigravity" in t["name"] for t in r_google.json()["tools"])

    r_git = client.get("/api/autosuggest?q=shepherd&type=github_repo")
    assert r_git.status_code == 200
    assert any(t["name"] == "shepherd" for t in r_git.json()["tools"])


def test_search_page_all_four_primary_categories():
    r_tools = client.get("/search?q=midjourney&cat=all&type=tools")
    assert r_tools.status_code == 200
    assert "Midjourney" in r_tools.text

    r_stacks = client.get("/search?q=marketing&cat=all&type=stacks")
    assert r_stacks.status_code == 200
    assert "AI Marketing Stack" in r_stacks.text

    r_google = client.get("/search?q=antigravity&cat=all&type=google_stack")
    assert r_google.status_code == 200
    assert "Google Antigravity" in r_google.text

    r_git = client.get("/search?q=shepherd&cat=all&type=github_repo")
    assert r_git.status_code == 200
    assert "shepherd" in r_git.text
