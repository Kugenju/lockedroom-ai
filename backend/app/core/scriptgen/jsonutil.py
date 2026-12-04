"""Defensive JSON extraction for LLM outputs (shared by all stages)."""

import json


def extract_json(text: str) -> dict | None:
    """Pull the first {...} block out of possibly prose-wrapped LLM output."""
    try:
        start, end = text.index("{"), text.rindex("}")
        data = json.loads(text[start : end + 1])
        return data if isinstance(data, dict) else None
    except (ValueError, json.JSONDecodeError, AttributeError):
        return None
