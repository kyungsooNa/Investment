"""
스케줄러 관련 테스트 (scheduler.html).
"""
import asyncio
import pytest
from unittest.mock import MagicMock, AsyncMock
from urllib.parse import quote


@pytest.mark.asyncio
async def test_scheduler_endpoints(web_client, mock_web_ctx):
    """스케줄러 관련 엔드포인트 테스트"""
    mock_web_ctx.strategy_schedulers = {"domestic": mock_web_ctx.scheduler}

    # Status
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={"running": False})
    response = web_client.get("/api/scheduler/status")
    assert response.status_code == 200
    assert response.json()["running"] is False
    assert response.json()["schedulers"][0]["market"] == "domestic"

    # Start
    response = web_client.post("/api/scheduler/start")
    assert response.status_code == 200
    assert response.json()["success"] is True
    mock_web_ctx.scheduler.start.assert_awaited_once()

    # Stop
    response = web_client.post("/api/scheduler/stop")
    assert response.status_code == 200
    assert response.json()["success"] is True
    mock_web_ctx.scheduler.stop.assert_awaited_once()

    # History
    mock_web_ctx.scheduler.get_signal_history = MagicMock(return_value=[])
    response = web_client.get("/api/scheduler/history")
    assert response.status_code == 200
    assert response.json()["history"] == []


@pytest.mark.asyncio
async def test_get_scheduler_history_returns_raw_data(web_client, mock_web_ctx):
    """
    GET /api/scheduler/history 엔드포인트가 저장된 이력을 그대로 반환하는지 테스트.
    """
    history_data = [
        {
            "code": "005930",
            "name": "삼성전자",
            "action": "BUY",
            "price": 70000,
            "reason": "Test Signal",
            "strategy_name": "TestStrategy",
            "timestamp": "2023-01-01 10:00:00",
            "api_success": True
        }
    ]
    mock_web_ctx.scheduler.get_signal_history.return_value = history_data

    response = web_client.get("/api/scheduler/history")

    assert response.status_code == 200
    data = response.json()
    assert len(data["history"]) == 1
    assert data["history"][0]["name"] == "삼성전자"


@pytest.mark.asyncio
async def test_get_scheduler_status_name_correction(web_client, mock_web_ctx):
    """
    GET /api/scheduler/status 엔드포인트가 보유 종목의 종목명을 올바르게 보정하는지 테스트.
    """
    mock_status = {
        "running": True,
        "strategies": [
            {
                "name": "전략A",
                "current_holds": 1,
                "holdings": [{"code": "005930", "name": "이전이름"}]
            }
        ]
    }
    mock_web_ctx.scheduler.get_status.return_value = mock_status

    mock_mapper = MagicMock()
    mock_mapper.get_name_by_code.return_value = "삼성전자"
    mock_web_ctx.stock_code_repository = mock_mapper

    response = web_client.get("/api/scheduler/status")

    assert response.status_code == 200
    data = response.json()
    assert data["strategies"][0]["holdings"][0]["name"] == "삼성전자"
    mock_mapper.get_name_by_code.assert_called_with("005930")


@pytest.mark.asyncio
async def test_scheduler_strategy_control(web_client, mock_web_ctx):
    """스케줄러 개별 전략 제어 테스트"""
    # Start Strategy
    mock_web_ctx.scheduler.start_strategy = AsyncMock(return_value=True)
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={})

    resp = web_client.post("/api/scheduler/strategy/TestStrat/start")
    assert resp.status_code == 200
    mock_web_ctx.scheduler.start_strategy.assert_awaited_with("TestStrat")

    # Stop Strategy
    mock_web_ctx.scheduler.stop_strategy = AsyncMock(return_value=True)
    resp = web_client.post("/api/scheduler/strategy/TestStrat/stop")
    assert resp.status_code == 200
    mock_web_ctx.scheduler.stop_strategy.assert_awaited_with("TestStrat")


@pytest.mark.asyncio
async def test_scheduler_strategy_control_with_korean_name(web_client, mock_web_ctx):
    """한글 전략명도 URL 인코딩된 경로에서 올바르게 전달된다."""
    mock_web_ctx.scheduler.start_strategy = AsyncMock(return_value=True)
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={})

    strategy_name = "RSI2눌림목"
    resp = web_client.post(f"/api/scheduler/strategy/{quote(strategy_name)}/start")

    assert resp.status_code == 200
    mock_web_ctx.scheduler.start_strategy.assert_awaited_with(strategy_name)


@pytest.mark.asyncio
async def test_scheduler_strategy_control_with_larry_williams_cb(web_client, mock_web_ctx):
    """LarryWilliamsCB 전략명도 개별 시작 엔드포인트로 정상 전달된다."""
    mock_web_ctx.scheduler.start_strategy = AsyncMock(return_value=True)
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={})

    resp = web_client.post("/api/scheduler/strategy/LarryWilliamsCB/start")

    assert resp.status_code == 200
    mock_web_ctx.scheduler.start_strategy.assert_awaited_with("LarryWilliamsCB")


@pytest.mark.asyncio
async def test_scheduler_not_initialized(web_client, mock_web_ctx):
    """스케줄러 미초기화 상태 테스트"""
    mock_web_ctx.scheduler = None
    mock_web_ctx.strategy_schedulers = {"domestic": None, "overseas_us": None}

    assert web_client.get("/api/scheduler/status").json()["running"] is False
    assert web_client.post("/api/scheduler/start").status_code == 503
    assert web_client.post("/api/scheduler/stop").status_code == 503
    assert web_client.post("/api/scheduler/strategy/A/start").status_code == 503
    assert web_client.post("/api/scheduler/strategy/A/stop").status_code == 503
    assert web_client.get("/api/scheduler/history").json()["history"] == []


@pytest.mark.asyncio
async def test_scheduler_market_query_uses_requested_scheduler(web_client, mock_web_ctx):
    """market 파라미터로 국내/미국장 전략 스케줄러를 분리 조회한다."""
    domestic_scheduler = MagicMock()
    domestic_scheduler.get_status.return_value = {"running": False, "strategies": []}
    overseas_scheduler = MagicMock()
    overseas_scheduler.get_status.return_value = {
        "running": True,
        "dry_run": True,
        "strategies": [{"name": "USVBO", "holdings": []}],
    }
    mock_web_ctx.scheduler = domestic_scheduler
    mock_web_ctx.strategy_schedulers = {
        "domestic": domestic_scheduler,
        "overseas_us": overseas_scheduler,
    }

    response = web_client.get("/api/scheduler/status?market=overseas_us")

    assert response.status_code == 200
    data = response.json()
    assert data["market"] == "overseas_us"
    assert data["running"] is True
    assert data["strategies"][0]["market"] == "overseas_us"
    assert [item["market"] for item in data["schedulers"]] == ["domestic", "overseas_us"]
    overseas_scheduler.get_status.assert_called()

@pytest.mark.asyncio
async def test_scheduler_strategy_control_failure(web_client, mock_web_ctx):
    """스케줄러 개별 전략 제어 실패 (404) 테스트"""
    # Start Strategy - Not Found
    mock_web_ctx.scheduler.start_strategy = AsyncMock(return_value=False)
    resp = web_client.post("/api/scheduler/strategy/UnknownStrat/start")
    assert resp.status_code == 404
    assert "찾을 수 없습니다" in resp.json()["detail"]

    # Stop Strategy - Not Found
    mock_web_ctx.scheduler.stop_strategy = AsyncMock(return_value=False)
    resp = web_client.post("/api/scheduler/strategy/UnknownStrat/stop")
    assert resp.status_code == 404
    assert "찾을 수 없습니다" in resp.json()["detail"]

@pytest.mark.asyncio
async def test_get_scheduler_history_filter(web_client, mock_web_ctx):
    """스케줄러 이력 조회 필터링 테스트"""
    mock_web_ctx.scheduler.get_signal_history = MagicMock(return_value=[])
    
    # strategy 파라미터 전달
    response = web_client.get("/api/scheduler/history?strategy=TestStrat")
    assert response.status_code == 200
    mock_web_ctx.scheduler.get_signal_history.assert_called_with("TestStrat")


# ── SSE 스트림 엔드포인트 테스트 ──

@pytest.mark.asyncio
async def test_scheduler_stream_no_scheduler(web_client, mock_web_ctx):
    """스케줄러 미초기화 시 SSE 스트림 응답 테스트."""
    mock_web_ctx.scheduler = None

    response = web_client.get("/api/scheduler/stream")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")


@pytest.mark.asyncio
async def test_scheduler_stream_connects(web_client, mock_web_ctx):
    """SSE 스트림 연결 시 구독자 큐가 생성되는지 테스트."""
    mock_queue = asyncio.Queue()
    mock_web_ctx.scheduler.create_subscriber_queue = MagicMock(return_value=mock_queue)
    mock_web_ctx.scheduler.remove_subscriber_queue = MagicMock()

    # 큐에 데이터 넣고 None(종료 신호) 추가 (스케줄러에서 미리 직렬화된 JSON 문자열 삽입 반영)
    import json as _json
    await mock_queue.put(_json.dumps({
        "strategy_name": "TestStrat",
        "code": "005930",
        "name": "삼성전자",
        "action": "BUY",
        "price": 70000,
        "reason": "모멘텀 돌파",
        "timestamp": "2025-01-01 10:00:00",
        "api_success": True,
    }, ensure_ascii=False))
    await mock_queue.put(None)  # 종료 신호

    response = web_client.get("/api/scheduler/stream")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    # 응답 본문에 시그널 데이터가 포함되어야 함
    assert "005930" in response.text
    assert "삼성전자" in response.text
    assert "BUY" in response.text

    # 구독자 큐 생성/제거 확인
    mock_web_ctx.scheduler.create_subscriber_queue.assert_called_once()
    mock_web_ctx.scheduler.remove_subscriber_queue.assert_called_once_with(mock_queue)


@pytest.mark.asyncio
async def test_update_strategy_max_positions_success(web_client, mock_web_ctx):
    """POST /api/scheduler/strategy/{name}/max-positions 성공 테스트"""
    # Mock 설정
    mock_web_ctx.scheduler.update_max_positions = AsyncMock(return_value=True)
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={"running": True, "strategies": []})

    payload = {"max_positions": 10}
    response = web_client.post("/api/scheduler/strategy/전략A/max-positions", json=payload)

    assert response.status_code == 200
    assert response.json()["success"] is True
    mock_web_ctx.scheduler.update_max_positions.assert_awaited_once_with("전략A", 10)


@pytest.mark.asyncio
async def test_update_strategy_max_positions_fail(web_client, mock_web_ctx):
    """POST /api/scheduler/strategy/{name}/max-positions 실패(1 미만 값 등) 테스트"""
    mock_web_ctx.scheduler.update_max_positions = AsyncMock(return_value=False)

    payload = {"max_positions": 0}
    response = web_client.post("/api/scheduler/strategy/전략A/max-positions", json=payload)

    assert response.status_code == 400
    assert "최대 포지션 수 변경 실패" in response.json()["detail"]


@pytest.mark.asyncio
async def test_update_strategy_max_positions_no_scheduler(web_client, mock_web_ctx):
    """POST /api/scheduler/strategy/{name}/max-positions 스케줄러 미초기화 테스트"""
    mock_web_ctx.scheduler = None
    payload = {"max_positions": 5}
    response = web_client.post("/api/scheduler/strategy/전략A/max-positions", json=payload)

    assert response.status_code == 503


class _OverseasVBOTask:
    task_name = "overseas_intraday"

    def __init__(self):
        from interfaces.schedulable_task import TaskPriority, TaskState
        self.priority = TaskPriority.NORMAL
        self.state = TaskState.RUNNING

    def get_progress(self):
        return {"running": True, "watch_count": 3}


def _attach_overseas_task(ctx):
    ctx.background_scheduler = MagicMock()
    ctx.background_scheduler.get_task.side_effect = (
        lambda name: _OverseasVBOTask() if name == "overseas_intraday" else None
    )
    ctx.enabled_market_modes = ["domestic", "overseas_us"]


@pytest.mark.asyncio
async def test_scheduler_status_market_query_filters_market_tasks(web_client, mock_web_ctx):
    """market 쿼리가 주어지면 시장 태스크도 해당 시장만 반환한다."""
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={"running": False, "strategies": []})
    mock_web_ctx.strategy_schedulers = {"domestic": mock_web_ctx.scheduler, "overseas_us": None}
    _attach_overseas_task(mock_web_ctx)

    overseas = web_client.get("/api/scheduler/status?market=overseas_us").json()
    assert [task["name"] for task in overseas["market_tasks"]] == ["overseas_intraday"]

    domestic = web_client.get("/api/scheduler/status?market=domestic").json()
    assert domestic["market_tasks"] == []


@pytest.mark.asyncio
async def test_overseas_scheduler_status_explains_task_only_surface(web_client, mock_web_ctx):
    """미국장 스케줄러는 StrategyScheduler가 없어도 태스크 기반 표면임을 명시한다."""
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={"running": False, "strategies": []})
    mock_web_ctx.strategy_schedulers = {"domestic": mock_web_ctx.scheduler, "overseas_us": None}
    _attach_overseas_task(mock_web_ctx)

    data = web_client.get("/api/scheduler/status?market=overseas_us").json()

    assert data["market"] == "overseas_us"
    assert data["scheduler_kind"] == "market_tasks"
    assert data["can_control_scheduler"] is False
    assert "백그라운드 전략" in data["status_note"]
    assert "실주문 자동매매는 잠금" in data["status_note"]


@pytest.mark.asyncio
async def test_overseas_scheduler_status_exposes_entry_gate_conditions(web_client, mock_web_ctx):
    from services.market_regime_service import RegimeSnapshot
    from services.us_market_regime_service import USMarketRegimeConfig

    mock_web_ctx.scheduler.get_status = MagicMock(return_value={"running": False, "strategies": []})
    mock_web_ctx.strategy_schedulers = {"domestic": mock_web_ctx.scheduler, "overseas_us": None}
    mock_web_ctx.us_market_regime_service._cfg = USMarketRegimeConfig()
    mock_web_ctx.us_market_regime_service.classify = AsyncMock(return_value=RegimeSnapshot(
        market="US", trend_status="weak_trend", regime_label="bear",
        snapshot_date="20261202", is_rising=False, net_change_pct=-0.81,
        max_daily_drop_pct=-0.48, data_date="20261201", current_close=670.01,
        fail_detail="MA trend weak", recovery_earliest_days=1,
        next_close_floor=619.15, next_bull_close=None,
    ))

    data = web_client.get("/api/scheduler/status?market=overseas_us").json()

    gate = data["us_entry_gate"]
    assert gate["entry_allowed"] is False
    assert gate["data_date"] == "20261201"
    assert gate["fail_detail"] == "MA trend weak"
    assert gate["next_bull_close"] is None
    assert gate["next_close_floor"] == 619.15
    assert gate["recovery_earliest_days"] == 1
    assert gate["ma_period"] == 20
    assert gate["rising_days"] == 3
    assert gate["min_net_change_pct"] == -0.10
    assert gate["hard_decline_pct"] == -0.50
    assert gate["recovery_close_buffer_pct"] == 3.00


def test_overseas_scheduler_status_exposes_fx_health_without_query(web_client, mock_web_ctx):
    fx_status = {"state": "unavailable", "rate": None, "source": None,
                 "age_seconds": None, "last_error": "USD 환율 누락"}
    mock_web_ctx.overseas_fx_service = MagicMock()
    mock_web_ctx.overseas_fx_service.get_status.return_value = fx_status

    data = web_client.get("/api/scheduler/status?market=overseas_us").json()

    assert data["us_fx"] == fx_status
    mock_web_ctx.overseas_fx_service.get_status.assert_called_once()
    mock_web_ctx.overseas_fx_service.get_rate.assert_not_called()


@pytest.mark.asyncio
async def test_scheduler_status_without_market_keeps_all_market_tasks(web_client, mock_web_ctx):
    """market 미지정 호출은 기존처럼 전체 시장 태스크를 반환한다."""
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={"running": False, "strategies": []})
    mock_web_ctx.strategy_schedulers = {"domestic": mock_web_ctx.scheduler, "overseas_us": None}
    _attach_overseas_task(mock_web_ctx)

    data = web_client.get("/api/scheduler/status").json()
    assert [task["name"] for task in data["market_tasks"]] == ["overseas_intraday"]


@pytest.mark.asyncio
async def test_scheduler_start_stop_uses_requested_market(web_client, mock_web_ctx):
    """전체 시작/정지도 market 쿼리로 시장별 스케줄러를 제어한다."""
    overseas_scheduler = MagicMock()
    overseas_scheduler.start = AsyncMock()
    overseas_scheduler.stop = AsyncMock()
    mock_web_ctx.strategy_schedulers = {
        "domestic": mock_web_ctx.scheduler,
        "overseas_us": overseas_scheduler,
    }

    assert web_client.post("/api/scheduler/start?market=overseas_us").status_code == 200
    overseas_scheduler.start.assert_awaited_once()
    mock_web_ctx.scheduler.start.assert_not_awaited()

    assert web_client.post("/api/scheduler/stop?market=overseas_us").status_code == 200
    overseas_scheduler.stop.assert_awaited_once()
    mock_web_ctx.scheduler.stop.assert_not_awaited()


class _IdleButArmedTask:
    task_name = "overseas_intraday"

    def __init__(self, armed=True):
        from interfaces.schedulable_task import TaskPriority, TaskState
        self.priority = TaskPriority.NORMAL
        self.state = TaskState.IDLE
        self._armed = armed

    def get_progress(self):
        return {"running": False, "armed": self._armed, "watch_count": 0,
                "phase": "closed", "phase_detail": "주말 — 미국장 휴장입니다."}


@pytest.mark.asyncio
async def test_market_task_status_exposes_armed_flag(web_client, mock_web_ctx):
    """폴링 사이의 idle 과 아예 기동되지 않은 상태를 화면이 구분할 수 있어야 한다."""
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={"running": False, "strategies": []})
    mock_web_ctx.strategy_schedulers = {"domestic": mock_web_ctx.scheduler, "overseas_us": None}
    mock_web_ctx.background_scheduler = MagicMock()
    mock_web_ctx.background_scheduler.get_task.side_effect = (
        lambda name: _IdleButArmedTask() if name == "overseas_intraday" else None
    )
    mock_web_ctx.enabled_market_modes = ["domestic", "overseas_us"]

    data = web_client.get("/api/scheduler/status?market=overseas_us").json()

    task = data["market_tasks"][0]
    assert task["running"] is False
    assert task["armed"] is True
    assert task["progress"]["phase_detail"] == "주말 — 미국장 휴장입니다."


@pytest.mark.asyncio
async def test_market_task_status_marks_unstarted_task_as_not_armed(web_client, mock_web_ctx):
    mock_web_ctx.scheduler.get_status = MagicMock(return_value={"running": False, "strategies": []})
    mock_web_ctx.strategy_schedulers = {"domestic": mock_web_ctx.scheduler, "overseas_us": None}
    mock_web_ctx.background_scheduler = MagicMock()
    mock_web_ctx.background_scheduler.get_task.side_effect = (
        lambda name: _IdleButArmedTask(armed=False) if name == "overseas_intraday" else None
    )
    mock_web_ctx.enabled_market_modes = ["domestic", "overseas_us"]

    data = web_client.get("/api/scheduler/status?market=overseas_us").json()

    assert data["market_tasks"][0]["armed"] is False
