"""12-1 모멘텀 팩터 월간 리밸런싱 백테스트 엔진 테스트."""
from datetime import date, timedelta

import pytest

from strategies.momentum_factor_backtest import (
    MomentumFactorBacktest,
    MomentumFactorConfig,
    compute_metrics,
)


def _weekdays(start: date, end: date):
    out = []
    d = start
    while d <= end:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


DATES = _weekdays(date(2024, 1, 1), date(2024, 4, 30))


def _series(closes, dates=DATES, volume=1_000_000):
    return [{"date": d, "close": c, "volume": volume} for d, c in zip(dates, closes)]


def _linear(start, step, n=len(DATES)):
    return [start + step * i for i in range(n)]


def _config(**overrides):
    base = dict(
        lookback_days=10,
        skip_days=2,
        top_n=1,
        min_avg_trading_value=0,
        trading_value_window=5,
        min_price=0,
        buy_cost_pct=0.0,
        sell_cost_pct=0.0,
        initial_capital=1_000_000,
    )
    base.update(overrides)
    return MomentumFactorConfig(**base)


def test_holds_the_highest_momentum_stock_after_each_month_end():
    bars = {
        "UP": _series(_linear(1000, 10)),
        "FLAT": _series([1000] * len(DATES)),
        "DOWN": _series(_linear(3000, -10)),
    }

    result = MomentumFactorBacktest(_config()).run(bars)

    first = result["rebalances"][0]
    assert first["signal_date"] == "2024-01-31"
    assert first["exec_date"] == "2024-02-01"
    assert first["holdings"] == ["UP"]


def test_signal_ignores_moves_inside_the_skip_window_and_on_the_execution_day():
    up = _linear(1000, 10)
    late = [1000] * len(DATES)
    jan31 = DATES.index("2024-01-31")
    # 신호일 직전 skip 구간(마지막 2거래일)과 체결일에만 급등 — 12-1 은 이 움직임을 쓰면 안 된다.
    for i in range(jan31 - 1, len(DATES)):
        late[i] = 5000
    bars = {"UP": _series(up), "LATE": _series(late)}

    result = MomentumFactorBacktest(_config()).run(bars)

    assert result["rebalances"][0]["holdings"] == ["UP"]


def test_excludes_stocks_below_the_trading_value_floor():
    bars = {
        "ILLIQUID": _series(_linear(1000, 50), volume=10),
        "LIQUID": _series(_linear(1000, 10), volume=1_000_000),
    }

    result = MomentumFactorBacktest(_config(min_avg_trading_value=1_000_000)).run(bars)

    assert all(r["holdings"] == ["LIQUID"] for r in result["rebalances"])


def test_buy_cost_is_charged_on_entry():
    bars = {"A": _series([1000] * len(DATES))}

    result = MomentumFactorBacktest(_config(buy_cost_pct=1.0)).run(bars)

    final = result["equity_curve"][-1]["equity"]
    assert final == pytest.approx(1_000_000 / 1.01, rel=1e-9)


def test_rotation_pays_sell_cost_and_reports_turnover():
    # 1월 말에는 A, 2월 말에는 B 가 모멘텀 1위가 되도록 만든다.
    a = [1000.0] * len(DATES)
    b = [1000.0] * len(DATES)
    jan31 = DATES.index("2024-01-31")
    feb29 = DATES.index("2024-02-29")
    for i in range(len(DATES)):
        a[i] = 1000 + 10 * min(i, jan31)
        b[i] = 1000 if i <= jan31 else 1000 + 40 * (i - jan31)
    bars = {"A": _series(a), "B": _series(b)}

    free = MomentumFactorBacktest(_config()).run(bars)
    costly = MomentumFactorBacktest(_config(sell_cost_pct=0.5)).run(bars)

    holdings = [r["holdings"] for r in free["rebalances"]]
    assert holdings[0] == ["A"] and holdings[1] == ["B"]
    assert free["rebalances"][1]["turnover_pct"] == pytest.approx(100.0, rel=1e-6)
    assert costly["equity_curve"][-1]["equity"] < free["equity_curve"][-1]["equity"]
    assert DATES[feb29 + 1] == free["rebalances"][1]["exec_date"]


def test_delisted_holding_is_sold_at_its_last_close_and_counted():
    cut = DATES.index("2024-02-15")
    gone = _series(_linear(1000, 30)[: cut + 1], dates=DATES[: cut + 1])
    bars = {"GONE": gone, "FLAT": _series([1000] * len(DATES))}

    result = MomentumFactorBacktest(_config()).run(bars)

    stats = result["strategy"]
    assert stats["delisted_exits"] == 1
    last_close = gone[-1]["close"]
    entry_close = gone[DATES.index("2024-02-01")]["close"]
    expected = 1_000_000 * last_close / entry_close
    curve = {row["date"]: row["equity"] for row in result["equity_curve"]}
    assert curve[DATES[cut + 1]] == pytest.approx(expected, rel=1e-9)


def test_benchmark_holds_every_eligible_stock_equally_without_costs():
    bars = {
        "UP": _series(_linear(1000, 10)),
        "FLAT": _series([1000] * len(DATES)),
    }

    result = MomentumFactorBacktest(_config(buy_cost_pct=1.0)).run(bars)

    bench = result["benchmark"]
    assert bench["avg_holdings"] == pytest.approx(2.0)
    assert bench["total_return_pct"] > 0
    assert result["strategy"]["avg_holdings"] == pytest.approx(1.0)


def test_start_and_end_limit_the_trading_window_but_not_the_lookback():
    bars = {"UP": _series(_linear(1000, 10)), "FLAT": _series([1000] * len(DATES))}

    result = MomentumFactorBacktest(_config()).run(bars, start="2024-03-01", end="2024-04-30")

    assert result["equity_curve"][0]["date"] >= "2024-03-01"
    assert result["rebalances"][0]["signal_date"] == "2024-03-29"


def test_compute_metrics_reports_drawdown_and_returns():
    dates = ["2024-01-02", "2024-06-03", "2024-12-31", "2025-12-31"]
    stats = compute_metrics(dates, [100.0, 120.0, 90.0, 108.0])

    assert stats["total_return_pct"] == pytest.approx(8.0)
    assert stats["max_drawdown_pct"] == pytest.approx(25.0)
    assert stats["yearly_returns_pct"]["2024"] == pytest.approx(-10.0)
    assert stats["yearly_returns_pct"]["2025"] == pytest.approx(20.0)
