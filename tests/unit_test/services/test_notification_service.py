# tests/unit_test/test_notification_service.py

import pytest
import json
import asyncio
from unittest.mock import MagicMock, AsyncMock
from datetime import datetime

from services.notification_service import NotificationService, NotificationEvent, NotificationCategory, NotificationLevel

@pytest.fixture
def mock_market_clock():
    """MarketClock의 Mock 객체를 생성합니다."""
    tm = MagicMock()
    tm.get_current_kst_time.return_value = datetime(2025, 1, 1, 10, 0, 0)
    return tm

@pytest.fixture
def manager(mock_market_clock):
    """테스트용 NotificationService 인스턴스를 생성합니다."""
    return NotificationService(market_clock=mock_market_clock)

# --- NotificationEvent Tests ---

def test_notification_event_to_dict():
    """NotificationEvent.to_dict가 정상적으로 dict를 반환하는지 테스트합니다."""
    event = NotificationEvent(
        id="123",
        timestamp="2025-01-01T10:00:00",
        category=NotificationCategory.SYSTEM,
        level=NotificationLevel.INFO,
        title="Test Event",
        message="This is a test.",
        metadata={"extra": "data"}
    )
    event_dict = event.to_dict()
    assert event_dict["id"] == "123"
    assert event_dict["category"] == NotificationCategory.SYSTEM.value
    assert event_dict["level"] == NotificationLevel.INFO.value
    assert event_dict["metadata"] == {"extra": "data"}

# --- NotificationService Tests ---

def test_init(manager):
    """NotificationService 초기화 테스트"""
    assert manager._history == []
    assert manager._subscriber_queues == []
    assert manager._external_handlers == []
    assert manager.external_handler_queue is not None
    assert manager.external_handler_queue.maxsize == NotificationService.MAX_EXTERNAL_QUEUE_SIZE

@pytest.mark.asyncio
async def test_emit_basic(manager):
    """emit 메서드의 기본 동작(이벤트 생성, 히스토리 저장, 반환)을 테스트합니다."""
    event = await manager.emit(NotificationCategory.TRADE, NotificationLevel.INFO, "매수", "삼성전자 1주 매수")
    
    assert isinstance(event, NotificationEvent)
    assert event.category == NotificationCategory.TRADE
    assert event.message == "삼성전자 1주 매수"
    assert len(manager._history) == 1
    assert manager._history[0] == event


@pytest.mark.asyncio
async def test_emit_persists_internal_backlog_without_telegram_handler(mock_market_clock):
    repository = MagicMock()
    manager = NotificationService(mock_market_clock, internal_backlog_repository=repository)

    event = await manager.emit(NotificationCategory.BACKGROUND, NotificationLevel.WARNING, "지연", "수집 지연")
    await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.ERROR, "장애", "DB 연결 실패")
    await manager.emit(NotificationCategory.STRATEGY, NotificationLevel.INFO, "전략", "신호")
    await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.WARNING, "리포트", "완료", metadata={"telegram_channel": "report"})

    repository.record_internal_backlog.assert_called_once_with(event)

@pytest.mark.asyncio
async def test_emit_sends_to_subscribers(manager):
    """emit 시 구독자 큐에 데이터가 전송되는지 테스트합니다."""
    queue1 = manager.create_subscriber_queue()
    queue2 = manager.create_subscriber_queue()
    
    event = await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.WARNING, "API 지연", "응답 시간 5초 초과")
    
    # 큐에서 데이터 확인
    data1 = await queue1.get()
    data2 = await queue2.get()
    
    data1 = json.loads(data1)
    data2 = json.loads(data2)

    assert data1["id"] == event.id
    assert data1["message"] == "응답 시간 5초 초과"
    assert data2["id"] == event.id

@pytest.mark.asyncio
async def test_emit_handles_full_queue(manager):
    """emit 시 큐가 가득 찼을 때 오래된 데이터를 버리고 새 데이터를 넣는지 테스트합니다."""
    # maxsize=1인 큐 생성 후 데이터 채우기
    queue = asyncio.Queue(maxsize=1)
    await queue.put("dummy")
    
    manager._subscriber_queues.append(queue)
    
    # 큐가 가득 찬 상태에서 emit 호출. asyncio.QueueFull 예외가 발생하지 않아야 함.
    event = await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.ERROR, "에러", "큐 Full 테스트")
        
    # 큐에 새 데이터가 들어갔는지 확인 (오래된 데이터는 버려짐)
    assert queue.full()
    data = json.loads(await queue.get())
    assert data["id"] == event.id
    assert data["message"] == "큐 Full 테스트"

@pytest.mark.asyncio
async def test_emit_enqueues_to_external_handler_queue(manager):
    """emit 시 외부 핸들러가 등록되어 있으면 external_handler_queue에 이벤트가 적재된다.
    핸들러는 즉시 호출되지 않고 NotificationQueueTask가 큐를 소비할 때 호출된다."""
    handler = AsyncMock()
    manager.register_external_handler(handler)

    event = await manager.emit(NotificationCategory.API, NotificationLevel.INFO, "응답", "정상")

    # 핸들러는 즉시 호출되지 않아야 함
    handler.assert_not_awaited()
    # 큐에 이벤트 1개가 적재되어야 함
    assert manager.external_handler_queue.qsize() == 1
    queued_event = manager.external_handler_queue.get_nowait()
    assert queued_event.id == event.id


@pytest.mark.asyncio
async def test_emit_does_not_enqueue_when_no_external_handlers(manager):
    """외부 핸들러가 없을 때 emit() 시 external_handler_queue에 아무것도 적재되지 않는다."""
    await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.CRITICAL, "장애", "DB 연결 실패")

    assert manager.external_handler_queue.qsize() == 0


@pytest.mark.asyncio
async def test_emit_handles_full_external_handler_queue(manager):
    """external_handler_queue가 가득 찼을 때 가장 오래된 이벤트를 drop하고 새 이벤트를 적재한다."""
    handler = AsyncMock()
    manager.register_external_handler(handler)

    # maxsize=1 큐로 교체하여 오버플로우 유발
    manager._external_handler_queue = asyncio.Queue(maxsize=1)

    event1 = await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.INFO, "first", "m")
    assert manager.external_handler_queue.qsize() == 1

    # 두 번째 emit → 첫 번째 이벤트 drop, 두 번째 이벤트 적재
    event2 = await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.INFO, "second", "m")

    assert manager.external_handler_queue.qsize() == 1
    queued = manager.external_handler_queue.get_nowait()
    assert queued.id == event2.id  # 오래된 event1은 drop됨
    assert queued.id != event1.id

@pytest.mark.asyncio
async def test_emit_history_trimming(manager):
    """MAX_HISTORY 초과 시 가장 오래된 알림이 제거되는지 테스트합니다."""
    manager.MAX_HISTORY = 3
    
    event1 = await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.INFO, "1", "1")
    await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.INFO, "2", "2")
    await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.INFO, "3", "3")
    event4 = await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.INFO, "4", "4")
    
    assert len(manager._history) == 3
    assert manager._history[0] != event1 # 첫 번째 이벤트는 제거됨
    assert manager._history[0].title == "2"
    assert manager._history[2] == event4 # 마지막 이벤트는 존재함

def test_subscriber_queue_management(manager):
    """구독자 큐 생성 및 제거 테스트"""
    assert len(manager._subscriber_queues) == 0
    
    queue1 = manager.create_subscriber_queue()
    assert len(manager._subscriber_queues) == 1
    assert queue1 in manager._subscriber_queues
    
    queue2 = manager.create_subscriber_queue()
    assert len(manager._subscriber_queues) == 2
    
    manager.remove_subscriber_queue(queue1)
    assert len(manager._subscriber_queues) == 1
    assert queue1 not in manager._subscriber_queues
    
    # 존재하지 않는 큐 제거 시도 (에러 없어야 함)
    manager.remove_subscriber_queue(queue1)
    assert len(manager._subscriber_queues) == 1

@pytest.mark.asyncio
async def test_get_recent(manager):
    """get_recent 메서드 기능 테스트 (count, category, 정렬)"""
    # 5개의 이벤트 생성
    event1 = await manager.emit(NotificationCategory.TRADE, NotificationLevel.INFO, "T1", "msg")
    await manager.emit(NotificationCategory.SYSTEM, NotificationLevel.INFO, "S1", "msg")
    await manager.emit(NotificationCategory.TRADE, NotificationLevel.INFO, "T2", "msg")
    await manager.emit(NotificationCategory.API, NotificationLevel.INFO, "A1", "msg")
    event5 = await manager.emit(NotificationCategory.TRADE, NotificationLevel.INFO, "T3", "msg") # 가장 최신
    
    # 1. 기본 호출 (count=50, category=None) -> 5개 모두, 최신순
    recent = manager.get_recent()
    assert len(recent) == 5
    assert recent[0]["id"] == event5.id
    assert recent[4]["id"] == event1.id
    
    # 2. count 제한
    recent_2 = manager.get_recent(count=2)
    assert len(recent_2) == 2
    assert recent_2[0]["id"] == event5.id
    assert recent_2[1]["title"] == "A1"
    
    # 3. category 필터링
    recent_trade = manager.get_recent(category=NotificationCategory.TRADE)
    assert len(recent_trade) == 3
    assert recent_trade[0]["title"] == "T3"
    assert recent_trade[1]["title"] == "T2"
    assert recent_trade[2]["title"] == "T1"
    
    # 4. category + count
    recent_trade_1 = manager.get_recent(count=1, category=NotificationCategory.TRADE)
    assert len(recent_trade_1) == 1
    assert recent_trade_1[0]["title"] == "T3"

def test_register_external_handler(manager):
    """외부 핸들러 등록 테스트"""
    handler = AsyncMock()
    assert len(manager._external_handlers) == 0
    
    manager.register_external_handler(handler)
    assert len(manager._external_handlers) == 1
    assert manager._external_handlers[0] == handler

@pytest.mark.asyncio
async def test_emit_survives_a_subscriber_queue_that_cannot_be_drained(manager):
    """가득 찬 구독자 큐에서 drop 마저 실패해도 emit 은 다른 구독자로 계속 진행한다."""
    broken = MagicMock()
    broken.put_nowait = MagicMock(side_effect=asyncio.QueueFull())
    broken.get_nowait = MagicMock(side_effect=RuntimeError("drain 실패"))
    healthy = asyncio.Queue(maxsize=5)
    manager._subscriber_queues.extend([broken, healthy])

    event = await manager.emit(
        NotificationCategory.SYSTEM, NotificationLevel.ERROR, "에러", "메시지"
    )

    assert json.loads(healthy.get_nowait())["id"] == event.id


@pytest.mark.asyncio
async def test_emit_survives_an_external_queue_that_cannot_be_drained(manager):
    manager.register_external_handler(AsyncMock())
    broken = MagicMock()
    broken.put_nowait = MagicMock(side_effect=asyncio.QueueFull())
    broken.get_nowait = MagicMock(side_effect=RuntimeError("drain 실패"))
    manager._external_handler_queue = broken

    event = await manager.emit(
        NotificationCategory.SYSTEM, NotificationLevel.ERROR, "에러", "메시지"
    )

    assert event is not None


@pytest.mark.asyncio
async def test_external_dedup_passes_events_without_a_dedup_key(manager):
    manager.register_external_handler(AsyncMock())

    await manager.emit(
        NotificationCategory.SYSTEM, NotificationLevel.ERROR, "제목", "본문",
    )

    assert manager.external_handler_queue.qsize() == 1


@pytest.mark.asyncio
async def test_external_dedup_blocks_a_repeat_of_the_same_key_and_severity(manager):
    manager.register_external_handler(AsyncMock())
    metadata = {"dedup_key": "kill_switch:global", "transition": "trip"}

    await manager.emit(
        NotificationCategory.SYSTEM, NotificationLevel.CRITICAL, "제목", "본문",
        metadata=dict(metadata),
    )
    await manager.emit(
        NotificationCategory.SYSTEM, NotificationLevel.CRITICAL, "제목", "본문",
        metadata=dict(metadata),
    )

    assert manager.external_handler_queue.qsize() == 1


@pytest.mark.asyncio
async def test_external_dedup_allows_a_different_severity_for_the_same_key(manager):
    manager.register_external_handler(AsyncMock())

    await manager.emit(
        NotificationCategory.SYSTEM, NotificationLevel.WARNING, "제목", "본문",
        metadata={"dedup_key": "risk_gate:S1"},
    )
    await manager.emit(
        NotificationCategory.SYSTEM, NotificationLevel.CRITICAL, "제목", "본문",
        metadata={"dedup_key": "risk_gate:S1"},
    )

    assert manager.external_handler_queue.qsize() == 2


@pytest.mark.asyncio
async def test_external_dedup_cache_drops_entries_older_than_an_hour(manager):
    manager.register_external_handler(AsyncMock())
    manager._ext_dedup_seen[("오래된키", "CRITICAL")] = -10_000.0

    await manager.emit(
        NotificationCategory.SYSTEM, NotificationLevel.CRITICAL, "제목", "본문",
        metadata={"dedup_key": "새키"},
    )

    assert ("오래된키", "CRITICAL") not in manager._ext_dedup_seen
