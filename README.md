# Smart Money Radar

A static HTML dashboard that shows a September 2026 snapshot of Polymarket’s monthly PnL leaderboard, a follow-the-leader simulation, and a threat assessment of whether that board is a usable copy signal.

**Not financial advice.** This is an educational recon tool, not a trading system. Figures are a frozen snapshot, not live prices or recommendations.

## Why I built it

I built this while learning AI evaluation and human-AI interaction: I wanted a real artifact where I could check whether an AI-produced market dashboard labeled confirmed numbers separately from assessments, and whether the caveats survived contact with the actual data.

## What it does

The page is a single `index.html` file with seven sections:

- **Mission brief** — headline counts, simulated ROI, bootstrap P(ROI ≤ 0), and a calibrated verdict on the leaderboard
- **Target board** — top 100 wallets by monthly PnL, with search, sort, and a PnL-by-rank chart
- **Intel dossiers** — trade-window profiles for the top 25 wallets, heuristic archetypes, and an unverified public-sentiment annex
- **After-action report** — $100 follow-the-leader simulation of BUY trades, with winners and losers
- **Threat assessment** — cluster bootstrap, mirror counterfactual, split-half persistence, slippage curve, market concentration, and a risk ledger with Kelly badges
- **Rules of engagement** — interactive Kelly calculator
- **Field manual** — pipeline notes, survivorship-bias warning, and a 5-point checklist

Data comes from public Polymarket APIs, stored under `data/`:

- Leaderboard: `https://data-api.polymarket.com/v1/leaderboard` (`timePeriod=MONTH`, `orderBy=PNL`)
- Trades: `https://data-api.polymarket.com/trades` (`takerOnly=false`, newest-first, up to 1,000 trades per top-25 wallet)
- Marks: CLOB last-trade prices and market outcome prices saved in `data/token_prices.json` and `data/market_prices.json`
- Sentiment annex: third-party web search notes, labeled unverified / low confidence

The snapshot in this repo was fetched on 2026-09-23. The dashboard **does not refresh**. Opening the page reads the analysis object embedded in `index.html`. There is no live polling and no browser call back to Polymarket.

`analyze.py` rebuilds `data/analysis.json` from the stored JSON. `rebuild_dashboard.py` writes that analysis back into `index.html`. This repo does not include a script that re-fetches Polymarket.

The published page is the 2026-09-23 snapshot. The price files currently in `data/` contain more entries than that snapshot analysis counted, so re-running `analyze.py` can change simulated totals.

Known snapshot limits: trade coverage is the newest N trades per wallet, not full history; unpriced buys are skipped; the simulation assumes a perfect fill at the printed price; the monthly PnL board is survivorship-biased.

The Kelly calculator heading describes textbook Kelly (`bankroll × (p − price) / (1 − price)`). The current page script still computes the displayed “product” stake as `bankroll × p / (2 × price)` and shows the textbook figure as a reference. Treat the calculator as a learning widget, not a sizing tool.

## Live demo

[https://smart-money-radar-deploy.vercel.app](https://smart-money-radar-deploy.vercel.app)

## How to run locally

The dashboard needs only a browser or a static file server:

```bash
python3 -m http.server 8765
```

Then open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). You can also run `./serve.sh`, which starts the same server.

To rebuild the analysis from the stored snapshot (optional):

```bash
python3 -m pip install -r requirements.txt
python3 analyze.py
python3 rebuild_dashboard.py
```

## Tech stack

- Static HTML, CSS, and JavaScript (`index.html`)
- Python 3 analysis (`analyze.py`) using NumPy and SciPy
- Snapshot JSON under `data/`
- Google Fonts: Black Ops One, IBM Plex Mono, Barlow

## Project status

Learning project / working MVP. The dashboard opens and renders the stored snapshot. It is not a live market product, and it does not place trades.

## Verification

There is no automated test suite. Checks that can be run from the repo root:

```bash
python3 -m http.server 8765
python3 analyze.py
python3 rebuild_dashboard.py
```

Observed on this hygiene pass: `python3 -m http.server 8765` served the local page (HTTP 200) with all seven sections; the live demo also returned HTTP 200. `python3 analyze.py` completed and wrote `data/analysis.json` (leaderboard wallets: 100; Kelly fixture: 250.0). That fresh run marked 15,678 buys, versus 15,488 in the published snapshot. `python3 rebuild_dashboard.py` re-embedded the restored snapshot analysis into `index.html`. There were 0 automated tests to run.

## How it was built

Built by NJ Anderson with Romeo3, an AI agent on the Grok Bot platform. NJ scoped, directed, tested, and reviewed the work.

## License

MIT. See [LICENSE](LICENSE).

The page loads Black Ops One, IBM Plex Mono, and Barlow from Google Fonts. Those fonts are not vendored in this repo; they remain under their own licenses from the font authors / Google Fonts.
