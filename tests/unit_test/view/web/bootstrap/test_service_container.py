"""ServiceContainer 단위 테스트.

`WebAppContext._bootstrap_services()` 본문에서 추출된 ServiceContainer가
컨텍스트에 핵심 서비스(StockQueryService, OrderExecutionService 등)와
태스크(RankingTask, WebSocketWatchdogTask 등)를 동일하게 주입하는지
스모크 테스트로 검증한다. 상세 검증은 기존
`tests/unit_test/view/web/test_web_app_initializer.py` 의
`test_initialize_services_*` 가 회귀 가드 역할을 한다.
"""
import contextlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from view.web.bootstrap.runtime_mode import RuntimeMode


SERVICE_CONTAINER_PATCH_NAMES = [
    "MinerviniStageService", "MinerviniUpdateTask",
    "PreMarketHealthCheckTask",
    "DailyPriceCollectorTask", "OhlcvUpdateTask", "AccountSnapshotCache",
    "PositionSizingService", "RiskGateService", "ExecutionFlowService",
    "OrderPolicyService", "DeferredOrderQueue", "OrderExecutionService",
    "OneilUniverseService", "NaverFinanceScraperService",
    "ThemeClassificationCollectorService", "ThemeClassificationTask", "ThemeDailyLeaderReportTask",
    "ThemeIntradayLeaderAlertTask", "IntradayVolumeSurgeAlertTask",
    "MarketIndexThresholdAlertTask",
    "MarketTimingDailyUpdateTask",
    "USMarketCalendarService",
    "BacktestMicrostructureCaptureService", "MicrostructureCaptureTask",
    "PremiumWatchlistGeneratorTask", "CacheWarmupTask", "OperationalBackupTask", "LogCleanupTask",
    "NewHighTask", "NewHighService", "StrategyLogReportTask",
    "StrategyLogReportService", "NotificationQueueTask",
    "AfterMarketReconcileTask", "OpeningPositionReconcileTask",
    "OpeningPositionReconcileService",
    "AiClient", "AiStockAnalyzer", "AIAnalysisService", "AiUsageLimiter",
    "AiNewsAnalyzer", "StockNewsCollectorService",
    "DartDisclosureClient", "DartDisclosureRepository",
    "DartDisclosureRuleService", "DartDisclosureMonitorTask",
    "CustomsTradeStatClient", "NationalTradeTrendWebClient", "TradeTrendMonitorTask",
    "YoutubeChannelRepository", "YoutubeDigestRepository",
    "YoutubeTranscriptCollectorService", "YoutubeDigestService", "YoutubeDigestTask",
]

REPOSITORY_BOOTSTRAP_PATCH_NAMES = [
    "CacheStore", "StockRepository", "PerformanceProfiler",
]

MARKET_DATA_BOOTSTRAP_PATCH_NAMES = [
    "RSRatingRepository", "RSRatingService", "StockClassificationRepository",
    "ThemeTradingValueSnapshotRepository",
    "ThemeLeaderService", "ThemeDailyLeaderService", "MarketDataService",
    "IndicatorService", "MessageBroker", "DlqManager", "WorkerPool",
    "TimeDispatcher", "DataQualityService",
]

QUERY_BOOTSTRAP_PATCH_NAMES = [
    "RankingTask", "MarketCapGapService", "MarketCapGapReportTask",
    "StockQueryService",
]

REALTIME_BOOTSTRAP_PATCH_NAMES = [
    "StreamingService", "EventShadowJournalService", "StrategyEventRouter",
    "ExecutionStrengthRepository", "PriceStreamService", "StreamingStockRepo",
    "PriceSubscriptionService", "WebSocketWatchdogTask",
]

BACKTEST_BOOTSTRAP_PATCH_NAMES = [
    "PostMarketReplayAuditService", "PostMarketReplayAuditTask",
    "NewHighStrategyCoverageBacktestService", "NewHighStrategyCoverageBacktestTask",
]

# 해외 조립은 `OverseasBootstrap` 으로 이관됐다. `USMarketCalendarService` 처럼 양쪽 모듈이
# 모두 참조하는 이름이 있으므로 해외 쪽 mock 은 `overseas_bootstrap.<이름>` 키로 등록한다
# — 같은 키로 넣으면 나중 것이 앞의 것을 덮어써서 어느 모듈의 mock 인지 알 수 없다.
OVERSEAS_BOOTSTRAP_PATCH_NAMES = [
    "OverseasFavoritePriceAlertTask", "FavoritePriceAlertService",
    "USMarketCalendarService",
]


@pytest.fixture
def patched_service_container_deps():
    """ServiceContainer 가 호출하는 모든 클래스를 mock 한다."""
    targets = [
        (name, patch(f"view.web.bootstrap.service_container.{name}", autospec=True))
        for name in SERVICE_CONTAINER_PATCH_NAMES
    ]
    targets.extend(
        (name, patch(f"view.web.bootstrap.backtest_task_bootstrap.{name}", autospec=True))
        for name in BACKTEST_BOOTSTRAP_PATCH_NAMES
    )
    targets.extend(
        (name, patch(f"view.web.bootstrap.repository_bootstrap.{name}", autospec=True))
        for name in REPOSITORY_BOOTSTRAP_PATCH_NAMES
    )
    targets.extend(
        (name, patch(f"view.web.bootstrap.market_data_bootstrap.{name}", autospec=True))
        for name in MARKET_DATA_BOOTSTRAP_PATCH_NAMES
    )
    targets.extend(
        (name, patch(f"view.web.bootstrap.query_bootstrap.{name}", autospec=True))
        for name in QUERY_BOOTSTRAP_PATCH_NAMES
    )
    targets.extend(
        (name, patch(f"view.web.bootstrap.realtime_bootstrap.{name}", autospec=True))
        for name in REALTIME_BOOTSTRAP_PATCH_NAMES
    )
    targets.extend(
        (f"overseas_bootstrap.{name}", patch(f"view.web.bootstrap.overseas_bootstrap.{name}", autospec=True))
        for name in OVERSEAS_BOOTSTRAP_PATCH_NAMES
    )
    with contextlib.ExitStack() as stack:
        mocks = {name: stack.enter_context(p) for name, p in targets}
        yield mocks


def _make_fake_context():
    ctx = SimpleNamespace()
    ctx.runtime_mode = RuntimeMode.ALL
    ctx.logger = MagicMock()
    ctx.logger.log_dir = "logs"
    ctx.full_config = {}
    ctx.env = MagicMock()
    ctx.env.is_paper_trading = True
    ctx.broker = MagicMock()
    ctx.market_clock = MagicMock()
    ctx._mcs = MagicMock()
    ctx.streaming_event_logger = MagicMock()
    ctx.stock_code_repository = MagicMock()
    ctx.virtual_repo = MagicMock()
    ctx.virtual_trade_service = MagicMock()
    ctx.backtest_journal_repository = MagicMock()
    ctx.notification_service = MagicMock()
    ctx.operator_alert_service = MagicMock()
    ctx.kill_switch_service = MagicMock()
    ctx.rejection_distribution_service = MagicMock()
    ctx.favorite_service = MagicMock()
    ctx.favorite_repo = MagicMock()
    ctx.program_trading_stream_service = MagicMock()
    ctx.telegram_reporter = MagicMock()
    ctx.pm = None
    ctx._get_enabled_strategy_names_for_report = MagicMock(return_value=[])
    return ctx


def test_service_container_creates_core_services(patched_service_container_deps):
    """MarketDataService, IndicatorService, DataQualityService 가 ctx 에 주입된다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    assert ctx.market_data_service is patched_service_container_deps["MarketDataService"].return_value
    assert ctx.indicator_service is patched_service_container_deps["IndicatorService"].return_value
    assert ctx.data_quality_service is patched_service_container_deps["DataQualityService"].return_value


def test_service_container_wires_shadow_standard_journal_provider(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    report_kwargs = patched_service_container_deps["StrategyLogReportService"].call_args.kwargs
    assert (
        report_kwargs["shadow_journal_provider"]
        is ctx.event_shadow_journal_service.get_standard_journal_records
    )


def test_service_container_builds_enabled_dart_disclosure_pipeline(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {
        "dart_disclosure": {
            "enabled": True,
            "api_key": "dart-test-key",
            "request_timeout_sec": 4,
        }
    }

    ServiceContainer(ctx).run()

    client_cls = patched_service_container_deps["DartDisclosureClient"]
    client_cls.assert_called_once_with("dart-test-key", timeout_sec=4.0)
    task_kwargs = patched_service_container_deps["DartDisclosureMonitorTask"].call_args.kwargs
    assert task_kwargs["favorite_repository"] is ctx.favorite_repo
    assert task_kwargs["telegram_reporter"] is ctx.telegram_reporter
    assert ctx.dart_disclosure_monitor_task is patched_service_container_deps[
        "DartDisclosureMonitorTask"
    ].return_value


def test_service_container_skips_dart_pipeline_without_key(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {"dart_disclosure": {"enabled": True, "api_key": ""}}

    ServiceContainer(ctx).run()

    assert ctx.dart_disclosure_monitor_task is None
    patched_service_container_deps["DartDisclosureClient"].assert_not_called()


def test_service_container_builds_enabled_trade_trend_monitor(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.runtime_mode = RuntimeMode.WEB
    ctx.full_config = {
        "trade_trend_monitor": {
            "enabled": True,
            "customs_service_key": "customs-key",
            "request_timeout_sec": 7,
            "customs_base_url": "https://example.test/sidotrade/",
            "customs_item_base_url": "https://example.test/sidoitemtrade/",
            "sido_code": "50",
            "sido_param_name": "sidoCd",
        }
    }

    ServiceContainer(ctx).run()

    client_cls = patched_service_container_deps["CustomsTradeStatClient"]
    client_cls.assert_called_once()
    client_kwargs = client_cls.call_args.kwargs
    assert client_kwargs["service_key"] == "customs-key"
    assert client_kwargs["base_url"] == "https://example.test/sidotrade/"
    assert client_kwargs["item_base_url"] == "https://example.test/sidoitemtrade/"
    assert client_kwargs["timeout_sec"] == 7.0
    assert client_kwargs["sido_code"] == "50"
    national_cls = patched_service_container_deps["NationalTradeTrendWebClient"]
    national_cls.assert_called_once()
    task_kwargs = patched_service_container_deps["TradeTrendMonitorTask"].call_args.kwargs
    assert task_kwargs["customs_client"] is client_cls.return_value
    assert task_kwargs["national_client"] is national_cls.return_value
    assert task_kwargs["telegram_reporter"] is ctx.telegram_reporter
    assert ctx.trade_trend_monitor_task is patched_service_container_deps[
        "TradeTrendMonitorTask"
    ].return_value


def test_service_container_builds_national_trade_trend_monitor_without_key(
    patched_service_container_deps,
):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.runtime_mode = RuntimeMode.WEB
    ctx.full_config = {"trade_trend_monitor": {"enabled": True, "customs_service_key": ""}}

    ServiceContainer(ctx).run()

    assert ctx.trade_trend_monitor_task is patched_service_container_deps[
        "TradeTrendMonitorTask"
    ].return_value
    patched_service_container_deps["CustomsTradeStatClient"].assert_not_called()
    patched_service_container_deps["NationalTradeTrendWebClient"].assert_called_once()
    task_kwargs = patched_service_container_deps["TradeTrendMonitorTask"].call_args.kwargs
    assert task_kwargs["customs_client"] is None


def test_service_container_builds_customs_client_for_web_when_monitor_disabled(
    patched_service_container_deps,
):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.runtime_mode = RuntimeMode.WEB
    ctx.full_config = {
        "trade_trend_monitor": {"enabled": False, "customs_service_key": "customs-key"}
    }

    ServiceContainer(ctx).run()

    client_cls = patched_service_container_deps["CustomsTradeStatClient"]
    client_cls.assert_called_once()
    assert ctx.trade_trend_customs_client is client_cls.return_value
    assert ctx.trade_trend_monitor_task is None


def test_service_container_builds_enabled_ai_stock_analyzer(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {
        "ai_analysis": {
            "enabled": True,
            "base_url": "https://ai.example/v1",
            "api_key": "test-key",
            "model": "test-model",
            "timeout_sec": 8,
            "max_tokens": 1536,
            "reasoning_effort": "low",
            "disclosure_summary_enabled": False,
            "daily_request_limit": 100,
            "disclosure_reserve": 20,
            "max_concurrent_requests": 2,
            "min_request_interval_sec": 1.0,
            "max_input_chars": 24000,
        }
    }

    ServiceContainer(ctx).run()

    ai_client_cls = patched_service_container_deps["AiClient"]
    patched_service_container_deps["AiUsageLimiter"].assert_called_once_with(
        daily_request_limit=100,
        disclosure_reserve=20,
    )
    # 일일 한도는 총량만 막으므로 순간 폭주·입력 팽창 방어는 별도로 주입돼야 한다.
    ai_client_cls.assert_called_once_with(
        base_url="https://ai.example/v1",
        api_key="test-key",
        model="test-model",
        timeout_sec=8.0,
        reasoning_effort="low",
        usage_limiter=patched_service_container_deps["AiUsageLimiter"].return_value,
        max_concurrent_requests=2,
        min_request_interval_sec=1.0,
        max_input_chars=24000,
        logger=ctx.logger,
    )
    patched_service_container_deps["AiStockAnalyzer"].assert_called_once_with(
        ai_client_cls.return_value,
        max_tokens=1536,
    )
    patched_service_container_deps["AIAnalysisService"].assert_called_once_with(
        ai_client_cls.return_value,
        provider_name="gemini",
        model="test-model",
        logger=ctx.logger,
        max_tokens=1536,
    )
    assert ctx.ai_stock_analyzer is patched_service_container_deps[
        "AiStockAnalyzer"
    ].return_value
    assert ctx.ai_analysis_service is patched_service_container_deps[
        "AIAnalysisService"
    ].return_value
    patched_service_container_deps["AiNewsAnalyzer"].assert_called_once_with(
        ai_client_cls.return_value,
        max_tokens=1536,
    )
    assert ctx.ai_news_analyzer is patched_service_container_deps[
        "AiNewsAnalyzer"
    ].return_value


def test_service_container_skips_ai_news_analyzer_when_disabled(
    patched_service_container_deps,
):
    """AI 비활성 시 분석기는 None 이지만 뉴스 수집기는 항상 생성된다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {"ai_analysis": {"enabled": False}}

    ServiceContainer(ctx).run()

    assert ctx.ai_news_analyzer is None
    patched_service_container_deps["AiNewsAnalyzer"].assert_not_called()
    assert ctx.stock_news_collector is patched_service_container_deps[
        "StockNewsCollectorService"
    ].return_value


def test_service_container_builds_youtube_digest_pipeline(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {
        "ai_analysis": {
            "enabled": True,
            "base_url": "http://localhost:11434/v1",
            "model": "qwen2.5",
        }
    }

    ServiceContainer(ctx).run()

    assert ctx.youtube_digest_task is patched_service_container_deps[
        "YoutubeDigestTask"
    ].return_value
    assert ctx.youtube_channel_repository is not None
    assert ctx.youtube_digest_repository is not None


def test_service_container_injects_youtube_proxy_config(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {
        "youtube_digest": {
            "proxy_type": "webshare",
            "proxy_username": "proxy-user",
            "proxy_password": "proxy-pass",
            "proxy_locations": ["kr", "jp"],
            "request_interval_sec": 7,
        }
    }

    ServiceContainer(ctx).run()

    patched_service_container_deps[
        "YoutubeTranscriptCollectorService"
    ].assert_called_once_with(
        logger=ctx.logger,
        proxy_type="webshare",
        proxy_username="proxy-user",
        proxy_password="proxy-pass",
        proxy_http_url="",
        proxy_https_url="",
        proxy_locations=("kr", "jp"),
        request_interval_sec=7.0,
    )


def test_service_container_skips_youtube_digest_when_ai_disabled(
    patched_service_container_deps,
):
    """다이제스트의 본체가 AI 요약이라 AI 없이는 태스크를 만들지 않는다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {"ai_analysis": {"enabled": False}}

    ServiceContainer(ctx).run()

    assert ctx.youtube_digest_task is None
    patched_service_container_deps["YoutubeDigestTask"].assert_not_called()


def test_youtube_digest_chunk_stays_under_ai_input_budget(
    patched_service_container_deps,
):
    """청크가 max_input_chars 를 넘으면 AiClient 가 뒤를 잘라 요약이 깨진다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {
        "ai_analysis": {
            "enabled": True,
            "base_url": "http://localhost:11434/v1",
            "model": "qwen2.5",
            "max_input_chars": 24000,
        }
    }

    ServiceContainer(ctx).run()

    kwargs = patched_service_container_deps["YoutubeDigestService"].call_args.kwargs
    assert kwargs["chunk_chars"] < 24000


def test_service_container_creates_query_and_order_services(patched_service_container_deps):
    """StockQueryService, OrderExecutionService, RiskGateService 가 ctx 에 주입된다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config["operating_profile"] = "canary"
    ServiceContainer(ctx).run()

    assert ctx.stock_query_service is patched_service_container_deps["StockQueryService"].return_value
    assert ctx.order_execution_service is patched_service_container_deps["OrderExecutionService"].return_value
    assert ctx.risk_gate_service is patched_service_container_deps["RiskGateService"].return_value
    assert (
        patched_service_container_deps["OrderExecutionService"].call_args.kwargs["operating_profile"]
        == "canary"
    )


def test_microstructure_capture_receives_stock_repository_for_stage2_pit(
    patched_service_container_deps,
):
    """캡처 태스크가 직전 거래일 Stage2 후보를 보충하도록 저장소를 받는다 (todo 1-8)."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    kwargs = patched_service_container_deps["MicrostructureCaptureTask"].call_args.kwargs
    assert kwargs["stage2_stock_repository"] is ctx.stock_repository


def test_operational_backup_uses_configured_offdisk_backup_root(patched_service_container_deps):
    """`operational_backup.backup_root` 로 백업·코퍼스 아카이브를 데이터 디스크 밖에 둘 수 있다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {"operational_backup": {"backup_root": "D:/investment_backups"}}
    ServiceContainer(ctx).run()

    kwargs = patched_service_container_deps["OperationalBackupTask"].call_args.kwargs
    assert kwargs["backup_root"] == "D:/investment_backups"


def test_operational_backup_defaults_to_data_dir_backup_root(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    kwargs = patched_service_container_deps["OperationalBackupTask"].call_args.kwargs
    assert kwargs["backup_root"] is None


def test_service_container_creates_theme_leader_service(patched_service_container_deps):
    """ThemeLeaderService, ThemeDailyLeaderService 와 분류 저장소가 ctx 에 주입된다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    assert ctx.theme_classification_repository is patched_service_container_deps[
        "StockClassificationRepository"].return_value
    assert ctx.theme_leader_service is patched_service_container_deps["ThemeLeaderService"].return_value
    assert ctx.theme_daily_leader_service is patched_service_container_deps[
        "ThemeDailyLeaderService"].return_value
    assert ctx.theme_trading_value_snapshot_repository is patched_service_container_deps[
        "ThemeTradingValueSnapshotRepository"
    ].return_value
    theme_kwargs = patched_service_container_deps["ThemeDailyLeaderService"].call_args.kwargs
    assert theme_kwargs["snapshot_repository"] is ctx.theme_trading_value_snapshot_repository


def test_service_container_passes_order_execution_retry_config(patched_service_container_deps):
    """config.order_execution 값이 OrderExecutionService submit retry 정책으로 주입된다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {
        "order_execution": {
            "order_max_retries": 5,
            "order_retry_delay_sec": 1,
        },
        "execution_quality_report": None,
    }
    ServiceContainer(ctx).run()

    kwargs = patched_service_container_deps["OrderExecutionService"].call_args.kwargs
    assert kwargs["order_max_retries"] == 5
    assert kwargs["order_retry_delay_sec"] == 1


def test_service_container_injects_market_buy_reference_price_provider(patched_service_container_deps):
    """RiskGateService가 시장가 매수 기준가격 provider와 함께 인스턴스화된다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    kwargs = patched_service_container_deps["RiskGateService"].call_args.kwargs
    provider = kwargs.get("market_buy_reference_price_provider")
    assert provider is not None
    assert callable(provider)


def test_service_container_creates_streaming_chain(patched_service_container_deps):
    """StreamingService, PriceStreamService, PriceSubscriptionService 인스턴스가 생성된다.

    streaming_service.set_* / set_streaming_stock_repo 등의 wiring 은 WiringPhase 가 담당하므로
    여기서는 ServiceContainer 가 wiring 을 호출하지 않는다는 invariant 도 함께 검증한다.
    """
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    assert ctx.streaming_service is patched_service_container_deps["StreamingService"].return_value
    assert ctx.price_stream_service is patched_service_container_deps["PriceStreamService"].return_value
    assert ctx.price_subscription_service is patched_service_container_deps["PriceSubscriptionService"].return_value
    ctx.streaming_service.set_price_stream_service.assert_not_called()
    ctx.streaming_service.set_streaming_stock_repo.assert_not_called()


def test_service_container_restores_pt_desired_from_snapshot_fallback(patched_service_container_deps):
    """부팅 시 저장 스냅샷의 PT 구독 종목을 StreamingStockRepo 복원 fallback으로 전달한다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.program_trading_stream_service.load_snapshot.return_value = {
        "subscribedCodes": ["005930", "000660"],
    }
    ServiceContainer(ctx).run()

    repo = patched_service_container_deps["StreamingStockRepo"].return_value
    repo.load_pt_desired_from_db.assert_called_once_with(
        "data/program_subscribe/program_trading.db",
        fallback_codes=["005930", "000660"],
    )


def test_service_container_batch_mode_skips_streaming_and_intraday_web_tasks(patched_service_container_deps):
    """BATCH 단독은 장마감 작업에 불필요한 실시간/장중/웹 task 생성을 건너뛴다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.runtime_mode = RuntimeMode.BATCH
    ServiceContainer(ctx).run()

    patched_service_container_deps["StreamingService"].assert_not_called()
    patched_service_container_deps["PriceStreamService"].assert_not_called()
    patched_service_container_deps["PriceSubscriptionService"].assert_not_called()
    patched_service_container_deps["WebSocketWatchdogTask"].assert_not_called()
    patched_service_container_deps["PreMarketHealthCheckTask"].assert_not_called()
    patched_service_container_deps["OpeningPositionReconcileTask"].assert_not_called()
    patched_service_container_deps["NotificationQueueTask"].assert_not_called()

    assert ctx.streaming_service is None
    assert ctx.price_stream_service is None
    assert ctx.price_subscription_service is None
    assert ctx.websocket_watchdog_task is None
    assert ctx.pre_market_health_check_task is None
    assert ctx.opening_position_reconcile_task is None
    assert ctx.notification_queue_task is None
    assert ctx.overseas_favorite_price_alert_task is None
    assert ctx.operational_backup_task is patched_service_container_deps["OperationalBackupTask"].return_value
    assert ctx.after_market_reconcile_task is patched_service_container_deps["AfterMarketReconcileTask"].return_value
    assert ctx.post_market_replay_audit_task is patched_service_container_deps["PostMarketReplayAuditTask"].return_value
    assert ctx.newhigh_strategy_coverage_backtest_task is patched_service_container_deps[
        "NewHighStrategyCoverageBacktestTask"
    ].return_value
    assert ctx.daily_price_collector_task is patched_service_container_deps["DailyPriceCollectorTask"].return_value
    assert ctx.order_execution_service is patched_service_container_deps["OrderExecutionService"].return_value


def test_service_container_web_mode_keeps_realtime_and_skips_trading_batch_tasks(patched_service_container_deps):
    """WEB 단독은 화면/API용 realtime chain 과 알림 task만 만들고 장중/장마감 task는 건너뛴다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.runtime_mode = RuntimeMode.WEB
    ServiceContainer(ctx).run()

    assert ctx.streaming_service is patched_service_container_deps["StreamingService"].return_value
    assert ctx.price_stream_service is patched_service_container_deps["PriceStreamService"].return_value
    assert ctx.price_subscription_service is patched_service_container_deps["PriceSubscriptionService"].return_value
    assert ctx.websocket_watchdog_task is patched_service_container_deps["WebSocketWatchdogTask"].return_value
    assert ctx.notification_queue_task is patched_service_container_deps["NotificationQueueTask"].return_value

    patched_service_container_deps["PreMarketHealthCheckTask"].assert_not_called()
    patched_service_container_deps["OpeningPositionReconcileTask"].assert_not_called()
    patched_service_container_deps["MinerviniUpdateTask"].assert_not_called()
    patched_service_container_deps["DailyPriceCollectorTask"].assert_not_called()
    patched_service_container_deps["OhlcvUpdateTask"].assert_not_called()
    patched_service_container_deps["AfterMarketReconcileTask"].assert_not_called()
    patched_service_container_deps["ThemeDailyLeaderReportTask"].assert_not_called()
    patched_service_container_deps["ThemeIntradayLeaderAlertTask"].assert_not_called()
    patched_service_container_deps["IntradayVolumeSurgeAlertTask"].assert_not_called()
    patched_service_container_deps["PostMarketReplayAuditTask"].assert_not_called()

    assert ctx.pre_market_health_check_task is None
    assert ctx.opening_position_reconcile_task is None
    assert ctx.minervini_update_task is None
    assert ctx.daily_price_collector_task is None
    assert ctx.ohlcv_update_task is None
    assert ctx.after_market_reconcile_task is None
    assert ctx.theme_intraday_leader_alert_task is None
    assert ctx.intraday_volume_surge_alert_task is None
    assert ctx.order_execution_service is patched_service_container_deps["OrderExecutionService"].return_value


def test_service_container_builds_overseas_favorite_price_alert_in_web_mode(patched_service_container_deps):
    """미국장 관심종목 알림은 웹 모드에서 US 클럭 기반 서비스·폴링 태스크로 조립된다."""
    from repositories.favorite_repository import MARKET_OVERSEAS_US
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.runtime_mode = RuntimeMode.WEB
    ServiceContainer(ctx).run()

    alert_cls = patched_service_container_deps["overseas_bootstrap.FavoritePriceAlertService"]
    overseas_kwargs = next(
        call.kwargs for call in alert_cls.call_args_list
        if call.kwargs.get("market") == MARKET_OVERSEAS_US
    )
    assert overseas_kwargs["favorite_repository"] is ctx.favorite_repo
    assert overseas_kwargs["state_file"] == "data/overseas_favorite_price_alert_state.json"
    assert overseas_kwargs["today_provider"]() == overseas_kwargs["today_provider"]()

    task_kwargs = patched_service_container_deps["overseas_bootstrap.OverseasFavoritePriceAlertTask"].call_args.kwargs
    assert task_kwargs["broker"] is ctx.broker
    assert task_kwargs["market_clock"].timezone_name == "America/New_York"
    assert ctx.overseas_favorite_price_alert_task is (
        patched_service_container_deps["overseas_bootstrap.OverseasFavoritePriceAlertTask"].return_value
    )


def test_service_container_disables_overseas_favorite_price_alert_via_config(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.runtime_mode = RuntimeMode.WEB
    ctx.full_config = {"overseas_favorite_alert": {"enabled": False}}
    ServiceContainer(ctx).run()

    patched_service_container_deps["overseas_bootstrap.OverseasFavoritePriceAlertTask"].assert_not_called()
    assert ctx.overseas_favorite_price_alert_task is None
    assert ctx.overseas_favorite_price_alert_service is None


def test_service_container_trading_mode_keeps_realtime_intraday_and_skips_web_batch_tasks(patched_service_container_deps):
    """TRADING 단독은 realtime chain 과 장중 task만 만들고 웹 알림/장마감 task는 건너뛴다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.runtime_mode = RuntimeMode.TRADING
    ServiceContainer(ctx).run()

    assert ctx.streaming_service is patched_service_container_deps["StreamingService"].return_value
    assert ctx.price_stream_service is patched_service_container_deps["PriceStreamService"].return_value
    assert ctx.price_subscription_service is patched_service_container_deps["PriceSubscriptionService"].return_value
    assert ctx.websocket_watchdog_task is patched_service_container_deps["WebSocketWatchdogTask"].return_value
    assert ctx.pre_market_health_check_task is patched_service_container_deps["PreMarketHealthCheckTask"].return_value
    assert ctx.opening_position_reconcile_task is patched_service_container_deps["OpeningPositionReconcileTask"].return_value
    assert ctx.cache_warmup_task is patched_service_container_deps["CacheWarmupTask"].return_value
    assert ctx.theme_intraday_leader_alert_task is patched_service_container_deps[
        "ThemeIntradayLeaderAlertTask"
    ].return_value
    assert ctx.intraday_volume_surge_alert_task is patched_service_container_deps[
        "IntradayVolumeSurgeAlertTask"
    ].return_value
    assert ctx.market_timing_daily_update_task is patched_service_container_deps[
        "MarketTimingDailyUpdateTask"
    ].return_value

    patched_service_container_deps["NotificationQueueTask"].assert_not_called()
    patched_service_container_deps["MinerviniUpdateTask"].assert_not_called()
    patched_service_container_deps["DailyPriceCollectorTask"].assert_not_called()
    patched_service_container_deps["OhlcvUpdateTask"].assert_not_called()
    patched_service_container_deps["AfterMarketReconcileTask"].assert_not_called()
    patched_service_container_deps["ThemeDailyLeaderReportTask"].assert_not_called()
    patched_service_container_deps["StrategyLogReportTask"].assert_not_called()
    patched_service_container_deps["PostMarketReplayAuditTask"].assert_not_called()
    patched_service_container_deps["NewHighStrategyCoverageBacktestTask"].assert_not_called()

    assert ctx.notification_queue_task is None
    assert ctx.minervini_update_task is None
    assert ctx.daily_price_collector_task is None
    assert ctx.ohlcv_update_task is None
    assert ctx.after_market_reconcile_task is None
    assert ctx.theme_daily_leader_report_task is None
    assert ctx.theme_intraday_leader_alert_task is patched_service_container_deps[
        "ThemeIntradayLeaderAlertTask"
    ].return_value
    assert ctx.intraday_volume_surge_alert_task is patched_service_container_deps[
        "IntradayVolumeSurgeAlertTask"
    ].return_value
    assert ctx.strategy_log_report_task is None
    assert ctx.post_market_replay_audit_task is None
    assert ctx.newhigh_strategy_coverage_backtest_task is None
    assert ctx.order_execution_service is patched_service_container_deps["OrderExecutionService"].return_value
    assert ctx.oneil_universe_service is patched_service_container_deps["OneilUniverseService"].return_value


def test_service_container_passes_strategy_dry_run_to_opening_reconcile(patched_service_container_deps):
    """가상 전략 원장이 브로커 잔고 대사로 강제 종결되지 않도록 dry-run을 전달한다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {"strategy_scheduler_dry_run": True}

    ServiceContainer(ctx).run()

    kwargs = patched_service_container_deps["OpeningPositionReconcileService"].call_args.kwargs
    assert kwargs["strategy_dry_run"] is True


def test_service_container_creates_universe_and_tasks(patched_service_container_deps):
    """OneilUniverseService, RankingTask, ThemeDailyLeaderReportTask, StrategyLogReportTask 가 생성된다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    assert ctx.oneil_universe_service is patched_service_container_deps["OneilUniverseService"].return_value
    assert ctx.ranking_task is patched_service_container_deps["RankingTask"].return_value
    ranking_kwargs = patched_service_container_deps["RankingTask"].call_args.kwargs
    assert "theme_daily_leader_service" not in ranking_kwargs
    assert ctx.theme_daily_leader_report_task is patched_service_container_deps[
        "ThemeDailyLeaderReportTask"
    ].return_value
    theme_report_kwargs = patched_service_container_deps["ThemeDailyLeaderReportTask"].call_args.kwargs
    assert theme_report_kwargs["ranking_task"] is ctx.ranking_task
    assert theme_report_kwargs["theme_daily_leader_service"] is ctx.theme_daily_leader_service
    assert ctx.theme_intraday_leader_alert_task is patched_service_container_deps[
        "ThemeIntradayLeaderAlertTask"
    ].return_value
    intraday_theme_kwargs = patched_service_container_deps[
        "ThemeIntradayLeaderAlertTask"
    ].call_args.kwargs
    assert intraday_theme_kwargs["ranking_task"] is ctx.ranking_task
    assert intraday_theme_kwargs["theme_daily_leader_service"] is ctx.theme_daily_leader_service
    assert intraday_theme_kwargs["report_repository"] is ctx.theme_trading_value_snapshot_repository
    volume_surge_kwargs = patched_service_container_deps[
        "IntradayVolumeSurgeAlertTask"
    ].call_args.kwargs
    assert volume_surge_kwargs["ranking_task"] is ctx.ranking_task
    assert volume_surge_kwargs["stock_query_service"] is ctx.stock_query_service
    assert volume_surge_kwargs["stock_classification_repository"] is ctx.theme_classification_repository
    assert ctx.strategy_log_report_task is patched_service_container_deps["StrategyLogReportTask"].return_value
    assert ctx.market_cap_gap_service is patched_service_container_deps["MarketCapGapService"].build_default.return_value
    assert patched_service_container_deps["MarketCapGapReportTask"].call_count == 2


def test_service_container_disables_kr_cap_gap_task_via_config(patched_service_container_deps):
    """config 플래그로 한국장 시총갭 리포트를 끄면 kr_task 만 None 이 된다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {"market_cap_gap_report_kr_enabled": False}
    ServiceContainer(ctx).run()

    assert ctx.market_cap_gap_report_kr_task is None
    assert ctx.market_cap_gap_report_us_task is patched_service_container_deps["MarketCapGapReportTask"].return_value
    assert patched_service_container_deps["MarketCapGapReportTask"].call_count == 1


def test_service_container_disables_us_cap_gap_task_via_config(patched_service_container_deps):
    """config 플래그로 미국장 시총갭 리포트를 끄면 us_task 만 None 이 된다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {"market_cap_gap_report_us_enabled": False}
    ServiceContainer(ctx).run()

    assert ctx.market_cap_gap_report_us_task is None
    assert ctx.market_cap_gap_report_kr_task is patched_service_container_deps["MarketCapGapReportTask"].return_value
    assert patched_service_container_deps["MarketCapGapReportTask"].call_count == 1


def test_service_container_does_not_wire_minervini_circular_pair(patched_service_container_deps):
    """MinerviniStage ↔ MinerviniUpdate 후주입은 WiringPhase 책임 — ServiceContainer 는 인스턴스만 만든다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    stage_instance = patched_service_container_deps["MinerviniStageService"].return_value
    update_instance = patched_service_container_deps["MinerviniUpdateTask"].return_value
    assert ctx.minervini_stage_service is stage_instance
    assert ctx.minervini_update_task is update_instance


def test_service_container_wires_overseas_dryrun_position_sizing(patched_service_container_deps):
    """overseas_us 모드의 VBO dry-run 에 사이징을 주입한다.

    P1-4 이후 리스크 기반 파라미터도 함께 넘어가지만, dry-run 은 총자산/손절가를
    모르므로 실제로는 고정 슬롯으로 폴백한다.
    """
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.market_mode = "overseas_us"
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        market_mode="overseas_us",
        overseas_stock={"dryrun_slot_usd": 750.0, "dryrun_max_qty": 4},
    )
    ctx.overseas_stock_code_repository = MagicMock()

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True) as sizing_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True) as candidate_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True) as dryrun_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True):
        ServiceContainer(ctx).run()

    sizing_kwargs = sizing_cls.call_args.kwargs
    assert sizing_kwargs["slot_usd"] == 750.0
    assert sizing_kwargs["max_qty"] == 4
    assert sizing_kwargs["logger"] is ctx.logger
    # P1-4: 리스크 기반 사이징용 config/프로파일도 함께 주입된다
    assert sizing_kwargs["sizing_config"] is ctx.full_config.position_sizing
    assert sizing_kwargs["operating_profile"] == ctx.full_config.operating_profile
    assert callable(sizing_kwargs["is_real_mode_provider"])
    dryrun_kwargs = dryrun_cls.call_args.kwargs
    assert dryrun_kwargs["candidate_service"] is candidate_cls.return_value
    assert dryrun_kwargs["position_sizing_service"] is sizing_cls.return_value
    # FX provider 배선: KIS 해외 잔고에서 USD/KRW 환율 추출(읽기 전용, 실주문 없음)
    fx_provider = dryrun_kwargs["fx_provider"]
    assert callable(fx_provider)


def test_service_container_wires_overseas_oneil_services_into_dryrun_suite(patched_service_container_deps):
    """해외 dry-run 태스크는 기존 6종과 PSQ 인버스 서비스를 함께 실행한다."""
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.market_mode = "overseas_us"
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        market_mode="overseas_us",
        overseas_stock={"dryrun_slot_usd": 750.0, "dryrun_max_qty": 4},
    )
    ctx.overseas_stock_code_repository = MagicMock()

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True) as sizing_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True) as candidate_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True) as vbo_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasPocketPivotDryRunService", autospec=True) as pp_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasBuyableGapUpDryRunService", autospec=True) as bgu_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasChannelBreakoutDryRunService", autospec=True) as cb_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasRSI2DryRunService", autospec=True) as rsi2_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasSqueezeBreakoutDryRunService", autospec=True) as osb_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasInverseEtfDryRunService", autospec=True) as inverse_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunSuiteService", autospec=True) as suite_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True) as task_cls:
        ServiceContainer(ctx).run()

    pp_kwargs = pp_cls.call_args.kwargs
    assert pp_kwargs["candidate_service"] is candidate_cls.return_value
    assert pp_kwargs["position_sizing_service"] is sizing_cls.return_value
    assert callable(pp_kwargs["fx_provider"])
    bgu_kwargs = bgu_cls.call_args.kwargs
    assert bgu_kwargs["candidate_service"] is candidate_cls.return_value
    assert bgu_kwargs["position_sizing_service"] is sizing_cls.return_value
    assert callable(bgu_kwargs["fx_provider"])
    cb_kwargs = cb_cls.call_args.kwargs
    assert cb_kwargs["candidate_service"] is candidate_cls.return_value
    assert cb_kwargs["indicator_service"] is ctx.indicator_service
    assert cb_kwargs["position_sizing_service"] is sizing_cls.return_value
    assert callable(cb_kwargs["fx_provider"])
    rsi2_kwargs = rsi2_cls.call_args.kwargs
    assert rsi2_kwargs["candidate_service"] is candidate_cls.return_value
    assert rsi2_kwargs["position_sizing_service"] is sizing_cls.return_value
    assert callable(rsi2_kwargs["fx_provider"])
    osb_kwargs = osb_cls.call_args.kwargs
    assert osb_kwargs["candidate_service"] is candidate_cls.return_value
    assert osb_kwargs["position_sizing_service"] is sizing_cls.return_value
    assert callable(osb_kwargs["fx_provider"])
    inverse_kwargs = inverse_cls.call_args.kwargs
    assert inverse_kwargs["stock_query_service"] is ctx.stock_query_service
    assert inverse_kwargs["market_regime_service"] is ctx.us_market_regime_service
    assert inverse_kwargs["position_sizing_service"] is sizing_cls.return_value
    assert callable(inverse_kwargs["fx_provider"])
    suite_cls.assert_called_once_with(
        [
            vbo_cls.return_value,
            pp_cls.return_value,
            bgu_cls.return_value,
            cb_cls.return_value,
            rsi2_cls.return_value,
            osb_cls.return_value,
            inverse_cls.return_value,
        ],
        logger=ctx.logger,
    )
    assert task_cls.call_args.kwargs["dryrun_service"] is suite_cls.return_value
    assert ctx.overseas_pp_dryrun_service is pp_cls.return_value
    assert ctx.overseas_bgu_dryrun_service is bgu_cls.return_value
    assert ctx.overseas_cb_dryrun_service is cb_cls.return_value
    assert ctx.overseas_rsi2_dryrun_service is rsi2_cls.return_value
    assert ctx.overseas_osb_dryrun_service is osb_cls.return_value
    assert ctx.overseas_inverse_etf_dryrun_service is inverse_cls.return_value


def test_service_container_wires_overseas_dryrun_us_market_clock(patched_service_container_deps):
    """overseas_us dry-run 태스크는 미국장 cron으로, 한국 캘린더/티켓 큐 없이 배선한다."""
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.market_mode = "overseas_us"
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        market_mode="overseas_us",
        overseas_stock={"dryrun_slot_usd": 1000.0},
    )
    ctx.overseas_stock_code_repository = MagicMock()

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True) as task_cls:
        ServiceContainer(ctx).run()

    task_kwargs = task_cls.call_args.kwargs
    # O-1: 규칙 기반 NYSE 캘린더가 주입된다 (미국 휴장일 스킵).
    us_calendar = patched_service_container_deps["overseas_bootstrap.USMarketCalendarService"].return_value
    assert task_kwargs["market_calendar_service"] is us_calendar
    # 미국 정규장 클럭 주입 (America/New_York)
    assert task_kwargs["market_clock"].timezone_name == "America/New_York"
    # Ticket-driven 전환: 미국장 TimeDispatcher(time_dispatcher_us)가 NY 마감 후
    # delay 만큼 대기 뒤 티켓을 발행 → WorkerPool 이 execute() 를 호출한다.
    assert task_kwargs["worker_pool"] is ctx.worker_pool
    assert task_kwargs["notification_service"] is ctx.notification_service
    # 미국장 전용 TimeDispatcher 가 NYSE 캘린더(mcs) + 미국장 클럭으로 생성된다.
    assert ctx.time_dispatcher_us is not None
    td_us_calls = [
        c for c in patched_service_container_deps["TimeDispatcher"].call_args_list
        if c.kwargs.get("db_path") == "data/time_dispatcher_state_us.db"
    ]
    assert len(td_us_calls) == 1
    # TimeDispatcher(us) 는 컨테이너 쪽에서 만들므로 그 모듈의 캘린더 mock 을 본다.
    assert td_us_calls[0].kwargs["mcs"] is patched_service_container_deps["USMarketCalendarService"].return_value
    assert td_us_calls[0].kwargs["market_clock"].timezone_name == "America/New_York"


@pytest.mark.asyncio
async def test_overseas_dryrun_refresh_reloads_repository_and_candidate_cache(
    patched_service_container_deps,
):
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.market_mode = "overseas_us"
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        market_mode="overseas_us",
        overseas_stock={"dryrun_slot_usd": 1000.0},
    )
    ctx.overseas_stock_code_repository = MagicMock()

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True) as candidate_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True) as task_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.save_overseas_stock_code_list", return_value=True) as sync:
        ServiceContainer(ctx).run()
        await task_cls.call_args.kwargs["universe_refresh"]()

    sync.assert_called_once_with(force_update=False)
    ctx.overseas_stock_code_repository.reload.assert_called_once_with()
    candidate_cls.return_value.clear_cache.assert_called_once_with()


def test_domestic_active_with_overseas_enabled_builds_dryrun_task(patched_service_container_deps):
    """active=domestic 이라도 enabled_market_modes 에 overseas_us 가 있으면 dry-run 태스크를 공존 조립한다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()  # market_mode 미설정 → domestic active (국내 전 서비스 조립)
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True) as task_cls:
        ServiceContainer(ctx).run()

    # 국내 active 서비스가 살아 있으면서(국내 fail-close 아님) 해외 dry-run 태스크도 조립된다.
    assert ctx.stock_query_service is patched_service_container_deps["StockQueryService"].return_value
    assert ctx.overseas_dryrun_task is task_cls.return_value


def test_intraday_vbo_not_built_when_disabled(patched_service_container_deps):
    """장중 VBO 폴링 경로는 config opt-in — 기본값(enabled=false)에선 미조립."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True):
        ServiceContainer(ctx).run()

    assert ctx.overseas_intraday_task is None
    assert ctx.overseas_intraday_vbo_service is None


@pytest.mark.parametrize("market_mode", ["domestic", "overseas_us"])
def test_intraday_vbo_built_with_order_path_locked(patched_service_container_deps, market_mode):
    """enabled=true 면 조립하되 주문 서비스는 live_enabled=False 로 고정한다(자동 실주문 잠금)."""
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.market_mode = market_mode
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        market_mode=market_mode,
        # allow_live_trading=True 여도 자동 경로는 열리지 않아야 한다.
        overseas_stock={"allow_live_trading": True, "intraday_vbo": {"enabled": True, "top_n": 7}},
    )

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True) as candidate_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasOrderExecutionService", autospec=True) as order_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayVBOService", autospec=True) as svc_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayTask", autospec=True) as task_cls:
        ServiceContainer(ctx).run()

    assert order_cls.call_args.kwargs["live_enabled"] is False
    assert svc_cls.call_args.kwargs["top_n"] == 7
    assert ctx.overseas_intraday_task is task_cls.return_value
    shared_query = svc_cls.call_args.kwargs["stock_query_service"]
    assert candidate_cls.call_args.kwargs["stock_query_service"] is shared_query
    assert task_cls.call_args.kwargs["ohlcv_cache"] is shared_query
    assert task_cls.call_args.kwargs["price_feed"] is ctx.overseas_favorite_price_alert_task.price_feed
    # 장중 paper 저널은 국내 event_shadow 와 버퍼를 공유하면 안 된다 —
    # 틱마다 flush 하므로 공유 시 남의 기록이 US 거래일 파일로 딸려간다.
    paper_journal = order_cls.call_args.kwargs["journal"]
    assert paper_journal is not ctx.event_shadow_journal_service
    assert task_cls.call_args.kwargs["shadow_journal"] is paper_journal


@pytest.mark.parametrize("flag", [False, True])
def test_intraday_paper_account_orders_follow_config(patched_service_container_deps, flag):
    """모의계좌 실주문은 opt-in 이고, 켜도 실계좌 잠금(live_enabled=False)은 유지한다."""
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.env.is_paper_trading = True
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={"intraday_paper_orders": flag, "intraday_vbo": {"enabled": True}},
    )

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasOrderExecutionService", autospec=True) as order_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayVBOService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayTask", autospec=True):
        ServiceContainer(ctx).run()

    kwargs = order_cls.call_args.kwargs
    assert kwargs["live_enabled"] is False
    assert kwargs["paper_account_orders"] is flag
    assert kwargs["is_paper_trading_provider"]() is True
    ctx.env.is_paper_trading = False
    assert kwargs["is_paper_trading_provider"]() is False
    # 끄면 broker 자체를 주입하지 않는다(구조적 잠금 유지).
    assert kwargs["broker"] is (ctx.broker if flag else None)


def test_intraday_uses_bounded_candidate_universe(patched_service_container_deps):
    """장중 준비가 300종목 전수 스캔으로 개장 후 수십 분 지연되면 안 된다.

    마감 후 dry-run은 기존 300종목 후보 서비스를 유지하고, 시간 민감한 장중 경로만
    시총순 상위 50종목으로 제한한 별도 후보 서비스를 공유한다.
    """
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={"intraday_vbo": {"enabled": True, "top_n": 10}},
    )
    dryrun_candidates = MagicMock(name="dryrun_candidates")
    intraday_candidates = MagicMock(name="intraday_candidates")

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True) as candidate_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayVBOService", autospec=True) as svc_cls:
        candidate_cls.side_effect = [dryrun_candidates, intraday_candidates]
        ServiceContainer(ctx).run()

    assert candidate_cls.call_count == 2
    assert "max_universe" not in candidate_cls.call_args_list[0].kwargs
    assert candidate_cls.call_args_list[1].kwargs["max_universe"] == 50
    assert svc_cls.call_args.kwargs["candidate_service"] is intraday_candidates


def test_intraday_vbo_gets_market_timing_gate(patched_service_container_deps):
    """장중 VBO 신규 진입은 미국장 국면 게이트를 거쳐야 한다."""
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={"intraday_vbo": {"enabled": True}},
    )

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasOrderExecutionService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayVBOService", autospec=True) as svc_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayTask", autospec=True):
        ServiceContainer(ctx).run()

    assert svc_cls.call_args.kwargs["market_regime_service"] is ctx.us_market_regime_service
    assert svc_cls.call_args.kwargs["market_timing_gate"] is True
    assert ctx.us_market_regime_service is not None


def test_intraday_vbo_gate_can_be_disabled_by_config(patched_service_container_deps):
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={"intraday_vbo": {"enabled": True, "market_timing_gate": False}},
    )

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasOrderExecutionService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayVBOService", autospec=True) as svc_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayTask", autospec=True):
        ServiceContainer(ctx).run()

    assert svc_cls.call_args.kwargs["market_timing_gate"] is False


def test_us_market_timing_daily_update_task_wired(patched_service_container_deps):
    """미국장 마켓타이밍 일일 알림 태스크가 조립·등록되어야 한다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True) as dryrun_cls:
        ServiceContainer(ctx).run()

    assert ctx.us_market_timing_daily_update_task is not None
    assert ctx.us_market_timing_daily_update_task.task_name == "us_market_timing_daily_update"
    # dry-run 은 차단이 아니라 기록 전용으로 국면을 받는다.
    assert dryrun_cls.call_args.kwargs["market_regime_service"] is ctx.us_market_regime_service


def _overseas_patches():
    from unittest.mock import patch as _p
    return [
        _p("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True),
        _p("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True),
        _p("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True),
        _p("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True),
    ]


def _run_with_overseas(ctx):
    from contextlib import ExitStack
    from view.web.bootstrap.service_container import ServiceContainer

    with ExitStack() as stack:
        for pt in _overseas_patches():
            stack.enter_context(pt)
        ServiceContainer(ctx).run()


def test_intraday_strategies_share_a_single_polling_task(patched_service_container_deps):
    """전략마다 태스크를 두면 겹치는 심볼을 중복 조회한다 — 태스크는 하나여야 한다."""
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={
            "intraday_vbo": {"enabled": True},
            "intraday_channel_breakout": {"enabled": True},
            "intraday_rsi2": {"enabled": True},
            "intraday_buyable_gap_up": {"enabled": True},
            "intraday_squeeze_breakout": {"enabled": True},
            "intraday_pocket_pivot": {"enabled": True},
            "intraday_minervini_stage2": {"enabled": True},
        },
    )

    _run_with_overseas(ctx)

    task = ctx.overseas_intraday_task
    assert task is not None
    assert len(task._strategies) == 9
    # 7개 운영 전략은 주문 서비스를 공유하고 VBO·RSI2 비교 경로는 각각 독립 Paper 서비스다.
    primary_orders = task._strategies[0]._orders
    assert all(s._orders is primary_orders for s in task._strategies[:7])
    assert len({id(s._orders) for s in task._strategies[-2:]}) == 2
    for shadow in task._strategies[-2:]:
        assert shadow._orders is not primary_orders
        assert shadow._orders._broker is None
        assert shadow._orders._ledger is None


def test_each_intraday_strategy_is_opt_in(patched_service_container_deps):
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={"intraday_rsi2": {"enabled": True}},
    )

    _run_with_overseas(ctx)

    assert ctx.overseas_intraday_rsi2_service is not None
    assert ctx.overseas_intraday_vbo_service is None
    assert ctx.overseas_intraday_cb_service is None
    assert len(ctx.overseas_intraday_task._strategies) == 2
    assert ctx.overseas_intraday_task._strategies[1]._primary_service is ctx.overseas_intraday_rsi2_service


def test_minervini_stage2_intraday_strategy_is_opt_in_and_order_locked(
    patched_service_container_deps,
):
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={
            "allow_live_trading": True,
            "default_exchange": "NYSE",
            "intraday_minervini_stage2": {"enabled": True},
        },
    )

    _run_with_overseas(ctx)

    service = ctx.overseas_intraday_minervini_stage2_service
    assert service is not None
    assert service in ctx.overseas_intraday_task._strategies
    assert service._default_exchange.value == "NYSE"
    assert service._orders._live_enabled is False


def test_no_intraday_task_when_all_strategies_disabled(patched_service_container_deps):
    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()

    _run_with_overseas(ctx)

    assert ctx.overseas_intraday_task is None
    assert ctx.overseas_intraday_pp_service is None


def test_intraday_strategies_keep_order_path_locked(patched_service_container_deps):
    """전략을 늘려도 자동 실주문 잠금(live_enabled=False)은 유지된다."""
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        # allow_live_trading=True 여도 자동 경로는 열리지 않아야 한다.
        overseas_stock={"allow_live_trading": True,
                        "intraday_squeeze_breakout": {"enabled": True}},
    )

    _run_with_overseas(ctx)

    orders = ctx.overseas_intraday_osb_service._orders
    assert orders._live_enabled is False
    assert orders._broker is None


def test_intraday_strategies_receive_market_timing_gate(patched_service_container_deps):
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={
            "intraday_channel_breakout": {"enabled": True},
            "intraday_pocket_pivot": {"enabled": True, "market_timing_gate": False},
        },
    )

    _run_with_overseas(ctx)

    assert ctx.overseas_intraday_cb_service._regime is ctx.us_market_regime_service
    assert ctx.overseas_intraday_cb_service._market_timing_gate is True
    assert ctx.overseas_intraday_pp_service._market_timing_gate is False


def test_intraday_auto_path_gets_kill_switch_and_risk_gate(patched_service_container_deps):
    """P0-2/P0-3: live 전환 시 무방비가 되지 않도록 자동 경로에도 게이트를 배선한다."""
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.kill_switch_service = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={"intraday_channel_breakout": {"enabled": True}},
    )

    _run_with_overseas(ctx)

    orders = ctx.overseas_intraday_cb_service._orders
    assert orders._kill_switch is ctx.kill_switch_service
    assert orders._risk_gate is ctx.overseas_risk_gate_service
    # 게이트를 붙여도 자동 실주문 잠금은 그대로다
    assert orders._live_enabled is False


def test_intraday_strategies_get_distinct_state_files(patched_service_container_deps):
    """P0-1: 전략별 상태 파일이 분리돼야 서로의 포지션을 덮어쓰지 않는다."""
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={
            "intraday_channel_breakout": {"enabled": True},
            "intraday_pocket_pivot": {"enabled": True},
        },
    )

    _run_with_overseas(ctx)

    cb_file = ctx.overseas_intraday_cb_service._state_file
    pp_file = ctx.overseas_intraday_pp_service._state_file
    assert cb_file and pp_file and cb_file != pp_file


def test_intraday_vbo_gets_its_own_state_file(patched_service_container_deps):
    """P0-1: VBO 도 상태 파일이 배선돼야 장중 재시작·EOD 청산 실패에 보유를 잃지 않는다."""
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={
            "intraday_vbo": {"enabled": True},
            "intraday_channel_breakout": {"enabled": True},
        },
    )

    _run_with_overseas(ctx)

    vbo_file = ctx.overseas_intraday_vbo_service._state_file
    assert vbo_file and vbo_file != ctx.overseas_intraday_cb_service._state_file

    shadow = next(
        svc for svc in ctx.overseas_intraday_task._strategies
        if svc.STRATEGY_NAME == "LarryWilliamsVBO_overseas_intraday_no_regime"
    )
    assert shadow._primary_service is ctx.overseas_intraday_vbo_service
    assert shadow._state_file != vbo_file
    assert shadow._orders._live_enabled is False
    assert shadow._orders._broker is None
    assert shadow._orders._ledger is None
    assert shadow._orders._journal_strategy_name == shadow.STRATEGY_NAME
    assert shadow._orders._paper_signal_source == "overseas_vbo_no_regime_paper"


def test_open_position_count_spans_all_strategies(patched_service_container_deps):
    """동시 보유 한도는 전략 합계 기준이어야 한다 — 전략별로 세면 한도가 배로 늘어난다."""
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={
            "intraday_channel_breakout": {"enabled": True},
            "intraday_pocket_pivot": {"enabled": True},
        },
    )

    _run_with_overseas(ctx)

    cb = ctx.overseas_intraday_cb_service
    pp = ctx.overseas_intraday_pp_service
    cb._positions = {"AAA": {}}
    pp._positions = {"BBB": {}, "CCC": {}}

    provider = cb._orders._open_position_count_provider
    assert provider() == 3


def test_fill_reconcile_task_is_wired_even_without_intraday(patched_service_container_deps):
    """체결 대사는 수동 주문 원장에도 필요하다 — 장중 전략과 무관하게 배선된다."""
    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()

    _run_with_overseas(ctx)

    task = ctx.overseas_fill_reconcile_task
    assert task is not None
    assert task.task_name == "overseas_fill_reconcile"
    assert task._service is ctx.overseas_fill_reconcile_service


def test_opening_reconcile_task_sees_all_intraday_strategies(patched_service_container_deps):
    """개장 대사는 전략 합산 포지션을 봐야 한다 — 일부만 보면 drift 오탐이 난다."""
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={
            "intraday_channel_breakout": {"enabled": True},
            "intraday_pocket_pivot": {"enabled": True},
        },
    )

    _run_with_overseas(ctx)

    task = ctx.overseas_opening_reconcile_task
    assert task is not None
    assert len(task._strategies) == 2
    # 같은 전략 인스턴스를 봐야 한다(리스트는 각자 복사본)
    assert task._strategies == ctx.overseas_intraday_task._strategies
    assert ctx.overseas_intraday_cb_service in task._strategies
    assert ctx.overseas_intraday_pp_service in task._strategies


def test_no_opening_reconcile_task_without_intraday_strategies(patched_service_container_deps):
    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()

    _run_with_overseas(ctx)

    assert ctx.overseas_opening_reconcile_task is None


def test_manual_overseas_order_service_wired_with_kill_switch(patched_service_container_deps):
    """수동 해외주문 경로는 kill-switch 게이트를 거쳐야 한다 — 라우트가 broker 를 직접
    호출하면 킬스위치가 우회되므로 게이팅 서비스를 배선한다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasOrderExecutionService", autospec=True) as order_cls:
        ServiceContainer(ctx).run()

    assert ctx.overseas_manual_order_service is order_cls.return_value
    kwargs = order_cls.call_args.kwargs
    assert kwargs["live_enabled"] is True  # 수동 주문은 실제로 발사되는 경로
    assert kwargs["kill_switch"] is ctx.kill_switch_service
    assert kwargs["broker"] is ctx.broker
    assert kwargs["journal_strategy_name"] == "수동매매_해외"


def test_overseas_trade_repository_wired_when_overseas_enabled(patched_service_container_deps):
    """미국 거래는 원화 원장(VirtualTrade)이 아니라 USD 전용 원장에 기록한다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasOrderExecutionService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasTradeRepository", autospec=True) as repo_cls:
        ServiceContainer(ctx).run()

    assert ctx.overseas_trade_repository is repo_cls.return_value


def test_overseas_trade_repository_absent_without_overseas_enabled(patched_service_container_deps):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.overseas_stock_code_repository = MagicMock()
    ServiceContainer(ctx).run()

    assert ctx.overseas_trade_repository is None


def test_manual_overseas_order_service_absent_without_overseas_enabled(patched_service_container_deps):
    """overseas_us 가 enabled 가 아니면 수동 주문 게이팅 서비스도 없다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.overseas_stock_code_repository = MagicMock()
    ServiceContainer(ctx).run()

    assert ctx.overseas_manual_order_service is None


def test_manual_order_service_does_not_unlock_automatic_path(patched_service_container_deps):
    """수동 경로가 live_enabled=True 여도 자동 VBO 경로는 잠금(False)을 유지한다."""
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={"allow_live_trading": True, "intraday_vbo": {"enabled": True}},
    )

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasOrderExecutionService", autospec=True) as order_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayVBOService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasIntradayTask", autospec=True):
        ServiceContainer(ctx).run()

    live_flags = [c.kwargs["live_enabled"] for c in order_cls.call_args_list]
    assert live_flags == [True, False]  # [수동, 자동] — 자동은 잠금 유지
    for call in order_cls.call_args_list:
        assert call.kwargs["notification_service"] is ctx.notification_service


def test_domestic_active_without_overseas_enabled_skips_dryrun_task(patched_service_container_deps):
    """overseas_us 가 enabled 에 없으면 dry-run 태스크는 조립되지 않는다(None)."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()  # enabled 미설정 → domestic 단독
    ctx.overseas_stock_code_repository = MagicMock()
    ServiceContainer(ctx).run()

    assert ctx.overseas_dryrun_task is None


@pytest.mark.asyncio
async def test_overseas_fx_provider_is_shared_and_selects_usd(patched_service_container_deps):
    """장중 위험검사와 마감 후 dry-run이 USD 환율 캐시를 공유한다."""
    from config.config_loader import AppConfig
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.market_mode = "overseas_us"
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        market_mode="overseas_us",
        overseas_stock={"dryrun_slot_usd": 750.0, "intraday_vbo": {"enabled": True}},
    )
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.broker.get_overseas_present_balance = AsyncMock(
        return_value=SimpleNamespace(rt_cd="0", data={"output2": [
            {"crcy_cd": "CNY", "frst_bltn_exrt": "200.28"},
            {"crcy_cd": "USD", "frst_bltn_exrt": "1357.5"},
        ]})
    )

    with patch("view.web.bootstrap.overseas_bootstrap.OverseasPositionSizingService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasCandidateService", autospec=True), \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasVBODryRunService", autospec=True) as dryrun_cls, \
         patch("view.web.bootstrap.overseas_bootstrap.OverseasDryRunTask", autospec=True):
        ServiceContainer(ctx).run()

    fx_provider = dryrun_cls.call_args.kwargs["fx_provider"]
    assert await fx_provider() == 1357.5
    assert ctx.overseas_risk_gate_service._fx_provider == fx_provider
    assert await ctx.overseas_risk_gate_service.notional_krw(limit_price_usd=100, qty=2) == 271500
    ctx.broker.get_overseas_present_balance.assert_awaited_once()


def test_service_container_wires_execution_strength_recorder(patched_service_container_deps):
    """체결강도 recorder(repo)가 생성되어 PriceStreamService에 주입된다 (todo 1-5)."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()

    es_repo = patched_service_container_deps["ExecutionStrengthRepository"].return_value
    assert ctx.execution_strength_repo is es_repo
    kwargs = patched_service_container_deps["PriceStreamService"].call_args.kwargs
    assert kwargs["execution_strength_recorder"] is es_repo


def test_service_container_disables_execution_strength_capture_via_config(
    patched_service_container_deps,
):
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ctx.full_config = {"execution_strength_capture_enabled": False}
    ServiceContainer(ctx).run()

    patched_service_container_deps["ExecutionStrengthRepository"].assert_not_called()
    assert ctx.execution_strength_repo is None
    kwargs = patched_service_container_deps["PriceStreamService"].call_args.kwargs
    assert kwargs["execution_strength_recorder"] is None


def test_intraday_auto_path_records_into_usd_ledger(patched_service_container_deps):
    """자동 전략 주문이 USD 원장에 남아야 미국장 모의투자 화면이 채워진다.

    종전에는 원장에 쓰는 경로가 웹 수동주문 하나뿐이라, 전략이 돌아 알림·저널이 남아도
    `/api/overseas/trades` 는 항상 비어 있었다.
    """
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={"intraday_vbo": {"enabled": True}},
    )

    _run_with_overseas(ctx)

    orders = ctx.overseas_intraday_vbo_service._orders
    assert orders._ledger is ctx.overseas_trade_repository
    metadata = orders._strategy_metadata["LarryWilliamsVBO_overseas_intraday"]
    assert len(metadata["config_hash"]) == 12
    assert metadata["strategy_version"] == "1"


def test_manual_order_service_does_not_double_write_ledger(patched_service_container_deps):
    """수동 주문은 라우트가 이미 원장에 기록한다 — 서비스에도 주입하면 이중기록이 된다."""
    from config.config_loader import AppConfig

    ctx = _make_fake_context()
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.overseas_stock_code_repository = MagicMock()
    ctx.full_config = AppConfig(
        web={"host": "localhost", "port": 8080},
        overseas_stock={"intraday_vbo": {"enabled": True}},
    )

    _run_with_overseas(ctx)

    assert ctx.overseas_manual_order_service._ledger is None


def test_premarket_direction_forecast_wired_for_trading_and_service_for_web(patched_service_container_deps):
    """장전 방향 예측: 서비스는 웹 카드용으로 항상, 알림 태스크는 트레이딩 모드에서만 만든다."""
    from view.web.bootstrap.service_container import ServiceContainer

    ctx = _make_fake_context()
    ServiceContainer(ctx).run()
    assert ctx.premarket_direction_service is not None
    assert ctx.premarket_direction_service._market_calendar_service is ctx._mcs
    assert ctx.premarket_direction_forecast_task.task_name == "premarket_direction_forecast"
    # 적중률 추적 기록은 gitignore 대상인 data/ 아래에 남긴다
    assert str(ctx.premarket_direction_service._history_path).replace("\\", "/") == "data/premarket_direction/history.json"

    web_ctx = _make_fake_context()
    web_ctx.runtime_mode = RuntimeMode.WEB
    ServiceContainer(web_ctx).run()
    assert web_ctx.premarket_direction_service is not None
    assert web_ctx.premarket_direction_service._market_calendar_service is web_ctx._mcs
    assert web_ctx.premarket_direction_forecast_task is None
    assert web_ctx.premarket_direction_result_task is None   # 장마감 채점은 배치 모드 전용
    assert ctx.premarket_direction_result_task.task_name == "premarket_direction_result"
