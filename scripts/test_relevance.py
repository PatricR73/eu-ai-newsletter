#!/usr/bin/env python3
"""
Tests the relevance scorer (scripts/relevance_scorer.py) against every
article in fixtures/relevance_fixtures.json, including deliberate hard
negatives (right topic/wrong jurisdiction, right jurisdiction/wrong topic).

Each article is scored independently (its own API call, no knowledge of
the others) matching how it will run in n8n. Reports score vs expected
band, with full justification logged for every article, correct and
incorrect alike.

Usage:
    ANTHROPIC_API_KEY=... python3 scripts/test_relevance.py
"""
import json
import os
import sys
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).resolve().parent))
from relevance_scorer import score_article, MalformedScorerResponse  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIXTURES_PATH = ROOT / "fixtures" / "relevance_fixtures.json"
LOG_PATH = ROOT / "fixtures" / "relevance_test_log.json"


def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY is not set in the environment.", file=sys.stderr)
        sys.exit(1)

    data = json.loads(FIXTURES_PATH.read_text())
    articles = data["articles"]

    client = anthropic.Anthropic()
    results = []
    correct = 0
    for article in articles:
        lo, hi = article["expected_band"]
        try:
            verdict = score_article(client, article)
        except MalformedScorerResponse as e:
            print(f"{article['id']}: SCORER FAILED ({e})")
            results.append({"id": article["id"], "expected_band": [lo, hi],
                             "score": None, "justification": None, "error": str(e)})
            continue

        score = verdict["score"]
        in_band = lo <= score <= hi
        correct += in_band
        status = "OK " if in_band else "MISS"
        tag = " [HARD NEGATIVE]" if article.get("hard_negative") else ""
        print(f"[{status}] {article['id']}{tag}  score={score:>3}  expected=[{lo},{hi}]")
        print(f"        {article['headline']}")
        print(f"        justification: {verdict['justification']}\n")

        results.append({
            "id": article["id"], "headline": article["headline"],
            "expected_band": [lo, hi], "score": score,
            "justification": verdict["justification"], "in_band": in_band,
            "hard_negative": article.get("hard_negative", False),
        })

    print("=" * 100)
    print(f"SCORER ACCURACY: {correct}/{len(articles)} within expected band")
    print("=" * 100)
    missed = [r for r in results if r.get("in_band") is False]
    if missed:
        print(f"\n{len(missed)} article(s) OUTSIDE their expected band:")
        for r in missed:
            print(f"  {r['id']}: score={r['score']}, expected=[{r['expected_band'][0]},{r['expected_band'][1]}]")
            print(f"    justification given: {r['justification']}")

    LOG_PATH.write_text(json.dumps(results, indent=2))
    print(f"\nFull log written to {LOG_PATH}")


if __name__ == "__main__":
    main()
