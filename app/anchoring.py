"""Map extracted claim spans back to character offsets in the original text.

Cascade: exact match -> typography-normalized match -> fuzzy match -> None.
The model is told to copy spans verbatim, but it sometimes "fixes" curly
quotes, dashes, or whitespace — the normalized pass catches that; the fuzzy
pass catches light paraphrase.
"""

import difflib

from app.models import MatchQuality, Span

_CHAR_MAP = {
    "‘": "'",  # left single quote
    "’": "'",  # right single quote
    "“": '"',  # left double quote
    "”": '"',  # right double quote
    "–": "-",  # en dash
    "—": "-",  # em dash
    "−": "-",  # minus sign
    " ": " ",  # nbsp -> treated as whitespace below
}

_FUZZY_MIN_COVERAGE = 0.7


def _normalize(text: str) -> tuple[str, list[int]]:
    """Return (normalized text, table mapping each normalized index -> original index).

    Normalization: map typographic chars to ASCII, casefold each char in a
    length-preserving way (char.lower(), keeping the original char if lowering
    changes its length), and collapse whitespace runs to a single space.
    """
    out: list[str] = []
    table: list[int] = []
    in_ws = False
    for i, ch in enumerate(text):
        ch = _CHAR_MAP.get(ch, ch)
        if ch.isspace():
            if not in_ws and out:  # collapse runs; drop leading whitespace
                out.append(" ")
                table.append(i)
            in_ws = True
            continue
        in_ws = False
        low = ch.lower()
        out.append(low if len(low) == 1 else ch)
        table.append(i)
    # drop a trailing space
    if out and out[-1] == " ":
        out.pop()
        table.pop()
    return "".join(out), table


def _overlaps(start: int, end: int, used: list[tuple[int, int]]) -> bool:
    return any(start < u_end and end > u_start for u_start, u_end in used)


def _find_non_overlapping(haystack: str, needle: str, used: list[tuple[int, int]]) -> int:
    """First occurrence of needle in haystack whose range doesn't overlap `used`."""
    pos = haystack.find(needle)
    while pos != -1:
        if not _overlaps(pos, pos + len(needle), used):
            return pos
        pos = haystack.find(needle, pos + 1)
    return -1


def anchor(source_text: str, document: str, used: list[tuple[int, int]]) -> Span | None:
    """Locate source_text in document, avoiding spans already in `used`.

    Returns a Span with match_quality, or None if the text can't be located.
    Does not mutate `used` — the caller records accepted spans.
    """
    source_text = source_text.strip()
    if not source_text:
        return None

    # 1. Exact
    pos = _find_non_overlapping(document, source_text, used)
    if pos != -1:
        return Span(start=pos, end=pos + len(source_text), match_quality=MatchQuality.exact)

    # 2. Normalized
    norm_doc, table = _normalize(document)
    norm_src, _ = _normalize(source_text)
    if norm_src:
        search_from = 0
        while True:
            npos = norm_doc.find(norm_src, search_from)
            if npos == -1:
                break
            start = table[npos]
            end = table[npos + len(norm_src) - 1] + 1
            if not _overlaps(start, end, used):
                return Span(start=start, end=end, match_quality=MatchQuality.normalized)
            search_from = npos + 1

    # 3. Fuzzy — longest common block between document and the claim text
    matcher = difflib.SequenceMatcher(None, document, source_text, autojunk=False)
    match = matcher.find_longest_match(0, len(document), 0, len(source_text))
    if match.size >= _FUZZY_MIN_COVERAGE * len(source_text) and match.size > 0:
        start, end = _expand_to_word_boundaries(document, match.a, match.a + match.size)
        if not _overlaps(start, end, used):
            return Span(start=start, end=end, match_quality=MatchQuality.fuzzy)

    return None


def _expand_to_word_boundaries(text: str, start: int, end: int) -> tuple[int, int]:
    while start > 0 and not text[start - 1].isspace() and not text[start].isspace():
        start -= 1
    while end < len(text) and not text[end - 1].isspace() and not text[end].isspace():
        end += 1
    return start, end
