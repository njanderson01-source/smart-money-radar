#!/usr/bin/env python3
"""SMART MONEY RADAR — Phase 2 analysis. Seeded RNG. Real data only."""
from __future__ import annotations

import functools
import json
import math
import os
from collections import Counter, defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
from scipy import stats

CT = ZoneInfo("America/Chicago")
ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(DATA, "analysis.json")


def resolve_data_path(path: str) -> str:
    """Resolve a trades path from the summary/manifest against this repo."""
    if not path:
        return path
    if os.path.isabs(path):
        return os.path.join(DATA, os.path.basename(path))
    candidate = os.path.join(ROOT, path)
    if os.path.exists(candidate):
        return candidate
    return os.path.join(DATA, os.path.basename(path))


RNG = np.random.default_rng(2031945)  # reproducible
STAKE = 100.0
BUCKETS = [
    ("<0.10", 0.0, 0.10),
    ("0.10-0.30", 0.10, 0.30),
    ("0.30-0.50", 0.30, 0.50),
    ("0.50-0.70", 0.50, 0.70),
    ("0.70-0.90", 0.70, 0.90),
    (">0.90", 0.90, 1.01),
]


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


def bucket_price(p: float) -> str:
    for name, lo, hi in BUCKETS:
        if lo <= p < hi:
            return name
    return ">0.90"


def resolve_mark_price(trade: dict, prices: dict, token_prices: dict | None = None) -> tuple[float | None, str]:
    """Return (exit_price for the bought outcome, status). Prefer CLOB token last-trade-price."""
    token_prices = token_prices or {}
    asset = trade.get("asset")
    if asset and asset in token_prices:
        try:
            px = float(token_prices[asset]["price"])
            if px <= 0.02 or px >= 0.98:
                return px, "RESOLVED"
            return px, "MARK_TO_MARKET"
        except (TypeError, ValueError, KeyError):
            pass
    cid = trade.get("conditionId")
    oi = trade.get("outcomeIndex")
    if oi is None:
        return None, "NO_OUTCOME_INDEX"
    m = prices.get(cid)
    if not m:
        return None, "UNPRICED"
    op = m.get("outcomePrices")
    if not op or not isinstance(op, (list, tuple)):
        return None, "NO_OUTCOME_PRICES"
    try:
        oi = int(oi)
        if oi < 0 or oi >= len(op):
            return None, "OUTCOME_INDEX_OOB"
        px = float(op[oi])
        if m.get("closed") and (px <= 0.02 or px >= 0.98):
            return px, "RESOLVED"
        if px <= 0.02 or px >= 0.98:
            return px, "RESOLVED"
        return px, "MARK_TO_MARKET"
    except (TypeError, ValueError):
        return None, "PARSE_ERROR"


def classify_archetype(profile: dict) -> dict:
    n = profile["trade_count"]
    buys = profile["buy_count"]
    sells = profile["sell_count"]
    markets = profile["distinct_markets"]
    vol = profile["volume"]
    hist = profile["entry_histogram"]
    low_entry = hist.get("<0.10", 0) + hist.get("0.10-0.30", 0)
    high_entry = hist.get("0.70-0.90", 0) + hist.get(">0.90", 0)
    evidence = []
    conf = "LOW"
    arch = "macro bettor"

    if n == 0:
        return {"archetype": "unknown", "confidence": "LOW", "evidence": ["No trades in fetched window"]}

    trades_per_market = n / max(markets, 1)
    buy_ratio = buys / max(buys + sells, 1)

    if n >= 800 and trades_per_market >= 3 and markets >= 50:
        arch = "high-frequency bot"
        evidence.append(f"High trade count n={n} across {markets} markets (~{trades_per_market:.1f} trades/market)")
        conf = "MODERATE"
    elif vol >= 1_000_000 or profile.get("leaderboard_vol", 0) >= 1_000_000:
        arch = "whale"
        evidence.append(f"Large notional: trade-window volume≈{vol:,.0f}; LB vol={profile.get('leaderboard_vol', 0):,.0f}")
        conf = "MODERATE"
    elif low_entry / max(buys, 1) >= 0.45 and markets >= 20:
        arch = "macro bettor"
        evidence.append(f"Skew to longshot entries: {low_entry}/{buys} buys below 0.30")
        conf = "MODERATE"
    elif n >= 400 and trades_per_market >= 5:
        arch = "scalper"
        evidence.append(f"Dense activity: {n} trades, {markets} markets, ~{trades_per_market:.1f}/market")
        conf = "MODERATE"
    else:
        arch = "macro bettor"
        evidence.append(f"Default from mix: n={n}, markets={markets}, buy_ratio={buy_ratio:.2f}")
        conf = "LOW"

    if high_entry / max(buys, 1) >= 0.4:
        evidence.append(f"Often buys near-certainty: {high_entry}/{buys} entries ≥0.70")
    if buy_ratio >= 0.85:
        evidence.append(f"Buy-heavy flow ({buy_ratio:.0%} buys) — may accumulate rather than scalp")
    if n < 30:
        conf = "LOW"
        evidence.append("INSUFFICIENT N for strong archetype call")

    return {"archetype": arch, "confidence": conf, "evidence": evidence}


def wilson_lower(successes: int, n: int, z: float = 1.96) -> float:
    if n <= 0:
        return 0.0
    p = successes / n
    denom = 1 + z**2 / n
    center = p + z**2 / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2))
    return max(0.0, (center - margin) / denom)


def full_kelly_stake(p: float, price: float, bankroll: float) -> float:
    """Textbook binary Kelly stake for YES at price c: f*=(p-c)/(1-c); stake=bankroll*f*.
    Returns 0.0 when p <= price (NO-EDGE / HOLD).
    """
    if price <= 0 or price >= 1:
        return 0.0
    if p <= price:
        return 0.0
    return bankroll * (p - price) / (1 - price)




def simulate_wallet(trades: list, prices: dict, slippage: float = 0.0) -> dict:
    """Mirror BUY trades at $100 stake. Skip sells / unpriceable."""
    results = []
    skipped = Counter()
    market_pnl = defaultdict(float)

    for t in trades:
        if t.get("side") != "BUY":
            skipped["SELL_OR_OTHER"] += 1
            continue
        entry = float(t.get("price") or 0)
        if entry <= 0 or entry >= 1:
            skipped["BAD_ENTRY"] += 1
            continue
        entry_eff = min(0.99, entry + slippage)
        if entry_eff <= 0:
            skipped["BAD_ENTRY"] += 1
            continue
        exit_px, status = resolve_mark_price(t, prices)
        if exit_px is None:
            skipped[status] += 1
            continue
        # $100 spends buys shares = 100 / entry_eff; payout per share = exit_px
        shares = STAKE / entry_eff
        exit_value = shares * exit_px
        pnl = exit_value - STAKE
        roi = pnl / STAKE
        title = t.get("title") or t.get("slug") or t.get("conditionId")
        results.append({
            "pnl": pnl,
            "roi": roi,
            "entry": entry,
            "entry_eff": entry_eff,
            "exit": exit_px,
            "status": status,
            "conditionId": t.get("conditionId"),
            "title": title,
            "timestamp": t.get("timestamp"),
            "slug": t.get("slug"),
        })
        market_pnl[title] += pnl

    pnls = np.array([r["pnl"] for r in results], dtype=float) if results else np.array([])
    n = len(results)
    wins = int(np.sum(pnls > 0)) if n else 0
    losses = int(np.sum(pnls < 0)) if n else 0
    gross_profit = float(np.sum(pnls[pnls > 0])) if n else 0.0
    gross_loss = float(-np.sum(pnls[pnls < 0])) if n else 0.0
    total_pnl = float(np.sum(pnls)) if n else 0.0
    total_staked = n * STAKE
    roi = (total_pnl / total_staked) if total_staked else 0.0

    # losing streak
    longest_lose = 0
    cur = 0
    for p in pnls:
        if p < 0:
            cur += 1
            longest_lose = max(longest_lose, cur)
        else:
            cur = 0

    hit_rate = wins / n if n else 0.0
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (float("inf") if gross_profit > 0 else 0.0)
    expectancy = total_pnl / n if n else 0.0
    max_single_loss = float(np.min(pnls)) if n else 0.0

    # concentration top 5 markets by profit contribution (of positive markets)
    sorted_mkts = sorted(market_pnl.items(), key=lambda x: x[1], reverse=True)
    top5 = sorted_mkts[:5]
    top5_profit = sum(max(0.0, v) for _, v in top5)
    total_pos = sum(max(0.0, v) for _, v in sorted_mkts)
    conc = (top5_profit / total_pos) if total_pos > 0 else 0.0

    return {
        "n_simulated": n,
        "skipped": dict(skipped),
        "total_pnl": total_pnl,
        "total_staked": total_staked,
        "roi": roi,
        "hit_rate": hit_rate,
        "wins": wins,
        "losses": losses,
        "profit_factor": profit_factor if profit_factor != float("inf") else None,
        "profit_factor_infinite": profit_factor == float("inf"),
        "expectancy_per_100": expectancy,
        "max_single_loss": max_single_loss,
        "longest_losing_streak": longest_lose,
        "insufficient_n": n < 30,
        "top5_markets": [{"title": t, "pnl": v} for t, v in top5],
        "concentration_top5_share_of_positive": conc,
        "pnls": pnls.tolist(),
        "results_meta": [{"status": r["status"], "title": r["title"], "pnl": r["pnl"], "roi": r["roi"]} for r in results],
        "market_pnl": dict(sorted_mkts[:20]),
    }


def split_half_roi(pnls: list[float]) -> tuple[float, float]:
    if len(pnls) < 4:
        return float("nan"), float("nan")
    mid = len(pnls) // 2
    # trades are newest-first from API; H1=older half, H2=newer half after reversing chrono
    chrono = list(reversed(pnls))
    h1 = chrono[:mid]
    h2 = chrono[mid:]
    r1 = sum(h1) / (len(h1) * STAKE) if h1 else float("nan")
    r2 = sum(h2) / (len(h2) * STAKE) if h2 else float("nan")
    return r1, r2


def bootstrap_ci(wallet_pnls: list[np.ndarray], reps: int = 10000) -> dict:
    """Cluster bootstrap by wallet. Each wallet's pnl vector resampled as a unit."""
    valid = [np.asarray(w, dtype=float) for w in wallet_pnls if len(w) > 0]
    if not valid:
        return {"ci_low": None, "ci_high": None, "mean": None, "p_roi_le_0": None, "reps": reps}

    rois = np.zeros(reps)
    for i in range(reps):
        idx = RNG.integers(0, len(valid), size=len(valid))
        all_pnl = np.concatenate([valid[j] for j in idx])
        staked = len(all_pnl) * STAKE
        rois[i] = (all_pnl.sum() / staked) if staked else 0.0
    return {
        "ci_low": float(np.percentile(rois, 2.5)),
        "ci_high": float(np.percentile(rois, 97.5)),
        "mean": float(np.mean(rois)),
        "p_roi_le_0": float(np.mean(rois <= 0)),
        "reps": reps,
        "method": "cluster bootstrap by wallet, 10k reps, seed=2031945",
    }


def mirror_counterfactual(trades: list, prices: dict) -> dict:
    """Opposite side of every BUY: if we bought outcome oi at price c, counterfactual buys other outcome at ~1-c approximation using other outcome's mark... 
    Spec: mirror opposite side of every trade; paired comparison; sign test.
    For binary: opposite entry ≈ 1 - entry (complementary token approx), exit = 1 - exit_of_original.
    """
    pairs = []
    for t in trades:
        if t.get("side") != "BUY":
            continue
        entry = float(t.get("price") or 0)
        if entry <= 0 or entry >= 1:
            continue
        exit_px, status = resolve_mark_price(t, prices)
        if exit_px is None:
            continue
        # original
        shares = STAKE / entry
        pnl_orig = shares * exit_px - STAKE
        # opposite: buy other side at (1-entry), mark at (1-exit)
        opp_entry = max(0.01, min(0.99, 1.0 - entry))
        opp_exit = max(0.0, min(1.0, 1.0 - exit_px))
        pnl_opp = (STAKE / opp_entry) * opp_exit - STAKE
        pairs.append((pnl_orig, pnl_opp))

    if not pairs:
        return {"n": 0, "mean_orig": None, "mean_opp": None, "mean_diff": None, "sign_test_p": None}
    orig = np.array([a for a, b in pairs])
    opp = np.array([b for a, b in pairs])
    diff = orig - opp
    # sign test: H0 median(diff)=0
    pos = int(np.sum(diff > 0))
    neg = int(np.sum(diff < 0))
    n_nonzero = pos + neg
    if n_nonzero == 0:
        p = 1.0
    else:
        # two-sided binomial test
        p = float(stats.binomtest(pos, n_nonzero, 0.5, alternative="two-sided").pvalue)
    return {
        "n": len(pairs),
        "mean_orig_pnl": float(np.mean(orig)),
        "mean_opp_pnl": float(np.mean(opp)),
        "mean_diff_orig_minus_opp": float(np.mean(diff)),
        "orig_roi": float(np.sum(orig) / (len(pairs) * STAKE)),
        "opp_roi": float(np.sum(opp) / (len(pairs) * STAKE)),
        "sign_wins_orig": pos,
        "sign_wins_opp": neg,
        "sign_test_p": p,
        "method": "Opposite binary outcome approximated as entry=1-c, exit=1-mark; paired sign test on pnl_orig - pnl_opp",
    }


def main():
    leaderboard = load_json(os.path.join(DATA, "leaderboard_top100.json"), [])
    summary = load_json(os.path.join(DATA, "trades_summary.json"), [])
    prices = load_json(os.path.join(DATA, "market_prices.json"), {})
    token_prices = load_json(os.path.join(DATA, "token_prices.json"), {}) or {}
    sentiment = load_json(os.path.join(DATA, "x_sentiment_annex.json"), {})
    manifest = load_json(os.path.join(DATA, "fetch_manifest.json"), {})

    lb_by_wallet = {w["proxyWallet"].lower(): w for w in leaderboard}

    global resolve_mark_price
    resolve_mark_price = functools.partial(resolve_mark_price, token_prices=token_prices)


    profiles = []
    sim_by_wallet = []
    all_wallet_pnls = []
    aggregate_pnls = []
    all_trades_for_mirror = []
    market_profit_global = defaultdict(float)

    for s in summary:
        pw = s["proxyWallet"]
        path = resolve_data_path(s["path"])
        trades = load_json(path, [])
        buys = [t for t in trades if t.get("side") == "BUY"]
        sells = [t for t in trades if t.get("side") == "SELL"]
        vol = sum(float(t.get("size") or 0) * float(t.get("price") or 0) for t in trades)
        markets = set(t.get("conditionId") for t in trades if t.get("conditionId"))
        hist = Counter()
        for t in buys:
            hist[bucket_price(float(t.get("price") or 0))] += 1

        lb = lb_by_wallet.get(pw.lower(), {})
        profile = {
            "rank": s.get("rank") or lb.get("rank"),
            "proxyWallet": pw,
            "userName": s.get("userName") or lb.get("userName") or pw[:12],
            "leaderboard_pnl": lb.get("pnl"),
            "leaderboard_vol": lb.get("vol") or 0,
            "trade_count": len(trades),
            "buy_count": len(buys),
            "sell_count": len(sells),
            "buy_sell_ratio": (len(buys) / len(sells)) if sells else (999.0 if buys else 0),
            "buy_sell_ratio_display": f"{len(buys)}:{len(sells)}",
            "volume": vol,
            "distinct_markets": len(markets),
            "entry_histogram": {name: hist.get(name, 0) for name, _, _ in BUCKETS},
        }
        profile["archetype"] = classify_archetype(profile)
        profiles.append(profile)

        sim = simulate_wallet(trades, prices, slippage=0.0)
        sim_w = {
            "proxyWallet": pw,
            "userName": profile["userName"],
            "rank": profile["rank"],
            **{k: v for k, v in sim.items() if k not in ("pnls", "results_meta")},
            "insufficient_n_flag": "INSUFFICIENT N" if sim["insufficient_n"] else "OK",
        }
        # Kelly
        n = sim["n_simulated"]
        wins = sim["wins"]
        p_hat = sim["hit_rate"]
        p_cons = wilson_lower(wins, n) if n else 0.0
        # For binary Kelly textbook Kelly uses estimated edge vs average entry — report empirical
        # full Kelly fraction of bankroll for average entry price using p_hat
        avg_entry = None
        if n and sim.get("results_meta") is not None:
            # recompute avg entry from trades that simulated
            entries = []
            for t in trades:
                if t.get("side") != "BUY":
                    continue
                ex, st = resolve_mark_price(t, prices)
                if ex is None:
                    continue
                entries.append(float(t["price"]))
            avg_entry = float(np.mean(entries)) if entries else None
        full_f = None
        cons_f = None
        kelly_badge = "HOLD FIRE"
        if avg_entry and avg_entry < 1 and p_hat > avg_entry:
            # textbook f* = (p-c)/(1-c) for spending fraction on YES
            full_f = (p_hat - avg_entry) / (1 - avg_entry)
        if avg_entry and avg_entry < 1 and p_cons > avg_entry:
            cons_f = (p_cons - avg_entry) / (1 - avg_entry)
        if cons_f is not None and cons_f > 0.01:
            kelly_badge = "ENGAGE"
        elif cons_f is not None and cons_f > 0:
            kelly_badge = "HOLD FIRE"
        else:
            kelly_badge = "HOLD FIRE"
        sim_w["kelly"] = {
            "empirical_hit_rate": p_hat,
            "wilson_lower_95": p_cons,
            "avg_entry": avg_entry,
            "full_kelly_fraction": full_f,
            "conservative_kelly_fraction": cons_f,
            "badge": kelly_badge,
            "note": "HOLD FIRE if conservative Kelly ≤ 1% or no edge vs avg entry",
        }
        sim_by_wallet.append(sim_w)
        if sim["n_simulated"] > 0:
            all_wallet_pnls.append(np.array(sim["pnls"]))
            aggregate_pnls.extend(sim["pnls"])
            for title, pnl in sim["market_pnl"].items():
                market_profit_global[title] += pnl

        all_trades_for_mirror.extend(trades)

        # persistence
        h1, h2 = split_half_roi(sim["pnls"])
        sim_w["split_half_roi_h1"] = h1 if h1 == h1 else None
        sim_w["strip_half_roi_h2"] = h2 if h2 == h2 else None
        sim_w["split_half_roi_h2"] = h2 if h2 == h2 else None

    # Persistence Spearman across wallets
    h1s, h2s = [], []
    for w in sim_by_wallet:
        if w.get("split_half_roi_h1") is not None and w.get("split_half_roi_h2") is not None:
            if w["n_simulated"] >= 10:
                h1s.append(w["split_half_roi_h1"])
                h2s.append(w["split_half_roi_h2"])
    if len(h1s) >= 5:
        spearman_r, spearman_p = stats.spearmanr(h1s, h2s)
        spearman_r, spearman_p = float(spearman_r), float(spearman_p)
    else:
        spearman_r, spearman_p = None, None

    # Aggregate sim
    total_pnl = float(sum(aggregate_pnls))
    n_agg = len(aggregate_pnls)
    total_staked = n_agg * STAKE
    agg_roi = total_pnl / total_staked if total_staked else 0.0

    boot = bootstrap_ci(all_wallet_pnls, 10000)
    mirror = mirror_counterfactual(all_trades_for_mirror, prices)

    # Slippage curves
    slip_curve = []
    for slip in (0.0, 0.01, 0.02, 0.05):
        pnls = []
        for s in summary:
            trades = load_json(resolve_data_path(s["path"]), [])
            sim = simulate_wallet(trades, prices, slippage=slip)
            pnls.extend(sim["pnls"])
        st = len(pnls) * STAKE
        roi = (sum(pnls) / st) if st else 0.0
        slip_curve.append({"slippage_cents": int(slip * 100), "slippage": slip, "n": len(pnls), "roi": roi, "total_pnl": sum(pnls)})

    # Global concentration
    sorted_g = sorted(market_profit_global.items(), key=lambda x: x[1], reverse=True)
    top5g = sorted_g[:5]
    pos_total = sum(max(0, v) for _, v in sorted_g)
    conc_g = (sum(max(0, v) for _, v in top5g) / pos_total) if pos_total else 0.0

    winners = sorted([w for w in sim_by_wallet if w["n_simulated"] > 0], key=lambda x: x["roi"], reverse=True)
    losers = sorted([w for w in sim_by_wallet if w["n_simulated"] > 0], key=lambda x: x["roi"])

    # PnL decay curve from leaderboard
    decay = [{"rank": int(w.get("rank") or i + 1), "pnl": w.get("pnl"), "userName": w.get("userName"), "proxyWallet": w.get("proxyWallet"), "vol": w.get("vol")} for i, w in enumerate(leaderboard)]

    # Verdict
    verdict = {
        "question": "Should you believe the leaderboard?",
        "assessment": "ASSESSMENT",
        "confidence": "MODERATE",
        "summary": (
            "MONTH PnL leaderboard is a real ranking of realized profits, but it is survivorship-biased, "
            "volume-mixed, and not an out-of-sample edge certificate. Follow-the-leader simulation on the "
            "fetched trade window is an UPPER BOUND on copyability (perfect fill, no latency, partial price coverage)."
        ),
    }
    if boot.get("p_roi_le_0") is not None:
        if boot["p_roi_le_0"] > 0.4 or (boot.get("ci_low") is not None and boot["ci_low"] < 0):
            verdict["calibrated"] = "SKEPTICAL — bootstrap mass near/below zero or CI crosses zero; treat leaderboard as weak copy signal."
        elif agg_roi > 0 and boot.get("ci_low", 0) > 0:
            verdict["calibrated"] = "CAUTIOUSLY POSITIVE on simulated window only — still not advice; slippage and selection bias remain."
        else:
            verdict["calibrated"] = "INCONCLUSIVE — positive point estimate but fragile under resampling/slippage."

    analysis = {
        "generated_at_CT": datetime.now(CT).isoformat(),
        "methodology": {
            "stake_usd": STAKE,
            "follow_the_leader": (
                "For every BUY trade, spend exactly $100 at the trade's price (shares=100/price). "
                "Mark to gamma-api outcomePrices[outcomeIndex] when available (RESOLVED if closed near 0/1). "
                "SELL trades skipped. Unpriced markets excluded from ROI (documented in skipped counts). "
                "This is an UPPER BOUND: assumes immediate fill at printed price, no fees/latency."
            ),
            "kelly_formula": (
                "Textbook binary Kelly: f*=(p-c)/(1-c); stake=bankroll*f*. "
                "Fixture p=0.70, c=0.60, bankroll=1000 → $250.00. NO-EDGE when p<=c. "
                "Wilson-haircut conservative badges unchanged. "
                "Per-wallet badges use empirical hit rate + Wilson lower-95% vs avg entry."
            ),
            "bootstrap": boot.get("method"),
            "mirror": mirror.get("method"),
            "rng_seed": 2031945,
            "price_coverage": {
                "markets_priced": len(prices),
                "note": "Unpriced BUY trades excluded; coverage gap reduces n and may bias ROI.",
            },
            "trade_coverage": manifest.get("trade_coverage", {}).get("note"),
        },
        "leaderboard": {
            "count": len(leaderboard),
            "timePeriod": "MONTH",
            "orderBy": "PNL",
            "wallets": decay,
            "concentration_top5_pnl_share": (
                sum((w.get("pnl") or 0) for w in leaderboard[:5]) / sum((w.get("pnl") or 0) for w in leaderboard)
                if sum((w.get("pnl") or 0) for w in leaderboard) else 0
            ),
        },
        "profiles": profiles,
        "simulation": {
            "aggregate": {
                "n_trades": n_agg,
                "total_pnl": total_pnl,
                "total_staked": total_staked,
                "roi": agg_roi,
                "wallets_simulated": len([w for w in sim_by_wallet if w["n_simulated"] > 0]),
            },
            "per_wallet": [{k: v for k, v in w.items() if k != "pnls"} for w in sim_by_wallet],
            "winners_top10": winners[:10],
            "losers_bottom10": losers[:10],
            "upper_bound_warning": (
                "ANALYST WARNING: Simulated ROI is an UPPER BOUND on naive copy-trading. "
                "Ignores latency, partial fills, fees, market impact, and uses incomplete mark coverage."
            ),
        },
        "threat_assessment": {
            "bootstrap_95": boot,
            "mirror_counterfactual": mirror,
            "persistence": {
                "spearman_h1_h2": spearman_r,
                "spearman_p": spearman_p,
                "n_wallets": len(h1s),
                "method": "Per wallet, chronological split-half ROI; Spearman across wallets with n>=10 simulated buys",
            },
            "slippage_curve": slip_curve,
            "concentration": {
                "top5_markets": [{"title": t, "pnl": v} for t, v in top5g],
                "share_of_positive_profit": conc_g,
            },
            "risk_ledger": [
                {
                    "userName": w["userName"],
                    "proxyWallet": w["proxyWallet"],
                    "n": w["n_simulated"],
                    "hit_rate": w["hit_rate"],
                    "profit_factor": w["profit_factor"],
                    "expectancy_per_100": w["expectancy_per_100"],
                    "max_single_loss": w["max_single_loss"],
                    "longest_losing_streak": w["longest_losing_streak"],
                    "flag": w["insufficient_n_flag"],
                    "kelly_badge": w["kelly"]["badge"],
                    "conservative_kelly": w["kelly"]["conservative_kelly_fraction"],
                }
                for w in sim_by_wallet
            ],
        },
        "verdict": verdict,
        "x_sentiment_annex": sentiment,
        "gaps": {
            "api": manifest.get("gaps", [])[:30],
            "market_prices_fetched": len(prices),
            "wallets_with_zero_trades": [s["userName"] for s in summary if s["trade_count"] == 0],
        },
        "kelly_acceptance_check": {
            "formula": "fullKellyStake = bankroll * (p - price) / (1 - price)",
            "p": 0.70,
            "price": 0.60,
            "bankroll": 1000,
            "full_kelly_fraction": round((0.70 - 0.60) / (1 - 0.60), 4),
            "full_kelly_stake": round(full_kelly_stake(0.70, 0.60, 1000), 2),
            "expected_display": 250.0,
            "note": "Textbook binary Kelly for YES at price c: f*=(p-c)/(1-c). NO-EDGE when p<=price.",
        },
    }

    # fix typo key strip_half
    for w in analysis["simulation"]["per_wallet"]:
        w.pop("strip_half_roi_h2", None)

    def _sanitize(o):
        if isinstance(o, dict):
            return {k: _sanitize(v) for k, v in o.items()}
        if isinstance(o, list):
            return [_sanitize(v) for v in o]
        if isinstance(o, float):
            if o != o:
                return None
            if o == float("inf"):
                return 1e9
            if o == float("-inf"):
                return -1e9
            return o
        return o
    with open(OUT, "w") as f:
        json.dump(_sanitize(analysis), f, indent=2, allow_nan=False)
    print(f"Wrote {OUT}")
    print(f"Leaderboard wallets: {len(leaderboard)}")
    print(f"Simulated buys: {n_agg} ROI={agg_roi:.4f} PnL={total_pnl:.2f}")
    print(f"Bootstrap CI: [{boot.get('ci_low')}, {boot.get('ci_high')}] P(ROI<=0)={boot.get('p_roi_le_0')}")
    print(f"Kelly check: {analysis['kelly_acceptance_check']['full_kelly_stake']}")


if __name__ == "__main__":
    main()
