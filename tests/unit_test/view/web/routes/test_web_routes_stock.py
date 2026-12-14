"""
종목 조회 관련 테스트 (index.html — 현재가, 차트, 지표, 환경 전환).
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from common.overseas_types import OverseasExchange
from common.types import ResCommonResponse


def test_get_status(web_client, mock_web_ctx):
    """GET /api/status 엔드포인트 테스트"""
    response = web_client.get("/api/status")

    assert response.status_code == 200
    assert response.json() == {
        "market_open": True,
        "is_paper_trading": True,
        "env_type": "모의투자",
        "current_time": "2025-01-01 12:00:00",
        "initialized": True,
        "market_mode": "domestic",
        "enabled_market_modes": ["domestic"],
    }


@pytest.mark.asyncio
async def test_get_stock_price(web_client, mock_web_ctx):
    """GET /api/stock/{code} 엔드포인트 테스트"""
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data={"code": "005930", "price": 70000}
    )
    mock_web_ctx.stock_code_repository.get_market_by_code.return_value = "KOSPI"

    response = web_client.get("/api/stock/005930")

    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["rt_cd"] == "0"
    assert json_resp["data"]["price"] == 70000
    assert json_resp["data"]["market"] == "KOSPI"
    mock_web_ctx.stock_code_repository.get_market_by_code.assert_called_once_with("005930")
    from common.types import Exchange
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.assert_awaited_once_with(
        "005930",
        caller="stock.py - get_stock_price",
        exchange=Exchange.KRX,
        force_fresh=True,
    )


@pytest.mark.asyncio
async def test_get_stock_price_krx_bypasses_unified_cache(web_client, mock_web_ctx):
    """KRX/NXT 요청은 통합 틱으로 갱신되는 캐시를 우회해 해당 거래소 시세만 사용한다."""
    from common.types import Exchange
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data={"code": "005930", "price": 70000}
    )

    response = web_client.get("/api/stock/005930?exchange=NXT")

    assert response.status_code == 200
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.assert_awaited_once_with(
        "005930",
        caller="stock.py - get_stock_price",
        exchange=Exchange.NXT,
        force_fresh=True,
    )


@pytest.mark.asyncio
async def test_get_stock_price_unified_exchange_allows_cache(web_client, mock_web_ctx):
    """통합(UN) 요청은 통합 틱 캐시와 정합하므로 force_fresh를 강제하지 않는다."""
    from common.types import Exchange
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data={"code": "005930", "price": 70000}
    )

    response = web_client.get("/api/stock/005930?exchange=UN")

    assert response.status_code == 200
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.assert_awaited_once_with(
        "005930",
        caller="stock.py - get_stock_price",
        exchange=Exchange.UN,
        force_fresh=False,
    )


@pytest.mark.asyncio
async def test_demo_mode_stock_price_does_not_call_broker_service(
    web_client, mock_web_ctx
):
    mock_web_ctx.full_config["deployment"] = {"demo_mode": True}
    mock_web_ctx.demo_market_data_service.get_stock_price.return_value = {
        "rt_cd": "0",
        "msg1": "성공",
        "data": {"code": "005930", "stck_prpr": "70000", "demo": True},
    }

    response = web_client.get("/api/stock/005930")

    assert response.status_code == 200
    assert response.json()["data"]["demo"] is True
    mock_web_ctx.demo_market_data_service.get_stock_price.assert_called_once_with(
        "005930"
    )
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_stock_detail_success(web_client, mock_web_ctx):
    """GET /api/stock/{code}/detail — force_fresh=True로 handle_get_current_stock_price 호출"""
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success",
        data={"code": "005930", "price": 70000, "per": 12.5, "bps": 50000}
    )

    response = web_client.get("/api/stock/005930/detail")

    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["rt_cd"] == "0"
    assert json_resp["data"]["per"] == 12.5

    from common.types import Exchange
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.assert_awaited_once_with(
        "005930",
        caller="stock.py - get_stock_detail",
        exchange=Exchange.KRX,
        force_fresh=True,
    )


@pytest.mark.asyncio
async def test_get_stock_detail_api_failure(web_client, mock_web_ctx):
    """GET /api/stock/{code}/detail — 증권사 API 실패 시 rt_cd != 0 반환"""
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = ResCommonResponse(
        rt_cd="1", msg1="API 오류", data=None
    )

    response = web_client.get("/api/stock/005930/detail")

    assert response.status_code == 200
    assert response.json()["rt_cd"] == "1"


@pytest.mark.asyncio
async def test_get_stock_detail_timeout(web_client, mock_web_ctx):
    """GET /api/stock/{code}/detail — 타임아웃 시 에러 메시지 반환"""
    import asyncio
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.side_effect = asyncio.TimeoutError()

    response = web_client.get("/api/stock/005930/detail")

    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["rt_cd"] == "1"
    assert "초과" in json_resp["msg1"]


@pytest.mark.asyncio
async def test_get_market_index_timeout(web_client, mock_web_ctx):
    """GET /api/market-index/{index_code}은 타임아웃 시 에러 응답을 반환한다."""
    import asyncio

    mock_web_ctx.stock_query_service.get_index_chart.side_effect = asyncio.TimeoutError()

    response = web_client.get("/api/market-index/0001?period=1D")

    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["rt_cd"] == "1"
    assert "초과" in json_resp["msg1"]


@pytest.mark.asyncio
async def test_get_market_index_flow_timeout(web_client, mock_web_ctx):
    """GET /api/market-index/{index_code}/flow는 타임아웃 시 에러 응답을 반환한다."""
    import asyncio

    mock_web_ctx.stock_query_service.get_index_flow.side_effect = asyncio.TimeoutError()

    response = web_client.get("/api/market-index/0001/flow")

    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["rt_cd"] == "1"
    assert "초과" in json_resp["msg1"]


def test_get_market_index_flow_history_returns_samples(web_client, mock_web_ctx):
    """GET /api/market-index/{index_code}/flow/history 는 장중 수급 표본 시계열을 그대로 내려준다."""
    from common.types import ErrorCode, ResCommonResponse

    mock_web_ctx.index_flow_history_service.get_history.return_value = ResCommonResponse(
        rt_cd=ErrorCode.SUCCESS.value,
        msg1="ok",
        data={"code": "0001", "date": "20261023",
              "points": [{"time": "0935", "individual": 1, "foreign": -2, "institution": 3}]},
    )

    response = web_client.get("/api/market-index/0001/flow/history")

    assert response.status_code == 200
    body = response.json()
    assert body["rt_cd"] == "0"
    assert body["data"]["points"][0]["time"] == "0935"
    mock_web_ctx.index_flow_history_service.get_history.assert_called_once_with("0001")


def test_get_market_index_flow_history_without_service(web_client, mock_web_ctx):
    mock_web_ctx.index_flow_history_service = None

    body = web_client.get("/api/market-index/0001/flow/history").json()

    assert body["rt_cd"] == "1"
    assert body["data"] is None


def test_ai_stock_analysis_requires_enabled_ai(web_client, mock_web_ctx):
    mock_web_ctx.ai_stock_analyzer = None

    response = web_client.post("/api/stock/005930/ai-analysis")

    assert response.status_code == 503
    assert "AI 분석" in response.json()["detail"]


def test_ai_stock_analysis_rejects_invalid_code(web_client, mock_web_ctx):
    mock_web_ctx.ai_stock_analyzer = MagicMock()

    response = web_client.post("/api/stock/ABC/ai-analysis")

    assert response.status_code == 400


def test_ai_stock_analysis_returns_429_when_daily_limit_is_reached(
    web_client, mock_web_ctx
):
    from services.ai_usage_limiter import AiUsageLimitExceeded

    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = (
        ResCommonResponse(rt_cd="0", msg1="성공", data={"price": "70000"})
    )
    mock_web_ctx.stock_query_service.get_financial_ratio.return_value = (
        ResCommonResponse(rt_cd="1", msg1="없음", data=None)
    )
    mock_web_ctx.stock_query_service.get_investor_trade_daily_multi.return_value = (
        ResCommonResponse(rt_cd="1", msg1="없음", data=None)
    )
    mock_web_ctx.ai_stock_analyzer = MagicMock()
    mock_web_ctx.ai_stock_analyzer.analyze = AsyncMock(
        side_effect=AiUsageLimitExceeded(
            limit_kind="interactive",
            daily_limit=100,
            used=80,
            reset_at="2026-07-20T00:00:00-07:00",
            interactive_limit=80,
            disclosure_reserve=20,
        )
    )
    mock_web_ctx.minervini_stage_service = None
    mock_web_ctx.rs_rating_service = None
    mock_web_ctx.dart_disclosure_repository = None
    mock_web_ctx.stock_news_collector = None

    response = web_client.post("/api/stock/005930/ai-analysis")

    assert response.status_code == 429
    assert "일일" in response.json()["detail"]
    assert "공시" in response.json()["detail"]


def test_ai_stock_analysis_returns_504_with_reason_on_ai_timeout(
    web_client, mock_web_ctx
):
    """타임아웃은 일반 실패 문구가 아니라 원인이 드러나는 504로 알린다."""
    from services.ai_client import AiClientError

    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = (
        ResCommonResponse(rt_cd="0", msg1="성공", data={"price": "70000"})
    )
    mock_web_ctx.stock_query_service.get_financial_ratio.return_value = (
        ResCommonResponse(rt_cd="1", msg1="없음", data=None)
    )
    mock_web_ctx.stock_query_service.get_investor_trade_daily_multi.return_value = (
        ResCommonResponse(rt_cd="1", msg1="없음", data=None)
    )
    mock_web_ctx.ai_stock_analyzer = MagicMock()
    mock_web_ctx.ai_stock_analyzer.analyze = AsyncMock(
        side_effect=AiClientError("TIMEOUT", "AI 응답이 45초 안에 도착하지 않았습니다.")
    )
    mock_web_ctx.minervini_stage_service = None
    mock_web_ctx.rs_rating_service = None
    mock_web_ctx.dart_disclosure_repository = None
    mock_web_ctx.stock_news_collector = None

    response = web_client.post("/api/stock/005930/ai-analysis")

    assert response.status_code == 504
    assert "45초" in response.json()["detail"]


def test_ai_stock_analysis_collects_context_and_returns_source_status(
    web_client, mock_web_ctx
):
    from repositories.dart_disclosure_repository import StoredDisclosure
    from services.dart_disclosure_client import DartDisclosure
    from services.dart_disclosure_rule_service import DisclosureImportance

    mock_web_ctx.ai_stock_analyzer = MagicMock()
    mock_web_ctx.ai_stock_analyzer.analyze = AsyncMock(return_value="AI 종합 분석 결과")
    mock_web_ctx.stock_code_repository.get_name_by_code.return_value = "삼성전자"
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = (
        ResCommonResponse(
            rt_cd="0",
            msg1="성공",
            data={"price": "70000", "per": "15.2", "pbr": "1.4"},
        )
    )
    mock_web_ctx.stock_query_service.get_financial_ratio.return_value = (
        ResCommonResponse(
            rt_cd="0",
            msg1="성공",
            data=[{"stac_yymm": "202512", "roe_val": "9.5"}],
        )
    )
    mock_web_ctx.stock_query_service.get_investor_trade_daily_multi.return_value = (
        ResCommonResponse(
            rt_cd="0",
            msg1="성공",
            data=[{"frgn_ntby_tr_pbmn": "12000"}],
        )
    )
    mock_web_ctx.minervini_stage_service = MagicMock()
    mock_web_ctx.minervini_stage_service.get_stage_for_code = AsyncMock(
        return_value=(2, "상승 추세")
    )
    mock_web_ctx.rs_rating_service = MagicMock()
    mock_web_ctx.rs_rating_service.get_rating = AsyncMock(
        return_value=ResCommonResponse(
            rt_cd="0", msg1="성공", data={"rs_rating": 87}
        )
    )
    disclosure = DartDisclosure(
        corp_class="Y",
        corp_name="삼성전자",
        corp_code="00126380",
        stock_code="005930",
        report_name="분기보고서",
        receipt_no="20260715000001",
        filer_name="삼성전자",
        receipt_date="20260715",
    )
    mock_web_ctx.dart_disclosure_repository = MagicMock()
    mock_web_ctx.dart_disclosure_repository.get_recent_by_stock_code = AsyncMock(
        return_value=[
            StoredDisclosure(
                disclosure,
                DisclosureImportance(30, "NORMAL", ["정기보고서"]),
            )
        ]
    )
    mock_web_ctx.stock_news_collector = MagicMock()
    mock_web_ctx.stock_news_collector.collect = AsyncMock(
        return_value=[
            {
                "title": "삼성전자, HBM4 공급 계약",
                "press": "연합뉴스",
                "published_at": "2026.07.20 09:00",
                "url": "https://finance.naver.com/item/news_read.naver?article_id=1",
            }
        ]
    )

    response = web_client.post("/api/stock/005930/ai-analysis")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["analysis"] == "AI 종합 분석 결과"
    assert payload["code"] == "005930"
    assert all(payload["sources"].values())
    context = mock_web_ctx.ai_stock_analyzer.analyze.await_args.args[0]
    assert context["name"] == "삼성전자"
    assert context["current"]["price"] == "70000"
    assert context["financial"][0]["roe_val"] == "9.5"
    assert context["stage"]["stage"] == 2
    assert context["rs_rating"]["rs_rating"] == 87
    assert context["investor_flow"][0]["frgn_ntby_tr_pbmn"] == "12000"
    assert context["disclosures"][0]["report_name"] == "분기보고서"
    # AI 입력에는 원문 링크(url)를 빼고 제목·언론사·시각만 전달한다
    assert context["news"] == [
        {
            "title": "삼성전자, HBM4 공급 계약",
            "press": "연합뉴스",
            "published_at": "2026.07.20 09:00",
        }
    ]
    mock_web_ctx.stock_news_collector.collect.assert_awaited_once_with(
        "005930", limit=10
    )
    # 신호 줄이 없는 응답이면 signal 은 None 으로 내려간다
    assert payload["signal"] is None
    assert payload["signal_reason"] is None


def test_ai_stock_analysis_extracts_signal_from_first_line(web_client, mock_web_ctx):
    mock_web_ctx.ai_stock_analyzer = MagicMock()
    mock_web_ctx.ai_stock_analyzer.analyze = AsyncMock(
        return_value=(
            "신호: 상\n신호 근거: RS 87에 수급 순매수 우세\n"
            "한줄 요약: 데이터가 우호적입니다."
        )
    )
    mock_web_ctx.stock_code_repository.get_name_by_code.return_value = "삼성전자"
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = (
        ResCommonResponse(rt_cd="0", msg1="성공", data={"price": "70000"})
    )
    mock_web_ctx.stock_query_service.get_financial_ratio.return_value = (
        ResCommonResponse(rt_cd="1", msg1="없음", data=None)
    )
    mock_web_ctx.stock_query_service.get_investor_trade_daily_multi.return_value = (
        ResCommonResponse(rt_cd="1", msg1="없음", data=None)
    )
    mock_web_ctx.minervini_stage_service = None
    mock_web_ctx.rs_rating_service = None
    mock_web_ctx.dart_disclosure_repository = None
    mock_web_ctx.stock_news_collector = None

    response = web_client.post("/api/stock/005930/ai-analysis")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["signal"] == "상"
    assert payload["signal_reason"] == "RS 87에 수급 순매수 우세"
    assert payload["analysis"] == "한줄 요약: 데이터가 우호적입니다."


def test_ai_stock_analysis_continues_with_partial_source_failures(
    web_client, mock_web_ctx
):
    mock_web_ctx.ai_stock_analyzer = MagicMock()
    mock_web_ctx.ai_stock_analyzer.analyze = AsyncMock(
        return_value="사용 가능한 데이터 기반 분석"
    )
    mock_web_ctx.stock_code_repository.get_name_by_code.return_value = "삼성전자"
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = (
        ResCommonResponse(
            rt_cd="0",
            msg1="성공",
            data={"price": "70000"},
        )
    )
    mock_web_ctx.stock_query_service.get_financial_ratio.side_effect = RuntimeError(
        "재무 API 실패"
    )
    mock_web_ctx.stock_query_service.get_investor_trade_daily_multi.return_value = (
        ResCommonResponse(rt_cd="1", msg1="수급 조회 실패", data=None)
    )
    mock_web_ctx.minervini_stage_service = None
    mock_web_ctx.rs_rating_service = None
    mock_web_ctx.dart_disclosure_repository = None
    mock_web_ctx.stock_news_collector = None

    response = web_client.post("/api/stock/005930/ai-analysis")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["analysis"] == "사용 가능한 데이터 기반 분석"
    assert payload["sources"] == {
        "current": True,
        "financial": False,
        "stage": False,
        "rs_rating": False,
        "investor_flow": False,
        "disclosures": False,
        "news": False,
    }
    context = mock_web_ctx.ai_stock_analyzer.analyze.await_args.args[0]
    assert context["current"]["price"] == "70000"
    assert context["financial"] is None
    assert context["investor_flow"] is None
    assert context["news"] == []


@pytest.mark.asyncio
async def test_get_stock_chart(web_client, mock_web_ctx):
    """GET /api/chart/{code} 엔드포인트 테스트"""
    mock_web_ctx.stock_query_service.get_ohlcv.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data=[{"date": "20250101", "close": 100}]
    )
    response = web_client.get("/api/chart/005930?period=D")
    assert response.status_code == 200
    assert response.json()["data"][0]["close"] == 100


@pytest.mark.asyncio
async def test_get_stock_chart_indicators(web_client, mock_web_ctx):
    """GET /api/chart/{code} indicators=True 테스트"""
    mock_web_ctx.stock_query_service.get_ohlcv_with_indicators.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data={}
    )
    response = web_client.get("/api/chart/005930?period=D&indicators=true")
    assert response.status_code == 200
    mock_web_ctx.stock_query_service.get_ohlcv_with_indicators.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_bollinger_bands(web_client, mock_web_ctx):
    """GET /api/indicator/bollinger/{code} 엔드포인트 테스트"""
    from common.types import ResBollingerBand

    mock_web_ctx.indicator_service = AsyncMock()

    mock_band = ResBollingerBand(
        code="005930", date="20250101", close=70000.0,
        middle=69000.0, upper=71000.0, lower=67000.0
    )

    mock_web_ctx.indicator_service.get_bollinger_bands.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data=[mock_band]
    )

    response = web_client.get("/api/indicator/bollinger/005930?period=20&std_dev=2.0")

    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["rt_cd"] == "0"
    assert isinstance(json_resp["data"], list)
    assert json_resp["data"][0]["code"] == "005930"
    assert json_resp["data"][0]["upper"] == 71000.0

    mock_web_ctx.indicator_service.get_bollinger_bands.assert_awaited_once_with("005930", 20, 2.0)


@pytest.mark.asyncio
async def test_get_rsi(web_client, mock_web_ctx):
    """GET /api/indicator/rsi/{code} 엔드포인트 테스트"""
    from common.types import ResRSI

    mock_web_ctx.indicator_service = AsyncMock()

    mock_rsi = ResRSI(code="005930", date="20250101", close=70000.0, rsi=65.5)

    mock_web_ctx.indicator_service.get_rsi.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data=mock_rsi
    )

    response = web_client.get("/api/indicator/rsi/005930?period=14")

    assert response.status_code == 200
    assert response.json()["data"]["rsi"] == 65.5
    mock_web_ctx.indicator_service.get_rsi.assert_awaited_once_with("005930", 14)


@pytest.mark.asyncio
async def test_get_moving_average(web_client, mock_web_ctx):
    """GET /api/indicator/ma/{code} 엔드포인트 테스트"""
    if not hasattr(mock_web_ctx, 'indicator_service') or not isinstance(mock_web_ctx.indicator_service, AsyncMock):
        mock_web_ctx.indicator_service = AsyncMock()

    mock_web_ctx.indicator_service.get_moving_average.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data=[{"ma": 100}]
    )
    response = web_client.get("/api/indicator/ma/005930")
    assert response.status_code == 200
    assert response.json()["data"][0]["ma"] == 100


@pytest.mark.asyncio
async def test_change_environment(web_client, mock_web_ctx):
    """POST /api/environment 엔드포인트 테스트"""
    mock_web_ctx.initialize_services = AsyncMock(return_value=True)
    mock_web_ctx.start_background_tasks_and_wait = AsyncMock()
    mock_web_ctx.get_env_type.return_value = "실전투자"

    response = web_client.post(
        "/api/environment",
        json={"is_paper": False, "real_mode_confirmation": "REAL"},
    )
    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["env_type"] == "실전투자"
    mock_web_ctx.initialize_services.assert_awaited_once_with(is_paper_trading=False)
    mock_web_ctx._initialize_price_subscriptions.assert_awaited_once_with(rebalance=False)
    mock_web_ctx.start_background_tasks_and_wait.assert_awaited_once_with(
        schedule_price_subscriptions=False
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("success", [True, False])
async def test_change_environment_updates_startup_health_alerts(web_client, mock_web_ctx, success):
    """환경 전환 재시도 결과로 기동 브로커 알림을 해제/보고한다 (M-12)."""
    mock_web_ctx.initialize_services = AsyncMock(return_value=success)
    mock_web_ctx.start_background_tasks_and_wait = AsyncMock()
    mock_web_ctx.get_env_type.return_value = "모의투자"

    with patch("view.web.routes.stock.report_startup_health", new_callable=AsyncMock) as mock_report:
        web_client.post("/api/environment", json={"is_paper": True})

    mock_report.assert_awaited_once_with(
        mock_web_ctx.operator_alert_service,
        mock_web_ctx.stock_code_repository,
        services_ready=success,
        logger=mock_web_ctx.logger,
    )


@pytest.mark.asyncio
async def test_change_environment_to_real_requires_confirmation(web_client, mock_web_ctx):
    mock_web_ctx.initialize_services = AsyncMock(return_value=True)

    response = web_client.post("/api/environment", json={"is_paper": False})

    assert response.status_code == 400
    mock_web_ctx.initialize_services.assert_not_awaited()


@pytest.mark.asyncio
async def test_change_environment_to_paper_does_not_require_confirmation(web_client, mock_web_ctx):
    mock_web_ctx.initialize_services = AsyncMock(return_value=True)
    mock_web_ctx.start_background_tasks_and_wait = AsyncMock()
    mock_web_ctx.get_env_type.return_value = "paper"

    response = web_client.post("/api/environment", json={"is_paper": True})

    assert response.status_code == 200
    mock_web_ctx.initialize_services.assert_awaited_once_with(is_paper_trading=True)
    mock_web_ctx._initialize_price_subscriptions.assert_awaited_once_with(rebalance=False)
    mock_web_ctx.start_background_tasks_and_wait.assert_awaited_once_with(
        schedule_price_subscriptions=False
    )


@pytest.mark.asyncio
async def test_change_environment_failure(web_client, mock_web_ctx):
    """POST /api/environment 실패 테스트"""
    mock_web_ctx.initialize_services = AsyncMock(return_value=False)
    response = web_client.post("/api/environment", json={"is_paper": True})
    assert response.status_code == 500


@pytest.mark.asyncio
async def test_get_status_ctx_none(web_client, monkeypatch):
    """GET /api/status - ctx가 None일 때의 동작 테스트"""
    import view.web.routes.stock as stock
    monkeypatch.setattr(stock, "_get_ctx", lambda: None)
    
    response = web_client.get("/api/status")
    
    assert response.status_code == 200
    assert response.json() == {
        "market_open": False,
        "env_type": "미설정",
        "is_paper_trading": True,
        "current_time": "",
        "initialized": False,
        "market_mode": "domestic",
        "enabled_market_modes": ["domestic"],
    }


@pytest.mark.asyncio
async def test_get_status_cached(web_client, mock_web_ctx):
    """GET /api/status - 캐시된 status가 갱신되어 반환되는지 테스트"""
    from view.web.routes import stock
    import time
    
    # 캐시 강제 설정 (TTL 이내)
    stock._status_cache = {
        "market_open": True,
        "env_type": "테스트",
        "current_time": "old_time",
        "initialized": True
    }
    stock._status_cache_ts = time.monotonic()
    
    mock_web_ctx.get_current_time_str.return_value = "new_time"
    response = web_client.get("/api/status")
    
    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["env_type"] == "테스트"
    # 캐시를 반환하되 시간은 갱신되었는지 확인
    assert json_resp["current_time"] == "new_time"
    assert json_resp["market_mode"] == "domestic"
    assert json_resp["enabled_market_modes"] == ["domestic"]


@pytest.mark.asyncio
async def test_get_market_mode(web_client, mock_web_ctx):
    """GET /api/market-mode는 현재 market_mode를 반환한다."""
    mock_web_ctx.market_mode = "overseas_us"

    response = web_client.get("/api/market-mode")

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "market_mode": "overseas_us",
        "enabled_market_modes": ["domestic", "overseas_us"],
        "requires_reinitialize": False,
    }


@pytest.mark.asyncio
async def test_change_market_mode_marks_reinitialize(web_client, mock_web_ctx):
    """POST /api/market-mode는 허용된 mode만 반영하고 재초기화 필요 여부를 반환한다."""
    response = web_client.post("/api/market-mode", json={"market_mode": "overseas_us"})

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["market_mode"] == "overseas_us"
    assert response.json()["enabled_market_modes"] == ["domestic", "overseas_us"]
    assert response.json()["requires_reinitialize"] is True
    assert mock_web_ctx.market_mode == "overseas_us"


@pytest.mark.asyncio
async def test_get_market_mode_reports_enabled_markets(web_client, mock_web_ctx):
    """GET /api/market-mode는 active mode와 enabled market 목록을 함께 반환한다."""
    mock_web_ctx.market_mode = "domestic"
    mock_web_ctx.enabled_market_modes = ["domestic", "overseas_us"]

    response = web_client.get("/api/market-mode")

    assert response.status_code == 200
    assert response.json()["market_mode"] == "domestic"
    assert response.json()["enabled_market_modes"] == ["domestic", "overseas_us"]


@pytest.mark.asyncio
async def test_change_market_mode_invalid(web_client, mock_web_ctx):
    """POST /api/market-mode는 domestic/overseas_us 외 값을 거부한다."""
    response = web_client.post("/api/market-mode", json={"market_mode": "crypto"})

    assert response.status_code == 400
    assert mock_web_ctx.market_mode == "domestic"


@pytest.mark.asyncio
async def test_get_overseas_stock_price_calls_service(web_client, mock_web_ctx):
    """GET /api/overseas/stock/{symbol}은 해외 조회 서비스를 호출한다."""
    mock_web_ctx.enabled_market_modes = ["domestic", "overseas_us"]
    mock_web_ctx.stock_query_service.get_overseas_price.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data={"symbol": "AAPL", "price": 190.0}
    )

    response = web_client.get("/api/overseas/stock/AAPL?exchange=NASD")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["symbol"] == "AAPL"
    assert data["feature_coverage"]["market"] == "overseas_us"
    assert "현재가" in data["feature_coverage"]["supported"]
    assert "국내장 종목 상세/재무 지표" in data["feature_coverage"]["unsupported"]
    assert "국내장 AI 종합 분석" in data["feature_coverage"]["unsupported"]
    mock_web_ctx.stock_query_service.get_overseas_price.assert_awaited_once_with(
        "AAPL", exchange=OverseasExchange.NASD
    )


@pytest.mark.asyncio
async def test_get_overseas_stock_price_timeout(web_client, mock_web_ctx):
    """GET /api/overseas/stock/{symbol}은 타임아웃 시 에러 응답을 반환한다."""
    import asyncio

    mock_web_ctx.enabled_market_modes = ["domestic", "overseas_us"]
    mock_web_ctx.stock_query_service.get_overseas_price.side_effect = asyncio.TimeoutError()

    response = web_client.get("/api/overseas/stock/AAPL?exchange=NASD")

    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["rt_cd"] == "1"
    assert "초과" in json_resp["msg1"]


@pytest.mark.asyncio
async def test_get_overseas_stock_chart_calls_service(web_client, mock_web_ctx):
    """GET /api/overseas/chart/{symbol}은 해외 일봉 조회 서비스를 호출한다."""
    mock_web_ctx.enabled_market_modes = ["domestic", "overseas_us"]
    mock_web_ctx.stock_query_service.get_overseas_dailyprice.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data=[{"date": "20250101", "close": 190.0}]
    )

    response = web_client.get("/api/overseas/chart/AAPL?exchange=NYSE&period=W")

    assert response.status_code == 200
    assert response.json()["data"][0]["close"] == 190.0
    mock_web_ctx.stock_query_service.get_overseas_dailyprice.assert_awaited_once_with(
        "AAPL",
        exchange=OverseasExchange.NYSE,
        period="W",
        start_date="",
        end_date="",
    )


@pytest.mark.asyncio
async def test_get_overseas_stock_chart_timeout(web_client, mock_web_ctx):
    """GET /api/overseas/chart/{symbol}은 타임아웃 시 에러 응답을 반환한다."""
    import asyncio

    mock_web_ctx.enabled_market_modes = ["domestic", "overseas_us"]
    mock_web_ctx.stock_query_service.get_overseas_dailyprice.side_effect = asyncio.TimeoutError()

    response = web_client.get("/api/overseas/chart/AAPL?exchange=NASD")

    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["rt_cd"] == "1"
    assert "초과" in json_resp["msg1"]


@pytest.mark.asyncio
async def test_get_overseas_market_cap_uses_us_only_summary_service(web_client, mock_web_ctx):
    """해외 시총 화면 API는 국내 시총 조회 없이 미국 대형주 요약만 반환한다."""
    mock_web_ctx.enabled_market_modes = ["domestic", "overseas_us"]
    mock_web_ctx.market_cap_gap_service = MagicMock()
    mock_web_ctx.market_cap_gap_service.get_us_market_caps = AsyncMock(return_value={
        "fx_rate": 1400.0,
        "items": [{
            "symbol": "NVDA",
            "name": "NVIDIA",
            "currency": "USD",
            "market_cap_usd": 3_000_000_000_000,
            "market_cap_krw": 4_200_000_000_000_000,
        }],
    })

    response = web_client.get("/api/overseas/market-cap")

    assert response.status_code == 200
    body = response.json()
    assert body["rt_cd"] == "0"
    assert body["data"]["items"][0]["symbol"] == "NVDA"
    mock_web_ctx.market_cap_gap_service.get_us_market_caps.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_stocks_list(web_client, mock_web_ctx):
    """GET /api/stocks/list 엔드포인트 테스트"""
    mock_web_ctx.stock_code_repository.name_to_code = {"삼성전자": "005930", "카카오": "035720"}
    response = web_client.get("/api/stocks/list")
    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["count"] == 2
    assert {"c": "005930", "n": "삼성전자"} in json_resp["stocks"]


@pytest.mark.asyncio
async def test_get_overseas_stocks_list(web_client, mock_web_ctx):
    """GET /api/overseas/stocks/list 엔드포인트 테스트"""
    mock_web_ctx.overseas_stock_code_repository.all_symbols.return_value = [
        {"s": "AAPL", "n": "Apple Inc", "e": "NASD"},
        {"s": "LLY", "n": "Eli Lilly and Co", "e": "NYSE"},
    ]
    response = web_client.get("/api/overseas/stocks/list")
    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["count"] == 2
    assert {"s": "AAPL", "n": "Apple Inc", "e": "NASD"} in json_resp["stocks"]


@pytest.mark.asyncio
async def test_get_overseas_stocks_list_no_repo(web_client, mock_web_ctx):
    """리포지토리가 None이면 빈 목록을 반환한다."""
    mock_web_ctx.overseas_stock_code_repository = None
    response = web_client.get("/api/overseas/stocks/list")
    assert response.status_code == 200
    assert response.json() == {"stocks": [], "count": 0}


@pytest.mark.asyncio
async def test_search_stock_by_name(web_client, mock_web_ctx):
    """GET /api/stock/search 엔드포인트 테스트 (빈 쿼리 및 정상 쿼리)"""
    # 빈 문자열 검색
    response_empty = web_client.get("/api/stock/search?q=   ")
    assert response_empty.status_code == 200
    assert response_empty.json()["results"] == []

    # 정상 검색
    mock_web_ctx.stock_code_repository.search_by_name.return_value = [{"c": "005930", "n": "삼성전자"}]
    response_valid = web_client.get("/api/stock/search?q=삼성")
    assert response_valid.status_code == 200
    assert response_valid.json()["results"] == [{"c": "005930", "n": "삼성전자"}]
    mock_web_ctx.stock_code_repository.search_by_name.assert_called_once_with("삼성")


@pytest.mark.asyncio
async def test_get_stock_price_by_name_not_found(web_client, mock_web_ctx):
    """GET /api/stock/{name} - 이름으로 검색 실패 시 에러 반환 테스트"""
    mock_web_ctx.stock_code_repository.get_code_by_name.return_value = None
    response = web_client.get("/api/stock/없는종목")
    
    assert response.status_code == 200
    json_resp = response.json()
    assert json_resp["rt_cd"] == "1"
    assert "찾을 수 없습니다" in json_resp["msg1"]


@pytest.mark.asyncio
async def test_change_environment_ctx_none(web_client, monkeypatch):
    """POST /api/environment - ctx가 None일 때의 503 동작 테스트"""
    import view.web.api_common as api_common
    monkeypatch.setattr(api_common, "_ctx", None)
    
    response = web_client.post(
        "/api/environment",
        json={"is_paper": False, "real_mode_confirmation": "REAL"},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "서비스가 초기화되지 않았습니다."


@pytest.mark.asyncio
async def test_get_stock_rs_rating_disabled_and_success(web_client, mock_web_ctx):
    """RS Rating 서비스 비활성화/정상 응답 분기 검증."""
    mock_web_ctx.rs_rating_service = None
    response = web_client.get("/api/stock/005930/rs_rating")
    assert response.status_code == 200
    assert "비활성화" in response.json()["msg1"]

    mock_web_ctx.rs_rating_service = MagicMock()
    mock_web_ctx.rs_rating_service.get_rating = AsyncMock(
        return_value=ResCommonResponse(rt_cd="0", msg1="OK", data={"code": "005930", "rating": 95})
    )
    response = web_client.get("/api/stock/005930/rs_rating")
    assert response.status_code == 200
    assert response.json()["data"]["rating"] == 95


@pytest.mark.asyncio
async def test_get_stock_stage_disabled_and_success(web_client, mock_web_ctx):
    """Minervini Stage 서비스 비활성화/정상 응답 분기 검증."""
    mock_web_ctx.minervini_stage_service = None
    response = web_client.get("/api/stock/005930/stage")
    assert response.status_code == 200
    assert "비활성화" in response.json()["msg1"]

    mock_web_ctx.minervini_stage_service = MagicMock()
    mock_web_ctx.minervini_stage_service.get_stage_for_code = AsyncMock(return_value=(2, "상승 추세"))
    response = web_client.get("/api/stock/005930/stage")
    assert response.status_code == 200
    assert response.json()["data"]["stage"] == 2
    assert response.json()["data"]["reason"] == "상승 추세"


@pytest.mark.asyncio
async def test_get_stock_detail_invalid_exchange_falls_back_to_krx(web_client, mock_web_ctx):
    """상세조회 exchange 값이 잘못되면 KRX로 폴백한다."""
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data={"code": "005930"}
    )
    response = web_client.get("/api/stock/005930/detail?exchange=INVALID")
    assert response.status_code == 200

    from common.types import Exchange
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.assert_awaited_once_with(
        "005930",
        caller="stock.py - get_stock_detail",
        exchange=Exchange.KRX,
        force_fresh=True,
    )


@pytest.mark.asyncio
async def test_get_stock_price_timeout_and_invalid_exchange(web_client, mock_web_ctx):
    """현재가 조회 타임아웃과 exchange 폴백 분기 검증."""
    import asyncio
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.side_effect = asyncio.TimeoutError()
    response = web_client.get("/api/stock/005930?exchange=BAD")
    assert response.status_code == 200
    assert "초과" in response.json()["msg1"]


@pytest.mark.asyncio
async def test_get_stock_price_by_name_and_background_tasks(web_client, mock_web_ctx):
    """종목명 해석 및 background task 생성 분기 검증."""
    mock_web_ctx.stock_code_repository.get_code_by_name.return_value = "005930"
    mock_web_ctx.stock_query_service.handle_get_current_stock_price.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data={"price": 70000}
    )
    mock_web_ctx.price_subscription_service = MagicMock()
    mock_web_ctx.price_subscription_service.add_subscription = AsyncMock()
    mock_web_ctx.stock_query_service.get_ohlcv = AsyncMock()

    created = []
    def fake_create_task(coro):
        created.append(coro)
        coro.close()
        return MagicMock()

    with patch("view.web.routes.stock.asyncio.create_task", side_effect=fake_create_task):
        response = web_client.get("/api/stock/삼성전자")

    assert response.status_code == 200
    assert len(created) == 2


@pytest.mark.asyncio
async def test_get_stock_chart_invalid_exchange_fallback(web_client, mock_web_ctx):
    """차트 조회 exchange 값이 잘못되면 KRX로 폴백한다."""
    mock_web_ctx.stock_query_service.get_ohlcv.return_value = ResCommonResponse(
        rt_cd="0", msg1="Success", data=[]
    )
    response = web_client.get("/api/chart/005930?exchange=BAD")
    assert response.status_code == 200

    from common.types import Exchange
    mock_web_ctx.stock_query_service.get_ohlcv.assert_awaited_once_with(
        "005930", "D", caller="stock.py - get_stock_chart", exchange=Exchange.KRX
    )


# --- POST /api/stock/{code}/ai-news -------------------------------------------------

_SAMPLE_NEWS = [
    {
        "title": "삼성전자, HBM4 양산 계약 체결",
        "press": "연합뉴스",
        "published_at": "2026.07.20 09:10",
        "url": "https://finance.naver.com/item/news_read.naver?article_id=1",
    },
    {
        "title": "코스피 이번 주 운명의 한 주",
        "press": "주간조선",
        "published_at": "2026.07.19 18:00",
        "url": "https://finance.naver.com/item/news_read.naver?article_id=2",
    },
]


def _setup_news_ctx(mock_web_ctx, *, news=None, analysis="AI 뉴스 검토 결과"):
    mock_web_ctx.ai_news_analyzer = MagicMock()
    mock_web_ctx.ai_news_analyzer.analyze = AsyncMock(return_value=analysis)
    mock_web_ctx.stock_news_collector = MagicMock()
    mock_web_ctx.stock_news_collector.collect = AsyncMock(
        return_value=_SAMPLE_NEWS if news is None else news
    )
    mock_web_ctx.stock_code_repository.get_name_by_code.return_value = "삼성전자"
    return mock_web_ctx


def test_ai_news_review_returns_analysis_and_article_list(web_client, mock_web_ctx):
    _setup_news_ctx(mock_web_ctx)

    response = web_client.post("/api/stock/005930/ai-news")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["analysis"] == "AI 뉴스 검토 결과"
    assert payload["news_count"] == 2
    assert payload["news"][0]["title"] == "삼성전자, HBM4 양산 계약 체결"
    assert payload["name"] == "삼성전자"
    context = mock_web_ctx.ai_news_analyzer.analyze.await_args.args[0]
    assert context["code"] == "005930"
    assert context["news"] == _SAMPLE_NEWS
    # 신호 줄이 없는 응답이면 signal 은 None 으로 내려간다
    assert payload["signal"] is None
    assert payload["signal_reason"] is None


def test_ai_news_review_extracts_signal_from_first_line(web_client, mock_web_ctx):
    _setup_news_ctx(
        mock_web_ctx,
        analysis=(
            "신호: 하\n신호 근거: 레버리지 손실 악재 기사가 다수\n"
            "한줄 요약: 악재가 우세합니다."
        ),
    )

    response = web_client.post("/api/stock/005930/ai-news")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["signal"] == "하"
    assert payload["signal_reason"] == "레버리지 손실 악재 기사가 다수"
    assert payload["analysis"] == "한줄 요약: 악재가 우세합니다."


def test_ai_news_review_skips_ai_call_when_no_news(web_client, mock_web_ctx):
    """뉴스가 없으면 일일 사용량을 쓰지 않아야 한다."""
    _setup_news_ctx(mock_web_ctx, news=[])

    response = web_client.post("/api/stock/005930/ai-news")

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["analysis"] is None
    assert payload["news_count"] == 0
    mock_web_ctx.ai_news_analyzer.analyze.assert_not_awaited()


def test_ai_news_review_survives_collector_failure(web_client, mock_web_ctx):
    _setup_news_ctx(mock_web_ctx)
    mock_web_ctx.stock_news_collector.collect = AsyncMock(
        side_effect=RuntimeError("scrape boom")
    )

    response = web_client.post("/api/stock/005930/ai-news")

    assert response.status_code == 200
    assert response.json()["data"]["news_count"] == 0
    mock_web_ctx.ai_news_analyzer.analyze.assert_not_awaited()


def test_ai_news_review_requires_enabled_ai(web_client, mock_web_ctx):
    _setup_news_ctx(mock_web_ctx)
    mock_web_ctx.ai_news_analyzer = None

    response = web_client.post("/api/stock/005930/ai-news")

    assert response.status_code == 503


def test_ai_news_review_rejects_invalid_code(web_client, mock_web_ctx):
    _setup_news_ctx(mock_web_ctx)

    response = web_client.post("/api/stock/ABC/ai-news")

    assert response.status_code == 400


def test_ai_news_review_returns_429_when_daily_limit_is_reached(
    web_client, mock_web_ctx
):
    from services.ai_usage_limiter import AiUsageLimitExceeded

    _setup_news_ctx(mock_web_ctx)
    mock_web_ctx.ai_news_analyzer.analyze = AsyncMock(
        side_effect=AiUsageLimitExceeded(
            limit_kind="interactive",
            daily_limit=100,
            used=80,
            reset_at="2026-07-21T00:00:00-07:00",
            interactive_limit=80,
            disclosure_reserve=20,
        )
    )

    response = web_client.post("/api/stock/005930/ai-news")

    assert response.status_code == 429


def test_ai_news_review_returns_502_on_ai_failure_or_blank_result(
    web_client, mock_web_ctx
):
    _setup_news_ctx(mock_web_ctx)
    mock_web_ctx.ai_news_analyzer.analyze = AsyncMock(side_effect=RuntimeError("boom"))
    assert web_client.post("/api/stock/005930/ai-news").status_code == 502

    _setup_news_ctx(mock_web_ctx, analysis="")
    assert web_client.post("/api/stock/005930/ai-news").status_code == 502


def test_get_premarket_direction_returns_forecast(web_client, mock_web_ctx):
    """GET /api/market/premarket-direction 은 양음봉·전일 대비 방향 확률을 내려준다."""
    from unittest.mock import AsyncMock

    forecast = {
        "ok": True, "date": "2026-11-19", "base_date": "2026-11-18",
        "targets": [
            {"code": "KOSPI", "name": "코스피", "probability": 0.72, "outlook": "상승 우세",
             "body_probability": 0.58, "body_outlook": "양봉 우세", "train_days": 1450},
            {"code": "000660", "name": "SK하이닉스", "probability": 0.31, "outlook": "하락 우세",
             "body_probability": 0.44, "body_outlook": "음봉 우세", "train_days": 1450},
        ],
        "features": [{"name": "spx", "label": "S&P500", "value": 0.012}],
    }
    mock_web_ctx.premarket_direction_service.get_or_compute = AsyncMock(return_value=forecast)

    body = web_client.get("/api/market/premarket-direction").json()

    assert body == {"rt_cd": "0", "msg1": "장전 방향 예측 조회 성공", "data": forecast}


def test_get_premarket_direction_reports_failure(web_client, mock_web_ctx):
    from unittest.mock import AsyncMock

    mock_web_ctx.premarket_direction_service.get_or_compute = AsyncMock(
        return_value={"ok": False, "date": "2026-11-19", "error": "시세 수신 실패: vix"}
    )

    body = web_client.get("/api/market/premarket-direction").json()

    assert body["rt_cd"] == "1"
    assert "vix" in body["msg1"]
    assert body["data"] is None


def test_get_premarket_direction_without_service(web_client, mock_web_ctx):
    mock_web_ctx.premarket_direction_service = None

    body = web_client.get("/api/market/premarket-direction").json()

    assert body["rt_cd"] == "1"
    assert body["data"] is None


def _setup_valuation_data(mock_web_ctx):
    rows = [
        {"code": f"00000{i}", "per": per, "pbr": pbr, "eps": 100.0}
        for i, (per, pbr) in enumerate(zip([5, 10, 15, 20, 25, 30], [0.5, 1, 1.5, 2, 2.5, 3]))
    ]
    mock_web_ctx.stock_repository.get_latest_trade_date = AsyncMock(return_value="20261214")
    mock_web_ctx.stock_repository.get_all_daily_snapshots = AsyncMock(return_value=rows)
    mock_web_ctx.theme_classification_repository.get_code_category_map = AsyncMock(
        return_value={r["code"]: "화학" for r in rows}
    )


def test_get_valuation_labels_returns_requested_codes(web_client, mock_web_ctx):
    """GET /api/valuation-labels — 요청한 종목의 업종 대비 라벨만 돌려준다."""
    _setup_valuation_data(mock_web_ctx)

    response = web_client.get("/api/valuation-labels?codes=000000,000005,999999")

    assert response.status_code == 200
    body = response.json()
    assert body["rt_cd"] == "0"
    assert set(body["data"]) == {"000000", "000005"}
    assert body["data"]["000000"]["text"] == "업종 대비 낮음"
    assert body["data"]["000000"]["rule_version"] == 1
    assert body["data"]["000005"]["text"] == "업종 대비 높음"


def test_get_valuation_labels_reuses_service_between_requests(web_client, mock_web_ctx):
    """거래일이 같으면 스냅샷을 다시 읽지 않는다(자동완성 타이핑마다 전종목 재계산 방지)."""
    _setup_valuation_data(mock_web_ctx)

    web_client.get("/api/valuation-labels?codes=000000")
    web_client.get("/api/valuation-labels?codes=000001")

    assert mock_web_ctx.stock_repository.get_all_daily_snapshots.await_count == 1


def test_get_valuation_labels_rejects_too_many_codes(web_client, mock_web_ctx):
    codes = ",".join(f"{i:06d}" for i in range(101))

    response = web_client.get(f"/api/valuation-labels?codes={codes}")

    assert response.status_code == 400


def test_get_valuation_labels_empty_codes(web_client, mock_web_ctx):
    response = web_client.get("/api/valuation-labels?codes=")

    assert response.status_code == 200
    assert response.json()["data"] == {}
