from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_genai_agentic_tools_page_and_nav():
    r = client.get("/genai-agentic-tools/")
    assert r.status_code == 200
    assert "GenAI" in r.text
    assert "Agentic Tools" in r.text

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "/genai-agentic-tools/" in r_home.text


def test_genai_agentic_tools_scoped_search_and_autosuggest():
    r_search = client.get("/search?q=agent&cat=all&type=genai_agentic_tools")
    assert r_search.status_code == 200
    assert "Agentic Tools" in r_search.text

    r_auto = client.get("/api/autosuggest?q=langgraph&cat=all&type=genai_agentic_tools")
    assert r_auto.status_code == 200
    data = r_auto.json()
    assert "tools" in data and "categories" in data


def test_agentic_ai_design_subcategory():
    r = client.get("/genai-agentic-tools/?subcategory=Agentic+AI+Design")
    assert r.status_code == 200
    assert "The Complete Agentic AI Cheatsheet" in r.text
    assert "Agent Loop (Workflow Cycle)" in r.text
    assert "Agent Architecture Graph" in r.text
    assert "100. Future Scaling" in r.text
    assert "Open Tool Stack: 18-App Agentic Product &amp; Engineering Workflow" in r.text
    assert "Claude Code" in r.text
    assert "Trigger.dev" in r.text
    assert "Better Stack" in r.text
    assert "Upstash" in r.text
    assert "Beehiiv" in r.text


