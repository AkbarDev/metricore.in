from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_ai_knowledge_base_page_and_nav():
    r = client.get("/ai-knowledge-base/")
    assert r.status_code == 200
    assert "AI" in r.text
    assert "Knowledge Base" in r.text
    assert "Prompt Engineering Basics" in r.text
    assert "/static/images/kb/prompt_engine.png" in r.text

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "/ai-knowledge-base/" in r_home.text
    assert "AI Knowledge Base" in r_home.text


def test_ai_knowledge_base_scoped_search_and_autosuggest():
    r_search = client.get("/search?q=transformer&cat=all&type=ai_knowledge_base")
    assert r_search.status_code == 200
    assert "Knowledge Base" in r_search.text

    r_auto = client.get("/api/autosuggest?q=rag&cat=all&type=ai_knowledge_base")
    assert r_auto.status_code == 200
    data = r_auto.json()
    assert "tools" in data and "categories" in data

