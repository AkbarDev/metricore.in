from fastapi.testclient import TestClient
from app.main import app
from app.ecom_globalsites import get_all_ecom_sites

client = TestClient(app)


def test_ecom_globalsites_data_complete():
    sites = get_all_ecom_sites()
    assert len(sites) == 20
    names = {s["name"] for s in sites}
    for expected in ["Amazon", "Shopify", "eBay", "Walmart", "Etsy", "TikTok Shop", "AliExpress", "TEMU", "SHEIN", "Lazada", "Shopee", "Mercado Libre", "Rakuten", "Coupang", "Allegro", "OTTO", "Zalando", "Noon", "Jumia", "Flipkart"]:
        assert expected in names


def test_ecom_globalsites_page_and_filters():
    r = client.get("/ecom-globalsites/")
    assert r.status_code == 200
    assert "ecom_globalsites" in r.text
    assert "Amazon" in r.text
    assert "Flipkart" in r.text

    r_reg = client.get("/ecom-globalsites/?region=Asia-Pacific")
    assert r_reg.status_code == 200
    assert "Shopee" in r_reg.text
    assert "Flipkart" in r_reg.text
    assert "Amazon" not in r_reg.text

    r_q = client.get("/ecom-globalsites/?q=Shopify")
    assert r_q.status_code == 200
    assert "Shopify" in r_q.text
    assert "Dropshipping" in r_q.text


def test_ecom_globalsites_scoped_search_and_autosuggest():
    r_search = client.get("/search?q=Mercado&cat=all&type=ecom_globalsites")
    assert r_search.status_code == 200
    assert "Mercado Libre" in r_search.text

    r_auto = client.get("/api/autosuggest?q=Shopee&cat=all&type=ecom_globalsites")
    assert r_auto.status_code == 200
    data = r_auto.json()
    assert any(t["name"] == "Shopee" for t in data["tools"])
