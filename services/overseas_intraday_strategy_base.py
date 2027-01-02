"""해외 장중 전략 공통 베이스 (라이브 paper 경로).

미국장은 웹소켓/분봉이 없어 REST 폴링이 유일한 장중 틱 소스다. 폴링 패스는
`OverseasIntradayTask` 가 심볼당 1회만 돌려 여러 전략에 fan-out 하며, 각 전략은
본 베이스를 상속해 세션 상수 산출(`_build_setup`)과 진입 조건 판정(`_entry_rejection`)을
구현한다. 감시목록·포지션·주문·청산·마켓타이밍 게이트·사이징은
전 전략이 동일하므로 여기서 한 번만 다룬다.

장중 판정에 필요한 당일 값(고/저/현재종가/누적거래량)은 해외 일봉 엔드포인트가
주는 **당일 미완성 봉**과 폴링 틱에서 얻는다. 국내가 `acml_vol` 을 장중 경과
비율로 환산하는 것과 같은 방식으로, 거래량 조건은 `USSessionVolumeService` 가
환산·허들을 담당한다.

**실주문 잠금은 `OverseasOrderExecutionService` 가 단독으로 관장한다.** 본 계층은
broker 의존을 갖지 않으며, live_enabled=False 인 주문 서비스를 주입받으면
would-be 주문만 저널에 남는다.

포지션 상태는 `state_file` 주입 시 파일로 영속화된다(P0-1). 실주문 경로에서는
장중 재시작에 보유·손절가가 사라지면 실계좌 포지션이 방치되므로 필수다.
미주입이면 in-memory 로만 동작한다(기존 paper 배선 호환).
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from common.overseas_types import OverseasExchange
from common.types import ErrorCode
from utils.strategy_state_io import StrategyStateIO


class OverseasIntradayStrategyBase:
    STRATEGY_NAME = "OverseasIntradayStrategy"
    MARKET = "US"
    HISTORY_LIMIT = 60
    EVENT_PREFIX = "overseas_intraday"
    # 청산 지정가 재시도 슬리피지(%). 해외는 지정가만 지원하므로 마지막 폴링가로는
    # 미체결이 날 수 있고, 그대로 두면 손절/EOD 가 오버나이트로 넘어간다.
    EXIT_RETRY_SLIPPAGE_PCT = (-0.3, -1.0)
    # 감시목록이 빈 채로 latch 되면 그날 전략은 통째로 죽는다(진입 후보가 0개).
    # 개장 직후에는 당일 봉이 아직 안 올라오거나 후보 조회가 일시 실패하는 일이
    # 실제로 있어 `session_prepare_delay_min` 만으로는 부족하다. 빈 결과는 고정하지
    # 않고 폴링 패스 기준 이 횟수까지 다시 만들어 본다(1패스 = 기본 60초).
    EMPTY_SESSION_RETRY_PASSES = 10
    # 마감 전 EOD 일괄 청산 대상인지. 멀티데이 보유 전략(RSI2 등)은 False 로 두고
    # `_held_exit_reason` 에서 자체 청산 규칙을 구현한다.
    EOD_EXIT = True

    def __init__(
        self,
        candidate_service,
        stock_query_service,
        order_execution_service,
        session_volume_service=None,
        market_clock=None,
        position_sizing_service=None,
        market_regime_service=None,
        logger: Optional[logging.Logger] = None,
        *,
        top_n: int = 20,
        max_positions: int = 5,
        exchange: OverseasExchange = OverseasExchange.NASD,
        market_timing_gate: bool = True,
        state_file: Optional[str] = None,
        account_equity_provider=None,
    ) -> None:
        self._candidate_service = candidate_service
        self._sqs = stock_query_service
        self._orders = order_execution_service
        self._session = session_volume_service
        self._clock = market_clock
        self._sizing_service = position_sizing_service
        self._regime = market_regime_service
        self._market_timing_gate = market_timing_gate
        self._logger = logger or logging.getLogger(__name__)
        self._top_n = top_n
        self._max_positions = max_positions
        self._default_exchange = exchange

        self._state_file = state_file
        self._state_loaded = False
        # 리스크 기반 사이징용 총자산(USD) 제공자. 미주입이면 고정 슬롯 폴백.
        self._account_equity_provider = account_equity_provider

        self._session_date: Optional[str] = None
        self._watch: Dict[str, Dict[str, Any]] = {}
        self._positions: Dict[str, Dict[str, Any]] = {}
        self._entered_today: set[str] = set()
        self._restored_date: Optional[str] = None
        self._empty_attempt_date: Optional[str] = None
        self._empty_attempts = 0
        self._filter_reasons: Dict[Tuple[str, str], Tuple[str, str]] = {}

    @classmethod
    def default_state_file(cls, root: str = "data") -> str:
        slug = re.sub(r"[^A-Za-z0-9_.-]", "_", cls.STRATEGY_NAME)
        return f"{root}/overseas_intraday_{slug}_state.json"

    # ── 전략별 구현부 ───────────────────────────────────────────────────

    def _build_setup(
        self,
        code: str,
        history: List[Dict[str, Any]],
        today_bar: Optional[Dict[str, Any]],
        trade_date: str,
    ) -> Optional[Dict[str, Any]]:
        """세션 상수를 산출한다. 감시 대상이 아니면 None.

        `history` 는 당일 봉을 제외한 완성봉(오름차순), `today_bar` 는 당일
        미완성 봉(없으면 None)이다.
        """
        raise NotImplementedError

    def _entry_rejection(
        self, setup: Dict[str, Any], price: float, volume: Optional[float], now,
    ) -> Optional[Dict[str, Any]]:
        """진입을 막는 첫 조건과 관측값을 반환한다. None이면 신호 조건 충족."""
        raise NotImplementedError

    def _log_filter(self, stage: str, code: str, trade_date: str, reason: str, **metrics) -> None:
        key = (stage, code)
        state = (trade_date, reason)
        if self._filter_reasons.get(key) == state:
            return
        self._filter_reasons[key] = state
        self._logger.info({
            "event": f"{self.EVENT_PREFIX}_{stage}_filtered", "strategy": self.STRATEGY_NAME,
            "trade_date": trade_date, "code": code, "reason": reason, **metrics,
        })

    def _reject_setup(self, code: str, trade_date: str, reason: str, **metrics) -> None:
        self._log_filter("setup", code, trade_date, reason, **metrics)

    def _stop_price(self, setup: Dict[str, Any], price: float) -> float:
        raise NotImplementedError

    def _entry_reason(self) -> str:
        return f"{self.EVENT_PREFIX}_entry"

    def _held_exit_reason(self, held: Dict[str, Any], price: float, now) -> Optional[str]:
        """손절 외 보유 청산 사유(선택). 청산하지 않으면 None."""
        return None

    def _signal_extras(self, setup: Dict[str, Any], price: float) -> Dict[str, Any]:
        """진입 신호에 실을 전략별 근거값(선택)."""
        return {}

    # ── 세션 ────────────────────────────────────────────────────────────

    async def prepare_session(
        self, trade_date: str, exchange: Optional[OverseasExchange] = None,
    ) -> int:
        """당일 감시 목록을 만든다. 같은 거래일 재호출은 no-op. 반환: 감시 종목 수.

        **빈 감시목록은 latch 하지 않는다** — 감시가 0개면 그날 진입 판정 자체가
        돌지 않으므로, 개장 직후의 일시적 실패(당일 봉 미생성·후보 조회 실패)를
        고정하면 전략이 하루 통째로 죽는다. `EMPTY_SESSION_RETRY_PASSES` 회까지
        다음 폴링 패스에서 다시 만든다. 상태 복원은 거래일당 1회만 수행한다 —
        재시도 패스마다 복원하면 그 사이 청산된 보유가 파일에서 되살아난다.
        """
        if self._empty_attempt_date != trade_date:
            self._empty_attempt_date = trade_date
            self._empty_attempts = 0
        if self._session_date == trade_date and self._state_loaded and (
            self._watch or self._empty_attempts >= self.EMPTY_SESSION_RETRY_PASSES
        ):
            return len(self._watch)
        self._empty_attempts += 1

        await self.restore_session(trade_date)

        ex = exchange or self._default_exchange
        candidates = await self._candidate_service.get_candidates(
            ex,
            top_n=0,
        )

        # 거래대금 내림차순 풀에서 전략 셋업을 통과한 종목으로 감시 한도를 채운다.
        # 상위 적격 N개가 채워지면 이후 순위는 평가할 필요가 없다.
        watch: Dict[str, Dict[str, Any]] = {}
        evaluated = 0
        for cand in candidates or []:
            code = cand.get("code")
            if not code:
                continue
            evaluated += 1
            setup = await self._prepare_one(code, trade_date, ex)
            if setup:
                setup["exchange"] = ex
                setup["name"] = cand.get("name", code)
                watch[code] = setup
                if self._top_n > 0 and len(watch) >= self._top_n:
                    break

        self._session_date = trade_date
        self._watch = watch
        self._logger.info({
            "event": f"{self.EVENT_PREFIX}_session", "strategy": self.STRATEGY_NAME,
            "trade_date": trade_date, "exchange": ex.value,
            "candidates": len(candidates or []), "watch": len(watch),
            "evaluated": evaluated, "watch_codes": list(watch),
            "restored_positions": len(self._positions),
            "attempt": self._empty_attempts,
        })
        self._persist_state()
        return len(watch)

    # ── 상태 영속화 (P0-1) ──────────────────────────────────────────────

    async def restore_session(self, trade_date: str) -> None:
        """후보 조회 없이 보유와 주문 날짜를 복원한다. 마감 직전 재기동 청산에도 사용한다."""
        if self._restored_date != trade_date:
            await self._restore_state(trade_date)
            self._restored_date = trade_date
        # 후보 조회가 실패해도 보유 주문은 오늘 기준으로 대사한다. 전일 셋업은 재사용하지 않는다.
        if self._session_date != trade_date:
            self._session_date = trade_date
            self._watch = {}

    async def _restore_state(self, trade_date: str) -> None:
        """저장된 포지션/진입이력을 복원한다.

        **전일 포지션은 버리지 않는다** — 저장된 세션 날짜가 오늘이 아니어도 보유는
        그대로 복원하고 경고를 남긴다. 전일 EOD 청산이 실패했다면 실계좌에는 그
        포지션이 남아 있으므로, 시스템이 잊으면 손절도 청산도 돌지 않는다.
        반면 `entered_today`(당일 재진입 방지)는 날이 바뀌면 초기화한다.
        """
        self._state_loaded = True
        self._positions = {}
        self._entered_today = set()
        if not self._state_file:
            return
        try:
            data = await StrategyStateIO.load(self._state_file)
        except Exception as e:
            self._logger.warning({"event": f"{self.EVENT_PREFIX}_state_load_failed",
                                  "strategy": self.STRATEGY_NAME,
                                  "file": self._state_file, "error": str(e)})
            return
        if not isinstance(data, dict):
            return

        saved_date = str(data.get("session_date") or "")
        positions = data.get("positions") or {}
        if isinstance(positions, dict):
            for code, held in positions.items():
                restored = self._deserialize_position(held)
                if restored is not None:
                    self._positions[str(code)] = restored

        if saved_date == trade_date:
            entered = data.get("entered_today") or []
            if isinstance(entered, list):
                self._entered_today = {str(c) for c in entered}
        elif self._positions and not self.EOD_EXIT:
            # 멀티데이 보유 전략은 이월이 정상이다 — 경고 대신 기록만 남긴다.
            self._logger.info({
                "event": f"{self.EVENT_PREFIX}_positions_carried",
                "strategy": self.STRATEGY_NAME, "saved_date": saved_date,
                "trade_date": trade_date, "codes": sorted(self._positions),
            })
        elif self._positions:
            self._logger.warning({
                "event": f"{self.EVENT_PREFIX}_stale_positions_restored",
                "strategy": self.STRATEGY_NAME, "saved_date": saved_date,
                "trade_date": trade_date, "codes": sorted(self._positions),
                "detail": "전일 청산되지 않은 보유가 있다 — 실계좌 확인 필요",
            })

    def _deserialize_position(self, held) -> Optional[Dict[str, Any]]:
        if not isinstance(held, dict):
            return None
        try:
            exchange = OverseasExchange(str(held.get("exchange") or self._default_exchange.value))
        except ValueError:
            exchange = self._default_exchange
        qty = int(self._f(held.get("qty")))
        entry = self._f(held.get("entry_price"))
        if qty <= 0 or entry <= 0:
            return None
        restored = {
            "qty": qty,
            "entry_price": entry,
            "stop_price": self._f(held.get("stop_price")),
            "last_price": self._f(held.get("last_price")) or entry,
            "exchange": exchange,
            "entry_date": str(held.get("entry_date") or ""),
            "peak_price": self._f(held.get("peak_price")) or entry,
        }
        pending_exit = held.get("pending_exit")
        if isinstance(pending_exit, dict) and pending_exit:
            restored["pending_exit"] = dict(pending_exit)
        if held.get("order_no") or held.get("pending_fill"):
            restored.update(self._order_fields(
                str(held.get("order_no") or ""), int(self._f(held.get("order_qty"))) or qty,
                str(held.get("order_limit") or ""), bool(held.get("pending_fill")),
            ))
            if held.get("entry_canceled"):
                restored["entry_canceled"] = True
        return restored

    @staticmethod
    def _order_fields(order_no: str, order_qty: int, order_limit: str,
                      pending_fill: bool) -> Dict[str, Any]:
        """브로커 진입 주문 추적 필드 — 접수 ≠ 체결이라 체결내역으로 확정할 때 쓴다."""
        return {"order_no": order_no, "order_qty": order_qty,
                "order_limit": order_limit, "pending_fill": pending_fill}

    def _serialize_state(self) -> Dict[str, Any]:
        return {
            "strategy": self.STRATEGY_NAME,
            "session_date": self._session_date,
            "positions": {
                code: {
                    "qty": held["qty"],
                    "entry_price": held["entry_price"],
                    "stop_price": held["stop_price"],
                    "last_price": held.get("last_price"),
                    "exchange": held["exchange"].value if hasattr(held["exchange"], "value")
                    else str(held["exchange"]),
                    "entry_date": held.get("entry_date"),
                    "peak_price": held.get("peak_price"),
                    **({k: held.get(k) for k in ("order_no", "order_qty", "order_limit",
                                                 "pending_fill")}
                       if held.get("order_no") or held.get("pending_fill") else {}),
                    **({"entry_canceled": True} if held.get("entry_canceled") else {}),
                    **({"pending_exit": held["pending_exit"]}
                       if held.get("pending_exit") else {}),
                }
                for code, held in self._positions.items()
            },
            "entered_today": sorted(self._entered_today),
        }

    def _persist_state(self) -> None:
        """백그라운드 atomic save. 저장 실패가 매매를 막지 않도록 예외는 흡수한다."""
        if not self._state_file:
            return
        try:
            StrategyStateIO.schedule_save(self._state_file, self._serialize_state())
        except Exception as e:
            self._logger.warning({"event": f"{self.EVENT_PREFIX}_state_save_failed",
                                  "strategy": self.STRATEGY_NAME, "error": str(e)})

    async def flush_state(self) -> None:
        """대기 중인 상태 저장을 모두 반영한다(graceful shutdown / 테스트용)."""
        if not self._state_file:
            return
        await StrategyStateIO.flush_pending()

    async def _prepare_one(
        self, code: str, trade_date: str, exchange: OverseasExchange,
    ) -> Optional[Dict[str, Any]]:
        try:
            resp = await self._sqs.get_recent_daily_ohlcv(
                code, limit=self.HISTORY_LIMIT, exchange=exchange,
            )
        except Exception as e:
            self._logger.warning({"event": f"{self.EVENT_PREFIX}_ohlcv_error",
                                  "strategy": self.STRATEGY_NAME, "code": code, "error": str(e)})
            return None
        if not resp or resp.rt_cd != ErrorCode.SUCCESS.value or not resp.data:
            self._reject_setup(code, trade_date, "daily_data_unavailable")
            return None
        history, today_bar = self._split_today(resp.data, trade_date)
        try:
            setup = self._build_setup(code, history, today_bar, trade_date)
        except Exception as e:
            self._logger.warning({"event": f"{self.EVENT_PREFIX}_setup_error",
                                  "strategy": self.STRATEGY_NAME, "code": code, "error": str(e)})
            return None
        if setup is not None:
            self._filter_reasons.pop(("setup", code), None)
            self._seed_session_range(setup, today_bar)
        return setup

    def _seed_session_range(self, setup: Dict[str, Any], today_bar) -> None:
        """당일 미완성 봉으로 세션 고/저를 시드한다(없으면 첫 틱에서 시작)."""
        high = self._f((today_bar or {}).get("high"))
        low = self._f((today_bar or {}).get("low"))
        setup["session_high"] = high if high > 0 else None
        setup["session_low"] = low if low > 0 else None

    def _update_session_range(self, setup: Dict[str, Any], price: float) -> None:
        """폴링 틱으로 세션 고/저를 갱신한다.

        한계: 폴링 간격(기본 60초) 사이의 극값은 관측되지 않는다. 캔들 상대위치를
        쓰는 전략(PP/OSB)은 **관측된** 고/저 기준으로 판정하므로 dry-run(완성봉)
        결과와 완전히 일치하지 않는다 — 해외는 분봉이 없어 이보다 촘촘한 소스가 없다.
        """
        cur_high = setup.get("session_high")
        cur_low = setup.get("session_low")
        setup["session_high"] = price if cur_high is None else max(cur_high, price)
        setup["session_low"] = price if cur_low is None else min(cur_low, price)

    def _relative_position(self, setup: Dict[str, Any], price: float) -> float:
        """세션 레인지 내 현재가 위치 [0,1]. 레인지가 없으면 1.0(제약 없음)."""
        high = setup.get("session_high")
        low = setup.get("session_low")
        if high is None or low is None:
            return 1.0
        rng = high - low
        if rng <= 0:
            return 1.0
        return (price - low) / rng


    @staticmethod
    def _split_today(
        rows: List[Dict[str, Any]], trade_date: str,
    ) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """장중에는 마지막 행이 당일 미완성 봉이다 — 완성봉 계산에서 분리한다."""
        if rows and str(rows[-1].get("date") or "") == str(trade_date):
            return rows[:-1], rows[-1]
        return rows, None

    def watch_codes(self) -> List[str]:
        """폴링 대상 = 감시목록 + 보유 종목.

        전일에서 이어진 보유는 오늘 감시목록에 없을 수 있다 — 틱이 오지 않으면
        손절·청산이 돌지 않는다.
        """
        codes = list(self._watch.keys())
        codes.extend(code for code in self._positions if code not in self._watch)
        return codes

    def prioritize_entry_quotes(self, now, trade_date: str) -> bool:
        """짧은 진입 시간 창을 사용하는 전략만 우선 조회를 요청한다."""
        return False

    def get_state(self) -> Dict[str, Any]:
        return {
            "strategy": self.STRATEGY_NAME,
            "session_date": self._session_date,
            "watch": self._watch,
            "positions": self._positions,
            "entered_today": sorted(self._entered_today),
        }

    # ── 틱 판정 ─────────────────────────────────────────────────────────

    async def on_price(
        self, code: str, price: float, volume: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """폴링 틱 1건을 판정해 주문까지 수행한다. 주문이 없으면 None."""
        px = self._f(price)
        if px <= 0:
            return None

        setup = self._watch.get(code)
        if setup is not None:
            self._update_session_range(setup, px)

        held = self._positions.get(code)
        if held is not None:
            if setup is not None and code not in self._entered_today:
                self._log_filter("entry", code, self._session_date or "", "already_held")
            held["last_price"] = px
            if held.get("pending_fill") and not await self._settle_pending_fill(
                    code, held, closing=False):
                return None
            if held.get("pending_exit"):
                # 이미 청산을 결정했다 — 체결 확인 후 미완이면 새 폴링가로 다시 낸다.
                return await self._exit(code, px, reason=held["pending_exit"]["reason"])
            if px <= held["stop_price"]:
                return await self._exit(code, px, reason="stop")
            now = self._clock.get_current_kst_time() if self._clock is not None else None
            reason = self._held_exit_reason(held, px, now)
            if reason:
                return await self._exit(code, px, reason=reason)
            return None

        if setup is None:
            return None
        if code in self._entered_today:
            self._log_filter("entry", code, self._session_date or "", "already_entered_today")
            return None
        now = self._clock.get_current_kst_time() if self._clock is not None else None
        rejection = self._entry_rejection(setup, px, volume, now)
        if rejection is not None:
            self._log_filter("entry", code, self._session_date or "", price=px, volume=volume, **rejection)
            return None
        self._filter_reasons.pop(("entry", code), None)
        if not await self._is_regime_ok(code):
            return None
        if len(self._positions) >= self._max_positions:
            self._logger.info({"event": f"{self.EVENT_PREFIX}_entry_blocked",
                               "strategy": self.STRATEGY_NAME, "code": code,
                               "trade_date": self._session_date, "reason": "max_positions",
                               "max_positions": self._max_positions, "price": px})
            return None
        return await self._enter(code, px, setup)

    async def _is_regime_ok(self, code: str) -> bool:
        """미국장 국면 게이트. 조회 실패는 fail-closed. 청산은 이 게이트를 거치지 않는다."""
        if self._regime is None or not self._market_timing_gate:
            return True
        try:
            snap = await self._regime.classify(self.MARKET)
        except Exception as e:
            self._logger.warning({"event": f"{self.EVENT_PREFIX}_regime_error",
                                  "strategy": self.STRATEGY_NAME, "code": code, "error": str(e)})
            return False
        if snap.is_rising:
            return True
        self._logger.info({
            "event": f"{self.EVENT_PREFIX}_entry_blocked", "strategy": self.STRATEGY_NAME,
            "code": code, "trade_date": self._session_date, "reason": "market_timing", "regime": snap.regime_label,
            "fail_detail": snap.fail_detail,
        })
        return False

    @staticmethod
    def _is_would_be_order(report) -> bool:
        """주문번호 부재만으로는 시뮬레이션인지 판단할 수 없다."""
        raw = report if isinstance(report, dict) else getattr(report, "raw", None)
        return isinstance(raw, dict) and raw.get("would_be") is True

    async def _enter(
        self, code: str, price: float, setup: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        # 손절가를 먼저 구한다 — 리스크 기반 사이징의 분모(손절 거리)이므로
        # 수량 뒤에 계산하면 고정 슬롯으로만 살 수 있다.
        stop_price = self._stop_price(setup, price)
        qty = self._resolve_qty(price, stop_price=stop_price)
        if qty <= 0:
            self._log_filter("order", code, self._session_date or "", "zero_quantity", price=price)
            return None
        signal = {
            "strategy": self.STRATEGY_NAME,
            "code": code,
            "name": setup.get("name", code),
            "action": "BUY",
            "date": self._session_date,
            "entry_price": price,
            "stop_price": stop_price,
            "reason": self._entry_reason(),
        }
        signal.update(self._signal_extras(setup, price))
        resp = await self._orders.place_entry(
            code=code, qty=qty, limit_price=price,
            exchange=setup["exchange"], signal=signal,
        )
        if getattr(resp, "rt_cd", None) != ErrorCode.SUCCESS.value:
            self._logger.warning({"event": f"{self.EVENT_PREFIX}_entry_rejected",
                                  "strategy": self.STRATEGY_NAME, "code": code,
                                  "msg": getattr(resp, "msg1", "")})
            return None
        self._positions[code] = {
            "qty": qty, "entry_price": price, "stop_price": stop_price,
            "last_price": price, "exchange": setup["exchange"],
            "entry_date": self._session_date or "", "peak_price": price,
        }
        # 브로커 주문번호가 있으면 실제 접수된 지정가다 — 체결은 체결내역으로 확인한다.
        # 명시적인 would-be만 즉시 보유로 본다. 주문번호 누락은 체결 미확인 상태로 유지한다.
        report = getattr(resp, "data", None)
        order_no = str(getattr(report, "broker_order_no", "") or "").strip()
        if order_no or not self._is_would_be_order(report):
            self._positions[code].update(self._order_fields(
                order_no, qty, str(getattr(report, "limit_price", "") or price), True,
            ))
            if not order_no:
                self._logger.warning({"event": f"{self.EVENT_PREFIX}_entry_order_unknown",
                                      "strategy": self.STRATEGY_NAME, "code": code,
                                      "detail": "주문번호 누락 — 브로커 주문내역 확인 필요; 추가 주문 보류"})
        self._entered_today.add(code)
        self._persist_state()
        return signal

    async def _exit(self, code: str, price: float, *, reason: str) -> Optional[Dict[str, Any]]:
        held = self._positions.get(code)
        if held is None:
            return None
        if held.get("pending_fill") and not await self._settle_pending_fill(
                code, held, closing=True):
            return None
        if held.get("pending_exit") and await self._settle_pending_exit(code, held) != "open":
            return None
        entry = held["entry_price"]
        signal = {
            "strategy": self.STRATEGY_NAME,
            "code": code,
            "action": "SELL",
            "date": self._session_date,
            "entry_price": entry,
            "exit_price": price,
            "exit_reason": reason,
            "realized_pct": (price / entry - 1) * 100.0 if entry > 0 else 0.0,
        }
        placed = await self._place_exit_with_retry(code, held, price, reason, signal)
        if placed is None:
            # 포지션을 지우지 않는다 — 실계좌엔 그대로 남아 있으므로 다음 틱/EOD 에
            # 다시 시도돼야 한다. 조용히 잊으면 손절 없는 오버나이트가 된다.
            self._logger.error({
                "event": f"{self.EVENT_PREFIX}_exit_failed",
                "strategy": self.STRATEGY_NAME, "code": code, "reason": reason,
                "detail": "청산 주문이 모두 거부됐다 — 실계좌 포지션 확인 필요",
            })
            return None
        filled_price, resp = placed
        signal["exit_price"] = filled_price
        entry = held["entry_price"]
        signal["realized_pct"] = (filled_price / entry - 1) * 100.0 if entry > 0 else 0.0
        # 브로커 주문번호가 있으면 접수일 뿐이다 — 체결 확인 전까지 보유를 지우지 않는다.
        report = getattr(resp, "data", None)
        order_no = str(getattr(report, "broker_order_no", "") or "").strip()
        if order_no or not self._is_would_be_order(report):
            held["pending_exit"] = {
                "order_no": order_no, "qty": held["qty"], "reason": reason,
                "limit": str(getattr(report, "limit_price", "") or filled_price),
                "date": self._session_date or "",
            }
            if not order_no:
                self._logger.warning({"event": f"{self.EVENT_PREFIX}_exit_order_unknown",
                                      "strategy": self.STRATEGY_NAME, "code": code,
                                      "detail": "주문번호 누락 — 브로커 주문내역 확인 필요; 재매도 보류"})
        else:
            self._positions.pop(code, None)
        self._persist_state()
        return signal

    async def _lookup_filled(self, code: str, order_no: str, exchange, order_date: str) -> Optional[int]:
        """주문번호의 누적 체결수량. 조회 실패는 None(모름)."""
        try:
            filled = await self._orders.get_order_filled_qty(
                code=code, order_no=order_no, exchange=exchange, order_date=order_date,
            )
        except Exception as e:
            self._logger.warning({"event": f"{self.EVENT_PREFIX}_fill_lookup_error",
                                  "strategy": self.STRATEGY_NAME, "code": code, "error": str(e)})
            return None
        return None if filled is None else int(filled)

    async def _settle_pending_exit(self, code: str, held: Dict[str, Any]) -> str:
        """접수된 청산 주문을 체결내역으로 정리한다.

        반환: "closed"(전량 체결), "waiting"(조회 불명/취소 거부),
        "open"(확인된 잔량을 새 가격으로 청산). 주문번호가 없으면 대기한다.
        전일 DAY 주문은 취소 없이 대사한다.
        """
        pending = held["pending_exit"]
        if not pending.get("order_no"):
            return "waiting"
        sell_qty = int(pending.get("qty") or held["qty"])
        filled = await self._lookup_filled(
            code, pending["order_no"], held["exchange"], pending.get("date") or "")
        if filled is None:
            return "waiting"
        if filled >= sell_qty:
            self._positions.pop(code, None)
            self._persist_state()
            self._logger.info({"event": f"{self.EVENT_PREFIX}_exit_filled",
                               "strategy": self.STRATEGY_NAME, "code": code,
                               "order_no": pending["order_no"], "confirmed": True})
            return "closed"
        if pending.get("date") == self._session_date and not pending.get("canceled"):
            resp = await self._orders.cancel_order(
                code=code, order_no=pending["order_no"], exchange=held["exchange"],
                qty=sell_qty - filled, limit_price=pending.get("limit") or "",
            )
            if getattr(resp, "rt_cd", None) != ErrorCode.SUCCESS.value:
                self._logger.warning({
                    "event": f"{self.EVENT_PREFIX}_exit_cancel_rejected",
                    "strategy": self.STRATEGY_NAME, "code": code, "filled": filled,
                    "sell_qty": sell_qty, "msg": getattr(resp, "msg1", ""),
                })
                return "waiting"
            # 취소 응답 전 체결이 추가될 수 있다. 성공 후 반드시 한 번 더 조회한다.
            pending["canceled"] = True
            self._persist_state()
            filled = await self._lookup_filled(
                code, pending["order_no"], held["exchange"], pending.get("date") or "")
            if filled is None:
                return "waiting"
            if filled >= sell_qty:
                self._positions.pop(code, None)
                self._persist_state()
                return "closed"
        held["qty"] = held["qty"] - filled
        held.pop("pending_exit", None)
        self._persist_state()
        self._logger.warning({
            "event": f"{self.EVENT_PREFIX}_exit_unfilled", "strategy": self.STRATEGY_NAME,
            "code": code, "order_no": pending["order_no"], "filled": filled,
            "remaining": held["qty"],
        })
        return "open"

    async def _settle_pending_fill(self, code: str, held: Dict[str, Any], *, closing: bool) -> bool:
        """미확정 진입을 체결내역으로 정리한다. False 면 매도할 보유가 없다(정리·보류).

        - 주문번호 누락: 브로커 주문내역 확인 전까지 추가 주문 없이 대기한다.
        - 조회 실패(None): 취소 확정 후에는 최종 체결수량 확인까지 보유를 유지하며 대기한다.
          그 외에는 종전처럼 주문 수량을 보유로 본다 — 실제 보유의 손절을 멈추지 않는다.
        - 전량 체결: 확정. 전일 주문(DAY 만료): 체결분만 확정, 0주면 정리.
        - 당일 미완: `closing`(손절/청산 시점)이면 잔량을 취소하고 체결분만 남긴다.
          취소가 거부되면 그 사이 체결됐을 수 있어 보유를 유지하고 다음 틱에 다시 본다.
        """
        if not held.get("order_no"):
            return False
        filled = await self._lookup_filled(
            code, held["order_no"], held["exchange"], held.get("entry_date") or "")
        if filled is None:
            return not held.get("entry_canceled")
        order_qty = int(held.get("order_qty") or held["qty"])
        if filled >= order_qty:
            self._confirm_fill(code, held, order_qty)
            return True
        expired = bool(held.get("entry_date")) and held.get("entry_date") != self._session_date
        if not expired and not closing and not held.get("entry_canceled"):
            return True
        if not expired and not held.get("entry_canceled"):
            resp = await self._orders.cancel_order(
                code=code, order_no=held["order_no"], exchange=held["exchange"],
                qty=order_qty - filled, limit_price=held.get("order_limit") or "",
            )
            if getattr(resp, "rt_cd", None) != ErrorCode.SUCCESS.value:
                self._logger.warning({
                    "event": f"{self.EVENT_PREFIX}_entry_cancel_rejected",
                    "strategy": self.STRATEGY_NAME, "code": code, "filled": filled,
                    "order_qty": order_qty, "msg": getattr(resp, "msg1", ""),
                })
                return False
            # 취소 응답 전 추가 체결이 생길 수 있다. 취소 사실을 먼저 저장하고 재조회한다.
            held["entry_canceled"] = True
            self._persist_state()
            filled = await self._lookup_filled(
                code, held["order_no"], held["exchange"], held.get("entry_date") or "")
            if filled is None:
                return False
        if filled > 0:
            self._confirm_fill(code, held, min(filled, order_qty))
            return True
        self._positions.pop(code, None)
        self._persist_state()
        self._logger.warning({
            "event": f"{self.EVENT_PREFIX}_entry_unfilled", "strategy": self.STRATEGY_NAME,
            "code": code, "order_no": held["order_no"], "order_qty": order_qty,
            "detail": "만료된 미체결 진입" if expired else "미체결 진입 주문 취소",
        })
        return False

    def _confirm_fill(self, code: str, held: Dict[str, Any], qty: int) -> None:
        held["qty"] = qty
        held["pending_fill"] = False
        held.pop("entry_canceled", None)
        self._persist_state()
        self._logger.info({"event": f"{self.EVENT_PREFIX}_entry_filled",
                           "strategy": self.STRATEGY_NAME, "code": code, "qty": qty,
                           "order_qty": held.get("order_qty")})

    async def _place_exit_with_retry(
        self, code: str, held: Dict[str, Any], price: float, reason: str,
        signal: Dict[str, Any],
    ) -> Optional[Tuple[float, Any]]:
        """청산 지정가를 단계적으로 낮춰 재시도한다. (성사된 지정가, 응답) 반환(실패 None).

        해외는 지정가 주문만 지원해 국내처럼 시장가 폴백이 없다. 마지막 폴링가는
        60초 전 가격일 수 있어 급락 구간에서는 체결되지 않으므로, 거부되면
        슬리피지를 허용한 지정가로 다시 낸다.
        """
        attempts = [price] + [
            price * (1 + pct / 100.0) for pct in self.EXIT_RETRY_SLIPPAGE_PCT
        ]
        for attempt_no, limit_price in enumerate(attempts):
            resp = await self._orders.place_exit(
                code=code, qty=held["qty"], limit_price=limit_price, reason=reason,
                exchange=held["exchange"], signal=signal,
            )
            if getattr(resp, "rt_cd", None) == ErrorCode.SUCCESS.value:
                return limit_price, resp
            self._logger.warning({
                "event": f"{self.EVENT_PREFIX}_exit_rejected",
                "strategy": self.STRATEGY_NAME, "code": code, "reason": reason,
                "attempt": attempt_no + 1, "limit_price": limit_price,
                "msg": getattr(resp, "msg1", ""),
            })
        return None

    def mark_price(self, code: str, price: float) -> None:
        """보유 종목의 최근가만 갱신한다(진입·청산 판정 없음). EOD 재시도 직전 시세 반영용."""
        held = self._positions.get(code)
        px = self._f(price)
        if held is not None and px > 0:
            held["last_price"] = px

    async def close_all(self, *, reason: str = "eod") -> List[Dict[str, Any]]:
        """보유 전량을 마지막 폴링가로 청산한다(마감 전 EOD 청산용).

        멀티데이 보유 전략(`EOD_EXIT=False`)은 EOD 청산을 건너뛴다.
        """
        actions: List[Dict[str, Any]] = []
        if reason == "eod" and not self.EOD_EXIT:
            return actions
        for code in list(self._positions.keys()):
            held = self._positions[code]
            action = await self._exit(
                code, held.get("last_price") or held["entry_price"], reason=reason,
            )
            if action:
                actions.append(action)
        return actions

    # ── 보조 ────────────────────────────────────────────────────────────

    def _volume_rejection(self, setup: Dict[str, Any], volume: Optional[float], now,
                          *, multiplier: float) -> Optional[Dict[str, Any]]:
        """환산 거래량 + 오전 실거래량 하한 판정. 재료가 없으면 진입하지 않는다."""
        if volume is None or self._session is None or now is None:
            return {"reason": "volume_or_session_unavailable"}
        return self._session.rejection(
            actual_volume=volume,
            avg_volume=setup.get("avg_volume", 0.0),
            base_multiplier=multiplier,
            now=now,
            trade_date=self._session_date or "",
        )

    def _account_equity(self) -> Optional[float]:
        """총자산(USD). 조회 실패는 None 으로 흡수해 고정 슬롯 폴백을 태운다."""
        if self._account_equity_provider is None:
            return None
        try:
            equity = self._account_equity_provider()
        except Exception as e:
            self._logger.warning({"event": f"{self.EVENT_PREFIX}_equity_error",
                                  "strategy": self.STRATEGY_NAME, "error": str(e)})
            return None
        try:
            equity = float(equity) if equity is not None else None
        except (TypeError, ValueError):
            return None
        return equity if (equity and equity > 0) else None

    def _resolve_qty(self, price: float, stop_price: Optional[float] = None) -> int:
        """사이징 미주입 시 1주(최소 단위)로 진입한다.

        총자산은 `account_equity_provider` 로 주입된 경우에만 넘긴다 — 없으면
        사이징 서비스가 고정 슬롯으로 폴백한다.
        """
        if self._sizing_service is None:
            return 1
        try:
            sized = self._sizing_service.size(
                limit_price_usd=price,
                stop_price_usd=stop_price,
                account_equity_usd=self._account_equity(),
            )
        except Exception as e:
            self._logger.warning({"event": f"{self.EVENT_PREFIX}_sizing_error",
                                  "strategy": self.STRATEGY_NAME, "error": str(e)})
            return 0
        try:
            return int(sized.get("qty") or 0)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _f(x) -> float:
        try:
            return float(x or 0)
        except (TypeError, ValueError):
            return 0.0
