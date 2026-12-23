"""
WebSocketWatchdogTask 단위 테스트.
프로그램매매 워치독/복원/재연결 및 태스크 라이프사이클 검증.
"""
import asyncio
import time
import pytest
from unittest.mock import MagicMock, AsyncMock, patch, ANY, call  # <- call 추가
from task.background.intraday.websocket_watchdog_task import WebSocketWatchdogTask
from services.market_calendar_service import MarketCalendarService
from interfaces.schedulable_task import TaskState
from repositories.streaming_stock_repo import StreamingType


# ── 공통 픽스처 ──────────────────────────────────────────────────────────────

def make_sleep_side_effect(cancel_after_calls=1):
    """
    지정된 횟수만큼은 정상적으로 반환하고, 그 이후에는 CancelledError를 발생시켜mock_price_subscription_service
    무한 루프를 빠져나오게 하는 asyncio.sleep 모킹용 side_effect 생성 헬퍼.
    """
    async def side_effect(*args, **kwargs):
        if side_effect.counter < cancel_after_calls:
            side_effect.counter += 1
            return
        raise asyncio.CancelledError
    side_effect.counter = 0
    return side_effect

def make_time_side_effect(*values):
    """time.time() 모킹용 side_effect — 주어진 값을 순서대로 반환하고,
    값이 소진되면 마지막 값을 계속 반환한다.

    호출 횟수에 의존하던 list 기반 side_effect와 달리, 구현이 time.time()을
    한 번 더 호출하더라도 StopIteration으로 깨지지 않는다.
    """
    seq = list(values)
    def side_effect(*args, **kwargs):
        return seq.pop(0) if len(seq) > 1 else seq[0]
    return side_effect

def _make_streaming_stock_repo(pt_desired=None):
    """StreamingStockRepo mock 생성 헬퍼."""
    repo = MagicMock()
    repo.get_desired = MagicMock(return_value=set(pt_desired or []))
    repo.get_active = MagicMock(return_value=set())
    repo.clear_active = AsyncMock()
    repo.mark_active = AsyncMock()
    repo.mark_inactive = AsyncMock()
    repo.mark_desired = AsyncMock()
    repo.unmark_desired = AsyncMock()
    return repo


@pytest.fixture
def mock_deps():
    streaming_service = MagicMock()
    streaming_service.connect_websocket = AsyncMock(return_value=True)
    streaming_service.subscribe_program_trading = AsyncMock(return_value=True)
    streaming_service.wait_program_trading_ack = AsyncMock(return_value=True)
    streaming_service.subscribe_unified_price = AsyncMock(return_value=True)
    streaming_service.wait_unified_price_ack = AsyncMock(return_value=True)
    streaming_service.unsubscribe_unified_price = AsyncMock()
    streaming_service.disconnect_websocket = AsyncMock()
    streaming_service.broker = MagicMock()
    streaming_service.broker.disconnect_websocket = AsyncMock()
    streaming_service.broker.is_websocket_receive_alive = MagicMock(return_value=True)

    program_trading_stream_service = MagicMock()
    program_trading_stream_service.last_data_ts = 0.0
    program_trading_stream_service.shutdown = AsyncMock()

    market_calendar_service = AsyncMock(spec=MarketCalendarService)
    market_calendar_service.is_market_open_now = AsyncMock(return_value=False)

    logger = MagicMock()

    streaming_stock_repo = _make_streaming_stock_repo()

    price_stream_service = MagicMock()
    price_stream_service.get_last_any_tick_ts = MagicMock(return_value=0.0)
    price_stream_service.get_stale_codes = MagicMock(return_value=[])
    price_stream_service.get_subscription_age = MagicMock(return_value=0.0)
    price_stream_service.get_last_tick_ts = MagicMock(return_value=0.0)

    return streaming_service, program_trading_stream_service, market_calendar_service, logger, streaming_stock_repo, price_stream_service


@pytest.fixture
def watchdog_task(mock_deps, mock_streaming_logger):
    streaming_service, program_trading_stream_service, market_calendar_service, logger, streaming_stock_repo, price_stream_service = mock_deps
    return WebSocketWatchdogTask(
        streaming_service=streaming_service,
        program_trading_stream_service=program_trading_stream_service,
        market_calendar_service=market_calendar_service,
        logger=logger,
        streaming_stock_repo=streaming_stock_repo,
        streaming_logger=mock_streaming_logger,
        price_stream_service=price_stream_service,
    )


@pytest.fixture
def mock_price_subscription_service():
    svc = MagicMock()
    svc.clear_active_state = MagicMock()
    svc._rebalance = AsyncMock()
    svc._refs = {"005930": 1, "000660": 1}
    # 속성명 수정: _active_codes -> _active_codes_price
    svc._active_codes_price = {"005930", "000660"} 
    return svc


@pytest.fixture
def mock_streaming_logger():
    logger = MagicMock()
    logger.log_watchdog_check = MagicMock()
    logger.log_subscription_recovery_start = MagicMock()
    logger.log_pt_subscribe = MagicMock()
    logger.log_price_subscribe = MagicMock()
    logger.log_pt_unsubscribe = MagicMock()
    logger.log_price_unsubscribe = MagicMock()
    logger.log_subscription_recovery_done = MagicMock()
    logger.log_restore = MagicMock()
    logger.log_reconnect = MagicMock()
    logger.log_price_data_gap = MagicMock()
    logger.log_stale_price_codes = MagicMock()
    logger.log_missing_reason = MagicMock()
    return logger


@pytest.fixture(autouse=True)
def realtime_health_check_clock():
    """watchdog 데이터 갭 테스트가 실행 시각에 의존하지 않도록 장중으로 고정한다."""
    market_time = time.struct_time((2026, 6, 4, 10, 0, 0, 3, 156, -1))
    with patch("task.background.intraday.websocket_watchdog_task.time.localtime", return_value=market_time):
        yield


# ── _restore_all_subscriptions 테스트 ────────────────────────────────────────

@pytest.mark.asyncio
async def test_restore_skipped_when_market_closed(watchdog_task):
    """_restore_all_subscriptions: 장 마감 중에는 WebSocket 연결 없이 즉시 반환한다."""
    svc = watchdog_task
    # fixture 기본값이 False지만 명시적으로 설정
    svc.mcs.is_market_open_now = AsyncMock(return_value=False)
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}

    await svc._restore_all_subscriptions()

    svc._streaming_service.connect_websocket.assert_not_called()
    svc._streaming_service.subscribe_program_trading.assert_not_called()
    svc._streaming_stock_repo.clear_active.assert_not_called()


@pytest.mark.asyncio
async def test_restore_program_trading_success(watchdog_task, mock_deps):
    """_restore_all_subscriptions: 모든 PT 종목 구독 복원 성공 케이스."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    codes = ["005930", "000660"]
    svc._streaming_stock_repo.get_desired.return_value = set(codes)

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):
        await svc._restore_all_subscriptions()

    assert svc._streaming_service.connect_websocket.call_count == 1
    assert svc._streaming_service.subscribe_program_trading.call_count == 2
    svc._streaming_service.subscribe_unified_price.assert_not_awaited()
    svc._streaming_logger.log_subscription_recovery_done.assert_called_once()


@pytest.mark.asyncio
async def test_restore_only_manual_pt_when_persisted_sources_are_available(watchdog_task):
    """수동 PT만 직접 복원하고 program/legacy는 정책 동기화 또는 정리 대기로 남긴다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc.PT_RESTORE_MAX_CODES = 3
    codes = {"000001", "000002", "000003", "000004", "000005"}
    svc._streaming_stock_repo.get_desired.return_value = codes
    svc._streaming_stock_repo.get_pt_subscription_sources.return_value = {
        "000001": "legacy",
        "000002": "program",
        "000003": "manual",
        "000004": "manual",
        "000005": "program",
    }

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):
        await svc._restore_all_subscriptions()

    requested = [call.args[0] for call in svc._streaming_service.subscribe_program_trading.await_args_list]
    assert requested == ["000003", "000004"]
    assert svc._capacity_pending_pt_codes == {"000001", "000002", "000005"}
    svc._streaming_logger.log_pt_capacity_pending.assert_called_once_with(
        selected=["000003", "000004"],
        pending=["000002", "000005", "000001"],
        max_codes=3,
    )


@pytest.mark.asyncio
async def test_restore_prioritizes_manual_pt_over_medium_and_low_price_requests(
    watchdog_task, mock_price_subscription_service,
):
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service
    mock_price_subscription_service.MAX_WS_SLOTS = 40
    mock_price_subscription_service._refs = {
        f"P{index:05d}": {"price": {
            "priority": 1 if index < 12 else 2,
            "type": StreamingType.UNIFIED_PRICE,
        }} for index in range(39)
    }
    codes = {f"{index:06d}" for index in range(1, 7)}
    svc._streaming_stock_repo.get_desired.return_value = codes
    svc._streaming_stock_repo.get_pt_subscription_sources.return_value = {
        code: "manual" for code in codes
    }

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):
        await svc._restore_all_subscriptions()

    assert [c.args[0] for c in svc._streaming_service.subscribe_program_trading.await_args_list] == sorted(codes)
    assert not svc._capacity_pending_pt_codes
    mock_price_subscription_service.set_external_reserved_slots.assert_called_once_with(7)


@pytest.mark.asyncio
async def test_restore_makes_room_for_pending_manual_pt_on_full_socket(
    watchdog_task, mock_price_subscription_service,
):
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service
    mock_price_subscription_service.MAX_WS_SLOTS = 40
    mock_price_subscription_service._get_broker_ledger.return_value = {
        "total": 40,
        "price_codes": {f"P{index:05d}" for index in range(34)},
        "program_trading_codes": {"000001", "000002"},
    }
    codes = {f"{index:06d}" for index in range(1, 7)}
    svc._streaming_stock_repo.get_desired.return_value = codes
    svc._streaming_stock_repo.get_pt_subscription_sources.return_value = {code: "manual" for code in codes}
    call_order = MagicMock()
    call_order.attach_mock(mock_price_subscription_service._rebalance, "rebalance")
    call_order.attach_mock(svc._streaming_service.subscribe_program_trading, "subscribe")

    await svc._restore_all_subscriptions(reset_connection=False)

    assert call_order.mock_calls == [call.rebalance(), *[call.subscribe(code) for code in sorted(codes)], call.rebalance()]


@pytest.mark.asyncio
async def test_restore_reduces_pt_codes_to_preserve_requested_price_slots(
    watchdog_task,
    mock_price_subscription_service,
):
    """PT 복원이 현재 PRICE 요청의 슬롯을 선점하지 않는다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service
    svc.PT_RESTORE_MAX_CODES = 18
    mock_price_subscription_service.MAX_WS_SLOTS = 40
    mock_price_subscription_service._refs = {
        f"P{index:05d}": {
            "strategy": {
                "priority": 10,
                "type": StreamingType.UNIFIED_PRICE,
            }
        }
        for index in range(20)
    }
    pt_codes = {f"T{index:05d}" for index in range(18)}
    svc._streaming_stock_repo.get_desired.return_value = pt_codes
    svc._streaming_stock_repo.get_pt_subscription_sources.return_value = {
        code: "manual" for code in pt_codes
    }

    with patch(
        "task.background.intraday.websocket_watchdog_task.asyncio.sleep",
        new_callable=AsyncMock,
    ):
        await svc._restore_all_subscriptions()

    # 40슬롯 - PRICE 20 - 주문통보 1 = 19슬롯이고, PT는 1슬롯이므로 cap(18)까지 복원한다.
    assert svc._streaming_service.subscribe_program_trading.await_count == 18
    mock_price_subscription_service.set_external_reserved_slots.assert_called_once_with(19)
    assert len(svc._capacity_pending_pt_codes) == 0
    svc._streaming_logger.log_pt_capacity_pending.assert_not_called()


@pytest.mark.asyncio
async def test_restore_reserves_minimum_price_slots_without_current_price_requests(
    watchdog_task,
    mock_price_subscription_service,
):
    """시작 시 PRICE 요청이 없어도 이후 전략 구독을 위한 최소 슬롯을 남긴다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service
    svc.PT_RESTORE_MAX_CODES = 18
    svc.MIN_PRICE_RESERVED_SLOTS = 10
    mock_price_subscription_service.MAX_WS_SLOTS = 40
    mock_price_subscription_service._refs = {}
    pt_codes = {f"T{index:05d}" for index in range(18)}
    svc._streaming_stock_repo.get_desired.return_value = pt_codes
    svc._streaming_stock_repo.get_pt_subscription_sources.return_value = {
        code: "manual" for code in pt_codes
    }

    with patch(
        "task.background.intraday.websocket_watchdog_task.asyncio.sleep",
        new_callable=AsyncMock,
    ):
        await svc._restore_all_subscriptions()

    # 40슬롯 - PRICE 최소 10 - 주문통보 1 = 29슬롯이고, PT는 1슬롯이므로 cap(18)까지 복원한다.
    assert svc._streaming_service.subscribe_program_trading.await_count == 18
    mock_price_subscription_service.set_external_reserved_slots.assert_called_once_with(19)


@pytest.mark.asyncio
async def test_restore_program_trading_partial_failure(watchdog_task, mock_deps):
    """_restore_all_subscriptions: 구독 예외 종목은 desired 유지(재시도 대기), 성공 종목은 active 등록."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._streaming_service.connect_websocket = AsyncMock(return_value=True)

    # "000660"만 subscribe_program_trading에서 예외 발생
    async def subscribe_side_effect(code):
        if code == "000660":
            raise RuntimeError("subscribe fail")

    svc._streaming_service.subscribe_program_trading = AsyncMock(side_effect=subscribe_side_effect)
    svc._streaming_stock_repo.get_desired.return_value = {"005930", "000660"}

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):
        await svc._restore_all_subscriptions()

    # connect는 루프 밖에서 1회만 호출
    assert svc._streaming_service.connect_websocket.await_count == 1

    # 실패 종목도 desired에 유지 — unmark_desired 호출 없음
    svc._streaming_stock_repo.unmark_desired.assert_not_called()
    svc._streaming_logger.log_pt_restore_failed_pending.assert_called_once()


# ── _streaming_watchdog 테스트 ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_streaming_watchdog_market_closed(watchdog_task, mock_deps):
    """_streaming_watchdog: 장 마감 시 웹소켓 연결 종료 검증."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = False
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc._streaming_service.disconnect_websocket = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc._streaming_service.disconnect_websocket.assert_awaited_once()
    svc._streaming_logger.log_market_closed_disconnect.assert_called_once()


@pytest.mark.asyncio
async def test_streaming_watchdog_data_gap(watchdog_task, mock_deps):
    """_streaming_watchdog: PT 데이터 미수신 감지 및 재연결 시도 검증."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._program_trading_stream_service.last_data_ts = time.time() - 310  # 임계값 300초 초과
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True

    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_called_once()
    svc._streaming_logger.log_pt_data_gap.assert_called_once()
    data_gap_arg = svc._streaming_logger.log_pt_data_gap.call_args[0][0]
    assert data_gap_arg > 300


@pytest.mark.asyncio
async def test_streaming_watchdog_skips_data_gap_after_realtime_health_window(watchdog_task):
    """15:20 이후에는 동시호가 구간으로 보고 data gap 재연결을 하지 않는다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._streaming_stock_repo.get_active.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._program_trading_stream_service.last_data_ts = time.time() - 600
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc.force_reconnect = AsyncMock()
    after_realtime = time.struct_time((2026, 6, 4, 15, 21, 0, 3, 156, -1))

    with patch("task.background.intraday.websocket_watchdog_task.time.localtime", return_value=after_realtime), \
         patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_not_called()
    svc._streaming_logger.log_pt_data_gap.assert_not_called()


@pytest.mark.asyncio
async def test_streaming_watchdog_skips_price_data_gap_after_call_auction_start(watchdog_task):
    """15:20 이후 체결가 tick gap은 동시호가 구간으로 보고 재연결하지 않는다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    svc._streaming_stock_repo.get_active.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    svc._price_stream_service.get_last_any_tick_ts.return_value = time.time() - 600
    svc._price_stream_service.get_stale_codes.return_value = ["005930"]
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc.force_reconnect = AsyncMock()
    call_auction_time = time.struct_time((2026, 6, 4, 15, 21, 0, 3, 156, -1))

    with patch("task.background.intraday.websocket_watchdog_task.time.localtime", return_value=call_auction_time), \
         patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_not_called()
    svc._streaming_logger.log_price_data_gap.assert_not_called()


@pytest.mark.asyncio
async def test_streaming_watchdog_restores_desired_pt_when_not_active(watchdog_task):
    """desired PT가 있는데 active가 비어 있으면 장중 즉시 PT 복원을 시도한다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._streaming_stock_repo.get_active.return_value = set()
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc._restore_all_subscriptions = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc._streaming_logger.log_missing_reason.assert_called_once_with("005930", "pt_not_active")
    svc._restore_all_subscriptions.assert_awaited_once_with(reset_connection=False)


@pytest.mark.asyncio
async def test_streaming_watchdog_reconnects_when_active_pt_never_receives_data(watchdog_task):
    """active PT 구독 후에도 첫 데이터가 계속 없으면 재연결한다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._streaming_stock_repo.get_active.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._program_trading_stream_service.last_data_ts = 0.0
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(2)), \
         patch("task.background.intraday.websocket_watchdog_task.time.time", side_effect=make_time_side_effect(1000.0, 1301.0)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_called_once()
    assert svc.force_reconnect.call_args.kwargs["trigger"] == "pt_no_initial_data_301s"


@pytest.mark.asyncio
async def test_streaming_watchdog_resets_pt_no_initial_timer_when_data_arrives(watchdog_task):
    """첫 데이터가 도착하면(last_data_ts>0) PT 최초 수신 대기 타이머가 리셋되고
    재연결/복원을 하지 않는다 — 복구 후 오탐 재연결 방지."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._streaming_stock_repo.get_active.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    # 이전 tick에서 누적 중이던 "최초 수신 대기" 타이머가 있었다고 가정
    svc._pt_no_initial_data_started_ts = 1000.0
    svc._program_trading_stream_service.last_data_ts = time.time()  # 데이터 도착
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True

    svc.force_reconnect = AsyncMock()
    svc._restore_all_subscriptions = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    assert svc._pt_no_initial_data_started_ts is None
    svc.force_reconnect.assert_not_called()
    svc._restore_all_subscriptions.assert_not_awaited()


@pytest.mark.asyncio
async def test_streaming_watchdog_price_data_gap_triggers_reconnect(watchdog_task):
    """체결가 전역 수신 갭이 임계값을 넘으면 price_data_gap trigger로 재연결한다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    svc._price_stream_service.get_last_any_tick_ts.return_value = time.time() - 190
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc._streaming_logger.log_price_data_gap.assert_called_once()
    svc.force_reconnect.assert_called_once()
    assert svc.force_reconnect.call_args.kwargs["trigger"].startswith("price_data_gap_")


@pytest.mark.asyncio
async def test_streaming_watchdog_logs_stale_price_codes_without_reconnect(watchdog_task):
    """개별 stale 종목은 로그로 남기되 전역 gap이 없으면 즉시 재연결하지 않는다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930", "000660"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    svc._price_stream_service.get_last_any_tick_ts.return_value = time.time() - 30
    svc._price_stream_service.get_stale_codes.return_value = ["005930"]
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc._streaming_logger.log_stale_price_codes.assert_called_once_with(["005930"])
    svc.force_reconnect.assert_not_called()


@pytest.mark.asyncio
async def test_streaming_watchdog_rebalances_not_subscribed_codes(mock_deps, mock_streaming_logger, mock_price_subscription_service):
    """desired 상태인데 active가 아닌 종목은 not_subscribed로 기록 후 즉시 rebalance한다."""
    streaming_service, program_trading_stream_service, market_calendar_service, logger, streaming_stock_repo, price_stream_service = mock_deps
    market_calendar_service.is_market_open_now.return_value = True
    streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    streaming_stock_repo.get_active.side_effect = lambda stream_type: set()
    price_stream_service.get_subscription_age.return_value = 35.0

    svc = WebSocketWatchdogTask(
        streaming_service=streaming_service,
        program_trading_stream_service=program_trading_stream_service,
        market_calendar_service=market_calendar_service,
        logger=logger,
        streaming_stock_repo=streaming_stock_repo,
        streaming_logger=mock_streaming_logger,
        price_stream_service=price_stream_service,
        price_subscription_service=mock_price_subscription_service,
    )
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    mock_streaming_logger.log_missing_reason.assert_called_with("005930", "not_subscribed")
    mock_price_subscription_service._rebalance.assert_awaited_once()
    svc.force_reconnect.assert_not_called()


@pytest.mark.asyncio
async def test_streaming_watchdog_refreshes_subscribed_no_tick_codes(watchdog_task):
    """active까지 됐지만 첫 틱이 없는 stale 종목은 subscribed_no_tick으로 기록 후 개별 재구독한다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    svc._streaming_stock_repo.get_active.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    svc._price_stream_service.get_last_any_tick_ts.return_value = time.time() - 30
    svc._price_stream_service.get_stale_codes.return_value = ["005930"]
    svc._price_stream_service.get_subscription_age.return_value = 190.0
    svc._price_stream_service.get_last_tick_ts.return_value = 0.0
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc._streaming_service.wait_unified_price_ack = AsyncMock(return_value=True)
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(2)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc._streaming_logger.log_missing_reason.assert_called_with("005930", "subscribed_no_tick")
    svc._streaming_service.unsubscribe_unified_price.assert_awaited_once_with("005930")
    svc._streaming_service.subscribe_unified_price.assert_awaited_once_with("005930")
    svc._streaming_service.wait_unified_price_ack.assert_awaited_once_with("005930")
    svc.force_reconnect.assert_not_called()


@pytest.mark.asyncio
async def test_streaming_watchdog_no_reconnect_when_never_received(watchdog_task, mock_deps):
    """_streaming_watchdog: active 구독이 있고 첫 데이터 전(last_data_ts=0)이라도
    임계값(5분) 이내면 재연결도 복원도 하지 않는다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._streaming_stock_repo.get_active.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._program_trading_stream_service.last_data_ts = 0.0
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True

    svc.force_reconnect = AsyncMock()
    svc._restore_all_subscriptions = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_not_called()
    svc._restore_all_subscriptions.assert_not_awaited()


@pytest.mark.asyncio
async def test_streaming_watchdog_skips_when_no_repo(watchdog_task):
    """_streaming_stock_repo가 없으면 워치독이 아무것도 하지 않는다."""
    svc = watchdog_task
    svc._streaming_stock_repo = None
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_not_called()


# ── force_reconnect 테스트 ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_force_reconnect_program_trading(watchdog_task, mock_deps):
    """force_reconnect_program_trading: 연결 종료 후 재구독 검증."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._streaming_stock_repo.get_desired.return_value = {"005930", "000660"}

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):
        await svc.force_reconnect_program_trading()

    svc._streaming_service.disconnect_websocket.assert_awaited_once()
    assert svc._streaming_service.connect_websocket.call_count == 1
    assert svc._streaming_service.subscribe_program_trading.call_count == 2
    svc._streaming_service.subscribe_unified_price.assert_not_awaited()
    svc._streaming_logger.log_force_reconnect_done.assert_called_once_with("manual")


@pytest.mark.asyncio
async def test_force_reconnect_calls_connect_without_callback(watchdog_task, mock_deps):
    """force_reconnect: connect_websocket()을 콜백 인자 없이 호출하는지 검증."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):
        await svc.force_reconnect_program_trading()

    svc._streaming_service.connect_websocket.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_force_reconnect_skips_concurrent_request(watchdog_task):
    """이미 재연결 중이면 중복 disconnect/restore를 실행하지 않는다."""
    svc = watchdog_task
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}

    release = asyncio.Event()

    async def slow_restore(**kwargs):
        await release.wait()

    svc._restore_all_subscriptions = AsyncMock(side_effect=slow_restore)

    first = asyncio.create_task(svc.force_reconnect(trigger="receive_task_dead"))
    await asyncio.sleep(0)
    second = asyncio.create_task(svc.force_reconnect(trigger="price_data_gap_181s"))
    await asyncio.sleep(0)
    release.set()
    await asyncio.gather(first, second)

    svc._streaming_service.disconnect_websocket.assert_awaited_once()
    svc._restore_all_subscriptions.assert_awaited_once()


@pytest.mark.asyncio
async def test_force_reconnect_cooldown_skips_immediate_repeat(watchdog_task):
    """재연결 직후 cooldown 안의 반복 요청은 중복 실행하지 않는다."""
    svc = watchdog_task
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._restore_all_subscriptions = AsyncMock()

    await svc.force_reconnect(trigger="receive_task_dead")
    await svc.force_reconnect(trigger="receive_task_dead")

    svc._streaming_service.disconnect_websocket.assert_awaited_once()
    svc._restore_all_subscriptions.assert_awaited_once()


@pytest.mark.asyncio
async def test_force_reconnect_resolves_operator_alert_only_when_all_subs_restored(watchdog_task):
    """재연결 알림은 desired 구독이 모두 active로 복원된 경우에만 해제한다."""
    svc = watchdog_task
    svc._oas = MagicMock()
    svc._oas.resolve = AsyncMock()
    svc._oas.report = AsyncMock()
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._streaming_stock_repo.get_active.return_value = {"005930"}
    svc._restore_all_subscriptions = AsyncMock()

    await svc.force_reconnect(trigger="receive_task_dead")

    svc._oas.resolve.assert_awaited_once()
    svc._oas.report.assert_not_awaited()


@pytest.mark.asyncio
async def test_force_reconnect_keeps_operator_alert_open_when_restore_incomplete(watchdog_task):
    """복원이 미완료이면 완료 알림을 보내지 않고 장애 알림을 유지한다."""
    svc = watchdog_task
    svc._oas = MagicMock()
    svc._oas.resolve = AsyncMock()
    svc._oas.report = AsyncMock()
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    )
    svc._streaming_stock_repo.get_active.return_value = set()
    svc._restore_all_subscriptions = AsyncMock()

    await svc.force_reconnect(trigger="receive_task_dead")

    svc._oas.resolve.assert_not_awaited()
    svc._oas.report.assert_awaited_once()


@pytest.mark.asyncio
async def test_stop_cancels_all_tasks(watchdog_task):
    """stop이 모든 추적 중인 태스크를 취소하는지 검증."""
    svc = watchdog_task
    mock_task1 = MagicMock()
    mock_task1.done.return_value = False
    mock_task1.cancel = MagicMock()
    mock_task2 = MagicMock()
    mock_task2.done.return_value = True  # 이미 완료된 태스크
    mock_task2.cancel = MagicMock()

    svc._tasks = [mock_task1, mock_task2]

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.gather", new_callable=AsyncMock):
        await svc.stop()

    mock_task1.cancel.assert_called_once()
    mock_task2.cancel.assert_not_called()
    assert len(svc._tasks) == 0
    svc._program_trading_stream_service.shutdown.assert_awaited_once()

def test_state_property(watchdog_task):
    """state 프로퍼티 검증."""
    assert watchdog_task.state == TaskState.IDLE


def test_task_name_and_priority_properties(watchdog_task):
    """기본 프로퍼티(task_name, priority) 검증."""
    assert watchdog_task.task_name == "websocket_watchdog"
    assert watchdog_task.priority.name == "NORMAL"

@pytest.mark.asyncio
async def test_start_and_already_running(watchdog_task):
    """start 메서드 호출 및 이미 실행 중일 때 조기 리턴 검증."""
    svc = watchdog_task

    # 실제 워치독 루프가 이벤트 루프를 점유하여 Hang(무한 대기)이
    # 발생하는 것을 방지하기 위해, 백그라운드로 도는 코어 메서드 자체를 무력화(Mocking)합니다.
    svc._streaming_watchdog = AsyncMock()
    svc._restore_all_subscriptions = AsyncMock()

    await svc.start()

    # 👇 수정 1: start() 직후에는 대기(IDLE) 상태인 것이 정상 구현입니다.
    assert svc.state == TaskState.IDLE 
    svc._program_trading_stream_service.start_background_tasks.assert_called_once()
    assert len(svc._tasks) == 2  # _restore_all_subscriptions, _streaming_watchdog

    # 👇 수정 2: 이미 RUNNING 상태일 때 start() 재호출 시 아무 작업도 하지 않음을 테스트하기 위해 강제로 상태 변경
    svc._state = TaskState.RUNNING
    
    await svc.start()
    
    # 태스크가 중복으로 생성되지 않았는지 검증 (여전히 2개)
    assert len(svc._tasks) == 2

    # 무한 루프 태스크 취소를 위해 반드시 stop() 호출
    await svc.stop()


@pytest.mark.asyncio
async def test_suspend_and_resume(watchdog_task):
    """suspend와 resume 메서드의 상태 전환 검증."""
    svc = watchdog_task

    # RUNNING 상태가 아닐 때 suspend 무시
    await svc.suspend()
    assert svc.state == TaskState.IDLE

    # RUNNING 상태에서 suspend -> SUSPENDED
    svc._state = TaskState.RUNNING
    await svc.suspend()
    assert svc.state == TaskState.SUSPENDED

    # SUSPENDED 상태에서 resume -> RUNNING
    await svc.resume()
    assert svc.state == TaskState.RUNNING

    # SUSPENDED 상태가 아닐 때 resume 무시
    svc._state = TaskState.IDLE
    await svc.resume()
    assert svc.state == TaskState.IDLE


@pytest.mark.asyncio
async def test_stop_without_tasks_or_services():
    """추적 태스크/실시간 서비스가 없어도 stop이 안전하게 종료된다."""
    svc = WebSocketWatchdogTask(
        program_trading_stream_service=None,
        streaming_logger=None,
    )

    await svc.stop()

    assert svc.state == TaskState.STOPPED


@pytest.mark.asyncio
async def test_force_reconnect_program_trading_early_returns(watchdog_task):
    """streaming_stock_repo가 없거나 구독 종목이 없을 때 조기 리턴 검증."""
    svc = watchdog_task

    # streaming_stock_repo가 없을 때
    svc._streaming_stock_repo = None
    await svc.force_reconnect_program_trading()
    svc._streaming_service.disconnect_websocket.assert_not_called()

    # streaming_stock_repo가 있지만 desired가 없을 때
    svc._streaming_stock_repo = _make_streaming_stock_repo(pt_desired=[])
    await svc.force_reconnect_program_trading()
    svc._streaming_service.disconnect_websocket.assert_not_called()


@pytest.mark.asyncio
async def test_force_reconnect_program_trading_errors(watchdog_task, mock_deps):
    """연결 종료 오류 및 구독 실패 시나리오 검증."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}

    # disconnect_websocket에서 오류 발생 (무시하고 계속 진행되어야 함)
    svc._streaming_service.disconnect_websocket = AsyncMock(side_effect=Exception("Disconnect Error"))
    # connect 실패 → 005930이 unmark_desired 처리
    svc._streaming_service.connect_websocket = AsyncMock(return_value=False)

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):
        await svc.force_reconnect_program_trading()

    svc._streaming_logger.log_force_reconnect_disconnect_error.assert_called_once_with("Disconnect Error")
    svc._streaming_logger.log_pt_restore_connect_failed.assert_called_once_with("all(1)")
    # 실패 종목도 desired 유지 — unmark_desired 호출 없음
    svc._streaming_stock_repo.unmark_desired.assert_not_called()


# ── get_progress() 테스트 ────────────────────────────────────────────────────


def test_get_progress_initial_state(watchdog_task):
    """초기 상태: market_open=None, subscribed_codes=0, data_gap_sec=None."""
    p = watchdog_task.get_progress()

    assert p["running"] is False
    assert p["subscribed_codes"] == 0
    assert p["subscribed_pt_codes"] == 0
    assert p["subscribed_price_codes"] == 0
    assert p["data_gap_sec"] is None
    assert p["price_data_gap_sec"] is None
    assert p["market_open"] is None


def test_get_progress_with_subscriptions(watchdog_task):
    """구독 종목이 있으면 각 타입별로 개수가 반영된다."""
    def mock_get_desired(stream_type):
        if stream_type == StreamingType.PROGRAM_TRADING:
            return {"005930", "000660"}
        if stream_type == StreamingType.UNIFIED_PRICE:
            return {"035720"}
        return set()
        
    watchdog_task._streaming_stock_repo.get_desired.side_effect = mock_get_desired
    watchdog_task._streaming_stock_repo.get_active.side_effect = (
        lambda stream_type: {"005930"}
        if stream_type == StreamingType.PROGRAM_TRADING
        else {"005930", "035720"}
    )
    watchdog_task._streaming_stock_repo.get_pending.side_effect = (
        lambda stream_type: {"000660"}
        if stream_type == StreamingType.PROGRAM_TRADING
        else set()
    )
    watchdog_task._streaming_stock_repo.get_pt_capacity_pending.return_value = {"000660"}

    p = watchdog_task.get_progress()

    assert p["subscribed_codes"] == 3
    assert p["subscribed_pt_codes"] == 2
    assert p["subscribed_price_codes"] == 1
    assert p["desired_pt_codes"] == 2
    assert p["desired_price_codes"] == 1
    assert p["active_pt_codes"] == 1
    assert p["active_price_codes"] == 2
    assert p["pending_pt_codes"] == 1
    assert p["pending_price_codes"] == 0
    assert p["capacity_pending_pt_codes"] == 1


def test_get_progress_distinguishes_ack_from_recent_price_ticks(watchdog_task):
    """ACK 미확정이어도 도착한 틱은 별도 수치로 보여준다."""
    watchdog_task._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930", "000660"}
        if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    watchdog_task._streaming_stock_repo.get_active.return_value = set()
    watchdog_task._price_stream_service.get_last_tick_ts.side_effect = (
        lambda code: time.time() - 1 if code == "005930" else time.time() - 30
    )

    p = watchdog_task.get_progress()

    assert p["active_price_codes"] == 0
    assert p["recent_price_tick_codes"] == 1
    assert p["recent_unconfirmed_price_codes"] == 1


def test_get_progress_data_gap_calculated(watchdog_task):
    """last_data_ts가 설정되면 data_gap_sec을 계산한다."""
    watchdog_task._program_trading_stream_service.last_data_ts = time.time() - 30.0

    p = watchdog_task.get_progress()

    assert p["data_gap_sec"] is not None
    assert 28.0 <= p["data_gap_sec"] <= 33.0  # 30초 ± 여유


def test_get_progress_price_data_gap_calculated(watchdog_task):
    """price stream last tick이 설정되면 price_data_gap_sec을 계산한다."""
    watchdog_task._price_stream_service.get_last_any_tick_ts.return_value = time.time() - 25.0

    p = watchdog_task.get_progress()

    assert p["price_data_gap_sec"] is not None
    assert 23.0 <= p["price_data_gap_sec"] <= 28.0


def test_get_progress_no_data_ts_returns_none_gap(watchdog_task):
    """last_data_ts=0이면 data_gap_sec은 None."""
    watchdog_task._program_trading_stream_service.last_data_ts = 0.0

    p = watchdog_task.get_progress()

    assert p["data_gap_sec"] is None


def test_get_progress_reflects_market_open_true(watchdog_task):
    """_market_open=True면 get_progress()에 market_open=True 반영."""
    watchdog_task._market_open = True

    assert watchdog_task.get_progress()["market_open"] is True


def test_get_progress_reflects_market_open_false(watchdog_task):
    """_market_open=False면 get_progress()에 market_open=False 반영."""
    watchdog_task._market_open = False

    assert watchdog_task.get_progress()["market_open"] is False


@pytest.mark.asyncio
async def test_streaming_watchdog_sets_market_open_false(watchdog_task):
    """장 마감 감지 후 _market_open이 False로 설정된다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = False
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = False

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    assert svc._market_open is False


@pytest.mark.asyncio
async def test_streaming_watchdog_sets_market_open_true(watchdog_task):
    """장 중 감지 후 _market_open이 True로 설정된다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._program_trading_stream_service.last_data_ts = time.time() - 1.0  # 최근 수신
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    assert svc._market_open is True


@pytest.mark.asyncio
async def test_streaming_watchdog_suspended_skips_all_checks(watchdog_task):
    """SUSPENDED 상태면 시장 조회/재연결 없이 다음 루프로 넘어간다."""
    svc = watchdog_task
    svc._state = TaskState.SUSPENDED
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        await svc._streaming_watchdog()

    svc.mcs.is_market_open_now.assert_not_called()
    svc.force_reconnect.assert_not_called()


@pytest.mark.asyncio
async def test_streaming_watchdog_transitions_running_to_idle_on_market_close_without_disconnect(watchdog_task):
    """장 마감 + 수신 태스크 비활성 상태면 RUNNING에서 IDLE로만 전환된다."""
    svc = watchdog_task
    svc._state = TaskState.RUNNING
    svc.mcs.is_market_open_now.return_value = False
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = False

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        await svc._streaming_watchdog()

    assert svc.state == TaskState.IDLE
    svc._streaming_service.disconnect_websocket.assert_not_called()


@pytest.mark.asyncio
async def test_streaming_watchdog_logs_runtime_error(watchdog_task, mock_streaming_logger):
    """워치독 루프 예외는 log_watchdog_error로 기록된다."""
    svc = watchdog_task
    svc._streaming_logger = mock_streaming_logger
    svc._streaming_stock_repo.get_desired.side_effect = [RuntimeError("boom"), RuntimeError("boom"), asyncio.CancelledError()]

    async def sleep_side_effect(*args, **kwargs):
        return

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new=AsyncMock(side_effect=sleep_side_effect)):
        try:
            await asyncio.wait_for(svc._streaming_watchdog(), timeout=0.05)
        except asyncio.TimeoutError:
            pass
        except asyncio.CancelledError:
            pass

    mock_streaming_logger.log_watchdog_error.assert_called()


# ── 추가 Coverage 확보용 테스트 ──────────────────────────────────────────────

def test_init_without_performance_profiler():
    """performance_profiler가 없을 때 기본 활성화 안 된 프로파일러 생성"""
    task = WebSocketWatchdogTask()
    assert task.pm is not None
    assert task.pm.enabled is False


@pytest.mark.asyncio
async def test_restore_all_subscriptions_with_price_service(watchdog_task, mock_price_subscription_service, mock_streaming_logger):
    """H0UNCNT0(PriceSubscriptionService) 복원 로직이 정상 동작하는지 검증."""
    watchdog_task._price_subscription_service = mock_price_subscription_service
    watchdog_task._streaming_logger = mock_streaming_logger
    watchdog_task._streaming_stock_repo.get_desired.return_value = set()  # PT 구독 없음
    watchdog_task.mcs.is_market_open_now = AsyncMock(return_value=True)

    await watchdog_task._restore_all_subscriptions()

    mock_price_subscription_service.clear_active_state.assert_called_once()
    watchdog_task._streaming_stock_repo.clear_active.assert_awaited_with(StreamingType.UNIFIED_PRICE)
    mock_price_subscription_service._rebalance.assert_awaited_once()
    
    # PT가 없으므로 PT 관련 로그는 안 찍힘
    mock_streaming_logger.log_restore.assert_called_once()


@pytest.mark.asyncio
async def test_restore_all_subscriptions_without_logger_or_repo():
    """logger/repo 없이도 price subscription 복원이 안전하게 동작한다."""
    streaming_service = MagicMock()
    streaming_service.connect_websocket = AsyncMock(return_value=True)
    mcs = AsyncMock()
    mcs.is_market_open_now = AsyncMock(return_value=True)
    price_svc = MagicMock()
    price_svc.clear_active_state = MagicMock()
    price_svc._rebalance = AsyncMock()
    price_svc._refs = {"005930": 1}
    price_svc._active_codes_price = {"005930"}

    svc = WebSocketWatchdogTask(
        streaming_service=streaming_service,
        market_calendar_service=mcs,
        streaming_stock_repo=None,
        price_subscription_service=price_svc,
        streaming_logger=None,
    )

    await svc._restore_all_subscriptions()

    price_svc.clear_active_state.assert_called_once()
    price_svc._rebalance.assert_awaited_once()


@pytest.mark.asyncio
async def test_streaming_watchdog_receive_task_dead(watchdog_task):
    """수신 태스크가 죽었을 때(receive_alive=False) 재연결을 시도하는지 검증."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = False
    svc._intentionally_disconnected = False

    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_called_once_with(trigger="receive_task_dead")


@pytest.mark.asyncio
async def test_streaming_watchdog_does_not_alert_on_first_reconnect_trigger(watchdog_task):
    """일시적인 첫 재연결 트리거는 operator alert를 열지 않는다."""
    svc = watchdog_task
    svc._oas = MagicMock()
    svc._oas.report = AsyncMock()
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = False
    svc._intentionally_disconnected = False
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_called_once_with(trigger="receive_task_dead")
    svc._oas.report.assert_not_awaited()


@pytest.mark.asyncio
async def test_streaming_watchdog_alerts_on_repeated_reconnect_trigger(watchdog_task):
    """같은 재연결 트리거가 연속 감지되면 operator alert를 연다."""
    svc = watchdog_task
    svc._oas = MagicMock()
    svc._oas.report = AsyncMock()
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = False
    svc._intentionally_disconnected = False
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(2)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    assert svc.force_reconnect.call_count == 2
    svc._oas.report.assert_awaited_once()


@pytest.mark.asyncio
async def test_streaming_watchdog_market_open_reconnect(watchdog_task):
    """장 시작으로 인해 신규 재연결을 수립하는지 검증."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = False
    svc._intentionally_disconnected = True  # 장 마감으로 끊었던 상태

    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_called_once_with(trigger="market_open")
    assert svc._intentionally_disconnected is False


@pytest.mark.asyncio
async def test_streaming_watchdog_no_realtime_service(watchdog_task):
    """_program_trading_stream_service가 None이어도 구독이 없으면 워치독 루프가 스킵되는지 검증."""
    svc = watchdog_task
    svc._program_trading_stream_service = None
    # get_desired 기본값이 set()이므로 pt_codes=[], has_price_subs=False → 스킵
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_not_called()


@pytest.mark.asyncio
async def test_refresh_subscribed_no_tick_returns_without_streaming_service(watchdog_task):
    watchdog_task._streaming_service = None

    await watchdog_task._refresh_subscribed_no_tick_codes(["005930"])

    assert watchdog_task._last_subscribed_no_tick_refresh_ts == {}


@pytest.mark.asyncio
async def test_no_tick_code_quarantined_after_threshold_refreshes(watchdog_task):
    """무효 refresh가 임계값에 도달하면 종목을 격리하고 quarantined_no_tick으로 기록한다."""
    svc = watchdog_task
    svc._streaming_service.wait_unified_price_ack = AsyncMock(return_value=True)

    for _ in range(svc.QUARANTINE_NO_TICK_REFRESH_THRESHOLD):
        # 쿨다운을 초기화해 매 호출마다 실제 refresh가 수행되도록 한다.
        svc._last_subscribed_no_tick_refresh_ts = {}
        await svc._refresh_subscribed_no_tick_codes(["005930"])

    assert "005930" in svc._quarantined_no_tick_codes
    assert svc._no_tick_refresh_counts["005930"] >= svc.QUARANTINE_NO_TICK_REFRESH_THRESHOLD
    svc._streaming_logger.log_missing_reason.assert_any_call("005930", "quarantined_no_tick")


@pytest.mark.asyncio
async def test_quarantined_code_is_not_refreshed(watchdog_task):
    """격리된 종목은 unsub/resub churn을 발생시키지 않는다."""
    svc = watchdog_task
    svc._quarantined_no_tick_codes.add("005930")

    await svc._refresh_subscribed_no_tick_codes(["005930"])

    svc._streaming_service.unsubscribe_unified_price.assert_not_awaited()
    svc._streaming_service.subscribe_unified_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_quarantined_code_released_on_tick_recovery(watchdog_task):
    """격리 종목이 다시 틱을 받으면 격리를 해제하고 no_tick_recovered로 기록한다."""
    svc = watchdog_task
    svc._quarantined_no_tick_codes.add("005930")
    svc._no_tick_refresh_counts["005930"] = svc.QUARANTINE_NO_TICK_REFRESH_THRESHOLD
    svc._price_stream_service.get_last_tick_ts.return_value = time.time()

    svc._release_recovered_no_tick_codes()

    assert "005930" not in svc._quarantined_no_tick_codes
    assert "005930" not in svc._no_tick_refresh_counts
    svc._streaming_logger.log_missing_reason.assert_any_call("005930", "no_tick_recovered")


@pytest.mark.asyncio
async def test_streaming_watchdog_skips_refresh_for_quarantined_code(watchdog_task):
    """워치독 루프에서 격리 종목은 refresh 대신 quarantined_no_tick으로만 기록한다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    svc._streaming_stock_repo.get_active.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    svc._price_stream_service.get_last_any_tick_ts.return_value = time.time() - 30
    svc._price_stream_service.get_stale_codes.return_value = ["005930"]
    svc._price_stream_service.get_subscription_age.return_value = 190.0
    svc._price_stream_service.get_last_tick_ts.return_value = 0.0
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True
    svc._quarantined_no_tick_codes.add("005930")
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(2)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc._streaming_logger.log_missing_reason.assert_any_call("005930", "quarantined_no_tick")
    svc._streaming_service.unsubscribe_unified_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_streaming_watchdog_no_desired_codes(watchdog_task):
    """PT 구독도 없고 체결가 구독도 없을 때 워치독 루프가 스킵되는지 검증."""
    svc = watchdog_task
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.return_value = set()
    svc._price_subscription_service = None
    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    svc.force_reconnect.assert_not_called()


@pytest.mark.asyncio
async def test_streaming_watchdog_price_only_subscription_proceeds(watchdog_task, mock_price_subscription_service):
    """PT 구독이 없어도 실시간 체결가 구독이 있으면 워치독이 receive_alive를 감시한다."""
    svc = watchdog_task
    svc._streaming_stock_repo.get_desired.side_effect = (
        lambda stream_type: {"005930"} if stream_type == StreamingType.UNIFIED_PRICE else set()
    )
    svc._price_subscription_service = mock_price_subscription_service  # 체결가 구독 있음
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = False
    svc._intentionally_disconnected = False

    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    # PT 없이 체결가만 있어도 receive_task_dead로 재연결해야 함
    svc.force_reconnect.assert_called_once_with(trigger="receive_task_dead")


@pytest.mark.asyncio
async def test_streaming_watchdog_price_only_no_data_gap_check(watchdog_task, mock_price_subscription_service):
    """PT 구독 없이 체결가만 구독 중일 때 data_gap 기반 재연결은 하지 않는다."""
    svc = watchdog_task
    svc._streaming_stock_repo.get_desired.return_value = set()  # PT 없음
    svc._price_subscription_service = mock_price_subscription_service  # 체결가 구독 있음
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True  # 연결 살아있음
    svc._program_trading_stream_service.last_data_ts = time.time() - 310  # PT 타임스탬프가 오래됐어도

    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    # PT 종목이 없으므로 data_gap 체크 안 함 → 재연결 없음
    svc.force_reconnect.assert_not_called()


@pytest.mark.asyncio
async def test_force_reconnect_with_price_subs(watchdog_task, mock_price_subscription_service):
    """강제 재연결은 가격 활성 장부를 비워 실제 재구독을 보장한다."""
    svc = watchdog_task
    svc._streaming_stock_repo.get_desired.return_value = set()
    svc._price_subscription_service = mock_price_subscription_service
    
    svc._restore_all_subscriptions = AsyncMock()

    await svc.force_reconnect(trigger="manual")

    svc._streaming_service.disconnect_websocket.assert_awaited_once()
    mock_price_subscription_service.clear_active_state.assert_called_once()
    svc._restore_all_subscriptions.assert_awaited_once()


@pytest.mark.asyncio
async def test_force_reconnect_returns_when_no_subs(watchdog_task):
    """구독 종목이 아예 없을 때 강제 재연결이 조기 리턴되는지 검증."""
    svc = watchdog_task
    svc._streaming_stock_repo.get_desired.return_value = set()
    svc._price_subscription_service = None
    
    svc._restore_all_subscriptions = AsyncMock()

    await svc.force_reconnect(trigger="manual")

    svc._streaming_service.disconnect_websocket.assert_not_called()
    svc._restore_all_subscriptions.assert_not_called()


@pytest.mark.asyncio
async def test_streaming_logger_calls_on_restore_and_reconnect(watchdog_task, mock_streaming_logger):
    """복원 및 재연결 과정에서 streaming_logger 메서드들이 제대로 호출되는지 검증."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._streaming_logger = mock_streaming_logger
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):
        await svc.force_reconnect(trigger="test_trigger")

    mock_streaming_logger.log_reconnect.assert_called_once()
    mock_streaming_logger.log_subscription_recovery_start.assert_called_once()
    mock_streaming_logger.log_pt_subscribe.assert_called_once()
    mock_streaming_logger.log_price_subscribe.assert_not_called()
    mock_streaming_logger.log_subscription_recovery_done.assert_called_once()
    mock_streaming_logger.log_restore.assert_called_once()


@pytest.mark.asyncio
async def test_streaming_watchdog_watchdog_log(watchdog_task, mock_streaming_logger):
    """워치독 주기적 실행 시 log_watchdog_check가 호출되는지 확인."""
    svc = watchdog_task
    svc._streaming_logger = mock_streaming_logger
    svc.mcs.is_market_open_now.return_value = True
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._program_trading_stream_service.last_data_ts = time.time() - 100
    svc._streaming_service.broker.is_websocket_receive_alive.return_value = True

    svc.force_reconnect = AsyncMock()

    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", side_effect=make_sleep_side_effect(1)):
        try:
            await svc._streaming_watchdog()
        except asyncio.CancelledError:
            pass

    mock_streaming_logger.log_watchdog_check.assert_called_once()

@pytest.mark.asyncio
async def test_restore_accounts_for_pt_slots_before_rebalance(watchdog_task, mock_price_subscription_service):
    """
    PT 복원이 완료되어 Repo에 active로 기록된 후,
    최종적으로 PriceService의 _rebalance가 호출되는지 순서와 상태를 검증.
    """
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service
    pt_codes = ["005930"]
    svc._streaming_stock_repo.get_desired.return_value = set(pt_codes)
    
    # mark_active가 호출될 때 repo의 상태가 변하는지 추적하기 위한 setup
    # (실제 로직 순서: PT subscribe -> mark_active -> ... -> Price _rebalance)
    
    with patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):
        await svc._restore_all_subscriptions()

    # 1. PT 종목이 성공적으로 Repo에 Active로 등록되었는가?
    svc._streaming_stock_repo.mark_active.assert_any_call("005930", StreamingType.PROGRAM_TRADING)
    
    # 2. Price Service의 rebalance가 호출되었는가?
    mock_price_subscription_service._rebalance.assert_awaited_once()
    
    # 3. [핵심] rebalance 호출 시점에 이미 PT 슬롯이 점유되어 있어야 함
    # (PriceSubscriptionService 내부에서 _calculate_used_slots 호출 시 StreamingStockRepo를 참조하므로)
    assert svc._streaming_stock_repo.clear_active.call_count >= 2 # PT 초기화 + Price 초기화

@pytest.mark.asyncio
async def test_restore_sequence_accounts_for_pt_slots(watchdog_task, mock_price_subscription_service):
    """
    PT 복원(mark_active)이 완료된 후 Price 서비스의 _rebalance가 호출되는지 순서 검증.
    이 순서가 보장되어야 _rebalance 내에서 PT가 점유한 슬롯을 제외하고 계산할 수 있음.
    """
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service

    # 1. PT 종목 1개 설정
    pt_codes = ["005930"]
    svc._streaming_stock_repo.get_desired.return_value = set(pt_codes)

    # 2. 호출 순서 추적을 위해 상위 Mock 생성
    # (주의: 실제 객체의 메서드를 Mock으로 교체하여 추적)
    with patch.object(svc._streaming_stock_repo, 'mark_active', new_callable=AsyncMock) as mock_mark, \
         patch.object(mock_price_subscription_service, '_rebalance', new_callable=AsyncMock) as mock_rebal, \
         patch("task.background.intraday.websocket_watchdog_task.asyncio.sleep", new_callable=AsyncMock):

        # 순서 기록용 매니저
        manager = MagicMock()
        manager.attach_mock(mock_mark, 'mark_active')
        manager.attach_mock(mock_rebal, 'rebalance')

        await svc._restore_all_subscriptions()

        # 3. 검증: PT 마킹이 먼저 발생하고, 그 다음 rebalance가 호출되어야 함
        expected_calls = [
            call.mark_active("005930", StreamingType.PROGRAM_TRADING),
            call.rebalance()
        ]
        manager.assert_has_calls(expected_calls, any_order=False)


# ── Bug Fix: Price-only 구독 시 connect_websocket 누락 버그 수정 검증 ──────────

@pytest.mark.asyncio
async def test_restore_price_only_calls_connect_websocket(watchdog_task, mock_price_subscription_service, mock_streaming_logger):
    """[Bug Fix] PT 구독 없이 H0UNCNT0만 있을 때 _rebalance() 전에 connect_websocket()이 호출된다.

    이전에는 PT 루프에서만 connect_websocket()을 호출했기 때문에
    PT 종목이 없을 경우 WebSocket 미연결 상태로 _rebalance()가 실행되어 구독 실패했음.
    """
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service
    svc._streaming_logger = mock_streaming_logger
    svc._streaming_stock_repo.get_desired.return_value = set()  # PT 없음

    call_order = []
    svc._streaming_service.connect_websocket = AsyncMock(
        side_effect=lambda **_: call_order.append("connect") or True
    )
    mock_price_subscription_service._rebalance = AsyncMock(
        side_effect=lambda: call_order.append("rebalance")
    )

    await svc._restore_all_subscriptions()

    assert "connect" in call_order
    assert "rebalance" in call_order
    assert call_order.index("connect") < call_order.index("rebalance")


@pytest.mark.asyncio
async def test_restore_price_only_connect_failed_logs_failure(watchdog_task, mock_price_subscription_service, mock_streaming_logger):
    """[Bug Fix] H0UNCNT0 복원 시 connect_websocket()이 False를 반환하면 실패 로그를 남긴다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service
    svc._streaming_logger = mock_streaming_logger
    svc._streaming_stock_repo.get_desired.return_value = set()  # PT 없음
    svc._streaming_service.connect_websocket = AsyncMock(return_value=False)

    await svc._restore_all_subscriptions()

    mock_streaming_logger.log_pt_restore_connect_failed.assert_called_once_with("H0UNCNT0")


@pytest.mark.asyncio
async def test_restore_price_done_log_called_with_single_arg(watchdog_task, mock_price_subscription_service, mock_streaming_logger):
    """[Bug Fix] log_price_restore_done()이 인자 1개(active_count)만 받아야 한다.

    이전에는 log_price_restore_done(active_count, desired_count)로 인자 2개를 전달해
    'takes 2 positional arguments but 3 were given' 오류가 발생했음.
    """
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service
    svc._streaming_logger = mock_streaming_logger
    svc._streaming_stock_repo.get_desired.return_value = set()  # PT 없음

    await svc._restore_all_subscriptions()

    mock_streaming_logger.log_price_restore_done.assert_called_once()
    args, kwargs = mock_streaming_logger.log_price_restore_done.call_args
    # 인자가 정확히 1개여야 함 (active_count만)
    assert len(args) == 1
    assert len(kwargs) == 0


@pytest.mark.asyncio
async def test_restore_price_done_log_reflects_active_count(watchdog_task, mock_price_subscription_service, mock_streaming_logger):
    """log_price_restore_done()에 전달되는 값이 _active_codes_price의 실제 크기와 일치한다."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._price_subscription_service = mock_price_subscription_service
    svc._streaming_logger = mock_streaming_logger
    svc._streaming_stock_repo.get_desired.return_value = set()  # PT 없음
    mock_price_subscription_service._active_codes_price = {"005930", "000660"}

    await svc._restore_all_subscriptions()

    args, _ = mock_streaming_logger.log_price_restore_done.call_args
    assert args[0] == 2  # _active_codes_price 크기와 동일


@pytest.mark.asyncio
async def test_restore_program_trading_subscribe_exception_marks_failed(watchdog_task):
    """PT 구독 중 예외가 나면 실패 로그를 남기고 desired는 유지된다 (다음 watchdog tick 재시도)."""
    svc = watchdog_task
    svc.mcs.is_market_open_now = AsyncMock(return_value=True)
    svc._streaming_stock_repo.get_desired.return_value = {"005930"}
    svc._streaming_service.connect_websocket = AsyncMock(return_value=True)
    svc._streaming_service.subscribe_program_trading = AsyncMock(side_effect=RuntimeError("sub fail"))

    await svc._restore_all_subscriptions()

    svc._streaming_logger.log_pt_restore_error.assert_called_once()
    svc._streaming_stock_repo.unmark_desired.assert_not_called()


@pytest.mark.asyncio
async def test_force_reconnect_logs_active_pt_count(watchdog_task, mock_price_subscription_service):
    """force_reconnect는 active PT 개수 기준으로 reconnect 로그를 남긴다."""
    svc = watchdog_task
    svc._streaming_stock_repo.get_desired.side_effect = lambda stream_type: {"005930"} if stream_type == StreamingType.PROGRAM_TRADING else set()
    svc._streaming_stock_repo.get_active.return_value = {"005930"}
    svc._price_subscription_service = mock_price_subscription_service
    svc._restore_all_subscriptions = AsyncMock()

    await svc.force_reconnect(trigger="manual")

    svc._streaming_logger.log_reconnect.assert_called_once_with(
        trigger="manual",
        codes=["005930"],
        success=1,
        total=1,
    )
    


@pytest.mark.asyncio
async def test_restore_without_connection_reset_keeps_policy_active_state():
    """연결을 리셋하지 않는 복원은 정책 장부를 비우지 않는다.

    2026-08-19 장애: 살아있는 소켓에서 clear_active_state() 를 호출해
    KIS 등록 6건이 정책이 추적하지 못하는 고아 슬롯으로 남았다.
    """
    streaming_service = MagicMock()
    streaming_service.connect_websocket = AsyncMock(return_value=True)
    mcs = AsyncMock()
    mcs.is_market_open_now = AsyncMock(return_value=True)
    price_svc = MagicMock()
    price_svc.clear_active_state = MagicMock()
    price_svc._rebalance = AsyncMock()
    price_svc._refs = {"005930": 1}
    price_svc._active_codes_price = {"005930"}

    svc = WebSocketWatchdogTask(
        streaming_service=streaming_service,
        market_calendar_service=mcs,
        streaming_stock_repo=None,
        price_subscription_service=price_svc,
        streaming_logger=None,
    )

    await svc._restore_all_subscriptions(reset_connection=False)

    price_svc.clear_active_state.assert_not_called()
    price_svc._rebalance.assert_awaited_once()
