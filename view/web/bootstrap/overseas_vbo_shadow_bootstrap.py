"""미국장 VBO 국면 게이트 비교용 Paper 경로 조립."""

from services.overseas_intraday_vbo_service import OverseasIntradayVBOShadowService
from services.overseas_order_execution_service import OverseasOrderExecutionService


def build_vbo_shadow(ctx, cfg, primary, common, journal, macd_opts, opts):
    orders = OverseasOrderExecutionService(
        broker=None, live_enabled=False, journal=journal,
        trade_repository=None, notification_service=None,
        journal_strategy_name=OverseasIntradayVBOShadowService.STRATEGY_NAME,
        paper_signal_source="overseas_vbo_no_regime_paper", logger=ctx.logger,
    )
    return OverseasIntradayVBOShadowService(
        primary_service=primary,
        candidate_service=common["candidate_service"],
        stock_query_service=common["stock_query_service"],
        order_execution_service=orders,
        position_sizing_service=common["position_sizing_service"],
        market_clock=common["market_clock"],
        market_regime_service=common["market_regime_service"],
        indicator_service=ctx.indicator_service,
        logger=ctx.logger,
        k_value=getattr(cfg, "k_value", 0.5),
        stop_loss_pct=getattr(cfg, "stop_loss_pct", -3.0),
        **macd_opts,
        **opts(cfg, OverseasIntradayVBOShadowService),
    )
