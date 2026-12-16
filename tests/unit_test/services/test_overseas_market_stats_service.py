"""
OverseasMarketStatsService 단위 테스트.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.market_cap_gap_service import UsQuoteSnapshot
from services.overseas_market_stats_service import OverseasMarketStatsService


def _snap(symbol, price=100.0, rate=1.0, volume=1000, cap=1_000_000):
    return UsQuoteSnapshot(
        symbol=symbol,
        name=f"{symbol} Inc.",
        currency="USD",
        price=price,
        change_rate=rate,
        volume=volume,
        market_cap=cap,
    )


@pytest.fixture
def universe():
    repo = MagicMock()
    repo.all_symbols.return_value = ["AAPL", "MSFT", "XOM"]
    repo.get_meta.side_effect = lambda symbol: {
        "AAPL": {"name": "Apple Inc.", "sector": "Information Technology"},
        "MSFT": {"name": "Microsoft", "sector": "Information Technology"},
        "XOM": {"name": "Exxon Mobil", "sector": "Energy"},
    }.get(str(symbol).upper())
    return repo


@pytest.fixture
def provider():
    p = MagicMock()
    p.fetch_snapshots = AsyncMock(return_value=[
        _snap("AAPL", cap=3_000_000_000_000),
        _snap("MSFT", cap=4_000_000_000_000),
        _snap("XOM", cap=500_000_000_000),
    ])
    p.fetch_usdkrw = AsyncMock(return_value=1400.0)
    return p


@pytest.fixture
def service(universe, provider):
    return OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, ttl_sec=300, clock=lambda: 0.0
    )


async def test_top_market_cap_sorted_desc_with_rank(service):
    result = await service.get_top_market_cap(limit=10)

    symbols = [item["symbol"] for item in result["items"]]
    assert symbols == ["MSFT", "AAPL", "XOM"]
    assert [item["rank"] for item in result["items"]] == [1, 2, 3]


async def test_top_market_cap_applies_limit(service):
    result = await service.get_top_market_cap(limit=2)
    assert [item["symbol"] for item in result["items"]] == ["MSFT", "AAPL"]


async def test_top_market_cap_includes_sector_and_krw_conversion(service):
    result = await service.get_top_market_cap(limit=1)

    item = result["items"][0]
    assert result["fx_rate"] == 1400.0
    assert item["name"] == "Microsoft"
    assert item["sector"] == "Information Technology"
    assert item["market_cap_usd"] == 4_000_000_000_000
    assert item["market_cap_krw"] == int(4_000_000_000_000 * 1400.0)


async def test_top_market_cap_includes_cached_snapshot_updated_at(universe, provider):
    now = [0.0]
    wall_now = [1_800_000_000.0]
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe,
        provider=provider,
        ttl_sec=300,
        clock=lambda: now[0],
        wall_clock=lambda: wall_now[0],
    )

    first = await service.get_top_market_cap(limit=1)
    wall_now[0] = 1_800_000_123.0
    now[0] = 299.0
    second = await service.get_top_market_cap(limit=1)

    assert first["updated_at"] == 1_800_000_000.0
    assert second["updated_at"] == 1_800_000_000.0
    assert provider.fetch_snapshots.await_count == 1


async def test_top_market_cap_updated_at_changes_after_ttl(universe, provider):
    now = [0.0]
    wall_now = [1_800_000_000.0]
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe,
        provider=provider,
        ttl_sec=300,
        clock=lambda: now[0],
        wall_clock=lambda: wall_now[0],
    )

    first = await service.get_top_market_cap(limit=1)
    wall_now[0] = 1_800_000_400.0
    now[0] = 301.0
    second = await service.get_top_market_cap(limit=1)

    assert first["updated_at"] == 1_800_000_000.0
    assert second["updated_at"] == 1_800_000_400.0
    assert provider.fetch_snapshots.await_count == 2


async def test_krw_is_none_when_fx_unavailable(universe, provider):
    provider.fetch_usdkrw = AsyncMock(return_value=None)
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, clock=lambda: 0.0
    )

    result = await service.get_top_market_cap(limit=1)

    assert result["fx_rate"] is None
    assert result["items"][0]["market_cap_krw"] is None


async def test_symbol_without_market_cap_is_excluded(universe, provider):
    provider.fetch_snapshots = AsyncMock(return_value=[
        _snap("AAPL", cap=3_000_000_000_000),
        _snap("XOM", cap=0),
    ])
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, clock=lambda: 0.0
    )

    result = await service.get_top_market_cap(limit=10)

    assert [item["symbol"] for item in result["items"]] == ["AAPL"]


async def test_unknown_symbol_falls_back_to_snapshot_name(universe, provider):
    provider.fetch_snapshots = AsyncMock(return_value=[_snap("ZZZZ", cap=1)])
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, clock=lambda: 0.0
    )

    item = (await service.get_top_market_cap(limit=1))["items"][0]

    assert item["name"] == "ZZZZ Inc."
    assert item["sector"] == ""


async def test_snapshots_are_cached_within_ttl(universe, provider):
    now = [0.0]
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, ttl_sec=300, clock=lambda: now[0]
    )

    await service.get_top_market_cap()
    now[0] = 299.0
    await service.get_top_market_cap()

    assert provider.fetch_snapshots.await_count == 1
    assert provider.fetch_usdkrw.await_count == 1


async def test_snapshots_refetch_after_ttl(universe, provider):
    now = [0.0]
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, ttl_sec=300, clock=lambda: now[0]
    )

    await service.get_top_market_cap()
    now[0] = 301.0
    await service.get_top_market_cap()

    assert provider.fetch_snapshots.await_count == 2


async def test_default_ttl_is_shorter_than_the_screen_poll_interval(universe, provider):
    """히트맵은 60초마다 되묻는다 — 기본 TTL 이 그보다 길면 폴링이 캐시만 되받는다."""
    now = [0.0]
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, clock=lambda: now[0]
    )

    await service.get_top_market_cap()
    now[0] = 60.0
    await service.get_top_market_cap()

    assert provider.fetch_snapshots.await_count == 2


async def test_ttl_window_covers_the_collection_time(universe, provider):
    """TTL 기준점은 수집 '완료'가 아니라 '시작'이다.

    완료 시각으로 재면 느린 수집(500종목 배치)일수록 남은 TTL 이 화면 폴링 주기
    안쪽으로 밀려들어와, 60초마다 되묻는데도 같은 스냅샷만 되받는 날이 생긴다.
    """
    now = [0.0]

    async def _slow_fetch(_symbols):
        now[0] += 20.0  # 외부 배치 조회가 느린 날
        return [_snap("AAPL")]

    provider.fetch_snapshots = AsyncMock(side_effect=_slow_fetch)
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, ttl_sec=45.0, clock=lambda: now[0]
    )

    await service.get_top_market_cap()  # 0초 시작 → 20초 완료
    now[0] = 60.0  # 화면의 다음 폴링
    await service.get_top_market_cap()

    assert provider.fetch_snapshots.await_count == 2


async def test_empty_universe_returns_empty_without_calling_provider(provider):
    empty = MagicMock()
    empty.all_symbols.return_value = []
    service = OverseasMarketStatsService(
        universe_factory=lambda: empty, provider=provider, clock=lambda: 0.0
    )

    result = await service.get_top_market_cap()

    assert result == {"fx_rate": None, "items": [], "updated_at": None}
    provider.fetch_snapshots.assert_not_awaited()


async def test_missing_universe_repository_returns_empty(provider):
    service = OverseasMarketStatsService(
        universe_factory=lambda: None, provider=provider, clock=lambda: 0.0
    )

    assert (await service.get_top_market_cap())["items"] == []
    provider.fetch_snapshots.assert_not_awaited()


async def test_fx_failure_does_not_break_market_cap(universe, provider):
    provider.fetch_usdkrw = AsyncMock(side_effect=RuntimeError("fx down"))
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, clock=lambda: 0.0
    )

    result = await service.get_top_market_cap(limit=1)

    assert result["fx_rate"] is None
    assert result["items"][0]["symbol"] == "MSFT"


def test_universe_is_not_built_at_construction(provider):
    """유니버스 생성에는 외부 다운로드가 따라붙을 수 있어 웹 시작 경로에서 만들지 않는다."""
    calls = []

    def _factory():
        calls.append(1)
        return MagicMock(all_symbols=MagicMock(return_value=[]))

    OverseasMarketStatsService(universe_factory=_factory, provider=provider, clock=lambda: 0.0)

    assert calls == []


async def test_universe_is_built_once_across_calls(universe, provider):
    calls = []

    def _factory():
        calls.append(1)
        return universe

    service = OverseasMarketStatsService(
        universe_factory=_factory, provider=provider, ttl_sec=0, clock=lambda: 0.0
    )

    await service.get_top_market_cap()
    await service.get_top_market_cap()

    assert calls == [1]


async def test_universe_failure_is_not_retried_every_call(provider):
    calls = []

    def _factory():
        calls.append(1)
        raise RuntimeError("listing download failed")

    logger = MagicMock()
    service = OverseasMarketStatsService(
        universe_factory=_factory, provider=provider, logger=logger, clock=lambda: 0.0
    )

    assert (await service.get_top_market_cap())["items"] == []
    assert (await service.get_top_market_cap())["items"] == []

    assert calls == [1]
    assert logger.warning.call_count == 1
    provider.fetch_snapshots.assert_not_awaited()


@pytest.fixture
def ranking_provider():
    p = MagicMock()
    p.fetch_snapshots = AsyncMock(return_value=[
        _snap("AAPL", price=200.0, rate=3.0, volume=1_000, cap=3_000_000_000_000),
        _snap("MSFT", price=100.0, rate=-2.0, volume=5_000, cap=4_000_000_000_000),
        _snap("XOM", price=50.0, rate=1.0, volume=3_000, cap=500_000_000_000),
    ])
    p.fetch_usdkrw = AsyncMock(return_value=1400.0)
    return p


@pytest.fixture
def ranking_service(universe, ranking_provider):
    return OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=ranking_provider, clock=lambda: 0.0
    )


async def test_ranking_rise_sorts_by_change_rate_desc(ranking_service):
    items = (await ranking_service.get_ranking("rise"))["items"]
    assert [item["symbol"] for item in items] == ["AAPL", "XOM", "MSFT"]
    assert [item["rank"] for item in items] == [1, 2, 3]


async def test_ranking_fall_sorts_by_change_rate_asc(ranking_service):
    items = (await ranking_service.get_ranking("fall"))["items"]
    assert [item["symbol"] for item in items] == ["MSFT", "XOM", "AAPL"]


async def test_ranking_volume_sorts_by_volume_desc(ranking_service):
    items = (await ranking_service.get_ranking("volume"))["items"]
    assert [item["symbol"] for item in items] == ["MSFT", "XOM", "AAPL"]


async def test_ranking_trading_value_uses_price_times_volume(ranking_service):
    items = (await ranking_service.get_ranking("trading_value"))["items"]
    # MSFT 100*5000=500k, XOM 50*3000=150k, AAPL 200*1000=200k
    assert [item["symbol"] for item in items] == ["MSFT", "AAPL", "XOM"]
    assert items[0]["trading_value_usd"] == 500_000
    assert items[1]["trading_value_usd"] == 200_000


async def test_ranking_applies_limit(ranking_service):
    items = (await ranking_service.get_ranking("rise", limit=2))["items"]
    assert [item["symbol"] for item in items] == ["AAPL", "XOM"]


async def test_ranking_items_carry_sector_and_price(ranking_service):
    item = (await ranking_service.get_ranking("rise", limit=1))["items"][0]
    assert item["name"] == "Apple Inc."
    assert item["sector"] == "Information Technology"
    assert item["price"] == 200.0
    assert item["change_rate"] == 3.0
    assert item["volume"] == 1_000


async def test_ranking_rejects_unknown_category(ranking_service):
    with pytest.raises(ValueError):
        await ranking_service.get_ranking("foreign_buy")


async def test_ranking_reuses_market_cap_snapshot_cache(ranking_service, ranking_provider):
    """시총 화면과 랭킹 화면이 같은 스냅샷을 공유해 외부 호출이 늘지 않는다."""
    await ranking_service.get_top_market_cap()
    await ranking_service.get_ranking("rise")
    await ranking_service.get_ranking("volume")

    assert ranking_provider.fetch_snapshots.await_count == 1


async def test_ranking_empty_universe_returns_empty(provider):
    empty = MagicMock()
    empty.all_symbols.return_value = []
    service = OverseasMarketStatsService(
        universe_factory=lambda: empty, provider=provider, clock=lambda: 0.0
    )

    assert (await service.get_ranking("rise")) == {
        "fx_rate": None, "items": [], "updated_at": None, "market_open": False,
    }


async def test_ranking_reports_market_open_from_injected_gate(universe, ranking_provider):
    """화면이 미국 정규장에만 자동 갱신하도록 서버가 장 진행 여부를 함께 준다."""
    is_open = [True]
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=ranking_provider, clock=lambda: 0.0,
        market_open_fn=lambda: is_open[0],
    )

    assert (await service.get_ranking("rise"))["market_open"] is True
    is_open[0] = False
    assert (await service.get_ranking("rise"))["market_open"] is False


async def test_ranking_market_open_false_without_gate(ranking_service):
    assert (await ranking_service.get_ranking("rise"))["market_open"] is False


async def test_regular_session_ranking_fetches_quotes_only_after_open(universe, ranking_provider):
    market_open = False
    service = OverseasMarketStatsService(
        universe_factory=lambda: universe,
        provider=ranking_provider,
        market_open_fn=lambda: market_open,
    )

    closed = await service.get_ranking("trading_value", limit=2, regular_session_only=True)

    assert closed == {"fx_rate": None, "items": [], "updated_at": None, "market_open": False}
    ranking_provider.fetch_snapshots.assert_not_awaited()
    ranking_provider.fetch_usdkrw.assert_not_awaited()

    market_open = True
    opened = await service.get_ranking("trading_value", limit=2, regular_session_only=True)

    assert opened["market_open"] is True
    assert len(opened["items"]) == 2
    ranking_provider.fetch_snapshots.assert_awaited_once()



def _valued(symbol, pe, pb, eps=1.0):
    return UsQuoteSnapshot(
        symbol=symbol, name=symbol, currency="USD", price=100.0, change_rate=0.0,
        volume=1000, market_cap=1_000_000, trailing_pe=pe, price_to_book=pb, eps_ttm=eps,
    )


@pytest.fixture
def valuation_service():
    tech = [f"T{i}" for i in range(7)]
    banks = [f"B{i}" for i in range(7)]
    universe = MagicMock()
    universe.all_symbols.return_value = tech + banks + ["LOSS"]
    sectors = {**{s: "Information Technology" for s in tech + ["LOSS"]}, **{s: "Financials" for s in banks}}
    universe.get_meta.side_effect = lambda s: {"name": s, "sector": sectors[s]} if s in sectors else None
    provider = MagicMock()
    provider.fetch_snapshots = AsyncMock(return_value=[
        *[_valued(s, pe=10 + i * 5, pb=1 + i) for i, s in enumerate(tech)],
        # 은행은 PER 이 가장 비싸도 PBR 이 가장 싸면 낮음으로 본다.
        *[_valued(s, pe=40 - i * 5, pb=0.5 + i * 0.2) for i, s in enumerate(banks)],
        _valued("LOSS", pe=None, pb=3.0, eps=-2.0),
    ])
    provider.fetch_usdkrw = AsyncMock(return_value=1400.0)
    return OverseasMarketStatsService(
        universe_factory=lambda: universe, provider=provider, ttl_sec=300,
        clock=lambda: 0.0, wall_clock=lambda: 1_765_700_000.0,
    ), provider


async def test_valuation_labels_compare_within_gics_sector(valuation_service):
    service, _ = valuation_service

    labels = await service.get_valuation_labels(["t0", "T6", "B0", "LOSS", "ZZZZ"])

    assert set(labels) == {"T0", "T6", "B0", "LOSS"}
    assert labels["T0"]["label"] == "cheap"
    assert labels["T0"]["industry"] == "Information Technology"
    assert labels["T6"]["label"] == "expensive"
    assert labels["B0"]["metric_basis"] == "PBR"
    assert labels["B0"]["label"] == "cheap"
    assert labels["LOSS"]["label"] == "loss"
    assert labels["T0"]["trade_date"]


async def test_valuation_labels_reuse_shared_snapshot_cache(valuation_service):
    service, provider = valuation_service

    await service.get_top_market_cap(limit=5)
    await service.get_valuation_labels(["T0"])
    await service.get_valuation_labels(["T1"])

    assert provider.fetch_snapshots.await_count == 1
