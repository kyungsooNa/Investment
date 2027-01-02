"""해외 장중 전략 — 청산 주문 '접수 ≠ 체결' 처리 테스트.

모의계좌 실주문에서 매도 지정가 접수를 체결로 보고 보유를 지우면, 급락 구간처럼
지정가가 체결되지 않을 때 계좌엔 주식이 남는데 전략은 잊는다(손절 없는 방치).
브로커 주문번호가 있는 청산은 `pending_exit` 로 두고 다음 틱에 체결내역으로 확인한다.
미완이면 잔량을 취소하고 새 폴링가로 다시 청산한다. 조회 실패·주문번호 누락은 보류한다.
"""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from common.overseas_types import OverseasExchange, OverseasOrderReport
from common.types import ErrorCode, ResCommonResponse
from services.overseas_intraday_vbo_service import OverseasIntradayVBOService


def _bar(d, o, h, l, c, v=1000):
    return {"date": d, "open": o, "high": h, "low": l, "close": c, "volume": v}


def _ok(data=None):
    return ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=data)


def _fail():
    return ResCommonResponse(rt_cd=ErrorCode.API_ERROR.value, msg1="rejected", data=None)


def _sell_report(order_no="S1", qty=3, limit="102.00"):
    return OverseasOrderReport(
        symbol="AAA", exchange=OverseasExchange.NASD, side="sell",
        qty=qty, limit_price=limit, broker_order_no=order_no,
    )


def _svc(state_file=None, *, qty=3):
    candidate_service = MagicMock()
    candidate_service.get_candidates = AsyncMock(return_value=[{"code": "AAA", "name": "Aaa"}])
    sqs = MagicMock()
    sqs.get_recent_daily_ohlcv = AsyncMock(return_value=_ok([
        _bar("20260511", 100, 110, 100, 105), _bar("20260512", 100, 101, 99, 100),
    ]))
    orders = MagicMock()
    # 진입은 would-be(주문번호 없음) — 청산 경로만 본다.
    orders.place_entry = AsyncMock(return_value=_ok({"would_be": True}))
    orders.place_exit = AsyncMock(return_value=_ok(_sell_report(qty=qty)))
    orders.get_order_filled_qty = AsyncMock(return_value=0)
    orders.cancel_order = AsyncMock(return_value=_ok())
    sizing = MagicMock()
    sizing.size = MagicMock(return_value={"qty": qty})
    svc = OverseasIntradayVBOService(
        candidate_service=candidate_service,
        stock_query_service=sqs,
        order_execution_service=orders,
        position_sizing_service=sizing,
        logger=MagicMock(),
        k_value=0.5,
        stop_loss_pct=-3.0,
        state_file=str(state_file) if state_file else None,
    )
    return SimpleNamespace(service=svc, orders=orders)


async def _stopped_out(state_file=None):
    """진입 후 손절 → 매도 접수까지 진행한 상태."""
    s = _svc(state_file)
    await s.service.prepare_session("20260512")
    await s.service.on_price("AAA", 106.0)
    action = await s.service.on_price("AAA", 102.0)
    assert action["action"] == "SELL"
    return s


def _held(s):
    return s.service.get_state()["positions"].get("AAA")


@pytest.mark.asyncio
async def test_accepted_broker_exit_keeps_position_pending_until_filled():
    s = await _stopped_out()

    held = _held(s)
    assert held is not None
    assert held["pending_exit"]["order_no"] == "S1"
    assert held["pending_exit"]["reason"] == "stop"


@pytest.mark.asyncio
async def test_would_be_exit_removes_position_immediately():
    s = _svc()
    s.orders.place_exit = AsyncMock(return_value=_ok({"would_be": True}))
    await s.service.prepare_session("20260512")
    await s.service.on_price("AAA", 106.0)

    await s.service.on_price("AAA", 102.0)

    assert _held(s) is None
    s.orders.get_order_filled_qty.assert_not_awaited()


@pytest.mark.asyncio
async def test_pending_exit_does_not_send_another_sell_while_waiting():
    s = await _stopped_out()
    s.orders.cancel_order = AsyncMock(return_value=_fail())  # 취소 거부 = 그 사이 체결됐을 수 있음

    assert await s.service.on_price("AAA", 101.0) is None

    assert s.orders.place_exit.await_count == 1
    assert _held(s)["pending_exit"]["order_no"] == "S1"


@pytest.mark.asyncio
async def test_filled_exit_removes_position_on_next_tick():
    s = await _stopped_out()
    s.orders.get_order_filled_qty = AsyncMock(return_value=3)

    assert await s.service.on_price("AAA", 101.0) is None

    assert _held(s) is None
    s.orders.cancel_order.assert_not_awaited()
    kwargs = s.orders.get_order_filled_qty.await_args.kwargs
    assert (kwargs["order_no"], kwargs["order_date"]) == ("S1", "20260512")


@pytest.mark.asyncio
async def test_unfilled_exit_is_canceled_and_resent_at_fresh_price():
    s = await _stopped_out()
    s.orders.place_exit = AsyncMock(return_value=_ok(_sell_report(order_no="S2", limit="99.00")))

    action = await s.service.on_price("AAA", 99.0)

    assert action["exit_reason"] == "stop"
    s.orders.cancel_order.assert_awaited_once()
    assert s.orders.cancel_order.await_args.kwargs["order_no"] == "S1"
    assert s.orders.cancel_order.await_args.kwargs["qty"] == 3
    assert s.orders.place_exit.await_args.kwargs["limit_price"] == pytest.approx(99.0)
    assert s.orders.place_exit.await_args.kwargs["qty"] == 3
    assert _held(s)["pending_exit"]["order_no"] == "S2"


@pytest.mark.asyncio
async def test_partially_filled_exit_resends_only_remaining_qty():
    s = await _stopped_out()
    s.orders.get_order_filled_qty = AsyncMock(return_value=1)

    await s.service.on_price("AAA", 99.0)

    assert s.orders.cancel_order.await_args.kwargs["qty"] == 2
    assert s.orders.place_exit.await_args.kwargs["qty"] == 2


@pytest.mark.asyncio
async def test_unknown_exit_fill_keeps_pending_position_without_reselling():
    """조회 실패는 대기 상태를 유지해 보유를 잊거나 중복 매도하지 않는다."""
    s = await _stopped_out()
    s.orders.get_order_filled_qty = AsyncMock(return_value=None)

    assert await s.service.on_price("AAA", 99.0) is None

    assert _held(s)["pending_exit"]["order_no"] == "S1"
    assert s.orders.place_exit.await_count == 1
    s.orders.cancel_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_eod_close_resolves_pending_exit_before_resending():
    s = await _stopped_out()

    actions = await s.service.close_all(reason="eod")

    s.orders.cancel_order.assert_awaited_once()
    assert actions[0]["exit_reason"] == "eod"
    assert s.orders.place_exit.await_count == 2


@pytest.mark.asyncio
async def test_expired_unfilled_exit_from_previous_day_is_reopened(tmp_path):
    """전일 매도 지정가는 마감에 만료된다 — 취소 없이 남은 수량을 다시 청산 대상으로 둔다."""
    state = tmp_path / "vbo.json"
    first = await _stopped_out(state)
    await first.service.flush_state()
    saved = json.loads(state.read_text(encoding="utf-8"))
    assert saved["positions"]["AAA"]["pending_exit"]["order_no"] == "S1"

    second = _svc(state)
    second.orders.get_order_filled_qty = AsyncMock(return_value=1)
    await second.service.prepare_session("20260513")
    action = await second.service.on_price("AAA", 98.0)

    second.orders.cancel_order.assert_not_awaited()
    assert action["exit_reason"] == "stop"
    assert second.orders.place_exit.await_args.kwargs["qty"] == 2


@pytest.mark.asyncio
async def test_mark_price_updates_held_price_used_by_eod_close():
    s = _svc()
    s.orders.place_exit = AsyncMock(return_value=_ok({"would_be": True}))
    await s.service.prepare_session("20260512")
    await s.service.on_price("AAA", 106.0)

    s.service.mark_price("AAA", 104.0)
    s.service.mark_price("ZZZ", 1.0)  # 미보유 종목은 무시
    await s.service.close_all(reason="eod")

    assert s.orders.place_exit.await_args.kwargs["limit_price"] == pytest.approx(104.0)

@pytest.mark.asyncio
async def test_fill_during_cancel_is_rechecked_before_resending():
    s = await _stopped_out()
    s.orders.get_order_filled_qty = AsyncMock(side_effect=[1, 3])
    await s.service.on_price("AAA", 99.0)
    assert _held(s) is None
    assert s.orders.place_exit.await_count == 1


@pytest.mark.asyncio
async def test_unknown_fill_after_cancel_waits_then_resends_confirmed_remainder():
    s = await _stopped_out()
    s.orders.get_order_filled_qty = AsyncMock(side_effect=[0, None, 1])
    await s.service.on_price("AAA", 99.0)
    assert _held(s)["pending_exit"]["canceled"] is True
    assert s.orders.place_exit.await_count == 1
    await s.service.on_price("AAA", 98.0)
    s.orders.cancel_order.assert_awaited_once()
    assert s.orders.place_exit.await_args.kwargs["qty"] == 2


@pytest.mark.parametrize("report", [None, {}, {"would_be": False}, _sell_report(order_no=""),
                                  _sell_report(order_no="   ")])
async def test_exit_without_order_number_keeps_position_without_duplicate_orders(report):
    s = _svc()
    s.orders.place_exit.return_value = _ok(report)
    await s.service.prepare_session("20260512")
    await s.service.on_price("AAA", 106.0)
    await s.service.on_price("AAA", 102.0)

    assert _held(s)["pending_exit"]["order_no"] == ""
    assert await s.service.on_price("AAA", 101.0) is None
    assert await s.service.close_all(reason="eod") == []
    assert s.orders.place_exit.await_count == 1
    s.orders.cancel_order.assert_not_awaited()
    s.orders.get_order_filled_qty.assert_not_awaited()


async def test_exit_without_order_number_stays_pending_after_restart(tmp_path):
    state = tmp_path / "vbo.json"
    first = _svc(state)
    first.orders.place_exit.return_value = _ok(_sell_report(order_no=""))
    await first.service.prepare_session("20260512")
    await first.service.on_price("AAA", 106.0)
    await first.service.on_price("AAA", 102.0)
    await first.service.flush_state()

    second = _svc(state)
    await second.service.prepare_session("20260513")
    assert await second.service.on_price("AAA", 101.0) is None
    assert _held(second)["pending_exit"]["order_no"] == ""
    second.orders.place_exit.assert_not_awaited()


async def test_explicit_would_be_report_can_close_without_order_number():
    s = _svc()
    report = _sell_report(order_no="")
    report.raw = {"would_be": True}
    s.orders.place_exit.return_value = _ok(report)
    await s.service.prepare_session("20260512")
    await s.service.on_price("AAA", 106.0)
    await s.service.on_price("AAA", 102.0)
    assert _held(s) is None
