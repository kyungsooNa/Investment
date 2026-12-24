from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from brokers.korea_investment.korea_invest_header_provider import KoreaInvestHeaderProvider
from brokers.korea_investment.korea_invest_overseas_stock_api import KoreaInvestOverseasStockApi
from brokers.korea_investment.korea_invest_trid_provider import KoreaInvestTrIdProvider
from brokers.korea_investment.korea_invest_url_keys import EndpointKey
from brokers.korea_investment.korea_invest_url_provider import KoreaInvestUrlProvider
from common.overseas_types import OverseasExchange
from common.types import ErrorCode, ResCommonResponse


@pytest.fixture
def overseas_env():
    env = MagicMock()
    env.is_paper_trading = True
    env.my_agent = "pytest-agent"
    env.active_config = {
        "api_key": "app",
        "api_secret_key": "secret",
        "stock_account_number": "12345678-01",
        "custtype": "P",
    }
    return env


@pytest.fixture
def overseas_api(overseas_env):
    paths = {
        "hashkey": "/uapi/hashkey",
        "overseas_stock_price": "/uapi/overseas-price/v1/quotations/price",
        "overseas_stock_dailyprice": "/uapi/overseas-price/v1/quotations/dailyprice",
        "overseas_stock_inquire_balance": "/uapi/overseas-stock/v1/trading/inquire-balance",
        "overseas_stock_inquire_present_balance": "/uapi/overseas-stock/v1/trading/inquire-present-balance",
        "overseas_stock_inquire_psamount": "/uapi/overseas-stock/v1/trading/inquire-psamount",
        "overseas_stock_inquire_ccnl": "/uapi/overseas-stock/v1/trading/inquire-ccnl",
        "overseas_stock_inquire_nccs": "/uapi/overseas-stock/v1/trading/inquire-nccs",
        "overseas_stock_order": "/uapi/overseas-stock/v1/trading/order",
        "overseas_stock_order_rvsecncl": "/uapi/overseas-stock/v1/trading/order-rvsecncl",
    }
    tr_ids = {
        "overseas_stock": {
            "price": "HHDFS00000300",
            "dailyprice": "HHDFS76240000",
            "inquire_balance_real": "TTTS3012R",
            "inquire_balance_paper": "VTTS3012R",
            "inquire_present_balance_real": "CTRP6504R",
            "inquire_present_balance_paper": "VTRP6504R",
            "inquire_psamount_real": "TTTS3007R",
            "inquire_psamount_paper": "VTTS3007R",
            "inquire_ccnl_real": "TTTS3035R",
            "inquire_ccnl_paper": "VTTS3035R",
            "inquire_nccs_real": "TTTS3018R",
            "inquire_nccs_paper": "VTTS3018R",
            "order_buy_real": "TTTT1002U",
            "order_buy_paper": "VTTT1002U",
            "order_sell_real": "TTTT1006U",
            "order_sell_paper": "VTTT1001U",
            "order_rvsecncl_real": "TTTT1004U",
            "order_rvsecncl_paper": "VTTT1004U",
        }
    }
    api = KoreaInvestOverseasStockApi(
        overseas_env,
        logger=MagicMock(),
        market_clock=MagicMock(),
        header_provider=KoreaInvestHeaderProvider(my_agent="pytest-agent"),
        url_provider=KoreaInvestUrlProvider(lambda: "https://mock.kis", paths),
        trid_provider=KoreaInvestTrIdProvider(overseas_env, tr_ids),
    )
    api.call_api = AsyncMock(
        return_value=ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="OK", data={"output": {}})
    )
    return api


@pytest.mark.asyncio
async def test_get_overseas_price_uses_overseas_endpoint_trid_and_params(overseas_api):
    await overseas_api.get_overseas_price("AAPL", exchange=OverseasExchange.NASD)

    overseas_api.call_api.assert_awaited_once()
    _, key = overseas_api.call_api.await_args.args[:2]
    assert key == EndpointKey.OVERSEAS_STOCK_PRICE
    assert overseas_api.call_api.await_args.kwargs["params"] == {
        "AUTH": "",
        "EXCD": "NAS",
        "SYMB": "AAPL",
    }
    assert overseas_api._headers.build()["tr_id"] == "HHDFS00000300"


@pytest.mark.asyncio
async def test_get_overseas_dailyprice_uses_period_and_date_params(overseas_api):
    await overseas_api.get_overseas_dailyprice(
        "MSFT",
        exchange=OverseasExchange.NYSE,
        start_date="20260101",
        end_date="20260131",
        period="D",
    )

    assert overseas_api.call_api.await_args.args[1] == EndpointKey.OVERSEAS_STOCK_DAILYPRICE
    assert overseas_api.call_api.await_args.kwargs["params"] == {
        "AUTH": "",
        "EXCD": "NYS",
        "SYMB": "MSFT",
        "GUBN": "0",
        "BYMD": "20260131",
        "MODP": "1",
    }


@pytest.mark.asyncio
async def test_get_overseas_dailyprice_defaults_bymd_when_date_omitted(overseas_api):
    await overseas_api.get_overseas_dailyprice(
        "AAPL",
        exchange=OverseasExchange.NASD,
        period="D",
    )

    bymd = overseas_api.call_api.await_args.kwargs["params"]["BYMD"]
    assert bymd.isdigit()
    assert len(bymd) == 8


@pytest.mark.asyncio
async def test_place_overseas_limit_order_uses_overseas_body_without_hashkey(overseas_api):
    overseas_api._get_hashkey = AsyncMock()
    overseas_api._headers.set_hashkey("STALE")

    await overseas_api.place_overseas_limit_order(
        symbol="AAPL",
        exchange=OverseasExchange.NASD,
        side="buy",
        qty=3,
        limit_price="150.25",
    )

    overseas_api._get_hashkey.assert_not_awaited()
    body = overseas_api.call_api.await_args.kwargs["data"]
    assert body == {
        "CANO": "12345678",
        "ACNT_PRDT_CD": "01",
        "OVRS_EXCG_CD": "NASD",
        "PDNO": "AAPL",
        "ORD_QTY": "3",
        "OVRS_ORD_UNPR": "150.25",
        "ORD_SVR_DVSN_CD": "0",
        "ORD_DVSN": "00",
    }
    assert overseas_api.call_api.await_args.args[1] == EndpointKey.OVERSEAS_STOCK_ORDER
    assert overseas_api.call_api.await_args.kwargs["data"] == body
    assert overseas_api._headers.build()["tr_id"] == "VTTT1002U"
    assert "hashkey" not in overseas_api._headers.build()


@pytest.mark.asyncio
async def test_place_overseas_order_blocks_market_order(overseas_api):
    resp = await overseas_api.place_overseas_limit_order(
        symbol="AAPL",
        exchange=OverseasExchange.NASD,
        side="buy",
        qty=1,
        limit_price="0",
    )

    assert resp.rt_cd == ErrorCode.ORDER_POLICY_BLOCKED.value
    assert "지정가" in resp.msg1
    overseas_api.call_api.assert_not_awaited()


# --- 정적 헬퍼 ---

def test_split_account_variants():
    assert KoreaInvestOverseasStockApi._split_account("12345678-99") == ("12345678", "99")
    # 대시 없음 / 잘못된 형식 → 기본 상품코드 "01"
    assert KoreaInvestOverseasStockApi._split_account("12345678") == ("12345678", "01")
    assert KoreaInvestOverseasStockApi._split_account("") == ("", "01")


def test_as_exchange_from_string():
    assert KoreaInvestOverseasStockApi._as_exchange("nasd") == OverseasExchange.NASD
    assert KoreaInvestOverseasStockApi._as_exchange(OverseasExchange.NYSE) == OverseasExchange.NYSE


def test_to_float_and_to_int_invalid_returns_default():
    assert KoreaInvestOverseasStockApi._to_float("abc") == 0.0
    assert KoreaInvestOverseasStockApi._to_float("abc", default=-1.0) == -1.0
    assert KoreaInvestOverseasStockApi._to_float("1,234.5") == 1234.5
    assert KoreaInvestOverseasStockApi._to_int("abc") == 0
    assert KoreaInvestOverseasStockApi._to_int("abc", default=7) == 7
    assert KoreaInvestOverseasStockApi._to_int("1,200") == 1200


# --- 조회 응답 처리 ---

@pytest.mark.asyncio
async def test_get_overseas_price_returns_failure_response(overseas_api):
    overseas_api.call_api = AsyncMock(
        return_value=ResCommonResponse(rt_cd=ErrorCode.API_ERROR.value, msg1="에러", data=None)
    )
    resp = await overseas_api.get_overseas_price("AAPL")
    assert resp.rt_cd == ErrorCode.API_ERROR.value


@pytest.mark.asyncio
async def test_get_overseas_price_normalizes_output(overseas_api):
    overseas_api.call_api = AsyncMock(
        return_value=ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value,
            msg1="OK",
            data={"output": {"last": "150.5", "rate": "1.2", "tvol": "1000", "xymd": "20260512"}},
        )
    )
    resp = await overseas_api.get_overseas_price("aapl", exchange="nasd")
    summary = resp.data
    assert summary.symbol == "AAPL"
    assert summary.price == 150.5
    assert summary.change_rate == 1.2
    assert summary.volume == 1000
    assert summary.timestamp == "20260512"


@pytest.mark.asyncio
async def test_get_overseas_price_handles_non_dict_output(overseas_api):
    overseas_api.call_api = AsyncMock(
        return_value=ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK", data={"output": "weird"}
        )
    )
    resp = await overseas_api.get_overseas_price("AAPL")
    assert resp.data.price == 0.0  # output 비-dict → 기본값


@pytest.mark.asyncio
async def test_get_overseas_dailyprice_invalid_period(overseas_api):
    resp = await overseas_api.get_overseas_dailyprice("AAPL", period="X")
    assert resp.rt_cd == ErrorCode.INVALID_INPUT.value
    overseas_api.call_api.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_overseas_balance_params(overseas_api):
    await overseas_api.get_overseas_balance(exchange=OverseasExchange.NASD, currency="USD")
    assert overseas_api.call_api.await_args.args[1] == EndpointKey.OVERSEAS_STOCK_INQUIRE_BALANCE
    params = overseas_api.call_api.await_args.kwargs["params"]
    assert params["CANO"] == "12345678"
    assert params["OVRS_EXCG_CD"] == "NASD"
    assert params["TR_CRCY_CD"] == "USD"


@pytest.mark.parametrize("paper, tr_id", [(True, "VTRP6504R"), (False, "CTRP6504R")])
async def test_get_overseas_present_balance(overseas_api, overseas_env, paper, tr_id):
    overseas_env.is_paper_trading = paper
    await overseas_api.get_overseas_present_balance()
    assert overseas_api.call_api.await_args.args == ("GET", EndpointKey.OVERSEAS_STOCK_INQUIRE_PRESENT_BALANCE)
    assert overseas_api.call_api.await_args.kwargs["params"] == {
        "CANO": "12345678", "ACNT_PRDT_CD": "01", "WCRC_FRCR_DVSN_CD": "02",
        "NATN_CD": "840", "TR_MKET_CD": "00", "INQR_DVSN_CD": "00",
    }
    assert overseas_api._headers.build()["tr_id"] == tr_id


@pytest.mark.parametrize("paper, tr_id", [(True, "VTTS3007R"), (False, "TTTS3007R")])
async def test_get_overseas_buying_power(overseas_api, overseas_env, paper, tr_id):
    overseas_env.is_paper_trading = paper
    await overseas_api.get_overseas_buying_power(symbol="QQQ", limit_price="1.4")
    assert overseas_api.call_api.await_args.args == ("GET", EndpointKey.OVERSEAS_STOCK_INQUIRE_PSAMOUNT)
    assert overseas_api.call_api.await_args.kwargs["params"] == {
        "CANO": "12345678", "ACNT_PRDT_CD": "01", "OVRS_EXCG_CD": "NASD",
        "OVRS_ORD_UNPR": "1.4", "ITEM_CD": "QQQ",
    }
    assert overseas_api._headers.build()["tr_id"] == tr_id


@pytest.mark.asyncio
async def test_inquire_overseas_ccnl_params(overseas_api):
    await overseas_api.inquire_overseas_ccnl(
        symbol="AAPL",
        exchange=OverseasExchange.NASD,
        start_date="20260101",
        end_date="20260131",
    )
    assert overseas_api.call_api.await_args.args[1] == EndpointKey.OVERSEAS_STOCK_INQUIRE_CCNL
    params = overseas_api.call_api.await_args.kwargs["params"]
    assert params["PDNO"] == "AAPL"
    assert params["ORD_STRT_DT"] == "20260101"
    assert params["ORD_END_DT"] == "20260131"


@pytest.mark.asyncio
async def test_inquire_overseas_unfilled_params(overseas_api):
    await overseas_api.inquire_overseas_unfilled(exchange=OverseasExchange.NYSE)
    assert overseas_api.call_api.await_args.args[1] == EndpointKey.OVERSEAS_STOCK_INQUIRE_NCCS
    assert overseas_api.call_api.await_args.kwargs["params"]["OVRS_EXCG_CD"] == "NYSE"


# --- 주문/취소 분기 ---

@pytest.mark.asyncio
async def test_place_order_invalid_side(overseas_api):
    resp = await overseas_api.place_overseas_limit_order(
        symbol="AAPL", exchange=OverseasExchange.NASD, side="hold", qty=1, limit_price="10"
    )
    assert resp.rt_cd == ErrorCode.INVALID_INPUT.value
    overseas_api.call_api.assert_not_awaited()


@pytest.mark.asyncio
async def test_place_order_invalid_qty(overseas_api):
    resp = await overseas_api.place_overseas_limit_order(
        symbol="AAPL", exchange=OverseasExchange.NASD, side="buy", qty=0, limit_price="10"
    )
    assert resp.rt_cd == ErrorCode.INVALID_INPUT.value
    overseas_api.call_api.assert_not_awaited()


@pytest.mark.asyncio
async def test_place_order_does_not_depend_on_hashkey_endpoint(overseas_api):
    overseas_api._get_hashkey = AsyncMock(return_value=None)
    resp = await overseas_api.place_overseas_limit_order(
        symbol="AAPL", exchange=OverseasExchange.NASD, side="buy", qty=1, limit_price="10"
    )
    assert resp.rt_cd == ErrorCode.SUCCESS.value
    overseas_api._get_hashkey.assert_not_awaited()
    overseas_api.call_api.assert_awaited_once()


@pytest.mark.asyncio
async def test_place_order_returns_failure_response(overseas_api):
    overseas_api._get_hashkey = AsyncMock(return_value="HASH")
    overseas_api.call_api = AsyncMock(
        return_value=ResCommonResponse(rt_cd=ErrorCode.API_ERROR.value, msg1="거부", data=None)
    )
    resp = await overseas_api.place_overseas_limit_order(
        symbol="AAPL", exchange=OverseasExchange.NASD, side="sell", qty=1, limit_price="10"
    )
    assert resp.rt_cd == ErrorCode.API_ERROR.value


@pytest.mark.asyncio
async def test_place_order_builds_report_with_order_no(overseas_api):
    overseas_api._get_hashkey = AsyncMock(return_value="HASH")
    overseas_api.call_api = AsyncMock(
        return_value=ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK", data={"output": {"ODNO": "0001234"}}
        )
    )
    resp = await overseas_api.place_overseas_limit_order(
        symbol="aapl", exchange=OverseasExchange.NASD, side="buy", qty=2, limit_price="150.25"
    )
    assert resp.rt_cd == ErrorCode.SUCCESS.value
    assert resp.data.broker_order_no == "0001234"
    assert resp.data.symbol == "AAPL"
    assert resp.data.qty == 2


@pytest.mark.asyncio
async def test_cancel_overseas_order_success(overseas_api):
    overseas_api._get_hashkey = AsyncMock()
    overseas_api._headers.set_hashkey("STALE")
    await overseas_api.cancel_overseas_order(
        symbol="AAPL",
        exchange=OverseasExchange.NASD,
        original_order_no="0001234",
        qty=1,
        limit_price="150.0",
    )
    assert overseas_api.call_api.await_args.args[1] == EndpointKey.OVERSEAS_STOCK_ORDER_RVSECNCL
    body = overseas_api.call_api.await_args.kwargs["data"]
    assert body["ORGN_ODNO"] == "0001234"
    assert body["RVSE_CNCL_DVSN_CD"] == "02"
    overseas_api._get_hashkey.assert_not_awaited()
    assert "hashkey" not in overseas_api._headers.build()


@pytest.mark.asyncio
async def test_cancel_overseas_order_does_not_depend_on_hashkey_endpoint(overseas_api):
    overseas_api._get_hashkey = AsyncMock(return_value=None)
    resp = await overseas_api.cancel_overseas_order(
        symbol="AAPL",
        exchange=OverseasExchange.NASD,
        original_order_no="0001234",
        qty=1,
        limit_price="150.0",
    )
    assert resp.rt_cd == ErrorCode.SUCCESS.value
    overseas_api._get_hashkey.assert_not_awaited()
    overseas_api.call_api.assert_awaited_once()


# ── 연속조회 ──────────────────────────────────────────────────


def _page(rows_key, ids, tr_cont, key="", *, status=200):
    return httpx.Response(
        status,
        headers={"tr_cont": tr_cont},
        json={
            "rt_cd": "0", "msg1": "ok",
            "ctx_area_fk200": f"FK{key}" if key else "", "ctx_area_nk200": key,
            rows_key: [{"odno": i} for i in ids],
        },
        request=httpx.Request("GET", "http://test"),
    )


def _use_http_pages(api, pages):
    """call_api 목을 걷어내고 HTTP 세션만 대체해 헤더 송수신까지 검증한다."""
    del api.call_api
    api._env.get_access_token = AsyncMock(return_value="tok")
    api.market_clock = AsyncMock()
    api._async_session = MagicMock(get=AsyncMock(side_effect=pages))


_PAGED_QUERIES = pytest.mark.parametrize("method, kwargs, rows_key, tr_id", [
    ("get_overseas_balance", {}, "output1", "VTTS3012R"),
    ("inquire_overseas_ccnl", {"start_date": "20261201", "end_date": "20261224"}, "output", "VTTS3035R"),
    ("inquire_overseas_unfilled", {}, "output", "VTTS3018R"),
])


@_PAGED_QUERIES
async def test_overseas_query_follows_continuation_pages(overseas_api, method, kwargs, rows_key, tr_id):
    _use_http_pages(overseas_api, [
        _page(rows_key, ["1", "2"], "F", "KEY1"),
        _page(rows_key, ["3"], "M", "KEY2"),
        _page(rows_key, ["4"], "D"),
    ])

    result = await getattr(overseas_api, method)(**kwargs)

    assert result.rt_cd == ErrorCode.SUCCESS.value
    assert [row["odno"] for row in result.data[rows_key]] == ["1", "2", "3", "4"]
    calls = [call.kwargs for call in overseas_api._async_session.get.await_args_list]
    assert [c["headers"].get("tr_cont") for c in calls] == [None, "N", "N"]
    assert {c["headers"]["tr_id"] for c in calls} == {tr_id}
    assert [c["params"]["CTX_AREA_NK200"] for c in calls] == ["", "KEY1", "KEY2"]
    assert [c["params"]["CTX_AREA_FK200"] for c in calls] == ["", "FKKEY1", "FKKEY2"]
    assert not any("CTX_AREA_NK100" in c["params"] for c in calls)


@_PAGED_QUERIES
async def test_overseas_query_fails_as_a_whole_when_a_later_page_fails(
    overseas_api, method, kwargs, rows_key, tr_id
):
    """일부만 담긴 목록은 보유·체결이 없는 것으로 오인되므로 성공으로 돌려주지 않는다."""
    _use_http_pages(overseas_api, [
        _page(rows_key, ["1"], "F", "KEY1"),
        _page(rows_key, [], "", status=404),
    ])

    result = await getattr(overseas_api, method)(**kwargs)

    assert result.rt_cd != ErrorCode.SUCCESS.value
    assert result.data is None
