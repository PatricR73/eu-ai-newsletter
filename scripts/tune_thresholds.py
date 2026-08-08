#!/usr/bin/env python3
"""
Standalone threshold-tuning script. No n8n involved.

Embeds every article in fixtures/labelled_pairs.json via the sidecar's
/embed endpoint, computes cosine similarity for every labelled pair, and
reports the FULL sorted distribution (not just chosen thresholds) so the
MATCH vs DISTINCT separation — or lack of it — is visible.

Usage:
    python3 scripts/tune_thresholds.py [--sidecar-url http://localhost:8001]
"""
import argparse
import json
import sys
from pathlib import Path

import requests

FIXTURES_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "labelled_pairs.json"


def embed(sidecar_url: str, text: str) -> list[float]:
    resp = requests.post(f"{sidecar_url}/embed", json={"text": text}, timeout=30)
    resp.raise_for_status()
    return resp.json()["embedding"]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sidecar-url", default="http://localhost:8001")
    args = parser.parse_args()

    data = json.loads(FIXTURES_PATH.read_text())
    articles = data["articles"]
    pairs = data["pairs"]

    print(f"Embedding {len(articles)} articles via {args.sidecar_url} ...")
    vectors = {}
    for article_id, article in articles.items():
        text = article["headline"] + ". " + article["body"]
        vectors[article_id] = embed(args.sidecar_url, text)
    print("Done.\n")

    results = []
    for pair in pairs:
        a_id, b_id, label = pair["a"], pair["b"], pair["label"]
        score = cosine(vectors[a_id], vectors[b_id])
        results.append({
            "a": a_id,
            "b": b_id,
            "label": label,
            "score": score,
            "why": pair["why"],
        })

    results.sort(key=lambda r: r["score"], reverse=True)

    print("=" * 100)
    print(f"{'RANK':<5}{'SCORE':<9}{'LABEL':<10}{'PAIR':<10}{'WHY'}")
    print("=" * 100)
    for i, r in enumerate(results, 1):
        why_short = r["why"][:80] + ("..." if len(r["why"]) > 80 else "")
        print(f"{i:<5}{r['score']:<9.4f}{r['label']:<10}{r['a']}-{r['b']:<7}{why_short}")

    match_scores = sorted((r["score"] for r in results if r["label"] == "MATCH"), reverse=True)
    distinct_scores = sorted((r["score"] for r in results if r["label"] == "DISTINCT"), reverse=True)

    print("\n" + "=" * 100)
    print("SUMMARY STATISTICS")
    print("=" * 100)
    print(f"MATCH    (n={len(match_scores)}): min={min(match_scores):.4f}  max={max(match_scores):.4f}  "
          f"mean={sum(match_scores)/len(match_scores):.4f}")
    print(f"DISTINCT (n={len(distinct_scores)}): min={min(distinct_scores):.4f}  max={max(distinct_scores):.4f}  "
          f"mean={sum(distinct_scores)/len(distinct_scores):.4f}")

    min_match = min(match_scores)
    max_distinct = max(distinct_scores)

    print("\n" + "=" * 100)
    print("SEPARATION CHECK")
    print("=" * 100)
    if min_match > max_distinct:
        gap_lo, gap_hi = max_distinct, min_match
        print(f"CLEAN SEPARATION: lowest MATCH ({min_match:.4f}) scores above highest DISTINCT ({max_distinct:.4f}).")
        print(f"Ambiguous band could be as narrow as [{gap_lo:.4f}, {gap_hi:.4f}].")
    else:
        overlapping = [r for r in results if r["label"] == "DISTINCT" and r["score"] > min_match]
        overlapping_matches_below = [r for r in results if r["label"] == "MATCH" and r["score"] < max_distinct]
        print("OVERLAP DETECTED: the MATCH and DISTINCT bands are not cleanly separable by similarity alone.")
        print(f"  Lowest MATCH score:    {min_match:.4f}")
        print(f"  Highest DISTINCT score: {max_distinct:.4f}")
        print(f"  {len(overlapping)} DISTINCT pair(s) score ABOVE the lowest MATCH score:")
        for r in overlapping:
            print(f"    {r['a']}-{r['b']} ({r['score']:.4f}): {r['why']}")
        print(f"  {len(overlapping_matches_below)} MATCH pair(s) score BELOW the highest DISTINCT score:")
        for r in overlapping_matches_below:
            print(f"    {r['a']}-{r['b']} ({r['score']:.4f}): {r['why']}")

    print("\nFull results as JSON:")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
