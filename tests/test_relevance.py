"""The relevance gate's pure parts (no models, no data)."""
from truthguard.evaluation.eval_relevance import fit, pick_threshold, prob
from truthguard.retrieval.relevance import words


def test_words_ignore_filler_and_plural_endings():
    assert words("What are the medical benefits offered?") >= {"medical", "benefit"}
    # Known limit: the light stemmer maps "allowances" to "allowanc" but "allowance" stays. It is applied to both sides, so a
    # plural question word does not match a singular topic word ending in "e". The gate was calibrated with this stemmer and
    # the test split was scored once, so it is left as is; fixing it means re-tuning on dev and a new held-out set.
    assert words("benefits") == words("benefit")


def _row(expected, cos, lex, ce):
    return dict(expected=expected, topic_cosine=cos, lexical=lex, ce=ce)


def test_model_separates_clear_cases_and_keeps_the_required_share():
    rows = [_row("CONSISTENT", 0.85 + i * 0.001, 0.5, 4.0) for i in range(60)]
    rows += [_row("OUT_OF_SCOPE", 0.55 + i * 0.002, 0.0, -3.0) for i in range(20)]
    m = fit(rows)
    cut = pick_threshold(m, rows)
    kept = sum(prob(m, r) >= cut for r in rows if r["expected"] == "CONSISTENT")
    rejected = sum(prob(m, r) < cut for r in rows if r["expected"] == "OUT_OF_SCOPE")
    assert kept >= 0.98 * 60
    assert rejected == 20


def test_missing_signals_do_not_crash():
    m = fit([_row("CONSISTENT", 0.9, 1.0, 5.0), _row("OUT_OF_SCOPE", 0.5, 0.0, -5.0)] * 5)
    assert 0.0 <= prob(m, dict(expected="x", topic_cosine=None, lexical=None, ce=None)) <= 1.0
