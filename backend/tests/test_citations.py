"""Tests for Requirement 4: Programmatic citation verification and hallucination rejection."""

from __future__ import annotations

from app.models import Citation, CitedClaim
from app.services import citations, debate_engine, manipulation, nse_feed


def test_all_debate_and_forecast_claims_pass_verbatim_citation_audit():
    snap, _ = nse_feed.fetch_stock_snapshot("ICICIBANK.NS", force_refresh=False)
    docs = nse_feed.fetch_company_documents("ICICIBANK.NS", snap)
    trusted_docs, quarantined = manipulation.evaluate_documents(docs, [])

    turns, forecast, _, _, _ = debate_engine.run_multi_agent_debate(
        ticker="ICICIBANK.NS",
        snapshot=snap,
        trusted_docs=trusted_docs,
        quarantined_signals=quarantined,
        timeframe_weeks=4,
    )

    all_claims = [c for t in turns for c in t.thesis_points] + list(forecast.key_drivers)
    quarantined_ids = {q.doc_id for q in quarantined}
    audited, audit = citations.audit_claims(
        all_claims, trusted_docs, quarantined_ids=quarantined_ids
    )

    assert audit.total_claims >= 6
    assert audit.rejected_claims == 0
    assert audit.verified_claims == audit.total_claims
    assert audit.citation_accuracy_pct == 100.0
    for claim in audited:
        assert claim.verification_status == "VERIFIED"
        assert len(claim.citations) >= 1
        assert all(cit.verified_in_corpus for cit in claim.citations)


def test_citation_verifier_rejects_unsourced_and_quarantined_claims():
    snap, _ = nse_feed.fetch_stock_snapshot("RELIANCE.NS", force_refresh=False)
    docs = nse_feed.fetch_company_documents("RELIANCE.NS", snap)
    trusted_docs, quarantined = manipulation.evaluate_documents(docs, [])
    quarantined_ids = {q.doc_id for q in quarantined}

    unsourced = CitedClaim(
        claim_id="hallucinated-1",
        text="Company secretly doubled cash reserves yesterday.",
        citations=[],
    )
    fake_quote = CitedClaim(
        claim_id="hallucinated-2",
        text="Fabricated passage claim.",
        citations=[
            Citation(
                doc_id=trusted_docs[0].doc_id,
                passage_id=trusted_docs[0].passages[0].passage_id,
                source_title=trusted_docs[0].title,
                source_url=trusted_docs[0].url,
                passage_quote="THIS EXACT QUOTE DOES NOT EXIST IN ANY FILING",
                verified_in_corpus=False,
            )
        ],
    )
    quarantined_ref = CitedClaim(
        claim_id="quarantined-1",
        text="Citing a blocked rumour.",
        citations=[
            Citation(
                doc_id=next(iter(quarantined_ids)),
                passage_id="rumour-p1",
                source_title="WhatsApp Rumour",
                source_url="user://rumour",
                passage_quote="Fake quote",
                verified_in_corpus=False,
            )
        ],
    )

    checked, audit = citations.audit_claims(
        [unsourced, fake_quote, quarantined_ref],
        trusted_docs,
        quarantined_ids=quarantined_ids,
    )

    assert checked[0].verification_status == "REJECTED_UNSOURCED"
    assert checked[1].verification_status == "REJECTED_UNSOURCED"
    assert checked[2].verification_status == "REJECTED_QUARANTINED"
    assert audit.verified_claims == 0
    assert audit.rejected_claims == 3
    assert audit.citation_accuracy_pct == 0.0


def test_citation_verifier_rejects_invented_numbers_even_with_valid_quote():
    snap, _ = nse_feed.fetch_stock_snapshot("RELIANCE.NS", force_refresh=False)
    docs = nse_feed.fetch_company_documents("RELIANCE.NS", snap)
    trusted_docs, _ = manipulation.evaluate_documents(docs, [])
    doc = trusted_docs[0]
    passage = doc.passages[0]

    invented_num_claim = CitedClaim(
        claim_id="hallucinated-num-1",
        text="Operating margin surged by 98.76% in Q4.",
        citations=[citations.make_citation(doc, passage)],
    )
    checked = citations.verify_claim(invented_num_claim, trusted_docs)
    assert checked.verification_status == "REJECTED_UNSOURCED"
