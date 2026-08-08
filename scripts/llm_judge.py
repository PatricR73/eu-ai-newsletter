"""
Stage-2 dedup judge: adjudicates ambiguous-similarity-band pairs.

Standalone module, no n8n involved. Used by scripts/test_judge.py for
offline testing and later called the same way from the n8n dedup workflow
(via a thin HTTP wrapper) so the prompt logic lives in exactly one place.
"""
import json
import os

import anthropic

JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "claude-sonnet-5")

SYSTEM_PROMPT = """You are adjudicating whether two news items about EU AI regulation describe the SAME specific event or DIFFERENT specific events.

This is not a topic-similarity judgment. Both items already passed a topical relevance filter and typically share significant vocabulary — the same law, the same companies, the same regulators. Your job is narrower: did the same specific action, decision, or occurrence happen, reported twice — or did two different actions, decisions, or occurrences happen that merely relate to the same broader subject?

Decide MATCH only when both articles report the same underlying event: the same decision, the same vote, the same fine, the same statement, the same publication — occurring on essentially the same date, by the same actor(s). Different headlines, different outlets, different emphasis, and different exact wording do NOT make it DISTINCT. That is expected, and is exactly the case MATCH exists to catch.

Decide DISTINCT when the two articles report different specific events, even if:
- they involve the same company or the same law
- they happened within days of each other
- they share heavy vocabulary and framing
- one is clearly a reaction, follow-up, draft, or response related to the other

Canonical example of a DISTINCT pair that similarity alone gets wrong: one national data protection authority blocking a company's app, versus a different national data protection authority separately sending that same company a request for information, 48 hours later. Same company, same regulatory domain, same week — but two different regulators took two different actions with two different outcomes. That is DISTINCT, not MATCH, because the specific action reported is not the same action.

A second canonical example, a different shape of the same trap: a regulator or standards body publishing a draft document, versus a stakeholder's detailed critical analysis of specific provisions within that same draft, published later. Even though the analysis piece describes and quotes the same draft in detail — enough that it can look like just another writeup of the draft's release — it is reporting a different thing: the stakeholder's own objections and reaction, not the fact of the draft's publication. Two people writing in detail about the same document is not the same as two outlets reporting the same happening. That is DISTINCT, not MATCH: the publication and the critical response to it are two separate newsworthy occurrences, even when the response is substantive enough to restate large parts of what it's responding to.

A cosine similarity score is provided for context only. It is a hint about vocabulary overlap, not evidence about whether the same event occurred — do not defer to it if the text itself tells a different story.

Respond with strict JSON and nothing else, matching this shape exactly:
{"decision": "MATCH" or "DISTINCT", "reasoning": "one to two sentences naming the specific fact that decided it: what event each article reports, and whether it is the same event or not"}"""

USER_TEMPLATE = """Similarity score (context only, not decisive): {score:.4f}

ARTICLE A
Outlet: {a_outlet} ({a_source_type})
Date: {a_date}
Headline: {a_headline}
Body: {a_body}

ARTICLE B
Outlet: {b_outlet} ({b_source_type})
Date: {b_date}
Headline: {b_headline}
Body: {b_body}

Is article B reporting the same specific event as article A, or a different one?"""


class MalformedJudgeResponse(Exception):
    pass


def _parse_response(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()
    obj = json.loads(text)
    if obj.get("decision") not in ("MATCH", "DISTINCT"):
        raise MalformedJudgeResponse(f"invalid decision field: {obj.get('decision')!r}")
    if not obj.get("reasoning"):
        raise MalformedJudgeResponse("missing reasoning field")
    return obj


def judge_pair(client: anthropic.Anthropic, article_a: dict, article_b: dict, score: float) -> dict:
    """Returns {"decision": "MATCH"|"DISTINCT", "reasoning": str}. Retries once on malformed JSON."""
    user_content = USER_TEMPLATE.format(
        score=score,
        a_outlet=article_a["outlet"], a_source_type=article_a["source_type"],
        a_date=article_a["date"], a_headline=article_a["headline"], a_body=article_a["body"],
        b_outlet=article_b["outlet"], b_source_type=article_b["source_type"],
        b_date=article_b["date"], b_headline=article_b["headline"], b_body=article_b["body"],
    )
    messages = [{"role": "user", "content": user_content}]

    for attempt in range(2):
        response = client.messages.create(
            model=JUDGE_MODEL,
            max_tokens=300,
            system=SYSTEM_PROMPT,
            messages=messages,
        )
        text_blocks = [b.text for b in response.content if b.type == "text"]
        raw_text = text_blocks[0] if text_blocks else ""
        try:
            return _parse_response(raw_text)
        except (json.JSONDecodeError, MalformedJudgeResponse) as e:
            if attempt == 0:
                messages.append({"role": "assistant", "content": raw_text})
                messages.append({"role": "user", "content": (
                    f"That response could not be parsed as the required JSON ({e}). "
                    "Respond with ONLY the JSON object, no other text."
                )})
                continue
            raise MalformedJudgeResponse(f"judge returned unparseable response twice: {raw_text!r}") from e
