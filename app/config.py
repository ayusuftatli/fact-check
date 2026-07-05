"""OpenRouter client configuration.

The app talks to models through OpenRouter's OpenAI-compatible API, so we use
the official `openai` SDK pointed at OpenRouter's base URL. The default model
is the latest Claude Sonnet; override with the OPENROUTER_MODEL env var
(e.g. "anthropic/claude-sonnet-latest" for the auto-updating alias).
"""

import os

from openai import AsyncOpenAI

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "anthropic/claude-sonnet-5"  # "sonnet latest"


def get_model() -> str:
    return os.environ.get("OPENROUTER_MODEL", DEFAULT_MODEL)


def make_client() -> AsyncOpenAI:
    # Use a placeholder if the key is unset so construction never raises here;
    # a missing/invalid key then surfaces as a 401 at request time, which the
    # pipeline catches and reports as an error event rather than crashing.
    return AsyncOpenAI(
        base_url=OPENROUTER_BASE_URL,
        api_key=os.environ.get("OPENROUTER_API_KEY") or "MISSING_OPENROUTER_API_KEY",
        default_headers={
            "HTTP-Referer": "http://localhost:8741",
            "X-Title": "Factual Hygiene",
        },
        timeout=180.0,
    )
