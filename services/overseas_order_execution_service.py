# services/overseas_order_execution_service.py
"""해외 VBO 게이팅 주문 실행 서비스 (Phase 4).

sized 신호(수량 산출 완료) → 지정가 매수/매도 주문 경로. 사이징은
`OverseasPositionSizingService` 가 별도로 담당하며, 본 서비스는 이미 산출된 qty 를
받아 주문만 낸다(단일 책임).

**핵심 안전 계약 — 구조적 실주문 잠금:**
`live_enabled=False`(기본)에서는 broker 주문 메서드를 **절대 호출하지 않고** would-be
주문 레코드만 반환한다(`signal_source="overseas_paper"`). `live_enabled=True` 일 때만
실호출한다. 이 플래그를 켜는 유일한 주체는 dry-run 검증 + Phase 5
canary/kill-switch/reconcile 다.

주: 과거 이 자리에 있던 "해외 주문 TR 은 실전(모의 없음)만 존재" 기술은 stale 이다.
#606 에서 모의 미지원인 주간거래(TTTS603x) → 정규장(TTTT100xU) 으로 전환하며
`tr_ids_config.yaml` 에 VTTT... 모의 쌍이 추가됐고 `trid_provider` 가
`is_paper_trading` 으로 분기한다. 다만 모의 서버가 해외 주문을 실제로 수락하는지는
미검증 — `scripts/probe_overseas_paper_order.py` 참고.

스케줄러/factory 배선(자동 발사)은 Phase 5 소관 — 본 서비스는 테스트된 게이팅
컴포넌트로만 제공된다.

웹 수동 주문 라우트(`POST /api/overseas/order`)도 kill-switch/저널 게이팅을 얻기 위해
이 서비스를 재사용한다(`live_enabled=True` 전용 인스턴스). 자동 전략 경로는 별도
인스턴스라 `live_enabled=False` 잠금이 그대로 유지된다. 저널 기록이 섞이지 않도록
`journal_strategy_name` 으로 경로를 구분한다.

**모의계좌 실주문 (`paper_account_orders=True`)**: 실계좌 잠금은 그대로 두고, 앱이
**모의투자 모드일 때만** 자동 전략 주문을 KIS 모의계좌로 실제 전송한다. 모드는 주문마다
`is_paper_trading_provider` 로 다시 확인한다(웹에서 실전 전환 후 남은 인스턴스가 실계좌로
쏘지 않도록). 조회 실패·broker 미주입이면 would-be 로 떨어진다(fail-closed).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation
from typing import Any, Callable, Dict, Optional

from common.overseas_types import OverseasExchange, OverseasOrderReport
from common.types import ErrorCode, ResCommonResponse
from services.notification_service import NotificationCategory, NotificationLevel
from services.overseas_fill_reconcile_service import OverseasFillReconcileService


class OverseasOrderExecutionService:
    SIGNAL_SOURCE_LIVE = "overseas_live"
    SIGNAL_SOURCE_PAPER = "overseas_paper"
    SIGNAL_SOURCE_PAPER_ACCOUNT = "overseas_paper_account"

    def __init__(
        self,
        broker,
        *,
        live_enabled: bool = False,
        default_exchange: OverseasExchange = OverseasExchange.NASD,
        journal=None,
        trade_repository=None,
        kill_switch=None,
        risk_gate=None,
        open_position_count_provider=None,
        notification_service=None,
        journal_strategy_name: str = "LarryWilliamsVBO_overseas",
        strategy_metadata: Optional[Dict[str, Dict[str, str]]] = None,
        logger: Optional[logging.Logger] = None,
        paper_account_orders: bool = False,
        is_paper_trading_provider: Optional[Callable[[], bool]] = None,
        paper_signal_source: str = SIGNAL_SOURCE_PAPER,
    ) -> None:
        # broker 는 live_enabled=True 일 때만 필요. paper 모드에선 None 허용(구조적 잠금).
        self._broker = broker
        self._live_enabled = bool(live_enabled)
        self._default_exchange = default_exchange
        self._journal = journal
        self._notification_service = notification_service
        # 해외 전용 리스크 게이트(USD→KRW 환산 후 RiskGateConfig 한도 적용).
        # kill_switch 와 마찬가지로 live 실주문 직전에만 적용된다.
        self._risk_gate = risk_gate
        self._open_position_count_provider = open_position_count_provider
        # USD 원장. 주입되면 접수 성공한 주문을 lot 으로 남긴다(미주입이면 무동작).
        self._ledger = trade_repository
        # 저널 상 경로 구분(자동 VBO / 수동 주문). 소비 측이 섞어 읽지 않도록 한다.
        self._journal_strategy_name = journal_strategy_name
        self._strategy_metadata = {
            str(name): dict(metadata)
            for name, metadata in (strategy_metadata or {}).items()
        }
        # live 실주문 직전 차단 게이트(check_orders_allowed). paper 모드는 실주문이 없어 미적용.
        self._kill_switch = kill_switch
        self._paper_account_orders = bool(paper_account_orders)
        self._paper_signal_source = paper_signal_source
        self._is_paper_trading_provider = is_paper_trading_provider
        self._logger = logger or logging.getLogger(__name__)

    def _paper_account_active(self) -> bool:
        """모의계좌 실주문 여부. 주문마다 모드를 다시 확인하고, 실패는 would-be(fail-closed)."""
        if not self._paper_account_orders or self._broker is None:
            return False
        if self._is_paper_trading_provider is None:
            return False
        try:
            return self._is_paper_trading_provider() is True
        except Exception as e:
            self._logger.warning({"event": "overseas_paper_mode_check_error", "error": str(e)})
            return False

    def _source(self, paper_account: bool) -> str:
        if self._live_enabled:
            return self.SIGNAL_SOURCE_LIVE
        return self.SIGNAL_SOURCE_PAPER_ACCOUNT if paper_account else self._paper_signal_source

    async def place_entry(
        self,
        *,
        code: str,
        qty: int,
        limit_price: float,
        exchange: Optional[OverseasExchange] = None,
        signal: Optional[Dict[str, Any]] = None,
    ) -> ResCommonResponse:
        """지정가 매수 주문(게이팅). live_enabled=False 면 would-be 만 반환."""
        return await self._place(
            code=code, qty=qty, limit_price=limit_price, side="buy",
            exchange=exchange, signal=signal, exit_reason=None,
        )

    async def place_exit(
        self,
        *,
        code: str,
        qty: int,
        limit_price: float,
        reason: str = "",
        exchange: Optional[OverseasExchange] = None,
        signal: Optional[Dict[str, Any]] = None,
    ) -> ResCommonResponse:
        """지정가 매도(청산) 주문(게이팅). live_enabled=False 면 would-be 만 반환."""
        return await self._place(
            code=code, qty=qty, limit_price=limit_price, side="sell",
            exchange=exchange, signal=signal, exit_reason=reason,
        )

    def _broker_route_active(self) -> bool:
        return self._broker is not None and (self._live_enabled or self._paper_account_active())

    async def get_order_filled_qty(
        self, *, code: str, order_no: str, exchange: Optional[OverseasExchange], order_date: str,
    ) -> Optional[int]:
        """주문번호의 누적 체결수량. 조회 실패·주문 미표시·브로커 경로 없음은 None(모름).

        모름을 0(미체결)으로 단정하면 실제 보유를 잊는다. 조회 기준일(현지/한국)이 불확실해
        주문일 앞뒤 하루를 함께 본다(`probe_overseas_paper_order` 와 같은 창).
        """
        if not order_no or not self._broker_route_active():
            return None
        try:
            day = datetime.strptime(str(order_date), "%Y%m%d")
        except ValueError:
            return None
        try:
            resp = await self._broker.inquire_overseas_ccnl(
                symbol=str(code).upper(), exchange=exchange or self._default_exchange,
                start_date=(day - timedelta(days=1)).strftime("%Y%m%d"),
                end_date=(day + timedelta(days=1)).strftime("%Y%m%d"),
            )
        except Exception as e:
            self._logger.warning({"event": "overseas_order_fill_lookup_error",
                                  "code": code, "order_no": order_no, "error": str(e)})
            return None
        if getattr(resp, "rt_cd", None) != ErrorCode.SUCCESS.value:
            return None
        return OverseasFillReconcileService._filled_qty_for(
            OverseasFillReconcileService._filled_qty_by_order(getattr(resp, "data", None)),
            order_no,
        )

    async def cancel_order(
        self, *, code: str, order_no: str, exchange: Optional[OverseasExchange],
        qty: int, limit_price: str,
    ) -> ResCommonResponse:
        """미체결 주문 잔량 취소(진입·청산 공통). 브로커 경로가 아니면 broker 에 닿지 않는다."""
        if not order_no or not self._broker_route_active():
            return ResCommonResponse(
                rt_cd=ErrorCode.INVALID_INPUT.value,
                msg1="취소할 브로커 주문이 없습니다.", data=None,
            )
        ex = exchange or self._default_exchange
        resp = await self._broker.cancel_overseas_order(
            symbol=str(code).upper(), exchange=ex,
            original_order_no=str(order_no), qty=int(qty), limit_price=str(limit_price),
        )
        if self._ledger is not None and getattr(resp, "rt_cd", None) == ErrorCode.SUCCESS.value:
            try:
                await self._ledger.mark_sell_canceled_async(code, ex, order_no, int(qty))
            except Exception as e:
                self._logger.warning({"event": "overseas_sell_cancel_ledger_error", "error": str(e)})
        return resp

    async def _place(
        self,
        *,
        code: str,
        qty: int,
        limit_price: float,
        side: str,
        exchange: Optional[OverseasExchange],
        signal: Optional[Dict[str, Any]],
        exit_reason: Optional[str],
    ) -> ResCommonResponse:
        symbol = str(code).upper()
        ex = exchange or self._default_exchange
        # 어떤 모드에서도 잘못된 입력은 broker 도달 전 차단.
        if int(qty) <= 0:
            return ResCommonResponse(
                rt_cd=ErrorCode.INVALID_INPUT.value,
                msg1="주문수량은 0보다 커야 합니다.", data=None,
            )
        if self._to_float(limit_price) <= 0:
            return ResCommonResponse(
                rt_cd=ErrorCode.INVALID_INPUT.value,
                msg1="지정가는 0보다 커야 합니다(해외는 지정가만 지원).", data=None,
            )
        limit_str = self._price_str(limit_price)
        paper_account = not self._live_enabled and self._paper_account_active()
        if paper_account:
            limit_str = self._tick_price_str(limit_price, side)

        if not self._live_enabled and not paper_account:
            resp = self._would_be_response(symbol, ex, side, int(qty), limit_str, exit_reason)
        else:
            blocked = await self._kill_switch_block(symbol, side)
            if blocked is not None:
                return blocked
            blocked = await self._risk_gate_block(symbol, side, int(qty), limit_price)
            if blocked is not None:
                return blocked
            resp = await self._broker.place_overseas_limit_order(
                symbol=symbol, exchange=ex, side=side, qty=int(qty), limit_price=limit_str,
            )

        source = self._source(paper_account)
        self._record_journal(symbol, ex, side, int(qty), limit_str, signal, exit_reason, resp, source)
        await self._record_ledger(symbol, ex, side, int(qty), limit_price, signal, exit_reason, resp)
        await self._emit_order_notification(
            symbol, ex, side, int(qty), limit_str, signal, exit_reason, resp, source)
        return resp

    async def _risk_gate_block(
        self, symbol: str, side: str, qty: int, limit_price: float,
    ) -> Optional[ResCommonResponse]:
        """live 실주문 직전 리스크 게이트. 차단이면 응답 반환, 통과면 None.

        매도는 게이트 내부에서 항상 통과된다 — 청산을 막으면 포지션이 갇힌다.
        """
        if self._risk_gate is None:
            return None
        open_count = 0
        if self._open_position_count_provider is not None:
            try:
                open_count = int(self._open_position_count_provider() or 0)
            except Exception as e:
                self._logger.warning({"event": "overseas_open_position_count_error",
                                      "code": symbol, "error": str(e)})
                open_count = 0
        return await self._risk_gate.validate_order(
            symbol=symbol, side=side, qty=qty, limit_price_usd=self._to_float(limit_price),
            open_position_count=open_count,
            strategy_name=self._journal_strategy_name,
        )

    async def _kill_switch_block(self, symbol: str, side: str) -> Optional[ResCommonResponse]:
        """live 실주문 직전 kill-switch 차단 확인. 차단이면 응답 반환, 통과면 None."""
        if self._kill_switch is None:
            return None
        allowed, reason = await self._kill_switch.check_orders_allowed()
        if allowed:
            return None
        self._logger.warning({
            "event": "overseas_order_kill_switch_blocked", "code": symbol,
            "side": side, "reason": reason,
        })
        return ResCommonResponse(
            rt_cd=ErrorCode.KILL_SWITCH_BLOCKED.value,
            msg1=f"Kill Switch 활성 — {reason or ''}", data=None,
        )

    def _would_be_response(
        self, symbol: str, ex: OverseasExchange, side: str, qty: int,
        limit_str: str, exit_reason: Optional[str],
    ) -> ResCommonResponse:
        raw: Dict[str, Any] = {"would_be": True, "signal_source": self._paper_signal_source}
        if exit_reason:
            raw["exit_reason"] = exit_reason
        report = OverseasOrderReport(
            symbol=symbol, exchange=ex, side=side, qty=qty,
            limit_price=limit_str, broker_order_no="", raw=raw,
        )
        self._logger.info({
            "event": "overseas_order_would_be", "code": symbol, "side": side,
            "qty": qty, "limit_price": limit_str, "exchange": ex.value,
        })
        return ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="would-be (live_enabled=False)", data=report,
        )

    def _record_journal(
        self, symbol: str, ex: OverseasExchange, side: str, qty: int,
        limit_str: str, signal: Optional[Dict[str, Any]], exit_reason: Optional[str],
        resp: ResCommonResponse, source: str,
    ) -> None:
        if self._journal is None:
            return
        order = {
            "code": symbol, "side": side, "qty": qty, "limit_price": limit_str,
            "rt_cd": getattr(resp, "rt_cd", None),
        }
        if exit_reason:
            order["exit_reason"] = exit_reason
        if signal:
            order["signal"] = signal
        order.update(self._resolve_strategy_metadata(signal))
        try:
            self._journal.record(
                strategy_name=self._journal_strategy_name,
                code=symbol,
                signal=order,
                snapshot={"exchange": ex.value},
                signal_source=source,
            )
        except Exception as e:  # 저널 실패가 주문 결과를 가리지 않도록 흡수
            self._logger.warning({"event": "overseas_order_journal_error", "error": str(e)})

    def _ledger_source(self, signal: Optional[Dict[str, Any]]) -> str:
        """원장에 남길 출처. 주문별 전략명이 있으면 그것을 쓴다.

        자동 경로는 주문 서비스 인스턴스 하나를 전략 6종이 공유하므로
        `journal_strategy_name`(인스턴스 값)만으로는 전략을 구분할 수 없다.
        """
        strategy = str((signal or {}).get("strategy") or "").strip()
        return strategy or self._journal_strategy_name

    def _resolve_strategy_metadata(
        self, signal: Optional[Dict[str, Any]],
    ) -> Dict[str, str]:
        """주문 신호의 명시값을 우선하고 등록된 전략 메타데이터로 보완한다."""
        signal = signal or {}
        strategy = self._ledger_source(signal)
        registered = self._strategy_metadata.get(strategy, {})
        metadata: Dict[str, str] = {}
        for key in ("config_hash", "strategy_version"):
            value = signal.get(key)
            if value in (None, ""):
                value = registered.get(key)
            if value not in (None, ""):
                metadata[key] = str(value)
        return metadata

    async def _record_ledger(
        self, symbol: str, ex: OverseasExchange, side: str, qty: int,
        limit_price: Any, signal: Optional[Dict[str, Any]], exit_reason: Optional[str],
        resp: ResCommonResponse,
    ) -> None:
        """접수된 주문을 USD 원장에 남긴다(미주입이면 무동작).

        이 기록이 없으면 자동 전략은 저널·알림만 남고 미국장 모의투자 화면이 비어 있다.
        거부/차단 응답은 기록하지 않는다 — 유령 보유가 생긴다. 해외는 실시간 체결 경로가
        없어 *접수 시점* 기록이며, 미체결 지정가 보정은 `OverseasFillReconcileService` 가
        `order_no` 로 매칭해 사후에 한다.

        브로커 매도는 영속 대기 기록으로 남겨 실제 체결 대사 후 청산한다.
        청산은 `source` 로 좁혀 **같은 출처의 lot 만** 닫는다. 원장에는 수동주문 lot 도
        함께 쌓이므로, 심볼만으로 닫으면 전략 청산이 수동 보유를 대신 청산한다.
        """
        if self._ledger is None:
            return
        if getattr(resp, "rt_cd", None) != ErrorCode.SUCCESS.value:
            return
        source = self._ledger_source(signal)
        metadata = self._resolve_strategy_metadata(signal)
        try:
            if side == "buy":
                metadata_kwargs = {
                    key: metadata[key]
                    for key in ("config_hash", "strategy_version")
                    if metadata.get(key)
                }
                await self._ledger.log_buy_async(
                    symbol, ex, self._to_float(limit_price), qty,
                    source=source,
                    order_no=str(getattr(getattr(resp, "data", None), "broker_order_no", "") or ""),
                    **metadata_kwargs,
                )
            else:
                order_no = str(getattr(getattr(resp, "data", None), "broker_order_no", "") or "")
                if order_no:
                    await self._ledger.record_pending_sell_async(
                        symbol, ex, qty, order_no,
                        order_date=str((signal or {}).get("date") or ""),
                        source=source, reason=exit_reason or "",
                    )
                    return
                report = getattr(resp, "data", None)
                if getattr(report, "raw", {}).get("would_be") is not True:
                    self._logger.warning({"event": "overseas_sell_order_number_missing", "code": symbol})
                    return
                result = await self._ledger.log_sell_async(
                    symbol, self._to_float(limit_price), qty=qty,
                    reason=exit_reason or "", source=source,
                )
                if int(getattr(result, "sold_qty", 0) or 0) <= 0:
                    # 청산은 났는데 닫을 lot 이 없다 = 매수 기록이 유실된 상태다.
                    # 조용히 넘기면 원장이 계속 비어 보인다.
                    self._logger.warning({
                        "event": "overseas_order_ledger_sell_unmatched", "code": symbol,
                        "source": source, "qty": qty,
                    })
        except Exception as e:  # 원장 실패가 이미 나간 주문의 결과를 가리면 안 된다
            self._logger.warning({"event": "overseas_order_ledger_error",
                                  "code": symbol, "side": side, "error": str(e)})

    async def _emit_order_notification(
        self, symbol: str, ex: OverseasExchange, side: str, qty: int,
        limit_str: str, signal: Optional[Dict[str, Any]], exit_reason: Optional[str],
        resp: ResCommonResponse, source: str,
    ) -> None:
        if self._notification_service is None:
            return
        if getattr(resp, "rt_cd", None) != ErrorCode.SUCCESS.value:
            return

        signal = signal or {}
        action = str(signal.get("action") or side).upper()
        strategy = str(signal.get("strategy") or self._journal_strategy_name)
        side_label = "매수" if action == "BUY" else "매도"
        title = f"[{self._strategy_label(strategy)}] {symbol} {side_label} 주문 접수"
        mode_label = {
            self.SIGNAL_SOURCE_LIVE: "실전투자",
            self.SIGNAL_SOURCE_PAPER_ACCOUNT: "모의투자(모의계좌 주문)",
        }.get(source, "모의투자")
        message_lines = [
            f"종목: {symbol}",
            f"주문: {self._format_usd(limit_str)} × {qty}주",
            f"거래소: {ex.value}",
            f"모드: {mode_label}",
        ]
        trade_date = str(signal.get("date") or signal.get("trade_date") or "").strip()
        if len(trade_date) == 8 and trade_date.isdigit():
            message_lines.append(
                f"미국 거래일: {trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:]}"
            )
        if exit_reason:
            message_lines.append(f"청산 사유: {exit_reason}")
        reason = signal.get("reason")
        if reason:
            message_lines.append(f"사유: {reason}")
        message_lines.append("상태: 주문 접수(체결 미확정)")
        message = "\n".join(message_lines)

        metadata: Dict[str, Any] = {
            "market": "overseas_us",
            "strategy": strategy,
            "code": symbol,
            "exchange": ex.value,
            "side": side,
            "qty": qty,
            "limit_price": limit_str,
            "signal_source": source,
            "force_external": True,
        }
        if exit_reason:
            metadata["exit_reason"] = exit_reason
        if signal.get("realized_pct") is not None:
            metadata["return_rate"] = self._to_float(signal.get("realized_pct"))
        if trade_date:
            metadata["trade_date"] = trade_date

        try:
            await self._notification_service.emit(
                NotificationCategory.STRATEGY,
                NotificationLevel.CRITICAL,
                title,
                message,
                metadata=metadata,
            )
        except Exception as e:
            self._logger.warning({"event": "overseas_order_notification_error", "error": str(e)})

    @staticmethod
    def _strategy_label(strategy: str) -> str:
        labels = (
            ("LarryWilliamsVBO", "VBO"),
            ("RSI2Pullback", "RSI2"),
            ("LarryWilliamsCB", "CB"),
            ("O'NeilBGU", "BGU"),
            ("O'NeilOSB", "OSB"),
            ("O'NeilPP", "PP"),
        )
        for prefix, label in labels:
            if strategy.startswith(prefix):
                return label
        return strategy.removesuffix("_overseas_intraday").removesuffix("_overseas")

    @staticmethod
    def decide_daily_exit(
        *,
        entry_price: float,
        stop_price: float,
        daily_bar: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """보유 포지션을 일봉 한 개에 대해 청산 판정(순수 로직).

        dry-run / 백테스트 모델과 동일: 당일저 <= 손절가면 손절가 청산("stop"),
        아니면 종가 청산("eod"). 유효 종가/저가가 없으면 None(판정 보류).
        반환: {"exit_price": float, "exit_reason": "stop"|"eod"} | None
        """
        low = OverseasOrderExecutionService._to_float(daily_bar.get("low"))
        close = OverseasOrderExecutionService._to_float(daily_bar.get("close"))
        if close <= 0:
            return None
        stop = OverseasOrderExecutionService._to_float(stop_price)
        if low > 0 and stop > 0 and low <= stop:
            return {"exit_price": stop, "exit_reason": "stop"}
        return {"exit_price": close, "exit_reason": "eod"}

    @staticmethod
    def _to_float(x) -> float:
        try:
            return float(x or 0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _price_str(x) -> str:
        # 정수 가격은 정수 문자열, 그 외는 원본 float 문자열(불필요한 .0 회피).
        f = OverseasOrderExecutionService._to_float(x)
        if f == int(f):
            return str(int(f)) if not isinstance(x, float) else str(f)
        return str(f)

    @staticmethod
    def _tick_price_str(x, side: str) -> str:
        """미국주식 호가 단위로 맞춘다($1 이상 0.01, 미만 0.0001).

        폴링가·재시도 지정가(-0.3% 등)는 소수점이 길어 그대로 내면 주문이 거부된다.
        매수는 올림, 매도는 내림 — 폴링가보다 불리하게 깎이면 체결되지 않는다.
        """
        try:
            value = Decimal(str(x))
        except (InvalidOperation, ValueError):
            return OverseasOrderExecutionService._price_str(x)
        tick = Decimal("0.01") if value >= 1 else Decimal("0.0001")
        rounding = ROUND_CEILING if side == "buy" else ROUND_FLOOR
        return str(value.quantize(tick, rounding=rounding))

    @staticmethod
    def _format_usd(x) -> str:
        value = OverseasOrderExecutionService._to_float(x)
        text = f"{value:,.4f}".rstrip("0").rstrip(".")
        if "." not in text:
            text += ".00"
        elif len(text.rsplit(".", 1)[1]) == 1:
            text += "0"
        return f"${text}"
