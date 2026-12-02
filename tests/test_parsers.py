"""Parser checks against real statements (kept out of git).

Run:  SAMPLE_STATEMENT=kotak_corporate.pdf SAMPLE_SOLITAIRE=kotak_solitaire.pdf pytest -q
Each test is skipped when its sample file is not given.
"""
import os

import pytest

from app.parsers.registry import parse_pdf

CORP = os.environ.get("SAMPLE_STATEMENT")
SOLI = os.environ.get("SAMPLE_SOLITAIRE")


def _reconciles(st):
    debits = sum(r.amount for r in st.rows if r.txn_type in ("purchase", "fee"))
    credits = sum(r.amount for r in st.rows if r.txn_type == "refund")
    return round(debits - credits, 2) == st.purchases_total


@pytest.mark.skipif(not CORP, reason="SAMPLE_STATEMENT not set")
def test_kotak_corporate():
    st = parse_pdf(CORP)
    assert st.card_type == "Corporate Credit Card"
    assert st.card_last4 and st.rows and _reconciles(st)


@pytest.mark.skipif(not SOLI, reason="SAMPLE_SOLITAIRE not set")
def test_kotak_solitaire():
    st = parse_pdf(SOLI)
    assert st.card_type == "Solitaire Business Credit Card"
    assert st.card_last4 and st.card_holder and st.statement_date
    assert _reconciles(st), (st.purchases_total, len(st.rows))
    # wrapped lines are merged, EMI labels removed, foreign amounts pulled out
    assert not any("EMI" in r.raw_description or "USD" in r.raw_description for r in st.rows)
    assert any(r.fx_currency == "USD" for r in st.rows)
    assert any(r.txn_type == "payment" for r in st.rows)
