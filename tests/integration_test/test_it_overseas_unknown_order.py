"""브로커 성공 응답의 주문번호 누락은 시뮬레이션 체결로 취급하지 않는다."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from common.overseas_types import OverseasExchange, OverseasOrderReport
from common.types import ErrorCode, ResCommonResponse
from repositories.overseas_trade_repository import OverseasTradeRepository
from services.overseas_intraday_vbo_service import OverseasIntradayVBOService
from services.overseas_order_execution_service import OverseasOrderExecutionService


def _ok(data):
    return ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=data)


def _strategy(orders, state):
    candidates = SimpleNamespace(get_candidates=AsyncMock(return_value=[{"code": "AAA"}]))
    query = SimpleNamespace(get_recent_daily_ohlcv=AsyncMock(return_value=_ok([
        {"date": "20260511", "open": 100, "high": 110, "low": 100, "close": 105},
        {"date": "20260512", "open": 100, "high": 101, "low": 99, "close": 100},
    ])))
    return OverseasIntradayVBOService(
        candidates, query, orders, logger=MagicMock(), state_file=str(state), k_value=0.5,
    )


@pytest.mark.parametrize("unknown_side", ["buy", "sell"])
async def test_unknown_order_is_preserved_in_strategy_and_ledger_after_restart(tmp_path, unknown_side):
    repo = OverseasTradeRepository(db_path=str(tmp_path / "ledger.db"))
    reports = [
        _ok(OverseasOrderReport(symbol="AAA", exchange=OverseasExchange.NASD, side="buy",
                               qty=1, limit_price="106", broker_order_no="" if unknown_side == "buy" else "B1")),
        _ok(OverseasOrderReport(symbol="AAA", exchange=OverseasExchange.NASD, side="sell",
                               qty=1, limit_price="102", broker_order_no="")),
    ]
    broker = SimpleNamespace(
        place_overseas_limit_order=AsyncMock(side_effect=reports),
        cancel_overseas_order=AsyncMock(),
        inquire_overseas_ccnl=AsyncMock(return_value=_ok({"output": [{"odno": "B1", "ft_ccld_qty": "1"}]})),
    )
    orders = OverseasOrderExecutionService(
        broker, trade_repository=repo, paper_account_orders=True,
        is_paper_trading_provider=lambda: True,
    )
    state = tmp_path / "state.json"
    first = _strategy(orders, state)
    await first.prepare_session("20260512")
    await first.on_price("AAA", 106)
    await first.on_price("AAA", 102)
    assert "AAA" in first.get_state()["positions"]
    await first.flush_state()
    prior_orders = broker.place_overseas_limit_order.await_count
    prior_lookups = broker.inquire_overseas_ccnl.await_count

    restarted = _strategy(orders, state)
    await restarted.prepare_session("20260513")
    await restarted.on_price("AAA", 101)
    await restarted.close_all(reason="eod")

    assert "AAA" in restarted.get_state()["positions"]
    assert broker.place_overseas_limit_order.await_count == prior_orders
    assert broker.inquire_overseas_ccnl.await_count == prior_lookups
    broker.cancel_overseas_order.assert_not_awaited()
    assert len(repo.get_holds()) == 1
    assert repo.get_entry_performance()["summary"]["closed_entries"] == 0
