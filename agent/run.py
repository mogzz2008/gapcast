"""Gapcast agent: one tick. Reads the 24/7 Base tape, forecasts the next NYSE open, grades yesterday's forecasts,
tracks onchain creations/redemptions, writes the pre-market brief. Runs on GitHub Actions every 30 minutes.

python -m agent.run            # writes docs/data/*.json and docs/briefs/*
"""
import json, os, sys, time, datetime as dt
from pathlib import Path

from agent import sources as S
from agent.calendar_nyse import ET, state, session_close, session_open
from agent.model import implied_gap, implied_open, band, confidence, score, market_move, fmt_pct
from agent.brief import write_brief

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "data"
MIN_VOL = 10_000          # USD 24h DEX volume to be on the board
SUPPLY_KEEP_H = 24 * 8    # hourly supply snapshots kept


def load(p, default):
    try:
        return json.loads(Path(p).read_text())
    except Exception:  # noqa: BLE001
        return default


def save(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, sort_keys=False) + "\n")


def ticker_of(sym):
    return sym[:-1] if sym.endswith("c") else sym


def dex_at_close(candles, last_session):
    """Close of the last hourly candle of the last NYSE session (the 15:00 ET candle closes at 16:00)."""
    ch = session_close(dt.date.fromisoformat(last_session)).hour - 1
    target = int(dt.datetime.fromisoformat(last_session).replace(hour=ch, tzinfo=ET).timestamp())
    for c in candles:
        if c[0] == target:
            return c[4]
    # fall back to the last candle that closed at or before the bell
    before = [c for c in candles if c[0] + 3600 <= target + 3600]
    return before[-1][4] if before else None


def tick(now=None):
    now = now or dt.datetime.now(ET)
    phase, last, nxt = state(now)
    last, nxt = last.isoformat(), nxt.isoformat()
    t0 = time.time()
    log = []

    toks = S.universe()
    by_addr = {t["contract_address"].lower(): t for t in toks}
    live = [a for a, t in by_addr.items() if t.get("total_supply")]
    try:
        navs = S.chainlink_navs(S.nav_feeds())
    except Exception as e:  # noqa: BLE001
        navs, _ = {}, log.append(f"nav: {e}")
    pools = S.dex_tokens(live)
    bands = load(DATA / "backtest.json", {}).get("bands")
    prev = load(DATA / "latest.json", {})
    prev_rows = {r["symbol"]: r for r in prev.get("rows", [])}

    rows = []
    for a, ps in pools.items():
        if not ps:
            continue
        p = ps[0]
        vol = sum(x["vol24"] for x in ps)
        if vol < MIN_VOL:
            continue
        t = by_addr[a]
        sym = t["symbol"]
        row = {"symbol": sym, "ticker": ticker_of(sym), "name": t.get("name"), "address": t["contract_address"],
               "pool": p["address"], "pool_name": p["name"], "dex_price": p["price"], "vol24": round(vol, 2),
               "reserve": round(p["reserve"], 2), "tx24": p["tx24"], "multiplier": t.get("multiplier", 1),
               "supply": t.get("total_supply", 0), "icon": t.get("icon_url"), "first_mint": t.get("first_mint_date")}
        n = navs.get(a)
        if n:
            row["nav"] = n["nav"]
            row["nav_updated"] = n["updated"]
            row["nav_premium"] = p["price"] / n["nav"] - 1 if n["nav"] else None
        cached = prev_rows.get(sym)
        fresh = (cached and cached.get("pool") == p["address"] and cached.get("dex_close") and prev.get("last_session") == last
                 and cached.get("spark") and now.timestamp() - cached["spark"][-1][0] < 3600 * 1.5)
        if fresh:   # hourly candles only change once an hour: reuse them and keep GeckoTerminal calls low
            row["spark"], row["dex_close"] = cached["spark"], cached["dex_close"]
        else:
            try:
                candles = S.dex_hourly(p["address"], p["side"], limit=200)
                row["spark"] = [[c[0], round(c[4], 6)] for c in candles[-72:]]
                row["dex_close"] = dex_at_close(candles, last)
            except Exception as e:  # noqa: BLE001
                log.append(f"ohlcv {sym}: {e}")
                row["spark"], row["dex_close"] = (cached or {}).get("spark"), (cached or {}).get("dex_close") if prev.get("last_session") == last else None
        if cached and cached.get("last_close") and prev.get("last_session") == last and phase != "open":
            row["last_close"] = cached["last_close"]
            row["today_open"] = None
            closes_ok = True
        else:
            closes_ok = False
        try:
            if closes_ok:
                raise StopIteration
            bars = S.nyse_daily(row["ticker"])
            closes = {d: c for d, o, c in bars}
            opens = {d: o for d, o, c in bars}
            row["last_close"] = closes.get(last)
            row["today_open"] = opens.get(nxt) if phase == "open" else None
        except StopIteration:
            pass
        except Exception as e:  # noqa: BLE001
            log.append(f"yahoo {sym}: {e}")
            row["last_close"] = (cached or {}).get("last_close") if prev.get("last_session") == last else None
        if row.get("dex_close") and row["dex_price"]:
            g = implied_gap(row["dex_price"], row["dex_close"])
            row["implied_gap"] = g
            row["band"] = band("weekend" if phase == "weekend" else "overnight", bands)
            row["confidence"] = confidence(g, "weekend" if phase == "weekend" else "overnight", vol, bands)
            if row.get("last_close"):
                row["implied_open"] = implied_open(row["last_close"], g)
        rows.append(row)
    rows.sort(key=lambda r: -r["vol24"])

    mm = market_move([(r.get("implied_gap"), r["vol24"]) for r in rows])
    latest = {
        "generated_at": now.isoformat(timespec="seconds"), "phase": phase, "last_session": last, "next_open": nxt,
        "next_open_at": session_open(dt.date.fromisoformat(nxt)).isoformat(),
        "market_move": mm, "dex_volume_24h": round(sum(r["vol24"] for r in rows), 2), "tokens_listed": len(toks),
        "tokens_live": len(live), "rows": rows, "base_block": S.block_number(), "notes": log,
    }
    # --- forecast ledger: the latest pre-open snapshot is frozen at 9:30 ET by git history
    if phase in ("overnight", "weekend"):
        save(DATA / "forecasts" / f"{nxt}.json", {
            "made_at": latest["generated_at"], "phase": phase, "last_session": last, "target_open": nxt,
            "base_block": latest["base_block"], "market_move": mm,
            "forecasts": [{k: r.get(k) for k in ("symbol", "ticker", "implied_gap", "implied_open", "last_close",
                                                 "dex_price", "dex_close", "band", "confidence", "vol24")}
                          for r in rows if r.get("implied_gap") is not None]})
    write_forecast_index()
    graded = grade(now)
    supply = track_supply(now, rows, toks)
    latest["scoreboard"] = scoreboard()
    latest["flows"] = supply
    latest["elapsed_s"] = round(time.time() - t0, 1)
    save(DATA / "latest.json", latest)
    write_brief(latest, ROOT / "docs" / "briefs")
    print(f"gapcast tick {latest['generated_at']} phase={phase} rows={len(rows)} move={fmt_pct(mm)} graded={graded} "
          f"in {latest['elapsed_s']}s", file=sys.stderr)
    return latest


def write_forecast_index():
    idx = []
    for f in sorted((DATA / "forecasts").glob("*.json")):
        if f.name == "index.json":
            continue
        fc = load(f, {})
        fs = sorted(fc.get("forecasts", []), key=lambda x: -abs(x.get("implied_gap") or 0))
        idx.append({"date": f.stem, "made_at": fc.get("made_at"), "phase": fc.get("phase"), "base_block": fc.get("base_block"),
                    "market_move": fc.get("market_move"), "n": len(fs),
                    "top": [[x["ticker"], round(x["implied_gap"], 5)] for x in fs[:6]]})
    save(DATA / "forecasts" / "index.json", idx)


def grade(now):
    """Score every frozen forecast whose open has printed. Appends to ledger.json (source=live)."""
    ledger = load(DATA / "ledger.json", [])
    done = {(x["date"], x["symbol"]) for x in ledger}
    n = 0
    for f in sorted((DATA / "forecasts").glob("20*.json")):
        day = f.stem
        if now < session_open(dt.date.fromisoformat(day)) + dt.timedelta(minutes=5):
            continue
        fc = load(f, {})
        for x in fc.get("forecasts", []):
            if (day, x["symbol"]) in done or x.get("implied_gap") is None:
                continue
            try:
                bars = {d: (o, c) for d, o, c in S.nyse_daily(x["ticker"])}
            except Exception:  # noqa: BLE001
                continue
            if day not in bars or fc["last_session"] not in bars:
                continue
            prev_close = bars[fc["last_session"]][1]
            actual = bars[day][0] / prev_close - 1
            ledger.append({"date": day, "symbol": x["symbol"], "pred": round(x["implied_gap"], 6),
                           "act": round(actual, 6), "weekend": fc.get("phase") == "weekend",
                           "made_at": fc["made_at"], "source": "live"})
            n += 1
    if n:
        save(DATA / "ledger.json", ledger)
    return n


def scoreboard():
    bt = load(DATA / "backtest.json", {})
    ledger = load(DATA / "ledger.json", [])
    live = [x for x in ledger if x["source"] == "live"]
    days = sorted({x["date"] for x in live})
    last_day = [x for x in live if days and x["date"] == days[-1]]
    return {
        "backtest": bt.get("summary"),
        "live": score((x["pred"], x["act"]) for x in live),
        "live_days": len(days),
        "last_day": {"date": days[-1] if days else None, **score((x["pred"], x["act"]) for x in last_day),
                     "rows": last_day},
    }


def track_supply(now, rows, toks):
    """Hourly supply snapshots -> 24h net creations (minted minus redeemed) in shares and USD."""
    hist = load(DATA / "supply_history.json", [])
    hour = now.replace(minute=0, second=0, microsecond=0).isoformat()
    snap = {t["symbol"]: t.get("total_supply", 0) for t in toks if t.get("total_supply")}
    if not hist or hist[-1]["t"] != hour:
        hist.append({"t": hour, "s": snap})
    else:
        hist[-1]["s"] = snap
    hist = hist[-SUPPLY_KEEP_H:]
    save(DATA / "supply_history.json", hist)
    price = {r["symbol"]: r["dex_price"] for r in rows}
    base = None
    cutoff = now - dt.timedelta(hours=24)
    for h in hist:
        if dt.datetime.fromisoformat(h["t"]) <= cutoff:
            base = h
    base = base or hist[0]
    out = []
    for sym, s in snap.items():
        d = s - base["s"].get(sym, 0)
        if abs(d) > 1e-9:
            out.append({"symbol": sym, "delta": d, "usd": d * price[sym] if sym in price else None, "supply": s})
    out.sort(key=lambda x: -(abs(x["usd"]) if x["usd"] is not None else 0))
    total = sum(x["usd"] for x in out if x["usd"] is not None)
    return {"since": base["t"], "net_usd": total, "movers": out[:20], "snapshots": len(hist)}


if __name__ == "__main__":
    tick()
