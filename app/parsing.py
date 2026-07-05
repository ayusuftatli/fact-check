"""Lenient JSON extraction for model responses.

Models sometimes wrap JSON in prose or ```json code fences. We locate the
outermost object (first '{' to last '}') and parse that.
"""

import json


def extract_json(text: str) -> dict:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("no JSON object found in model response")
    return json.loads(text[start : end + 1])
