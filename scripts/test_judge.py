#!/usr/bin/env python3
"""
Tests the Stage-2 LLM judge (scripts/llm_judge.py) against every labelled
pair that falls in the ambiguous similarity band. Standalone, no n8n.

Recomputes similarity live via the sidecar (same as tune_thresholds.py) so
this stays reproducible without depending on a prior run's output, then
calls the judge on every pair whose score falls inside config/dedup_thresholds.json's
ambiguous_band, and reports judge decision vs. ground-truth label with full
reasoning for every pair -- correct and incorrect alike.

Usage:
    ANTHROPIC_API_KEY=... python3 scripts/test_judge.py [--sidecar-url http://localhost:8001]
"""
import argparse
import json
import os
import sys
from pathlib import Path

import anthropic
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from llm_judge import judge_pair, MalformedJudgeResponse  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIXTURES_PATH = ROOT / "fixtures" / "labelled_pairs.json"
THRESHOLDS_PATH = ROOT / "config" / "dedup_thresholds.json"
LOG_PATH = ROOT / "fixtures" / "judge_test_log.json"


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

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY is not set in the environment.", file=sys.stderr)
        sys.exit(1)

    data = json.loads(FIXTURES_PATH.read_text())
    articles = data["articles"]
    pairs = data["pairs"]
    thresholds = json.loads(THRESHOLDS_PATH.read_text())
    band_lo, band_hi = thresholds["ambiguous_band"]

    print(f"Embedding {len(articles)} articles via {args.sidecar_url} ...")
    vectors = {aid: embed(args.sidecar_url, a["headline"] + ". " + a["body"]) for aid, a in articles.items()}
    print("Done.\n")

    ambiguous = []
    for pair in pairs:
        score = cosine(vectors[pair["a"]], vectors[pair["b"]])
        if band_lo <= score <= band_hi:
            ambiguous.append({**pair, "score": score})

    print(f"{len(ambiguous)} of {len(pairs)} pairs fall in the ambiguous band [{band_lo}, {band_hi}]:\n")

    client = anthropic.Anthropic()
    results = []
    correct = 0
    for pair in ambiguous:
        a_id, b_id, true_label, score = pair["a"], pair["b"], pair["label"], pair["score"]
        try:
            verdict = judge_pair(client, articles[a_id], articles[b_id], score)
        except MalformedJudgeResponse as e:
            print(f"{a_id}-{b_id}: JUDGE FAILED ({e})")
            results.append({"a": a_id, "b": b_id, "true_label": true_label, "score": score,
                             "judge_decision": None, "judge_reasoning": None, "error": str(e)})
            continue

        judge_decision = verdict["decision"]
        is_correct = (judge_decision == true_label)
        correct += is_correct
        status = "OK " if is_correct else "WRONG"
        print(f"[{status}] {a_id}-{b_id}  score={score:.4f}  true={true_label:<9} judge={judge_decision}")
        print(f"        reasoning: {verdict['reasoning']}\n")

        results.append({
            "a": a_id, "b": b_id, "score": score,
            "true_label": true_label, "judge_decision": judge_decision,
            "judge_reasoning": verdict["reasoning"], "correct": is_correct,
        })

    print("=" * 100)
    print(f"JUDGE ACCURACY ON AMBIGUOUS BAND: {correct}/{len(ambiguous)}")
    print("=" * 100)
    wrong = [r for r in results if r.get("correct") is False]
    if wrong:
        print(f"\n{len(wrong)} pair(s) the judge got WRONG:")
        for r in wrong:
            print(f"  {r['a']}-{r['b']}: true={r['true_label']}, judge said {r['judge_decision']}")
            print(f"    reasoning given: {r['judge_reasoning']}")

    LOG_PATH.write_text(json.dumps(results, indent=2))
    print(f"\nFull log written to {LOG_PATH}")


if __name__ == "__main__":
    main()
