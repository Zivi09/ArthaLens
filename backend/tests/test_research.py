"""Tests for Requirement 1: Research ingestion (filings, prices, news, sentiment, caching)."""

from __future__ import annotations

from app.models import SourceTier
from app.services import nse_feed


def test_supported_stocks_universe():
    assert len(nse_feed.SUPPORTED_STOCKS) >= 8
    for ticker, meta in nse_feed.SUPPORTED_STOCKS.items():
        assert ticker.endswith(".NS")
        assert meta["company_name"]
        assert meta["sector"]


def test_fetch_stock_snapshot_and_ttl_cache():
    snap1, hit1 = nse_feed.fetch_stock_snapshot("RELIANCE.NS", force_refresh=True)
    assert snap1.ticker == "RELIANCE.NS"
    assert snap1.currency == "INR"
    assert snap1.current_price > 0
    assert snap1.volatility_30d_ann > 0
    assert hit1 == 0

    snap2, hit2 = nse_feed.fetch_stock_snapshot("RELIANCE.NS", force_refresh=False)
    assert snap2.ticker == snap1.ticker
    assert snap2.current_price == snap1.current_price
    assert hit2 == 1


def test_fetch_company_documents_covers_filings_prices_news_and_passages():
    snap, _ = nse_feed.fetch_stock_snapshot("TCS.NS", force_refresh=False)
    docs = nse_feed.fetch_company_documents("TCS.NS", snap)
    tiers = {doc.source_tier for doc in docs}

    assert SourceTier.OFFICIAL_FILING in tiers
    assert SourceTier.MARKET_DATA in tiers
    assert SourceTier.TIER1_NEWS in tiers
    assert all(len(doc.passages) >= 1 for doc in docs)
    for doc in docs:
        for p in doc.passages:
            assert p.doc_id == doc.doc_id
            assert p.text in doc.content


def test_search_stocks_matches_company_name_and_custom_nse_ticker():
    sbi_hits = nse_feed.search_stocks("State Bank")
    assert any(item["ticker"] == "SBIN.NS" for item in sbi_hits)

    zomato_hits = nse_feed.search_stocks("Zomato")
    assert any(item["ticker"] == "ETERNAL.NS" for item in zomato_hits)

    custom_hits = nse_feed.search_stocks("DMART")
    assert any(item["ticker"] == "DMART.NS" for item in custom_hits)
