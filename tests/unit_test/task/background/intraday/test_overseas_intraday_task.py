"""해외 장중 VBO 폴링 태스크 테스트.

미국 정규장에서만 동작하며(휴장/장외 no-op), 개장 후 준비 지연이 지나면 세션을
준비하고 감시 종목을 폴링한다. 마감 임박에는 당일매매 전략을 청산하고
멀티데이 전략의 폴링을 이어간다.
"""
import asyncio

import pytest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytz

from interfaces.schedulable_task import TaskPriority, TaskState
from task.background.intraday.overseas_intraday_task import OverseasIntradayTask
from common.types import ErrorCode, ResCommonResponse
from services.overseas_intraday_vbo_service import OverseasIntradayVBOService
from services.overseas_price_feed import OverseasPriceFeed

_NY = pytz.timezone("America/New_York")


def _ny(h, m, day=12):
    return _NY.localize(datetime(2026, 5, day, h, m))


def _price(value):
    return ResCommonResponse(
        rt_cd=ErrorCode.SUCCESS.value, msg1="ok",
        data=SimpleNamespace(price=value),
    )


def _task(*, now=None, operating=True, trading_day=True, early_close=False, watch=("AAA",),
          journal=None, fx_service=None, broker=None, price_feed=None):
    clock = MagicMock()
    clock.get_current_kst_time = MagicMock(return_value=now or _ny(10, 0))
    clock.get_current_kst_date_str = MagicMock(return_value="20260512")
    clock.is_market_operating_hours = MagicMock(return_value=operating)
    clock.get_market_open_time = MagicMock(return_value=_ny(9, 30))

    us_mcs = MagicMock()
    us_mcs.is_trading_day = MagicMock(return_value=trading_day)
    us_mcs.get_close_time_str = MagicMock(return_value="13:00" if early_close else "16:00")

    vbo = MagicMock()
    vbo.restore_session = AsyncMock()
    vbo.prepare_session = AsyncMock(return_value=len(watch))
    vbo.watch_codes = MagicMock(return_value=list(watch))
    vbo.on_price = AsyncMock(return_value=None)
    vbo.close_all = AsyncMock(return_value=[])

    if broker is None:
        broker = MagicMock()
        broker.get_overseas_price = AsyncMock(return_value=_price(106.0))

    task = OverseasIntradayTask(
        strategy_services=[vbo],
        broker=broker,
        market_clock=clock,
        us_market_calendar_service=us_mcs,
        shadow_journal=journal,
        fx_service=fx_service,
        price_feed=price_feed,
        logger=MagicMock(),
        session_prepare_delay_min=5,
        eod_exit_before_min=10,
    )
    return SimpleNamespace(task=task, vbo=vbo, broker=broker, clock=clock, us_mcs=us_mcs,
                           journal=journal)


async def test_poll_deadline_is_measured_from_start_of_pass():
    task = _task().task
    clock = asyncio.get_running_loop()
    began = []

    async def tick():
        began.append(clock.time())

    async def wait(deadline):
        raise asyncio.CancelledError

    task._tick = tick
    task._wait_for_next_poll = AsyncMock(side_effect=wait)
    await asyncio.gather(task._loop(), return_exceptions=True)
    task._wait_for_next_poll.assert_awaited_once_with(
        pytest.approx(began[0] + task._check_interval_sec, abs=0.05)
    )


async def test_shared_poll_prioritizes_positions_and_close_window_quotes():
    broker = MagicMock()
    broker.get_overseas_price = AsyncMock(return_value=_price(106.0))
    t = _task(now=_ny(15, 46), watch=("AAA", "HELD"), broker=broker,
              price_feed=OverseasPriceFeed(broker))
    t.vbo.EOD_EXIT = True
    t.vbo.get_state.return_value = {"positions": {"HELD": {"exchange": "NASD"}}}
    rsi = MagicMock()
    rsi.EOD_EXIT = False
    rsi.prepare_session = AsyncMock(return_value=1)
    rsi.watch_codes.return_value = ["RSI"]
    rsi.get_state.return_value = {}
    rsi.prioritize_entry_quotes.return_value = True
    rsi.on_price = AsyncMock(return_value=None)
    t.task._strategies.append(rsi)

    await t.task._tick()

    assert [c.args[0] for c in broker.get_overseas_price.await_args_list] == ["HELD", "RSI", "AAA"]


async def test_favorite_quote_is_evaluated_between_polls_and_only_once():
    now = [0.0]
    broker = MagicMock()
    broker.get_overseas_price = AsyncMock(return_value=_price(106.0))
    feed = OverseasPriceFeed(broker, clock=lambda: now[0])
    t = _task(broker=broker, price_feed=feed)
    t.vbo.EOD_EXIT = True
    await t.task._tick()
    assert t.task.get_progress()["shared_price_feed"] is True
    t.vbo.on_price.assert_awaited_once()

    now[0] = 6
    broker.get_overseas_price.return_value = ResCommonResponse(
        rt_cd="0", msg1="OK", data=SimpleNamespace(price=110, volume=321, change_rate=3),
    )
    quote = await feed.get_quote("AAA", "NASD")
    feed.publish_favorite(quote)
    await t.task._drain_shared_quotes()
    t.vbo.on_price.assert_awaited_with("AAA", 110.0, volume=321.0)
    assert t.vbo.on_price.await_count == 2

    # 전략의 다음 폴링과 관심종목의 중복 통지가 같은 스냅샷을 재평가하지 않는다.
    feed.publish_favorite(quote)
    await t.task._tick()
    assert t.vbo.on_price.await_count == 2
    assert broker.get_overseas_price.await_count == 2


async def test_favorite_quotes_do_not_trade_wrong_exchange_stale_or_eod():
    now = [0.0]
    broker = MagicMock()
    broker.get_overseas_price = AsyncMock(return_value=_price(106.0))
    feed = OverseasPriceFeed(broker, clock=lambda: now[0])
    t = _task(broker=broker, price_feed=feed)
    t.vbo.EOD_EXIT = True
    await t.task._tick()
    t.vbo.on_price.reset_mock()

    feed.publish_favorite(await feed.get_quote("AAA", "NYSE"))
    await t.task._drain_shared_quotes()
    now[0] = 6
    stale = await feed.get_quote("AAA", "NASD")
    feed.publish_favorite(stale)
    now[0] = 30
    await t.task._drain_shared_quotes()
    t.clock.get_current_kst_time.return_value = _ny(15, 55)
    feed.publish_favorite(await feed.get_quote("AAA", "NASD"))
    await t.task._drain_shared_quotes()
    t.vbo.on_price.assert_not_awaited()


async def test_waiting_strategy_loop_wakes_for_favorite_quote_before_poll_deadline():
    now = [0.0]
    broker = MagicMock()
    broker.get_overseas_price = AsyncMock(return_value=_price(106.0))
    feed = OverseasPriceFeed(broker, clock=lambda: now[0])
    t = _task(broker=broker, price_feed=feed)
    await t.task._tick()
    seen = asyncio.Event()

    async def observe(code, price, volume=None):
        seen.set()

    t.vbo.on_price.side_effect = observe
    deadline = asyncio.get_running_loop().time() + t.task._check_interval_sec
    wait_task = asyncio.create_task(t.task._wait_for_next_poll(deadline))
    try:
        now[0] = 6
        broker.get_overseas_price.return_value = _price(111.0)
        feed.publish_favorite(await feed.get_quote("AAA", "NASD"))
        await asyncio.wait_for(seen.wait(), timeout=1)
        assert t.vbo.on_price.await_args.args == ("AAA", 111.0)
        assert not wait_task.done()
    finally:
        wait_task.cancel()
        await asyncio.gather(wait_task, return_exceptions=True)


@pytest.mark.asyncio
async def test_tick_noop_on_us_holiday():
    t = _task(trading_day=False)

    await t.task._tick()

    t.vbo.prepare_session.assert_not_awaited()
    t.broker.get_overseas_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_tick_noop_outside_market_hours():
    t = _task(operating=False)

    await t.task._tick()

    t.vbo.prepare_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_tick_waits_for_session_prepare_delay():
    """개장 직후엔 당일 봉(시가)이 아직 없을 수 있어 준비를 미룬다."""
    t = _task(now=_ny(9, 32))

    await t.task._tick()

    t.vbo.prepare_session.assert_not_awaited()


async def test_fx_health_refreshed_during_warmup_and_after_polling():
    fx = SimpleNamespace(get_rate=AsyncMock(return_value=None))
    t = _task(now=_ny(9, 32), fx_service=fx)
    await t.task._tick()
    fx.get_rate.assert_awaited_once()
    t.clock.get_current_kst_time.return_value = _ny(10, 0)
    await t.task._tick()
    t.vbo.on_price.assert_awaited_once()
    assert fx.get_rate.await_count == 2
    t.clock.is_market_operating_hours.return_value = False
    await t.task._tick()
    assert fx.get_rate.await_count == 2


@pytest.mark.asyncio
async def test_tick_prepares_session_and_polls_watch_codes():
    t = _task(now=_ny(10, 0))

    await t.task._tick()

    t.vbo.prepare_session.assert_awaited_once()
    assert t.vbo.prepare_session.await_args.args[0] == "20260512"
    t.broker.get_overseas_price.assert_awaited_once()
    t.vbo.on_price.assert_awaited_once_with("AAA", 106.0, volume=None)


@pytest.mark.asyncio
async def test_tick_clears_shared_daily_cache_before_preparation():
    t = _task(now=_ny(10, 0))
    cache = MagicMock()
    t.task._ohlcv_cache = cache

    await t.task._tick()

    cache.clear.assert_called_once_with()


@pytest.mark.asyncio
async def test_tick_reports_preparing_phase_while_session_is_built():
    """오래 걸리는 후보 준비 중 상태가 이전 warmup 문구로 남으면 장애처럼 보인다."""
    t = _task(now=_ny(10, 0))

    async def _prepare(_today):
        progress = t.task.get_progress()
        assert progress["phase"] == "preparing"
        assert "후보" in progress["phase_detail"]
        return 1

    t.vbo.prepare_session.side_effect = _prepare

    await t.task._tick()


@pytest.mark.asyncio
async def test_tick_reports_strategy_preparation_progress():
    first = _strategy("VBO", ["AAA"])
    second = _strategy("RSI2", ["BBB"])
    t = _multi_task([first, second])
    observed = []

    async def prepare_first(_today):
        observed.append(t.task.get_progress().copy())
        return 1

    async def prepare_second(_today):
        observed.append(t.task.get_progress().copy())
        return 1

    first.prepare_session.side_effect = prepare_first
    second.prepare_session.side_effect = prepare_second

    await t.task._tick()

    assert [(p["prepared_strategies"], p["total_strategies"], p["preparing_strategy"])
            for p in observed] == [(0, 2, "VBO"), (1, 2, "RSI2")]
    assert t.task.get_progress()["phase"] == "polling"
    assert t.task.get_progress()["watch_count"] == 2


def test_price_fetch_timeout_allows_for_shared_paper_api_queue():
    """VTS 해외시세는 초당 1건이라 관심종목과 공유할 때 5초 제한은 정상 요청도 끊는다."""
    assert OverseasIntradayTask.FETCH_TIMEOUT_SEC >= 15.0


@pytest.mark.asyncio
async def test_tick_closes_positions_near_close_and_stops_polling():
    t = _task(now=_ny(15, 55))

    await t.task._tick()

    t.vbo.close_all.assert_awaited_once()
    assert t.vbo.close_all.await_args.kwargs["reason"] == "eod"
    t.vbo.on_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_tick_flushes_journal_with_session_date_at_eod():
    """paper 기록은 공유 버퍼에 쌓인다 — 세션 종료 시 자기 거래일로 직접 flush 해야
    다른 태스크의 flush 타이밍/파일명에 의존하지 않는다."""
    journal = MagicMock()
    t = _task(now=_ny(15, 55), journal=journal)

    await t.task._tick()

    journal.flush_to_file.assert_called_once_with("20260512")


@pytest.mark.asyncio
async def test_tick_flushes_journal_after_each_polling_pass():
    """paper 기록을 EOD 까지 메모리에 들고 있으면 재시작 한 번에 하루치가 사라진다.

    실측(2026-08-05): 진입 2건이 EOD flush 전 프로세스 종료로 통째로 유실됐다.
    폴링 패스마다 파일로 내려 재시작에 견디게 한다(버퍼가 비면 no-op).
    """
    journal = MagicMock()
    t = _task(now=_ny(10, 0), journal=journal)

    await t.task._tick()

    journal.flush_to_file.assert_called_once_with("20260512")


@pytest.mark.asyncio
async def test_tick_polling_flush_survives_journal_failure():
    journal = MagicMock()
    journal.flush_to_file = MagicMock(side_effect=RuntimeError("disk full"))
    t = _task(now=_ny(10, 0), journal=journal)

    await t.task._tick()  # flush 실패가 폴링 루프를 죽이지 않는다

    t.vbo.on_price.assert_awaited_once()


@pytest.mark.asyncio
async def test_tick_flushes_journal_only_once_per_day():
    journal = MagicMock()
    t = _task(now=_ny(15, 55), journal=journal)

    await t.task._tick()
    await t.task._tick()

    assert journal.flush_to_file.call_count == 1


@pytest.mark.asyncio
async def test_tick_survives_journal_flush_failure():
    journal = MagicMock()
    journal.flush_to_file = MagicMock(side_effect=RuntimeError("disk full"))
    t = _task(now=_ny(15, 55), journal=journal)

    await t.task._tick()  # 청산은 이미 끝났으므로 flush 실패가 루프를 죽이지 않는다

    t.vbo.close_all.assert_awaited_once()


@pytest.mark.asyncio
async def test_tick_uses_early_close_time_for_eod_exit():
    """조기폐장일(13:00 ET)에는 12:50 부터 EOD 청산 구간이다."""
    t = _task(now=_ny(12, 55), early_close=True)

    await t.task._tick()

    t.vbo.close_all.assert_awaited_once()


@pytest.mark.asyncio
async def test_tick_skips_symbol_when_price_fetch_fails():
    t = _task()
    t.broker.get_overseas_price = AsyncMock(side_effect=RuntimeError("boom"))

    await t.task._tick()  # 예외가 루프로 전파되지 않는다

    t.vbo.on_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_task_name_and_progress():
    t = _task()

    assert t.task.task_name == "overseas_intraday"
    assert t.task.get_progress()["running"] is False


@pytest.mark.asyncio
async def test_tick_runs_without_us_calendar_service():
    t = _task()
    t.task._us_mcs = None

    await t.task._tick()

    t.vbo.prepare_session.assert_awaited_once_with("20260512")
    assert t.task._close_minute("20260512") == 16 * 60


@pytest.mark.parametrize("close_str", ["", None, "이른마감", "13:xx"])
def test_close_minute_falls_back_to_default_for_unusable_close_time(close_str):
    t = _task()
    t.us_mcs.get_close_time_str = MagicMock(return_value=close_str)

    assert t.task._close_minute("20260512") == 16 * 60


@pytest.mark.asyncio
async def test_fetch_tick_returns_none_when_broker_raises():
    t = _task()
    t.broker.get_overseas_price = AsyncMock(side_effect=RuntimeError("timeout"))

    assert await t.task._fetch_tick("AAA") is None
    t.task._logger.warning.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        ResCommonResponse(rt_cd=ErrorCode.API_ERROR.value, msg1="fail", data=None),
        ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=SimpleNamespace(price=None)),
        ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=SimpleNamespace(price="없음")),
        ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=SimpleNamespace(price=0)),
        ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data=SimpleNamespace(price=-1.0)),
    ],
)
async def test_fetch_tick_rejects_unusable_responses(response):
    t = _task()
    t.broker.get_overseas_price = AsyncMock(return_value=response)

    assert await t.task._fetch_tick("AAA") is None


@pytest.mark.asyncio
async def test_loop_runs_tick_logs_error_and_exits_on_cancel():
    t = _task()
    t.task._tick = AsyncMock(side_effect=[None, RuntimeError("boom"), asyncio.CancelledError()])

    with patch(
        "task.background.intraday.overseas_intraday_task.asyncio.sleep",
        new_callable=AsyncMock,
    ):
        await t.task._loop()

    assert t.task._tick.await_count == 3
    t.task._logger.error.assert_called_once()


@pytest.mark.asyncio
async def test_loop_skips_tick_while_suspended():
    t = _task()
    t.task._tick = AsyncMock()
    t.task._state = TaskState.SUSPENDED
    sleep_mock = AsyncMock(side_effect=[None, asyncio.CancelledError()])

    with patch("task.background.intraday.overseas_intraday_task.asyncio.sleep", sleep_mock):
        with pytest.raises(asyncio.CancelledError):
            await t.task._loop()

    t.task._tick.assert_not_awaited()
    assert t.task.state == TaskState.SUSPENDED


@pytest.mark.asyncio
async def test_start_is_idempotent_and_stop_clears_background_task():
    t = _task()

    await t.task.start()
    first = t.task._task
    await t.task.start()
    assert t.task._task is first

    await t.task.stop()

    assert t.task._task is None
    assert t.task.state == TaskState.STOPPED


@pytest.mark.asyncio
async def test_stop_without_start_only_marks_stopped():
    t = _task()

    await t.task.stop()

    assert t.task._task is None
    assert t.task.state == TaskState.STOPPED


@pytest.mark.asyncio
async def test_suspend_and_resume_toggle_state():
    t = _task()

    await t.task.suspend()
    assert t.task.state == TaskState.SUSPENDED

    await t.task.resume()
    assert t.task.state == TaskState.IDLE

    await t.task.resume()
    assert t.task.state == TaskState.IDLE
    assert t.task.priority == TaskPriority.NORMAL


# ── 다중 전략 fan-out ────────────────────────────────────────────────────

def _strategy(name, watch):
    svc = MagicMock()
    svc.STRATEGY_NAME = name
    svc.restore_session = AsyncMock()
    svc.prepare_session = AsyncMock(return_value=len(watch))
    svc.watch_codes = MagicMock(return_value=list(watch))
    svc.on_price = AsyncMock(return_value=None)
    svc.close_all = AsyncMock(return_value=[])
    return svc


def _multi_task(services, *, now=None, price=106.0, volume=900_000.0, quote_clock=None):
    clock = MagicMock()
    clock.get_current_kst_time = MagicMock(return_value=now or _ny(10, 0))
    clock.get_current_kst_date_str = MagicMock(return_value="20260512")
    clock.is_market_operating_hours = MagicMock(return_value=True)
    clock.get_market_open_time = MagicMock(return_value=_ny(9, 30))
    us_mcs = MagicMock()
    us_mcs.is_trading_day = MagicMock(return_value=True)
    us_mcs.get_close_time_str = MagicMock(return_value="16:00")
    broker = MagicMock()
    broker.get_overseas_price = AsyncMock(return_value=ResCommonResponse(
        rt_cd=ErrorCode.SUCCESS.value, msg1="ok",
        data=SimpleNamespace(price=price, volume=volume)))
    feed = OverseasPriceFeed(broker, clock=quote_clock) if quote_clock is not None else None
    task = OverseasIntradayTask(
        strategy_services=services, broker=broker, market_clock=clock,
        us_market_calendar_service=us_mcs, logger=MagicMock(),
        session_prepare_delay_min=5, eod_exit_before_min=10,
        price_feed=feed,
    )
    return SimpleNamespace(task=task, broker=broker, feed=feed)


@pytest.mark.asyncio
async def test_overlapping_symbol_is_fetched_once_and_fanned_out():
    """전략마다 조회하면 API 예산을 전략 수만큼 태운다 — 심볼당 1회만 조회한다."""
    a = _strategy("A", ["AAA", "BBB"])
    b = _strategy("B", ["BBB", "CCC"])
    t = _multi_task([a, b])

    await t.task._tick()

    fetched = sorted(c.args[0] for c in t.broker.get_overseas_price.call_args_list)
    assert fetched == ["AAA", "BBB", "CCC"]          # BBB 를 두 번 조회하지 않는다
    assert t.broker.get_overseas_price.await_count == 3

    a_codes = sorted(c.args[0] for c in a.on_price.call_args_list)
    b_codes = sorted(c.args[0] for c in b.on_price.call_args_list)
    assert a_codes == ["AAA", "BBB"]                 # 자기가 보는 심볼만 받는다
    assert b_codes == ["BBB", "CCC"]


@pytest.mark.asyncio
async def test_tick_passes_volume_to_strategies():
    a = _strategy("A", ["AAA"])
    t = _multi_task([a], volume=1_234_000.0)

    await t.task._tick()

    assert a.on_price.await_args.kwargs["volume"] == pytest.approx(1_234_000.0)


@pytest.mark.asyncio
async def test_tick_can_drive_real_vbo_strategy_with_volume_payload():
    """실제 VBO 서비스도 공용 폴링 태스크의 volume 인자 계약을 받아야 한다."""
    vbo = OverseasIntradayVBOService(
        candidate_service=MagicMock(),
        stock_query_service=MagicMock(),
        order_execution_service=MagicMock(),
        logger=MagicMock(),
    )
    vbo.prepare_session = AsyncMock(return_value=1)
    vbo.watch_codes = MagicMock(return_value=["AAA"])
    vbo._watch = {"AAA": {"target": 105.0, "prev_range": 10.0, "exchange": "NASD"}}
    vbo._session_date = "20260512"
    vbo._orders.place_entry = AsyncMock(
        return_value=ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="ok", data={})
    )
    t = _multi_task([vbo], price=106.0, volume=1_234_000.0)

    await t.task._tick()

    assert vbo._orders.place_entry.await_count == 1


async def test_favorite_breakout_drives_real_vbo_without_second_order_on_poll():
    vbo = OverseasIntradayVBOService(MagicMock(), MagicMock(), MagicMock(), logger=MagicMock())
    vbo.prepare_session = AsyncMock(return_value=1)
    vbo._watch = {"AAA": {"target": 105.0, "prev_range": 10.0, "exchange": "NASD"}}
    vbo._session_date = "20260512"
    vbo._orders.place_entry = AsyncMock(return_value=ResCommonResponse(rt_cd="0", msg1="OK", data={}))
    now = [0.0]
    t = _multi_task([vbo], price=104.0, quote_clock=lambda: now[0])
    await t.task._tick()
    vbo._orders.place_entry.assert_not_awaited()

    now[0] = 6
    t.broker.get_overseas_price.return_value = _price(106.0)
    t.feed.publish_favorite(await t.feed.get_quote("AAA", "NASD"))
    await t.task._drain_shared_quotes()
    vbo._orders.place_entry.assert_awaited_once()
    assert vbo._orders.place_entry.await_args.kwargs["limit_price"] == 106.0

    await t.task._tick()
    vbo._orders.place_entry.assert_awaited_once()
    assert t.broker.get_overseas_price.await_count == 2


async def test_favorite_quote_during_initial_preparation_is_shared_by_primary_and_shadow():
    primary = _strategy("primary", ["AAA"])
    shadow = _strategy("shadow", ["AAA"])
    t = _multi_task([primary, shadow], quote_clock=lambda: 0.0)

    async def prepare_primary(*args):
        t.feed.publish_favorite(await t.feed.get_quote("AAA", "NASD"))
        return 1

    primary.prepare_session.side_effect = prepare_primary
    await t.task._tick()
    primary.on_price.assert_awaited_once_with("AAA", 106.0, volume=900_000.0)
    shadow.on_price.assert_awaited_once_with("AAA", 106.0, volume=900_000.0)
    t.broker.get_overseas_price.assert_awaited_once()


@pytest.mark.asyncio
async def test_missing_volume_is_passed_as_none():
    """거래량이 없으면 None 으로 넘겨 전략이 fail-closed 판정하게 한다."""
    a = _strategy("A", ["AAA"])
    t = _multi_task([a], volume=0)

    await t.task._tick()

    assert a.on_price.await_args.kwargs["volume"] is None


@pytest.mark.asyncio
async def test_one_failing_strategy_does_not_stop_the_others():
    a = _strategy("A", ["AAA"])
    a.on_price = AsyncMock(side_effect=RuntimeError("전략 폭발"))
    b = _strategy("B", ["AAA"])
    t = _multi_task([a, b])

    await t.task._tick()

    b.on_price.assert_awaited_once()
    t.task._logger.warning.assert_called()


@pytest.mark.asyncio
async def test_failing_prepare_session_does_not_stop_the_others():
    a = _strategy("A", ["AAA"])
    a.prepare_session = AsyncMock(side_effect=RuntimeError("세션 준비 실패"))
    a.watch_codes = MagicMock(return_value=[])
    b = _strategy("B", ["BBB"])
    t = _multi_task([a, b])

    await t.task._tick()

    b.on_price.assert_awaited_once()


@pytest.mark.asyncio
async def test_eod_closes_every_strategy():
    a = _strategy("A", ["AAA"])
    b = _strategy("B", ["BBB"])
    t = _multi_task([a, b], now=_ny(15, 55))

    await t.task._tick()

    a.close_all.assert_awaited_once()
    b.close_all.assert_awaited_once()
    a.on_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_eod_continues_polling_multiday_strategy_only():
    day_trade = _strategy("VBO", ["AAA"])
    day_trade.EOD_EXIT = True
    multiday = _strategy("RSI2", ["BBB"])
    multiday.EOD_EXIT = False
    t = _multi_task([day_trade, multiday], now=_ny(15, 55))

    await t.task._tick()

    day_trade.close_all.assert_awaited_once_with(reason="eod")
    day_trade.on_price.assert_not_awaited()
    multiday.on_price.assert_awaited_once_with("BBB", 106.0, volume=900_000.0)


@pytest.mark.asyncio
async def test_early_close_continues_polling_multiday_strategy():
    multiday = _strategy("RSI2", ["BBB"])
    multiday.EOD_EXIT = False
    t = _multi_task([multiday], now=_ny(12, 55))
    t.task._us_mcs.get_close_time_str.return_value = "13:00"

    await t.task._tick()

    multiday.on_price.assert_awaited_once_with("BBB", 106.0, volume=900_000.0)


def test_progress_reports_wired_strategies():
    t = _multi_task([_strategy("A", ["AAA"]), _strategy("B", ["BBB"])])
    assert t.task.get_progress()["strategies"] == ["A", "B"]


def test_task_name_is_strategy_agnostic():
    t = _multi_task([_strategy("A", ["AAA"])])
    assert t.task.task_name == "overseas_intraday"


# ── 진행 상태 진단 ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_progress_reports_closed_phase_outside_us_session():
    s = _task(operating=False)

    await s.task._tick()

    progress = s.task.get_progress()
    assert progress["phase"] == "closed"
    assert progress["phase_detail"]
    assert progress["watch_count"] is None


@pytest.mark.asyncio
async def test_progress_reports_holiday_phase():
    s = _task(trading_day=False)

    await s.task._tick()

    assert s.task.get_progress()["phase"] == "holiday"


@pytest.mark.asyncio
async def test_progress_reports_warmup_phase_before_prepare_delay():
    s = _task(now=_ny(9, 31))

    await s.task._tick()

    assert s.task.get_progress()["phase"] == "warmup"


@pytest.mark.asyncio
async def test_progress_reports_watch_count_while_polling():
    s = _task(watch=("AAA", "BBB"))

    await s.task._tick()

    progress = s.task.get_progress()
    assert progress["phase"] == "polling"
    assert progress["watch_count"] == 2
    assert progress["session_date"] == "20260512"


@pytest.mark.asyncio
async def test_progress_flags_empty_watch_as_actionable_detail():
    """감시 0개는 '전략이 아무것도 하지 않는' 상태다 — 사유가 화면에 보여야 한다."""
    s = _task(watch=())

    await s.task._tick()

    progress = s.task.get_progress()
    assert progress["watch_count"] == 0
    assert "감시" in progress["phase_detail"]


@pytest.mark.asyncio
async def test_progress_reports_eod_phase():
    s = _task(now=_ny(15, 55))

    await s.task._tick()

    assert s.task.get_progress()["phase"] == "eod"


# ── 가동 여부 / 휴장 구분 ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_progress_armed_is_false_before_start_and_true_after():
    """`대기` 와 `미기동` 은 다르다 — 루프가 살아있는지를 화면이 구분할 수 있어야 한다."""
    s = _task(operating=False)
    assert s.task.get_progress()["armed"] is False

    await s.task.start()
    try:
        assert s.task.get_progress()["armed"] is True
    finally:
        await s.task.stop()

    assert s.task.get_progress()["armed"] is False


@pytest.mark.asyncio
async def test_progress_names_weekend_instead_of_generic_off_hours():
    """주말은 '정규장 시간이 아님' 이 아니라 휴장이다 — 문구가 고장처럼 읽히면 안 된다."""
    # 2026-05-16 은 토요일.
    s = _task(now=_ny(12, 0, day=16), operating=False)

    await s.task._tick()

    progress = s.task.get_progress()
    assert progress["phase"] == "closed"
    assert "주말" in progress["phase_detail"]


@pytest.mark.asyncio
async def test_progress_off_hours_detail_includes_current_et_time():
    """평일 장외는 현재 ET 시각을 함께 보여줘야 판단할 수 있다."""
    s = _task(now=_ny(7, 5), operating=False)

    await s.task._tick()

    detail = s.task.get_progress()["phase_detail"]
    assert "07:05" in detail
    assert "ET" in detail


# ── EOD 청산 실패 재시도 ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_failed_eod_exit_is_retried_on_next_eod_pass():
    """EOD 청산이 거부되면 당일매매 전략 보유가 그대로 오버나이트로 넘어간다."""
    day_trade = _strategy("VBO", ["AAA"])
    day_trade.EOD_EXIT = True
    day_trade.get_state = MagicMock(return_value={"positions": {"AAA": {"qty": 1}}})
    t = _multi_task([day_trade], now=_ny(15, 51))

    await t.task._tick()
    await t.task._tick()

    assert day_trade.close_all.await_count == 2
    assert all(c.kwargs["reason"] == "eod" for c in day_trade.close_all.await_args_list)
    day_trade.on_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_eod_exit_is_not_repeated_once_positions_are_closed():
    day_trade = _strategy("VBO", ["AAA"])
    day_trade.EOD_EXIT = True
    day_trade.get_state = MagicMock(return_value={"positions": {}})
    t = _multi_task([day_trade], now=_ny(15, 51))

    await t.task._tick()
    await t.task._tick()

    day_trade.close_all.assert_awaited_once()


@pytest.mark.asyncio
async def test_eod_retry_skips_multiday_strategy():
    multiday = _strategy("RSI2", ["BBB"])
    multiday.EOD_EXIT = False
    multiday.get_state = MagicMock(return_value={"positions": {"BBB": {"qty": 1}}})
    t = _multi_task([multiday], now=_ny(15, 51))

    await t.task._tick()
    await t.task._tick()

    multiday.close_all.assert_awaited_once()


@pytest.mark.asyncio
async def test_eod_retry_refreshes_held_prices_before_closing():
    """EOD 구간에선 당일매매 종목을 폴링하지 않는다 — 재시도 전에 시세를 새로 받지 않으면
    급락 중엔 낡은 가격 기준 지정가가 계속 체결되지 않는다."""
    day_trade = _strategy("VBO", ["AAA"])
    day_trade.EOD_EXIT = True
    day_trade.get_state = MagicMock(return_value={"positions": {"AAA": {"qty": 1}}})
    day_trade.mark_price = MagicMock()
    order = []
    day_trade.mark_price.side_effect = lambda *a: order.append("mark")
    day_trade.close_all.side_effect = lambda **k: order.append("close") or []
    t = _multi_task([day_trade], now=_ny(15, 51), price=101.5)

    await t.task._tick()
    t.broker.get_overseas_price.assert_not_awaited()  # 첫 EOD 패스는 직전 폴링가로 청산
    await t.task._tick()

    t.broker.get_overseas_price.assert_awaited_once_with("AAA")
    day_trade.mark_price.assert_called_once_with("AAA", 101.5)
    assert order == ["close", "mark", "close"]


@pytest.mark.asyncio
async def test_eod_retry_still_closes_when_price_refresh_fails():
    day_trade = _strategy("VBO", ["AAA"])
    day_trade.EOD_EXIT = True
    day_trade.get_state = MagicMock(return_value={"positions": {"AAA": {"qty": 1}}})
    day_trade.mark_price = MagicMock()
    t = _multi_task([day_trade], now=_ny(15, 51))
    t.broker.get_overseas_price = AsyncMock(side_effect=RuntimeError("timeout"))

    await t.task._tick()
    await t.task._tick()

    day_trade.mark_price.assert_not_called()
    assert day_trade.close_all.await_count == 2
