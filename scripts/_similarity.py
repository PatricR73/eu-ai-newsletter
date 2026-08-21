"""Shared embed + cosine helpers used by tune_thresholds.py and test_judge.py."""
import requests


def embed(sidecar_url: str, text: str) -> list[float]:
    resp = requests.post(f"{sidecar_url}/embed", json={"text": text}, timeout=30)
    resp.raise_for_status()
    return resp.json()["embedding"]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
