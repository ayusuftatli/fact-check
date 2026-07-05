from app.anchoring import anchor
from app.models import MatchQuality

DOC = (
    "The Eiffel Tower, completed in 1899, remains Paris's most visited monument. "
    "When the Berlin Wall fell in 1989, Europe changed forever. "
    "It was a big year. It was a big year. "
    "As Mark Twain said, “Be the change you wish to see in the world.”"
)


def test_exact_match():
    span = anchor("The Eiffel Tower, completed in 1899", DOC, [])
    assert span is not None
    assert span.match_quality == MatchQuality.exact
    assert DOC[span.start : span.end] == "The Eiffel Tower, completed in 1899"


def test_duplicate_sentence_disambiguation():
    first = anchor("It was a big year.", DOC, [])
    assert first is not None and first.match_quality == MatchQuality.exact
    second = anchor("It was a big year.", DOC, [(first.start, first.end)])
    assert second is not None
    assert second.start > first.start
    assert DOC[second.start : second.end] == "It was a big year."


def test_normalized_curly_quotes():
    # model returns straight quotes; document has curly quotes
    span = anchor('"Be the change you wish to see in the world."', DOC, [])
    assert span is not None
    assert span.match_quality == MatchQuality.normalized
    assert DOC[span.start : span.end] == "“Be the change you wish to see in the world.”"


def test_normalized_whitespace_and_case():
    doc = "Einstein  won\nthe Nobel Prize."
    span = anchor("einstein won the nobel prize.", doc, [])
    assert span is not None
    assert span.match_quality == MatchQuality.normalized
    assert doc[span.start : span.end] == "Einstein  won\nthe Nobel Prize."


def test_fuzzy_partial():
    # model lightly paraphrases the tail of the sentence
    span = anchor(
        "When the Berlin Wall fell in 1989, Europe transformed",
        DOC,
        [],
    )
    assert span is not None
    assert span.match_quality in (MatchQuality.fuzzy, MatchQuality.normalized)
    assert "Berlin Wall fell in 1989" in DOC[span.start : span.end]


def test_total_miss():
    assert anchor("The moon is made of cheese entirely", DOC, []) is None


def test_empty_source():
    assert anchor("   ", DOC, []) is None
