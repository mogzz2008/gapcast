"""Gapcast backtest: does the 24/7 Base DEX tape forecast the NYSE opening gap?

Data (snapshotted in research/data/, Dec 3 2026): GeckoTerminal hourly candles for the deepest Base pool of each liquid
Coinbase tokenized stock, and Yahoo daily + hourly (with pre/post-market) bars for the underlying.
The model has NO fitted parameters: forecast = DEX(t) / DEX(last 4 PM close) - 1. So every number is out-of-sample.

python research/backtest.py   -> docs/data/backtest.json
"""
import json, math, sys, datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent.model import score
from agent.calendar_nyse import close_hour

ET = ZoneInfo("America/New_York")
D = Path(__file__).resolve().parent / "data"
meta = json.loads((D / "ohlcv" / "_meta.json").read_text())


def at(candles, d, hour):
    ts = int(dt.datetime(d.year, d.month, d.day, hour, 0, tzinfo=ET).timestamp())
    c = candles.get(ts)
    return c[4] if c else None


def premarket_at9(t):
    """Close of Yahoo's 08:00-09:00 ET pre-market bar, per date."""
    try:
        r = json.loads((D / "yahoo" / f"{t}_1h_prepost.json").read_text())["chart"]["result"][0]
    except Exception:
        return {}
    q = r["indicators"]["quote"][0]
    out = {}
    for ts, c in zip(r["timestamp"], q["close"]):
        x = dt.datetime.fromtimestamp(ts, ET)
        if x.hour == 8 and x.minute == 0 and c:
            out[x.date()] = c
    return out


obs = []
for sym, m in meta.items():
    t = sym[:-1].replace(".", "-")
    y = json.loads((D / "yahoo" / f"{t}_1d.json").read_text())["chart"]["result"][0]
    q = y["indicators"]["quote"][0]
    days = [(dt.datetime.fromtimestamp(ts, ET).date(), o, c) for ts, o, c in zip(y["timestamp"], q["open"], q["close"]) if o and c]
    candles = {c[0]: c for c in json.loads((D / "ohlcv" / f"{sym}.json").read_text())}
    pm = premarket_at9(t)
    for (d0, o0, c0), (d1, o1, c1) in zip(days, days[1:]):
        p_close = at(candles, d0, close_hour(d0) - 1)
        if not p_close:
            continue
        act = o1 / c0 - 1
        weekend = (d1 - d0).days > 1
        # forecasts at several lead times before the open (hour = candle start; price = candle close)
        leads = {}
        cur = dt.datetime(d0.year, d0.month, d0.day, close_hour(d0), 0, tzinfo=ET)
        opent = dt.datetime(d1.year, d1.month, d1.day, 9, 30, tzinfo=ET)
        while cur + dt.timedelta(hours=1) <= opent:
            px = at(candles, cur.date(), cur.hour)
            if px:
                hrs_before = (opent - (cur + dt.timedelta(hours=1))).total_seconds() / 3600
                leads[round(hrs_before + 0.5)] = px / p_close - 1
            cur += dt.timedelta(hours=1)
        p9 = at(candles, d1, 8)
        if p9 is None:
            continue
        o = dict(sym=sym, date=d1.isoformat(), last=d0.isoformat(), weekend=weekend, pred=p9 / p_close - 1, act=act,
                 leads=leads, vol=candles.get(int(dt.datetime(d1.year, d1.month, d1.day, 8, tzinfo=ET).timestamp()), [0] * 6)[5])
        if d1 in pm:
            o["pm"] = pm[d1] / c0 - 1
        obs.append(o)

summary = score((o["pred"], o["act"]) for o in obs)
summary.update(first=min(o["date"] for o in obs), last=max(o["date"] for o in obs), symbols=len(meta))
reg = {
    "overnight": score((o["pred"], o["act"]) for o in obs if not o["weekend"]),
    "weekend": score((o["pred"], o["act"]) for o in obs if o["weekend"]),
}
def q68(xs):
    xs = sorted(xs)
    return round(xs[int(0.68 * (len(xs) - 1))], 5) if xs else None


# error band = 68th percentile of absolute miss per regime (about one standard error, robust to outliers)
bands = {k: q68([abs(o["act"] - o["pred"]) for o in obs if o["weekend"] == (k == "weekend")]) for k in ("overnight", "weekend")}
by_sym = {s: score((o["pred"], o["act"]) for o in obs if o["sym"] == s) for s in meta}
# lead-time curve: how much of the gap is already on the Base tape N hours before the bell
lead = {}
for k in ("overnight", "weekend"):
    pts = []
    hs = sorted({h for o in obs if o["weekend"] == (k == "weekend") for h in o["leads"]})
    for h in hs:
        rr = [(o["leads"][h], o["act"]) for o in obs if o["weekend"] == (k == "weekend") and h in o["leads"]]
        s = score(rr)
        if s.get("n", 0) >= 20:
            pts.append({"hours_before_open": h, **{kk: s[kk] for kk in ("n", "r", "r2", "hit_rate", "skill")}})
    lead[k] = pts
# Base tape vs the regulated pre-market at 9:00 ET
both = [o for o in obs if "pm" in o]
vs_pm = {
    "n": len(both),
    "base": score((o["pred"], o["act"]) for o in both),
    "premarket": score((o["pm"], o["act"]) for o in both),
    "agreement_r": score((o["pred"], o["pm"]) for o in both).get("r"),
}
scatter = [[round(o["pred"], 5), round(o["act"], 5), o["sym"], o["date"], int(o["weekend"])] for o in obs]
out = {"generated": dt.datetime.now(ET).isoformat(timespec="seconds"), "method": "forecast = DEX price / DEX price at last NYSE close - 1; no fitted parameters",
       "summary": summary, "regimes": reg, "bands": bands, "by_symbol": by_sym, "lead_curve": lead,
       "vs_premarket": vs_pm, "scatter": scatter}
p = Path(__file__).resolve().parent.parent / "docs" / "data" / "backtest.json"
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps({k: out[k] for k in ("summary", "regimes", "bands", "vs_premarket")}, indent=1))
for k in lead:
    print(k, [(x["hours_before_open"], x["r2"], x["hit_rate"]) for x in lead[k]])
