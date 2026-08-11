#!/usr/bin/env python3
"""
Standalone smoke test for the summarizer, run against two real,
already-verified articles (B1 from fixtures/labelled_pairs.json, R1 from
fixtures/relevance_fixtures.json) before wiring anything into n8n.

Usage:
    ANTHROPIC_API_KEY=... python3 scripts/test_summarizer.py
"""
import json
import os
import sys
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).resolve().parent))
from summarizer import summarize_article, MalformedSummaryResponse  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def word_count(s: str) -> int:
    return len(s.split())


def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY is not set in the environment.", file=sys.stderr)
        sys.exit(1)

    pairs = json.loads((ROOT / "fixtures" / "labelled_pairs.json").read_text())
    relevance = json.loads((ROOT / "fixtures" / "relevance_fixtures.json").read_text())

    b1 = pairs["articles"]["B1"]
    article_b1 = {
        "outlet": b1["outlet"], "source_type": b1["source_type"],
        "date": b1["date"], "headline": b1["headline"], "body": b1["body"],
    }
    r1 = relevance["articles"][0]
    article_r1 = {
        "outlet": r1["outlet"], "source_type": r1["source_type"],
        "date": r1["date"], "headline": r1["headline"], "body": r1["body"],
    }

    client = anthropic.Anthropic()
    for label, article in [("B1", article_b1), ("R1", article_r1)]:
        print(f"=== {label}: {article['headline']} ===")
        try:
            result = summarize_article(client, article)
        except MalformedSummaryResponse as e:
            print(f"FAILED: {e}\n")
            continue
        wc = word_count(result["summary"])
        print(f"summary ({wc} words): {result['summary']}\n")
        print(f"analysis: {result['analysis']}\n")


if __name__ == "__main__":
    main()
