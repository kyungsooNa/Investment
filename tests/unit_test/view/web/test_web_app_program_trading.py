import pytest
from unittest.mock import MagicMock, AsyncMock, patch, call
from view.web.web_app_initializer import WebAppContext
from repositories.streaming_stock_repo import StreamingType


@pytest.fixture
def mock_ctx():
    """WebAppContext 픽스처 — streaming_stock_repo 기반 PT 구독 상태 관리."""
    app_context = MagicMock()
    app_context.env = MagicMock()

    with patch('view.web.web_app_initializer.ProgramTradingStreamService') as MockRDM, \
         patch('view.web.web_app_initializer.StockRepository'), \
         patch('view.web.web_app_initializer.StockCodeRepository'), \
         patch('view.web.web_app_initializer.OverseasStockCodeRepository'), \
         patch('view.web.web_app_initializer.VirtualTradeService'), \
         patch('view.web.web_app_initializer.Logger'):
        ctx = WebAppContext(app_context)
        ctx.logger = MagicMock()
        ctx.stock_query_service = AsyncMock()
        ctx.streaming_service = MagicMock()
        ctx.streaming_service.connect_websocket = AsyncMock(return_value=True)
        ctx.streaming_service.subscribe_program_trading = AsyncMock(return_value=True)
        ctx.streaming_service.wait_program_trading_ack = AsyncMock(return_value=True)
        ctx.streaming_service.subscribe_unified_price = AsyncMock(return_value=True)
        ctx.streaming_service.wait_unified_price_ack = AsyncMock(return_value=True)
        ctx.streaming_service.unsubscribe_program_trading = AsyncMock()
        ctx.streaming_service.unsubscribe_unified_price = AsyncMock()
        ctx.price_subscription_service = MagicMock()
        ctx.price_subscription_service.add_subscription = AsyncMock(return_value=True)
        ctx.price_subscription_service.remove_subscription = AsyncMock()
        ctx.broker = MagicMock()
        ctx.broker.is_websocket_receive_alive = MagicMock(return_value=True)
        ctx.program_trading_stream_service = MockRDM.return_value

        # WebSocketWatchdogTask mock
        ctx.websocket_watchdog_task = MagicMock()
        ctx.websocket_watchdog_task.force_reconnect_program_trading = AsyncMock()

        # PerformanceProfiler mock
        ctx.pm = MagicMock()
        ctx.pm.start_timer.return_value = 0.0

        # StreamingStockRepo mock — PT 구독 SSOT
        ctx.streaming_stock_repo = MagicMock()
        ctx.streaming_stock_repo.get_desired = MagicMock(return_value=set())
        ctx.streaming_stock_repo.mark_desired = AsyncMock()
        ctx.streaming_stock_repo.unmark_desired = AsyncMock()
        ctx.streaming_stock_repo.mark_active = AsyncMock()
        ctx.streaming_stock_repo.mark_inactive = AsyncMock()

        yield ctx


@pytest.mark.asyncio
async def test_start_program_trading_success(mock_ctx):
    """신규 구독 성공 케이스: 구독 API 호출 및 streaming_stock_repo 상태 등록 확인"""
    code = "005930"
    mock_ctx.streaming_stock_repo.get_desired.return_value = set()  # 미구독 상태

    result = await mock_ctx.start_program_trading(code)

    assert result is True
    mock_ctx.streaming_service.subscribe_program_trading.assert_called_once_with(code)
    mock_ctx.streaming_service.subscribe_unified_price.assert_not_called()
    mock_ctx.price_subscription_service.add_subscription.assert_not_awaited()
    mock_ctx.streaming_stock_repo.mark_desired.assert_called_once_with(
        code,
        StreamingType.PROGRAM_TRADING,
        source="manual",
    )
    mock_ctx.streaming_stock_repo.mark_active.assert_any_call(code, StreamingType.PROGRAM_TRADING)


@pytest.mark.asyncio
async def test_start_program_trading_does_not_add_companion_price_subscription(mock_ctx):
    """PT 구독이 성공해도 companion 체결가 구독은 추가하지 않는다."""
    code = "005930"
    mock_ctx.streaming_stock_repo.get_desired.return_value = set()
    mock_ctx.streaming_service.subscribe_program_trading.return_value = True

    result = await mock_ctx.start_program_trading(code)

    assert result is True
    mock_ctx.price_subscription_service.add_subscription.assert_not_awaited()
    mock_ctx.streaming_stock_repo.mark_desired.assert_called_once_with(
        code,
        StreamingType.PROGRAM_TRADING,
        source="manual",
    )
    mock_ctx.streaming_service.unsubscribe_program_trading.assert_not_called()


@pytest.mark.asyncio
async def test_start_manual_pt_requests_room_from_price_policy_when_no_automatic_pt(mock_ctx):
    code = "009150"
    mock_ctx.streaming_stock_repo.get_desired.return_value = set()
    mock_ctx.streaming_stock_repo.get_active.return_value = {"005930"}
    mock_ctx.streaming_stock_repo.get_pt_subscription_sources.return_value = {"005930": "manual"}
    mock_ctx.streaming_service.subscribe_program_trading.side_effect = [False, True]
    mock_ctx.price_subscription_service.make_room_for_manual_pt = AsyncMock(return_value=True)

    assert await mock_ctx.start_program_trading(code) is True

    mock_ctx.price_subscription_service.make_room_for_manual_pt.assert_awaited_once_with(code)
    assert mock_ctx.streaming_service.subscribe_program_trading.await_count == 2
    mock_ctx.streaming_stock_repo.mark_active.assert_awaited_once_with(code, StreamingType.PROGRAM_TRADING)


@pytest.mark.asyncio
async def test_stop_program_trading_keeps_independent_price_subscription(mock_ctx):
    """PT 해지 시 별도 체결가 구독 수요가 있으면 H0UNCNT0는 해지하지 않는다."""
    code = "005930"
    mock_ctx.streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {code}
        if stream_type in (StreamingType.PROGRAM_TRADING, StreamingType.UNIFIED_PRICE)
        else set()
    )

    await mock_ctx.stop_program_trading(code)

    mock_ctx.price_subscription_service.remove_subscription.assert_not_awaited()
    mock_ctx.streaming_service.unsubscribe_program_trading.assert_called_once_with(code)
    mock_ctx.streaming_service.unsubscribe_unified_price.assert_not_called()
    mock_ctx.streaming_stock_repo.mark_inactive.assert_any_call(code, StreamingType.PROGRAM_TRADING)
    assert call(code, StreamingType.UNIFIED_PRICE) not in mock_ctx.streaming_stock_repo.mark_inactive.call_args_list


@pytest.mark.asyncio
async def test_start_program_trading_already_subscribed_alive(mock_ctx):
    """기존 desired를 UI에서 다시 선택하면 수동 출처로 승격한다."""
    code = "005930"
    mock_ctx.streaming_stock_repo.get_desired.return_value = {code}  # 이미 구독 중
    mock_ctx.streaming_stock_repo.get_active.return_value = {code}
    mock_ctx.broker.is_websocket_receive_alive.return_value = True

    result = await mock_ctx.start_program_trading(code)

    assert result is True
    mock_ctx.streaming_service.connect_websocket.assert_not_called()
    mock_ctx.price_subscription_service.add_subscription.assert_not_awaited()
    mock_ctx.streaming_stock_repo.mark_desired.assert_awaited_once_with(
        code,
        StreamingType.PROGRAM_TRADING,
        source="manual",
    )


@pytest.mark.asyncio
async def test_start_program_trading_retries_desired_but_inactive_subscription(mock_ctx):
    """desired에만 남은 종목은 수신 태스크가 살아 있어도 실제 구독을 다시 시도한다."""
    code = "005930"
    mock_ctx.streaming_stock_repo.get_desired.return_value = {code}
    mock_ctx.streaming_stock_repo.get_active.return_value = set()
    mock_ctx.broker.is_websocket_receive_alive.return_value = True

    result = await mock_ctx.start_program_trading(code)

    assert result is True
    mock_ctx.streaming_service.connect_websocket.assert_awaited_once()
    mock_ctx.streaming_service.subscribe_program_trading.assert_awaited_once_with(code)
    mock_ctx.streaming_stock_repo.mark_active.assert_awaited_once_with(
        code, StreamingType.PROGRAM_TRADING
    )


@pytest.mark.asyncio
async def test_start_program_trading_dead_reconnect_success(mock_ctx):
    """desired에 있고 연결이 죽어있어서 재연결 시도 후 여전히 desired에 있으면 성공"""
    code = "005930"
    mock_ctx.streaming_stock_repo.get_desired.return_value = {code}
    mock_ctx.broker.is_websocket_receive_alive.return_value = False

    result = await mock_ctx.start_program_trading(code)

    assert result is True
    mock_ctx.websocket_watchdog_task.force_reconnect_program_trading.assert_called_once()


@pytest.mark.asyncio
async def test_start_program_trading_dead_reconnect_fail_retry_success(mock_ctx):
    """재연결 시도 후 desired에서 제거됨 → 신규 구독 재시도 성공"""
    code = "005930"
    mock_ctx.broker.is_websocket_receive_alive.return_value = False

    # 처음: desired에 있음 → 재연결 후: desired에서 제거됨
    mock_ctx.streaming_stock_repo.get_desired.side_effect = [
        {code},   # 1차 체크: 이미 구독 중 판단
        set(),    # 재연결 후 체크: 실패로 제거됨
    ]

    result = await mock_ctx.start_program_trading(code)

    assert result is True
    # 재연결 후 신규 구독 로직 실행 확인
    mock_ctx.streaming_service.connect_websocket.assert_called_once()
    mock_ctx.streaming_stock_repo.mark_desired.assert_called_once_with(
        code,
        StreamingType.PROGRAM_TRADING,
        source="manual",
    )
