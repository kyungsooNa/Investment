"""청산 경로 안전성: 강제청산 실패 재시도, 매도 실패 시 상태 복원, Kill Switch 중 손절."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from common.types import ErrorCode, ResCommonResponse, TradeSignal
from interfaces.live_strategy import LiveStrategy
from scheduler.strategy_scheduler import StrategyScheduler, StrategySchedulerConfig
from scheduler.strategy_scheduler_store import StrategySchedulerStore

NAME = "S"
OK = ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="OK")
BLOCKED = ResCommonResponse(rt_cd=ErrorCode.RISK_GATE_BLOCKED.value, msg1="차단")


class _Strategy(LiveStrategy):
    name = NAME
    strategy_id = NAME
    display_name = NAME

    def __init__(self, exits=None):
        self._position_state = {}
        self._exits = exits or (lambda: [])
        self.exit_calls = 0
        self.scan_calls = 0

    async def scan(self):
        self.scan_calls += 1
        return []

    async def check_exits(self, holdings):
        self.exit_calls += 1
        return self._exits()


def _hold(code, qty=10):
    return {"code": code, "name": code, "qty": qty, "buy_price": 10_000}


def _make(strategy, *, now, holds, force=False, kill_switch=None):
    broker = MagicMock()
    broker.get_account_balance = AsyncMock(side_effect=lambda: ResCommonResponse(
        rt_cd="0", msg1="", data={"output1": [{"pdno": h["code"], "hldg_qty": h["qty"]} for h in holds]}))
    broker.inquire_unfilled_orders = AsyncMock(
        return_value=ResCommonResponse(rt_cd="0", msg1="", data={"output": []}))
    broker.get_asking_price = AsyncMock(return_value=None)
    oes = MagicMock(broker_api_wrapper=broker)
    oes.handle_place_sell_order = AsyncMock(return_value=OK)
    oes.poll_active_orders_once = AsyncMock(return_value=0)
    oes.check_stuck_orders_once = AsyncMock(return_value=0)
    oes.get_active_order_poll_interval_sec = MagicMock(return_value=None)
    oes.get_order_context = MagicMock(return_value=None)
    vts = MagicMock()
    vts.get_holds_by_strategy.side_effect = lambda _name: list(holds)
    sqs = MagicMock()
    sqs.get_current_price = AsyncMock(return_value=None)
    clock = MagicMock()
    clock.now = now
    clock.get_current_kst_time.side_effect = lambda: clock.now
    clock.get_market_open_time.return_value = now.replace(hour=9, minute=0, second=0)
    clock.get_market_close_time.return_value = now.replace(hour=15, minute=40, second=0)
    calendar = AsyncMock()
    calendar.is_market_open_now.return_value = True
    store = MagicMock(spec=StrategySchedulerStore)
    store.load_signal_history.return_value = []
    scheduler = StrategyScheduler(
        virtual_trade_service=vts, order_execution_service=oes, stock_query_service=sqs,
        stock_code_repository=MagicMock(get_name_by_code=lambda _code: "종목"), market_clock=clock, market_calendar_service=calendar,
        logger=MagicMock(), dry_run=False, store=store, kill_switch_service=kill_switch,
    )
    scheduler._reconciled_dates.add(now.strftime("%Y-%m-%d"))
    scheduler.register(StrategySchedulerConfig(strategy=strategy, force_exit_on_close=force))
    return scheduler, oes, broker, clock


async def _tick(scheduler):
    """메인 루프 1회 실행."""
    async def _stop(_sec):
        scheduler._running = False

    scheduler._running = True
    scheduler._stop_event.clear()
    original = asyncio.sleep
    asyncio.sleep = _stop
    try:
        await scheduler._loop()
    finally:
        asyncio.sleep = original


def _sold_codes(oes):
    return [c.args[0] for c in oes.handle_place_sell_order.await_args_list]


FINAL = datetime(2026, 12, 22, 15, 15, 30)


async def test_final_force_exit_retries_only_failed_codes_after_interval():
    holds = [_hold("000001"), _hold("000002")]
    scheduler, oes, _, clock = _make(_Strategy(), now=FINAL, holds=holds, force=True)
    oes.handle_place_sell_order.side_effect = lambda code, *a, **k: BLOCKED if code == "000002" else OK

    await _tick(scheduler)
    assert _sold_codes(oes) == ["000001", "000002"]

    await _tick(scheduler)  # 간격 전에는 재시도하지 않는다
    assert len(_sold_codes(oes)) == 2

    clock.now += timedelta(seconds=StrategyScheduler.FORCE_EXIT_RETRY_INTERVAL_SEC)
    oes.handle_place_sell_order.side_effect = None
    await _tick(scheduler)
    assert _sold_codes(oes) == ["000001", "000002", "000002"]

    clock.now += timedelta(seconds=StrategyScheduler.FORCE_EXIT_RETRY_INTERVAL_SEC)
    await _tick(scheduler)
    assert len(_sold_codes(oes)) == 3


async def test_force_exit_retry_skips_while_unfilled_sell_exists_or_lookup_fails():
    scheduler, oes, broker, clock = _make(_Strategy(), now=FINAL, holds=[_hold("000001")], force=True)
    oes.handle_place_sell_order.return_value = BLOCKED
    await _tick(scheduler)
    assert len(_sold_codes(oes)) == 1

    for response in (
        ResCommonResponse(rt_cd="1", msg1="fail", data=None),
        ResCommonResponse(rt_cd="0", msg1="", data={"output": [{"pdno": "000001", "sll_buy_dvsn_cd": "01"}]}),
    ):
        broker.inquire_unfilled_orders.return_value = response
        clock.now += timedelta(seconds=StrategyScheduler.FORCE_EXIT_RETRY_INTERVAL_SEC)
        await _tick(scheduler)
        assert len(_sold_codes(oes)) == 1

    broker.inquire_unfilled_orders.return_value = ResCommonResponse(rt_cd="0", msg1="", data={"output": []})
    clock.now += timedelta(seconds=StrategyScheduler.FORCE_EXIT_RETRY_INTERVAL_SEC)
    await _tick(scheduler)
    assert len(_sold_codes(oes)) == 2


async def test_force_exit_retry_requires_broker_balance():
    scheduler, oes, broker, clock = _make(_Strategy(), now=FINAL, holds=[_hold("000001")], force=True)
    oes.handle_place_sell_order.return_value = BLOCKED
    await _tick(scheduler)
    broker.get_account_balance.side_effect = None
    broker.get_account_balance.return_value = ResCommonResponse(rt_cd="1", msg1="fail", data=None)

    clock.now += timedelta(seconds=StrategyScheduler.FORCE_EXIT_RETRY_INTERVAL_SEC)
    await _tick(scheduler)

    assert len(_sold_codes(oes)) == 1


async def test_force_exit_retry_stops_at_order_cutoff():
    scheduler, oes, _, clock = _make(_Strategy(), now=FINAL, holds=[_hold("000001")], force=True)
    oes.handle_place_sell_order.return_value = BLOCKED
    await _tick(scheduler)
    clock.now = FINAL.replace(minute=20, second=0)
    await _tick(scheduler)
    assert len(_sold_codes(oes)) == 1


async def test_force_exit_run_exception_is_retried():
    scheduler, oes, _, clock = _make(_Strategy(), now=FINAL, holds=[_hold("000001")], force=True)
    original = scheduler._get_force_liquidation_holdings
    scheduler._get_force_liquidation_holdings = AsyncMock(side_effect=RuntimeError("db"))
    await _tick(scheduler)
    assert _sold_codes(oes) == []

    scheduler._get_force_liquidation_holdings = original
    clock.now += timedelta(seconds=StrategyScheduler.FORCE_EXIT_RETRY_INTERVAL_SEC)
    await _tick(scheduler)
    assert _sold_codes(oes) == ["000001"]


async def test_partial_tier_failure_is_left_to_final_tier():
    """중간 tier 를 재시도하면 이미 판 종목을 또 나눠 팔게 되므로 최종 tier 에 맡긴다."""
    now = FINAL.replace(minute=11)
    scheduler, oes, _, clock = _make(_Strategy(), now=now, holds=[_hold("000001")], force=True)
    oes.handle_place_sell_order.return_value = BLOCKED
    await _tick(scheduler)
    clock.now += timedelta(seconds=StrategyScheduler.FORCE_EXIT_RETRY_INTERVAL_SEC)
    await _tick(scheduler)
    assert len(_sold_codes(oes)) == 1

    clock.now = FINAL
    await _tick(scheduler)
    assert oes.handle_place_sell_order.await_args.args[2] == 10


def _exit_strategy():
    strategy = _Strategy()

    def _exits():
        strategy._position_state.pop("000001", None)
        return [TradeSignal(strategy_name=NAME, code="000001", name="A", action="SELL",
                            price=0, qty=10, reason="트레일링스탑")]

    strategy._exits = _exits
    strategy._position_state["000001"] = SimpleNamespace(peak_price=13_000)
    return strategy


@pytest.mark.parametrize("response", [
    BLOCKED,
    ResCommonResponse(rt_cd=ErrorCode.ORDER_DEFERRED.value, msg1="보류"),
])
async def test_failed_exit_restores_position_state(response):
    strategy = _exit_strategy()
    scheduler, oes, _, _ = _make(strategy, now=FINAL.replace(hour=11), holds=[_hold("000001")])
    oes.handle_place_sell_order.return_value = response

    await scheduler._run_strategy(scheduler._strategies[0], exits_only=True)

    assert strategy._position_state["000001"].peak_price == 13_000


async def test_accepted_exit_does_not_restore_position_state():
    strategy = _exit_strategy()
    scheduler, _, _, _ = _make(strategy, now=FINAL.replace(hour=11), holds=[_hold("000001")])

    await scheduler._run_strategy(scheduler._strategies[0], exits_only=True)

    assert "000001" not in strategy._position_state


@pytest.mark.parametrize("holds, exit_calls", [([_hold("000001")], 1), ([], 0)])
async def test_kill_switch_keeps_exit_checks_but_blocks_scan(holds, exit_calls):
    kill_switch = MagicMock(check_strategies_allowed=AsyncMock(return_value=(False, "일손실")))
    strategy = _Strategy()
    scheduler, _, _, _ = _make(strategy, now=FINAL.replace(hour=11), holds=holds, kill_switch=kill_switch)

    await _tick(scheduler)

    assert strategy.exit_calls == exit_calls
    assert strategy.scan_calls == 0


async def test_circuit_breaker_retry_leftover_is_rechecked_after_final_tier():
    """중간 tier 수량으로 예약된 재시도가 끝나도 최종 tier 잔량을 다시 확인한다."""
    scheduler, oes, _, clock = _make(_Strategy(), now=FINAL, holds=[_hold("000001")], force=True)
    clock.async_sleep = AsyncMock()
    scheduler._running = True
    scheduler._force_exit_progress[NAME] = 1.0
    scheduler._sync_force_exit_done_date(FINAL)
    scheduler._force_exit_progress[NAME] = 1.0
    signal = TradeSignal(strategy_name=NAME, code="000001", name="A", action="SELL",
                         price=0, qty=5, reason="전략 종료 강제 청산 (시장가)")

    await scheduler._retry_force_exit_after_circuit_breaker("k", signal, 1)
    assert oes.handle_place_sell_order.await_args.args[2] == 5

    clock.now += timedelta(seconds=StrategyScheduler.FORCE_EXIT_RETRY_INTERVAL_SEC)
    await _tick(scheduler)
    assert oes.handle_place_sell_order.await_args.args[2] == 10
