import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from common.types import ResCommonResponse
from services.overseas_price_feed import OverseasPriceFeed


def _response(price=100, volume=200, rate=1.5):
    return ResCommonResponse(rt_cd="0", msg1="OK", data=SimpleNamespace(
        price=price, volume=volume, change_rate=rate,
    ))


async def test_same_symbol_and_exchange_coalesce_and_reuse_only_fresh_quote():
    now = [0.0]
    broker = SimpleNamespace(get_overseas_price=AsyncMock(return_value=_response()))
    feed = OverseasPriceFeed(broker, clock=lambda: now[0])
    a, b = await asyncio.gather(feed.get_quote("aapl", "NASD"), feed.get_quote("AAPL", "NASD"))
    assert a is b
    assert (a.symbol, a.exchange, a.price, a.volume, a.change_rate) == ("AAPL", "NASD", 100, 200, 1.5)
    assert await feed.get_quote("AAPL", "NASD") is a
    broker.get_overseas_price.assert_awaited_once_with("AAPL", exchange="NASD")
    assert await feed.get_quote("AAPL", "NYSE") is not a
    now[0] = 6
    assert await feed.get_quote("AAPL", "NASD") is not a
    assert broker.get_overseas_price.await_count == 3


async def test_failed_quote_is_not_cached_or_returned_as_stale_success():
    now = [0.0]
    broker = SimpleNamespace(get_overseas_price=AsyncMock(side_effect=[
        _response(), ResCommonResponse(rt_cd="100", msg1="failed", data=None), _response(101),
    ]))
    feed = OverseasPriceFeed(broker, clock=lambda: now[0])
    assert (await feed.get_quote("AAPL", "NASD")).price == 100
    now[0] = 6
    assert await feed.get_quote("AAPL", "NASD") is None
    assert (await feed.get_quote("AAPL", "NASD")).price == 101


async def test_cancelling_one_consumer_does_not_cancel_shared_broker_request():
    started = asyncio.Event()
    release = asyncio.Event()

    async def fetch(*args, **kwargs):
        started.set()
        await release.wait()
        return _response()

    broker = SimpleNamespace(get_overseas_price=AsyncMock(side_effect=fetch))
    feed = OverseasPriceFeed(broker)
    first = asyncio.create_task(feed.get_quote("AAPL", "NASD"))
    second = asyncio.create_task(feed.get_quote("AAPL", "NASD"))
    await started.wait()
    first.cancel()
    await asyncio.gather(first, return_exceptions=True)
    release.set()
    assert (await second).price == 100
    broker.get_overseas_price.assert_awaited_once()
