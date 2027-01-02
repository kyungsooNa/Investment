"""정규장·조기폐장 마감 직전 재기동 시 저장된 보유를 복원해 청산한다."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytz

from common.types import ErrorCode, ResCommonResponse
from repositories.overseas_trade_repository import OverseasTradeRepository
from services.overseas_intraday_vbo_service import OverseasIntradayVBOService
from services.overseas_order_execution_service import OverseasOrderExecutionService
from task.background.intraday.overseas_intraday_task import OverseasIntradayTask


def _strategy(orders, state_file):
    candidates = SimpleNamespace(get_candidates=AsyncMock(return_value=[{"code": "AAA"}]))
    query = SimpleNamespace(get_recent_daily_ohlcv=AsyncMock(return_value=ResCommonResponse(
        rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=[
            {"date": "20260511", "open": 100, "high": 110, "low": 100, "close": 105},
            {"date": "20260512", "open": 100, "high": 101, "low": 99, "close": 100},
        ],
    )))
    return OverseasIntradayVBOService(
        candidates, query, orders, logger=MagicMock(),
        state_file=str(state_file), k_value=0.5,
    )


@pytest.mark.parametrize("close_time, hour", [("16:00", 15), ("13:00", 12)])
async def test_restart_in_eod_window_restores_positions_without_candidate_io(tmp_path, close_time, hour):
    repo = OverseasTradeRepository(db_path=str(tmp_path / "overseas.db"))
    orders = OverseasOrderExecutionService(None, trade_repository=repo)
    state_file = tmp_path / "vbo.json"
    first = _strategy(orders, state_file)
    await first.prepare_session("20260512")
    await first.on_price("AAA", 106)
    await first.flush_state()
    assert len(repo.get_holds()) == 1

    restored = _strategy(orders, state_file)
    restored._candidate_service.get_candidates.side_effect = AssertionError("EOD candidate I/O")
    now = pytz.timezone("America/New_York").localize(datetime(2026, 5, 12, hour, 55))
    clock = SimpleNamespace(
        get_current_kst_time=lambda: now,
        get_current_kst_date_str=lambda: "20260512",
        get_market_open_time=lambda current: now.replace(hour=9, minute=30),
        is_market_operating_hours=lambda current: True,
    )
    calendar = SimpleNamespace(
        is_trading_day=lambda day: True, get_close_time_str=lambda day: close_time,
    )
    task = OverseasIntradayTask(
        strategy_services=[restored], broker=MagicMock(), market_clock=clock,
        us_market_calendar_service=calendar, logger=MagicMock(),
    )

    await task._tick()
    await restored.flush_state()

    assert repo.get_holds() == []
    assert repo.get_entry_performance()["summary"]["closed_entries"] == 1
    assert restored.get_state()["positions"] == {}
    restored._candidate_service.get_candidates.assert_not_awaited()
