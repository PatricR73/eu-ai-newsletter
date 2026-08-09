"""
Relevance scorer: independently scores a single candidate article 0-100 for
fitness in the EU AI regulation weekly newsletter.

Standalone module, no n8n involved. Used by scripts/test_relevance.py for
offline testing and later called the same way from the n8n workflow (via a
thin HTTP wrapper) so the prompt logic lives in exactly one place.

Deliberately independent, not comparative: each call sees exactly one
article and must not be told about, or influenced by, any other candidate
in the same run. This is what keeps a sparse week honest instead of getting
padded with filler once weaker candidates are given something to look good
next to.
"""
import json
import os

import anthropic

SCORER_MODEL = os.environ.get("RELEVANCE_MODEL", "claude-sonnet-5")

SYSTEM_PROMPT = """You are scoring a single news article for fitness in a weekly newsletter about EU AI regulation: the EU AI Act, its national implementation by member states, enforcement actions, and guidance issued by EU or national regulators.

Score independently. You are shown exactly one article and must judge it entirely on its own terms — you have no visibility into any other candidate this week, and none exists for comparison purposes. Do not infer or assume a distribution of scores; a genuinely sparse week can and should produce mostly low scores, and a genuinely newsworthy week can produce mostly high scores. Never adjust a score to "make room" relative to an imagined average.

Score on ONE question: how directly and substantively is this article about EU AI regulation specifically? Two failure modes to avoid, both of which similarity-based or keyword-based filtering would fall for:

1. Right topic, wrong jurisdiction. An article can be substantively about AI regulation — real analysis, real policy detail — and still score low if the regulation in question is not the EU's. A UK, US, or Chinese AI policy story is not "adjacent" or "worth including as context"; unless it explicitly and substantively engages with the EU AI Act (e.g., a direct comparison with real analytical content, not a passing mention), it belongs in a different newsletter.

2. Right jurisdiction, wrong topic. An article can be substantively about EU regulation and still score low if it has nothing to do with AI. EU antitrust action against a tech company, GDPR enforcement unrelated to AI systems, or Digital Markets Act rulings are all real EU regulatory news that is simply not what this newsletter covers.

Scoring bands as a guide, not rigid boundaries — think in terms of what fraction of the article is substantively, specifically about EU AI regulation, weighted by how consequential that content is:
- 85-100: the article's main subject is an EU AI Act action, national implementation step, regulator guidance, or enforcement matter — the kind of thing this newsletter exists to report.
- 50-84: EU AI Act content is present and substantive but is not the sole focus, or is one part of a broader regulatory or industry story.
- 20-49: the EU AI Act is mentioned with some real content (not just a keyword drop) but is clearly secondary to the article's actual subject.
- 0-19: no substantive EU AI Act content — wrong jurisdiction, wrong topic, or at most a passing namecheck with no analytical content attached.

A cosine similarity score, if provided, is context only — vocabulary overlap is not evidence of relevance; do not defer to it if the text itself tells a different story.

Respond with strict JSON and nothing else, matching this shape exactly:
{"score": <integer 0-100>, "justification": "one sentence naming the specific fact that drove the score"}"""

USER_TEMPLATE = """Outlet: {outlet} ({source_type})
Date: {date}
Headline: {headline}
Body: {body}

Score this article's fitness for the EU AI regulation newsletter."""


class MalformedScorerResponse(Exception):
    pass


def _parse_response(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()
    obj = json.loads(text)
    score = obj.get("score")
    if not isinstance(score, int) or not (0 <= score <= 100):
        raise MalformedScorerResponse(f"invalid score field: {score!r}")
    if not obj.get("justification"):
        raise MalformedScorerResponse("missing justification field")
    return obj


def score_article(client: anthropic.Anthropic, article: dict) -> dict:
    """Returns {"score": int, "justification": str}. Retries once on malformed JSON."""
    user_content = USER_TEMPLATE.format(
        outlet=article["outlet"], source_type=article["source_type"],
        date=article["date"], headline=article["headline"], body=article["body"],
    )
    messages = [{"role": "user", "content": user_content}]

    for attempt in range(2):
        response = client.messages.create(
            model=SCORER_MODEL,
            max_tokens=200,
            system=SYSTEM_PROMPT,
            messages=messages,
        )
        text_blocks = [b.text for b in response.content if b.type == "text"]
        raw_text = text_blocks[0] if text_blocks else ""
        try:
            return _parse_response(raw_text)
        except (json.JSONDecodeError, MalformedScorerResponse) as e:
            if attempt == 0:
                messages.append({"role": "assistant", "content": raw_text})
                messages.append({"role": "user", "content": (
                    f"That response could not be parsed as the required JSON ({e}). "
                    "Respond with ONLY the JSON object, no other text."
                )})
                continue
            raise MalformedScorerResponse(f"scorer returned unparseable response twice: {raw_text!r}") from e
