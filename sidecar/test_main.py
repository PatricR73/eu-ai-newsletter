import math
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["model_loaded"] is True
    assert "anthropic_configured" in body


def test_embed_returns_fixed_dimension_vector(client):
    resp = client.post("/embed", json={"text": "The EU AI Act enters into force."})
    assert resp.status_code == 200
    body = resp.json()
    assert body["dim"] == 384
    assert len(body["embedding"]) == 384
    assert body["model"] == "BAAI/bge-small-en-v1.5"


def test_embed_is_normalized(client):
    resp = client.post("/embed", json={"text": "The European Commission published new AI guidance."})
    vector = resp.json()["embedding"]
    norm = math.sqrt(sum(x * x for x in vector))
    assert abs(norm - 1.0) < 1e-3


def test_similar_texts_score_higher_than_unrelated_texts(client):
    a = client.post("/embed", json={"text": "The EU AI Act was formally adopted by the European Parliament."}).json()["embedding"]
    b = client.post("/embed", json={"text": "European lawmakers approved the AI Act in a final vote."}).json()["embedding"]
    c = client.post("/embed", json={"text": "A new recipe for sourdough bread was published today."}).json()["embedding"]

    def cosine(x, y):
        return sum(xi * yi for xi, yi in zip(x, y))

    sim_related = cosine(a, b)
    sim_unrelated = cosine(a, c)
    assert sim_related > sim_unrelated


def test_dedup_thresholds(client):
    resp = client.get("/thresholds/dedup")
    assert resp.status_code == 200
    body = resp.json()
    assert body["auto_distinct_below"] == 0.75
    assert body["auto_match_above"] == 0.93
    assert body["ambiguous_band"] == [0.75, 0.93]


def test_relevance_thresholds(client):
    resp = client.get("/thresholds/relevance")
    assert resp.status_code == 200
    assert resp.json()["qualifying_threshold"] == 50


def test_judge_requires_api_key(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    resp = client.post(
        "/judge",
        json={
            "article_a": {
                "outlet": "A",
                "source_type": "news",
                "date": "2026-01-01",
                "headline": "H1",
                "body": "B1",
            },
            "article_b": {
                "outlet": "B",
                "source_type": "news",
                "date": "2026-01-01",
                "headline": "H2",
                "body": "B2",
            },
            "score": 0.88,
        },
    )
    assert resp.status_code == 503


def test_judge_success(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    mock_client = MagicMock()
    with patch("main.anthropic.Anthropic", return_value=mock_client), patch(
        "main.judge_pair",
        return_value={"decision": "DISTINCT", "reasoning": "Different actions."},
    ) as mock_judge:
        resp = client.post(
            "/judge",
            json={
                "article_a": {
                    "outlet": "A",
                    "source_type": "news",
                    "date": "2026-01-01",
                    "headline": "H1",
                    "body": "B1",
                },
                "article_b": {
                    "outlet": "B",
                    "source_type": "news",
                    "date": "2026-01-01",
                    "headline": "H2",
                    "body": "B2",
                },
                "score": 0.88,
            },
        )
    assert resp.status_code == 200
    assert resp.json() == {"decision": "DISTINCT", "reasoning": "Different actions."}
    mock_judge.assert_called_once()


def test_relevance_success(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("main.anthropic.Anthropic", return_value=MagicMock()), patch(
        "main.score_article",
        return_value={"score": 12, "justification": "Wrong jurisdiction."},
    ):
        resp = client.post(
            "/relevance",
            json={
                "outlet": "IT Brief UK",
                "source_type": "news",
                "date": "2026-05-18",
                "headline": "UK AI bill",
                "body": "UK-only regulation story.",
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["score"] == 12
    assert body["qualifying_threshold"] == 50
    assert body["qualifies"] is False


def test_summarize_requires_api_key(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    resp = client.post(
        "/summarize",
        json={
            "outlet": "A",
            "source_type": "news",
            "date": "2026-01-01",
            "headline": "H1",
            "body": "B1",
        },
    )
    assert resp.status_code == 503


def test_summarize_success(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("main.anthropic.Anthropic", return_value=MagicMock()), patch(
        "main.summarize_article",
        return_value={"summary": "Summary text.", "analysis": "Analysis text."},
    ):
        resp = client.post(
            "/summarize",
            json={
                "outlet": "A",
                "source_type": "news",
                "date": "2026-01-01",
                "headline": "H1",
                "body": "B1",
            },
        )
    assert resp.status_code == 200
    assert resp.json() == {"summary": "Summary text.", "analysis": "Analysis text."}
