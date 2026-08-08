import math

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
