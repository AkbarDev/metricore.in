from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_ai_automation_workflows_page_and_nav():
    r = client.get("/ai-automation-workflows/")
    assert r.status_code == 200
    assert "AI Automation Workflows" in r.text
    assert "LangChain" in r.text
    assert "LangGraph" in r.text
    assert "n8n" in r.text
    assert "OpenRouter" in r.text
    assert "OmniRoute" in r.text
    assert "OpenCode" in r.text
    assert "Agent.ai" in r.text
    assert "Visual Node Workflow Architecture" in r.text
    assert "Trigger / Intake Node" in r.text
    assert "Guardrail / HIL Gate Node" in r.text
    assert "n8n Docker Webhook" in r.text
    assert "Copy n8n Import JSON" in r.text

    # Header navigation contains the new category tab
    home = client.get("/")
    assert home.status_code == 200
    assert "/ai-automation-workflows/" in home.text


def test_ai_automation_workflows_run_sandbox():
    resp = client.post(
        "/api/ai-automation-workflows/run",
        json={
            "agent_slug": "competitor-research-agent",
            "inputs": {
                "target": "Electronics under ₹99 across Amazon.in and Flipkart",
                "objective": "Research electronics category items priced under 99 rs across Amazon and Flipkart",
            },
            "provider": "sandbox",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["mode"] == "sandbox"
    assert "Amazon" in data["output"]
    assert "Flipkart" in data["output"]
    assert "99" in data["output"]
    assert len(data["trace"]) == 4


def test_ai_automation_workflows_youtube_starter_template():
    resp = client.post(
        "/api/ai-automation-workflows/run",
        json={
            "agent_slug": "n8n-workflow-architect-agent",
            "inputs": {
                "channel_handle": "@GoogleDevelopers",
                "goal": "Watch new YouTube comments using free YouTube Data API v3 and classify intent with a free LLM.",
            },
            "provider": "sandbox",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert "/youtube/v3/channels" in data["output"]
    assert "/youtube/v3/playlistItems" in data["output"]
    assert "/youtube/v3/commentThreads" in data["output"]


def test_ai_automation_workflows_seo_report_card():
    resp = client.post(
        "/api/ai-automation-workflows/run",
        json={
            "agent_slug": "seo-content-pipeline-agent",
            "inputs": {
                "website_url": "http://127.0.0.1:8000",
                "niche_keywords": "AI tools directory, free AI workflows",
                "objective": "Return an SEO Report Card of the site highlighting missing SEO-enriched keywords.",
            },
            "provider": "sandbox",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert "SEO Report Card" in data["output"]
    assert "Missing SEO-Enriched Keywords" in data["output"]


def test_ai_automation_workflows_run_unknown_agent():
    resp = client.post(
        "/api/ai-automation-workflows/run",
        json={"agent_slug": "does-not-exist", "inputs": {}, "provider": "sandbox"},
    )
    assert resp.status_code == 404


def test_ai_automation_workflows_scoped_search_and_autosuggest():
    r_auto = client.get("/api/autosuggest?q=Competitor&type=ai_automation_workflows")
    assert r_auto.status_code == 200
    payload = r_auto.json()
    assert any("Competitor" in t["name"] for t in payload["tools"])

    r_search = client.get("/search?q=n8n&type=ai_automation_workflows")
    assert r_search.status_code == 200
    assert "n8n" in r_search.text
