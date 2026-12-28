"""랭킹·시가총액 갭 리포트와 주식 조회 서비스 조립."""

from typing import Any, TYPE_CHECKING

from core.market_clock import MarketClock
from repositories.period_ranking_repository import PeriodRankingRepository
from repositories.sp500_repository import SP500Repository
from scheduler.strategy_scheduler_store import StrategySchedulerStore
from services.market_cap_gap_service import MarketCapGapService, YahooUsMarketCapProvider
from services.naver_market_snapshot_service import NaverMarketSnapshotService
from services.overseas_market_stats_service import OverseasMarketStatsService
from services.sparkline_service import SparklineService
from services.stock_query_service import StockQueryService
from view.web.market_mode_utils import is_market_enabled
from task.background.after_market.market_cap_gap_report_task import MarketCapGapReportTask
from task.background.after_market.daily_investor_flow_report_task import DailyInvestorFlowReportTask
from task.background.after_market.ranking_task import RankingTask
from task.background.after_market.ytd_ranking_report_task import YtdRankingReportTask

if TYPE_CHECKING:  # pragma: no cover
    from view.web.web_app_initializer import WebAppContext


class QueryBootstrap:
    """조회 서비스와 조회 기반 배치 태스크를 컨텍스트에 구성한다."""

    def __init__(self, context: "WebAppContext", us_market_calendar_factory) -> None:
        self._ctx = context
        self._us_market_calendar_factory = us_market_calendar_factory

    def run(
        self,
        *,
        config: dict[str, Any],
        is_overseas_us: bool,
        needs_batch: bool,
    ) -> None:
        ctx = self._ctx
        try:
            if is_overseas_us:
                ctx.ranking_task = None
                ctx.market_cap_gap_service = None
                ctx.market_cap_gap_report_kr_task = None
                ctx.market_cap_gap_report_us_task = None
                ctx.ytd_ranking_report_task = None
                ctx.daily_investor_flow_report_task = None
            else:
                ctx.ranking_task = RankingTask(
                    broker_api_wrapper=ctx.broker,
                    stock_code_repository=ctx.stock_code_repository,
                    env=ctx.env,
                    logger=ctx.logger,
                    market_clock=ctx.market_clock,
                    performance_profiler=ctx.pm,
                    notification_service=ctx.notification_service,
                    telegram_reporter=getattr(ctx, "telegram_reporter", None),
                    market_calendar_service=ctx._mcs,
                    market_data_service=ctx.market_data_service,
                    worker_pool=ctx.worker_pool,
                    stock_classification_repository=getattr(
                        ctx,
                        "theme_classification_repository",
                        None,
                    ),
                    period_ranking_repository=PeriodRankingRepository(),
                )
                self._build_market_cap_gap_tasks(config, needs_batch)

            self._build_overseas_market_stats()
            self._build_domestic_live_snapshot(is_overseas_us)
            ctx.sparkline_service = SparklineService(
                market_clock=ctx.market_clock, logger=ctx.logger
            )

            ctx.stock_query_service = StockQueryService(
                market_data_service=ctx.market_data_service,
                logger=ctx.logger,
                market_clock=ctx.market_clock,
                indicator_service=ctx.indicator_service,
                ranking_task=ctx.ranking_task,
                performance_profiler=ctx.pm,
                notification_service=ctx.notification_service,
                broker_api_wrapper=ctx.broker,
                streaming_logger=ctx.streaming_event_logger,
            )
        except Exception as exc:
            ctx.logger.critical(
                f"[ServiceBootstrap:QueryServices] 초기화 실패: {exc}",
                exc_info=True,
            )
            raise

    def _build_domestic_live_snapshot(self, is_overseas_us: bool) -> None:
        """국내 히트맵의 장중 시세 소스 (네이버 시총 페이지).

        국내장 run 에서만 만든다. 미국장 전용 run 은 이 화면을 쓰지 않는다.
        """
        ctx = self._ctx
        ctx.naver_market_snapshot_service = (
            None if is_overseas_us else NaverMarketSnapshotService(logger=ctx.logger)
        )

    def _build_overseas_market_stats(self) -> None:
        """미국장 시가총액/랭킹 화면용 통계 서비스.

        유니버스(S&P500) DB 는 없으면 생성에 외부 다운로드가 따라붙으므로 팩토리만 넘기고
        첫 조회 시점에 만든다. 준비에 실패해도 서비스는 빈 결과를 돌려줄 뿐 웹 시작을 막지 않는다.
        """
        ctx = self._ctx
        ctx.overseas_market_stats_service = None
        if not is_market_enabled(ctx, "overseas_us"):
            return
        us_calendar = self._us_market_calendar_factory(
            market_clock=MarketClock.for_us_equities(logger=ctx.logger),
            logger=ctx.logger,
        )
        ctx.overseas_market_stats_service = OverseasMarketStatsService(
            universe_factory=lambda: SP500Repository(logger=ctx.logger),
            provider=YahooUsMarketCapProvider(logger=ctx.logger),
            logger=ctx.logger,
            market_open_fn=us_calendar.is_regular_session_open,
        )

    def _build_market_cap_gap_tasks(self, config: dict[str, Any], needs_batch: bool) -> None:
        ctx = self._ctx
        if not needs_batch:
            ctx.market_cap_gap_service = None
            ctx.market_cap_gap_report_kr_task = None
            ctx.market_cap_gap_report_us_task = None
            ctx.ytd_ranking_report_task = None
            ctx.daily_investor_flow_report_task = None
            return

        ctx.market_cap_gap_service = MarketCapGapService.build_default(
            broker=ctx.broker,
            logger=ctx.logger,
        )
        kr_gap_enabled = config.get("market_cap_gap_report_kr_enabled", True)
        us_gap_enabled = config.get("market_cap_gap_report_us_enabled", True)
        gap_report_store = StrategySchedulerStore(logger=ctx.logger)
        ytd_report_enabled = config.get("ytd_ranking_report_enabled", True)
        ctx.ytd_ranking_report_task = YtdRankingReportTask(
            stock_repository=ctx.stock_repository,
            telegram_reporter=getattr(ctx, "telegram_reporter", None),
            market_calendar_service=ctx._mcs,
            market_clock=ctx.market_clock,
            scheduler_store=gap_report_store,
            worker_pool=ctx.worker_pool,
            logger=ctx.logger,
        ) if ytd_report_enabled else None
        investor_flow_enabled = config.get("daily_investor_flow_report_enabled", True)
        ctx.daily_investor_flow_report_task = DailyInvestorFlowReportTask(
            broker_api_wrapper=ctx.broker,
            telegram_reporter=getattr(ctx, "telegram_reporter", None),
            market_calendar_service=ctx._mcs,
            market_clock=ctx.market_clock,
            scheduler_store=gap_report_store,
            worker_pool=ctx.worker_pool,
            logger=ctx.logger,
        ) if investor_flow_enabled else None
        ctx.market_cap_gap_report_kr_task = MarketCapGapReportTask(
            market_cap_gap_service=ctx.market_cap_gap_service,
            telegram_reporter=getattr(ctx, "telegram_reporter", None),
            notification_service=ctx.notification_service,
            session="kr_close",
            market_calendar_service=ctx._mcs,
            market_clock=ctx.market_clock,
            scheduler_store=gap_report_store,
            logger=ctx.logger,
        ) if kr_gap_enabled else None

        us_gap_clock = MarketClock.for_us_equities(logger=ctx.logger)
        ctx.market_cap_gap_report_us_task = MarketCapGapReportTask(
            market_cap_gap_service=ctx.market_cap_gap_service,
            telegram_reporter=getattr(ctx, "telegram_reporter", None),
            notification_service=ctx.notification_service,
            session="us_close",
            market_calendar_service=self._us_market_calendar_factory(
                market_clock=us_gap_clock,
                logger=ctx.logger,
            ),
            market_clock=us_gap_clock,
            scheduler_store=gap_report_store,
            logger=ctx.logger,
        ) if us_gap_enabled else None
