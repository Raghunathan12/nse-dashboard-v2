# NSE Screener + OI Tracker (Single-File Dashboard)

Everything in **one file** — `app.py` — with two tabs inside the app
itself (not separate pages), so there's no `pages/` folder to get
wrong on GitHub.

## Tabs
1. **📊 Stock Screener** — Nifty 500 universe (fetched live from NSE
   each run, cached 6 hours), with technical/fundamental/price-action
   condition toggles in the sidebar
2. **🎯 OI Tracker** — highest Call OI strike (resistance) and highest
   Put OI strike (support) for an index or F&O stock, with a red alert
   banner the moment price actually crosses either level

## Setup — new GitHub repo (this is a clean slate)

1. Create a **new** GitHub repo (e.g. `nse-dashboard-v2`), Public
2. Upload just these 2 files to the repo root:
   - `app.py`
   - `requirements.txt`
3. On [share.streamlit.io](https://share.streamlit.io):
   - New app → select the new repo → branch `main` → main file path
     `app.py` → Deploy

That's it — one file, one requirements file, no folder structure to
mess up.

## Notes

- **Nifty 500 fetch:** pulled live from NSE's index-constituents
  endpoint on each run (cached 6h). If NSE blocks/rate-limits that
  request, it silently falls back to a small Nifty 50 list so the app
  never breaks — you'll just see fewer stocks screened until the next
  successful fetch.
- **Screener data:** Yahoo Finance, delayed ~15-20 min, not live ticks.
- **OI data:** NSE's public option-chain endpoint — free, no key, but
  can occasionally rate-limit. If you see a fetch error on the OI tab,
  wait a bit and it usually recovers.
- **For true live ticks (either tab):** swap the relevant fetch
  function for a broker WebSocket call (Zerodha Kite Connect, Upstox,
  AngelOne, Fyers). The screener's fetch function is marked with
  `# === LIVE FEED HOOK ===` to show exactly where.
- **Custom stock list:** in the Screener sidebar, switch from "Nifty
  500 (live)" to "Upload my own CSV" and provide a CSV with a `Symbol`
  column.

## Disclaimer

Research/screening tool, not investment advice. Verify signals
independently before trading.
