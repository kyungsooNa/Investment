from types import SimpleNamespace
from unittest.mock import AsyncMock
from datetime import date, timedelta

import pytest

from common.overseas_types import OverseasExchange
from services.overseas_candidate_service import OverseasIntradayOhlcvCache


@pytest.mark.asyncio
async def test_same_symbol_and_limit_are_fetched_once_per_polling_pass():
    response = SimpleNamespace(rt_cd="0", data=[{"date": "20261201"}])
    source = SimpleNamespace(get_recent_daily_ohlcv=AsyncMock(return_value=response))
    cache = OverseasIntradayOhlcvCache(source)

    first = await cache.get_recent_daily_ohlcv("AAPL", limit=60, exchange=OverseasExchange.NASD)
    second = await cache.get_recent_daily_ohlcv("AAPL", limit=60, exchange=OverseasExchange.NASD)

    assert first is second is response
    source.get_recent_daily_ohlcv.assert_awaited_once()

    cache.clear()
    await cache.get_recent_daily_ohlcv("AAPL", limit=60, exchange=OverseasExchange.NASD)
    assert source.get_recent_daily_ohlcv.await_count == 2


async def test_liquidity_scoring_primes_short_history_and_long_strategies_share_pages():
    rows = [{"date": (date(2026, 1, 1) + timedelta(days=i)).strftime("%Y%m%d")} for i in range(260)]
    source = SimpleNamespace(get_recent_daily_ohlcv=AsyncMock(side_effect=[
        SimpleNamespace(rt_cd="0", data=rows[-100:]),
        SimpleNamespace(rt_cd="0", data=rows[:-100]),
    ]))
    cache = OverseasIntradayOhlcvCache(source)
    exchange = OverseasExchange.NASD

    assert (await cache.get_recent_daily_ohlcv("AAPL", limit=5, exchange=exchange)).data == rows[-5:]
    assert (await cache.get_recent_daily_ohlcv("AAPL", limit=60, exchange=exchange)).data == rows[-60:]
    assert (await cache.get_recent_daily_ohlcv("AAPL", limit=210, exchange=exchange)).data == rows[-210:]
    assert (await cache.get_recent_daily_ohlcv("AAPL", limit=260, exchange=exchange)).data == rows
    assert source.get_recent_daily_ohlcv.await_count == 2
    assert source.get_recent_daily_ohlcv.await_args_list[0].kwargs["limit"] == 100
    assert source.get_recent_daily_ohlcv.await_args_list[1].kwargs == {
        "limit": 160, "exchange": exchange, "end_date": rows[-101]["date"],
    }


async def test_long_history_failure_preserves_short_cache_and_can_retry():
    rows = [{"date": (date(2026, 1, 1) + timedelta(days=i)).strftime("%Y%m%d")} for i in range(260)]
    source = SimpleNamespace(get_recent_daily_ohlcv=AsyncMock(side_effect=[
        SimpleNamespace(rt_cd="0", data=rows[-100:]),
        SimpleNamespace(rt_cd="1", data=[]),
        SimpleNamespace(rt_cd="0", data=rows[:-100]),
    ]))
    cache = OverseasIntradayOhlcvCache(source)
    exchange = OverseasExchange.NASD
    await cache.get_recent_daily_ohlcv("AAPL", limit=5, exchange=exchange)
    assert (await cache.get_recent_daily_ohlcv("AAPL", limit=210, exchange=exchange)).data == rows[-100:]
    assert (await cache.get_recent_daily_ohlcv("AAPL", limit=60, exchange=exchange)).data == rows[-60:]
    assert (await cache.get_recent_daily_ohlcv("AAPL", limit=260, exchange=exchange)).data == rows
    assert source.get_recent_daily_ohlcv.await_count == 3


@pytest.mark.asyncio
async def test_failed_or_empty_result_is_retried():
    source = SimpleNamespace(get_recent_daily_ohlcv=AsyncMock(side_effect=[
        SimpleNamespace(rt_cd="1", data=[]),
        SimpleNamespace(rt_cd="0", data=[{"date": "20261201"}]),
    ]))
    cache = OverseasIntradayOhlcvCache(source)

    await cache.get_recent_daily_ohlcv("AAPL", limit=60, exchange=OverseasExchange.NASD)
    await cache.get_recent_daily_ohlcv("AAPL", limit=60, exchange=OverseasExchange.NASD)

    assert source.get_recent_daily_ohlcv.await_count == 2
