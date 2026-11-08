# SMART MONEY RADAR

Polymarket top-wallet intelligence dashboard — **UNCLASSIFIED // EDUCATIONAL USE ONLY // NOT FINANCIAL ADVICE**.

## Quick start

Open the single-file product:

```bash
# Option A — just open the file
xdg-open /workspace/smart-money-radar/index.html

# Option B — tiny local server (if your browser blocks file://)
cd /workspace/smart-money-radar
python3 -m http.server 8765
# then visit http://127.0.0.1:8765/
```

## Rebuild analysis

```bash
cd /workspace/smart-money-radar
.venv/bin/python analyze.py
# then re-run the HTML embed builder (see repo history / rebuild script) or open data/analysis.json
```

## Data

Raw fetches live under `data/`. Manifest: `data/fetch_manifest.json`.

## Kelly formula

Interactive calculator uses:

`fullKellyStake = bankroll * (p - price) / (1 - price)`

Acceptance fixture: p=0.70, price=0.60, bankroll=$1000 → **$250.00**.
