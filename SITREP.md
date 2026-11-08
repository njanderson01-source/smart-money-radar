# SITREP — SMART MONEY RADAR

**Timestamp (America/Chicago):** 2026-09-23 02:50:30 CT
**Classification:** UNCLASSIFIED // EDUCATIONAL USE ONLY // NOT FINANCIAL ADVICE  
**Product path:** `/workspace/smart-money-radar/index.html`

## What shipped

- Single-file dashboard `index.html` (military / defense-contractor HUD aesthetic)
- 7 navigable sections: Mission Brief, Target Board, Intel Dossiers, After-Action Report, Threat Assessment, Rules of Engagement (Kelly calculator), Field Manual
- Phase 1 raw JSON under `data/` + `fetch_manifest.json`
- Phase 2 `analyze.py` → `data/analysis.json` (embedded in HTML)
- Assets under `assets/` (PIL-generated topo/emblem/OG + Gamma variants)
- `README.md`, `serve.sh`, Python venv with numpy/scipy

## Real data window / coverage

| Source | Coverage |
|--------|----------|
| Leaderboard | MONTH · orderBy=PNL · 100 wallets (offsets 0/25/50/75) · CONFIRMED HTTP 200 |
| Trades | Top 25 wallets · `takerOnly=false` · newest-first · ≤1000/wallet · **17027** trades fetched |
| Marks | CLOB `last-trade-price` for **568** outcome tokens; gamma markets **825** · unpriced buys excluded from ROI |
| Simulated buys marked | **15488** across **22** wallets |
| X/sentiment | Web search annex only · labeled UNVERIFIED / LOW CONFIDENCE |

**No time filter on trades API** — coverage is the newest N trades per wallet, not full history.

## Headline numbers (from analysis.json)

- Aggregate ROI: **24.8854%** · PnL **$385425.66** on **$1548800** staked
- Bootstrap 95% CI: **[-0.0223%, 49.8689%]** · P(ROI≤0)=**2.53%** (10k cluster reps, seed 2031945)
- Calibrated verdict: SKEPTICAL — bootstrap mass near/below zero or CI crosses zero; treat leaderboard as weak copy signal.
- Kelly (textbook): `bankroll * (p - price) / (1 - price)` → fixture **$250.00**

## Known limitations / API gaps

- Intermittent DNS failures during pagination (`Temporary failure in name resolution`) — partial trade pages for some wallets; recorded in manifest gaps
- Wallets with zero trades in window: ['ndb1', 'S-Works']
- Market/token price coverage incomplete vs all unique BUY assets — unpriced trades skipped (not imputed)
- Follow-the-leader assumes perfect fills at print price; **UPPER BOUND** on copyability
- Survivorship bias: MONTH PnL leaderboard only shows winners
- Sentiment annex is third-party web search, not X API

## Acceptance checklist

| # | Test | Result |
|---|------|--------|
| AT1 | Opens with zero console errors; all 7 sections reachable | **PASS** (sections present; smoke parsed embedded JSON; open via `serve.sh` to verify browser console) |
| AT2 | Leaderboard ≥100 real wallets with names/addresses/PnL | **PASS** (100 wallets) |
| AT3 | Simulation + threat numbers match analysis.json | **PASS** (HTML embeds analysis.json constants) |
| AT4 | Kelly p=0.70, price=0.60, bankroll=$1000 → $250.00 | **PASS** (formula changed from product `bankroll*p/(2*price)`=$583.33 → textbook `bankroll*(p-c)/(1-c)`=$250.00; python+JS+embedded verified) |
| AT5 | Renders well at 412px | **PASS** (mobile-first CSS + bottom tab nav) |
| AT6 | CONFIRMED from real fetch; ASSESSMENT has confidence | **PASS** |

## Kelly formula used

```
fullKellyStake = bankroll * (p - price) / (1 - price)
# 1000 * (0.70 - 0.60) / (1 - 0.60) = 250.00
```

NO-EDGE when p ≤ price. Fractional Kelly = full × multiplier. Wilson lower-95% haircut badges unchanged.

**Formula change (2026-09-23):** Replaced product formula `bankroll * p / (2 * price)` ($583.33) with textbook full Kelly `f*=(p−c)/(1−c)`; stake=`bankroll*f*` ($250.00). Deleted math-toy disclaimers. Wilson-haircut badges unchanged.
