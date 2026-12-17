from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock
from datetime import datetime

import pytest

from common.types import ErrorCode, ResCommonResponse, TradeSignal
from services.delisted_ohlcv_store import DelistedOhlcvStore
from services.backtest_replay_context import BacktestMarketClock
from services.backtest_period_runner import BacktestExecutionBarPolicy, BacktestPeriodRunner
from services.backtest_execution_simulator import BacktestPortfolioLedger
from services.backtest_replay_adapter import (
    StockQueryBacktestReplayService,
    StockQueryDailyMtmBarProvider,
    StockQueryIntradayReplayBarProvider,
)


REAL_CAPTURE_FIXTURE_DIR = (
    Path(__file__).resolve().parents[2]
    / "fixtures"
    / "backtest"
    / "microstructure_20260929"
)


def _write_microstructure_capture(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "metadata": {"trade_date": "20260501"},
                "intraday_minutes": {
                    "005930": [
                        {
                            "stck_bsop_date": "20260501",
                            "stck_cntg_hour": "090000",
                            "stck_prpr": "70000",
                            "stck_oprc": "69900",
                            "stck_hgpr": "70100",
                            "stck_lwpr": "69800",
                            "stck_sdpr": "69000",
                            "cntg_vol": "10",
                        },
                        {
                            "stck_bsop_date": "20260501",
                            "stck_cntg_hour": "090100",
                            "stck_prpr": "70100",
                            "stck_hgpr": "70200",
                            "stck_lwpr": "69900",
                            "cntg_vol": "20",
                        },
                        {
                            "stck_bsop_date": "20260501",
                            "stck_cntg_hour": "090200",
                            "stck_prpr": "70200",
                            "stck_hgpr": "70300",
                            "stck_lwpr": "70000",
                            "cntg_vol": "30",
                        },
                    ]
                },
                "execution_strength_intraday": {
                    "005930": [
                        {"time": "090030", "strength": 101.5},
                        {"time": "090130", "strength": 202.5},
                    ]
                },
                "program_trades": {"005930": {"program_net_buy_qty": 99999}},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _signal(code="005930", price=70_000, qty=1, action="BUY"):
    return TradeSignal(
        code=code,
        name="삼성전자",
        action=action,
        price=price,
        qty=qty,
        reason="test",
        strategy_name="OneilPocketPivot",
    )


class FakeStrategy:
    name = "OneilPocketPivot"

    def __init__(self) -> None:
        self.date = ""

    def set_backtest_date(self, date_ymd: str) -> None:
        self.date = date_ymd

    async def scan(self):
        return [_signal(price=70_000, qty=1)] if self.date == "20260501" else []

    async def check_exits(self, holdings):
        if self.date == "20260502" and holdings:
            return [_signal(price=75_000, qty=1, action="SELL")]
        return []


@pytest.mark.asyncio
async def test_replay_provider_selects_first_reachable_buy_bar_and_normalizes_fields():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {
            "stck_bsop_date": "20260501",
            "stck_cntg_hour": "090000",
            "stck_oprc": "71000",
            "stck_hgpr": "71500",
            "stck_lwpr": "70500",
            "stck_prpr": "71200",
            "cntg_vol": "10",
        },
        {
            "stck_bsop_date": "20260501",
            "stck_cntg_hour": "090100",
            "stck_oprc": "70400",
            "stck_hgpr": "70600",
            "stck_lwpr": "69900",
            "stck_prpr": "70000",
            "cntg_vol": "20",
        },
    ]
    provider = StockQueryIntradayReplayBarProvider(sqs)

    bar = await provider.get_bar(signal=_signal(price=70_000), date_ymd="20260501", side="BUY")

    assert bar.timestamp == "20260501 090100"
    assert bar.open == 70_400
    assert bar.high == 70_600
    assert bar.low == 69_900
    assert bar.close == 70_000
    assert bar.volume == 20


@pytest.mark.asyncio
async def test_replay_provider_attaches_latest_non_future_orderbook_snapshot(tmp_path):
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {
            "stck_bsop_date": "20260721",
            "stck_cntg_hour": "101500",
            "stck_oprc": "71000",
            "stck_hgpr": "71200",
            "stck_lwpr": "70900",
            "stck_prpr": "71100",
        },
    ]
    (tmp_path / "replay_orderbook_intraday_20260721.json").write_text(
        json.dumps({
            "005930": [
                {"time": "101430", "ask_price": 71100, "bid_price": 71000},
                {"time": "101510", "ask_price": 71200, "bid_price": 71100},
            ]
        }),
        encoding="utf-8",
    )
    provider = StockQueryIntradayReplayBarProvider(
        sqs,
        microstructure_dir=tmp_path,
        max_orderbook_age_sec=120,
    )

    bar = await provider.get_bar(
        signal=_signal(price=71_000), date_ymd="20260721", side="BUY"
    )

    assert bar.bid == 71_000
    assert bar.ask == 71_100


@pytest.mark.asyncio
async def test_replay_provider_drops_stale_orderbook_snapshot(tmp_path):
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"date": "20260721", "time": "101500", "price": "71100"},
    ]
    (tmp_path / "replay_orderbook_intraday_20260721.json").write_text(
        json.dumps({
            "005930": [
                {"time": "101000", "ask_price": 71100, "bid_price": 71000},
            ]
        }),
        encoding="utf-8",
    )
    provider = StockQueryIntradayReplayBarProvider(
        sqs,
        microstructure_dir=tmp_path,
        max_orderbook_age_sec=120,
    )

    bar = await provider.get_bar(
        signal=_signal(price=71_100), date_ymd="20260721", side="BUY"
    )

    assert bar.bid is None
    assert bar.ask is None


@pytest.mark.asyncio
async def test_replay_provider_skips_manifest_invalid_date(tmp_path):
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"date": "20260721", "time": "101500", "price": "71100"},
    ]
    (tmp_path / "replay_orderbook_intraday_20260721.json").write_text(
        json.dumps({
            "005930": [
                {"time": "101430", "ask_price": 71100, "bid_price": 71000},
            ]
        }),
        encoding="utf-8",
    )
    (tmp_path / "microstructure_quality_manifest.json").write_text(
        json.dumps({"invalid_dates": ["20260721"], "valid_dates": []}),
        encoding="utf-8",
    )
    provider = StockQueryIntradayReplayBarProvider(
        sqs,
        microstructure_dir=tmp_path,
    )

    bar = await provider.get_bar(
        signal=_signal(price=71_100), date_ymd="20260721", side="BUY"
    )

    assert bar.bid is None
    assert bar.ask is None


@pytest.mark.asyncio
async def test_replay_provider_prefers_date_quality_sidecar_over_stale_manifest(tmp_path):
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"date": "20260721", "time": "101500", "price": "71100"},
    ]
    (tmp_path / "replay_orderbook_intraday_20260721.json").write_text(
        json.dumps({
            "005930": [
                {"time": "101430", "ask_price": 71100, "bid_price": 71000},
            ]
        }),
        encoding="utf-8",
    )
    (tmp_path / "replay_quality_20260721.json").write_text(
        json.dumps({"valid_for_backtest": True, "passed": True}),
        encoding="utf-8",
    )
    (tmp_path / "microstructure_quality_manifest.json").write_text(
        json.dumps({"invalid_dates": ["20260721"], "valid_dates": []}),
        encoding="utf-8",
    )
    provider = StockQueryIntradayReplayBarProvider(
        sqs,
        microstructure_dir=tmp_path,
    )

    bar = await provider.get_bar(
        signal=_signal(price=71_100), date_ymd="20260721", side="BUY"
    )

    assert bar.bid == 71_000
    assert bar.ask == 71_100


@pytest.mark.asyncio
async def test_replay_provider_uses_quality_gated_real_capture_fixture():
    """2026-09-29 실캡처 일부가 분봉+호가 replay 체결 입력으로 재생된다."""
    capture = json.loads(
        (REAL_CAPTURE_FIXTURE_DIR / "replay_microstructure_20260929.json").read_text(
            encoding="utf-8"
        )
    )
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = capture["intraday_minutes"]["011200"]
    provider = StockQueryIntradayReplayBarProvider(
        sqs,
        microstructure_dir=REAL_CAPTURE_FIXTURE_DIR,
    )

    bar = await provider.get_bar(
        signal=_signal(code="011200", price=21_300),
        date_ymd="20260929",
        side="BUY",
        execution_policy="next_bar",
    )

    assert bar.timestamp == "20260929 090100"
    assert (bar.open, bar.high, bar.low, bar.close) == (21_200, 21_350, 21_200, 21_300)
    assert (bar.bid, bar.ask) == (21_300, 21_350)


@pytest.mark.asyncio
async def test_replay_provider_selects_next_bar_after_signal_bar_when_policy_requests_it():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {
            "stck_bsop_date": "20260501",
            "stck_cntg_hour": "090000",
            "stck_oprc": "70600",
            "stck_hgpr": "71000",
            "stck_lwpr": "70400",
            "stck_prpr": "70500",
            "cntg_vol": "100",
        },
        {
            "stck_bsop_date": "20260501",
            "stck_cntg_hour": "090100",
            "stck_oprc": "70500",
            "stck_hgpr": "70600",
            "stck_lwpr": "70100",
            "stck_prpr": "70200",
            "cntg_vol": "200",
        },
    ]
    provider = StockQueryIntradayReplayBarProvider(sqs)

    bar = await provider.get_bar(
        signal=_signal(price=70_500),
        date_ymd="20260501",
        side="BUY",
        execution_policy=BacktestExecutionBarPolicy.NEXT_BAR,
    )

    assert bar.timestamp == "20260501 090100"
    assert bar.open == 70_500


@pytest.mark.asyncio
async def test_replay_provider_uses_close_for_missing_ohlc_fields():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"date": "20260501", "time": "090000", "price": "70000", "volume": "3"},
    ]
    provider = StockQueryIntradayReplayBarProvider(sqs)

    bar = await provider.get_bar(signal=_signal(price=70_000), date_ymd="20260501", side="BUY")

    assert bar.open == 70_000
    assert bar.high == 70_000
    assert bar.low == 70_000
    assert bar.close == 70_000
    assert bar.volume == 3


@pytest.mark.asyncio
async def test_replay_provider_returns_last_bar_when_limit_is_not_reached():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"stck_bsop_date": "20260501", "stck_cntg_hour": "090000", "stck_prpr": "71000"},
        {"stck_bsop_date": "20260501", "stck_cntg_hour": "090100", "stck_prpr": "72000"},
    ]
    provider = StockQueryIntradayReplayBarProvider(sqs)

    bar = await provider.get_bar(signal=_signal(price=70_000), date_ymd="20260501", side="BUY")

    assert bar.timestamp == "20260501 090100"
    assert bar.close == 72_000


@pytest.mark.asyncio
async def test_replay_provider_does_not_treat_signal_audit_data_as_minute_fields():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"stck_bsop_date": "20260501", "stck_cntg_hour": "090000", "stck_prpr": "70000"},
    ]
    provider = StockQueryIntradayReplayBarProvider(sqs)
    signal = _signal(price=70_000)
    signal.required_data = ["current_price", "execution_strength", "daily_ohlcv"]

    bar = await provider.get_bar(signal=signal, date_ymd="20260501", side="BUY")

    assert bar.close == 70_000


@pytest.mark.asyncio
async def test_replay_provider_caches_rows_by_code_date_and_session():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"stck_bsop_date": "20260501", "stck_cntg_hour": "090000", "stck_prpr": "70000"},
    ]
    provider = StockQueryIntradayReplayBarProvider(sqs)

    await provider.get_bar(signal=_signal(price=70_000), date_ymd="20260501", side="BUY")
    await provider.get_bar(signal=_signal(price=70_000), date_ymd="20260501", side="SELL")

    sqs.get_day_intraday_minutes_list.assert_awaited_once_with(
        "005930",
        date_ymd="20260501",
        session="REGULAR",
    )


@pytest.mark.asyncio
async def test_period_runner_uses_stock_query_replay_provider_end_to_end():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.side_effect = [
        [
            {"stck_bsop_date": "20260501", "stck_cntg_hour": "090000", "stck_prpr": "70000", "cntg_vol": "100"},
        ],
        [
            {"stck_bsop_date": "20260502", "stck_cntg_hour": "100000", "stck_prpr": "75000", "cntg_vol": "100"},
        ],
    ]
    runner = BacktestPeriodRunner(
        strategy=FakeStrategy(),
        bar_provider=StockQueryIntradayReplayBarProvider(sqs),
        ledger=BacktestPortfolioLedger(initial_cash=1_000_000),
    )

    result = await runner.run(["20260501", "20260502"])

    assert [r.order.side.value for r in result.execution_reports] == ["BUY", "SELL"]
    assert result.execution_reports[0].fill_price == 70_000
    assert result.execution_reports[1].fill_price == 75_000
    assert result.portfolio["realized_net_pnl"] > 0


@pytest.mark.asyncio
async def test_replay_provider_raises_when_no_intraday_rows():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = []
    provider = StockQueryIntradayReplayBarProvider(sqs)

    with pytest.raises(ValueError, match="intraday rows not found"):
        await provider.get_bar(signal=_signal(price=70_000), date_ymd="20260501", side="BUY")


@pytest.mark.asyncio
async def test_stock_query_backtest_replay_service_synthesizes_current_price_with_program_daily():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {
            "stck_bsop_date": "20260501",
            "stck_cntg_hour": "090000",
            "stck_oprc": "70000",
            "stck_hgpr": "71000",
            "stck_lwpr": "69500",
            "stck_prpr": "70500",
            "cntg_vol": "10",
        },
        {
            "stck_bsop_date": "20260501",
            "stck_cntg_hour": "091000",
            "stck_oprc": "70600",
            "stck_hgpr": "72000",
            "stck_lwpr": "70400",
            "stck_prpr": "71800",
            "cntg_vol": "20",
            "stck_sdpr": "69000",
        },
    ]
    program_provider = AsyncMock()
    program_provider.get_program_trade_by_stock_daily.return_value = {
        "stck_bsop_date": "20260501",
        "whol_smtn_ntby_qty": "30000",
    }
    replay = StockQueryBacktestReplayService(sqs, program_provider=program_provider)
    replay.set_backtest_date("20260501")

    response = await replay.get_current_price("005930")

    output = response.data["output"]
    assert response.rt_cd == "0"
    assert output["stck_prpr"] == "71800"
    assert output["stck_oprc"] == "70000"
    assert output["stck_hgpr"] == "72000"
    assert output["stck_lwpr"] == "69500"
    assert output["acml_vol"] == "30"
    assert output["stck_sdpr"] == "69000"
    assert output["prdy_vrss"] == "2800"
    assert output["prdy_vrss_sign"] == "2"
    assert output["pgtr_ntby_qty"] == "30000"
    sqs.get_current_price.assert_not_awaited()
    program_provider.get_program_trade_by_stock_daily.assert_awaited_once_with("005930", "20260501")


@pytest.mark.asyncio
async def test_stock_query_backtest_replay_service_replays_execution_strength_from_intraday_rows():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"stck_bsop_date": "20260501", "stck_cntg_hour": "090000", "stck_prpr": "70000", "cntg_vol": "10", "tday_rltv": "121.5"},
        {"stck_bsop_date": "20260501", "stck_cntg_hour": "091000", "stck_prpr": "71000", "cntg_vol": "10", "execution_strength": "132.4"},
    ]
    replay = StockQueryBacktestReplayService(sqs)
    replay.set_backtest_date("20260501")

    response = await replay.get_stock_conclusion("005930")

    assert response.rt_cd == "0"
    assert response.data["output"] == [{"tday_rltv": "132.4"}]
    sqs.get_stock_conclusion.assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_replay_uses_captured_minutes_and_point_in_time_strength(tmp_path):
    _write_microstructure_capture(tmp_path / "replay_microstructure_20260501.json")
    sqs = AsyncMock()
    clock = BacktestMarketClock()
    clock.set_backtest_datetime(datetime(2026, 5, 1, 9, 1, 0))
    replay = StockQueryBacktestReplayService(
        sqs,
        market_clock=clock,
        microstructure_dir=tmp_path,
    )
    replay.set_backtest_date("20260501")

    price = await replay.get_current_price("005930")
    conclusion = await replay.get_stock_conclusion("005930")
    rows = await replay.get_day_intraday_minutes_list("005930")

    assert price.data["output"]["stck_prpr"] == "70100"
    assert price.data["output"]["pgtr_ntby_qty"] == "0"
    assert conclusion.data["output"] == [{"tday_rltv": "101.5"}]
    assert [row["stck_cntg_hour"] for row in rows] == ["090000", "090100"]
    sqs.get_day_intraday_minutes_list.assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_replay_rejects_zero_volume_capture_at_cutoff(tmp_path):
    path = tmp_path / "replay_microstructure_20260501.json"
    _write_microstructure_capture(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload["intraday_minutes"]["005930"]
    rows[0]["cntg_vol"] = rows[1]["cntg_vol"] = "0"
    path.write_text(json.dumps(payload), encoding="utf-8")
    sqs = AsyncMock()
    clock = BacktestMarketClock()
    clock.set_backtest_datetime(datetime(2026, 5, 1, 9, 1, 0))
    replay = StockQueryBacktestReplayService(sqs, market_clock=clock, microstructure_dir=tmp_path)
    replay.set_backtest_date("20260501")

    assert (await replay.get_current_price("005930")).rt_cd != ErrorCode.SUCCESS.value
    assert await replay.get_day_intraday_minutes_list("005930") == []
    sqs.get_day_intraday_minutes_list.assert_not_awaited()

    # The first real trade at 09:02 makes the point-in-time price available.
    clock.set_backtest_datetime(datetime(2026, 5, 1, 9, 2, 0))
    assert (await replay.get_current_price("005930")).data["output"]["stck_prpr"] == "70200"


@pytest.mark.asyncio
async def test_stock_query_replay_uses_point_in_time_program_capture_without_live_fallback(tmp_path):
    _write_microstructure_capture(tmp_path / "replay_microstructure_20260501.json")
    payload_path = tmp_path / "replay_microstructure_20260501.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["program_trades_intraday"] = {
        "005930": [
            {"time": "090030", "program_net_buy_qty": 100},
            {"time": "090130", "program_net_buy_qty": 250},
        ]
    }
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    sqs = AsyncMock()
    program_provider = AsyncMock()
    clock = BacktestMarketClock()
    clock.set_backtest_datetime(datetime(2026, 5, 1, 9, 1, 0))
    replay = StockQueryBacktestReplayService(
        sqs,
        program_provider=program_provider,
        market_clock=clock,
        microstructure_dir=tmp_path,
    )
    replay.set_backtest_date("20260501")

    response = await replay.get_current_price("005930")

    assert response.data["output"]["pgtr_ntby_qty"] == "100"
    program_provider.get_program_trade_by_stock_daily.assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_replay_does_not_fetch_live_program_data_when_capture_has_no_series(tmp_path):
    _write_microstructure_capture(tmp_path / "replay_microstructure_20260501.json")
    sqs = AsyncMock()
    program_provider = AsyncMock()
    replay = StockQueryBacktestReplayService(
        sqs,
        program_provider=program_provider,
        microstructure_dir=tmp_path,
    )
    replay.set_backtest_date("20260501")

    response = await replay.get_current_price("005930")

    assert response.data["output"]["pgtr_ntby_qty"] == "0"
    program_provider.get_program_trade_by_stock_daily.assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_replay_handles_current_price_view_without_live_service(tmp_path):
    _write_microstructure_capture(tmp_path / "replay_microstructure_20260501.json")
    sqs = AsyncMock()
    clock = BacktestMarketClock()
    clock.set_backtest_datetime(datetime(2026, 5, 1, 9, 1, 0))
    replay = StockQueryBacktestReplayService(
        sqs,
        market_clock=clock,
        microstructure_dir=tmp_path,
    )
    replay.set_backtest_date("20260501")

    response = await replay.handle_get_current_stock_price(
        "005930",
        caller="LarryWilliamsVBO",
        allow_snapshot=False,
    )

    assert response.rt_cd == ErrorCode.SUCCESS.value
    assert response.data == {
        "code": "005930",
        "price": "70100",
        "change": "1100",
        "rate": "1.59",
        "sign": "+",
        "acml_tr_pbmn": "2102000",
        "acml_vol": "30",
        "pgtr_ntby_qty": "0",
        "open": "69900",
        "high": "70200",
        "low": "69800",
        "prev_close": "69000",
    }
    sqs.handle_get_current_stock_price.assert_not_awaited()
    sqs.get_day_intraday_minutes_list.assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_replay_does_not_fall_back_for_code_missing_from_capture(tmp_path):
    _write_microstructure_capture(tmp_path / "replay_microstructure_20260501.json")
    sqs = AsyncMock()
    replay = StockQueryBacktestReplayService(sqs, microstructure_dir=tmp_path)
    replay.set_backtest_date("20260501")

    response = await replay.get_current_price("000660")

    assert response.rt_cd == ErrorCode.EMPTY_VALUES.value
    sqs.get_day_intraday_minutes_list.assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_replay_falls_back_when_capture_date_is_unavailable(tmp_path):
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"stck_bsop_date": "20260502", "stck_cntg_hour": "090000", "stck_prpr": "80000", "cntg_vol": "10"}
    ]
    replay = StockQueryBacktestReplayService(sqs, microstructure_dir=tmp_path)
    replay.set_backtest_date("20260502")

    response = await replay.get_current_price("005930")

    assert response.data["output"]["stck_prpr"] == "80000"
    sqs.get_day_intraday_minutes_list.assert_awaited_once_with(
        "005930", date_ymd="20260502", session="REGULAR"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method_name", "kwargs"),
    [
        ("get_top_trading_value_stocks", {}),
        ("get_top_rise_fall_stocks", {"rise": True}),
        ("get_top_volume_stocks", {}),
    ],
)
async def test_stock_query_replay_blocks_live_rankings_for_captured_date(
    tmp_path, method_name, kwargs
):
    _write_microstructure_capture(tmp_path / "replay_microstructure_20260501.json")
    sqs = AsyncMock()
    replay = StockQueryBacktestReplayService(sqs, microstructure_dir=tmp_path)
    replay.set_backtest_date("20260501")

    response = await getattr(replay, method_name)(**kwargs)

    assert response.rt_cd == ErrorCode.SUCCESS.value
    assert response.data == []
    getattr(sqs, method_name).assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_replay_delegates_live_ranking_without_capture(tmp_path):
    sqs = AsyncMock()
    expected = ResCommonResponse(
        rt_cd=ErrorCode.SUCCESS.value,
        msg1="ok",
        data=[{"code": "005930"}],
    )
    sqs.get_top_volume_stocks.return_value = expected
    replay = StockQueryBacktestReplayService(sqs, microstructure_dir=tmp_path)
    replay.set_backtest_date("20260502")

    response = await replay.get_top_volume_stocks(limit=20)

    assert response is expected
    sqs.get_top_volume_stocks.assert_awaited_once_with(limit=20)


@pytest.mark.asyncio
async def test_stock_query_replay_uses_local_daily_rows_for_captured_date(tmp_path):
    _write_microstructure_capture(tmp_path / "replay_microstructure_20260501.json")
    sqs = AsyncMock()
    local_ohlcv = AsyncMock()
    local_ohlcv.get_ohlcv_until.return_value = [
        {"date": "20260429", "close": 69000},
        {"date": "20260430", "close": 70000},
    ]
    replay = StockQueryBacktestReplayService(
        sqs,
        microstructure_dir=tmp_path,
        local_ohlcv_provider=local_ohlcv,
    )
    replay.set_backtest_date("20260501")

    response = await replay.get_recent_daily_ohlcv("005930", limit=2)

    assert response.rt_cd == ErrorCode.SUCCESS.value
    assert [row["date"] for row in response.data] == ["20260429", "20260430"]
    local_ohlcv.get_ohlcv_until.assert_awaited_once_with(
        "005930", end_date="20260501", limit=2
    )
    sqs.get_recent_daily_ohlcv.assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_replay_does_not_fetch_remote_daily_rows_for_captured_date(tmp_path):
    _write_microstructure_capture(tmp_path / "replay_microstructure_20260501.json")
    sqs = AsyncMock()
    local_ohlcv = AsyncMock()
    local_ohlcv.get_ohlcv_until.return_value = []
    replay = StockQueryBacktestReplayService(
        sqs,
        microstructure_dir=tmp_path,
        local_ohlcv_provider=local_ohlcv,
    )
    replay.set_backtest_date("20260501")

    response = await replay.get_recent_daily_ohlcv("000660", limit=60)

    assert response.rt_cd == ErrorCode.EMPTY_VALUES.value
    assert response.data == []
    sqs.get_recent_daily_ohlcv.assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_replay_rejects_malformed_existing_capture(tmp_path):
    capture_path = tmp_path / "replay_microstructure_20260501.json"
    capture_path.write_text(
        json.dumps({"intraday_minutes": ["invalid"]}),
        encoding="utf-8",
    )
    sqs = AsyncMock()
    replay = StockQueryBacktestReplayService(sqs, microstructure_dir=tmp_path)
    replay.set_backtest_date("20260501")

    with pytest.raises(ValueError, match="invalid microstructure replay capture"):
        await replay.get_current_price("005930")

    sqs.get_day_intraday_minutes_list.assert_not_awaited()


@pytest.mark.asyncio
async def test_stock_query_backtest_replay_service_cuts_rows_at_replay_clock_time():
    sqs = AsyncMock()
    sqs.get_day_intraday_minutes_list.return_value = [
        {"stck_bsop_date": "20260501", "stck_cntg_hour": "090000", "stck_prpr": "70000", "cntg_vol": "10"},
        {"stck_bsop_date": "20260501", "stck_cntg_hour": "090300", "stck_prpr": "70300", "cntg_vol": "10", "tday_rltv": "110.0"},
        {"stck_bsop_date": "20260501", "stck_cntg_hour": "090400", "stck_prpr": "70400", "cntg_vol": "10", "tday_rltv": "150.0"},
    ]
    clock = BacktestMarketClock()
    clock.set_backtest_datetime(datetime(2026, 5, 1, 9, 3, 0))
    replay = StockQueryBacktestReplayService(sqs, market_clock=clock)
    replay.set_backtest_date("20260501")

    price_resp = await replay.get_current_price("005930")
    conclusion_resp = await replay.get_stock_conclusion("005930")
    rows = await replay.get_day_intraday_minutes_list("005930", date_ymd="20260501")

    assert price_resp.data["output"]["stck_prpr"] == "70300"
    assert conclusion_resp.data["output"] == [{"tday_rltv": "110.0"}]
    assert [row["stck_cntg_hour"] for row in rows] == ["090000", "090300"]


@pytest.mark.asyncio
async def test_stock_query_backtest_replay_service_uses_backtest_date_for_recent_daily_ohlcv():
    sqs = AsyncMock()
    sqs.get_recent_daily_ohlcv.return_value = "delegated"
    replay = StockQueryBacktestReplayService(sqs)
    replay.set_backtest_date("20260501")

    result = await replay.get_recent_daily_ohlcv("005930", limit=60)

    assert result == "delegated"
    sqs.get_recent_daily_ohlcv.assert_awaited_once_with("005930", limit=60, end_date="20260501")


@pytest.mark.asyncio
async def test_daily_mtm_provider_returns_only_intermediate_holding_daily_bars():
    sqs = AsyncMock()
    sqs.get_recent_daily_ohlcv.return_value = ResCommonResponse(
        rt_cd="0",
        msg1="OK",
        data=[
            {"date": "20260501", "open": "10000", "high": "11000", "low": "9900", "close": "10500", "volume": "10"},
            {"date": "20260502", "open": "10600", "high": "12000", "low": "10100", "close": "11800", "volume": "20"},
            {"date": "20260503", "open": "11700", "high": "11900", "low": "9700", "close": "9800", "volume": "30"},
            {"date": "20260504", "open": "9900", "high": "10000", "low": "9500", "close": "9600", "volume": "40"},
        ],
    )
    provider = StockQueryDailyMtmBarProvider(sqs)

    bars = await provider.get_holding_bars(
        code="005930",
        start_ymd="20260501",
        end_ymd="20260504",
    )

    assert [bar.timestamp for bar in bars] == ["20260502", "20260503"]
    assert bars[0].open == 10_600
    assert bars[0].high == 12_000
    assert bars[1].low == 9_700
    assert bars[1].close == 9_800
    assert bars[1].volume == 30
    sqs.get_recent_daily_ohlcv.assert_awaited_once_with(
        "005930",
        limit=14,
        end_date="20260504",
    )


# ─────────────────────────────────────────────────────────────
# R-1 연결층 3a: 상폐 OHLCV fallback (opt-in delisted_ohlcv_store)
# ─────────────────────────────────────────────────────────────
def _empty_daily_resp():
    return ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="empty", data=[])


def _delisted_store(rows):
    return DelistedOhlcvStore({"900100": rows})


@pytest.mark.asyncio
async def test_recent_daily_ohlcv_falls_back_to_delisted_store_when_primary_empty():
    sqs = AsyncMock()
    sqs.get_recent_daily_ohlcv.return_value = _empty_daily_resp()
    store = _delisted_store([
        {"date": "2026-03-10", "open": 1, "high": 2, "low": 1, "close": 2, "volume": 5},
        {"date": "2026-03-11", "open": 2, "high": 3, "low": 2, "close": 3, "volume": 6},
    ])
    replay = StockQueryBacktestReplayService(sqs, delisted_ohlcv_store=store)
    replay.set_backtest_date("20260311")

    resp = await replay.get_recent_daily_ohlcv("900100", limit=60)
    assert resp.rt_cd == ErrorCode.SUCCESS.value
    assert [r["date"] for r in resp.data] == ["20260310", "20260311"]


@pytest.mark.asyncio
async def test_recent_daily_ohlcv_prefers_primary_and_skips_store_when_present():
    sqs = AsyncMock()
    primary = ResCommonResponse(
        rt_cd=ErrorCode.SUCCESS.value, msg1="ok",
        data=[{"date": "20260311", "close": 100}],
    )
    sqs.get_recent_daily_ohlcv.return_value = primary

    class _BoomStore:
        def get_daily_rows(self, *a, **k):  # pragma: no cover - 호출되면 실패
            raise AssertionError("primary 데이터가 있으면 store 를 조회하면 안 된다")

    replay = StockQueryBacktestReplayService(sqs, delisted_ohlcv_store=_BoomStore())
    replay.set_backtest_date("20260311")

    resp = await replay.get_recent_daily_ohlcv("005930", limit=60)
    assert resp is primary


@pytest.mark.asyncio
async def test_recent_daily_ohlcv_without_store_is_unchanged():
    sqs = AsyncMock()
    sqs.get_recent_daily_ohlcv.return_value = _empty_daily_resp()
    replay = StockQueryBacktestReplayService(sqs)
    replay.set_backtest_date("20260311")

    resp = await replay.get_recent_daily_ohlcv("900100", limit=60)
    assert resp.data == []  # fallback 없음


@pytest.mark.asyncio
async def test_recent_daily_ohlcv_returns_primary_when_store_also_empty():
    sqs = AsyncMock()
    empty = _empty_daily_resp()
    sqs.get_recent_daily_ohlcv.return_value = empty
    replay = StockQueryBacktestReplayService(sqs, delisted_ohlcv_store=DelistedOhlcvStore({}))
    replay.set_backtest_date("20260311")

    resp = await replay.get_recent_daily_ohlcv("900100", limit=60)
    assert resp is empty


@pytest.mark.asyncio
async def test_recent_daily_ohlcv_fallback_applies_limit_and_end_date():
    sqs = AsyncMock()
    sqs.get_recent_daily_ohlcv.return_value = _empty_daily_resp()
    store = _delisted_store([
        {"date": "2026-03-09", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1},
        {"date": "2026-03-10", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1},
        {"date": "2026-03-11", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1},
    ])
    replay = StockQueryBacktestReplayService(sqs, delisted_ohlcv_store=store)

    resp = await replay.get_recent_daily_ohlcv("900100", limit=2, end_date="20260310")
    assert [r["date"] for r in resp.data] == ["20260309", "20260310"]
