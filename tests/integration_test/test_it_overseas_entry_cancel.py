"""매수 취소 중 추가 체결 → 전략 청산 → 실제 체결 대사 원장 통합 계약."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from common.overseas_types import OverseasExchange, OverseasOrderReport
from common.types import ErrorCode, ResCommonResponse
from repositories.overseas_trade_repository import OverseasTradeRepository
from services.overseas_fill_reconcile_service import OverseasFillReconcileService
from services.overseas_intraday_vbo_service import OverseasIntradayVBOService
from services.overseas_order_execution_service import OverseasOrderExecutionService


def _ok(data=None):
    return ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=data)


def _history(buy_qty, sell_qty=None):
    rows = [{"odno": "B1", "ft_ccld_qty": str(buy_qty), "ft_ccld_unpr3": "106"}]
    if sell_qty is not None:
        rows.append({"odno": "S1", "ft_ccld_qty": str(sell_qty), "ft_ccld_unpr3": "102"})
    return _ok({"output": rows})


@pytest.mark.parametrize("initial_fill", [0, 1])
async def test_cancel_race_closes_all_confirmed_shares_without_a_ghost_position(tmp_path, initial_fill):
    repo = OverseasTradeRepository(db_path=str(tmp_path / "overseas.db"))
    broker = SimpleNamespace(
        place_overseas_limit_order=AsyncMock(side_effect=[
            _ok(OverseasOrderReport(symbol="AAA", exchange=OverseasExchange.NASD, side="buy",
                                   qty=3, limit_price="106", broker_order_no="B1")),
            _ok(OverseasOrderReport(symbol="AAA", exchange=OverseasExchange.NASD, side="sell",
                                   qty=2, limit_price="102", broker_order_no="S1")),
        ]),
        cancel_overseas_order=AsyncMock(return_value=_ok()),
        inquire_overseas_ccnl=AsyncMock(side_effect=[
            _history(initial_fill), _history(initial_fill), _history(2),
        ]),
    )
    orders = OverseasOrderExecutionService(
        broker, trade_repository=repo, paper_account_orders=True,
        is_paper_trading_provider=lambda: True,
    )
    candidate_service = SimpleNamespace(get_candidates=AsyncMock(return_value=[{"code": "AAA"}]))
    query = SimpleNamespace(get_recent_daily_ohlcv=AsyncMock(return_value=_ok([
        {"date": "20260511", "open": 100, "high": 110, "low": 100, "close": 105, "volume": 1000},
        {"date": "20260512", "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000},
    ])))
    strategy = OverseasIntradayVBOService(
        candidate_service, query, orders,
        position_sizing_service=SimpleNamespace(size=lambda **kw: {"qty": 3}),
        logger=MagicMock(), k_value=0.5, stop_loss_pct=-3,
    )
    await strategy.prepare_session("20260512")
    await strategy.on_price("AAA", 106)

    action = await strategy.on_price("AAA", 102)

    assert action["exit_reason"] == "stop"
    assert broker.place_overseas_limit_order.await_args.kwargs["qty"] == 2
    broker.cancel_overseas_order.assert_awaited_once()
    assert strategy.get_state()["positions"]["AAA"]["pending_exit"]["qty"] == 2

    broker.inquire_overseas_ccnl.side_effect = None
    broker.inquire_overseas_ccnl.return_value = _history(2, 2)
    await strategy.on_price("AAA", 101)
    assert strategy.get_state()["positions"] == {}
    assert broker.place_overseas_limit_order.await_count == 2

    fill_query = SimpleNamespace(get_overseas_order_history=AsyncMock(return_value=_history(2, 2)))
    await OverseasFillReconcileService(trade_repository=repo, stock_query_service=fill_query).reconcile(
        start_date="20260512", end_date="20260512", apply=True,
    )
    assert repo.get_holds() == []
    assert repo.get_pending_sell_orders() == []
    performance = repo.get_entry_performance()
    assert performance["closed_entries"][0]["qty"] == 2
    assert performance["summary"]["closed_entries"] == 1
    assert performance["summary"]["net_profit"] == pytest.approx(-9.04)
