import pytest
import time
from unittest.mock import AsyncMock, MagicMock, call, patch
from services.subscription_policy import SubscriptionPolicy, SubscriptionPriority
from repositories.streaming_stock_repo import StreamingType

@pytest.fixture
def mock_streaming():
    svc = MagicMock()
    svc.connect_websocket = AsyncMock(return_value=True)
    svc.subscribe_unified_price = AsyncMock(return_value=True)
    svc.unsubscribe_unified_price = AsyncMock(return_value=True)
    svc.subscribe_program_trading = AsyncMock(return_value=True)
    svc.unsubscribe_program_trading = AsyncMock(return_value=True)
    # 구독 ACK 확정 — 기본은 확정(True). 미확정 경로는 개별 테스트에서 override.
    svc.wait_unified_price_ack = AsyncMock(return_value=True)
    svc.wait_program_trading_ack = AsyncMock(return_value=True)
    return svc

@pytest.fixture
def mock_stock_repo():
    repo = MagicMock()
    repo.mark_streaming = MagicMock()
    repo.unmark_streaming = MagicMock()
    return repo

@pytest.fixture
def mock_streaming_logger():
    logger = MagicMock()
    logger.log_summary = MagicMock()
    logger.log_subscribe = MagicMock()
    logger.log_unsubscribe = MagicMock()
    # 새롭게 추가된 구체화된 로깅 메서드들 Mocking
    logger.log_clear_active_state = MagicMock()
    logger.log_add_subscription_rejection = MagicMock()
    logger.log_subscribe_pending = MagicMock()
    logger.log_subscribe_failure = MagicMock()
    logger.log_unsubscribe_failure = MagicMock()
    logger.debug = MagicMock()
    return logger

@pytest.fixture
def mock_streaming_stock_repo():
    repo = MagicMock()
    repo.mark_desired = AsyncMock()
    repo.unmark_desired = AsyncMock()
    repo.mark_active = AsyncMock()
    repo.mark_inactive = AsyncMock()
    return repo

@pytest.fixture
def mock_market_calendar():
    calendar = MagicMock()
    calendar.is_market_open_now = AsyncMock(return_value=True) # 기본적으로 장중으로 모사
    return calendar

@pytest.fixture
def policy(mock_streaming, mock_stock_repo, mock_streaming_logger, mock_streaming_stock_repo, mock_market_calendar):
    return SubscriptionPolicy(
        streaming_service=mock_streaming,
        stock_repo=mock_stock_repo,
        logger=MagicMock(),
        streaming_logger=mock_streaming_logger,
        streaming_stock_repo=mock_streaming_stock_repo,
        market_calendar=mock_market_calendar
    )

def test_init(mock_streaming, mock_stock_repo, policy):
    """초기화 상태 검증"""
    assert policy._streaming == mock_streaming
    assert policy._stock_repo == mock_stock_repo
    assert policy.MAX_WS_SLOTS == 40
    assert len(policy._active_codes_price) == 0
    assert len(policy._active_codes_pt) == 0
    assert len(policy._refs) == 0

def test_clear_active_state(policy, mock_streaming_logger):
    """내부 활성 구독 집합 클리어 확인"""
    policy._active_codes_price = {"005930"}
    policy._active_codes_pt = {"000660"}
    policy.clear_active_state()
    assert len(policy._active_codes_price) == 0
    assert len(policy._active_codes_pt) == 0
    # 구체화된 로깅 메서드 호출 검증
    assert mock_streaming_logger.log_clear_active_state.call_count == 2


@pytest.mark.asyncio
async def test_external_reserved_slots_reduce_rebalance_capacity(policy, mock_streaming):
    """워치독이 복원한 PT 슬롯을 제외한 범위에서만 일반 구독을 배정한다."""
    policy.MAX_WS_SLOTS = 4
    policy.set_external_reserved_slots(2)
    for code in ("000001", "000002", "000003"):
        policy._refs[code] = {
            "portfolio": {
                "priority": SubscriptionPriority.HIGH,
                "type": StreamingType.UNIFIED_PRICE,
            }
        }

    await policy._rebalance()

    subscribed = {call.args[0] for call in mock_streaming.subscribe_unified_price.await_args_list}
    assert subscribed == {"000001", "000002"}
    assert policy._calculate_used_slots() == 4

@pytest.mark.asyncio
async def test_add_remove_subscription(policy, mock_streaming_stock_repo):
    """구독 요청 및 해지 로직 검증 (_calculate_used_slots 모킹 필요)"""
    policy._calculate_used_slots = MagicMock(return_value=0)
    
    # Add
    result = await policy.add_subscription("005930", SubscriptionPriority.HIGH, "portfolio", StreamingType.UNIFIED_PRICE)
    assert result is True
    assert "005930" in policy._refs
    assert policy._refs["005930"]["portfolio"]["priority"] == SubscriptionPriority.HIGH
    assert policy._refs["005930"]["portfolio"]["type"] == StreamingType.UNIFIED_PRICE
    
    # Remove
    await policy.remove_subscription("005930", "portfolio")
    assert "005930" not in policy._refs
    mock_streaming_stock_repo.unmark_desired.assert_awaited_once_with("005930", StreamingType.UNIFIED_PRICE)

@pytest.mark.asyncio
async def test_add_subscription_critical_rejection(policy, mock_streaming_logger):
    """프로그램 매매(CRITICAL) 슬롯 부족 시 거절(Rejection) 동작 검증"""
    policy._calculate_used_slots = MagicMock(return_value=40) # 남은 슬롯 없음 (PT는 1슬롯 필요)
    
    result = await policy.add_subscription("000660", SubscriptionPriority.CRITICAL, "pt_req", StreamingType.PROGRAM_TRADING)
    assert result is False
    assert "000660" not in policy._refs
    # 구체화된 Rejection 로깅 검증
    mock_streaming_logger.log_add_subscription_rejection.assert_called()
    
@pytest.mark.asyncio
async def test_remove_subscription_not_in_refs(policy, mock_streaming_stock_repo):
    """_refs에 없는 종목 삭제 요청 처리 검증"""
    await policy.remove_subscription("999999", "portfolio")
    mock_streaming_stock_repo.unmark_desired.assert_not_called()

@pytest.mark.asyncio
async def test_remove_category(policy, mock_streaming_stock_repo):
    """특정 카테고리 일괄 구독 해지 로직 검증"""
    policy._refs = {
        "005930": {
            "cat1": {"priority": SubscriptionPriority.HIGH, "type": StreamingType.UNIFIED_PRICE}, 
            "cat2": {"priority": SubscriptionPriority.MEDIUM, "type": StreamingType.UNIFIED_PRICE}
        },
        "000660": {
            "cat1": {"priority": SubscriptionPriority.LOW, "type": StreamingType.UNIFIED_PRICE}
        },
        "035420": {
            "cat2": {"priority": SubscriptionPriority.HIGH, "type": StreamingType.UNIFIED_PRICE}
        }
    }
    await policy.remove_category("cat1")
    
    assert "cat1" not in policy._refs["005930"]
    assert "cat2" in policy._refs["005930"]
    assert "000660" not in policy._refs
    assert "035420" in policy._refs

@pytest.mark.asyncio
async def test_sync_subscriptions(policy, mock_streaming_stock_repo):
    """원자적 동기화(sync_subscriptions) 검증"""
    policy._refs = {
        "A": {"cat1": {"priority": SubscriptionPriority.HIGH, "type": StreamingType.UNIFIED_PRICE}},
        "B": {
            "cat1": {"priority": SubscriptionPriority.MEDIUM, "type": StreamingType.UNIFIED_PRICE}, 
            "cat2": {"priority": SubscriptionPriority.LOW, "type": StreamingType.UNIFIED_PRICE}
        }
    }
    
    await policy.sync_subscriptions(["B", "C"], "cat1", SubscriptionPriority.HIGH)
    
    assert "A" not in policy._refs
    assert "cat1" in policy._refs["B"]
    assert policy._refs["B"]["cat1"]["priority"] == SubscriptionPriority.HIGH
    assert policy._refs["B"]["cat2"]["priority"] == SubscriptionPriority.LOW
    assert "C" in policy._refs
    assert policy._refs["C"]["cat1"]["priority"] == SubscriptionPriority.HIGH


@pytest.mark.asyncio
async def test_sync_program_trading_subscriptions_marks_program_source(policy, mock_streaming_stock_repo):
    """정책 동기화로 추가된 PT 구독은 프로그램 판단 출처로 저장한다."""
    await policy.sync_subscriptions(
        ["005930"],
        "microstructure_capture",
        SubscriptionPriority.LOW,
        StreamingType.PROGRAM_TRADING,
    )

    mock_streaming_stock_repo.mark_desired.assert_awaited_once_with(
        "005930",
        StreamingType.PROGRAM_TRADING,
        source="program",
    )


@pytest.mark.asyncio
async def test_sync_program_trading_removal_clears_pt_desired_when_price_ref_remains(
    policy, mock_streaming_stock_repo
):
    """PT 회전에서 빠진 종목은 PRICE 캡처 참조가 남아도 PT desired 에서 제거한다."""
    policy._refs = {
        "005930": {
            "microstructure_capture": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.PROGRAM_TRADING,
            },
            "microstructure_capture_price": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.UNIFIED_PRICE,
            },
        },
    }

    await policy.sync_subscriptions(
        ["000660"],
        "microstructure_capture",
        SubscriptionPriority.LOW,
        StreamingType.PROGRAM_TRADING,
    )

    assert "microstructure_capture" not in policy._refs["005930"]
    assert "microstructure_capture_price" in policy._refs["005930"]
    mock_streaming_stock_repo.unmark_desired.assert_any_await(
        "005930",
        StreamingType.PROGRAM_TRADING,
    )

def test_is_streaming_and_get_status(policy):
    """스트리밍 여부 판별 및 구독 현황 조회 로직 검증"""
    policy._active_codes_price = {"005930"}
    policy._active_codes_pt = {"000660"}
    policy._refs = {
        "005930": {"portfolio": {"priority": SubscriptionPriority.HIGH, "type": StreamingType.UNIFIED_PRICE}},
        "000660": {"strategy": {"priority": SubscriptionPriority.CRITICAL, "type": StreamingType.PROGRAM_TRADING}},
        "035420": {"ui": {"priority": SubscriptionPriority.LOW, "type": StreamingType.UNIFIED_PRICE}}
    }
    
    assert policy.is_streaming("005930") is True
    assert policy.is_streaming("000660") is True
    assert policy.is_streaming("035420") is False
    
    status = policy.get_status()
    assert status["active_count"] == 2
    assert status["pending_count"] == 3
    assert "005930" in status["active_codes_price"]
    assert "000660" in status["active_codes_pt"]

@pytest.mark.asyncio
async def test_rebalance_slot_allocation(policy, mock_streaming_logger):
    """슬롯 한도 초과 시 타입에 따른 할당 및 Dropped 로직 검증"""
    policy.MAX_WS_SLOTS = 2 # PT 1개(1슬롯) + Price 1개(1슬롯) 들어가면 꽉 참
    policy._refs = {
        "PT_CODE": {"pt": {"priority": SubscriptionPriority.CRITICAL, "type": StreamingType.PROGRAM_TRADING}},
        "PRICE_1": {"p1": {"priority": SubscriptionPriority.HIGH, "type": StreamingType.UNIFIED_PRICE}},
        "PRICE_2": {"p2": {"priority": SubscriptionPriority.LOW, "type": StreamingType.UNIFIED_PRICE}} # 슬롯 부족으로 밀려나야 함
    }
    
    await policy._rebalance()
    
    # PT_CODE(1) + PRICE_1(1) = 2슬롯 사용 완료
    assert "PT_CODE" in policy._active_codes_pt
    assert "PT_CODE" not in policy._active_codes_price
    assert "PRICE_1" in policy._active_codes_price
    assert "PRICE_2" not in policy._active_codes_price
    mock_streaming_logger.log_dropped_subscriptions.assert_called() # Dropped 경고 로깅


@pytest.mark.asyncio
async def test_rebalance_program_trading_subscribes_only_program_tick(
    policy, mock_streaming, mock_streaming_stock_repo
):
    """PROGRAM_TRADING 요청은 companion 체결가 없이 PT tick만 활성화한다."""
    policy._refs = {
        "005930": {
            "program_capture": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.PROGRAM_TRADING,
            }
        }
    }

    await policy._rebalance()

    mock_streaming.subscribe_program_trading.assert_awaited_once_with("005930")
    mock_streaming.subscribe_unified_price.assert_not_awaited()
    assert "005930" in policy._active_codes_pt
    assert "005930" not in policy._active_codes_price
    mock_streaming_stock_repo.mark_active.assert_any_await("005930", StreamingType.PROGRAM_TRADING)
    assert policy._calculate_used_slots() == 1


@pytest.mark.asyncio
async def test_rebalance_allows_same_code_program_and_price_when_both_requested(
    policy, mock_streaming, mock_streaming_stock_repo
):
    """같은 종목에 PT와 PRICE 요청이 모두 있으면 두 스트림을 각각 활성화한다."""
    policy.MAX_WS_SLOTS = 2
    policy._refs = {
        "005930": {
            "program_capture": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.PROGRAM_TRADING,
            },
            "program_capture_price": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.UNIFIED_PRICE,
            },
        }
    }

    await policy._rebalance()

    mock_streaming.subscribe_program_trading.assert_awaited_once_with("005930")
    mock_streaming.subscribe_unified_price.assert_awaited_once_with("005930")
    assert "005930" in policy._active_codes_pt
    assert "005930" in policy._active_codes_price
    mock_streaming_stock_repo.mark_active.assert_any_await("005930", StreamingType.PROGRAM_TRADING)
    mock_streaming_stock_repo.mark_active.assert_any_await("005930", StreamingType.UNIFIED_PRICE)
    assert policy._calculate_used_slots() == 2


@pytest.mark.asyncio
async def test_rebalance_prefers_program_when_dual_stream_code_has_one_slot(
    policy, mock_streaming
):
    """동일 종목 dual stream 요청이 1슬롯만 받을 수 있으면 PT를 우선 보존한다."""
    policy.MAX_WS_SLOTS = 1
    policy._refs = {
        "005930": {
            "program_capture": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.PROGRAM_TRADING,
            },
            "program_capture_price": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.UNIFIED_PRICE,
            },
        }
    }

    await policy._rebalance()

    mock_streaming.subscribe_program_trading.assert_awaited_once_with("005930")
    mock_streaming.subscribe_unified_price.assert_not_awaited()
    assert "005930" in policy._active_codes_pt
    assert "005930" not in policy._active_codes_price


@pytest.mark.asyncio
async def test_rebalance_connects_websocket_before_subscribe(policy, mock_streaming):
    """장중 신규 구독은 WebSocket 연결을 먼저 보장한 뒤 subscribe를 보낸다."""
    policy._refs = {
        "005930": {"portfolio": {"priority": SubscriptionPriority.HIGH, "type": StreamingType.UNIFIED_PRICE}}
    }

    await policy._rebalance()

    mock_streaming.connect_websocket.assert_awaited_once()
    assert mock_streaming.mock_calls.index(call.connect_websocket()) < mock_streaming.mock_calls.index(
        call.subscribe_unified_price("005930")
    )


@pytest.mark.asyncio
async def test_rebalance_skips_subscribe_when_websocket_connect_fails(
    policy, mock_streaming, mock_streaming_logger
):
    """장중 연결 보장 실패 시 subscribe를 보내지 않고 desired 상태로 남겨 다음 rebalance에서 재시도한다."""
    mock_streaming.connect_websocket.return_value = False
    policy._refs = {
        "005930": {"portfolio": {"priority": SubscriptionPriority.HIGH, "type": StreamingType.UNIFIED_PRICE}}
    }

    await policy._rebalance()

    mock_streaming.subscribe_unified_price.assert_not_awaited()
    assert "005930" not in policy._active_codes_price
    mock_streaming_logger.log_subscribe_failure.assert_called()


@pytest.mark.asyncio
async def test_do_subscribe_success_and_fail(policy, mock_streaming, mock_stock_repo, mock_streaming_stock_repo, mock_streaming_logger):
    """_do_subscribe 성공, 실패 시 동작 검증"""
    # 1. Success case (Price)
    mock_streaming.subscribe_unified_price.return_value = True
    await policy._do_subscribe("A", StreamingType.UNIFIED_PRICE)
    
    mock_stock_repo.mark_streaming.assert_called_with("A")
    mock_streaming_stock_repo.mark_active.assert_awaited_with("A", StreamingType.UNIFIED_PRICE)
    mock_streaming_logger.log_subscribe.assert_called()
    
    # 2. Failure case (False returned - PT)
    mock_streaming.subscribe_program_trading.return_value = False
    await policy._do_subscribe("B", StreamingType.PROGRAM_TRADING)
    mock_streaming_logger.log_add_subscription_rejection.assert_called()


@pytest.mark.asyncio
async def test_do_subscribe_unified_not_marked_active_when_ack_unconfirmed(
    policy, mock_streaming, mock_stock_repo, mock_streaming_stock_repo, mock_streaming_logger
):
    """전송은 성공했지만 구독 ACK 미확정이면 active 로 마킹하지 않는다(유령 구독 방지)."""
    mock_streaming.subscribe_unified_price.return_value = True
    mock_streaming.wait_unified_price_ack.return_value = False  # ACK 미확정

    await policy._do_subscribe("A", StreamingType.UNIFIED_PRICE)

    assert "A" not in policy._active_codes_price
    mock_stock_repo.mark_streaming.assert_not_called()
    mock_streaming_stock_repo.mark_active.assert_not_called()
    mock_streaming_logger.log_subscribe.assert_not_called()
    mock_streaming_logger.log_subscribe_failure.assert_called()


@pytest.mark.asyncio
async def test_do_subscribe_unified_marked_active_when_ack_confirmed(
    policy, mock_streaming, mock_streaming_stock_repo
):
    """구독 ACK 확정 시에만 active 로 마킹된다."""
    mock_streaming.subscribe_unified_price.return_value = True
    mock_streaming.wait_unified_price_ack.return_value = True

    await policy._do_subscribe("A", StreamingType.UNIFIED_PRICE)

    assert "A" in policy._active_codes_price
    mock_streaming.wait_unified_price_ack.assert_awaited_once()
    mock_streaming_stock_repo.mark_active.assert_awaited_with("A", StreamingType.UNIFIED_PRICE)

async def test_do_subscribe_market_closed(policy, mock_streaming, mock_streaming_logger, mock_market_calendar):
    """장 외 시간에는 구독 요청이 보류되어야 한다."""
    # 장이 닫힌 상태로 모킹
    mock_market_calendar.is_market_open_now.return_value = False

    # 내부 메서드 직접 호출 (또는 add_subscription을 통한 간접 호출)
    from repositories.streaming_stock_repo import StreamingType
    await policy._do_subscribe("A", StreamingType.UNIFIED_PRICE)

    # streaming_service에는 구독 요청이 가지 않아야 함
    mock_streaming.subscribe_unified_price.assert_not_called()
    
    # logger에는 보류 로그가 남아야 함 (키워드 인자 사용)
    mock_streaming_logger.log_subscribe_pending.assert_called_once_with(
        code="A", 
        message="SubscriptionPolicy: 장 외 시간 — 구독 보류"
    )

@pytest.mark.asyncio
async def test_do_subscribe_exception(policy, mock_streaming, mock_streaming_logger):
    """_do_subscribe 예외 발생 시 로깅 검증 (stream_type 파라미터 추가)"""
    mock_streaming.subscribe_unified_price.side_effect = Exception("Conn Error")
    await policy._do_subscribe("A", StreamingType.UNIFIED_PRICE)
    # 구체화된 에러 로깅 검증
    mock_streaming_logger.log_subscribe_failure.assert_called()

@pytest.mark.asyncio
async def test_do_unsubscribe_success_and_exception(policy, mock_streaming, mock_streaming_logger):
    """_do_unsubscribe 성공 및 예외 처리 검증 (stream_type 파라미터 추가)"""
    policy._active_codes_price.add("A")
    policy._active_codes_pt.add("B")
    
    # 1. Success Case
    await policy._do_unsubscribe("A", StreamingType.UNIFIED_PRICE)
    assert "A" not in policy._active_codes_price
    mock_streaming.unsubscribe_unified_price.assert_awaited_with("A")
    mock_streaming_logger.log_unsubscribe.assert_called()
    
    # 2. Exception Case
    mock_streaming.unsubscribe_program_trading.side_effect = Exception("Unsub Error")
    await policy._do_unsubscribe("B", StreamingType.PROGRAM_TRADING)
    # 구체화된 에러 로깅 검증
    mock_streaming_logger.log_unsubscribe_failure.assert_called()


@pytest.mark.asyncio
async def test_rebalance_reserves_slots_for_registrations_policy_does_not_own(policy, mock_streaming):
    """정책이 소유하지 않은 KIS 등록(장운영정보·체결통보 등)만큼 가용 슬롯이 줄어든다.

    2026-08-19 장애: 정책은 30/40 이라 믿었지만 KIS 는 이미 41/41 이라
    이후 모든 구독이 MAX SUBSCRIBE OVER 로 거절됐다.
    """
    mock_streaming.get_subscription_ledger = MagicMock(return_value={
        "total": 11,
        "price_codes": set(),
        "program_trading_codes": set(),
    })
    codes = [f"{i:06d}" for i in range(40)]

    await policy.sync_subscriptions(codes, "portfolio", SubscriptionPriority.HIGH)

    assert len(policy._active_codes_price) == SubscriptionPolicy.MAX_WS_SLOTS - 11


@pytest.mark.asyncio
async def test_rebalance_releases_broker_registrations_policy_no_longer_wants(policy, mock_streaming):
    """정책이 원하지 않는데 KIS 에 남아 있는 등록(고아)을 회수한다."""
    mock_streaming.get_subscription_ledger = MagicMock(return_value={
        "total": 3,
        "price_codes": {"111111"},
        "program_trading_codes": {"222222"},
    })

    await policy.add_subscription("005930", SubscriptionPriority.HIGH, "portfolio")

    mock_streaming.unsubscribe_unified_price.assert_any_await("111111")
    mock_streaming.unsubscribe_program_trading.assert_any_await("222222")


@pytest.mark.asyncio
async def test_rebalance_preserves_manual_program_trading_from_broker_ledger(
    policy, mock_streaming, mock_streaming_stock_repo
):
    """수동 PT 구독은 워치독 소유이므로 가격 정책 리밸런스가 해지하지 않는다."""
    mock_streaming.get_subscription_ledger = MagicMock(return_value={
        "total": 2,
        "price_codes": set(),
        "program_trading_codes": {"005930", "222222"},
    })
    mock_streaming_stock_repo.get_pt_subscription_sources.return_value = {
        "005930": "manual",
        "222222": "program",
    }

    await policy.add_subscription("000660", SubscriptionPriority.HIGH, "portfolio")

    mock_streaming.unsubscribe_program_trading.assert_awaited_once_with("222222")
    assert call("005930") not in mock_streaming.unsubscribe_program_trading.await_args_list


@pytest.mark.asyncio
async def test_rebalance_reserves_manual_program_trading_slots(
    policy, mock_streaming, mock_streaming_stock_repo
):
    """수동 PT도 KIS 슬롯을 쓰므로 정책의 신규 배정 가능량에서 제외한다."""
    policy.MAX_WS_SLOTS = 4
    mock_streaming.get_subscription_ledger = MagicMock(return_value={
        "total": 2,
        "price_codes": set(),
        "program_trading_codes": {"005930"},
    })
    mock_streaming_stock_repo.get_pt_subscription_sources.return_value = {
        "005930": "manual",
    }
    for code in ("000001", "000002", "000003"):
        policy._refs[code] = {
            "portfolio": {
                "priority": SubscriptionPriority.HIGH,
                "type": StreamingType.UNIFIED_PRICE,
            }
        }

    await policy._rebalance()

    subscribed = {call.args[0] for call in mock_streaming.subscribe_unified_price.await_args_list}
    assert subscribed == {"000001", "000002"}


def test_replacement_slot_budget_includes_only_reclaimable_capture_streams(
    policy, mock_streaming, mock_streaming_stock_repo
):
    """캡처 교체 예산은 빈 슬롯과 캡처 전용 활성 슬롯만 포함한다."""
    policy.MAX_WS_SLOTS = 6
    policy._refs = {
        "111111": {
            "microstructure_capture": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.PROGRAM_TRADING,
            },
            "microstructure_capture_price": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.UNIFIED_PRICE,
            },
        },
        "222222": {
            "microstructure_capture_price": {
                "priority": SubscriptionPriority.LOW,
                "type": StreamingType.UNIFIED_PRICE,
            },
            "portfolio": {
                "priority": SubscriptionPriority.HIGH,
                "type": StreamingType.UNIFIED_PRICE,
            },
        },
    }
    mock_streaming.get_subscription_ledger = MagicMock(return_value={
        "total": 6,
        "price_codes": {"111111", "222222", "333333"},
        "program_trading_codes": {"111111", "005930"},
    })
    mock_streaming_stock_repo.get_pt_subscription_sources.return_value = {
        "111111": "program",
        "005930": "manual",
    }

    budget = policy.get_replacement_slot_budget({
        "microstructure_capture",
        "microstructure_capture_price",
    })

    assert budget == 2


@pytest.mark.asyncio
async def test_rebalance_reserves_pending_manual_pt_before_lower_priority_streams(
    policy, mock_streaming, mock_streaming_stock_repo,
):
    """수동 PT 미확정 슬롯도 확보하여 재시도 시 자동 구독에 밀리지 않는다."""
    manual = {f"M{index:05d}" for index in range(6)}
    price = {f"P{index:05d}" for index in range(31)}
    capture = {"C00001", "C00002", "C00003"}
    mock_streaming_stock_repo.get_pt_subscription_sources.return_value = {
        **{code: "manual" for code in manual},
        **{code: "program" for code in capture},
    }
    mock_streaming.get_subscription_ledger.return_value = {
        "total": 40,
        "price_codes": price,
        "program_trading_codes": set(sorted(manual)[:2]) | capture,
    }
    policy._active_codes_price = set(price)
    policy._active_codes_pt = set(capture)
    policy._refs = {
        code: {"price": {
            "priority": SubscriptionPriority.HIGH if index < 12 else SubscriptionPriority.MEDIUM,
            "type": StreamingType.UNIFIED_PRICE,
        }} for index, code in enumerate(sorted(price))
    }
    for code in capture:
        policy._refs[code] = {"microstructure_capture": {
            "priority": SubscriptionPriority.LOW,
            "type": StreamingType.PROGRAM_TRADING,
        }}

    await policy._rebalance()

    assert len(policy._active_codes_price) == 30
    assert set(sorted(price)[:12]) <= policy._active_codes_price
    assert not policy._active_codes_pt
    assert {c.args[0] for c in mock_streaming.unsubscribe_program_trading.await_args_list} == capture
    assert mock_streaming.unsubscribe_unified_price.await_count == 1
    assert policy.get_replacement_slot_budget({"microstructure_capture"}) == 0


@pytest.mark.asyncio
async def test_manual_pt_request_reclaims_medium_price_slot_without_automatic_pt(
    policy, mock_streaming, mock_streaming_stock_repo,
):
    manual = {"000660", "005930"}
    price = {f"P{index:05d}" for index in range(34)}
    mock_streaming_stock_repo.get_pt_subscription_sources.return_value = {code: "manual" for code in manual}
    mock_streaming.get_subscription_ledger.side_effect = lambda: {
        "total": 4 + len(price) + len(manual),
        "price_codes": set(price),
        "program_trading_codes": set(manual),
    }
    mock_streaming.unsubscribe_unified_price.side_effect = lambda code: price.discard(code) or True
    policy._active_codes_price = set(price)
    policy._refs = {
        code: {"price": {
            "priority": SubscriptionPriority.HIGH if index < 12 else SubscriptionPriority.MEDIUM,
            "type": StreamingType.UNIFIED_PRICE,
        }} for index, code in enumerate(sorted(price))
    }

    assert await policy.make_room_for_manual_pt("009150") is True

    mock_streaming.unsubscribe_unified_price.assert_awaited_once_with("P00033")
    assert set(f"P{index:05d}" for index in range(12)) <= policy._active_codes_price
    assert len(price) == 33


@pytest.mark.asyncio
async def test_capture_rotation_preserves_promoted_manual_pt(
    policy, mock_streaming, mock_streaming_stock_repo,
):
    code = "005930"
    policy._refs[code] = {"microstructure_capture": {
        "priority": SubscriptionPriority.LOW,
        "type": StreamingType.PROGRAM_TRADING,
    }}
    policy._active_codes_pt.add(code)
    mock_streaming_stock_repo.get_pt_subscription_sources.return_value = {code: "manual"}
    mock_streaming.get_subscription_ledger.return_value = {
        "total": 1, "price_codes": set(), "program_trading_codes": {code},
    }

    await policy.sync_subscriptions([], "microstructure_capture", SubscriptionPriority.LOW, StreamingType.PROGRAM_TRADING)

    mock_streaming_stock_repo.unmark_desired.assert_not_awaited()
    mock_streaming.unsubscribe_program_trading.assert_not_awaited()
    assert code not in policy._active_codes_pt


@pytest.mark.asyncio
async def test_subscribe_order_follows_priority_not_set_iteration(policy, mock_streaming):
    """슬롯 경합 시 우선순위 높은 종목이 먼저 구독 요청된다."""
    for code in ("000001", "000002", "000003", "000004"):
        await policy.add_subscription(code, SubscriptionPriority.LOW, "ui_view", rebalance=False)
    await policy.add_subscription("999998", SubscriptionPriority.HIGH, "portfolio", rebalance=False)
    await policy.add_subscription("999999", SubscriptionPriority.HIGH, "portfolio")

    requested = [c.args[0] for c in mock_streaming.subscribe_unified_price.await_args_list]
    assert requested == ["999998", "999999", "000001", "000002", "000003", "000004"]


# --- drop_unhealthy_price_subscription 경계 -------------------------------


@pytest.mark.asyncio
async def test_drop_unhealthy_price_subscription_rejects_a_blank_code(policy):
    assert await policy.drop_unhealthy_price_subscription("") is False


@pytest.mark.asyncio
async def test_drop_unhealthy_price_subscription_clears_desire_when_no_ref_remains(
    policy, mock_streaming_stock_repo, mock_stock_repo, mock_streaming_logger
):
    """참조가 남지 않으면 desired 를 내리고, 활성 구독이 아니면 streaming 표시만 정리한다."""
    result = await policy.drop_unhealthy_price_subscription("005930")

    assert result is False
    mock_streaming_stock_repo.unmark_desired.assert_awaited_once()
    mock_stock_repo.unmark_streaming.assert_called_once_with("005930")
    mock_streaming_stock_repo.mark_inactive.assert_awaited_once()
    mock_streaming_logger.log_unsubscribe.assert_called_once()


# --- 브로커 구독 원장 ------------------------------------------------------


def test_broker_ledger_is_none_when_the_streaming_service_does_not_expose_one(policy):
    policy._streaming = MagicMock(spec=[])

    assert policy._get_broker_ledger() is None


def test_broker_ledger_lookup_failure_falls_back_to_the_internal_book(policy):
    policy._streaming.get_subscription_ledger = MagicMock(side_effect=RuntimeError("원장 오류"))

    assert policy._get_broker_ledger() is None
    policy._logger.warning.assert_called_once()


@pytest.mark.parametrize(
    "ledger",
    [
        "원장 아님",
        {"total": "숫자아님", "price_codes": [], "program_trading_codes": []},
        {"price_codes": [], "program_trading_codes": []},   # total 누락
    ],
)
def test_malformed_broker_ledgers_are_ignored(policy, ledger):
    policy._streaming.get_subscription_ledger = MagicMock(return_value=ledger)

    assert policy._get_broker_ledger() is None


def test_used_slots_prefer_the_broker_ledger_when_available(policy):
    policy._active_codes_price = {"005930", "000660"}
    policy._streaming.get_subscription_ledger = MagicMock(return_value={
        "total": 7, "price_codes": ["005930"], "program_trading_codes": [],
    })

    assert policy._calculate_used_slots() == 7


# --- 실시간 장중 판정 ------------------------------------------------------


@pytest.mark.asyncio
async def test_realtime_open_check_falls_back_for_calendars_without_the_nxt_flag(policy):
    calls = []

    async def _is_open(**kwargs):
        calls.append(kwargs)
        if kwargs:
            raise TypeError("include_nxt 미지원")
        return True

    policy._market_calendar.is_market_open_now = _is_open

    assert await policy._is_realtime_market_open_now() is True
    assert calls == [{"include_nxt": True}, {}]


# --- 웹소켓 연결 보장 ------------------------------------------------------


@pytest.mark.asyncio
async def test_websocket_connect_guard_passes_for_an_empty_code_set(policy):
    assert await policy._ensure_websocket_connected_for_subscribe(set()) is True


@pytest.mark.asyncio
async def test_websocket_connect_guard_passes_outside_market_hours(policy):
    policy._market_calendar.is_market_open_now = AsyncMock(return_value=False)

    assert await policy._ensure_websocket_connected_for_subscribe({"005930"}) is True


@pytest.mark.asyncio
async def test_websocket_connect_guard_passes_when_no_connector_is_exposed(policy):
    policy._streaming = MagicMock(spec=[])

    assert await policy._ensure_websocket_connected_for_subscribe({"005930"}) is True


@pytest.mark.asyncio
async def test_websocket_connect_failure_blocks_the_subscription(
    policy, mock_streaming_logger
):
    policy._streaming.connect_websocket = AsyncMock(return_value=False)

    assert await policy._ensure_websocket_connected_for_subscribe({"005930"}) is False
    mock_streaming_logger.log_subscribe_failure.assert_called_once()


@pytest.mark.asyncio
async def test_websocket_connect_error_blocks_the_subscription(
    policy, mock_streaming_logger
):
    policy._streaming.connect_websocket = AsyncMock(side_effect=RuntimeError("연결 실패"))

    assert await policy._ensure_websocket_connected_for_subscribe({"005930"}) is False
    mock_streaming_logger.log_subscribe_failure.assert_called_once()


@pytest.mark.asyncio
async def test_drop_unhealthy_price_subscription_removes_transient_refs_and_unsubscribes(
    policy, mock_streaming
):
    policy._refs["005930"] = {
        "strategy": {"type": StreamingType.UNIFIED_PRICE, "priority": SubscriptionPriority.HIGH},
    }
    policy._active_codes_price = {"005930"}

    result = await policy.drop_unhealthy_price_subscription("005930")

    assert result is True
    assert "005930" not in policy._refs
    mock_streaming.unsubscribe_unified_price.assert_awaited_once()


@pytest.mark.asyncio
async def test_drop_unhealthy_price_subscription_preserves_favorite_intent(
    policy, mock_streaming_logger
):
    """관심종목 구독 의도는 남기고 연결만 새로 맺도록 rebalance 로 넘긴다."""
    policy._refs["005930"] = {
        "favorite": {"type": StreamingType.UNIFIED_PRICE, "priority": SubscriptionPriority.HIGH},
    }
    policy._rebalance = AsyncMock()

    result = await policy.drop_unhealthy_price_subscription("005930")

    assert result is False
    assert "favorite" in policy._refs["005930"]
    policy._rebalance.assert_awaited_once()
    mock_streaming_logger.log_unsubscribe.assert_not_called()
