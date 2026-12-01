from types import SimpleNamespace
from unittest.mock import AsyncMock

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
