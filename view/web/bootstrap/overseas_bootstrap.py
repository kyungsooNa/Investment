"""OverseasBootstrap — 해외(미국장) 서비스·태스크 조립을 전담한다.

`ServiceContainer.run()` 에서 옮겨온 조립 경로를 담는다 — 관심종목 등락 알림,
dry-run 파이프라인(전략 7종 + suite + after-market 태스크), 수동 주문 게이팅 서비스,
장중 폴링 경로(전략 7종이 태스크 하나를 공유), 리스크게이트·대사 태스크.
조립 순서·조건·후주입은 이관 전과 동일하다.

**자동 전략 경로의 `live_enabled=False` 잠금은 이 파일이 유일한 조립 지점이다** —
수동 주문 서비스(`live_enabled=True`)와 별도 인스턴스라는 분리가 여기서 유지된다.
"""
from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from core.market_clock import MarketClock
from repositories.favorite_repository import MARKET_OVERSEAS_US
from repositories.overseas_trade_repository import OverseasTradeRepository
from services.event_shadow_journal_service import EventShadowJournalService
from services.favorite_price_alert_service import FavoritePriceAlertService
from services.overseas_buyable_gap_up_dryrun_service import OverseasBuyableGapUpDryRunService
from services.overseas_candidate_service import OverseasCandidateService, OverseasIntradayOhlcvCache
from services.overseas_channel_breakout_dryrun_service import OverseasChannelBreakoutDryRunService
from services.overseas_dryrun_suite_service import OverseasDryRunSuiteService
from services.overseas_fill_reconcile_service import OverseasFillReconcileService
from services.overseas_intraday_buyable_gap_up_service import OverseasIntradayBuyableGapUpService
from services.overseas_intraday_channel_breakout_service import (
    OverseasIntradayChannelBreakoutService,
)
from services.overseas_intraday_rsi2_service import OverseasIntradayRSI2Service
from services.overseas_intraday_squeeze_breakout_service import (
    OverseasIntradaySqueezeBreakoutService,
)
from services.overseas_intraday_vbo_service import OverseasIntradayVBOService
from services.overseas_inverse_etf_dryrun_service import OverseasInverseEtfDryRunService
from services.overseas_order_execution_service import OverseasOrderExecutionService
from services.overseas_pocket_pivot_dryrun_service import OverseasPocketPivotDryRunService
from services.overseas_position_sizing_service import OverseasPositionSizingService, extract_fx_krw_per_usd
from services.overseas_reconcile_service import OverseasReconcileService
from services.overseas_risk_gate_service import OverseasRiskGateService
from services.overseas_rsi2_dryrun_service import OverseasRSI2DryRunService
from services.overseas_squeeze_breakout_dryrun_service import OverseasSqueezeBreakoutDryRunService
from services.overseas_stock_sync_service import save_overseas_stock_code_list
from services.overseas_strategy_metadata_service import build_overseas_intraday_strategy_metadata
from services.overseas_vbo_dryrun_service import OverseasVBODryRunService
from services.us_market_calendar_service import USMarketCalendarService
from services.us_market_regime_service import USMarketRegimeService
from services.us_session_volume_service import USSessionVolumeService
from task.background.after_market.overseas_dryrun_task import OverseasDryRunTask
from task.background.after_market.overseas_fill_reconcile_task import OverseasFillReconcileTask
from task.background.intraday.overseas_opening_reconcile_task import (
    OverseasOpeningReconcileTask,
)
from task.background.intraday.overseas_favorite_price_alert_task import OverseasFavoritePriceAlertTask
from task.background.intraday.overseas_intraday_task import OverseasIntradayTask
from task.background.intraday.us_market_timing_daily_update_task import USMarketTimingDailyUpdateTask
from view.web.bootstrap.overseas_growth_strategy_bootstrap import OverseasGrowthStrategyBootstrap
from view.web.bootstrap.overseas_rsi2_shadow_bootstrap import build_rsi2_shadow
from view.web.bootstrap.overseas_vbo_shadow_bootstrap import build_vbo_shadow

if TYPE_CHECKING:  # pragma: no cover
    from view.web.web_app_initializer import WebAppContext


class OverseasBootstrap:
    def __init__(self, context: "WebAppContext") -> None:
        self._ctx = context

    def build_favorite_price_alert(self, config_dict: dict, *, needs_web: bool) -> None:
        """미국장 관심종목 5% 단위 등락 알림 조립.

        해외는 실시간 스트림 경로가 없어 국내(웹소켓 틱)와 달리 REST 폴링 태스크가
        틱을 공급한다. 알림 상태는 ET 날짜 기준으로 리셋해야 하므로 국내 인스턴스와
        상태 파일·today_provider 를 분리한다.
        """
        ctx = self._ctx
        ctx.overseas_favorite_price_alert_service = None
        ctx.overseas_favorite_price_alert_task = None

        alert_cfg = config_dict.get("overseas_favorite_alert", {})
        if not isinstance(alert_cfg, dict):
            alert_cfg = {}
        if not needs_web or not alert_cfg.get("enabled", True):
            return
        if ctx.notification_service is None or getattr(ctx, "favorite_repo", None) is None:
            return

        us_clock = MarketClock.for_us_equities(logger=ctx.logger)
        ctx.overseas_favorite_price_alert_service = FavoritePriceAlertService(
            favorite_repository=ctx.favorite_repo,
            notification_service=ctx.notification_service,
            stock_code_repository=getattr(ctx, "overseas_stock_code_repository", None),
            market=MARKET_OVERSEAS_US,
            state_file="data/overseas_favorite_price_alert_state.json",
            today_provider=us_clock.get_current_kst_date_str,
            logger=ctx.logger,
        )
        ctx.overseas_favorite_price_alert_task = OverseasFavoritePriceAlertTask(
            favorite_repository=ctx.favorite_repo,
            broker=ctx.broker,
            alert_service=ctx.overseas_favorite_price_alert_service,
            market_clock=us_clock,
            overseas_stock_code_repository=getattr(ctx, "overseas_stock_code_repository", None),
            us_market_calendar_service=USMarketCalendarService(us_clock, logger=ctx.logger),
            check_interval_sec=alert_cfg.get("poll_interval_sec", 60),
            logger=ctx.logger,
        )

    def build_dryrun_pipeline(self) -> None:
        """해외 VBO/PP/BGU/CB/RSI2/OSB/인버스 dry-run 조립 (주문 경로 없음).

        overseas_us active 분기와 국내 active 공존 경로가 공유한다.
        `overseas_stock_code_repository` 가 없으면 dry-run 부분은 no-op(수동 주문 게이팅
        서비스는 종목코드 저장소와 무관하므로 그 전에 배선한다). shadow 저널은 realtime
        경로에서 만든 인스턴스를 재사용하고, 없으면(overseas active 등) 새로 만든다.
        """
        ctx = self._ctx
        ctx.overseas_candidate_service = None
        ctx.overseas_vbo_dryrun_service = None
        ctx.overseas_pp_dryrun_service = None
        ctx.overseas_bgu_dryrun_service = None
        ctx.overseas_cb_dryrun_service = None
        ctx.overseas_rsi2_dryrun_service = None
        ctx.overseas_osb_dryrun_service = None
        ctx.overseas_inverse_etf_dryrun_service = None
        ctx.overseas_dryrun_task = None
        self._build_market_regime()
        if getattr(ctx, "event_shadow_journal_service", None) is None:
            ctx.event_shadow_journal_service = EventShadowJournalService(
                log_root="logs/strategies", logger=ctx.logger,
            )
        self._build_manual_order_service()
        if getattr(ctx, "overseas_stock_code_repository", None) is None:
            return
        overseas_stock_cfg = getattr(ctx.full_config, "overseas_stock", None)
        overseas_position_sizing_service = OverseasPositionSizingService(
            slot_usd=getattr(overseas_stock_cfg, "dryrun_slot_usd", 1000.0),
            max_qty=getattr(overseas_stock_cfg, "dryrun_max_qty", None),
            # P1-4: 총자산과 손절가를 아는 경로(장중)는 리스크 기반으로, 모르는 경로
            # (dry-run)는 고정 슬롯으로 자동 폴백한다.
            sizing_config=getattr(ctx.full_config, "position_sizing", None),
            operating_profile=str(getattr(ctx.full_config, "operating_profile", "canary")),
            is_real_mode_provider=lambda: not bool(
                getattr(getattr(ctx, "env", None), "is_paper_trading", True)
            ),
            logger=ctx.logger,
        )
        ctx.overseas_candidate_service = OverseasCandidateService(
            overseas_stock_code_repository=ctx.overseas_stock_code_repository,
            stock_query_service=ctx.stock_query_service,
            logger=ctx.logger,
        )

        async def _overseas_fx_provider():
            # KIS 해외 잔고(읽기 전용)에서 USD/KRW 환율 추출. 실패 시 None → KRW 생략.
            try:
                resp = await ctx.broker.get_overseas_balance()
            except Exception:
                return None
            return extract_fx_krw_per_usd(getattr(resp, "data", None))

        ctx.overseas_vbo_dryrun_service = OverseasVBODryRunService(
            candidate_service=ctx.overseas_candidate_service,
            stock_query_service=ctx.stock_query_service,
            shadow_journal=ctx.event_shadow_journal_service,
            logger=ctx.logger,
            indicator_service=ctx.indicator_service,
            position_sizing_service=overseas_position_sizing_service,
            fx_provider=_overseas_fx_provider,
            **self._vbo_macd_filter_opts(overseas_stock_cfg),
        )
        ctx.overseas_pp_dryrun_service = OverseasPocketPivotDryRunService(
            candidate_service=ctx.overseas_candidate_service,
            stock_query_service=ctx.stock_query_service,
            shadow_journal=ctx.event_shadow_journal_service,
            logger=ctx.logger,
            position_sizing_service=overseas_position_sizing_service,
            fx_provider=_overseas_fx_provider,
        )
        ctx.overseas_bgu_dryrun_service = OverseasBuyableGapUpDryRunService(
            candidate_service=ctx.overseas_candidate_service,
            stock_query_service=ctx.stock_query_service,
            shadow_journal=ctx.event_shadow_journal_service,
            logger=ctx.logger,
            position_sizing_service=overseas_position_sizing_service,
            fx_provider=_overseas_fx_provider,
        )
        ctx.overseas_cb_dryrun_service = OverseasChannelBreakoutDryRunService(
            candidate_service=ctx.overseas_candidate_service,
            stock_query_service=ctx.stock_query_service,
            indicator_service=ctx.indicator_service,
            shadow_journal=ctx.event_shadow_journal_service,
            logger=ctx.logger,
            position_sizing_service=overseas_position_sizing_service,
            fx_provider=_overseas_fx_provider,
        )
        ctx.overseas_rsi2_dryrun_service = OverseasRSI2DryRunService(
            candidate_service=ctx.overseas_candidate_service,
            stock_query_service=ctx.stock_query_service,
            shadow_journal=ctx.event_shadow_journal_service,
            logger=ctx.logger,
            position_sizing_service=overseas_position_sizing_service,
            fx_provider=_overseas_fx_provider,
        )
        ctx.overseas_osb_dryrun_service = OverseasSqueezeBreakoutDryRunService(
            candidate_service=ctx.overseas_candidate_service,
            stock_query_service=ctx.stock_query_service,
            shadow_journal=ctx.event_shadow_journal_service,
            logger=ctx.logger,
            position_sizing_service=overseas_position_sizing_service,
            fx_provider=_overseas_fx_provider,
        )
        ctx.overseas_inverse_etf_dryrun_service = OverseasInverseEtfDryRunService(
            stock_query_service=ctx.stock_query_service, market_regime_service=ctx.us_market_regime_service,
            shadow_journal=ctx.event_shadow_journal_service, logger=ctx.logger,
            position_sizing_service=overseas_position_sizing_service, fx_provider=_overseas_fx_provider)
        overseas_dryrun_suite = OverseasDryRunSuiteService(
            [
                ctx.overseas_vbo_dryrun_service,
                ctx.overseas_pp_dryrun_service,
                ctx.overseas_bgu_dryrun_service,
                ctx.overseas_cb_dryrun_service,
                ctx.overseas_rsi2_dryrun_service,
                ctx.overseas_osb_dryrun_service, ctx.overseas_inverse_etf_dryrun_service,
            ],
            logger=ctx.logger,
        )
        # 미국 정규장 마감(16:00 ET) 직후 트리거. O-1: 규칙 기반 NYSE 캘린더를
        # 주입해 미국 휴장일에는 실행을 스킵한다 (기존: 주말 필터만).
        dryrun_us_clock = MarketClock.for_us_equities(logger=ctx.logger)

        async def _refresh_overseas_universe():
            updated = await asyncio.to_thread(
                save_overseas_stock_code_list, force_update=False,
            )
            if updated:
                ctx.overseas_stock_code_repository.reload()
                ctx.overseas_candidate_service.clear_cache()

        ctx.overseas_dryrun_task = OverseasDryRunTask(
            dryrun_service=overseas_dryrun_suite,
            shadow_journal=ctx.event_shadow_journal_service,
            market_calendar_service=USMarketCalendarService(
                market_clock=dryrun_us_clock, logger=ctx.logger,
            ),
            market_clock=dryrun_us_clock,
            logger=ctx.logger,
            notification_service=ctx.notification_service,
            # Ticket-driven: 미국장 TimeDispatcher(time_dispatcher_us)가 NY 마감 후
            # 티켓을 발행하면 WorkerPool 이 execute() 를 호출한다(자체 AfterMarketLoop 미사용).
            worker_pool=ctx.worker_pool,
            # 국면은 기록 전용 — dry-run 은 관측 데이터라 차단하지 않는다.
            market_regime_service=ctx.us_market_regime_service,
            universe_refresh=_refresh_overseas_universe,
        )
        self._build_intraday_strategies(overseas_stock_cfg, overseas_position_sizing_service)

    def _fx_provider(self):
        """USD/KRW 환율 조회 async callable. 리스크 게이트의 원화 환산에 쓴다."""
        ctx = self._ctx

        async def _provider():
            try:
                resp = await ctx.broker.get_overseas_balance()
            except Exception:
                return None
            return extract_fx_krw_per_usd(getattr(resp, "data", None))

        return _provider

    def _build_market_regime(self) -> None:
        """미국장 국면 판정 서비스 + 개장 전 일일 갱신 태스크 조립.

        KIS 에 해외 지수 TR 이 없어 프록시 ETF(QQQ/NASD) 일봉으로 국내와 동일한 MA
        추세 로직을 돌린다. 소비처는 장중 VBO 신규 진입 게이트이며, 마감 후 dry-run
        은 라벨만 기록한다(차단 없음 — 게이트의 사후 검증용 관측 데이터 보존).
        """
        ctx = self._ctx
        us_clock = MarketClock.for_us_equities(logger=ctx.logger)
        us_calendar = USMarketCalendarService(us_clock, logger=ctx.logger)
        ctx.us_market_regime_service = USMarketRegimeService(
            stock_query_service=ctx.stock_query_service,
            market_clock=us_clock,
            logger=ctx.logger,
            us_market_calendar_service=us_calendar,
            notification_service=ctx.notification_service,
        )
        # 알림이 없으면 태스크가 할 일이 없다 — 국면 캐시는 거래일이 바뀌면 자동 갱신된다.
        ctx.us_market_timing_daily_update_task = USMarketTimingDailyUpdateTask(
            us_market_regime_service=ctx.us_market_regime_service,
            market_clock=us_clock,
            us_market_calendar_service=us_calendar,
            logger=ctx.logger,
        ) if ctx.notification_service is not None else None

    def _build_manual_order_service(self) -> None:
        """웹 수동 해외주문(`POST /api/overseas/order`) 전용 게이팅 서비스 배선.

        라우트가 broker 를 직접 호출하면 kill-switch 와 저널 기록을 우회한다(국내 수동
        주문은 `OrderExecutionService` 경유라 둘 다 걸린다). 수동 주문은 원래 발사되는
        경로이므로 `live_enabled=True` 이며, **자동 전략 경로는 별도 인스턴스**라
        `live_enabled=False` 잠금이 그대로 유지된다.
        """
        ctx = self._ctx
        # 미국 거래는 원화 원장(VirtualTradeRepository)이 아니라 USD 전용 원장에 남긴다.
        ctx.overseas_trade_repository = OverseasTradeRepository()
        # 원장은 주문 접수 시점 기록이라 미체결 지정가도 HOLD 로 잡힌다 — 브로커 체결내역
        # 대조로 사후 보정한다(`POST /api/overseas/trades/reconcile`).
        ctx.overseas_fill_reconcile_service = OverseasFillReconcileService(
            trade_repository=ctx.overseas_trade_repository,
            stock_query_service=ctx.stock_query_service,
            logger=ctx.logger,
        )
        us_clock = MarketClock.for_us_equities(logger=ctx.logger)
        # P1-3: 지금까지 수동 라우트에서만 호출돼 사람이 누르지 않으면 원장이 틀린 채로
        # 쌓였다. 마감 후 하루 1회 자동 실행한다.
        ctx.overseas_fill_reconcile_task = OverseasFillReconcileTask(
            reconcile_service=ctx.overseas_fill_reconcile_service,
            market_calendar_service=USMarketCalendarService(us_clock, logger=ctx.logger),
            market_clock=us_clock,
            logger=ctx.logger,
            notification_service=ctx.notification_service,
            worker_pool=getattr(ctx, "worker_pool", None),
        )
        ctx.overseas_manual_order_service = OverseasOrderExecutionService(
            broker=ctx.broker,
            live_enabled=True,
            journal=ctx.event_shadow_journal_service,
            kill_switch=getattr(ctx, "kill_switch_service", None),
            notification_service=ctx.notification_service,
            journal_strategy_name="수동매매_해외",
            logger=ctx.logger,
        )

    def _build_intraday_strategies(self, overseas_stock_cfg, position_sizing_service) -> None:
        """해외 장중 전략 폴링 경로 조립 (전략별 config 로 opt-in, 기본 전부 off).

        dry-run 은 마감 후 사후 평가라 발사 대상이 없다. 본 경로는 정규장 중 폴링가로
        진입/청산을 판정해 전략이 실제로 돌게 한다. 다만 **주문 서비스는
        `live_enabled=False` 로 고정**한다. `allow_live_trading` 은 수동 주문 경로용이며
        이 자동 경로를 열지 않는다.

        **잠금 사유 (2026-08-30 갱신 — 종전 사유 두 가지는 모두 낡았다)**:
        ① "해외 주문 TR 은 실전만 존재" 는 사실이 아니다. #606 에서 정규장 TR 로 바꾸며
        모의 쌍(VTTT1002U/VTTT1001U/VTTT1004U)이 추가됐고 `trid_provider` 가
        `is_paper_trading` 으로 분기한다. ② "Phase 5(canary/kill-switch/reconcile) 미완"
        도 아니다 — #934(영속화·kill switch·USD 리스크게이트·청산 재시도)와
        #935(개장/체결 대사 자동화·리스크 기반 사이징)로 안전장치는 배선됐다.

        **실제로 남은 잠금 사유는 하나, 엣지가 입증되지 않은 것이다.** 일봉 파라미터
        스윕은 전 조합에서 비용 후 음의 기댓값이었고(`reports/overseas_vbo_sweep_20260805.md`),
        장중 paper 교차검증에서 일봉 낙관이 실행 대비 1.138%p 과대임이 실측됐다
        (`reports/overseas_intraday_vs_daily_20260817.md`). 그래서 이 플래그를 여는 조건은
        "안전장치가 갖춰졌는가" 가 아니라 **"전략별 would-be 성과가 왕복비용(0.5%)을
        넘겼는가"** 다. todo_list.md 의 O-4·O-6·Phase 5 항목을 함께 볼 것.

        전략 7종은 **하나의 태스크·하나의 폴링 패스**를 공유한다 — 전략마다 태스크를
        두면 겹치는 심볼을 전략 수만큼 중복 조회한다. 주문 서비스와 paper 저널도
        공유하므로 전략을 켜도 늘어나는 것은 판정 비용뿐이다.

        신규 진입은 `USMarketRegimeService` 국면 게이트를 통과해야 한다
        (전략별 `market_timing_gate: false` 로 해제 가능). 손절/EOD 청산은 게이트 대상이 아니다.
        """
        ctx = self._ctx
        growth_bootstrap = OverseasGrowthStrategyBootstrap(ctx, overseas_stock_cfg)
        growth_bootstrap.reset()
        ctx.overseas_intraday_vbo_service = None
        ctx.overseas_intraday_cb_service = None
        ctx.overseas_intraday_rsi2_service = None
        ctx.overseas_intraday_bgu_service = None
        ctx.overseas_intraday_osb_service = None
        ctx.overseas_intraday_task = None
        ctx.overseas_opening_reconcile_task = None
        ctx.overseas_intraday_candidate_service = None

        vbo_cfg = getattr(overseas_stock_cfg, "intraday_vbo", None)
        enabled_any = getattr(vbo_cfg, "enabled", False) or any(
            getattr(getattr(overseas_stock_cfg, attr, None), "enabled", False)
            for attr in (
                "intraday_channel_breakout", "intraday_rsi2", "intraday_buyable_gap_up",
                "intraday_squeeze_breakout", "intraday_pocket_pivot",
                "intraday_minervini_stage2",
            )
        )
        if not enabled_any:
            return

        # `OverseasStockCodeRepository` 는 거래소별 시총 내림차순으로 저장된다. 장중은
        # 개장 후 수 분 안에 첫 폴링을 시작해야 하므로 300종목 전수 일봉 스캔 대신
        # 시총 상위 50종목 안에서 거래대금 후보를 고른다. top_n 을 50보다 크게 설정한
        # 경우에는 요청한 수만큼은 보존한다. 마감 후 dry-run 은 기존 300종목 서비스를
        # 계속 써서 관측 범위를 줄이지 않는다.
        intraday_configs = [
            vbo_cfg,
            getattr(overseas_stock_cfg, "intraday_channel_breakout", None),
            getattr(overseas_stock_cfg, "intraday_rsi2", None),
            getattr(overseas_stock_cfg, "intraday_buyable_gap_up", None),
            getattr(overseas_stock_cfg, "intraday_squeeze_breakout", None),
            getattr(overseas_stock_cfg, "intraday_pocket_pivot", None),
            getattr(overseas_stock_cfg, "intraday_minervini_stage2", None),
        ]
        enabled_top_ns = [
            int(getattr(cfg, "top_n", 20))
            for cfg in intraday_configs
            if cfg is not None and getattr(cfg, "enabled", False)
        ]
        intraday_max_universe = max([50, *enabled_top_ns])
        ctx.overseas_intraday_candidate_service = OverseasCandidateService(
            overseas_stock_code_repository=ctx.overseas_stock_code_repository,
            stock_query_service=(intraday_ohlcv_cache := OverseasIntradayOhlcvCache(ctx.stock_query_service)),
            logger=ctx.logger,
            max_universe=intraday_max_universe,
        )

        # 이 경로 전용 저널 — 국내 event_shadow 와 버퍼를 공유하면 틱마다 flush 할 때
        # 남의 기록이 US 거래일 파일로 딸려간다. 파일은 같은 디렉토리에 append 되므로
        # 소비 측(analyze/compare)은 signal_source 로 구분한다.
        paper_journal = EventShadowJournalService(log_root="logs/strategies", logger=ctx.logger)

        # P0-2/P0-3: 자동 경로에도 kill-switch 와 리스크 게이트를 배선한다. paper 에서는
        # live 분기를 타지 않아 무해하고, live 전환 시 배선 누락으로 무방비가 되는 것을 막는다.
        strategy_services: list = []
        overseas_risk_gate = OverseasRiskGateService(
            config=getattr(ctx.full_config, "risk_gate", None),
            fx_provider=self._fx_provider(),
            operating_profile=str(getattr(ctx.full_config, "operating_profile", "canary")),
            is_real_mode_provider=lambda: not bool(
                getattr(getattr(ctx, "env", None), "is_paper_trading", True)
            ),
            kill_switch=getattr(ctx, "kill_switch_service", None),
            logger=ctx.logger,
        )

        def _open_position_count() -> int:
            return sum(len(svc.get_state().get("positions") or {}) for svc in strategy_services)

        # 자동 전략 주문도 USD 원장에 남긴다(수동 서비스엔 미주입 — 라우트가 이미 기록해 이중기록).
        # 실계좌 잠금(live_enabled=False)은 유지. 모의계좌 실주문은 opt-in + 주문마다 모의 모드 확인.
        paper_orders = bool(getattr(overseas_stock_cfg, "intraday_paper_orders", False))
        order_execution_service = OverseasOrderExecutionService(
            broker=ctx.broker if paper_orders else None, live_enabled=False, paper_account_orders=paper_orders,
            is_paper_trading_provider=lambda: getattr(getattr(ctx, "env", None), "is_paper_trading", False) is True,
            journal=paper_journal,
            kill_switch=getattr(ctx, "kill_switch_service", None),
            risk_gate=overseas_risk_gate,
            open_position_count_provider=_open_position_count,
            notification_service=ctx.notification_service,
            trade_repository=getattr(ctx, "overseas_trade_repository", None),
            strategy_metadata=build_overseas_intraday_strategy_metadata(overseas_stock_cfg),
            logger=ctx.logger,
        )
        ctx.overseas_risk_gate_service = overseas_risk_gate
        intraday_us_clock = MarketClock.for_us_equities(logger=ctx.logger)
        us_calendar = USMarketCalendarService(
            market_clock=intraday_us_clock, logger=ctx.logger,
        )
        session_volume_service = USSessionVolumeService(
            us_market_calendar_service=us_calendar, logger=ctx.logger,
        )

        common = dict(
            candidate_service=ctx.overseas_intraday_candidate_service,
            stock_query_service=intraday_ohlcv_cache,
            order_execution_service=order_execution_service,
            session_volume_service=session_volume_service,
            market_clock=intraday_us_clock,
            position_sizing_service=position_sizing_service,
            market_regime_service=ctx.us_market_regime_service,
            logger=ctx.logger,
        )

        def _opts(cfg, service_cls=None):
            opts = dict(
                top_n=getattr(cfg, "top_n", 20),
                max_positions=getattr(cfg, "max_positions", 5),
                market_timing_gate=getattr(cfg, "market_timing_gate", True),
            )
            # P0-1: 장중 재시작에 보유·손절가가 사라지면 실계좌 포지션이 방치된다.
            if service_cls is not None:
                opts["state_file"] = service_cls.default_state_file()
            return opts

        services = strategy_services
        shadow_services = []
        if getattr(vbo_cfg, "enabled", False):
            # VBO 는 K·손절·MACD 필터 인자를 따로 받는다(베이스 공통 인자는 `common` 과 같은 값).
            ctx.overseas_intraday_vbo_service = OverseasIntradayVBOService(
                candidate_service=ctx.overseas_intraday_candidate_service,
                stock_query_service=intraday_ohlcv_cache,
                order_execution_service=order_execution_service,
                position_sizing_service=position_sizing_service,
                logger=ctx.logger,
                k_value=getattr(vbo_cfg, "k_value", 0.5),
                stop_loss_pct=getattr(vbo_cfg, "stop_loss_pct", -3.0),
                market_regime_service=ctx.us_market_regime_service,
                indicator_service=ctx.indicator_service,
                **self._vbo_macd_filter_opts(overseas_stock_cfg),
                **_opts(vbo_cfg, OverseasIntradayVBOService),
            )
            services.append(ctx.overseas_intraday_vbo_service)
            shadow_services.append(build_vbo_shadow(
                ctx, vbo_cfg, ctx.overseas_intraday_vbo_service, common, paper_journal,
                self._vbo_macd_filter_opts(overseas_stock_cfg), _opts,
            ))

        cb_cfg = getattr(overseas_stock_cfg, "intraday_channel_breakout", None)
        if getattr(cb_cfg, "enabled", False):
            ctx.overseas_intraday_cb_service = OverseasIntradayChannelBreakoutService(
                indicator_service=ctx.indicator_service, **common, **_opts(cb_cfg, OverseasIntradayChannelBreakoutService),
            )
            services.append(ctx.overseas_intraday_cb_service)

        rsi2_cfg = getattr(overseas_stock_cfg, "intraday_rsi2", None)
        if getattr(rsi2_cfg, "enabled", False):
            ctx.overseas_intraday_rsi2_service = OverseasIntradayRSI2Service(
                us_market_calendar_service=us_calendar, **common, **_opts(rsi2_cfg, OverseasIntradayRSI2Service),
            )
            services.append(ctx.overseas_intraday_rsi2_service)

            rsi2_shadow = build_rsi2_shadow(
                ctx, rsi2_cfg, ctx.overseas_intraday_rsi2_service,
                common, us_calendar, paper_journal,
            )
            shadow_services.append(rsi2_shadow)

        bgu_cfg = getattr(overseas_stock_cfg, "intraday_buyable_gap_up", None)
        if getattr(bgu_cfg, "enabled", False):
            ctx.overseas_intraday_bgu_service = OverseasIntradayBuyableGapUpService(
                **common, **_opts(bgu_cfg, OverseasIntradayBuyableGapUpService),
            )
            services.append(ctx.overseas_intraday_bgu_service)

        osb_cfg = getattr(overseas_stock_cfg, "intraday_squeeze_breakout", None)
        if getattr(osb_cfg, "enabled", False):
            ctx.overseas_intraday_osb_service = OverseasIntradaySqueezeBreakoutService(
                **common, **_opts(osb_cfg, OverseasIntradaySqueezeBreakoutService),
            )
            services.append(ctx.overseas_intraday_osb_service)

        growth_bootstrap.append_enabled(services, common, _opts)

        ctx.overseas_opening_reconcile_task = OverseasOpeningReconcileTask(
            reconcile_service=OverseasReconcileService(logger=ctx.logger),
            strategy_services=services,
            broker=ctx.broker,
            market_clock=intraday_us_clock,
            us_market_calendar_service=us_calendar,
            notification_service=ctx.notification_service,
            logger=ctx.logger,
        )
        ctx.overseas_intraday_task = OverseasIntradayTask(
            strategy_services=[*services, *shadow_services],
            broker=ctx.broker,
            market_clock=intraday_us_clock,
            us_market_calendar_service=us_calendar,
            shadow_journal=paper_journal, ohlcv_cache=intraday_ohlcv_cache,
            check_interval_sec=getattr(vbo_cfg, "poll_interval_sec", 60),
            session_prepare_delay_min=getattr(vbo_cfg, "session_prepare_delay_min", 5),
            eod_exit_before_min=getattr(vbo_cfg, "eod_exit_before_min", 10),
            logger=ctx.logger,
        )

    def _vbo_macd_filter_opts(self, overseas_stock_cfg) -> dict:
        cfg = getattr(overseas_stock_cfg, "vbo_macd_filter", None)
        return {
            "macd_filter_enabled": getattr(cfg, "enabled", False),
            "macd_fast_period": getattr(cfg, "fast_period", 12),
            "macd_slow_period": getattr(cfg, "slow_period", 26),
            "macd_signal_period": getattr(cfg, "signal_period", 9),
            "macd_min_histogram": getattr(cfg, "min_histogram", 0.0),
            "macd_histogram_rising_bars": getattr(cfg, "histogram_rising_bars", 2),
        }
