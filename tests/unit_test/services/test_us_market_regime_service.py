"""미장 국면(마켓타이밍) 판정 서비스 테스트.

국내 MarketRegimeService 가 KOSPI/KOSDAQ 지수를 쓰는 것과 달리, 미장은 KIS 에
해외 지수 TR 이 없어 프록시 ETF(QQQ) 일봉으로 같은 MA 추세 로직을 돌린다.
"""
import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytz

from common.overseas_types import OverseasExchange
from common.types import ErrorCode, ResCommonResponse
from services.us_market_regime_service import USMarketRegimeConfig, USMarketRegimeService


NY = pytz.timezone("America/New_York")


def _ok(data):
    return ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=data)


def _bars(closes, start_day=1):
    """종가 리스트를 오름차순 일봉 rows 로 만든다 (2026-06월 기준)."""
    return [
        {"date": f"202606{start_day + i:02d}", "open": c, "high": c, "low": c, "close": c, "volume": 1000}
        for i, c in enumerate(closes)
    ]


def _dated_bars(closes, last_date):
    rows = _bars(closes)
    first_date = last_date - timedelta(days=len(rows) - 1)
    for index, row in enumerate(rows):
        row["date"] = (first_date + timedelta(days=index)).strftime("%Y%m%d")
    return rows


def _svc(closes=None, *, calendar=None, notification_service=None, now=None, rows=None):
    sqs = MagicMock()
    if rows is None:
        rows = _bars(closes if closes is not None else [])
    sqs.get_recent_daily_ohlcv = AsyncMock(return_value=_ok(rows))

    clock = MagicMock()
    clock.get_current_kst_time.return_value = now or NY.localize(datetime(2026, 6, 30, 20, 0))
    clock.is_market_operating_hours.return_value = False
    clock.get_market_open_time.return_value = NY.localize(datetime(2026, 6, 30, 9, 30))

    service = USMarketRegimeService(
        stock_query_service=sqs,
        market_clock=clock,
        us_market_calendar_service=calendar,
        notification_service=notification_service,
        logger=MagicMock(),
    )
    return service, sqs, clock


# ── 데이터 소스 ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_classify_queries_qqq_on_nasd_via_overseas_ohlcv():
    """국내 지수 API가 아니라 해외 일봉 API로 QQQ/NASD를 조회해야 한다."""
    service, sqs, _ = _svc([100.0] * 30)

    await service.classify("US")

    sqs.get_recent_daily_ohlcv.assert_awaited()
    kwargs = sqs.get_recent_daily_ohlcv.await_args.kwargs
    args = sqs.get_recent_daily_ohlcv.await_args.args
    symbol = args[0] if args else kwargs.get("stock_code")
    assert symbol == "QQQ"
    assert kwargs["exchange"] == OverseasExchange.NASD


@pytest.mark.asyncio
async def test_proxy_symbol_is_configurable():
    sqs = MagicMock()
    sqs.get_recent_daily_ohlcv = AsyncMock(return_value=_ok(_bars([100.0] * 30)))
    clock = MagicMock()
    clock.get_current_kst_time.return_value = NY.localize(datetime(2026, 6, 30, 20, 0))
    clock.is_market_operating_hours.return_value = False
    clock.get_market_open_time.return_value = NY.localize(datetime(2026, 6, 30, 9, 30))

    service = USMarketRegimeService(
        stock_query_service=sqs,
        market_clock=clock,
        config=USMarketRegimeConfig(proxy_symbol="SPY", proxy_exchange=OverseasExchange.AMEX),
        logger=MagicMock(),
    )
    await service.classify("US")

    args = sqs.get_recent_daily_ohlcv.await_args.args
    kwargs = sqs.get_recent_daily_ohlcv.await_args.kwargs
    assert (args[0] if args else kwargs.get("stock_code")) == "SPY"
    assert kwargs["exchange"] == OverseasExchange.AMEX


@pytest.mark.asyncio
async def test_unknown_market_raises():
    service, _, _ = _svc([100.0] * 30)
    with pytest.raises(ValueError):
        await service.classify("KOSPI")


# ── 국면 판정 ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_rising_ma_is_bull():
    """꾸준한 우상향이면 bull / is_rising=True."""
    service, _, _ = _svc([100.0 + i for i in range(30)])

    snap = await service.classify("US")

    assert snap.market == "US"
    assert snap.is_rising is True
    assert snap.regime_label == "bull"


@pytest.mark.asyncio
async def test_hard_declining_ma_is_bear():
    """MA가 급락하면 bear / is_rising=False."""
    service, _, _ = _svc([200.0 - i * 3 for i in range(30)])

    snap = await service.classify("US")

    assert snap.is_rising is False
    assert snap.regime_label == "bear"
    assert snap.fail_detail


@pytest.mark.asyncio
async def test_is_bull_us_shortcut():
    service, _, _ = _svc([100.0 + i for i in range(30)])
    assert await service.is_bull_us() is True


@pytest.mark.asyncio
async def test_insufficient_data_is_fail_closed():
    """일봉이 모자라면 진입을 허용하지 않는다(fail-closed)."""
    service, _, _ = _svc([100.0] * 5)

    snap = await service.classify("US")

    assert snap.is_rising is False
    assert snap.fail_detail == "insufficient data"


@pytest.mark.asyncio
async def test_ohlcv_api_failure_is_fail_closed():
    sqs = MagicMock()
    sqs.get_recent_daily_ohlcv = AsyncMock(
        return_value=ResCommonResponse(rt_cd=ErrorCode.API_ERROR.value, msg1="err", data=None)
    )
    clock = MagicMock()
    clock.get_current_kst_time.return_value = NY.localize(datetime(2026, 6, 30, 20, 0))
    clock.is_market_operating_hours.return_value = False
    clock.get_market_open_time.return_value = NY.localize(datetime(2026, 6, 30, 9, 30))
    service = USMarketRegimeService(
        stock_query_service=sqs, market_clock=clock, logger=MagicMock(),
    )

    snap = await service.classify("US")
    assert snap.is_rising is False


@pytest.mark.asyncio
async def test_classify_is_cached_per_us_date():
    service, sqs, _ = _svc([100.0 + i for i in range(30)])

    await service.classify("US")
    await service.classify("US")

    assert sqs.get_recent_daily_ohlcv.await_count == 1


@pytest.mark.asyncio
async def test_stale_qqq_bar_blocks_us_entry_during_session():
    calendar = MagicMock()
    calendar.is_trading_day.return_value = True
    calendar.get_close_time_str.return_value = "16:00"
    service, _, _ = _svc(
        calendar=calendar,
        now=NY.localize(datetime(2026, 6, 30, 10, 0)),
        rows=_dated_bars([100.0 + i for i in range(30)], datetime(2026, 6, 26)),
    )

    snap = await service.classify("US")

    assert snap.is_rising is False
    assert snap.data_date == "20260626"
    assert "stale" in snap.fail_detail


@pytest.mark.asyncio
async def test_us_regime_refetches_after_close_on_same_market_date():
    calendar = MagicMock()
    calendar.is_trading_day.return_value = True
    calendar.get_close_time_str.return_value = "16:00"
    service, sqs, clock = _svc(
        calendar=calendar,
        now=NY.localize(datetime(2026, 6, 30, 10, 0)),
        rows=_dated_bars([100.0 + i for i in range(30)], datetime(2026, 6, 29)),
    )
    first = await service.classify("US")
    assert first.is_rising is True

    clock.get_current_kst_time.return_value = NY.localize(datetime(2026, 6, 30, 20, 0))
    sqs.get_recent_daily_ohlcv.return_value = _ok(
        _dated_bars([101.0 + i for i in range(30)], datetime(2026, 6, 30))
    )
    second = await service.classify("US")

    assert sqs.get_recent_daily_ohlcv.await_count == 2
    assert second.data_date == "20260630"


@pytest.mark.asyncio
async def test_us_regime_uses_early_close_for_data_freshness():
    calendar = MagicMock()
    calendar.is_trading_day.return_value = True
    calendar.get_close_time_str.return_value = "13:00"
    service, _, _ = _svc(
        calendar=calendar,
        now=NY.localize(datetime(2026, 7, 3, 14, 0)),
        rows=_dated_bars([100.0 + i for i in range(30)], datetime(2026, 7, 2)),
    )

    snap = await service.classify("US")

    assert snap.is_rising is False
    assert "20260703" in snap.fail_detail


# ── 미국 거래일 계산 ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_previous_trading_day_skips_us_holiday():
    """장중/개장 전 조회는 전 거래일까지만 본다 — 미국 휴장일을 건너뛰어야 한다."""
    calendar = MagicMock()
    calendar.get_close_time_str.return_value = "16:00"
    # 7/3(금)은 조기폐장이지만 거래일, 7/4(토)·7/5(일)은 휴장 가정
    calendar.is_trading_day.side_effect = lambda ds: ds not in {"20260705", "20260704"}

    now = NY.localize(datetime(2026, 7, 6, 9, 0))  # 월요일 개장 전
    service, sqs, clock = _svc([100.0 + i for i in range(30)], calendar=calendar, now=now)
    clock.is_market_operating_hours.return_value = False
    clock.get_market_open_time.return_value = NY.localize(datetime(2026, 7, 6, 9, 30))

    await service.classify("US")

    assert sqs.get_recent_daily_ohlcv.await_args.kwargs["end_date"] == "20260703"


@pytest.mark.asyncio
async def test_after_close_uses_today_as_end_date():
    """정규장 마감 후에는 당일 봉이 확정이므로 당일을 end_date 로 쓴다."""
    calendar = MagicMock()
    calendar.get_close_time_str.return_value = "16:00"
    calendar.is_trading_day.return_value = True
    now = NY.localize(datetime(2026, 6, 30, 20, 0))
    service, sqs, clock = _svc([100.0 + i for i in range(30)], calendar=calendar, now=now)
    clock.is_market_operating_hours.return_value = False
    clock.get_market_open_time.return_value = NY.localize(datetime(2026, 6, 30, 9, 30))

    await service.classify("US")

    assert sqs.get_recent_daily_ohlcv.await_args.kwargs["end_date"] == "20260630"


# ── 일일 갱신/알림 ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_refresh_market_timing_emits_notification_and_returns_state():
    notif = MagicMock()
    notif.emit = AsyncMock()
    service, sqs, _ = _svc([100.0 + i for i in range(30)], notification_service=notif)

    result = await service.refresh_market_timing(caller="us_market_timing_daily_update")

    assert result == {"US": True}
    notif.emit.assert_awaited_once()
    kwargs = notif.emit.await_args.kwargs
    assert "QQQ" in kwargs["message"]
    assert kwargs["metadata"]["event"] == "us_market_timing_updated"
    assert kwargs["metadata"]["market"] == "US"


@pytest.mark.asyncio
async def test_refresh_market_timing_invalidates_cache():
    service, sqs, _ = _svc([100.0 + i for i in range(30)])

    await service.classify("US")
    await service.refresh_market_timing()

    assert sqs.get_recent_daily_ohlcv.await_count == 2


@pytest.mark.asyncio
async def test_refresh_market_timing_without_notification_service_is_noop():
    service, _, _ = _svc([100.0 + i for i in range(30)])
    assert await service.refresh_market_timing() == {"US": True}


@pytest.mark.asyncio
async def test_refresh_market_timing_bear_message_has_reason():
    notif = MagicMock()
    notif.emit = AsyncMock()
    service, _, _ = _svc([200.0 - i * 3 for i in range(30)], notification_service=notif)

    result = await service.refresh_market_timing()

    assert result == {"US": False}
    message = notif.emit.await_args.kwargs["message"]
    assert "매수 부적합" in message


@pytest.mark.asyncio
async def test_bear_alert_estimates_next_qqq_close_needed_for_entry_gate():
    notif = MagicMock()
    notif.emit = AsyncMock()
    closes = [200.0] * 25 + [198.0] * 5
    service, _, _ = _svc(closes, notification_service=notif)

    snap = await service.classify("US")
    assert snap.is_rising is False
    assert snap.next_bull_close is not None
    assert snap.next_bull_close > snap.current_close
    assert service._would_be_rising_next_close(closes, snap.next_bull_close)
    assert not service._would_be_rising_next_close(closes, snap.next_bull_close - 0.01)

    await service.refresh_market_timing()
    kwargs = notif.emit.await_args.kwargs
    assert "미국장 장중 전략 신규 매수 차단" in kwargs["message"]
    assert f"{snap.next_bull_close:,.2f}" in kwargs["message"]
    assert "직전 종가 대비" in kwargs["message"]
    assert "QQQ" in kwargs["message"]
    assert "개별 전략 조건" in kwargs["message"]


@pytest.mark.asyncio
async def test_bear_alert_does_not_promise_next_day_recovery_after_hard_decline():
    notif = MagicMock()
    notif.emit = AsyncMock()
    service, _, _ = _svc([200.0] * 29 + [150.0], notification_service=notif)

    snap = await service.classify("US")
    assert snap.is_rising is False
    assert snap.next_bull_close is None

    await service.refresh_market_timing()
    message = notif.emit.await_args.kwargs["message"]
    assert "미국장 장중 전략 신규 매수 차단" in message
    assert "다음 거래일 종가만으로는 전환 불가" in message
    assert "직전 종가 대비" not in message
    assert "다음 종가 하한" in message
    assert "매수 재개 기준이 아님" in message
    assert "정확한 전환 종가" in message
    assert "재개 조건" in message
    assert "-0.10%" in message
    assert "회복 조건" in message
