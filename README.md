# Gapcast

**The stock market closes. Base doesn't.**

Coinbase tokenized stocks trade around the clock on Base. Gapcast is an agent that reads that 24/7 tape every night and every weekend, forecasts how each stock will **open on the NYSE**, commits the forecast to git before the 9:30 AM bell, and grades itself in public after it.

- Live: **https://mogzz2008.github.io/gapcast/**
- Agent feed for other agents: [`/data/latest.json`](https://mogzz2008.github.io/gapcast/data/latest.json) · [`/llms.txt`](https://mogzz2008.github.io/gapcast/llms.txt)
- Track: Base Stocks Maxxing Season · **Agentic Stock Finance** (a research agent around tokenized stocks)

## What we found

700 real NYSE opens across 30 tokenized stocks, 2026-10-14 to 2026-12-03. The forecast has **no fitted parameters**: Base price now divided by the Base price at the last NYSE close, minus one. Every number below is out of sample.

| | All opens | Overnight | Weekend / holiday |
|---|---|---|---|
| Opens | 700 | 528 | 172 |
| Direction right when Base moved over 0.5% | **93%** (588 calls) | 93% | 92% |
| Variance in the opening gap explained (R²) | **74%** | 88% | 63% |
| Error vs. assuming "no change" | **59% smaller** | 66% smaller | 45% smaller |

**Honest limits.** On weekday mornings the regulated pre-market already prices most of the gap: at 9:00 AM ET it explains 77% of the open versus 74% for Base, and the two agree closely (r = 0.93). So Base is not a secret edge at 9 AM on a Tuesday. What's new is *when* the signal exists. Base trades on Saturday and Sunday, when no US venue does. Twenty-four hours before a Monday open, Base already has the direction right 85% of the time; forty-eight hours out, 76%. Seven weeks is a short sample, which is why the live ledger keeps score from here on.

## How the agent works

```
every 20 min (GitHub Actions)
  ├─ Coinbase Tokenized Stocks API ─ registry: 30 liquid of 478 tokens, supply, multipliers
  ├─ Base mainnet RPC ─ Chainlink NAV feeds (latestRoundData) + block number
  ├─ GeckoTerminal ─ deepest Base DEX pool per token: live price, hourly tape, 24h volume
  ├─ Yahoo ─ official NYSE close and opening print
  │
  ├─ implied gap = Base now ÷ Base at the 4 PM bell − 1   (token multiplier cancels)
  ├─ band = 68th-percentile miss for the regime; confidence = size vs. band × pool liquidity
  ├─ before 9:30 AM ET: write docs/data/forecasts/<date>.json → git commit = timestamp proof
  ├─ after 9:35 AM ET: grade it against the real opening print → docs/data/ledger.json
  ├─ hourly supply snapshots → onchain creations and redemptions
  └─ docs/briefs/latest.md: the plain-English brief (every sentence computed from data, no LLM)
```

The site is static (GitHub Pages). In the browser it also pulls fresh Base DEX prices every 45 seconds and the Base block number every 4 seconds, so the board moves between agent runs.

## Run it

```bash
python -m agent.run              # one tick: writes docs/data/*.json and docs/briefs/*
python research/backtest.py      # rebuilds docs/data/backtest.json from research/data/
python -m pytest -q tests        # 13 unit tests (calendar, model, scoring, brief)
python -m http.server -d docs    # open http://localhost:8000
```

Standard library only (plus `pytest` for tests). No keys, no wallet.

## Built during Stocks Maxxing Season

Everything here was built from Dec 3, 2026, inside the Quest Period: the agent, the backtest, the site and the ledger. Open-source data sources are credited below.

## Compliance

Gapcast is research. It does not trade, custody, route orders, or link to anywhere to buy. It does not enable trading for anyone, US or not. Coinbase tokenized stocks are available only to eligible persons outside the United States. Not investment advice.

Data: Coinbase Tokenized Stocks API, Chainlink NAV feeds on Base, GeckoTerminal, Yahoo Finance. MIT licensed.
