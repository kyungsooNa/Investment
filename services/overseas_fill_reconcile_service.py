"""미국장 USD 원장 체결 대사 (Phase 2).

`OverseasTradeRepository` 는 해외에 실시간 체결 경로가 없어 *주문 접수* 시점에 기록한다.
따라서 체결되지 않은 지정가 주문도 HOLD 로 잡힌다. 이 서비스는 브로커 체결내역
(`inquire_overseas_ccnl`)을 진실로 삼아 그 과다 계상을 사후 보정한다.

브로커 매도 주문은 영속 대기 원장의 주문번호로 대사하여 확인된 수량·가격만
SOLD에 반영한다. 불명확한 수량이나 가격은 대기 상태를 유지한다.

**매수 수량 보정은 줄이는 방향만** 한다. 늘리면 브로커에 없는 보유를 만들고, 판정이 애매한 lot 을
미체결로 단정하면 실제 보유가 원장에서 사라진다 — 그래서 매칭 실패는 `unfilled` 가 아니라
`unknown` 이고 무조작이다.

`OverseasReconcileService`(잔고 drift 비교)와는 다른 축이다. 그쪽은 브로커 *잔고* 대비
포지션 drift 를 보고, 이쪽은 브로커 *체결내역* 대비 원장 lot 을 본다.
"""
from __future__ import annotations

import logging
import math
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from common.types import ErrorCode, ResCommonResponse

# KIS 해외 주문체결내역(TTTS3035R) 응답의 체결수량 후보 키. 표본별로 갈려서 관용 파싱한다.
_FILLED_QTY_KEYS = ("ft_ccld_qty", "ccld_qty", "tot_ccld_qty", "FT_CCLD_QTY", "CCLD_QTY")
_FILLED_PRICE_KEYS = ("ft_ccld_unpr3", "ft_ccld_unpr", "ccld_unpr", "FT_CCLD_UNPR3")
_ORDER_NO_KEYS = ("odno", "ODNO")

VERDICT_OK = "ok"
VERDICT_PARTIAL = "partial"
VERDICT_UNFILLED = "unfilled"
VERDICT_UNKNOWN = "unknown"


def _to_int(value: Any) -> int:
    try:
        return int(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return 0


def _parse_filled_qty(value: Any) -> Optional[int]:
    """명시적인 0만 미체결이다. 누락/음수/소수/비유한값은 판정불가다."""
    try:
        qty = Decimal(str(value).replace(",", ""))
        if qty.is_finite() and qty >= 0 and qty == qty.to_integral_value():
            return int(qty)
    except (InvalidOperation, ValueError, OverflowError):
        pass
    return None


def _parse_filled_price(value: Any) -> Optional[float]:
    try:
        price = float(str(value).replace(",", ""))
        if math.isfinite(price) and price > 0:
            return price
    except (TypeError, ValueError):
        pass
    return None


def _first_key(row: Dict[str, Any], keys) -> str:
    for key in keys:
        if key in row and str(row[key]).strip() != "":
            return str(row[key]).strip()
    return ""


def _normalize_order_no(value: Any) -> str:
    """주문 응답 ODNO 와 체결내역 odno 는 앞자리 0 패딩이 다를 수 있다(2026-12-09 모의 프로브)."""
    text = str(value or "").strip()
    if text.isdecimal():
        return text.lstrip("0") or "0"
    return text


class OverseasFillReconcileService:
    def __init__(
        self,
        *,
        trade_repository,
        stock_query_service,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self._ledger = trade_repository
        self._query = stock_query_service
        self._logger = logger or logging.getLogger(__name__)

    async def reconcile(
        self,
        *,
        start_date: str,
        end_date: str,
        exchange: str = "NASD",
        apply: bool = False,
    ) -> ResCommonResponse:
        """`exchange` 의 HOLD lot 을 브로커 체결내역과 대조한다.

        `apply=False`(기본)면 판정만 반환하고 원장은 건드리지 않는다.
        """
        exchange = str(exchange).upper()
        pending_sells = [
            order for order in self._ledger.get_pending_sell_orders()
            if order["exchange"] == exchange
        ]
        # 미확정 매도를 재시작/다음 거래일에도 확인한다. KST/ET 주문일 경계는 하루 여유를 둔다.
        history_start, history_end = start_date, end_date
        for order in pending_sells:
            day = datetime.strptime(order["order_date"], "%Y%m%d")
            history_start = min(history_start, (day - timedelta(days=1)).strftime("%Y%m%d"))
            history_end = max(history_end, (day + timedelta(days=1)).strftime("%Y%m%d"))
        resp = await self._query.get_overseas_order_history(
            symbol="%",
            exchange=exchange,
            start_date=history_start,
            end_date=history_end,
            side_code="00",
            ccld_nccs_dvsn="00",
        )
        if getattr(resp, "rt_cd", None) != ErrorCode.SUCCESS.value:
            # 조회 실패로 빈 체결내역을 받으면 전 lot 이 미체결로 보인다 — 반드시 중단한다.
            self._logger.warning(
                f"[overseas_fill_reconcile] 체결내역 조회 실패 — exchange={exchange} "
                f"msg1={getattr(resp, 'msg1', '')}"
            )
            return ResCommonResponse(
                rt_cd=ErrorCode.API_ERROR.value,
                msg1="해외 체결내역 조회에 실패해 대사를 중단했습니다.",
                data=None,
            )

        filled_by_order = self._filled_qty_by_order(resp.data)
        price_by_order = self._filled_price_by_order(resp.data)
        holds = [h for h in self._ledger.get_holds() if str(h.get("exchange", "")).upper() == exchange]

        diffs: List[Dict[str, Any]] = []
        counts = {VERDICT_OK: 0, VERDICT_PARTIAL: 0, VERDICT_UNFILLED: 0, VERDICT_UNKNOWN: 0}
        for hold in holds:
            order_no = str(hold.get("order_no") or "").strip()
            ledger_qty = _to_int(hold.get("qty"))
            filled = self._filled_qty_for(filled_by_order, order_no)
            if filled is None:
                verdict = VERDICT_UNKNOWN
            else:
                if filled <= 0:
                    verdict = VERDICT_UNFILLED
                elif filled < ledger_qty:
                    verdict = VERDICT_PARTIAL
                else:
                    verdict = VERDICT_OK

            ledger_price = float(hold["buy_price"])
            filled_price = price_by_order.get(_normalize_order_no(order_no)) if filled else None
            # 체결수량이 잔량보다 크면 이미 부분매도했을 수 있으므로 매수가를 바꾸지 않는다.
            price_diff = (
                filled_price is not None and 0 < filled <= ledger_qty
                and not math.isclose(ledger_price, filled_price, rel_tol=0, abs_tol=1e-8)
            )
            corrected = False
            if apply and verdict == VERDICT_UNFILLED:
                corrected = self._ledger.mark_canceled(
                    hold["id"], reason=f"fill_reconcile: 미체결({start_date}~{end_date})",
                )
            elif apply and (verdict == VERDICT_PARTIAL or price_diff):
                reason = (
                    f"fill_reconcile: 부분체결 {filled}/{ledger_qty}"
                    if verdict == VERDICT_PARTIAL else "fill_reconcile: 체결 매수가 보정"
                )
                corrected = self._ledger.adjust_qty(
                    hold["id"], filled, reason=reason,
                    **({"filled_price": filled_price} if price_diff else {}),
                )

            counts[verdict] += 1
            diffs.append({
                "trade_id": hold["id"],
                "symbol": hold.get("symbol", ""),
                "order_no": order_no,
                "ledger_qty": ledger_qty,
                "filled_qty": filled,
                "ledger_price": ledger_price,
                "filled_price": filled_price,
                "price_diff": price_diff,
                "verdict": verdict,
                "corrected": corrected,
            })

        for order in pending_sells:
            filled = self._filled_qty_for(filled_by_order, order["order_no"])
            price = price_by_order.get(_normalize_order_no(order["order_no"]))
            valid = (
                filled is not None and order["filled_qty"] <= filled <= order["qty"]
                and (filled == 0 or price is not None)
            )
            change = bool(valid and (
                (filled > 0 and (filled > order["filled_qty"] or price != order["filled_price"]))
                or (order["canceled_qty"] > 0 and filled + order["canceled_qty"] >= order["qty"])
            ))
            corrected = bool(
                apply and change and self._ledger.apply_sell_fill(order["id"], filled, price)
            )
            counts[VERDICT_OK if valid else VERDICT_UNKNOWN] += 1
            diffs.append({
                "trade_id": order["id"], "symbol": order["symbol"], "action": "SELL",
                "order_no": order["order_no"], "ledger_qty": order["filled_qty"],
                "filled_qty": filled, "ledger_price": order["filled_price"],
                "filled_price": price, "price_diff": False, "sell_fill_diff": change,
                "verdict": VERDICT_OK if valid else VERDICT_UNKNOWN,
                "corrected": corrected,
            })

        if apply and any(diff["corrected"] for diff in diffs):
            self._logger.info(
                f"[overseas_fill_reconcile] 원장 보정 — exchange={exchange} "
                f"unfilled={counts[VERDICT_UNFILLED]} partial={counts[VERDICT_PARTIAL]} "
                f"price={sum(d['corrected'] and d['price_diff'] for d in diffs)}"
            )

        return ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value,
            msg1="해외 체결 대사 완료",
            data={
                "exchange": exchange,
                "start_date": start_date,
                "end_date": end_date,
                "applied": bool(apply),
                "checked": len(diffs),
                "counts": counts,
                "diffs": diffs,
            },
        )

    @staticmethod
    def _filled_qty_for(filled_by_order: Dict[str, Optional[int]], order_no: Any) -> Optional[int]:
        """주문번호의 체결수량 합. 0 패딩만 다른 키는 같은 주문으로 본다. 없으면 None(모름)."""
        target = _normalize_order_no(order_no)
        if not target:
            return None
        matches = [qty for key, qty in filled_by_order.items() if _normalize_order_no(key) == target]
        if not matches or any(qty is None for qty in matches):
            return None
        return sum(matches)

    @staticmethod
    def _filled_qty_by_order(data: Any) -> Dict[str, Optional[int]]:
        """체결내역 응답에서 {주문번호: 체결수량 합}을 만든다.

        한 주문이 여러 체결 행으로 쪼개져 오므로 합산한다.
        """
        if isinstance(data, dict):
            rows = data.get("output")
        else:
            rows = data
        if not isinstance(rows, list):
            return {}

        totals: Dict[str, Optional[int]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            order_no = _first_key(row, _ORDER_NO_KEYS)
            if not order_no:
                continue
            qty = _parse_filled_qty(_first_key(row, _FILLED_QTY_KEYS))
            previous = totals.get(order_no, 0)
            totals[order_no] = None if qty is None or previous is None else previous + qty
        return totals

    @staticmethod
    def _filled_price_by_order(data: Any) -> Dict[str, Optional[float]]:
        """양의 체결행 모두에 유효한 단가가 있을 때만 수량가중평균을 계산한다."""
        rows = data.get("output") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            return {}
        totals: Dict[str, tuple[int, float]] = {}
        unknown = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            order_no = _normalize_order_no(_first_key(row, _ORDER_NO_KEYS))
            if not order_no:
                continue
            qty = _parse_filled_qty(_first_key(row, _FILLED_QTY_KEYS))
            if qty == 0:
                continue
            price = _parse_filled_price(_first_key(row, _FILLED_PRICE_KEYS))
            if qty is None or price is None:
                unknown.add(order_no)
                continue
            previous_qty, previous_value = totals.get(order_no, (0, 0.0))
            totals[order_no] = (previous_qty + qty, previous_value + qty * price)
        return {
            order_no: value / qty if order_no not in unknown and math.isfinite(value) else None
            for order_no, (qty, value) in totals.items()
        }
