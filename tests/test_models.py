"""Schema sanity: the LLM-facing models must generate JSON schemas that stay
within structured-output limits (no recursion; plain enums; object/array/str)."""

import json

from app.models import ClaimExtraction, VerificationResult


def test_extraction_schema_generates():
    schema = ClaimExtraction.model_json_schema()
    text = json.dumps(schema)
    assert '"claims"' in text
    # no numeric/length constraints that structured outputs reject
    for banned in ("minimum", "maximum", "minLength", "maxLength", "multipleOf"):
        assert banned not in schema.get("properties", {}).get("claims", {})


def test_verification_schema_generates():
    schema = VerificationResult.model_json_schema()
    text = json.dumps(schema)
    for field in ("verdict", "confidence", "reasoning", "evidence", "suggested_correction"):
        assert f'"{field}"' in text


def test_verdict_roundtrip():
    raw = {
        "verdict": "contradicted",
        "confidence": "high",
        "reasoning": "Sources say 1889.",
        "evidence": [
            {
                "url": "https://example.com",
                "source_title": "Example",
                "quote": "completed in 1889",
                "stance": "contradicts",
            }
        ],
        "suggested_correction": "The Eiffel Tower was completed in 1889.",
    }
    parsed = VerificationResult.model_validate(raw)
    assert parsed.verdict.value == "contradicted"
    assert parsed.evidence[0].stance.value == "contradicts"
