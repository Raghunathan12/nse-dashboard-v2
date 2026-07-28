"""
NSE Screener + Max OI Tracker — Single-File Dashboard
=======================================================
Run locally with:  streamlit run app.py

Everything lives in ONE file (no `pages/` folder needed) to avoid
GitHub/Streamlit multi-page structure issues. Two tabs:
  1. Stock Screener  — Nifty 500 universe, technical/fundamental/
     price-action conditions
  2. OI Tracker       — max Call OI (resistance) / max Put OI
     (support) for an index or F&O stock, with cross-alerts

DATA SOURCES
------------
- Screener: yfinance (free, delayed ~15-20 min)
- OI Tracker: NSE public option-chain JSON endpoint (free, but can
  rate-limit scripted requests occasionally)
- Nifty 500 list: fetched live from NSE's index-constituents endpoint
  each run (cached 6 hours), with a small built-in fallback list if
  that fetch fails for any reason.

For genuinely live tick-by-tick data, swap `fetch_quotes()` for a
broker WebSocket feed (Kite Connect / Upstox / AngelOne / Fyers) —
marked below with `# === LIVE FEED HOOK ===`.
"""

import time
import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="NSE Screener + OI Tracker", layout="wide")

NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "application/json, text/plain, */*",
}

INDEX_SYMBOLS = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"]

# Small fallback list used only if the live Nifty 500 fetch fails
FALLBACK_NIFTY50 = [
    "RELIANCE","TCS","HDFCBANK","ICICIBANK","INFY","HINDUNILVR","ITC",
    "SBIN","BHARTIARTL","LT","KOTAKBANK","AXISBANK","BAJFINANCE",
    "ASIANPAINT","MARUTI","SUNPHARMA","TITAN","ULTRACEMCO","WIPRO",
    "NESTLEIND","ADANIENT","ADANIPORTS","POWERGRID","NTPC","M&M",
    "TATASTEEL","TATAMOTORS","JSWSTEEL","HCLTECH","TECHM","INDUSINDBK",
    "GRASIM","CIPLA","DRREDDY","DIVISLAB","BAJAJFINSV","HDFCLIFE",
    "SBILIFE","BRITANNIA","EICHERMOT","HEROMOTOCO","BPCL","COALINDIA",
    "ONGC","UPL","SHRIRAMFIN","APOLLOHOSP","TATACONSUM","LTIM",
    "BAJAJ-AUTO","MARICO",
]


def get_nse_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(NSE_HEADERS)
    s.get("https://www.nseindia.com", timeout=5)
    return s


@st.cache_data(ttl=6 * 60 * 60, show_spinner=False)
def fetch_nifty500_symbols() -> list[str]:
    """Fetches current Nifty 500 constituents live from NSE. Falls back
    to a small hardcoded list if the request fails for any reason."""
    try:
        session = get_nse_session()
        url = "https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%20500"
        resp = session.get(url, timeout=8)
        resp.raise_for_status()
        data = resp.json()
        symbols = [row["symbol"] for row in data["data"] if row["symbol"] != "NIFTY 500"]
        if len(symbols) > 50:
            return sorted(set(symbols))
        raise ValueError("Unexpected response size")
    except Exception:
        return FALLBACK_NIFTY50


# ----------------------------------------------------------------
# Screener data fetching
# ----------------------------------------------------------------
@st.cache_data(ttl=30, show_spinner=False)
def fetch_quotes(symbols: list[str]) -> pd.DataFrame:
    """
    # === LIVE FEED HOOK ===
    Replace this function's body with a broker WebSocket call for
    true live ticks. Keep the same output columns.
    """
    rows = []
    batch_size = 100  # yfinance chokes on very large multi-ticker requests
    for i in range(0, len(symbols), batch_size):
        batch = symbols[i:i + batch_size]
        tickers_str = " ".join(f"{s}.NS" for s in batch)
        try:
            data = yf.download(
                tickers=tickers_str, period="1y", interval="1d",
                group_by="ticker", progress=False, threads=True,
            )
        except Exception:
            continue

        for sym in batch:
            try:
                df = data[f"{sym}.NS"].dropna() if len(batch) > 1 else data.dropna()
                if df.empty or len(df) < 60:
                    continue

                close, vol = df["Close"], df["Volume"]
                last_price, prev_close = close.iloc[-1], close.iloc[-2]
                pct_change = (last_price - prev_close) / prev_close * 100

                delta = close.diff()
                gain = delta.clip(lower=0).rolling(14).mean()
                loss = (-delta.clip(upper=0)).rolling(14).mean()
                rs = gain / loss.replace(0, np.nan)
                rsi_val = (100 - (100 / (1 + rs))).iloc[-1]

                ma50 = close.rolling(50).mean().iloc[-1]
                ma200 = close.rolling(200).mean().iloc[-1] if len(close) >= 200 else np.nan

                avg_vol20 = vol.rolling(20).mean().iloc[-1]
                vol_ratio = vol.iloc[-1] / avg_vol20 if avg_vol20 else np.nan

                high52, low52 = close.max(), close.min()
                pct_from_high = (last_price - high52) / high52 * 100
                pct_from_low = (last_price - low52) / low52 * 100

                try:
                    pe = yf.Ticker(f"{sym}.NS").info.get("trailingPE", np.nan)
                    market_cap = yf.Ticker(f"{sym}.NS").info.get("marketCap", np.nan)
                except Exception:
                    pe, market_cap = np.nan, np.nan

                rows.append({
                    "Symbol": sym, "Price": round(last_price, 2), "% Chg": round(pct_change, 2),
                    "RSI(14)": round(rsi_val, 1) if pd.notna(rsi_val) else np.nan,
                    "50DMA": round(ma50, 2) if pd.notna(ma50) else np.nan,
                    "200DMA": round(ma200, 2) if pd.notna(ma200) else np.nan,
                    "Above50DMA": bool(last_price > ma50) if pd.notna(ma50) else None,
                    "GoldenCross": bool(ma50 > ma200) if pd.notna(ma200) else None,
                    "VolRatio": round(vol_ratio, 2) if pd.notna(vol_ratio) else np.nan,
                    "%FromHigh52": round(pct_from_high, 2), "%FromLow52": round(pct_from_low, 2),
                    "PE": round(pe, 1) if isinstance(pe, (int, float)) else np.nan,
                    "MarketCapCr": round(market_cap / 1e7, 0) if isinstance(market_cap, (int, float)) else np.nan,
                })
            except Exception:
                continue
    return pd.DataFrame(rows)


# ----------------------------------------------------------------
# OI Tracker data fetching
# ----------------------------------------------------------------
@st.cache_data(ttl=20, show_spinner=False)
def fetch_option_chain(symbol: str, is_index: bool) -> dict:
    session = get_nse_session()
    session.get("https://www.nseindia.com/option-chain", timeout=5)
    endpoint = (
        f"https://www.nseindia.com/api/option-chain-indices?symbol={symbol}"
        if is_index else
        f"https://www.nseindia.com/api/option-chain-equities?symbol={symbol}"
    )
    resp = session.get(endpoint, timeout=8)
    resp.raise_for_status()
    return resp.json()


def parse_option_chain(raw: dict) -> tuple[pd.DataFrame, float]:
    records = raw["records"]["data"]
    underlying = raw["records"]["underlyingValue"]
    rows = []
    for r in records:
        rows.append({
            "Strike": r.get("strikePrice"),
            "CE_OI": r.get("CE", {}).get("openInterest", 0),
            "PE_OI": r.get("PE", {}).get("openInterest", 0),
            "CE_LTP": r.get("CE", {}).get("lastPrice"),
            "PE_LTP": r.get("PE", {}).get("lastPrice"),
        })
    return pd.DataFrame(rows).sort_values("Strike").reset_index(drop=True), underlying


# ==================================================================
# TABS
# ==================================================================
tab1, tab2 = st.tabs(["📊 Stock Screener", "🎯 OI Tracker"])

# ------------------------------------------------------------------
# TAB 1: Screener
# ------------------------------------------------------------------
with tab1:
    st.title("📊 NSE Stock Screener — Nifty 500")
    st.caption("Data: Yahoo Finance (delayed ~15-20 min). Universe: live Nifty 500 list from NSE.")

    with st.sidebar:
        st.header("Screener: Universe")
        universe_choice = st.radio("Stock universe", ["Nifty 500 (live)", "Upload my own CSV"])
        if universe_choice == "Upload my own CSV":
            uploaded = st.file_uploader("CSV with column 'Symbol'", type=["csv"])
            symbols = (
                pd.read_csv(uploaded)["Symbol"].str.upper().str.replace(".NS", "", regex=False).tolist()
                if uploaded else FALLBACK_NIFTY50
            )
        else:
            symbols = fetch_nifty500_symbols()
        st.caption(f"Screening {len(symbols)} stocks")

        st.header("Screener: Refresh")
        refresh_secs = st.slider("Auto-refresh (sec)", 30, 180, 60, step=10, key="scr_refresh")
        st.caption("Nifty 500 = more API calls; a longer refresh avoids rate-limit issues.")

        st.header("Technical Conditions")
        use_rsi = st.checkbox("RSI filter", value=True)
        rsi_min, rsi_max = st.slider("RSI range", 0, 100, (0, 30)) if use_rsi else (0, 100)
        use_ma = st.checkbox("Above 50DMA", value=False)
        use_golden = st.checkbox("Golden Cross (50>200 DMA)", value=False)
        use_vol = st.checkbox("Volume spike filter", value=False)
        vol_mult = st.slider("Volume ≥ X× 20-day avg", 1.0, 5.0, 2.0, step=0.5) if use_vol else None

        st.header("Price Action")
        use_near_high = st.checkbox("Near 52-week high", value=False)
        near_high_pct = st.slider("Within % of 52w high", 0, 20, 5) if use_near_high else None
        use_near_low = st.checkbox("Near 52-week low", value=False)
        near_low_pct = st.slider("Within % of 52w low", 0, 20, 5) if use_near_low else None

        st.header("Fundamental Conditions")
        use_pe = st.checkbox("P/E range filter", value=False)
        pe_min, pe_max = st.slider("P/E range", 0, 150, (0, 40)) if use_pe else (None, None)
        use_mcap = st.checkbox("Min market cap (₹ Cr)", value=False)
        mcap_min = st.number_input("Min market cap (₹ Cr)", value=50000, step=5000) if use_mcap else None

    with st.spinner(f"Fetching quotes for {len(symbols)} stocks... this can take a bit for Nifty 500"):
        df = fetch_quotes(symbols)

    if df.empty:
        st.warning("No data returned — try again in a moment (NSE/Yahoo rate limits can cause this).")
    else:
        filtered = df.copy()
        if use_rsi: filtered = filtered[(filtered["RSI(14)"] >= rsi_min) & (filtered["RSI(14)"] <= rsi_max)]
        if use_ma: filtered = filtered[filtered["Above50DMA"] == True]
        if use_golden: filtered = filtered[filtered["GoldenCross"] == True]
        if use_vol: filtered = filtered[filtered["VolRatio"] >= vol_mult]
        if use_near_high: filtered = filtered[filtered["%FromHigh52"] >= -near_high_pct]
        if use_near_low: filtered = filtered[filtered["%FromLow52"] <= near_low_pct]
        if use_pe: filtered = filtered[(filtered["PE"] >= pe_min) & (filtered["PE"] <= pe_max)]
        if use_mcap: filtered = filtered[filtered["MarketCapCr"] >= mcap_min]

        st.subheader(f"✅ {len(filtered)} of {len(df)} screened stocks match your conditions")
        st.dataframe(filtered.sort_values("% Chg", ascending=False), use_container_width=True, hide_index=True)

        with st.expander("Show full universe (unfiltered)"):
            st.dataframe(df, use_container_width=True, hide_index=True)

        st.download_button("Download matches as CSV", filtered.to_csv(index=False).encode(),
                            "screener_matches.csv", "text/csv")

    st.caption(f"Last updated: {pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y-%m-%d %H:%M:%S IST')}")

# ------------------------------------------------------------------
# TAB 2: OI Tracker
# ------------------------------------------------------------------
with tab2:
    st.title("🎯 Max OI Support / Resistance Tracker")
    st.caption("Highest Call OI strike = resistance • Highest Put OI strike = support")

    c1, c2 = st.columns([1, 1])
    with c1:
        mode = st.radio("Instrument type", ["Index", "Stock (F&O)"], horizontal=True, key="oi_mode")
    with c2:
        if mode == "Index":
            symbol = st.selectbox("Select index", INDEX_SYMBOLS, key="oi_index_sym")
            is_index = True
        else:
            symbol = st.text_input("F&O stock symbol (e.g. RELIANCE, MARICO)", "RELIANCE", key="oi_stock_sym").upper()
            is_index = False

    oi_refresh_secs = st.slider("Auto-refresh (sec)", 15, 90, 20, key="oi_refresh")

    try:
        raw = fetch_option_chain(symbol, is_index)
        oc_df, spot = parse_option_chain(raw)

        max_ce_row = oc_df.loc[oc_df["CE_OI"].idxmax()]
        max_pe_row = oc_df.loc[oc_df["PE_OI"].idxmax()]
        resistance_strike, support_strike = max_ce_row["Strike"], max_pe_row["Strike"]

        state_key = f"last_spot_{symbol}"
        prev_spot = st.session_state.get(state_key, spot)
        crossed_res = (prev_spot <= resistance_strike < spot) or (prev_spot >= resistance_strike > spot)
        crossed_sup = (prev_spot >= support_strike > spot) or (prev_spot <= support_strike < spot)
        st.session_state[state_key] = spot

        m1, m2, m3 = st.columns(3)
        m1.metric("Spot / LTP", f"{spot:,.2f}")
        m2.metric("Resistance (Max Call OI)", f"{resistance_strike:,.0f}", delta=f"{spot - resistance_strike:+.2f}")
        m3.metric("Support (Max Put OI)", f"{support_strike:,.0f}", delta=f"{spot - support_strike:+.2f}")

        if crossed_res:
            st.error(f"🚨 ALERT: {symbol} just crossed the max-Call-OI resistance at {resistance_strike:,.0f}!")
        if crossed_sup:
            st.error(f"🚨 ALERT: {symbol} just crossed the max-Put-OI support at {support_strike:,.0f}!")
        if not crossed_res and not crossed_sup:
            if spot > resistance_strike:
                st.success(f"Trading ABOVE resistance ({resistance_strike:,.0f}).")
            elif spot < support_strike:
                st.warning(f"Trading BELOW support ({support_strike:,.0f}).")
            else:
                st.info(f"Trading between support ({support_strike:,.0f}) and resistance ({resistance_strike:,.0f}).")

        with st.expander("Full option chain OI table"):
            st.dataframe(
                oc_df.style.highlight_max(subset=["CE_OI"], color="#ffcccc")
                            .highlight_max(subset=["PE_OI"], color="#ccffcc"),
                use_container_width=True, hide_index=True,
            )
        st.bar_chart(oc_df.set_index("Strike")[["CE_OI", "PE_OI"]])
        st.caption(f"Last updated: {pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y-%m-%d %H:%M:%S IST')}")

    except Exception as e:
        st.error(
            f"Couldn't fetch option chain for {symbol}: {e}\n\n"
            "NSE sometimes rate-limits scripted requests — wait a moment and it should recover."
        )

# ----------------------------------------------------------------
# Single shared auto-refresh loop for the whole app
# ----------------------------------------------------------------
time.sleep(min(st.session_state.get("scr_refresh", 60), st.session_state.get("oi_refresh", 20)))
st.rerun()
