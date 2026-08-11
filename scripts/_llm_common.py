"""Shared helpers for the Anthropic-backed judge/scorer/summarizer modules.

Not a standalone tool — imported by llm_judge.py, relevance_scorer.py, and
summarizer.py, which otherwise each duplicated the same JSON-fence-stripping
and retry-once-on-malformed-response logic.
"""
import json


def strip_json_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()
    return text


def call_with_retry(client, model, system_prompt, user_content, max_tokens, parse_fn, exc_cls, label):
    """Calls the model and parses the reply with parse_fn, retrying once if parsing fails.

    parse_fn(text) -> dict; must raise json.JSONDecodeError or exc_cls on malformed output.
    """
    messages = [{"role": "user", "content": user_content}]

    for attempt in range(2):
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=messages,
        )
        text_blocks = [b.text for b in response.content if b.type == "text"]
        raw_text = text_blocks[0] if text_blocks else ""
        try:
            return parse_fn(raw_text)
        except (json.JSONDecodeError, exc_cls) as e:
            if attempt == 0:
                messages.append({"role": "assistant", "content": raw_text})
                messages.append({"role": "user", "content": (
                    f"That response could not be parsed as the required JSON ({e}). "
                    "Respond with ONLY the JSON object, no other text."
                )})
                continue
            raise exc_cls(f"{label} returned unparseable response twice: {raw_text!r}") from e
