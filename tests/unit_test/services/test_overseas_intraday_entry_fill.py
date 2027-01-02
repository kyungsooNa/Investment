"""해외 장중 전략 — 진입 주문 '접수 ≠ 체결' 처리 테스트.

모의계좌 실주문 경로에서 `place_entry` 성공은 접수일 뿐이다. 지정가(마지막 폴링가)가
체결되지 않고 당일 만료되면 전략엔 계좌에 없는 '가짜 보유'가 남아, 손절 때마다 잔고
없는 매도가 폴링마다 반복되고 멀티데이 전략은 슬롯을 며칠씩 점유한다. 브로커 주문번호가
있는 진입은 체결내역으로 확인해 확정·정리한다. would-be(주문번호 없음)는 종전 그대로다.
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


def _report(qty=3, order_no="0001"):
    return OverseasOrderReport(
        symbol="AAA", exchange=OverseasExchange.NASD, side="buy",
        qty=qty, limit_price="106.00", broker_order_no=order_no,
    )


def _svc(state_file=None, *, filled=0, qty=3, order_no="0001"):
    candidate_service = MagicMock()
    candidate_service.get_candidates = AsyncMock(return_value=[{"code": "AAA", "name": "Aaa"}])
    sqs = MagicMock()
    sqs.get_recent_daily_ohlcv = AsyncMock(return_value=_ok([
        _bar("20260511", 100, 110, 100, 105), _bar("20260512", 100, 101, 99, 100),
    ]))
    orders = MagicMock()
    orders.place_entry = AsyncMock(return_value=_ok(_report(qty, order_no)))
    orders.place_exit = AsyncMock(return_value=_ok({"would_be": True}))
    orders.get_order_filled_qty = AsyncMock(return_value=filled)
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


async def _entered(**kwargs):
    s = _svc(**kwargs)
    await s.service.prepare_session("20260512")
    assert (await s.service.on_price("AAA", 106.0))["action"] == "BUY"
    return s


@pytest.mark.asyncio
async def test_broker_entry_is_pending_until_fill_is_confirmed():
    s = await _entered(filled=0)

    held = s.service.get_state()["positions"]["AAA"]
    assert held["pending_fill"] is True
    assert held["order_no"] == "0001"


@pytest.mark.asyncio
async def test_would_be_entry_is_not_pending_and_skips_fill_lookup():
    s = _svc()
    s.orders.place_entry = AsyncMock(return_value=_ok({"would_be": True}))
    await s.service.prepare_session("20260512")
    await s.service.on_price("AAA", 106.0)

    await s.service.on_price("AAA", 107.0)

    assert not s.service.get_state()["positions"]["AAA"].get("pending_fill")
    s.orders.get_order_filled_qty.assert_not_awaited()


@pytest.mark.asyncio
async def test_fully_filled_entry_is_confirmed_on_next_tick():
    s = await _entered(filled=3)

    await s.service.on_price("AAA", 107.0)

    held = s.service.get_state()["positions"]["AAA"]
    assert held["pending_fill"] is False
    assert held["qty"] == 3
    s.orders.get_order_filled_qty.assert_awaited_once()
    await s.service.on_price("AAA", 107.5)
    s.orders.get_order_filled_qty.assert_awaited_once()  # 확정 후엔 더 조회하지 않는다


@pytest.mark.asyncio
async def test_stop_on_unfilled_entry_cancels_order_instead_of_selling():
    """체결 0주에 매도를 내면 잔고 부족 거부가 폴링마다 반복된다(주문 폭주)."""
    s = await _entered(filled=0)

    action = await s.service.on_price("AAA", 102.0)  # 손절가(106×0.97) 이탈

    assert action is None
    s.orders.place_exit.assert_not_awaited()
    s.orders.cancel_order.assert_awaited_once()
    assert s.orders.cancel_order.await_args.kwargs["qty"] == 3
    assert s.orders.cancel_order.await_args.kwargs["order_no"] == "0001"
    assert s.service.get_state()["positions"] == {}


@pytest.mark.asyncio
async def test_unfilled_entry_is_kept_when_cancel_fails():
    """취소가 거부되면 그 사이 체결됐을 수 있다 — 잊지 않고 다음 틱에 다시 확인한다."""
    s = await _entered(filled=0)
    s.orders.cancel_order = AsyncMock(return_value=_fail())

    assert await s.service.on_price("AAA", 102.0) is None

    assert "AAA" in s.service.get_state()["positions"]
    s.orders.place_exit.assert_not_awaited()


@pytest.mark.asyncio
async def test_stop_on_partial_fill_cancels_rest_and_sells_filled_qty():
    s = await _entered(filled=1)

    action = await s.service.on_price("AAA", 102.0)

    assert action["exit_reason"] == "stop"
    assert s.orders.cancel_order.await_args.kwargs["qty"] == 2
    assert s.orders.place_exit.await_args.kwargs["qty"] == 1


@pytest.mark.asyncio
async def test_eod_close_cancels_unfilled_entry():
    s = await _entered(filled=0)

    assert await s.service.close_all(reason="eod") == []

    s.orders.place_exit.assert_not_awaited()
    s.orders.cancel_order.assert_awaited_once()
    assert s.service.get_state()["positions"] == {}


@pytest.mark.asyncio
async def test_unknown_fill_keeps_previous_behaviour():
    """체결내역 조회 실패(None)를 미체결로 단정하면 실제 보유의 손절이 멈춘다."""
    s = await _entered(filled=None)

    action = await s.service.on_price("AAA", 102.0)

    assert action["exit_reason"] == "stop"
    s.orders.cancel_order.assert_not_awaited()
    assert s.orders.place_exit.await_args.kwargs["qty"] == 3


@pytest.mark.asyncio
async def test_expired_unfilled_entry_from_previous_day_is_dropped(tmp_path):
    """당일 지정가(DAY)는 장 마감에 만료된다 — 전일 미체결 진입은 취소 없이 정리한다."""
    state = tmp_path / "vbo.json"
    first = await _entered(state_file=state, filled=0)
    await first.service.flush_state()
    saved = json.loads(state.read_text(encoding="utf-8"))
    assert saved["positions"]["AAA"]["pending_fill"] is True
    assert saved["positions"]["AAA"]["order_no"] == "0001"

    second = _svc(state, filled=0)
    await second.service.prepare_session("20260513")
    assert await second.service.on_price("AAA", 105.0) is None

    assert second.service.get_state()["positions"] == {}
    second.orders.cancel_order.assert_not_awaited()
    second.orders.place_exit.assert_not_awaited()
    assert second.orders.get_order_filled_qty.await_args.kwargs["order_date"] == "20260512"


@pytest.mark.asyncio
async def test_expired_partial_entry_from_previous_day_keeps_filled_qty(tmp_path):
    state = tmp_path / "vbo.json"
    first = await _entered(state_file=state, filled=0)
    await first.service.flush_state()

    second = _svc(state, filled=2)
    await second.service.prepare_session("20260513")
    await second.service.on_price("AAA", 105.0)

    held = second.service.get_state()["positions"]["AAA"]
    assert (held["qty"], held["pending_fill"]) == (2, False)


@pytest.mark.parametrize("before_cancel, after_cancel", [(0, 1), (0, 3), (1, 2), (2, 3)])
async def test_entry_fill_during_cancel_is_rechecked_before_selling(before_cancel, after_cancel):
    s = await _entered()
    # on_price 조회 → 손절 직전 조회 → 취소 응답 후 최종 조회.
    s.orders.get_order_filled_qty = AsyncMock(side_effect=[before_cancel, before_cancel, after_cancel])

    action = await s.service.on_price("AAA", 102.0)

    assert action["exit_reason"] == "stop"
    assert s.orders.place_exit.await_args.kwargs["qty"] == after_cancel
    s.orders.cancel_order.assert_awaited_once()


async def test_unknown_entry_fill_after_cancel_waits_without_reselling_or_recanceling():
    s = await _entered()
    s.orders.get_order_filled_qty = AsyncMock(side_effect=[0, 0, None, None, 2])

    assert await s.service.on_price("AAA", 102.0) is None
    held = s.service.get_state()["positions"]["AAA"]
    assert held["pending_fill"] is True
    s.orders.place_exit.assert_not_awaited()

    assert await s.service.on_price("AAA", 101.0) is None
    s.orders.place_exit.assert_not_awaited()
    s.orders.cancel_order.assert_awaited_once()

    assert (await s.service.on_price("AAA", 100.0))["exit_reason"] == "stop"
    assert s.orders.place_exit.await_args.kwargs["qty"] == 2
    s.orders.cancel_order.assert_awaited_once()


async def test_canceled_entry_with_unknown_fill_is_recovered_after_restart(tmp_path):
    state = tmp_path / "vbo.json"
    first = await _entered(state_file=state)
    first.orders.get_order_filled_qty = AsyncMock(side_effect=[0, 0, None])
    assert await first.service.on_price("AAA", 102.0) is None
    await first.service.flush_state()

    second = _svc(state, filled=2)
    await second.service.prepare_session("20260512")
    action = await second.service.on_price("AAA", 101.0)

    assert action["exit_reason"] == "stop"
    assert second.orders.place_exit.await_args.kwargs["qty"] == 2
    second.orders.cancel_order.assert_not_awaited()


async def test_eod_rechecks_entry_fill_after_cancel_before_selling():
    s = await _entered()
    s.orders.get_order_filled_qty = AsyncMock(side_effect=[1, 2])

    actions = await s.service.close_all(reason="eod")

    assert actions[0]["exit_reason"] == "eod"
    assert s.orders.place_exit.await_args.kwargs["qty"] == 2
    s.orders.cancel_order.assert_awaited_once()


async def test_prepare_failure_after_restart_does_not_treat_today_entry_as_expired(tmp_path):
    state = tmp_path / "vbo.json"
    first = await _entered(state_file=state)
    await first.service.flush_state()
    second = _svc(state, filled=1)
    second.service._candidate_service.get_candidates.side_effect = RuntimeError("candidate unavailable")

    with pytest.raises(RuntimeError):
        await second.service.prepare_session("20260512")
    action = await second.service.on_price("AAA", 102.0)

    assert action["exit_reason"] == "stop"
    second.orders.cancel_order.assert_awaited_once()
    assert second.orders.cancel_order.await_args.kwargs["qty"] == 2
    assert second.orders.place_exit.await_args.kwargs["qty"] == 1


async def test_prepare_failure_on_next_day_still_expires_yesterday_entry(tmp_path):
    s = await _entered(state_file=tmp_path / "vbo.json")
    await s.service.flush_state()
    s.service._candidate_service.get_candidates.side_effect = RuntimeError("candidate unavailable")

    with pytest.raises(RuntimeError):
        await s.service.prepare_session("20260513")
    assert await s.service.on_price("AAA", 102.0) is None

    assert s.service.get_state()["positions"] == {}
    s.orders.cancel_order.assert_not_awaited()
    s.orders.place_exit.assert_not_awaited()


async def test_prepare_failure_clears_stale_watch_and_allows_fresh_retry():
    s = _svc()
    await s.service.prepare_session("20260512")
    candidates = s.service._candidate_service.get_candidates
    candidates.side_effect = RuntimeError("candidate unavailable")

    with pytest.raises(RuntimeError):
        await s.service.prepare_session("20260513")
    assert await s.service.on_price("AAA", 106.0) is None
    s.orders.place_entry.assert_not_awaited()

    candidates.side_effect = None
    s.service._sqs.get_recent_daily_ohlcv.return_value = _ok([
        _bar("20260512", 200, 210, 200, 205), _bar("20260513", 200, 201, 199, 200),
    ])
    assert await s.service.prepare_session("20260513") == 1
    assert await s.service.on_price("AAA", 106.0) is None
    assert (await s.service.on_price("AAA", 206.0))["date"] == "20260513"


@pytest.mark.parametrize("order_no", ["", "   "])
async def test_entry_without_order_number_is_not_assumed_filled(order_no):
    s = await _entered(order_no=order_no)
    assert s.service.get_state()["positions"]["AAA"]["pending_fill"] is True

    assert await s.service.on_price("AAA", 102.0) is None
    assert await s.service.close_all(reason="eod") == []
    s.orders.get_order_filled_qty.assert_not_awaited()
    s.orders.cancel_order.assert_not_awaited()
    s.orders.place_exit.assert_not_awaited()
    assert s.orders.place_entry.await_count == 1


async def test_entry_without_order_number_stays_pending_after_restart(tmp_path):
    state = tmp_path / "vbo.json"
    first = await _entered(state_file=state, order_no="")
    await first.service.flush_state()

    second = _svc(state, filled=3)
    await second.service.prepare_session("20260513")
    assert await second.service.on_price("AAA", 102.0) is None
    assert second.service.get_state()["positions"]["AAA"]["pending_fill"] is True
    second.orders.place_exit.assert_not_awaited()
    second.orders.get_order_filled_qty.assert_not_awaited()


async def test_explicit_would_be_report_can_confirm_entry_without_order_number():
    s = _svc(order_no="")
    s.orders.place_entry.return_value.data.raw = {"would_be": True}
    await s.service.prepare_session("20260512")
    await s.service.on_price("AAA", 106.0)
    await s.service.on_price("AAA", 107.0)
    assert not s.service.get_state()["positions"]["AAA"].get("pending_fill")
    s.orders.get_order_filled_qty.assert_not_awaited()
