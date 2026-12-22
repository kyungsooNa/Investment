import asyncio
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from common.types import ErrorCode, Exchange, OrderSide, ResCommonResponse
from config.config_loader import OrderPolicyConfig
from services.execution_flow_service import ExecutionFlowSnapshot
from services.order_policy_service import OrderPolicyDecision, OrderPolicyService


def _service(*, config=None, quote_provider=None, security_info_provider=None, trade_flow_provider=None, logger=None, env=None):
    cfg = config or OrderPolicyConfig()
    if security_info_provider is None:
        cfg = cfg.model_copy(update={"security_status_checks_enabled": False})
    if trade_flow_provider is None:
        cfg = cfg.model_copy(update={"trade_flow_checks_enabled": False})
    return OrderPolicyService(
        config=cfg,
        quote_provider=quote_provider,
        security_info_provider=security_info_provider,
        trade_flow_provider=trade_flow_provider,
        logger=logger or MagicMock(),
        env=env,
    )


def _quote(
    ask=70_100,
    bid=70_000,
    ask_qty=100,
    bid_qty=100,
    current=70_000,
    trading_value=1_000_000_000,
    total_bid_qty=None,
):
    total_bid_qty = bid_qty if total_bid_qty is None else total_bid_qty
    return ResCommonResponse(
        rt_cd=ErrorCode.SUCCESS.value,
        msg1="OK",
        data={
            "askp1": str(ask),
            "bidp1": str(bid),
            "askp_rsqn1": str(ask_qty),
            "bidp_rsqn1": str(bid_qty),
            "total_bidp_rsqn": str(total_bid_qty),
            "stck_prpr": str(current),
            "acml_tr_pbmn": str(trading_value),
        },
    )


def _stock_info(
    *,
    market_cap=500_000_000_000,
    iscd_stat_cls_code="",
    mang_issu_cls_code="",
    mrkt_warn_cls_code="",
    invt_caful_yn="N",
):
    return ResCommonResponse(
        rt_cd=ErrorCode.SUCCESS.value,
        msg1="OK",
        data={
            "output": {
                "hts_avls": str(market_cap),
                "iscd_stat_cls_code": iscd_stat_cls_code,
                "mang_issu_cls_code": mang_issu_cls_code,
                "mrkt_warn_cls_code": mrkt_warn_cls_code,
                "invt_caful_yn": invt_caful_yn,
            }
        },
    )


def _flow_snapshot(**kwargs):
    data = {
        "code": "005930",
        "measured_at": datetime.now(),
        "source": "rest",
        "execution_strength_pct": 105.0,
        "recent_trade_count": 3,
        "recent_trade_volume": 30,
        "recent_trade_value_won": 2_100_000,
        "trade_velocity_per_min": 3.0,
        "volume_velocity_per_min": 30.0,
        "last_trade_age_sec": 10.0,
        "data_age_sec": 10.0,
        "sample_window_sec": 60,
    }
    data.update(kwargs)
    return ExecutionFlowSnapshot(**data)


@pytest.mark.asyncio
async def test_limit_tick_size_adjusts_by_default():
    logger = MagicMock()
    svc = _service(config=OrderPolicyConfig(order_book_checks_enabled=False), logger=logger)

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_051,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.rule == "tick_size_adjusted"
    assert decision.adjusted_price == 70_000
    logger.info.assert_called()


@pytest.mark.asyncio
async def test_limit_tick_size_block_mode_blocks():
    svc = _service(config=OrderPolicyConfig(tick_size_policy="block"))

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_051,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    response = decision.to_response()
    assert response.rt_cd == ErrorCode.ORDER_POLICY_BLOCKED.value
    assert response.data["rule"] == "invalid_tick_size"


@pytest.mark.asyncio
async def test_nxt_market_order_blocks_by_default():
    svc = _service()

    decision = await svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.NXT,
    )

    assert decision.blocked is True
    assert decision.rule == "nxt_market_order_not_supported"


@pytest.mark.asyncio
async def test_market_order_spread_blocks_when_order_book_enabled():
    provider = AsyncMock()
    provider.get_asking_price.return_value = _quote(ask=71_000, bid=70_000, current=70_500)
    svc = _service(config=OrderPolicyConfig(order_book_checks_enabled=True, max_spread_pct=1.0),
                   quote_provider=provider)

    decision = await svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "spread_too_wide"


@pytest.mark.asyncio
async def test_market_order_slippage_blocks_when_order_book_enabled():
    provider = AsyncMock()
    provider.get_asking_price.return_value = _quote(ask=71_000, bid=70_900, current=70_000)
    svc = _service(config=OrderPolicyConfig(order_book_checks_enabled=True, max_market_slippage_pct=1.0),
                   quote_provider=provider)

    decision = await svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "market_slippage_too_high"


@pytest.mark.asyncio
async def test_market_order_empty_book_blocks_when_enabled():
    provider = AsyncMock()
    provider.get_asking_price.return_value = _quote(ask=0, bid=70_000)
    svc = _service(config=OrderPolicyConfig(order_book_checks_enabled=True),
                   quote_provider=provider)

    decision = await svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "empty_order_book"


@pytest.mark.asyncio
async def test_market_order_quote_failure_can_fail_open():
    provider = AsyncMock()
    provider.get_asking_price.return_value = ResCommonResponse(rt_cd="1", msg1="API error")
    svc = _service(config=OrderPolicyConfig(order_book_checks_enabled=True, quote_fail_policy="allow"),
                   quote_provider=provider)

    decision = await svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.rule == "quote_unavailable"


@pytest.mark.asyncio
async def test_market_order_quote_failure_blocks_by_default_when_order_book_enabled():
    provider = AsyncMock()
    provider.get_asking_price.return_value = ResCommonResponse(rt_cd="1", msg1="API error")
    svc = _service(quote_provider=provider)

    decision = await svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "quote_unavailable"


@pytest.mark.asyncio
async def test_market_order_trading_value_blocks_when_below_minimum():
    provider = AsyncMock()
    provider.get_asking_price.return_value = _quote(trading_value=50_000_000)
    svc = _service(
        config=OrderPolicyConfig(
            order_book_checks_enabled=True,
            min_trading_value_won=100_000_000,
        ),
        quote_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "trading_value_too_low"


@pytest.mark.asyncio
async def test_limit_order_trading_value_blocks_when_below_minimum():
    provider = AsyncMock()
    provider.get_asking_price.return_value = _quote(trading_value=50_000_000)
    svc = _service(
        config=OrderPolicyConfig(
            order_book_checks_enabled=True,
            min_trading_value_won=100_000_000,
        ),
        quote_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "trading_value_too_low"


@pytest.mark.asyncio
async def test_market_order_top_of_book_participation_blocks():
    provider = AsyncMock()
    provider.get_asking_price.return_value = _quote(ask_qty=100)
    svc = _service(
        config=OrderPolicyConfig(
            order_book_checks_enabled=True,
            max_top_of_book_participation_pct=50.0,
        ),
        quote_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=0,
        qty=60,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "top_of_book_participation_too_high"


@pytest.mark.asyncio
async def test_limit_order_top_of_book_participation_blocks():
    provider = AsyncMock()
    provider.get_asking_price.return_value = _quote(ask_qty=100)
    svc = _service(
        config=OrderPolicyConfig(
            order_book_checks_enabled=True,
            max_top_of_book_participation_pct=50.0,
        ),
        quote_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=60,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "top_of_book_participation_too_high"


@pytest.mark.asyncio
async def test_sell_order_uses_total_bid_depth_for_liquidity_check():
    """청산 매도는 1호가 잔량이 얇아도 총 매수잔량이 충분하면 허용한다."""
    provider = AsyncMock()
    provider.get_asking_price.return_value = _quote(bid_qty=1, total_bid_qty=200)
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=True),
        quote_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=58,
        side=OrderSide.SELL,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is False
    assert decision.context["top_of_book_qty"] == 1
    assert decision.context["available_book_qty"] == 200


@pytest.mark.asyncio
async def test_security_status_blocks_managed_issue():
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(mang_issu_cls_code="1")
    svc = _service(security_info_provider=provider)

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "managed_issue_stock"
    assert decision.context["mang_issu_cls_code"] == "1"


@pytest.mark.asyncio
async def test_security_status_blocks_investment_warning_code():
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(mrkt_warn_cls_code="2")
    svc = _service(security_info_provider=provider)

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "investment_warning_stock"


@pytest.mark.asyncio
async def test_security_status_blocks_configured_stock_status_code():
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(iscd_stat_cls_code="53")
    svc = _service(security_info_provider=provider)

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "investment_warning_stock"


@pytest.mark.asyncio
async def test_security_status_allows_investment_caution_54_by_default():
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(
        iscd_stat_cls_code="54",
        invt_caful_yn="Y",
    )
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        security_info_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.rule == "limit_tick_size"


@pytest.mark.asyncio
async def test_security_status_allows_market_warning_caution_code_by_default():
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(mrkt_warn_cls_code="1")
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        security_info_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.rule == "limit_tick_size"


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", ["52", "53"])
async def test_security_status_allows_sell_for_investment_risk_or_warning(status_code):
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(iscd_stat_cls_code=status_code)
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        security_info_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.SELL,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.rule == "limit_tick_size"


@pytest.mark.asyncio
async def test_security_status_blocks_sell_for_trading_halt():
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(iscd_stat_cls_code="58")
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        security_info_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.SELL,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "trading_halted_stock"


@pytest.mark.asyncio
async def test_security_status_blocks_investment_caution_when_enabled():
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(invt_caful_yn="Y")
    svc = _service(
        config=OrderPolicyConfig(block_investment_caution=True),
        security_info_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "investment_caution_stock"


@pytest.mark.asyncio
async def test_security_status_blocks_small_market_cap():
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(market_cap=50_000_000_000)
    svc = _service(
        config=OrderPolicyConfig(min_market_cap_won=100_000_000_000),
        security_info_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "market_cap_too_low"
    assert decision.context["market_cap_won"] == 50_000_000_000


@pytest.mark.asyncio
async def test_security_status_context_is_included_when_allowed():
    provider = AsyncMock()
    provider.get_current_price.return_value = _stock_info(market_cap=500_000_000_000)
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False, min_market_cap_won=100_000_000_000),
        security_info_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.context["market_cap_won"] == 500_000_000_000


@pytest.mark.asyncio
async def test_security_status_failure_blocks_by_default():
    provider = AsyncMock()
    provider.get_current_price.return_value = ResCommonResponse(rt_cd="1", msg1="API error")
    svc = _service(security_info_provider=provider)

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "security_status_unavailable"


@pytest.mark.asyncio
async def test_security_status_failure_can_fail_open():
    provider = AsyncMock()
    provider.get_current_price.return_value = ResCommonResponse(rt_cd="1", msg1="API error")
    svc = _service(
        config=OrderPolicyConfig(
            order_book_checks_enabled=False,
            security_status_fail_policy="allow",
        ),
        security_info_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.context["security_status_error"] == "API error"


@pytest.mark.asyncio
async def test_trade_flow_context_is_included_when_allowed():
    provider = AsyncMock()
    provider.get_snapshot.return_value = _flow_snapshot()
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        trade_flow_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.context["recent_trade_count"] == 3
    assert decision.context["execution_strength_pct"] == 105.0


@pytest.mark.asyncio
async def test_trade_flow_blocks_stale_recent_trade():
    provider = AsyncMock()
    provider.get_snapshot.return_value = _flow_snapshot(last_trade_age_sec=90.0)
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False, max_last_trade_age_sec=60.0),
        trade_flow_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "trade_flow_stale"


@pytest.mark.asyncio
async def test_trade_flow_blocks_low_recent_trade_count():
    provider = AsyncMock()
    provider.get_snapshot.return_value = _flow_snapshot(recent_trade_count=0)
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False, min_recent_trade_count=1),
        trade_flow_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "trade_flow_velocity_too_low"


@pytest.mark.asyncio
async def test_trade_flow_allows_low_recent_count_when_execution_strength_is_available():
    provider = AsyncMock()
    provider.get_snapshot.return_value = _flow_snapshot(
        recent_trade_count=0,
        execution_strength_pct=141.6,
    )
    svc = _service(
        config=OrderPolicyConfig(
            order_book_checks_enabled=False,
            min_recent_trade_count=1,
            min_execution_strength_pct=100.0,
        ),
        trade_flow_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.context["recent_trade_count"] == 0
    assert decision.context["execution_strength_pct"] == 141.6


@pytest.mark.asyncio
async def test_trade_flow_blocks_when_time_concluded_unavailable_for_velocity_check():
    provider = AsyncMock()
    provider.get_snapshot.return_value = _flow_snapshot(
        recent_trade_count=None,
        quality_flags=["time_concluded_unavailable"],
    )
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False, min_recent_trade_count=1),
        trade_flow_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "trade_flow_unavailable"
    assert decision.context["trade_flow_error"] == "time_concluded_unavailable"


@pytest.mark.asyncio
async def test_trade_flow_blocks_low_trade_value_per_min():
    provider = AsyncMock()
    provider.get_snapshot.return_value = _flow_snapshot(recent_trade_value_won=500_000)
    svc = _service(
        config=OrderPolicyConfig(
            order_book_checks_enabled=False,
            min_trade_value_per_min_won=1_000_000,
        ),
        trade_flow_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "trade_flow_value_velocity_too_low"


@pytest.mark.asyncio
async def test_trade_flow_failure_blocks_by_default():
    provider = AsyncMock()
    provider.get_snapshot.side_effect = RuntimeError("API error")
    svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        trade_flow_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.blocked is True
    assert decision.rule == "trade_flow_unavailable"


@pytest.mark.asyncio
async def test_trade_flow_failure_can_fail_open():
    provider = AsyncMock()
    provider.get_snapshot.side_effect = RuntimeError("API error")
    svc = _service(
        config=OrderPolicyConfig(
            order_book_checks_enabled=False,
            trade_flow_fail_policy="allow",
        ),
        trade_flow_provider=provider,
    )

    decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.context["trade_flow_error"] == "API error"


def test_decision_response_includes_adjusted_price():
    response = OrderPolicyDecision(
        allowed=False,
        rule="invalid_tick_size",
        reason="호가단위 보정 필요",
        adjusted_price=70_000,
    ).to_response()

    assert response.data["adjusted_price"] == 70_000


@pytest.mark.asyncio
async def test_disabled_policy_allows_without_validation():
    svc = _service(config=OrderPolicyConfig(enabled=False))

    decision = await svc.validate_order(
        stock_code="005930",
        price=-1,
        qty=0,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.adjusted_price == -1


@pytest.mark.asyncio
async def test_rejects_non_positive_qty_and_negative_price():
    svc = _service()

    qty_decision = await svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=0,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    price_decision = await svc.validate_order(
        stock_code="005930",
        price=-1,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert qty_decision.rule == "non_positive_qty"
    assert price_decision.rule == "negative_price"


@pytest.mark.asyncio
async def test_market_order_allowed_without_order_book_checks():
    svc = _service(config=OrderPolicyConfig(order_book_checks_enabled=False))

    decision = await svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert decision.allowed is True
    assert decision.rule == "market_order"


@pytest.mark.asyncio
async def test_market_buy_and_sell_can_be_disabled():
    buy_svc = _service(config=OrderPolicyConfig(allow_market_buy=False))
    sell_svc = _service(config=OrderPolicyConfig(allow_market_sell=False))

    buy = await buy_svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    sell = await sell_svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.SELL,
        exchange=Exchange.KRX,
    )

    assert buy.rule == "market_buy_disabled"
    assert sell.rule == "market_sell_disabled"


@pytest.mark.asyncio
async def test_order_book_missing_provider_and_exception_block():
    missing = _service(config=OrderPolicyConfig(order_book_checks_enabled=True))
    failing_provider = AsyncMock()
    failing_provider.get_asking_price.side_effect = RuntimeError("quote down")
    failing = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=True),
        quote_provider=failing_provider,
    )

    missing_decision = await missing.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    failing_decision = await failing.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert missing_decision.rule == "quote_unavailable"
    assert missing_decision.context["quote_error"] == "quote_provider_missing"
    assert failing_decision.rule == "quote_unavailable"
    assert failing_decision.context["quote_error"] == "quote down"


@pytest.mark.asyncio
async def test_order_book_blocks_missing_trading_value_and_qty_over_book():
    provider = AsyncMock()
    provider.get_asking_price.return_value = _quote(trading_value=0, ask_qty=100)
    trading_value_svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=True, min_trading_value_won=1),
        quote_provider=provider,
    )
    qty_provider = AsyncMock()
    qty_provider.get_asking_price.return_value = _quote(ask_qty=10)
    qty_svc = _service(config=OrderPolicyConfig(order_book_checks_enabled=True), quote_provider=qty_provider)

    trading_value = await trading_value_svc.validate_order(
        stock_code="005930",
        price=0,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    qty = await qty_svc.validate_order(
        stock_code="005930",
        price=0,
        qty=11,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert trading_value.rule == "trading_value_unavailable"
    assert qty.rule == "top_of_book_qty_short"


@pytest.mark.asyncio
async def test_security_status_provider_missing_fallback_and_exception_paths():
    missing = OrderPolicyService(
        config=OrderPolicyConfig(order_book_checks_enabled=False, security_status_checks_enabled=True),
    )

    class LegacyProvider:
        def get_current_price(self, stock_code):
            return _stock_info(market_cap=0)

    class FailingProvider:
        def get_current_price(self, stock_code, exchange=Exchange.KRX):
            raise RuntimeError("price down")

    fallback = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False, min_market_cap_won=1),
        security_info_provider=LegacyProvider(),
    )
    failing = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        security_info_provider=FailingProvider(),
    )

    missing_decision = await missing.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    fallback_decision = await fallback.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    failing_decision = await failing.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert missing_decision.context["security_status_error"] == "security_info_provider_missing"
    assert fallback_decision.rule == "market_cap_unavailable"
    assert failing_decision.context["security_status_error"] == "price down"


@pytest.mark.asyncio
async def test_trade_flow_missing_legacy_none_and_unavailable_paths():
    missing = OrderPolicyService(
        config=OrderPolicyConfig(
            order_book_checks_enabled=False,
            security_status_checks_enabled=False,
            trade_flow_checks_enabled=True,
        ),
    )

    class LegacyProvider:
        def get_snapshot(self, stock_code):
            return _flow_snapshot()

    legacy = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        trade_flow_provider=LegacyProvider(),
    )
    none_provider = MagicMock()
    none_provider.get_snapshot.return_value = None
    none_svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        trade_flow_provider=none_provider,
    )
    unavailable_provider = AsyncMock()
    unavailable_provider.get_snapshot.return_value = _flow_snapshot(
        execution_strength_pct=None,
        recent_trade_count=None,
        quality_flags=["conclusion_unavailable", "time_concluded_unavailable"],
    )
    unavailable_svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False),
        trade_flow_provider=unavailable_provider,
    )

    missing_decision = await missing.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    legacy_decision = await legacy.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    none_decision = await none_svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    unavailable_decision = await unavailable_svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert missing_decision.context["trade_flow_error"] == "trade_flow_provider_missing"
    assert legacy_decision.allowed is True
    assert none_decision.context["trade_flow_error"] == "snapshot_missing"
    assert unavailable_decision.context["trade_flow_error"] == "all_trade_flow_sources_unavailable"


@pytest.mark.asyncio
async def test_trade_flow_blocks_conclusion_unavailable_and_low_strength():
    conclusion_provider = AsyncMock()
    conclusion_provider.get_snapshot.return_value = _flow_snapshot(
        execution_strength_pct=None,
        quality_flags=["conclusion_unavailable"],
    )
    low_strength_provider = AsyncMock()
    low_strength_provider.get_snapshot.return_value = _flow_snapshot(execution_strength_pct=90.0)
    conclusion_svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False, min_execution_strength_pct=100.0),
        trade_flow_provider=conclusion_provider,
    )
    low_strength_svc = _service(
        config=OrderPolicyConfig(order_book_checks_enabled=False, min_execution_strength_pct=100.0),
        trade_flow_provider=low_strength_provider,
    )

    conclusion = await conclusion_svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )
    low_strength = await low_strength_svc.validate_order(
        stock_code="005930",
        price=70_000,
        qty=1,
        side=OrderSide.BUY,
        exchange=Exchange.KRX,
    )

    assert conclusion.context["trade_flow_error"] == "conclusion_unavailable"
    assert low_strength.rule == "trade_flow_strength_too_low"


# ── P0 0-2: OrderPolicy real_mode_overrides 분기 ──────────────────────

class _PaperEnv:
    is_paper_trading = True


class _RealEnv:
    is_paper_trading = False


def test_order_policy_paper_uses_top_level():
    cfg = OrderPolicyConfig(allow_market_buy=True, max_spread_pct=1.0, max_market_slippage_pct=1.0, max_top_of_book_participation_pct=100.0)
    svc = _service(config=cfg, env=_PaperEnv())
    assert svc._effective_allow_market_buy() is True
    assert svc._effective_max_spread_pct() == 1.0
    assert svc._effective_max_market_slippage_pct() == 1.0
    assert svc._effective_max_top_of_book_participation_pct() == 100.0


def test_order_policy_real_uses_override_defaults():
    cfg = OrderPolicyConfig(allow_market_buy=True, max_spread_pct=1.0, max_market_slippage_pct=1.0, max_top_of_book_participation_pct=100.0)
    svc = _service(config=cfg, env=_RealEnv())
    # canary 기본값
    assert svc._effective_allow_market_buy() is False
    assert svc._effective_max_spread_pct() == 0.5
    assert svc._effective_max_market_slippage_pct() == 0.5
    assert svc._effective_max_top_of_book_participation_pct() == 10.0


def test_order_policy_real_user_yaml_overrides():
    cfg = OrderPolicyConfig(
        allow_market_buy=True,
        max_spread_pct=1.0,
        max_market_slippage_pct=1.0,
        max_top_of_book_participation_pct=100.0,
        real_mode_overrides={
            "allow_market_buy": True,
            "max_spread_pct": 0.3,
            "max_market_slippage_pct": 0.3,
            "max_top_of_book_participation_pct": 5.0,
        },
    )
    svc = _service(config=cfg, env=_RealEnv())
    assert svc._effective_allow_market_buy() is True
    assert svc._effective_max_spread_pct() == 0.3
    assert svc._effective_max_market_slippage_pct() == 0.3
    assert svc._effective_max_top_of_book_participation_pct() == 5.0


def test_order_policy_real_mode_blocks_market_buy():
    """paper 에서 통과하던 시장가 매수가 real canary overlay 에서 차단되어야 한다."""
    cfg = OrderPolicyConfig(allow_market_buy=True)
    paper_svc = _service(config=cfg, env=_PaperEnv())
    real_svc = _service(config=cfg, env=_RealEnv())

    paper_decision = paper_svc._check_market_order_type(side=OrderSide.BUY, exchange=Exchange.KRX)
    real_decision = real_svc._check_market_order_type(side=OrderSide.BUY, exchange=Exchange.KRX)

    assert paper_decision is None
    assert real_decision is not None
    assert real_decision.rule == "market_buy_disabled"


# ── 매도(청산)는 유동성/조회 실패로 차단하지 않는다 ─────────────────────


async def _validate(svc, side, price=0, qty=10):
    return await svc.validate_order(
        stock_code="005930", price=price, qty=qty, side=side, exchange=Exchange.KRX,
    )


def _flow_provider(*, age=5.0, error=None):
    provider = MagicMock()
    provider.get_snapshot = AsyncMock(
        side_effect=error,
        return_value=ExecutionFlowSnapshot(
            code="005930", measured_at=datetime.now(), source="test",
            recent_trade_count=5, last_trade_age_sec=age,
        ),
    )
    return provider


def _quote_provider(resp):
    provider = MagicMock()
    provider.get_asking_price = AsyncMock(return_value=resp)
    return provider


_QUOTE_FAIL = ResCommonResponse(rt_cd=ErrorCode.API_ERROR.value, msg1="fail", data=None)


@pytest.mark.asyncio
@pytest.mark.parametrize("price", [0, 70_000])
@pytest.mark.parametrize(
    "rule, kwargs",
    [
        ("trade_flow_stale", {"trade_flow_provider": _flow_provider(age=90.0)}),
        ("trade_flow_unavailable", {"trade_flow_provider": _flow_provider(error=RuntimeError("timeout"))}),
        ("spread_too_wide", {"quote_provider": _quote_provider(_quote(ask=72_000))}),
        ("empty_order_book", {"quote_provider": _quote_provider(_quote(bid=0))}),
        ("trading_value_too_low", {"quote_provider": _quote_provider(_quote(trading_value=1))}),
        ("top_of_book_qty_short", {"quote_provider": _quote_provider(_quote(bid_qty=1))}),
        ("quote_unavailable", {"quote_provider": _quote_provider(_QUOTE_FAIL)}),
    ],
)
async def test_liquidity_checks_warn_but_do_not_block_sell(price, rule, kwargs):
    kwargs = {"quote_provider": _quote_provider(_quote(ask_qty=1 if rule == "top_of_book_qty_short" else 100)), **kwargs}
    if rule == "top_of_book_qty_short":
        kwargs["quote_provider"] = _quote_provider(_quote(ask_qty=1, bid_qty=1))
    logger = MagicMock()
    config = OrderPolicyConfig(min_trading_value_won=100_000_000)
    svc = _service(config=config, logger=logger, **kwargs)

    sell = await _validate(svc, OrderSide.SELL, price)
    assert sell.allowed is True
    assert sell.adjusted_price == price
    assert any(rule in str(c) and "SELL_ALLOWED" in str(c) for c in logger.warning.call_args_list)

    buy = await _validate(svc, OrderSide.BUY, price)
    assert buy.blocked is True
    assert buy.rule == rule


@pytest.mark.asyncio
async def test_sell_keeps_tick_adjustment_when_order_book_check_fails():
    svc = _service(quote_provider=_quote_provider(_QUOTE_FAIL))

    decision = await _validate(svc, OrderSide.SELL, 70_051)

    assert decision.allowed is True
    assert decision.adjusted_price == 70_000


@pytest.mark.asyncio
async def test_security_status_lookup_failure_does_not_block_sell():
    provider = MagicMock()
    provider.get_current_price = AsyncMock(return_value=_QUOTE_FAIL)
    svc = _service(quote_provider=_quote_provider(_quote()), security_info_provider=provider)

    assert (await _validate(svc, OrderSide.SELL)).allowed is True
    assert (await _validate(svc, OrderSide.BUY)).rule == "security_status_unavailable"


@pytest.mark.asyncio
async def test_limit_order_quote_failure_fail_open_keeps_limit_price():
    """fail-open 시 지정가가 0(시장가)으로 바뀌면 안 된다."""
    svc = _service(
        config=OrderPolicyConfig(quote_fail_policy="allow"),
        quote_provider=_quote_provider(_QUOTE_FAIL),
    )

    decision = await _validate(svc, OrderSide.BUY, 70_000)

    assert decision.allowed is True
    assert decision.adjusted_price == 70_000


@pytest.mark.asyncio
async def test_slow_lookups_do_not_delay_sell(monkeypatch):
    """시세 서버가 응답하지 않아도 매도는 조회 상한 시간 뒤 제출된다."""
    monkeypatch.setattr(OrderPolicyService, "SELL_CHECK_TIMEOUT_SEC", 0.01, raising=False)

    async def _hang(*_args, **_kwargs):
        await asyncio.Event().wait()

    svc = _service(
        quote_provider=MagicMock(get_asking_price=_hang),
        security_info_provider=MagicMock(get_current_price=_hang),
        trade_flow_provider=MagicMock(get_snapshot=_hang),
    )

    decision = await asyncio.wait_for(_validate(svc, OrderSide.SELL, 70_000), timeout=2)

    assert decision.allowed is True
    assert decision.adjusted_price == 70_000
