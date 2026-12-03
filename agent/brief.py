"""Writes the plain-English brief from a tick. Deterministic: every sentence is computed from the data, no LLM."""
import json, datetime as dt
from pathlib import Path
from agent.model import fmt_pct

PHASE_LINE = {
    "overnight": "NYSE is closed for the night. Base is not.",
    "weekend": "NYSE is closed until {next}. Base never closed.",
    "open": "NYSE is open. Gapcast is grading this morning's call.",
}


def money(x):
    x = float(x or 0)
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(x) >= div:
            return f"${x / div:.1f}{unit}"
    return f"${x:,.0f}"


def day_name(iso):
    return dt.date.fromisoformat(iso).strftime("%A, %b %-d")


def lines(t):
    rows = [r for r in t["rows"] if r.get("implied_gap") is not None]
    out = [PHASE_LINE[t["phase"]].format(next=day_name(t["next_open"]))]
    if t["phase"] != "open" and rows:
        out.append(f"Across {len(rows)} tokenized stocks on Base, {money(t['dex_volume_24h'])} traded in the last 24 hours. "
                   f"The volume-weighted tape implies the market opens {fmt_pct(t['market_move'])} on {day_name(t['next_open'])}.")
        up = sorted(rows, key=lambda r: -r["implied_gap"])[:3]
        dn = sorted(rows, key=lambda r: r["implied_gap"])[:3]
        sig = lambda r: f"{r['ticker']} {fmt_pct(r['implied_gap'])}"
        if up[0]["implied_gap"] > 0:
            out.append("Biggest implied gaps up: " + ", ".join(sig(r) for r in up if r["implied_gap"] > 0) + ".")
        if dn[0]["implied_gap"] < 0:
            out.append("Biggest implied gaps down: " + ", ".join(sig(r) for r in dn if r["implied_gap"] < 0) + ".")
        hi = [r for r in rows if r.get("confidence") == "high"]
        if hi:
            out.append("High-confidence calls (move at least twice the usual error, liquid pool): "
                       + ", ".join(r["ticker"] for r in hi[:8]) + ".")
    sb = t.get("scoreboard") or {}
    ld = sb.get("last_day") or {}
    if ld.get("hit_n"):
        out.append(f"Last graded open ({day_name(ld['date'])}): called the direction on {round(ld['hit_rate'] * ld['hit_n'])} of {ld['hit_n']} "
                   f"clear calls, typical miss {ld['mae'] * 100:.2f}% versus {ld['mae_naive'] * 100:.2f}% for 'no change'.")
    bt = sb.get("backtest") or {}
    if bt.get("n"):
        out.append(f"Track record since the pools opened: {bt['n']} opens, direction right {bt['hit_rate'] * 100:.0f}% of the time "
                   f"when the tape moved over half a percent; the tape explains {bt['r2'] * 100:.0f}% of opening gaps.")
    fl = t.get("flows") or {}
    if fl.get("movers"):
        m = fl["movers"][0]
        verb = "created" if m["delta"] > 0 else "redeemed"
        out.append(f"Onchain flows: net {money(fl['net_usd'])} of tokenized stock minted minus redeemed since {fl['since'][11:16]} ET; "
                   f"largest: {abs(m['delta']):,.2f} {m['symbol']} {verb}.")
    out.append("Research only. Not investment advice. Coinbase tokenized stocks are not available to US persons.")
    return out


def write_brief(t, outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    ls = lines(t)
    md = f"# Gapcast brief: {t['generated_at'][:16].replace('T', ' ')} ET\n\n" + "\n\n".join(ls) + "\n"
    (outdir / "latest.md").write_text(md)
    (outdir / "latest.json").write_text(json.dumps({"generated_at": t["generated_at"], "lines": ls}, indent=1) + "\n")
    if t["phase"] != "open":
        (outdir / f"{t['next_open']}.md").write_text(md)
    return ls
