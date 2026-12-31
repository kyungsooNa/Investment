"""
주문 관련 API 엔드포인트 (order.html).
"""
from fastapi import APIRouter, HTTPException
from fastapi import Query, Request
from common.overseas_types import OverseasOrderRequest, OverseasCancelRequest
from common.types import ErrorCode, ResCommonResponse
from view.web.api_common import _get_ctx, _serialize_response, OrderCancelRequest, OrderRequest, require_role
from view.web.authorization import ADMIN
from view.web.deployment_policy import (
    config_section,
    config_value,
    is_demo_mode,
    live_trading_block,
)
from view.web.market_mode_utils import is_market_enabled

router = APIRouter()


def _is_real_trading_mode(ctx) -> bool:
    env = getattr(ctx, "env", None)
    return not bool(getattr(env, "is_paper_trading", True))


def _live_trading_block_response(ctx, *, overseas: bool = False):
    blocked = live_trading_block(
        ctx,
        require_legacy_overseas_gate=overseas,
    )
    if blocked is None:
        return None
    rule, message = blocked
    return _serialize_response(
        ResCommonResponse(
            rt_cd=ErrorCode.ORDER_POLICY_BLOCKED.value,
            msg1=message,
            data={"rule": rule},
        )
    )


@router.post("/order")
async def place_order(req: OrderRequest, request: Request):
    """매수/매도 주문. 가상 매매 기록은 실제 체결 확인 후 OrderExecutionService가 처리한다."""
    ctx = _get_ctx()
    t_start = ctx.pm.start_timer()

    if req.side not in {"buy", "sell"}:
        raise HTTPException(status_code=400, detail="side는 'buy' 또는 'sell'이어야 합니다.")
    if is_demo_mode(ctx):
        return ctx.demo_market_data_service.place_order(
            code=req.code,
            side=req.side,
            qty=req.qty,
            price=req.price,
        )

    if _is_real_trading_mode(ctx):
        blocked_response = _live_trading_block_response(ctx)
        if blocked_response is not None:
            return blocked_response
        require_role(request, ADMIN)
        if req.real_order_confirmation != "REAL":
            raise HTTPException(status_code=400, detail="실전 주문 확인 문자열이 필요합니다.")

    # 1. 실제/모의 투자 주문 전송
    order_kwargs = {
        "source": "manual:수동매매",
        "finalize_immediately": False,
    }
    if req.order_dvsn:
        order_kwargs["order_dvsn"] = req.order_dvsn
    if req.side == "buy":
        resp = await ctx.order_execution_service.handle_buy_stock(
            req.code,
            req.qty,
            req.price,
            **order_kwargs,
        )
    elif req.side == "sell":
        resp = await ctx.order_execution_service.handle_sell_stock(
            req.code,
            req.qty,
            req.price,
            **order_kwargs,
        )
    ctx.pm.log_timer("place_order", t_start)
    return _serialize_response(resp)


@router.get("/orders/unfilled")
async def get_unfilled_orders():
    """국내 미체결(정정/취소 가능) 주문 목록."""
    ctx = _get_ctx()
    if is_demo_mode(ctx):
        return _serialize_response(ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="데모 모드", data=[]))
    resp = await ctx.broker.inquire_unfilled_orders()
    return _serialize_response(resp)


@router.post("/order/cancel")
async def cancel_order(req: OrderCancelRequest, request: Request):
    """국내 미체결 주문 전량 취소.

    브로커 직접 호출이 아니라 OrderExecutionService 를 거쳐 로컬 주문 상태머신과 맞춘다.
    앱이 추적하지 않는 주문(HTS 등에서 낸 주문)은 서비스가 거절한다.
    """
    ctx = _get_ctx()
    broker_order_no = req.broker_order_no.strip()
    if not broker_order_no:
        raise HTTPException(status_code=400, detail="broker_order_no가 필요합니다.")
    if is_demo_mode(ctx):
        raise HTTPException(status_code=400, detail="데모 모드에서는 주문 취소를 지원하지 않습니다.")
    if _is_real_trading_mode(ctx):
        blocked_response = _live_trading_block_response(ctx)
        if blocked_response is not None:
            return blocked_response
        require_role(request, ADMIN)
        if req.real_order_confirmation != "REAL":
            raise HTTPException(status_code=400, detail="실전 주문 확인 문자열이 필요합니다.")

    kwargs = {"broker_order_no": broker_order_no}
    if req.order_orgno and req.order_orgno.strip():
        kwargs["order_orgno"] = req.order_orgno.strip()
    resp = await ctx.order_execution_service.cancel_order(**kwargs)
    return _serialize_response(resp)


@router.post("/overseas/order")
async def place_overseas_order(req: OverseasOrderRequest, request: Request):
    """해외주식 수동 지정가 주문. v1은 미국 3시장 + USD 지정가만 지원한다.

    kill-switch 차단과 저널 기록을 얻기 위해 broker 직접 호출이 아니라
    `overseas_manual_order_service` 를 경유한다(국내 주문의 OrderExecutionService 대응).
    """
    ctx = _get_ctx()
    if not is_market_enabled(ctx, "overseas_us"):
        raise HTTPException(status_code=400, detail="해외주식 주문은 overseas_us가 enabled된 run에서만 사용할 수 있습니다.")

    cfg = config_section(ctx, "overseas_stock")
    enabled_exchanges = set(config_value(cfg, "enabled_exchanges", ["NASD", "NYSE", "AMEX"]))
    if req.exchange.value not in enabled_exchanges:
        raise HTTPException(status_code=400, detail="활성화되지 않은 해외 거래소입니다.")
    if req.currency != "USD":
        raise HTTPException(status_code=400, detail="v1은 USD 주문만 지원합니다.")
    if _is_real_trading_mode(ctx):
        blocked_response = _live_trading_block_response(ctx, overseas=True)
        if blocked_response is not None:
            return blocked_response
        require_role(request, ADMIN)
        if req.real_order_confirmation != "REAL":
            raise HTTPException(status_code=400, detail="실전 주문 확인 문자열이 필요합니다.")

    service = getattr(ctx, "overseas_manual_order_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="해외주식 주문 서비스가 준비되지 않았습니다.")

    if req.side == "buy":
        resp = await service.place_entry(
            code=req.symbol,
            exchange=req.exchange,
            qty=req.qty,
            limit_price=req.limit_price,
            signal={"source": "manual"},
        )
    else:
        resp = await service.place_exit(
            code=req.symbol,
            exchange=req.exchange,
            qty=req.qty,
            limit_price=req.limit_price,
            reason="manual",
            signal={"source": "manual"},
        )
    await _record_overseas_trade(ctx, req, resp)
    return _serialize_response(resp)


async def _record_overseas_trade(ctx, req: OverseasOrderRequest, resp) -> None:
    """주문이 접수된 경우에만 USD 원장에 남긴다.

    거부/차단 응답을 기록하면 유령 보유가 생긴다. 해외는 실시간 체결 경로가 없어
    *접수 시점* 기록이며, 미체결 지정가도 일단 보유로 잡힌다 — 사후 보정은
    `OverseasFillReconcileService` 가 하고, 그 매칭 키가 여기서 남기는 주문번호다.
    """
    if getattr(resp, "rt_cd", None) != ErrorCode.SUCCESS.value:
        return
    ledger = getattr(ctx, "overseas_trade_repository", None)
    if ledger is None:
        return
    try:
        if req.side == "buy":
            await ledger.log_buy_async(
                req.symbol, req.exchange, req.limit_price, req.qty, source="manual",
                order_no=str(getattr(resp.data, "broker_order_no", "") or ""),
            )
        else:
            order_no = str(getattr(resp.data, "broker_order_no", "") or "")
            if order_no:
                await ledger.record_pending_sell_async(
                    req.symbol, req.exchange, req.qty, order_no, reason="manual",
                )
            elif getattr(resp.data, "raw", {}).get("would_be") is True:
                await ledger.log_sell_async(
                    req.symbol, req.limit_price, qty=req.qty, reason="manual",
                )
    except Exception as e:  # 원장 실패가 이미 나간 주문의 결과를 가리면 안 된다
        ctx.logger.warning(f"[overseas_order] USD 원장 기록 실패: {e}")


@router.post("/overseas/order/cancel")
async def cancel_overseas_order(req: OverseasCancelRequest, request: Request):
    """해외주식 미체결 주문 취소. v1은 미국 3시장 + USD만 지원한다."""
    ctx = _get_ctx()
    if not is_market_enabled(ctx, "overseas_us"):
        raise HTTPException(status_code=400, detail="해외주식 주문 취소는 overseas_us가 enabled된 run에서만 사용할 수 있습니다.")

    cfg = config_section(ctx, "overseas_stock")
    enabled_exchanges = set(config_value(cfg, "enabled_exchanges", ["NASD", "NYSE", "AMEX"]))
    if req.exchange.value not in enabled_exchanges:
        raise HTTPException(status_code=400, detail="활성화되지 않은 해외 거래소입니다.")
    if _is_real_trading_mode(ctx):
        blocked_response = _live_trading_block_response(ctx, overseas=True)
        if blocked_response is not None:
            return blocked_response
        require_role(request, ADMIN)
        if req.real_order_confirmation != "REAL":
            raise HTTPException(status_code=400, detail="실전 주문 확인 문자열이 필요합니다.")

    resp = await ctx.broker.cancel_overseas_order(
        symbol=req.symbol,
        exchange=req.exchange,
        original_order_no=req.original_order_no,
        qty=req.qty,
        limit_price="0",
        rvse_cncl_dvsn_cd="02",
    )
    ledger = getattr(ctx, "overseas_trade_repository", None)
    if ledger is not None and getattr(resp, "rt_cd", None) == ErrorCode.SUCCESS.value:
        try:
            await ledger.mark_sell_canceled_async(req.symbol, req.exchange, req.original_order_no, req.qty)
        except Exception as e:
            ctx.logger.warning(f"[overseas_order] 매도 취소 원장 기록 실패: {e}")
    return _serialize_response(resp)


@router.get("/overseas/orders")
async def get_overseas_orders(
    symbol: str = Query("%"),
    exchange: str = Query("NASD"),
    start_date: str = Query(""),
    end_date: str = Query(""),
    side_code: str = Query("00"),
    ccld_nccs_dvsn: str = Query("00"),
):
    ctx = _get_ctx()
    if not is_market_enabled(ctx, "overseas_us"):
        raise HTTPException(status_code=400, detail="해외주식 주문 조회는 overseas_us가 enabled된 run에서만 사용할 수 있습니다.")
    if not start_date or not end_date:
        today = ctx.market_clock.get_current_kst_time().strftime("%Y%m%d")
        start_date = start_date or today
        end_date = end_date or today
    resp = await ctx.stock_query_service.get_overseas_order_history(
        symbol=symbol,
        exchange=exchange,
        start_date=start_date,
        end_date=end_date,
        side_code=side_code,
        ccld_nccs_dvsn=ccld_nccs_dvsn,
    )
    return _serialize_response(resp)
