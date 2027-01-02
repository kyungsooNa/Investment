# task/background/intraday/overseas_intraday_task.py
"""해외 장중 전략 폴링 태스크 (라이브 paper 경로).

미국은 웹소켓/분봉 경로가 없어 해외현재가 REST 폴링이 유일한 장중 틱 소스다
(`OverseasFavoritePriceAlertTask` 와 동일 패턴). 정규장 동안 감시 종목을 폴링해
주입된 전략 서비스들에 틱을 흘리고, 마감 직전에는 당일매매 전략을 청산하면서
멀티데이 전략의 가격 평가는 계속한다.

**여러 전략을 한 폴링 패스로 구동한다.** 전략마다 태스크를 두면 겹치는 심볼을
전략 수만큼 중복 조회해 API 예산을 태운다(top_n=20 × 60초 × 6.5h = 전략당 7,800콜).
감시 심볼의 합집합을 만들어 심볼당 1회만 조회하고, 그 심볼을 보는 전략에만
틱을 전달한다.

TimeDispatcher 미등록 — 마감 이벤트가 아니라 장중 연속 루프이므로 자체 폴링한다.

**주문 경로**: 서비스가 `OverseasOrderExecutionService` 를 통해서만 주문하며,
live_enabled=False(기본)에서는 would-be 만 기록된다 — 실주문 없음.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from common.types import ErrorCode
from interfaces.schedulable_task import SchedulableTask, TaskPriority, TaskState
from services.overseas_price_feed import OverseasQuote


class OverseasIntradayTask(SchedulableTask):
    CHECK_INTERVAL_SEC = 60
    # 모의(VTS) 해외시세 큐는 초당 1건이며 관심종목 태스크와 lane 을 공유한다.
    # 5초 제한은 정상적으로 대기 중인 요청까지 취소하므로 한 번의 공유 큐 묶음을 허용한다.
    FETCH_TIMEOUT_SEC = 15.0
    DEFAULT_CLOSE_TIME = "16:00"
    SHARED_QUOTE_MAX_AGE_SEC = 15.0

    def __init__(
        self,
        *,
        strategy_services,
        broker,
        market_clock,
        us_market_calendar_service=None,
        shadow_journal=None,
        ohlcv_cache=None,
        fx_service=None,
        price_feed=None,
        check_interval_sec: Optional[int] = None,
        session_prepare_delay_min: int = 5,
        eod_exit_before_min: int = 10,
        logger=None,
    ) -> None:
        self._strategies = list(strategy_services or [])
        self._broker = broker
        self._market_clock = market_clock
        self._us_mcs = us_market_calendar_service
        self._journal = shadow_journal
        self._ohlcv_cache = ohlcv_cache
        self._fx_service = fx_service
        self._price_feed = price_feed
        self._shared_watchers: dict[tuple[str, str], list] = {}
        self._pending_quotes: dict[tuple[str, str], OverseasQuote] = {}
        self._last_shared_sequence: dict[tuple, int] = {}
        self._shared_event = asyncio.Event()
        if self._price_feed is not None:
            self._price_feed.set_favorite_listener(self._queue_favorite_quote)
        self._check_interval_sec = check_interval_sec or self.CHECK_INTERVAL_SEC
        self._prepare_delay_min = session_prepare_delay_min
        self._eod_exit_before_min = eod_exit_before_min
        self._logger = logger or logging.getLogger(__name__)
        self._state = TaskState.IDLE
        self._task: Optional[asyncio.Task] = None
        self._last_eod_date: Optional[str] = None
        # 마지막 폴링 패스가 무엇을 했는지 — 화면에서 "왜 아무 일도 없는지" 를
        # 구분하기 위한 진단값. 폴링 루프는 대부분 IDLE 로 되돌아오므로 상태값만
        # 봐서는 장 마감·휴장·감시목록 0개·배선 누락이 전부 똑같이 보인다.
        self._phase = "init"
        self._phase_detail = "아직 실행되지 않았습니다."
        self._watch_count: Optional[int] = None
        self._session_date: Optional[str] = None
        self._prepared_strategies = 0
        self._total_strategies = len(self._strategies)
        self._preparing_strategy: Optional[str] = None
        self._last_poll_duration_sec: Optional[float] = None
        self._poll_overruns = 0

    @property
    def task_name(self) -> str:
        return "overseas_intraday"

    @property
    def priority(self) -> TaskPriority:
        return TaskPriority.NORMAL

    @property
    def state(self) -> TaskState:
        return self._state

    def get_progress(self) -> dict:
        return {
            "running": self._state == TaskState.RUNNING,
            "strategies": [getattr(s, "STRATEGY_NAME", type(s).__name__) for s in self._strategies],
            "phase": self._phase,
            "phase_detail": self._phase_detail,
            "watch_count": self._watch_count,
            "session_date": self._session_date,
            "prepared_strategies": self._prepared_strategies,
            "total_strategies": self._total_strategies,
            "preparing_strategy": self._preparing_strategy,
            "last_poll_duration_sec": self._last_poll_duration_sec,
            "poll_overruns": self._poll_overruns,
            "shared_price_feed": self._price_feed is not None,
            # 폴링 루프는 패스 사이에 IDLE 로 돌아오므로 `running` 만 보면 가동 중인
            # 태스크와 아예 기동되지 않은 태스크가 똑같이 보인다.
            "armed": self._task is not None and not self._task.done(),
        }

    def _set_phase(self, phase: str, detail: str) -> None:
        self._phase = phase
        self._phase_detail = detail

    async def start(self) -> None:
        if self._task is None or self._task.done():
            if self._price_feed is not None:
                self._price_feed.set_favorite_listener(self._queue_favorite_quote)
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._task = None
        self._state = TaskState.STOPPED
        if self._price_feed is not None:
            self._price_feed.set_favorite_listener(None)
        self._shared_watchers.clear()
        self._pending_quotes.clear()
        self._last_shared_sequence.clear()
        self._shared_event.clear()

    async def suspend(self) -> None:
        self._state = TaskState.SUSPENDED

    async def resume(self) -> None:
        if self._state == TaskState.SUSPENDED:
            self._state = TaskState.IDLE

    async def _loop(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            started = loop.time()
            deadline = started + self._check_interval_sec
            try:
                if self._state != TaskState.SUSPENDED:
                    self._state = TaskState.RUNNING
                    await self._tick()
                    duration = loop.time() - started
                    self._last_poll_duration_sec = round(duration, 3)
                    if duration > self._check_interval_sec:
                        self._poll_overruns += 1
                        self._logger.info({"event": "overseas_intraday_poll_overrun",
                                           "trade_date": self._session_date,
                                           "duration_sec": self._last_poll_duration_sec,
                                           "interval_sec": self._check_interval_sec,
                                           "watch": self._watch_count})
                    if self._state == TaskState.RUNNING:
                        self._state = TaskState.IDLE
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._logger.error("%s: loop error — %s", self.task_name, exc, exc_info=True)
            await self._wait_for_next_poll(deadline)

    async def _wait_for_next_poll(self, deadline: float) -> None:
        loop = asyncio.get_running_loop()
        if self._price_feed is None:
            await asyncio.sleep(max(0.0, deadline - loop.time()))
            return
        # 관심종목 틱에 즉시 응답하면서도 원래 폴링 주기는 유지한다.
        while True:
            await self._drain_shared_quotes()
            remaining = deadline - loop.time()
            if remaining <= 0:
                return
            try:
                await asyncio.wait_for(self._shared_event.wait(), timeout=remaining)
            except asyncio.TimeoutError:
                return

    async def _tick(self) -> None:
        now = self._market_clock.get_current_kst_time()
        today = self._market_clock.get_current_kst_date_str()
        if not self._market_clock.is_market_operating_hours(now):
            # 주말과 평일 장외를 갈라 적는다 — 둘 다 "정규장 시간이 아님" 으로 뭉뚱그리면
            # 토·일에도 고장처럼 읽힌다. 평일은 현재 ET 시각을 함께 실어 판단을 돕는다.
            if now.weekday() >= 5:
                self._set_phase("closed", "주말 — 미국장 휴장입니다. 다음 개장은 월요일 09:30 ET 입니다.")
            else:
                self._set_phase(
                    "closed",
                    f"미국 정규장 시간이 아닙니다 (09:30~16:00 ET, 현재 {now.strftime('%H:%M')} ET).",
                )
            return
        if self._us_mcs is not None and not self._us_mcs.is_trading_day(today):
            self._set_phase("holiday", f"{today}는 미국장 휴장일입니다.")
            return
        if self._minutes_of_day(now) < self._prepare_ready_minute(now):
            # 개장 직후에는 당일 봉(시가)이 아직 없을 수 있어 세션 준비를 미룬다.
            self._set_phase(
                "warmup",
                f"개장 후 {self._prepare_delay_min}분 세션 준비 대기 중입니다.",
            )
            if self._fx_service is not None:
                await self._fx_service.get_rate()
            return

        eod_window = self._is_eod_window(now, today)
        active_strategies = self._strategies
        if eod_window:
            if self._last_eod_date != today:
                exits = 0
                for svc in self._strategies:
                    if svc.EOD_EXIT:
                        await self._safe(svc, svc.restore_session(today), "eod_restore")
                    actions = await self._safe(svc, svc.close_all(reason="eod"), "eod_exit")
                    exits += len(actions or [])
                self._last_eod_date = today
                self._logger.info({"event": "overseas_intraday_eod_exit",
                                   "trade_date": today, "exits": exits})
                self._flush_journal(today)
            else:
                await self._retry_eod_exits(today)
            active_strategies = [svc for svc in self._strategies if not svc.EOD_EXIT]
            if not active_strategies:
                self._set_phase(
                    "eod", f"마감 {self._eod_exit_before_min}분 전 — 신규 진입 없이 EOD 청산 구간입니다.")
                return

        # 감시 심볼 합집합 → 심볼당 1회 조회 → 그 심볼을 보는 전략에만 fan-out
        if self._ohlcv_cache is not None:
            self._ohlcv_cache.clear()
        watchers: dict[str, list] = {}
        shared_watchers: dict[tuple[str, str], list] = {}
        quote_priorities: dict[tuple[str, str], int] = {}
        if self._price_feed is not None:
            if self._session_date != today:
                self._last_shared_sequence.clear()
                self._pending_quotes.clear()
                self._shared_watchers.clear()
            self._session_date = today
        self._prepared_strategies = 0
        self._total_strategies = len(active_strategies)
        self._preparing_strategy = None
        self._set_phase("preparing", "오늘 감시할 후보 종목 데이터를 조회 중입니다. 완료되면 자동으로 감시를 시작합니다.")
        for svc in active_strategies:
            self._preparing_strategy = getattr(svc, "STRATEGY_NAME", type(svc).__name__)
            await self._safe(svc, svc.prepare_session(today), "prepare_session")
            self._prepared_strategies += 1
            codes = svc.watch_codes()
            if self._price_feed is not None:
                self._register_shared_watchers(shared_watchers, quote_priorities, svc, codes, today)
                # 지난 패스의 감시 목록은 계속 사용한다. 신규 목록은 비교 전략까지
                # 준비된 뒤 한 번에 교체해 같은 틱을 받도록 한다.
                await self._drain_shared_quotes()
            else:
                for code in codes:
                    watchers.setdefault(code, []).append(svc)

        self._preparing_strategy = None
        self._session_date = today
        self._shared_watchers = shared_watchers
        self._watch_count = len(self._shared_watchers) if self._price_feed is not None else len(watchers)
        if eod_window:
            self._set_phase("eod", f"마감 전 멀티데이 전략 {self._watch_count}개 종목을 폴링 중입니다.")
        elif self._watch_count:
            self._set_phase("polling", f"감시 {self._watch_count}개 종목을 폴링 중입니다.")
        else:
            # 감시 0개는 "전략이 켜져 있는데 아무것도 하지 않는" 상태다. 후보 조회
            # 실패·당일 봉 미생성·전략 조건 미달이 모두 여기로 모이므로 화면에 남긴다.
            self._set_phase(
                "polling",
                "감시 종목이 0개입니다 — 후보 조회 실패이거나 당일 셋업 조건을 "
                "만족한 종목이 없습니다.",
            )

        if self._price_feed is not None:
            for code, exchange in sorted(self._shared_watchers, key=quote_priorities.__getitem__):
                quote = await self._price_feed.get_quote(code, exchange)
                if quote is not None:
                    await self._dispatch_shared_quote(quote)
                await self._drain_shared_quotes()
        else:
            for code, services in watchers.items():
                tick = await self._fetch_tick(code)
                if tick is None:
                    continue
                price, volume = tick
                for svc in services:
                    await self._safe(svc, svc.on_price(code, price, volume=volume), "on_price")
        # 폴링 패스마다 파일로 내린다 — EOD 까지 메모리에 들고 있으면 세션 중 재시작
        # 한 번에 그날 기록이 통째로 사라진다(2026-08-05 실측 유실).
        self._flush_journal(today)
        # 진입 신호가 없는 동안에도 환율 상태를 갱신한다. 가격 평가·청산 이후 실행.
        if self._fx_service is not None:
            await self._fx_service.get_rate()

    def _register_shared_watchers(self, watchers, priorities, svc, codes, today: str) -> None:
        state = svc.get_state()
        if not isinstance(state, dict):
            state = {}
        positions = state.get("positions") or {}
        watch = state.get("watch") or {}
        prioritize = getattr(svc, "prioritize_entry_quotes", None)
        entry_priority = 2
        if prioritize is not None and prioritize(self._market_clock.get_current_kst_time(), today) is True:
            entry_priority = 1
        for code in codes:
            if state.get("session_date", today) != today and code not in positions:
                continue
            details = positions.get(code) or watch.get(code) or {}
            exchange = details.get("exchange", "NASD")
            key = (code, str(getattr(exchange, "value", exchange)).upper())
            watchers.setdefault(key, []).append(svc)
            priority = 0 if code in positions else entry_priority
            priorities[key] = min(priority, priorities.get(key, priority))

    def _queue_favorite_quote(self, quote: OverseasQuote) -> None:
        """관심종목 루프는 주문을 실행하지 않고 최신 스냅샷을 전달한다."""
        if self._state in (TaskState.STOPPED, TaskState.SUSPENDED) or quote.key not in self._shared_watchers:
            return
        self._pending_quotes[quote.key] = quote
        self._shared_event.set()

    async def _drain_shared_quotes(self) -> None:
        pending, self._pending_quotes = self._pending_quotes, {}
        self._shared_event.clear()
        for quote in pending.values():
            await self._dispatch_shared_quote(quote, from_favorite=True)
        if pending and self._session_date:
            self._flush_journal(self._session_date)

    async def _dispatch_shared_quote(self, quote: OverseasQuote, *, from_favorite: bool = False) -> None:
        """정규 폴링·관심종목의 틱을 동일한 태스크에서 직렬로 판정한다."""
        if self._state in (TaskState.STOPPED, TaskState.SUSPENDED):
            return
        now = self._market_clock.get_current_kst_time()
        today = self._market_clock.get_current_kst_date_str()
        if (today != self._session_date or not self._market_clock.is_market_operating_hours(now)
                or (self._us_mcs is not None and not self._us_mcs.is_trading_day(today))
                or not self._price_feed.is_fresh(quote, self.SHARED_QUOTE_MAX_AGE_SEC)):
            return
        eod_window = self._is_eod_window(now, today)
        for svc in self._shared_watchers.get(quote.key, ()):
            now = self._market_clock.get_current_kst_time()
            if not self._market_clock.is_market_operating_hours(now) or self._state == TaskState.SUSPENDED:
                break
            if (eod_window or self._is_eod_window(now, today)) and svc.EOD_EXIT:
                continue
            key = (id(svc), quote.key)
            if quote.sequence <= self._last_shared_sequence.get(key, 0):
                continue
            self._last_shared_sequence[key] = quote.sequence
            action = await self._safe(svc, svc.on_price(quote.symbol, quote.price, volume=quote.volume), "on_price")
            if from_favorite and isinstance(action, dict):
                self._logger.info({"event": "overseas_intraday_favorite_quote_action",
                                   "strategy": svc.STRATEGY_NAME, "code": quote.symbol,
                                   "action": action.get("action"), "price": quote.price})

    async def _retry_eod_exits(self, today: str) -> None:
        """EOD 청산이 거부돼 남은 당일매매 보유를 이후 EOD 패스마다 다시 청산한다.

        EOD 구간에선 당일매매 전략을 폴링하지 않으므로, 여기서 다시 시도하지 않으면
        첫 청산 실패가 그대로 오버나이트가 된다. 보유가 없는 전략은 건너뛴다.
        """
        exits = 0
        prices: dict = {}
        for svc in self._strategies:
            if not svc.EOD_EXIT:
                continue
            positions = (svc.get_state() or {}).get("positions")
            if not isinstance(positions, dict) or not positions:
                continue
            # 이 구간엔 당일매매 종목을 폴링하지 않는다 — 낡은 가격 기준 지정가는 급락 중
            # 계속 체결되지 않으므로 재시도 전에 시세를 새로 받는다(실패하면 직전 가격 유지).
            for code, position in positions.items():
                exchange = position.get("exchange", "NASD")
                key = (code, exchange)
                if key not in prices:
                    tick = (await self._fetch_tick(code, exchange) if self._price_feed is not None
                            else await self._fetch_tick(code))
                    prices[key] = tick[0] if tick else None
                if prices[key] is not None:
                    svc.mark_price(code, prices[key])
            actions = await self._safe(svc, svc.close_all(reason="eod"), "eod_exit_retry")
            exits += len(actions or [])
        if exits:
            self._logger.info({"event": "overseas_intraday_eod_exit_retry",
                               "trade_date": today, "exits": exits})
            self._flush_journal(today)

    async def _safe(self, svc, coro, stage: str):
        """전략 하나가 죽어도 같은 폴링 패스의 나머지는 계속 돌린다."""
        try:
            return await coro
        except Exception as exc:
            self._logger.warning({
                "event": "overseas_intraday_strategy_error", "stage": stage,
                "strategy": getattr(svc, "STRATEGY_NAME", type(svc).__name__),
                "error": str(exc),
            })
            return None

    def _flush_journal(self, trade_date: str) -> None:
        """세션 paper 기록을 자기 거래일 파일로 내린다(버퍼가 비면 no-op).

        저널은 이 경로 전용 인스턴스여야 한다 — 국내 shadow 와 버퍼를 공유하면
        틱마다 flush 할 때 남의 기록이 US 거래일 파일로 딸려간다(배선에서 분리).
        flush 실패는 흡수한다 — 다음 패스에서 다시 시도된다.
        """
        if self._journal is None:
            return
        try:
            self._journal.flush_to_file(trade_date)
        except Exception as exc:
            self._logger.warning("%s: 저널 flush 실패 — %s", self.task_name, exc)

    async def _fetch_tick(self, code: str, exchange="NASD") -> Optional[tuple]:
        """현재가 스냅샷 1건 → (가격, 누적거래량).

        거래량(`tvol`)은 거래량 조건을 쓰는 전략의 유일한 소스다 — 해외는 분봉이
        없어 이보다 촘촘한 누적 거래량 소스가 없다. 없으면 None 으로 넘겨
        전략이 fail-closed 판정하게 한다.
        """
        if self._price_feed is not None:
            quote = await self._price_feed.get_quote(code, exchange)
            return (quote.price, quote.volume) if quote is not None else None
        try:
            resp = await asyncio.wait_for(
                self._broker.get_overseas_price(code), timeout=self.FETCH_TIMEOUT_SEC,
            )
        except Exception as exc:
            self._logger.warning("%s: %s 현재가 조회 예외 — %s", self.task_name, code, exc)
            return None
        if getattr(resp, "rt_cd", None) != ErrorCode.SUCCESS.value:
            return None
        data = getattr(resp, "data", None)
        try:
            price = float(getattr(data, "price", None))
        except (TypeError, ValueError):
            return None
        if price <= 0:
            return None
        try:
            volume = float(getattr(data, "volume", None))
        except (TypeError, ValueError):
            volume = None
        return price, (volume if volume and volume > 0 else None)

    # ── 시각 판정 ───────────────────────────────────────────────────────

    @staticmethod
    def _minutes_of_day(dt) -> int:
        return dt.hour * 60 + dt.minute

    def _prepare_ready_minute(self, now) -> int:
        open_dt = self._market_clock.get_market_open_time(now)
        return self._minutes_of_day(open_dt) + self._prepare_delay_min

    def _close_minute(self, today: str) -> int:
        """조기폐장(13:00 ET)을 반영한 당일 마감 분. 캘린더 미주입 시 16:00."""
        close_str = self.DEFAULT_CLOSE_TIME
        if self._us_mcs is not None:
            close_str = self._us_mcs.get_close_time_str(today) or self.DEFAULT_CLOSE_TIME
        try:
            hh, mm = str(close_str).split(":")
            return int(hh) * 60 + int(mm)
        except (ValueError, AttributeError):
            return 16 * 60

    def _is_eod_window(self, now, today: str) -> bool:
        return self._minutes_of_day(now) >= self._close_minute(today) - self._eod_exit_before_min
