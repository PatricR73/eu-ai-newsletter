"""
Summarizer: produces a house-style summary + analysis paragraph for a
single story that has already survived dedup and cleared the relevance
threshold. Standalone module, no n8n involved, mirroring llm_judge.py and
relevance_scorer.py so the prompt logic lives in exactly one place.
"""
import json
import os

import anthropic

SUMMARIZER_MODEL = os.environ.get("SUMMARIZER_MODEL", "claude-sonnet-5")

SYSTEM_PROMPT = """You write for a weekly newsletter read by compliance officers, in-house counsel, and policy staff who need to track EU AI regulation without reading primary sources themselves. House style:

- Plain, direct, factual. No hedging filler ("it remains to be seen", "only time will tell") and no marketing language ("game-changing", "landmark" used more than once a year).
- Lead with the concrete fact: who did what, when, under what legal basis. Save framing and context for after the fact is established.
- Assume the reader already knows what the EU AI Act is. Do not re-explain its basic structure (risk tiers, GPAI, etc.) unless the specific provision is the news.
- Write for someone who will act on this professionally: name the specific obligation, deadline, authority, or penalty where the source material gives you one. Vague summaries are worse than short ones.

Produce exactly two fields:

"summary": approximately 300 words, third person, reporting what happened. This is reportage, not opinion — stick to what the source material actually states. If the source includes a specific figure (a fine amount, a vote count, a deadline date), include it.

"analysis": one paragraph (3-5 sentences) of independent analysis: why this matters, what it signals about enforcement direction or regulatory trajectory, or what a compliance-focused reader should watch for next. This is where judgment and context belong — clearly distinguished from the factual summary, and grounded in the specific facts of this story rather than generic AI Act commentary that could be pasted onto any article.

Respond with strict JSON and nothing else, matching this shape exactly:
{"summary": "...", "analysis": "..."}"""

USER_TEMPLATE = """Outlet: {outlet} ({source_type})
Date: {date}
Headline: {headline}
Body: {body}

Write the summary and analysis for this story."""


class MalformedSummaryResponse(Exception):
    pass


def _parse_response(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()
    obj = json.loads(text)
    if not obj.get("summary"):
        raise MalformedSummaryResponse("missing summary field")
    if not obj.get("analysis"):
        raise MalformedSummaryResponse("missing analysis field")
    return obj


def summarize_article(client: anthropic.Anthropic, article: dict) -> dict:
    """Returns {"summary": str, "analysis": str}. Retries once on malformed JSON."""
    user_content = USER_TEMPLATE.format(
        outlet=article["outlet"], source_type=article["source_type"],
        date=article["date"], headline=article["headline"], body=article["body"],
    )
    messages = [{"role": "user", "content": user_content}]

    for attempt in range(2):
        response = client.messages.create(
            model=SUMMARIZER_MODEL,
            max_tokens=1500,
            system=SYSTEM_PROMPT,
            messages=messages,
        )
        text_blocks = [b.text for b in response.content if b.type == "text"]
        raw_text = text_blocks[0] if text_blocks else ""
        try:
            return _parse_response(raw_text)
        except (json.JSONDecodeError, MalformedSummaryResponse) as e:
            if attempt == 0:
                messages.append({"role": "assistant", "content": raw_text})
                messages.append({"role": "user", "content": (
                    f"That response could not be parsed as the required JSON ({e}). "
                    "Respond with ONLY the JSON object, no other text."
                )})
                continue
            raise MalformedSummaryResponse(f"summarizer returned unparseable response twice: {raw_text!r}") from e
