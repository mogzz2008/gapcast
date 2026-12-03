import datetime as dt
import pytest
from agent.calendar_nyse import ET, state, is_session, prev_session, next_session, close_hour
from agent.model import implied_gap, implied_open, confidence, score, market_move, fmt_pct, band
from agent.run import dex_at_close
from agent.brief import lines, money


def at(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=ET)


def test_sessions_and_holidays():
    assert is_session(dt.date(2026, 12, 4))
    assert not is_session(dt.date(2026, 12, 5))           # Saturday
    assert not is_session(dt.date(2026, 11, 26))          # Thanksgiving
    assert not is_session(dt.date(2026, 12, 25))          # Christmas
    assert prev_session(dt.date(2026, 12, 7)) == dt.date(2026, 12, 4)
    assert next_session(dt.date(2026, 12, 24)) == dt.date(2026, 12, 28)
    assert close_hour(dt.date(2026, 11, 27)) == 13        # day after Thanksgiving closes at 1 PM


@pytest.mark.parametrize("now,phase,last,nxt", [
    ("2026-12-03T17:00", "overnight", "2026-12-03", "2026-12-04"),
    ("2026-12-04T09:29", "overnight", "2026-12-03", "2026-12-04"),
    ("2026-12-04T09:30", "open", "2026-12-03", "2026-12-04"),
    ("2026-12-04T16:00", "weekend", "2026-12-04", "2026-12-07"),
    ("2026-12-06T12:00", "weekend", "2026-12-04", "2026-12-07"),
    ("2026-11-25T20:00", "weekend", "2026-11-25", "2026-11-27"),  # Thanksgiving counts as a weekend gap
])
def test_state(now, phase, last, nxt):
    p, l, n = state(at(now))
    assert (p, l.isoformat(), n.isoformat()) == (phase, last, nxt)


def test_implied_gap_is_relative_so_multiplier_cancels():
    # SNDKc trades as 8 shares per token: token prices 812.58 -> 852.03, share close 101.12
    g = implied_gap(852.03, 812.58)
    assert g == pytest.approx(0.04855, abs=1e-4)
    assert implied_open(101.12, g) == pytest.approx(106.03, abs=0.01)
    with pytest.raises(ValueError):
        implied_gap(0, 10)


def test_confidence_needs_size_and_liquidity():
    assert confidence(0.03, "overnight", 1_000_000) == "high"
    assert confidence(0.03, "overnight", 20_000) == "low"       # thin pool
    assert confidence(0.012, "overnight", 100_000) == "medium"
    assert confidence(0.001, "weekend", 9e9) == "low"
    assert band("weekend") > band("overnight")


def test_score_perfect_and_naive():
    rows = [(0.01, 0.01), (-0.02, -0.02), (0.03, 0.03), (-0.01, -0.01)]
    s = score(rows)
    assert s["r"] == pytest.approx(1.0) and s["hit_rate"] == 1.0 and s["skill"] == pytest.approx(1.0)
    assert score([(0.0, 0.01)])["n"] == 1


def test_market_move_is_volume_weighted():
    assert market_move([(0.10, 1), (0.0, 9)]) == pytest.approx(0.01)
    assert market_move([]) == 0.0
    assert fmt_pct(0.0123) == "+1.23%" and fmt_pct(-0.005) == "−0.50%"


def test_dex_at_close_picks_the_3pm_candle():
    t = lambda h: int(dt.datetime(2026, 12, 3, h, tzinfo=ET).timestamp())
    candles = [[t(14), 0, 0, 0, 99.0, 1], [t(15), 0, 0, 0, 100.0, 1], [t(16), 0, 0, 0, 101.0, 1]]
    assert dex_at_close(candles, "2026-12-03") == 100.0
    # early close (1 PM): the 12:00 candle
    t2 = lambda h: int(dt.datetime(2026, 11, 27, h, tzinfo=ET).timestamp())
    assert dex_at_close([[t2(11), 0, 0, 0, 5.0, 1], [t2(12), 0, 0, 0, 6.0, 1], [t2(13), 0, 0, 0, 7.0, 1]], "2026-11-27") == 6.0


def test_brief_lines_are_grounded():
    t = {"phase": "weekend", "next_open": "2026-12-07", "dex_volume_24h": 181.6e6, "market_move": 0.0082,
         "rows": [{"ticker": "NVDA", "implied_gap": 0.021, "confidence": "high"},
                  {"ticker": "TSLA", "implied_gap": -0.013, "confidence": "medium"}],
         "scoreboard": {"backtest": {"n": 700, "hit_rate": 0.93, "r2": 0.74}}, "flows": {}}
    ls = lines(t)
    assert ls[0].startswith("NYSE is closed until Monday, Dec 7")
    assert "$181.6M" in ls[1] and "+0.82%" in ls[1]
    assert any("NVDA +2.10%" in x for x in ls) and any("TSLA −1.30%" in x for x in ls)
    assert ls[-1].startswith("Research only")
    assert money(1234) == "$1.2K"
