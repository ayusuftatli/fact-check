"""On-disk verdict cache keyed by the atomic claim text.

Repeat runs while editing a draft skip re-verifying unchanged claims.
"""

import hashlib
import json
import time
from pathlib import Path

from app.models import VerificationResult

CACHE_DIR = Path(".cache/verdicts")
TTL_SECONDS = 7 * 24 * 3600


def _path(atomic_claim: str) -> Path:
    key = hashlib.sha256(atomic_claim.strip().lower().encode()).hexdigest()[:24]
    return CACHE_DIR / f"{key}.json"


def get(atomic_claim: str) -> VerificationResult | None:
    path = _path(atomic_claim)
    try:
        raw = json.loads(path.read_text())
        if time.time() - raw["saved_at"] > TTL_SECONDS:
            return None
        return VerificationResult.model_validate(raw["result"])
    except (OSError, ValueError, KeyError):
        return None


def put(atomic_claim: str, result: VerificationResult) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"saved_at": time.time(), "result": result.model_dump(mode="json")}
    _path(atomic_claim).write_text(json.dumps(payload))
