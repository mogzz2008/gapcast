"""Network readers: Coinbase Tokenized Stocks API, Base RPC (Chainlink NAV feeds), GeckoTerminal (Base DEX), Yahoo (NYSE prints)."""
import json, time, subprocess, urllib.request, urllib.error

UA = {"User-Agent": "gapcast-agent/1.0 (+https://github.com/mogzz2008/gapcast)", "Accept": "application/json"}
CB = "https://api.coinbase.com/v1/tokenized-stocks"
GT = "https://api.geckoterminal.com/api/v2/networks/base"
RPCS = ["https://base-rpc.publicnode.com", "https://mainnet.base.org"]
GT_GAP = 2.1  # GeckoTerminal public limit is 30 calls/min


def get_json(url, headers=None, tries=5, timeout=30):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=headers or UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001 - retry anything transient
            last = e
            time.sleep(min(30, 4 * (i + 1)))
    raise RuntimeError(f"GET failed {url}: {last}")


def rpc_batch(calls):
    """JSON-RPC batch via curl (some public Base RPCs reject urllib's default TLS fingerprint)."""
    body = json.dumps([{"jsonrpc": "2.0", "id": i, "method": m, "params": p} for i, (m, p) in enumerate(calls)])
    for url in RPCS:
        try:
            out = subprocess.run(["curl", "-s", "-m", "40", url, "-H", "content-type: application/json", "-d", body],
                                 capture_output=True, text=True, timeout=60).stdout
            res = json.loads(out)
            if isinstance(res, list):
                return {x["id"]: x.get("result") for x in res}
        except Exception:  # noqa: BLE001
            continue
    return {}


def universe():
    toks, tok = [], None
    while True:
        d = get_json(f"{CB}?page_size=500" + (f"&page_token={tok}" if tok else ""))
        toks += d.get("tokens", [])
        tok = d.get("next_page_token")
        if not tok:
            return toks


def nav_feeds():
    return get_json(f"{CB}/nav-feeds").get("nav_feeds", [])


def chainlink_navs(feeds):
    """Read latestRoundData() and decimals() from each Chainlink NAV feed on Base mainnet."""
    calls = []
    for f in feeds:
        calls.append(("eth_call", [{"to": f["nav_feed_address"], "data": "0xfeaf968c"}, "latest"]))
        calls.append(("eth_call", [{"to": f["nav_feed_address"], "data": "0x313ce567"}, "latest"]))
    res = rpc_batch(calls)
    out = {}
    for i, f in enumerate(feeds):
        r, d = res.get(2 * i), res.get(2 * i + 1)
        if not r or not d or len(r) < 2 + 64 * 5:
            continue
        words = [int(r[2 + 64 * k: 2 + 64 * (k + 1)], 16) for k in range(5)]
        dec = int(d, 16)
        out[f["contract_address"].lower()] = {"nav": words[1] / 10 ** dec, "updated": words[3], "feed": f["nav_feed_address"]}
    return out


def block_number():
    r = rpc_batch([("eth_blockNumber", [])])
    return int(r[0], 16) if r.get(0) else None


def dex_tokens(addresses):
    """Current Base DEX price + deepest pools for many tokens (30 per call)."""
    out = {}
    for i in range(0, len(addresses), 30):
        chunk = addresses[i:i + 30]
        d = get_json(f"{GT}/tokens/multi/{','.join(chunk)}?include=top_pools")
        inc = {x["id"]: x for x in d.get("included", [])}
        for t in d.get("data", []):
            a = t["attributes"]["address"].lower()
            pools = []
            for p in t["relationships"]["top_pools"]["data"]:
                x = inc.get(p["id"])
                if not x:
                    continue
                at = x["attributes"]
                px = at.get("base_token_price_usd") if x["relationships"]["base_token"]["data"]["id"].lower().endswith(a) else at.get("quote_token_price_usd")
                if px is None:
                    continue
                base_is_token = x["relationships"]["base_token"]["data"]["id"].lower().endswith(a)
                pools.append({
                    "address": at["address"], "name": at["name"],
                    "price": float(px),
                    "vol24": float(at["volume_usd"]["h24"] or 0), "reserve": float(at.get("reserve_in_usd") or 0),
                    "tx24": at.get("transactions", {}).get("h24", {}), "side": "base" if base_is_token else "quote",
                })
            pools.sort(key=lambda p: -p["vol24"])
            out[a] = pools
        time.sleep(GT_GAP)
    return out


def dex_hourly(pool, side, limit=200):
    """Hourly candles [ts, o, h, l, c, v] (UTC start time), oldest first."""
    d = get_json(f"{GT}/pools/{pool}/ohlcv/hour?aggregate=1&limit={limit}&currency=usd&token={side}")
    time.sleep(GT_GAP)
    return sorted(d["data"]["attributes"]["ohlcv_list"], key=lambda c: c[0])


def nyse_daily(ticker, rng="10d"):
    """Regular-session daily bars from Yahoo: list of (date_iso, open, close)."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    t = ticker.replace(".", "-")
    d = get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range={rng}&interval=1d",
                 headers={"User-Agent": "Mozilla/5.0"})
    r = d["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    et = ZoneInfo("America/New_York")
    out = []
    for ts, o, c in zip(r.get("timestamp", []), q["open"], q["close"]):
        if o and c:
            out.append((dt.datetime.fromtimestamp(ts, et).date().isoformat(), float(o), float(c)))
    return out
