from urllib.parse import parse_qs, urlparse

import pytest

from app.api.v1.recommendations import get_chatgpt_service
from app.schemas.recommendation import ChatGPTParameterExtractionResponse
from app.services.chatgpt_service import clean_recommendations


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "healthy"}


def test_blogs_seeded(client):
    r = client.get("/api/v1/blogs")
    assert r.status_code == 200
    assert r.json()["total"] > 0


def test_blog_crud(client):
    payload = {
        "title": "CI post",
        "excerpt": "excerpt",
        "content": "content",
        "author": "ci",
        "date": "2026-01-01",
        "category": "Test",
        "image_url": "https://example.com/x.jpg",
    }
    r = client.post("/api/v1/blogs", json=payload)
    assert r.status_code == 201, r.text
    post_id = r.json()["id"]

    assert client.get(f"/api/v1/blogs/{post_id}").status_code == 200
    assert client.delete(f"/api/v1/blogs/{post_id}").status_code == 204
    assert client.get(f"/api/v1/blogs/{post_id}").status_code == 404


def test_recommend_without_openai_shows_map_only(client):
    # No OpenAI key in tests: rule-based extraction finds "Paris", the model
    # step is skipped, and the user still gets the Stay22 map. No fake hotels.
    r = client.post(
        "/api/v1/recommendations/recommend",
        json={"user_demand": "hotel in Paris for 2 adults"},
    )
    assert r.status_code == 200, r.text
    data = r.json()

    assert data["extracted_parameters"]["location"] == "Paris"
    assert data["matched_hotels"] == []
    assert "map" in data["message"]
    assert data["stay22_map_url"].startswith("https://www.stay22.com/embed/gm?aid=testaid")


class FakeChatGPT:
    """Stands in for ChatGPTService so the endpoint runs without OpenAI."""

    def __init__(self, location="Tokyo, Japan", hotels=None):
        self.location = location
        self.hotels = hotels if hotels is not None else [
            {"name": "Hotel Gracery Shinjuku", "area": "Shinjuku", "city": "Tokyo",
             "country": "Japan", "price_level": 2, "why": "Godzilla on the roof.",
             "highlights": ["Near Shinjuku Station"]},
            {"name": "Park Hyatt Tokyo", "area": "Nishi-Shinjuku", "city": "Tokyo",
             "country": "Japan", "price_level": 4, "why": "Lost in Translation views.",
             "highlights": []},
        ]

    def extract_search_parameters(self, user_demand):
        return ChatGPTParameterExtractionResponse(
            location=self.location, adults=2, budget_max=30000, currency="jpy",
            budget_max_usd=200, property_type="hotel",
        )

    def recommend_hotels(self, user_demand, params):
        return self.hotels


@pytest.fixture
def fake_chatgpt(client):
    fake = FakeChatGPT()
    app = client.app
    app.dependency_overrides[get_chatgpt_service] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


def test_recommend_returns_real_hotels_with_stay22_links(client, fake_chatgpt):
    r = client.post("/api/v1/recommendations/recommend", json={"user_demand": "Tokyo"})
    assert r.status_code == 200, r.text
    data = r.json()

    hotels = data["matched_hotels"]
    assert [h["name"] for h in hotels] == ["Hotel Gracery Shinjuku", "Park Hyatt Tokyo"]
    assert data["total_results"] == 2

    first = hotels[0]
    assert first["hotel_id"] == "hotel-gracery-shinjuku"
    assert first["area"] == "Shinjuku"
    assert first["price_level"] == 2
    assert first["description"] == "Godzilla on the roof."
    assert first["amenities"] == ["Near Shinjuku Station"]
    assert first["price"] is None and first["rating"] is None and first["images"] is None

    q = parse_qs(urlparse(first["url"]).query)
    assert first["url"].startswith("https://www.stay22.com/allez/roam?aid=testaid")
    assert q["hotelname"] == ["Hotel Gracery Shinjuku"]
    assert q["address"] == ["Shinjuku, Tokyo, Japan"]
    assert q["currency"] == ["JPY"]
    assert q["adults"] == ["2"]

    m = parse_qs(urlparse(data["stay22_map_url"]).query)
    assert m["max"] == ["200"]
    assert m["showhotels"] == ["true"]


def test_recommend_with_no_model_hotels_still_has_map(client, fake_chatgpt):
    fake_chatgpt.hotels = []
    data = client.post("/api/v1/recommendations/recommend", json={"user_demand": "x"}).json()
    assert data["matched_hotels"] == []
    assert data["stay22_map_url"]


def test_recommend_without_destination_asks_for_one(client, fake_chatgpt):
    fake_chatgpt.location = None
    data = client.post("/api/v1/recommendations/recommend", json={"user_demand": "x"}).json()
    assert data["matched_hotels"] == []
    assert data["stay22_map_url"] is None
    assert "where" in data["message"]


def test_clean_recommendations():
    raw = {"hotels": [
        {"name": "  The   Hoxton  ", "area": "Paris", "city": "Paris", "price_level": 9,
         "highlights": ["a", "", None, "b", "c", "d"]},
        {"name": "the hoxton"},           # duplicate (case-insensitive)
        {"name": ""},                     # no name
        "not a dict",
        {"name": "Le Pigalle", "price_level": "cheap"},
    ]}
    out = clean_recommendations(raw)
    assert [h["name"] for h in out] == ["The Hoxton", "Le Pigalle"]
    assert out[0]["price_level"] == 4
    assert out[0]["area"] is None         # same as the city
    assert out[0]["highlights"] == ["a", "b", "c"]
    assert out[1]["price_level"] is None
    assert clean_recommendations({"hotels": "nope"}) == []
    assert clean_recommendations([]) == []
    assert len(clean_recommendations({"hotels": [{"name": f"H{i}"} for i in range(10)]})) == 6


class _FakeCompletions:
    def __init__(self, content=None, error=None):
        self.content, self.error, self.calls = content, error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        msg = type("Msg", (), {"content": self.content})
        return type("Resp", (), {"choices": [type("Choice", (), {"message": msg})]})


def _service_with(completions):
    from types import SimpleNamespace

    from app.services.chatgpt_service import ChatGPTService

    service = ChatGPTService()
    service.client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return service


def test_recommend_hotels_prompt_and_parsing():
    from app.schemas.recommendation import SearchParameters

    completions = _FakeCompletions(
        content='{"hotels": [{"name": "Hotel Gracery Shinjuku", "city": "Tokyo", "price_level": 2}]}'
    )
    params = SearchParameters(
        location="Tokyo, Japan", check_in="2027-04-01", check_out="2027-04-04",
        adults=2, budget_max=150, currency="EUR", preferences=["quiet"],
    )
    hotels = _service_with(completions).recommend_hotels("quiet hotel in Tokyo", params)

    assert [h["name"] for h in hotels] == ["Hotel Gracery Shinjuku"]
    prompt = completions.calls[0]["messages"][1]["content"]
    for expected in ("Tokyo, Japan", "2027-04-01 to 2027-04-04", "up to 150 EUR", "quiet", '"hotels"'):
        assert expected in prompt


def test_recommend_hotels_degrades_to_empty_on_errors():
    from app.schemas.recommendation import SearchParameters

    params = SearchParameters(location="Paris")
    assert _service_with(_FakeCompletions(error=RuntimeError("boom"))).recommend_hotels("x", params) == []
    assert _service_with(_FakeCompletions(content="not json")).recommend_hotels("x", params) == []
