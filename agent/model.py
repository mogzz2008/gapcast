"""Gapcast model: turn the 24/7 Base DEX tape into an implied NYSE opening gap. Pure functions."""
import math

# Out-of-sample error bands come from research/backtest.json (median absolute error per regime).
DEFAULT_BANDS = {"overnight": 0.009, "weekend": 0.0119}


def implied_gap(dex_now: float, dex_at_close: float) -> float:
    """Move of the Base DEX price since the last NYSE close. Relative, so the token multiplier cancels."""
    if not dex_now or not dex_at_close or dex_now <= 0 or dex_at_close <= 0:
        raise ValueError("prices must be positive")
    return dex_now / dex_at_close - 1.0


def implied_open(last_close: float, gap: float) -> float:
    return last_close * (1.0 + gap)


def band(regime: str, bands=None) -> float:
    b = bands or DEFAULT_BANDS
    return b.get(regime, b["weekend"])


def confidence(gap: float, regime: str, vol24: float, bands=None) -> str:
    """'high' when the implied move is well outside the usual error and the pool is liquid."""
    e = band(regime, bands)
    liquid = vol24 >= 250_000
    if abs(gap) >= 2 * e and liquid:
        return "high"
    if abs(gap) >= e and vol24 >= 50_000:
        return "medium"
    return "low"


def score(rows):
    """rows: iterable of (pred, actual). Returns n, r, beta, hit-rate on |pred|>0.5%, MAE vs naive."""
    rows = [(p, a) for p, a in rows if p is not None and a is not None]
    n = len(rows)
    if n < 3:
        return {"n": n}
    mp = sum(p for p, _ in rows) / n
    ma = sum(a for _, a in rows) / n
    cov = sum((p - mp) * (a - ma) for p, a in rows)
    vp = sum((p - mp) ** 2 for p, _ in rows)
    va = sum((a - ma) ** 2 for _, a in rows)
    r = cov / math.sqrt(vp * va) if vp > 0 and va > 0 else 0.0
    big = [(p, a) for p, a in rows if abs(p) > 0.005]
    hits = sum(1 for p, a in big if (p > 0) == (a > 0))
    mae = sum(abs(a - p) for p, a in rows) / n
    naive = sum(abs(a) for _, a in rows) / n
    return {
        "n": n,
        "r": round(r, 4),
        "r2": round(r * r, 4),
        "beta": round(cov / vp, 4) if vp else None,
        "hit_n": len(big),
        "hit_rate": round(hits / len(big), 4) if big else None,
        "mae": round(mae, 6),
        "mae_naive": round(naive, 6),
        "skill": round(1 - mae / naive, 4) if naive else None,
    }


def market_move(rows):
    """Volume-weighted implied move across stocks. rows: (gap, vol24)."""
    rows = [(g, v) for g, v in rows if g is not None and v and v > 0]
    w = sum(v for _, v in rows)
    return sum(g * v for g, v in rows) / w if w else 0.0


def fmt_pct(x: float, digits: int = 2) -> str:
    return f"{'+' if x >= 0 else '−'}{abs(x) * 100:.{digits}f}%"
