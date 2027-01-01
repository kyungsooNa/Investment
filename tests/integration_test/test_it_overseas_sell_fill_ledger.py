"""주문 서비스 → 영속 대기 매도 → 브로커 체결 대사 → USD 원장 통합 계약."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from common.overseas_types import OverseasExchange, OverseasOrderReport
from common.types import ErrorCode, ResCommonResponse
from repositories.overseas_trade_repository import OverseasTradeRepository
from services.overseas_fill_reconcile_service import OverseasFillReconcileService
from services.overseas_order_execution_service import OverseasOrderExecutionService

STRATEGY = "test_overseas"


def _ok(data):
    return ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=data)


@pytest.fixture
def setup(tmp_path):
    path = str(tmp_path / "overseas.db")
    repo = OverseasTradeRepository(db_path=path)
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 3, source=STRATEGY, order_no="B1")
    broker = SimpleNamespace(place_overseas_limit_order=AsyncMock(return_value=_ok(
        OverseasOrderReport(symbol="AAPL", exchange=OverseasExchange.NASD, side="sell",
                            qty=3, limit_price="110", broker_order_no="0001234")
    )))
    orders = OverseasOrderExecutionService(
        broker, trade_repository=repo, paper_account_orders=True,
        is_paper_trading_provider=lambda: True,
    )
    query = SimpleNamespace(get_overseas_order_history=AsyncMock())
    return SimpleNamespace(repo=repo, path=path, orders=orders, query=query)


async def _accept(s):
    return await s.orders.place_exit(
        code="AAPL", qty=3, limit_price=110,
        signal={"strategy": STRATEGY, "date": "20261230"}, reason="stop",
    )


async def _reconcile(s, qty, price, *, apply=True):
    rows = [
        {"odno": "B1", "ft_ccld_qty": "3", "ft_ccld_unpr3": "100"},
        {"odno": "1234", "ft_ccld_qty": qty, "ft_ccld_unpr3": price},
    ]
    s.query.get_overseas_order_history.return_value = _ok({"output": rows})
    return await OverseasFillReconcileService(
        trade_repository=s.repo, stock_query_service=s.query,
    ).reconcile(start_date="20261231", end_date="20261231", apply=apply)


async def test_acceptance_does_not_realize_a_broker_sell(setup):
    s = setup
    await _accept(s)
    assert s.repo.get_summary()["sold_trades"] == 0
    assert s.repo.get_holds()[0]["qty"] == 3
    pending = s.repo.get_pending_sell_orders()
    assert len(pending) == 1
    assert pending[0]["order_no"] == "0001234"


async def test_unfilled_and_unknown_sells_keep_original_holding(setup):
    s = setup
    await _accept(s)
    for qty in ["0", "", "N/A", "-1", "1.5", "NaN"]:
        await _reconcile(s, qty, "109")
        assert s.repo.get_summary()["sold_trades"] == 0
        assert s.repo.get_holds()[0]["qty"] == 3


async def test_preview_does_not_apply_a_confirmed_sell(setup):
    s = setup
    await _accept(s)
    await _reconcile(s, "3", "109", apply=False)
    assert s.repo.get_summary()["sold_trades"] == 0


async def test_partial_fill_uses_actual_price_and_is_idempotent_after_restart(setup):
    s = setup
    await _accept(s)
    await _reconcile(s, "1", "108")
    assert s.repo.get_holds()[0]["qty"] == 2
    sold = [t for t in s.repo.get_all_trades() if t["status"] == "SOLD"]
    assert [(t["qty"], t["sell_price"]) for t in sold] == [(1, 108)]
    assert s.repo.get_entry_performance()["summary"]["closed_entries"] == 0
    assert s.repo.get_entry_performance()["summary"]["avg_net_profit"] is None
    s.repo._db.close()
    s.repo = OverseasTradeRepository(db_path=s.path)
    await _reconcile(s, "1", "108")
    assert s.repo.get_holds()[0]["qty"] == 2
    # 누적 평균 109로 3주 체결: 이전 1주의 단가도 같은 주문의 평균으로 정합성을 맞춘다.
    await _reconcile(s, "3", "109")
    assert s.repo.get_holds() == []
    sold = [t for t in s.repo.get_all_trades() if t["status"] == "SOLD"]
    assert sum(t["qty"] for t in sold) == 3
    assert sum(t["qty"] * t["sell_price"] for t in sold) == pytest.approx(327)
    assert all(t["return_rate"] == s.repo.calculate_return(100, 109) for t in sold)
    assert len({t["entry_id"] for t in sold}) == 1
    summary = s.repo.get_entry_performance()["summary"]
    assert summary["closed_entries"] == 1
    assert summary["net_profit"] == pytest.approx(25.4325)
    assert summary["avg_net_profit"] == pytest.approx(25.4325)
    assert summary["profit_factor"] is None
    assert s.repo.get_pending_sell_orders() == []


@pytest.mark.parametrize("price", [None, "", "NaN", "Infinity", "0", "-1", "bad"])
async def test_missing_fill_price_never_fabricates_realized_pnl(setup, price):
    s = setup
    await _accept(s)
    await _reconcile(s, "2", price)
    assert s.repo.get_summary()["sold_trades"] == 0
    assert s.repo.get_holds()[0]["qty"] == 3


async def test_sell_does_not_consume_another_strategy_or_exchange(setup):
    s = setup
    s.repo.log_buy("AAPL", OverseasExchange.NASD, 90, 2, source="manual")
    s.repo.log_buy("AAPL", OverseasExchange.NYSE, 80, 2, source=STRATEGY)
    await _accept(s)
    await _reconcile(s, "3", "109")
    assert sorted((t["source"], t["exchange"], t["qty"]) for t in s.repo.get_holds()) == [
        ("manual", "NASD", 2), (STRATEGY, "NYSE", 2),
    ]


async def test_regressing_or_excess_fill_quantity_never_consumes_more(setup):
    s = setup
    await _accept(s)
    await _reconcile(s, "1", "108")
    for qty in ["0", "4"]:
        await _reconcile(s, qty, "110")
        assert s.repo.get_holds()[0]["qty"] == 2


async def test_fill_without_enough_original_holdings_is_not_partly_applied(setup):
    s = setup
    await _accept(s)
    s.repo.log_sell("AAPL", 101, qty=2, source=STRATEGY)
    await _reconcile(s, "3", "109")
    assert s.repo.get_holds()[0]["qty"] == 1
    assert len(s.repo.get_pending_sell_orders()) == 1


async def test_reconcile_includes_pending_sell_order_date(setup):
    s = setup
    await _accept(s)
    await _reconcile(s, "0", "0")
    args = s.query.get_overseas_order_history.await_args.kwargs
    assert args["start_date"] <= "20261230"


async def test_would_be_sell_still_realizes_simulated_pnl(setup):
    s = setup
    orders = OverseasOrderExecutionService(None, trade_repository=s.repo)
    await orders.place_exit(code="AAPL", qty=3, limit_price=110, signal={"strategy": STRATEGY})
    assert s.repo.get_summary()["sold_trades"] == 1
    assert s.repo.get_pending_sell_orders() == []

async def test_duplicate_acceptance_creates_one_pending_order(setup):
    s = setup
    await _accept(s)
    await _accept(s)
    assert len(s.repo.get_pending_sell_orders()) == 1


async def test_same_fill_quantity_can_correct_the_confirmed_average_price(setup):
    s = setup
    await _accept(s)
    await _reconcile(s, "1", "108")
    await _reconcile(s, "1", "109")
    assert s.repo.get_holds()[0]["qty"] == 2
    sold = [t for t in s.repo.get_all_trades() if t["status"] == "SOLD"]
    assert len(sold) == 1 and sold[0]["sell_price"] == 109


async def test_pending_sell_cannot_consume_a_later_buy(setup):
    s = setup
    await _accept(s)
    s.repo.log_sell("AAPL", 101, source=STRATEGY)
    s.repo.log_buy("AAPL", OverseasExchange.NASD, 105, 3, source=STRATEGY)
    await _reconcile(s, "3", "109")
    assert s.repo.get_holds()[0]["qty"] == 3
    assert len(s.repo.get_pending_sell_orders()) == 1


async def test_fill_progress_and_sold_rows_rollback_together(setup):
    import sqlite3
    s = setup
    await _accept(s)
    with s.repo._db:
        s.repo._db.execute(
            "CREATE TRIGGER fail_progress BEFORE UPDATE ON overseas_pending_sells "
            "BEGIN SELECT RAISE(ABORT, 'write failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        await _reconcile(s, "1", "109")
    assert s.repo.get_holds()[0]["qty"] == 3
    assert s.repo.get_summary()["sold_trades"] == 0
    assert s.repo.get_pending_sell_orders()[0]["filled_qty"] == 0


@pytest.mark.parametrize("order_no, qty", [("", 3), ("S1", 0)])
def test_invalid_pending_order_is_rejected(setup, order_no, qty):
    with pytest.raises(ValueError):
        setup.repo.record_pending_sell("AAPL", OverseasExchange.NASD, qty, order_no)


@pytest.mark.parametrize("price", [float("nan"), float("inf"), -1])
async def test_repository_rejects_invalid_price_without_losing_hold(setup, price):
    await _accept(setup)
    order_id = setup.repo.get_pending_sell_orders()[0]["id"]
    assert setup.repo.apply_sell_fill(order_id, 1, price) is False
    assert setup.repo.get_holds()[0]["qty"] == 3


def test_repository_does_not_apply_an_unknown_sell_order(setup):
    assert setup.repo.apply_sell_fill(999, 1, 109) is False


async def test_missing_broker_order_number_does_not_simulate_a_fill(setup):
    s = setup
    s.orders._broker.place_overseas_limit_order.return_value.data.broker_order_no = ""
    await _accept(s)
    assert s.repo.get_summary()["sold_trades"] == 0

@pytest.mark.parametrize("filled_qty, price", [("0", None), ("1", "108")])
async def test_cancel_is_settled_only_after_confirmed_final_fill(setup, filled_qty, price):
    s = setup
    await _accept(s)
    await s.repo.mark_sell_canceled_async("AAPL", OverseasExchange.NASD, "1234", 3)
    assert len(s.repo.get_pending_sell_orders()) == 1
    await _reconcile(s, filled_qty, price)
    assert s.repo.get_holds()[0]["qty"] == 3 - int(filled_qty)
    assert s.repo.get_pending_sell_orders() == []


async def test_unknown_fill_after_cancel_keeps_pending_record(setup):
    await _accept(setup)
    setup.repo.mark_sell_canceled("AAPL", OverseasExchange.NASD, "1234", 3)
    await _reconcile(setup, "", None)
    assert len(setup.repo.get_pending_sell_orders()) == 1

async def test_padded_duplicate_order_cannot_realize_the_same_fill_twice(setup):
    s = setup
    await _accept(s)
    s.repo.record_pending_sell(
        "AAPL", OverseasExchange.NASD, 3, "1234",
        order_date="20261230", source=STRATEGY,
    )
    assert len(s.repo.get_pending_sell_orders()) == 1
    await _reconcile(s, "1", "108")
    assert s.repo.get_holds()[0]["qty"] == 2

async def test_partial_cancel_keeps_the_uncanceled_order_open(setup):
    s = setup
    await _accept(s)
    s.repo.mark_sell_canceled("AAPL", OverseasExchange.NASD, "1234", 1)
    await _reconcile(s, "0", None)
    assert len(s.repo.get_pending_sell_orders()) == 1
    await _reconcile(s, "2", "108")
    assert s.repo.get_holds()[0]["qty"] == 1
    assert s.repo.get_pending_sell_orders() == []
