import httpx
import pytest
from unittest.mock import AsyncMock, MagicMock

from brokers.korea_investment.korea_invest_account_api import KoreaInvestApiAccount
from brokers.korea_investment.korea_invest_header_provider import KoreaInvestHeaderProvider
from brokers.korea_investment.korea_invest_url_keys import EndpointKey
from common.types import ErrorCode, Exchange, ResCommonResponse


def _ok(data):
    return ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=data)


def get_api():
    mock_logger = MagicMock()
    mock_env = MagicMock()
    mock_market_clock = AsyncMock()
    mock_trid_provider = MagicMock()

    return  KoreaInvestApiAccount(
        env=mock_env,
        logger=mock_logger,
        market_clock=mock_market_clock,
        trid_provider=mock_trid_provider,
    )

@pytest.mark.asyncio
async def test_get_account_balance():
    api = get_api()
    api._env.is_paper_trading = True

    api.call_api = AsyncMock(return_value=_ok({'result': 'success'}))

    result = await api.get_account_balance()

    assert result.data == {'result': 'success'}
    api._logger.info.assert_called()

@pytest.mark.asyncio
async def test_get_real_account_balance_with_dash():
    api = get_api()
    api._env.is_paper_trading = False

    api.call_api = AsyncMock(return_value=_ok({'result': 'real_success'}))

    result = await api.get_account_balance()

    assert result.data == {'result': 'real_success'}
    api._logger.info.assert_called_with("실전투자 계좌 잔고 조회 시도...")

@pytest.mark.asyncio
async def test_get_real_account_balance_without_dash():
    api = get_api()
    api._env.is_paper_trading = False

    api.call_api = AsyncMock(return_value=_ok({'result': 'real_success_without_dash'}))

    result = await api.get_account_balance()

    assert result.data == {'result': 'real_success_without_dash'}
    api._logger.info.assert_called_with("실전투자 계좌 잔고 조회 시도...")


@pytest.mark.asyncio
async def test_inquire_daily_ccld_builds_order_query_params():
    api = get_api()
    api._env.active_config = {
        "custtype": "P",
        "stock_account_number": "12345678-01",
    }
    api._trid_provider.account_inquire_daily_ccld.return_value = "VTTC0081R"
    api.call_api = AsyncMock(return_value=_ok({"result": "success"}))

    result = await api.inquire_daily_ccld(
        start_date="20260423",
        end_date="20260423",
        side_code="02",
        stock_code="005930",
        order_no="A0001",
        exchange=Exchange.NXT,
    )

    assert result.data == {"result": "success"}
    args, kwargs = api.call_api.await_args
    assert args[0] == "GET"
    assert args[1] == EndpointKey.INQUIRE_DAILY_CCLD
    assert kwargs["params"]["CANO"] == "12345678"
    assert kwargs["params"]["ACNT_PRDT_CD"] == "01"
    assert kwargs["params"]["SLL_BUY_DVSN_CD"] == "02"
    assert kwargs["params"]["PDNO"] == "005930"
    assert kwargs["params"]["ODNO"] == "A0001"
    assert kwargs["params"]["EXCG_ID_DVSN_CD"] == "NX"


@pytest.mark.asyncio
async def test_inquire_daily_ccld_sets_krx_exchange_code():
    api = get_api()
    api._env.active_config = {
        "custtype": "P",
        "stock_account_number": "12345678-01",
    }
    api._trid_provider.account_inquire_daily_ccld.return_value = "TTTC0081R"
    api.call_api = AsyncMock(return_value=_ok({"result": "success"}))

    await api.inquire_daily_ccld(exchange=Exchange.KRX)

    _, kwargs = api.call_api.await_args
    assert kwargs["params"]["EXCG_ID_DVSN_CD"] == "KRX"


@pytest.mark.asyncio
async def test_get_account_balance_without_product_code_defaults_to_01_and_nxt_flag():
    api = get_api()
    api._env.is_paper_trading = False
    api._env.active_config = {
        "custtype": "P",
        "stock_account_number": "12345678",
    }
    api._trid_provider.account_inquire_balance.return_value = "TTTC8434R"
    api.call_api = AsyncMock(return_value=_ok({"result": "balance"}))

    result = await api.get_account_balance(exchange=Exchange.NXT)

    assert result.data == {"result": "balance"}
    args, kwargs = api.call_api.await_args
    assert args[0] == "GET"
    assert args[1] == EndpointKey.INQUIRE_BALANCE
    assert kwargs["params"]["CANO"] == "12345678"
    assert kwargs["params"]["ACNT_PRDT_CD"] == "01"
    assert kwargs["params"]["AFHR_FLPR_YN"] == "X"


@pytest.mark.asyncio
async def test_inquire_unfilled_orders_builds_params_for_plain_account_and_nxt():
    api = get_api()
    api._env.active_config = {
        "custtype": "P",
        "stock_account_number": "12345678",
    }
    api._trid_provider.account_inquire_psbl_rvsecncl.return_value = "TTTC8036R"
    api.call_api = AsyncMock(return_value=_ok({"result": "unfilled"}))

    result = await api.inquire_unfilled_orders(
        exchange=Exchange.NXT,
        inqr_dvsn_1="1",
        inqr_dvsn_2="2",
    )

    assert result.data == {"result": "unfilled"}
    args, kwargs = api.call_api.await_args
    assert args[0] == "GET"
    assert args[1] == EndpointKey.INQUIRE_PSBL_RVSECNCL
    assert kwargs["params"]["CANO"] == "12345678"
    assert kwargs["params"]["ACNT_PRDT_CD"] == "01"
    assert kwargs["params"]["CTX_AREA_FK100"] == ""
    assert kwargs["params"]["CTX_AREA_NK100"] == ""
    assert kwargs["params"]["INQR_DVSN_1"] == "1"
    assert kwargs["params"]["INQR_DVSN_2"] == "2"
    assert kwargs["params"]["EXCG_ID_DVSN_CD"] == "NX"


@pytest.mark.asyncio
async def test_inquire_unfilled_orders_sets_krx_exchange_code():
    api = get_api()
    api._env.active_config = {
        "custtype": "P",
        "stock_account_number": "12345678",
    }
    api._trid_provider.account_inquire_psbl_rvsecncl.return_value = "TTTC8036R"
    api.call_api = AsyncMock(return_value=_ok({"result": "unfilled"}))

    await api.inquire_unfilled_orders(exchange=Exchange.KRX)

    _, kwargs = api.call_api.await_args
    assert kwargs["params"]["EXCG_ID_DVSN_CD"] == "KRX"


@pytest.mark.asyncio
async def test_inquire_filled_history_delegates_to_daily_ccld_with_filled_filter():
    api = get_api()
    api.inquire_daily_ccld = AsyncMock(return_value={"result": "filled"})

    result = await api.inquire_filled_history(
        start_date="20260401",
        end_date="20260430",
        exchange=Exchange.NXT,
    )

    assert result == {"result": "filled"}
    api.inquire_daily_ccld.assert_awaited_once_with(
        start_date="20260401",
        end_date="20260430",
        ccld_dvsn="01",
        exchange=Exchange.NXT,
    )


# ── 잔고 연속조회 ──────────────────────────────────────────────


def _balance_page(codes, tr_cont, key="", *, total="1000", status=200):
    return httpx.Response(
        status,
        headers={"tr_cont": tr_cont},
        json={
            "rt_cd": "0", "msg1": "ok",
            "ctx_area_fk100": f"FK{key}" if key else "", "ctx_area_nk100": key,
            "output1": [{"pdno": code, "hldg_qty": "1"} for code in codes],
            "output2": [{"tot_evlu_amt": total}],
        },
        request=httpx.Request("GET", "http://test"),
    )


def _paged_api(pages):
    """HTTP 세션만 대체해 헤더 송수신까지 실제 경로로 검증한다."""
    api = get_api()
    api._env.my_agent = "test-agent"
    api._env.is_paper_trading = True
    api._env.active_config = {
        "custtype": "P", "stock_account_number": "12345678-01",
        "api_key": "k", "api_secret_key": "s",
    }
    api._env.get_access_token = AsyncMock(return_value="tok")
    api._headers = KoreaInvestHeaderProvider("test-agent")
    api._url_provider = MagicMock()
    api._url_provider.url.return_value = "http://test"
    api._trid_provider.account_inquire_balance.return_value = "VTTC8434R"
    api._async_session = MagicMock(get=AsyncMock(side_effect=pages))
    return api


async def test_account_balance_follows_continuation_pages():
    codes = [f"{i:06d}" for i in range(45)]
    api = _paged_api([
        _balance_page(codes[:20], "F", "KEY1"),
        _balance_page(codes[20:40], "M", "KEY2"),
        _balance_page(codes[40:], "D", "KEY3", total="9"),
    ])

    result = await api.get_account_balance()

    assert result.rt_cd == ErrorCode.SUCCESS.value
    assert [row["pdno"] for row in result.data["output1"]] == codes
    assert result.data["output2"] == [{"tot_evlu_amt": "1000"}]

    calls = [call.kwargs for call in api._async_session.get.await_args_list]
    assert [c["headers"].get("tr_cont") for c in calls] == [None, "N", "N"]
    assert {c["headers"]["tr_id"] for c in calls} == {"VTTC8434R"}
    assert [c["params"]["CTX_AREA_NK100"] for c in calls] == ["", "KEY1", "KEY2"]
    assert [c["params"]["CTX_AREA_FK100"] for c in calls] == ["", "FKKEY1", "FKKEY2"]
    # 이후 다른 API 요청에 연속조회 헤더가 새지 않아야 한다
    assert "tr_cont" not in api._headers.build()


@pytest.mark.parametrize("tr_cont", ["", "D", "E"])
async def test_account_balance_single_page_requests_once(tr_cont):
    api = _paged_api([_balance_page(["005930"], tr_cont, "KEY1")])

    result = await api.get_account_balance()

    assert [row["pdno"] for row in result.data["output1"]] == ["005930"]
    assert api._async_session.get.await_count == 1


@pytest.mark.parametrize("second", [
    _balance_page([], "", status=404),
    httpx.ConnectError("down"),
])
async def test_account_balance_fails_as_a_whole_when_a_later_page_fails(second):
    """일부만 담긴 잔고를 성공으로 돌려주면 나머지 종목이 청산된 것으로 처리된다."""
    api = _paged_api([_balance_page(["005930"], "F", "KEY1"), second])

    result = await api.get_account_balance()

    assert result.rt_cd != ErrorCode.SUCCESS.value
    assert result.data is None


async def test_account_balance_fails_when_continuation_key_is_missing():
    api = _paged_api([_balance_page(["005930"], "F", "")])

    result = await api.get_account_balance()

    assert result.rt_cd != ErrorCode.SUCCESS.value
    assert result.data is None


async def test_account_balance_stops_at_page_limit():
    """서버가 계속 '다음 페이지 있음'을 돌려줘도 무한 반복하지 않는다."""
    api = _paged_api(lambda *_a, **_k: _balance_page(["005930"], "M", "SAME"))

    result = await api.get_account_balance()

    assert result.rt_cd != ErrorCode.SUCCESS.value
    assert api._async_session.get.await_count == KoreaInvestApiAccount.MAX_PAGES


# ── 체결내역 / 미체결 연속조회 ───────────────────────────────────


def _order_page(rows_key, order_nos, tr_cont, key="", *, status=200):
    return httpx.Response(
        status,
        headers={"tr_cont": tr_cont},
        json={
            "rt_cd": "0", "msg1": "ok",
            "ctx_area_fk100": f"FK{key}" if key else "", "ctx_area_nk100": key,
            rows_key: [{"odno": no, "pdno": "005930"} for no in order_nos],
        },
        request=httpx.Request("GET", "http://test"),
    )


_ORDER_QUERIES = pytest.mark.parametrize("method, rows_key", [
    ("inquire_daily_ccld", "output1"),
    ("inquire_filled_history", "output1"),
    ("inquire_unfilled_orders", "output"),
])


def _order_api(pages):
    api = _paged_api(pages)
    api._trid_provider.account_inquire_daily_ccld.return_value = "TR"
    api._trid_provider.account_inquire_psbl_rvsecncl.return_value = "TR"
    return api


@_ORDER_QUERIES
async def test_order_query_follows_continuation_pages(method, rows_key):
    api = _order_api([
        _order_page(rows_key, ["1", "2"], "F", "KEY1"),
        _order_page(rows_key, ["3", "4"], "M", "KEY2"),
        _order_page(rows_key, ["5"], "D"),
    ])

    result = await getattr(api, method)()

    assert result.rt_cd == ErrorCode.SUCCESS.value
    assert [row["odno"] for row in result.data[rows_key]] == ["1", "2", "3", "4", "5"]
    calls = [call.kwargs for call in api._async_session.get.await_args_list]
    assert [c["headers"].get("tr_cont") for c in calls] == [None, "N", "N"]
    assert {c["headers"]["tr_id"] for c in calls} == {"TR"}
    assert [c["params"]["CTX_AREA_NK100"] for c in calls] == ["", "KEY1", "KEY2"]
    # 연속조회 키 외의 조회 조건은 모든 페이지에서 같아야 한다
    conditions = [
        {k: v for k, v in c["params"].items() if not k.startswith("CTX_AREA")} for c in calls
    ]
    assert conditions[0] == conditions[1] == conditions[2]


@_ORDER_QUERIES
async def test_order_query_fails_as_a_whole_when_a_later_page_fails(method, rows_key):
    """일부만 담긴 주문 목록은 대사 불일치·중복 매도로 이어지므로 성공으로 돌려주지 않는다."""
    api = _order_api([
        _order_page(rows_key, ["1"], "F", "KEY1"),
        _order_page(rows_key, [], "", status=404),
    ])

    result = await getattr(api, method)()

    assert result.rt_cd != ErrorCode.SUCCESS.value
    assert result.data is None


@_ORDER_QUERIES
async def test_order_query_retries_rate_limit_on_continuation_page(method, rows_key):
    """이어 부르는 페이지는 초당 호출 제한에 걸리기 쉬워 재시도한다."""
    api = _order_api([
        _order_page(rows_key, ["1"], "F", "KEY1"),
        _order_page(rows_key, [], "", status=429),
        _order_page(rows_key, ["2"], "D"),
    ])

    result = await getattr(api, method)()

    assert [row["odno"] for row in result.data[rows_key]] == ["1", "2"]
