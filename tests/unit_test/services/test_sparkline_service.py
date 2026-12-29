"""랭킹 표 당일 미니 차트 서비스 테스트 (네트워크 격리)."""
from core.market_clock import MarketClock
from services.sparkline_service import SparklineService


class _Fetcher:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    async def __call__(self, client, url, params):
        self.calls.append((url, params))
        result = self.handler(url, params)
        if isinstance(result, Exception):
            raise result
        return result


class _Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def _service(handler, **kwargs):
    fetcher = _Fetcher(handler)
    clock = _Clock()
    service = SparklineService(
        market_clock=MarketClock(**kwargs), fetch_json=fetcher, clock=clock,
    )
    return service, fetcher, clock


def _naver(rows, last_close=100.0, day="20261228"):
    return {
        "lastClosePrice": last_close,
        "priceInfos": [
            {"localDateTime": f"{day}{hhmm}00", "currentPrice": price} for hhmm, price in rows
        ],
    }


def _yahoo(symbol, closes, *, start=0, step=300, prev=10.0, end=3000):
    return {
        "symbol": symbol,
        "response": [{
            "meta": {
                "previousClose": prev,
                "tradingPeriods": [[{"start": start, "end": end}]],
            },
            "timestamp": [start + step * i for i in range(len(closes))],
            "indicators": {"quote": [{"close": closes}]},
        }],
    }


async def test_domestic_drops_extended_hours_and_thins_to_five_minutes():
    rows = [("0850", 90), ("0900", 101), ("0901", 102), ("0904", 103), ("0905", 104),
            ("1530", 110), ("1542", 111), ("1959", 120)]
    service, _, _ = _service(lambda url, params: _naver(rows))

    data = await service.get_domestic(["005930"])

    chart = data["005930"]
    assert chart["prev_close"] == 100.0
    # 5분 구간마다 마지막 체결만 남고, 끝은 정규장 종가다(시간외 120 이 아니다).
    assert [price for _, price in chart["points"]] == [103, 104, 110]
    assert chart["points"][0][0] == round(4 / 390, 4)
    assert chart["points"][-1][0] == 1.0


async def test_domestic_follows_special_session_hours():
    service, _, _ = _service(
        lambda url, params: _naver([("0930", 99), ("1000", 101), ("1630", 105)], day="20261119"),
        special_market_hours={"20261119": {"open": "10:00", "close": "16:40"}},
    )

    data = await service.get_domestic(["005930"])

    assert data["005930"]["points"] == [[0.0, 101], [1.0, 105]]


async def test_domestic_failure_only_drops_that_code():
    def handler(url, params):
        return RuntimeError("409") if "000660" in url else _naver([("0900", 101), ("0910", 102)])

    service, _, _ = _service(handler)

    data = await service.get_domestic(["005930", "000660"])

    assert list(data) == ["005930"]


async def test_premarket_only_rows_yield_no_chart():
    service, _, _ = _service(lambda url, params: _naver([("0800", 90), ("0810", 91)]))

    assert await service.get_domestic(["005930"]) == {}


async def test_invalid_codes_never_reach_the_url():
    service, fetcher, _ = _service(lambda url, params: _naver([("0900", 1)]))

    assert await service.get_domestic(["../x", "5930", ""]) == {}
    assert await service.get_overseas(["A,B&x=1"]) == {}
    assert fetcher.calls == []


async def test_results_are_cached_until_ttl_expires():
    service, fetcher, clock = _service(lambda url, params: _naver([("0900", 101), ("0910", 102)]))

    await service.get_domestic(["005930"])
    await service.get_domestic(["005930"])
    assert len(fetcher.calls) == 1

    # 화면 갱신 주기(5분)마다 새 값을 받아야 하므로 TTL 은 그보다 짧다.
    clock.now += 299
    await service.get_domestic(["005930"])
    assert len(fetcher.calls) == 2


async def test_failure_is_retried_sooner_than_success():
    service, fetcher, clock = _service(lambda url, params: RuntimeError("down"))

    await service.get_domestic(["005930"])
    await service.get_domestic(["005930"])
    assert len(fetcher.calls) == 1

    clock.now += 61
    await service.get_domestic(["005930"])
    assert len(fetcher.calls) == 2


async def test_overseas_batches_by_twenty_and_skips_null_closes():
    def handler(url, params):
        return {"spark": {"result": [
            _yahoo(symbol, [11.0, None, 12.0]) for symbol in params["symbols"].split(",")
        ]}}

    service, fetcher, _ = _service(handler)
    symbols = [f"T{i}" for i in range(45)]

    data = await service.get_overseas(symbols)

    assert [len(params["symbols"].split(",")) for _, params in fetcher.calls] == [20, 20, 5]
    assert len(data) == 45
    assert data["T0"] == {"prev_close": 10.0, "points": [[0.0, 11.0], [0.2, 12.0]]}


async def test_overseas_class_share_symbol_maps_back_to_request():
    service, fetcher, _ = _service(
        lambda url, params: {"spark": {"result": [_yahoo("BRK-B", [11.0, 12.0])]}}
    )

    data = await service.get_overseas(["BRK.B"])

    assert fetcher.calls[0][1]["symbols"] == "BRK-B"
    assert list(data) == ["BRK.B"]


async def test_overseas_failed_batch_keeps_the_others():
    def handler(url, params):
        symbols = params["symbols"].split(",")
        if "T0" in symbols:
            return RuntimeError("500")
        return {"spark": {"result": [_yahoo(s, [11.0, 12.0]) for s in symbols]}}

    service, _, _ = _service(handler)

    data = await service.get_overseas([f"T{i}" for i in range(21)])

    assert list(data) == ["T20"]


def _index_payload():
    return {"chart": {"result": [{
        "meta": {"gmtoffset": -18000},
        # 2026-12-28·29 뉴욕 09:30, 마지막은 값이 비어 있는 거래일
        "timestamp": [1798468200, 1798554600, 1798641000],
        "indicators": {"quote": [{"close": [7418.97, 7393.4, None]}]},
    }]}}


async def test_sp500_daily_returns_us_dates_and_is_cached():
    service, fetcher, clock = _service(lambda url, params: _index_payload())

    points = await service.get_sp500_daily("2026-12-28")
    again = await service.get_sp500_daily("2026-12-28")

    assert points == again == [["2026-12-28", 7418.97], ["2026-12-29", 7393.4]]
    assert len(fetcher.calls) == 1
    url, params = fetcher.calls[0]
    assert "GSPC" in url
    assert (params["period1"], params["interval"]) == (1798416000, "1d")
    assert params["period2"] > params["period1"]

    clock.now += 241
    await service.get_sp500_daily("2026-12-28")
    assert len(fetcher.calls) == 2


async def test_sp500_daily_failure_returns_empty():
    service, _, _ = _service(lambda url, params: RuntimeError("429"))

    assert await service.get_sp500_daily("2026-12-28") == []
