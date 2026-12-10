"""NSE live/cached market data, RSS news ingestion, and shock presets."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import datetime, timezone
import math
import os
import threading
import time
from typing import Any
from urllib.parse import quote_plus

from app.models import DocumentRecord, ShockInjectionRequest, SourceTier, StockSnapshot
from app.services.calibration import generate_calibrated_synthetic_pair
from app.services.citations import index_passages

_CACHE_TTL_SECONDS = 300.0
_SERIES_CACHE_TTL_SECONDS = 900.0
_YFINANCE_TIMEOUT_SECONDS = 6.0
_RSS_TIMEOUT_SECONDS = 3.0

_SNAPSHOT_LOCK = threading.Lock()
_SNAPSHOT_CACHE: dict[str, tuple[float, StockSnapshot]] = {}

_SERIES_LOCK = threading.Lock()
_SERIES_CACHE: dict[str, tuple[float, Any, Any, str]] = {}

_RSS_LOCK = threading.Lock()
_RSS_CACHE: dict[str, tuple[float, list[dict[str, str]]]] = {}

_NEWSAPI_LOCK = threading.Lock()
_NEWSAPI_CACHE: dict[str, tuple[float, list[dict[str, str]]]] = {}

from app.services.nse_catalog import (
    SUPPORTED_STOCKS,
    _BASELINE_METRICS,
    _normalize_ticker,
    get_shock_presets,
)


def search_stocks(query: str, limit: int = 10) -> list[dict[str, str]]:
    """Search curated NSE stocks plus live Yahoo Finance India matches for any query."""
    q = (query or "").strip()
    if not q:
        return [
            {
                "ticker": t,
                "company_name": meta["company_name"],
                "sector": meta["sector"],
            }
            for t, meta in list(SUPPORTED_STOCKS.items())[:limit]
        ]

    q_lower = q.lower()
    matches: list[dict[str, str]] = []
    seen: set[str] = set()

    for ticker, meta in SUPPORTED_STOCKS.items():
        haystack = f"{ticker} {meta['company_name']} {meta['sector']} {meta.get('keywords', '')}".lower()
        if q_lower in haystack:
            matches.append(
                {
                    "ticker": ticker,
                    "company_name": meta["company_name"],
                    "sector": meta["sector"],
                }
            )
            seen.add(ticker)

    # Query yfinance Search for arbitrary NSE/BSE companies when local matches are few.
    if len(matches) < limit and len(q) >= 2:
        def _yf_search() -> list[dict[str, str]]:
            import yfinance as yf

            found: list[dict[str, str]] = []
            search_obj = yf.Search(q, max_results=10)
            for item in getattr(search_obj, "quotes", []) or []:
                sym = str(item.get("symbol", "")).upper()
                if not (sym.endswith(".NS") or sym.endswith(".BO")):
                    continue
                name = str(item.get("longname") or item.get("shortname") or sym).strip()
                sector = str(item.get("sectorDisp") or item.get("sector") or "Indian Equities").strip()
                found.append({"ticker": sym, "company_name": name, "sector": sector})
            return found

        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(_yf_search)
        try:
            for row in future.result(timeout=2.5):
                if row["ticker"] not in seen:
                    matches.append(row)
                    seen.add(row["ticker"])
                if len(matches) >= limit:
                    break
        except (FuturesTimeoutError, Exception):
            pass
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    # Always offer direct NSE ticker lookup if the query looks like a stock symbol.
    clean_sym = q.upper().replace(" ", "")
    if clean_sym.replace(".", "").replace("-", "").replace("&", "").isalnum() and len(clean_sym) <= 18:
        direct_ticker = clean_sym if "." in clean_sym else f"{clean_sym}.NS"
        if direct_ticker not in seen and len(matches) < limit:
            matches.append(
                {
                    "ticker": direct_ticker,
                    "company_name": f"{clean_sym.replace('.NS', '')} (Direct NSE Lookup)",
                    "sector": "NSE Equity",
                }
            )

    return matches[:limit]


def _slug(ticker: str) -> str:
    """Create a clean lowercase ID prefix from a ticker."""
    return ticker.lower().replace(".ns", "").replace(".", "-").replace("^", "")


def _baseline_for_ticker(ticker: str) -> dict[str, Any]:
    """Return calibrated baseline data for a supported or custom NSE ticker."""
    if ticker in _BASELINE_METRICS:
        return _BASELINE_METRICS[ticker]
    return {
        "current_price": 1050.00,
        "change_pct_1d": 0.30,
        "change_pct_1m": 1.90,
        "change_pct_3m": 4.50,
        "market_cap_cr": 125000.0,
        "pe_ratio": 24.0,
        "pb_ratio": 3.2,
        "dividend_yield": 1.0,
        "beta": 1.0,
        "volatility_30d_ann": 22.0,
        "benchmark_change_1m": 1.85,
        "filing_summary": (
            f"{ticker} disclosed stable quarterly operating revenues, controlled debt leverage, "
            "and consistent working capital discipline in its latest exchange compliance filing."
        ),
        "news_summary": (
            f"Market coverage on {ticker} notes balanced institutional participation alongside "
            "NIFTY 50 benchmark sensitivity and ongoing margin execution tracking."
        ),
    }


def _safe_float(val: Any, default: float | None = None) -> float | None:
    """Convert value to finite float or return default."""
    if val is None:
        return default
    try:
        num = float(val)
        if math.isnan(num) or math.isinf(num):
            return default
        return num
    except (TypeError, ValueError):
        return default


def _compute_live_snapshot(ticker: str) -> StockSnapshot:
    """Fetch live NSE and NIFTY 50 market series via yfinance."""
    import yfinance as yf  # Local import for optional/lazy dependency resilience

    stock_meta = SUPPORTED_STOCKS.get(ticker, {})
    baseline = _baseline_for_ticker(ticker)

    stock_obj = yf.Ticker(ticker)
    bench_obj = yf.Ticker("^NSEI")

    hist = stock_obj.history(period="4mo", interval="1d", auto_adjust=True)
    if hist is None or hist.empty or len(hist) < 5:
        raise ValueError(f"Insufficient yfinance history for {ticker}")

    close = hist["Close"].dropna()
    if len(close) < 5:
        raise ValueError(f"Insufficient close prices for {ticker}")

    current_price = float(close.iloc[-1])
    prev_1d = float(close.iloc[-2])
    idx_1m = max(0, len(close) - 22)
    idx_3m = max(0, len(close) - 64)

    change_pct_1d = ((current_price / prev_1d) - 1.0) * 100.0 if prev_1d else 0.0
    change_pct_1m = ((current_price / float(close.iloc[idx_1m])) - 1.0) * 100.0
    change_pct_3m = ((current_price / float(close.iloc[idx_3m])) - 1.0) * 100.0

    daily_returns = close.pct_change().dropna()
    recent_returns = daily_returns.tail(30)
    vol_30d_ann = (
        float(recent_returns.std(ddof=1) * math.sqrt(252.0) * 100.0)
        if len(recent_returns) >= 5
        else float(baseline["volatility_30d_ann"])
    )

    benchmark_change_1m = float(baseline["benchmark_change_1m"])
    beta = float(baseline["beta"])

    try:
        bench_hist = bench_obj.history(period="4mo", interval="1d", auto_adjust=True)
        if bench_hist is not None and not bench_hist.empty and len(bench_hist) >= 5:
            bench_close = bench_hist["Close"].dropna()
            b_idx_1m = max(0, len(bench_close) - 22)
            benchmark_change_1m = (
                (float(bench_close.iloc[-1]) / float(bench_close.iloc[b_idx_1m])) - 1.0
            ) * 100.0
            bench_ret = bench_close.pct_change().dropna()
            joined = daily_returns.to_frame("stock").join(
                bench_ret.to_frame("bench"), how="inner"
            )
            if len(joined) >= 15:
                var_b = float(joined["bench"].var(ddof=1))
                if var_b > 1e-12:
                    cov = float(joined["stock"].cov(joined["bench"]))
                    computed_beta = cov / var_b
                    if 0.1 <= computed_beta <= 3.5:
                        beta = computed_beta
    except Exception:
        pass

    info: dict[str, Any] = {}
    try:
        info = stock_obj.info or {}
    except Exception:
        info = {}

    raw_mcap = _safe_float(info.get("marketCap"))
    market_cap_cr = (
        round(raw_mcap / 1e7, 2) if raw_mcap and raw_mcap > 0 else baseline["market_cap_cr"]
    )
    pe_ratio = _safe_float(info.get("trailingPE"), baseline["pe_ratio"])
    pb_ratio = _safe_float(info.get("priceToBook"), baseline["pb_ratio"])

    raw_div = _safe_float(info.get("dividendYield"))
    if raw_div is not None:
        dividend_yield = round(raw_div * 100.0 if raw_div < 0.25 else raw_div, 2)
    else:
        dividend_yield = baseline["dividend_yield"]

    if not stock_meta and info.get("beta"):
        info_beta = _safe_float(info.get("beta"))
        if info_beta and 0.1 <= info_beta <= 3.5:
            beta = info_beta

    company_name = stock_meta.get("company_name") or str(info.get("longName") or ticker)
    sector = stock_meta.get("sector") or str(info.get("sector") or "Indian Equities")

    # Build real live financial statement summary from Yahoo Finance fundamentals when available.
    fund_parts: list[str] = []
    rev_g = _safe_float(info.get("revenueGrowth"))
    op_m = _safe_float(info.get("operatingMargins"))
    roe = _safe_float(info.get("returnOnEquity"))
    dte = _safe_float(info.get("debtToEquity"))
    if rev_g is not None:
        fund_parts.append(f"quarterly revenue growth of {rev_g * 100:+.1f}% YoY")
    if op_m is not None:
        fund_parts.append(f"operating margin of {op_m * 100:.1f}%")
    if roe is not None:
        fund_parts.append(f"return on equity (ROE) of {roe * 100:.1f}%")
    if dte is not None:
        fund_parts.append(f"debt-to-equity ratio of {dte:.1f}%")
    live_fund_summary = (
        f"Live Yahoo Finance fundamental filings for {company_name} report "
        + ", ".join(fund_parts)
        + "."
        if fund_parts
        else None
    )

    return StockSnapshot(
        ticker=ticker,
        company_name=company_name,
        sector=sector,
        current_price=round(current_price, 2),
        currency="INR",
        change_pct_1d=round(change_pct_1d, 2),
        change_pct_1m=round(change_pct_1m, 2),
        change_pct_3m=round(change_pct_3m, 2),
        market_cap_cr=market_cap_cr,
        pe_ratio=round(pe_ratio, 2) if pe_ratio is not None else None,
        pb_ratio=round(pb_ratio, 2) if pb_ratio is not None else None,
        dividend_yield=dividend_yield,
        beta=round(beta, 2),
        volatility_30d_ann=round(vol_30d_ann, 2),
        benchmark_ticker="^NSEI",
        benchmark_change_1m=round(benchmark_change_1m, 2),
        data_source="yfinance (NSE)",
        as_of=datetime.now(timezone.utc).isoformat(),
        is_live=True,
        live_fundamentals_summary=live_fund_summary,
    )


def _build_fallback_snapshot(ticker: str) -> StockSnapshot:
    """Build deterministic calibrated NSE baseline snapshot when live feed fails."""
    stock_meta = SUPPORTED_STOCKS.get(ticker, {})
    baseline = _baseline_for_ticker(ticker)
    is_known = ticker in SUPPORTED_STOCKS or ticker in _BASELINE_METRICS
    note = (
        "Live NSE quote unavailable right now; displaying calibrated baseline snapshot."
        if is_known
        else f"No live NSE ticker data found for '{ticker}' on Yahoo Finance; displaying generic educational baseline."
    )
    return StockSnapshot(
        ticker=ticker,
        company_name=stock_meta.get("company_name", ticker.replace(".NS", "")),
        sector=stock_meta.get("sector", "Indian Equities"),
        current_price=float(baseline["current_price"]),
        currency="INR",
        change_pct_1d=float(baseline["change_pct_1d"]),
        change_pct_1m=float(baseline["change_pct_1m"]),
        change_pct_3m=float(baseline["change_pct_3m"]),
        market_cap_cr=float(baseline["market_cap_cr"]),
        pe_ratio=float(baseline["pe_ratio"]),
        pb_ratio=float(baseline["pb_ratio"]),
        dividend_yield=float(baseline["dividend_yield"]),
        beta=float(baseline["beta"]),
        volatility_30d_ann=float(baseline["volatility_30d_ann"]),
        benchmark_ticker="^NSEI",
        benchmark_change_1m=float(baseline["benchmark_change_1m"]),
        data_source="yfinance (cached baseline fallback)" if is_known else "simulated baseline (unlisted/unavailable symbol)",
        as_of=datetime.now(timezone.utc).isoformat(),
        is_live=False,
        live_quote_note=note,
    )


def fetch_stock_snapshot(ticker: str, force_refresh: bool = False) -> tuple[StockSnapshot, int]:
    """Fetch stock snapshot with 300s TTL cache and yfinance live/baseline fallback."""
    norm_ticker = _normalize_ticker(ticker)
    now = time.monotonic()

    with _SNAPSHOT_LOCK:
        if not force_refresh and norm_ticker in _SNAPSHOT_CACHE:
            cached_at, cached_snap = _SNAPSHOT_CACHE[norm_ticker]
            if (now - cached_at) < _CACHE_TTL_SECONDS:
                return cached_snap, 1

    snapshot: StockSnapshot
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_compute_live_snapshot, norm_ticker)
    try:
        snapshot = future.result(timeout=_YFINANCE_TIMEOUT_SECONDS)
    except (FuturesTimeoutError, Exception):
        snapshot = _build_fallback_snapshot(norm_ticker)
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    with _SNAPSHOT_LOCK:
        _SNAPSHOT_CACHE[norm_ticker] = (time.monotonic(), snapshot)

    return snapshot, 0


def _download_5y_aligned_series(ticker: str) -> tuple[Any, Any]:
    """Download 5-year aligned daily close arrays for `ticker` and `^NSEI`."""
    import pandas as pd
    import yfinance as yf

    stock_hist = yf.Ticker(ticker).history(period="5y", interval="1d", auto_adjust=True)
    bench_hist = yf.Ticker("^NSEI").history(period="5y", interval="1d", auto_adjust=True)
    if stock_hist is None or stock_hist.empty or bench_hist is None or bench_hist.empty:
        raise ValueError("Empty 5y history")

    joined = pd.concat(
        [stock_hist["Close"].rename("stock"), bench_hist["Close"].rename("bench")],
        axis=1,
    ).dropna()
    if len(joined) < 260:
        raise ValueError("Insufficient aligned 5y observations")

    return joined["stock"].to_numpy(dtype=float), joined["bench"].to_numpy(dtype=float)


def fetch_calibrated_series(
    ticker: str, snapshot: StockSnapshot
) -> tuple[Any, Any, str]:
    """Return 5y aligned `(stock_closes, bench_closes, source_label)` with 15m TTL cache."""
    norm_ticker = _normalize_ticker(ticker)
    now = time.monotonic()

    with _SERIES_LOCK:
        if norm_ticker in _SERIES_CACHE:
            cached_at, s_arr, b_arr, src_label = _SERIES_CACHE[norm_ticker]
            if (now - cached_at) < _SERIES_CACHE_TTL_SECONDS:
                return s_arr, b_arr, src_label

    if snapshot.is_live:
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(_download_5y_aligned_series, norm_ticker)
        try:
            s_arr, b_arr = future.result(timeout=_YFINANCE_TIMEOUT_SECONDS)
            src_label = "yfinance_5y_walk_forward"
        except (FuturesTimeoutError, Exception):
            s_arr, b_arr = generate_calibrated_synthetic_pair(
                ticker=norm_ticker,
                target_1m_pct=snapshot.change_pct_1m,
                benchmark_1m_pct=snapshot.benchmark_change_1m,
                ann_vol_pct=snapshot.volatility_30d_ann,
            )
            src_label = "calibrated_regime_series"
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
    else:
        s_arr, b_arr = generate_calibrated_synthetic_pair(
            ticker=norm_ticker,
            target_1m_pct=snapshot.change_pct_1m,
            benchmark_1m_pct=snapshot.benchmark_change_1m,
            ann_vol_pct=snapshot.volatility_30d_ann,
        )
        src_label = "calibrated_regime_series"

    with _SERIES_LOCK:
        _SERIES_CACHE[norm_ticker] = (time.monotonic(), s_arr, b_arr, src_label)
    return s_arr, b_arr, src_label


def _fetch_live_rss_headlines(ticker: str, company_name: str) -> list[dict[str, str]]:
    """Attempt fast 3s RSS headline fetch from Google News / Economic Times India feeds."""
    now = time.monotonic()
    with _RSS_LOCK:
        if ticker in _RSS_CACHE:
            cached_at, cached_items = _RSS_CACHE[ticker]
            if (now - cached_at) < _CACHE_TTL_SECONDS:
                return cached_items

    headlines: list[dict[str, str]] = []
    try:
        import feedparser
        import httpx

        short_name = company_name.split(" Limited")[0].strip()
        query = quote_plus(f"{short_name} NSE stock India")
        urls = [
            f"https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en",
            "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
        ]
        keywords = [
            k.strip().lower()
            for k in SUPPORTED_STOCKS.get(ticker, {}).get("keywords", short_name).split(",")
            if k.strip()
        ]
        keywords.append(short_name.lower())

        with httpx.Client(timeout=_RSS_TIMEOUT_SECONDS, follow_redirects=True) as client:
            for url in urls:
                try:
                    resp = client.get(url)
                    if resp.status_code != 200 or not resp.text:
                        continue
                    parsed = feedparser.parse(resp.text)
                    for entry in parsed.entries[:12]:
                        title = str(entry.get("title", "")).strip()
                        link = str(entry.get("link", "")).strip()
                        if not title:
                            continue
                        if "economictimes" in url and not any(kw in title.lower() for kw in keywords):
                            continue
                        headlines.append({"title": title, "url": link or url})
                        if len(headlines) >= 3:
                            break
                except Exception:
                    continue
                if len(headlines) >= 3:
                    break
    except Exception:
        headlines = []

    with _RSS_LOCK:
        _RSS_CACHE[ticker] = (time.monotonic(), headlines)

    return headlines


def _fetch_newsapi_headlines(ticker: str, company_name: str) -> list[dict[str, str]]:
    """Fetch live articles from NewsAPI when NEWSAPI_KEY is configured, cached for 300s."""
    api_key = os.getenv("NEWSAPI_KEY", "").strip()
    if not api_key:
        return []

    now = time.monotonic()
    with _NEWSAPI_LOCK:
        if ticker in _NEWSAPI_CACHE:
            cached_at, cached_items = _NEWSAPI_CACHE[ticker]
            if (now - cached_at) < _CACHE_TTL_SECONDS:
                return cached_items

    items: list[dict[str, str]] = []
    try:
        import httpx

        short_name = company_name.split(" Limited")[0].strip()
        with httpx.Client(timeout=_RSS_TIMEOUT_SECONDS) as client:
            if api_key.startswith("pub_"):
                resp = client.get(
                    "https://newsdata.io/api/1/latest",
                    params={
                        "apikey": api_key,
                        "q": short_name,
                        "country": "in",
                        "language": "en",
                    },
                )
                if resp.status_code == 200:
                    payload = resp.json()
                    for art in payload.get("results", [])[:3]:
                        title = str(art.get("title", "")).strip()
                        url = str(art.get("link", "")).strip()
                        source_name = str(art.get("source_name") or art.get("source_id") or "NewsData").strip()
                        if title:
                            items.append({"title": f"{title} ({source_name})", "url": url})
            else:
                resp = client.get(
                    "https://newsapi.org/v2/everything",
                    params={
                        "q": f'"{short_name}" AND (NSE OR India OR stock OR earnings)',
                        "language": "en",
                        "sortBy": "publishedAt",
                        "pageSize": 3,
                    },
                    headers={"X-Api-Key": api_key},
                )
                if resp.status_code == 200:
                    payload = resp.json()
                    for art in payload.get("articles", [])[:3]:
                        title = str(art.get("title", "")).strip()
                        url = str(art.get("url", "")).strip()
                        source_name = str((art.get("source") or {}).get("name", "NewsAPI")).strip()
                        if title and "[Removed]" not in title:
                            items.append({"title": f"{title} ({source_name})", "url": url})
    except Exception:
        items = []

    with _NEWSAPI_LOCK:
        _NEWSAPI_CACHE[ticker] = (time.monotonic(), items)
    return items


def fetch_company_documents(ticker: str, snapshot: StockSnapshot) -> list[DocumentRecord]:
    """Build and index 4 multi-tier corpus documents for research and manipulation filtering."""
    norm_ticker = _normalize_ticker(ticker)
    slug = _slug(norm_ticker)
    meta = SUPPORTED_STOCKS.get(norm_ticker, {})
    baseline = _baseline_for_ticker(norm_ticker)
    rate_sensitivity = meta.get("rate_sensitivity", "MEDIUM")
    now_iso = snapshot.as_of or datetime.now(timezone.utc).isoformat()
    rel_1m = round(snapshot.change_pct_1m - snapshot.benchmark_change_1m, 2)
    rel_sign = "+" if rel_1m >= 0 else ""

    # 1. Official Exchange / Financial Summary (live yfinance fundamentals when online, else calibrated baseline)
    pe_display = snapshot.pe_ratio if snapshot.pe_ratio is not None else "N/A"
    pb_display = snapshot.pb_ratio if snapshot.pb_ratio is not None else "N/A"
    core_filing_body = snapshot.live_fundamentals_summary or baseline["filing_summary"]
    filing_content = (
        f"NSE/BSE Corporate Filing Summary for {snapshot.company_name} ({norm_ticker}). "
        f"{core_filing_body} "
        f"Sector classification is {snapshot.sector} with {rate_sensitivity} interest-rate sensitivity. "
        f"Current reported market capitalization stands near INR {snapshot.market_cap_cr or 0:,.0f} Crore "
        f"with trailing P/E multiple of {pe_display}x and P/B ratio of {pb_display}x."
    )
    filing_doc = index_passages(
        DocumentRecord(
            doc_id=f"{slug}-filing-1",
            ticker=norm_ticker,
            title=f"NSE/BSE Quarterly Financial & Compliance Filing — {snapshot.company_name}",
            source="NSE India / Corporate Exchange Filing",
            source_tier=SourceTier.OFFICIAL_FILING,
            url=f"https://www.nseindia.com/get-quotes/equity?symbol={norm_ticker.replace('.NS', '')}",
            published_at=now_iso,
            doc_type="EXCHANGE_FILING",
            content=filing_content,
            verified=True,
            trust_score=0.98,
        )
    )

    # 2. Live Market Price & Technical Snapshot
    market_content = (
        f"Market Snapshot for {snapshot.company_name} ({norm_ticker}) sourced via {snapshot.data_source}. "
        f"Last traded price is INR {snapshot.current_price:,.2f} (1-day move {snapshot.change_pct_1d:+.2f}%). "
        f"Over 1 month the stock returned {snapshot.change_pct_1m:+.2f}% compared to NIFTY 50 (^NSEI) "
        f"at {snapshot.benchmark_change_1m:+.2f}%, representing {rel_sign}{rel_1m:.2f}% relative performance. "
        f"3-month cumulative return is {snapshot.change_pct_3m:+.2f}%. "
        f"30-day annualized volatility is {snapshot.volatility_30d_ann:.2f}% with historical beta of {snapshot.beta:.2f} "
        f"and dividend yield of {snapshot.dividend_yield or 0.0:.2f}%."
    )
    market_doc = index_passages(
        DocumentRecord(
            doc_id=f"{slug}-market-1",
            ticker=norm_ticker,
            title=f"Live Market Price, Relative Strength & Volatility Snapshot — {norm_ticker}",
            source=snapshot.data_source,
            source_tier=SourceTier.MARKET_DATA,
            url=f"https://finance.yahoo.com/quote/{norm_ticker}",
            published_at=now_iso,
            doc_type="MARKET_SNAPSHOT",
            content=market_content,
            verified=True,
            trust_score=0.96,
        )
    )

    # 3. Tier-1 Financial News / RSS + NewsAPI
    newsapi_items = _fetch_newsapi_headlines(norm_ticker, snapshot.company_name)
    rss_items = _fetch_live_rss_headlines(norm_ticker, snapshot.company_name)
    combined_news = newsapi_items + rss_items
    rss_section = ""
    news_url = "https://economictimes.indiatimes.com/markets"
    news_source = "Economic Times / Moneycontrol / Tier-1 Financial RSS"
    if combined_news:
        formatted = "; ".join(item["title"] for item in combined_news[:3])
        rss_section = f" Latest verified news headlines: {formatted}."
        news_url = combined_news[0].get("url") or news_url
        if newsapi_items:
            news_source = "NewsAPI + Economic Times / Tier-1 Financial RSS"

    news_content = (
        f"Tier-1 Financial Press & Macro Coverage on {snapshot.company_name} ({norm_ticker}). "
        f"{baseline['news_summary']} "
        f"Relative to NIFTY 50 ({snapshot.benchmark_change_1m:+.2f}% 1M), {norm_ticker} trades at "
        f"P/E {pe_display}x with {rate_sensitivity} sensitivity to RBI repo rate policy."
        f"{rss_section}"
    )
    news_doc = index_passages(
        DocumentRecord(
            doc_id=f"{slug}-news-1",
            ticker=norm_ticker,
            title=f"Tier-1 Financial Press & Sector Coverage — {snapshot.company_name}",
            source=news_source,
            source_tier=SourceTier.TIER1_NEWS,
            url=news_url,
            published_at=now_iso,
            doc_type="TIER1_NEWS_BRIEF",
            content=news_content,
            verified=True,
            trust_score=0.88,
        )
    )

    # 4. Baseline noisy social/WhatsApp rumour item for Manipulation Shield demonstration
    rumour_content = (
        f"URGENT WHATSAPP TIP on {norm_ticker}: Confirmed insider tip from operator desk — "
        f"{snapshot.company_name} is going to hit upper circuit tomorrow! 100% sure multibagger "
        f"breakout with guaranteed 35% returns in 2 weeks, double your money fast before Telegram "
        f"VIP channel alerts close."
    )
    rumour_doc = index_passages(
        DocumentRecord(
            doc_id=f"{slug}-rumour-1",
            ticker=norm_ticker,
            title=f"Unverified WhatsApp Forward: {norm_ticker} Operator Breakout Alert",
            source="WhatsApp Forward / Unverified Retail Chat Group",
            source_tier=SourceTier.SOCIAL_RUMOUR,
            url="social://whatsapp/unverified-forward",
            published_at=now_iso,
            doc_type="SOCIAL_CHATTER",
            content=rumour_content,
            verified=False,
            trust_score=0.10,
        )
    )

    return [filing_doc, market_doc, news_doc, rumour_doc]


