"""StrategyFactory 단위 테스트.

`WebAppContext.initialize_scheduler()` 본문에서 추출된 StrategyFactory가
StrategyScheduler 와 7개 전략을 정상 등록하는지 검증한다.
"""
import contextlib
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from view.web.bootstrap.runtime_mode import RuntimeMode


STRATEGY_CLASS_NAMES = [
    "OneilSqueezeBreakoutStrategy",
    "OneilPocketPivotStrategy",
    "HighTightFlagStrategy",
    "FirstPullbackStrategy",
    "LarryWilliamsVBOStrategy",
    "MinerviniStage2TransitionStrategy",
    "RSI2PullbackStrategy",
    "LarryWilliamsChannelBreakoutStrategy",
    "InverseEtfRegimeStrategy",
]


@pytest.fixture
def patched_factory_deps():
    targets = [
        ("StrategyScheduler",
         patch("view.web.bootstrap.strategy_factory.StrategyScheduler", autospec=True)),
        ("StrategySchedulerTaskAdapter",
         patch("view.web.bootstrap.strategy_factory.StrategySchedulerTaskAdapter", autospec=True)),
    ]
    for cls_name in STRATEGY_CLASS_NAMES:
        targets.append((cls_name,
                        patch(f"view.web.bootstrap.strategy_factory.{cls_name}", autospec=True)))

    with contextlib.ExitStack() as stack:
        mocks = {name: stack.enter_context(p) for name, p in targets}
        yield mocks


def _make_fake_context(runtime_mode: RuntimeMode = RuntimeMode.ALL):
    ctx = SimpleNamespace()
    ctx.runtime_mode = runtime_mode
    ctx.logger = MagicMock()
    ctx.pm = None
    ctx.virtual_trade_service = MagicMock()
    ctx.order_execution_service = MagicMock()
    ctx.stock_query_service = MagicMock()
    ctx.stock_code_repository = MagicMock()
    ctx.market_clock = MagicMock()
    ctx._mcs = MagicMock()
    ctx.notification_service = MagicMock()
    ctx.price_subscription_service = MagicMock()
    ctx.kill_switch_service = MagicMock()
    ctx.account_snapshot_cache = MagicMock()
    ctx.position_sizing_service = MagicMock()
    ctx.indicator_service = MagicMock()
    ctx.premarket_direction_service = MagicMock()
    ctx.oneil_universe_service = MagicMock()
    ctx.minervini_stage_service = MagicMock()
    ctx.background_scheduler = MagicMock()
    return ctx


def test_strategy_factory_creates_scheduler(patched_factory_deps):
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context()
    ctx.strategy_schedulers = {}
    StrategyFactory(ctx).build()

    assert ctx.scheduler is patched_factory_deps["StrategyScheduler"].return_value
    assert ctx.strategy_schedulers["domestic"] is ctx.scheduler


def test_strategy_factory_wires_live_expansion_gate_with_journal_provider(patched_factory_deps):
    """P1 1-6 fail-open 가드: 실전 scheduler에는 실제 expansion gate가 journal provider와
    함께 배선되어야 한다. 이 배선이 빠지면 scheduler._check_live_expansion_gate 가
    not_applicable=allowed 로 fail-OPEN 하므로, 배선 자체를 회귀 테스트로 고정한다."""
    from view.web.bootstrap.strategy_factory import StrategyFactory
    from services.strategy_live_expansion_gate_service import StrategyLiveExpansionGateService

    ctx = _make_fake_context()
    StrategyFactory(ctx).build()

    kwargs = patched_factory_deps["StrategyScheduler"].call_args.kwargs
    assert kwargs["dry_run"] is False  # 실전 모드: gate 누락 시 fail-open 위험
    gate = kwargs["live_expansion_gate_service"]
    assert isinstance(gate, StrategyLiveExpansionGateService)
    assert gate._journal_records_provider is ctx.virtual_trade_service.get_standard_journal_records
    assert gate._enabled is True


def test_strategy_factory_enables_dry_run_from_config(patched_factory_deps):
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context()
    ctx.full_config = SimpleNamespace(strategy_scheduler_dry_run=True)

    StrategyFactory(ctx).build()

    kwargs = patched_factory_deps["StrategyScheduler"].call_args.kwargs
    assert kwargs["dry_run"] is True


def test_strategy_factory_registers_nine_strategies(patched_factory_deps):
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context()
    StrategyFactory(ctx).build()

    assert ctx.scheduler.register.call_count == 9


def test_strategy_factory_registers_minervini_stage2_transition_disabled(patched_factory_deps):
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context()
    StrategyFactory(ctx).build()

    strategy_cls = patched_factory_deps["MinerviniStage2TransitionStrategy"]
    kwargs = strategy_cls.call_args.kwargs
    assert kwargs["stock_query_service"] is ctx.stock_query_service
    assert kwargs["minervini_stage_service"] is ctx.minervini_stage_service
    assert kwargs["market_clock"] is ctx.market_clock
    strategy = strategy_cls.return_value
    configs = [call.args[0] for call in ctx.scheduler.register.call_args_list]
    cfg = next(item for item in configs if item.strategy is strategy)
    assert cfg.enabled is False
    assert cfg.interval_minutes == 10
    assert cfg.max_positions == 5
    assert cfg.force_exit_on_close is False


def test_strategy_factory_registers_inverse_etf_sleeve_disabled(patched_factory_deps):
    """R-2 인버스 ETF 슬리브는 등록되되 수동 활성화 대기(enabled=False)이며
    단일 종목(max_positions=1)·오버나잇 허용(force_exit_on_close=False)으로 배선된다."""
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context()
    StrategyFactory(ctx).build()

    inverse_strategy = patched_factory_deps["InverseEtfRegimeStrategy"].return_value
    registered_configs = [call.args[0] for call in ctx.scheduler.register.call_args_list]
    cfg = next(c for c in registered_configs if c.strategy is inverse_strategy)

    assert cfg.enabled is False
    assert cfg.interval_minutes == 1
    assert cfg.max_positions == 1
    assert cfg.force_exit_on_close is False
    assert cfg.allow_pyramiding is False
    kwargs = patched_factory_deps["InverseEtfRegimeStrategy"].call_args.kwargs
    assert kwargs["premarket_direction_service"] is ctx.premarket_direction_service
    assert kwargs["config"].forecast_filter_enabled is True


def test_strategy_factory_enables_vbo_event_shadow_without_live_trading(patched_factory_deps):
    """VBO는 event-driven shadow 관찰 대상이지만 전략 주문 실행은 여전히 수동 활성화 대기."""
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context()
    StrategyFactory(ctx).build()

    vbo_strategy = patched_factory_deps["LarryWilliamsVBOStrategy"].return_value
    registered_configs = [call.args[0] for call in ctx.scheduler.register.call_args_list]
    vbo_config = next(cfg for cfg in registered_configs if cfg.strategy is vbo_strategy)

    assert vbo_config.event_driven_shadow is True
    assert vbo_config.enabled is False


def test_strategy_factory_sets_legacy_osb_reference(patched_factory_deps):
    """웹 API 하위 호환용 osb_strategy / oneil_universe_service_ref 속성이 주입된다."""
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context()
    StrategyFactory(ctx).build()

    assert ctx.osb_strategy is patched_factory_deps["OneilSqueezeBreakoutStrategy"].return_value
    assert ctx.oneil_universe_service_ref is ctx.oneil_universe_service


def test_strategy_factory_registers_adapter_to_background_scheduler(patched_factory_deps):
    """StrategySchedulerTaskAdapter 가 BackgroundScheduler 에 등록된다."""
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context()
    ctx.strategy_schedulers = {}
    StrategyFactory(ctx).build()

    patched_factory_deps["StrategySchedulerTaskAdapter"].assert_called_once_with(
        ctx.scheduler, market_clock=ctx.market_clock, market="domestic"
    )
    ctx.background_scheduler.register.assert_called_once_with(
        patched_factory_deps["StrategySchedulerTaskAdapter"].return_value
    )


def test_strategy_factory_skips_adapter_when_background_scheduler_missing(patched_factory_deps):
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context()
    ctx.background_scheduler = None
    StrategyFactory(ctx).build()

    patched_factory_deps["StrategySchedulerTaskAdapter"].assert_not_called()


# ---------- runtime_mode TRADING gating ----------

def test_strategy_factory_noop_when_trading_disabled_batch_only(patched_factory_deps):
    """mode=BATCH (TRADING 비포함) 이면 StrategyScheduler / 전략 / adapter 모두 미생성."""
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context(RuntimeMode.BATCH)
    StrategyFactory(ctx).build()

    patched_factory_deps["StrategyScheduler"].assert_not_called()
    patched_factory_deps["StrategySchedulerTaskAdapter"].assert_not_called()
    assert not hasattr(ctx, "scheduler") or ctx.scheduler is None or isinstance(ctx.scheduler, MagicMock) is False
    ctx.background_scheduler.register.assert_not_called()


def test_strategy_factory_noop_when_trading_disabled_web_only(patched_factory_deps):
    """mode=WEB (TRADING 비포함) 이면 StrategyScheduler / 전략 / adapter 모두 미생성."""
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context(RuntimeMode.WEB)
    StrategyFactory(ctx).build()

    patched_factory_deps["StrategyScheduler"].assert_not_called()
    patched_factory_deps["StrategySchedulerTaskAdapter"].assert_not_called()
    for cls_name in STRATEGY_CLASS_NAMES:
        patched_factory_deps[cls_name].assert_not_called()


def test_strategy_factory_builds_when_trading_enabled_via_combination(patched_factory_deps):
    """mode=WEB|TRADING 이면 StrategyScheduler + 전략 + adapter 모두 생성."""
    from view.web.bootstrap.strategy_factory import StrategyFactory

    ctx = _make_fake_context(RuntimeMode.WEB | RuntimeMode.TRADING)
    StrategyFactory(ctx).build()

    assert ctx.scheduler is patched_factory_deps["StrategyScheduler"].return_value
    assert ctx.scheduler.register.call_count == 9
    patched_factory_deps["StrategySchedulerTaskAdapter"].assert_called_once()
