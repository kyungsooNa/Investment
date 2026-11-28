# tests/unit_test/strategies/test_inverse_etf_regime_strategy.py
import pytest
from unittest.mock import MagicMock, AsyncMock, DEFAULT, patch
from datetime import datetime

from common.types import ResCommonResponse, TradeSignal
from strategies.inverse_etf_regime_strategy import InverseEtfRegimeStrategy
from strategies.inverse_etf_regime_types import (
    InverseEtfRegimeConfig,
    InverseEtfPositionState,
)
from services.stock_query_service import StockQueryService
from services.indicator_service import IndicatorService
from services.market_regime_service import MarketRegimeService, RegimeSnapshot
from core.market_clock import MarketClock


# ── 헬퍼 ──────────────────────────────────────────────────────────

def _price_resp(current="10000", *, open_price=None, ask_price=None, change_rate="1.0"):
    open_price = current if open_price is None else open_price
    ask_price = current if ask_price is None else ask_price
    return ResCommonResponse(
        rt_cd="0", msg1="OK",
        data={"output": {
            "stck_prpr": current,
            "stck_oprc": open_price,
            "dmrs_val": ask_price,
            "prdy_ctrt": change_rate,
        }},
    )


def _asking_resp(ask_price="10000"):
    return ResCommonResponse(
        rt_cd="0", msg1="OK",
        data={"output1": {"askp1": ask_price}},
    )


def _ma_resp(value):
    return ResCommonResponse(
        rt_cd="0", msg1="OK",
        data=[{"code": "114800", "date": "20250101", "close": 10000.0, "ma": value}],
    )


def _regime(label):
    return RegimeSnapshot(
        market="KOSPI",
        trend_status="hard_decline" if label == "bear" else "rising",
        regime_label=label,
        snapshot_date="20250102",
        is_rising=(label != "bear"),
        net_change_pct=-0.5 if label == "bear" else 0.5,
        max_daily_drop_pct=-0.3 if label == "bear" else 0.0,
    )


_SEMI_CODES = ("005930", "000660")


# ── 공통 Fixture ──────────────────────────────────────────────────

@pytest.fixture
def mock_deps():
    sqs = MagicMock(spec=StockQueryService)
    regime = MagicMock(spec=MarketRegimeService)
    indicator = MagicMock(spec=IndicatorService)
    tm = MagicMock(spec=MarketClock)
    logger = MagicMock()

    sqs.get_current_price = AsyncMock(spec=StockQueryService.get_current_price)
    sqs.get_asking_price = AsyncMock(spec=StockQueryService.get_asking_price)
    sqs.get_index_investor_netbuy = AsyncMock(spec=StockQueryService.get_index_investor_netbuy)
    regime.classify = AsyncMock(spec=MarketRegimeService.classify)
    indicator.get_moving_average = AsyncMock(spec=IndicatorService.get_moving_average)

    return sqs, regime, indicator, tm, logger


@pytest.fixture
def strategy(mock_deps):
    sqs, regime, indicator, tm, logger = mock_deps
    strat = InverseEtfRegimeStrategy(sqs, regime, indicator, tm, logger=logger)
    strat._position_state = {}
    strat._cooldown = {}
    strat._save_state = MagicMock()
    strat._load_state = MagicMock()
    tm.get_current_kst_time.return_value = datetime(2025, 1, 2, 15, 15, 0)
    return strat


@pytest.fixture
def bear_setup(strategy, mock_deps):
    """모든 진입 조건(베어 레짐 + 추세 확인 + 유효 현재가)이 통과하는 셋업."""
    sqs, regime, indicator, tm, logger = mock_deps
    regime.classify.return_value = _regime("bear")
    indicator.get_moving_average.return_value = _ma_resp(9500.0)  # current(10000) > MA
    sqs.get_current_price.return_value = _price_resp("10000", open_price="9900")
    sqs.get_asking_price.return_value = _asking_resp("10000")
    # 장중 확인 필터 통과: 외국인+기관 순매도 + 삼성전자·SK하이닉스 음봉
    sqs.get_index_investor_netbuy.return_value = {
        "individual": 1500, "foreign": -1000, "institution": -500,
    }
    semis = {code: _price_resp("50000", open_price="51000", change_rate="-1.5")
             for code in _SEMI_CODES}
    sqs.get_current_price.side_effect = (
        lambda code, **kwargs: semis.get(code, DEFAULT)
    )
    sqs._semis = semis
    return strategy, sqs, regime, indicator, tm, logger


# ── scan() 진입 테스트 ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_scan_emits_buy_when_bear_and_trend_confirmed(bear_setup):
    """베어 레짐 + 인버스 ETF 현재가 > MA → BUY 시그널 1건."""
    strat, _, _, _, _, _ = bear_setup
    signals = await strat.scan()
    assert len(signals) == 1
    sig = signals[0]
    assert isinstance(sig, TradeSignal)
    assert sig.action == "BUY"
    assert sig.code == "114800"
    assert sig.strategy_name == strat.name
    assert sig.entry_reason == "inverse_etf_bear_regime"
    assert "장중상승(현재가 10000 > 시가 9900, 등락률 +1.00%)" in sig.reason
    assert "외인·기관 -1,500억" in sig.reason
    assert "반도체 음봉" in sig.reason


@pytest.mark.asyncio
@pytest.mark.parametrize("forecast", [
    None,
    {"ok": True, "date": "2025-01-01", "targets": [{"code": "KOSPI", "probability": 0.2}]},
    {"ok": False, "date": "2025-01-02", "targets": [{"code": "KOSPI", "probability": 0.2}]},
    {"ok": True, "date": "2025-01-02", "targets": [{"code": "KOSPI", "probability": 0.7}]},
    {"ok": True, "date": "2025-01-02", "targets": [{"code": "KOSDAQ", "probability": 0.2}]},
    {"ok": True, "date": "2025-01-02", "targets": [{"code": "KOSPI", "probability": float("nan")}]},
    {"ok": True, "date": "2025-01-02", "targets": [{"code": "KOSPI", "probability": 0.5}]},
])
async def test_forecast_filter_blocks_missing_stale_failed_or_bullish_forecast(bear_setup, forecast):
    strat, sqs, _, _, _, _ = bear_setup
    strat._cfg.forecast_filter_enabled = True
    strat._forecast = MagicMock()
    strat._forecast.get_latest.return_value = forecast

    assert await strat.scan() == []
    sqs.get_asking_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_forecast_filter_allows_same_day_kospi_down_forecast(bear_setup):
    strat, _, _, _, _, _ = bear_setup
    strat._cfg.forecast_filter_enabled = True
    strat._forecast = MagicMock()
    strat._forecast.get_latest.return_value = {
        "ok": True, "date": "2025-01-02",
        "targets": [{"code": "KOSPI", "probability": 0.49, "body_probability": 0.7}],
    }

    assert len(await strat.scan()) == 1


@pytest.mark.asyncio
async def test_forecast_filter_fails_closed_when_snapshot_read_raises(bear_setup):
    strat, sqs, _, _, _, _ = bear_setup
    strat._cfg.forecast_filter_enabled = True
    strat._forecast = MagicMock()
    strat._forecast.get_latest.side_effect = OSError("snapshot unavailable")

    assert await strat.scan() == []
    sqs.get_asking_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_scan_sizes_entry_by_configured_portfolio_fraction(bear_setup):
    """인버스 슬리브는 고정 1주가 아니라 기본 3% 예산으로 진입한다."""
    strat, _, _, _, _, _ = bear_setup

    sig = (await strat.scan())[0]

    # 기본값: 1,000만원 × 3% ÷ 10,000원 = 30주
    assert sig.qty == 30


@pytest.mark.asyncio
async def test_scan_rejects_pre_open_snapshot_without_open_price(bear_setup):
    """시가가 아직 0이면 전일 현재가 스냅샷으로 주문하지 않는다."""
    strat, sqs, _, indicator, _, _ = bear_setup
    indicator.get_moving_average.return_value = _ma_resp(1004.0)
    sqs.get_current_price.return_value = _price_resp(
        "1075", open_price="0", ask_price="1112"
    )

    assert await strat.scan() == []
    assert strat._position_state == {}


@pytest.mark.asyncio
async def test_scan_uses_best_ask_and_waits_for_fill_before_registering_position(bear_setup):
    """매수 지정가는 매도1호가를 쓰고, 신호 생성만으로 보유 상태를 만들지 않는다."""
    strat, sqs, _, indicator, _, _ = bear_setup
    indicator.get_moving_average.return_value = _ma_resp(1004.0)
    sqs.get_current_price.return_value = _price_resp(
        "1075", open_price="1050", ask_price="9999"
    )
    sqs.get_asking_price.return_value = _asking_resp("1076")
    strat._cfg = InverseEtfRegimeConfig(
        total_portfolio_krw=300_000,
        position_size_pct=100,
        min_qty=1,
        use_fixed_qty=False,
    )

    sig = (await strat.scan())[0]

    assert sig.price == 1076
    assert sig.qty == 278
    assert strat._position_state == {}
    strat._save_state.assert_not_called()


@pytest.mark.asyncio
async def test_scan_rejects_when_best_ask_is_unavailable(bear_setup):
    """현재가 응답의 dmrs_val을 호가로 대체하지 않고 진입을 거부한다."""
    strat, sqs, _, indicator, _, logger = bear_setup
    indicator.get_moving_average.return_value = _ma_resp(1004.0)
    sqs.get_current_price.return_value = _price_resp(
        "1075", open_price="1050", ask_price="1112"
    )
    sqs.get_asking_price.return_value = ResCommonResponse(
        rt_cd="0", msg1="OK", data={"output1": {"askp1": ""}}
    )

    assert await strat.scan() == []
    assert any(
        call.args and call.args[0].get("reason") == "ask_price_unavailable"
        for call in logger.info.call_args_list
    )


@pytest.mark.asyncio
async def test_scan_rejects_inverse_falling_below_open(bear_setup):
    """일봉 약세 레짐이어도 인버스가 장중 시가 아래면 반등장 역행 매수를 막는다."""
    strat, sqs, _, indicator, _, logger = bear_setup
    indicator.get_moving_average.return_value = _ma_resp(1107.0)
    sqs.get_current_price.return_value = _price_resp(
        "1193", open_price="1250", ask_price="1194", change_rate="-4.86"
    )

    assert await strat.scan() == []
    assert any(
        call.args and call.args[0].get("reason") == "intraday_trend_not_confirmed"
        for call in logger.info.call_args_list
    )


@pytest.mark.asyncio
async def test_scan_rejects_inverse_with_negative_daily_return(bear_setup):
    """현재가가 시가 위라도 전일 대비 하락 중이면 인버스 진입을 막는다."""
    strat, sqs, _, _, _, _ = bear_setup
    sqs.get_current_price.return_value = _price_resp(
        "10000", open_price="9900", ask_price="10010", change_rate="-0.50"
    )

    assert await strat.scan() == []


def _rejected_with(logger, reason):
    return any(
        call.args and isinstance(call.args[0], dict) and call.args[0].get("reason") == reason
        for call in logger.info.call_args_list
    )


@pytest.mark.asyncio
async def test_scan_rejects_when_foreign_and_institution_are_net_buying(bear_setup):
    """지수가 빠져도 외국인+기관 합산이 순매수면 하락 주체가 없으므로 진입하지 않는다."""
    strat, sqs, _, _, _, logger = bear_setup
    sqs.get_index_investor_netbuy.return_value = {
        "individual": -300, "foreign": -200, "institution": 500,
    }

    assert await strat.scan() == []
    assert _rejected_with(logger, "smart_money_not_selling")


@pytest.mark.asyncio
async def test_scan_rejects_when_investor_flow_is_unavailable(bear_setup):
    """수급 조회 실패 시 확인 불가 → 보수적으로 진입하지 않는다."""
    strat, sqs, _, _, _, logger = bear_setup
    sqs.get_index_investor_netbuy.return_value = None

    assert await strat.scan() == []
    assert _rejected_with(logger, "investor_flow_unavailable")


@pytest.mark.asyncio
async def test_scan_checks_kospi_investor_flow(bear_setup):
    strat, sqs, _, _, _, _ = bear_setup

    await strat.scan()

    assert sqs.get_index_investor_netbuy.await_args.args == ("0001",)


@pytest.mark.asyncio
@pytest.mark.parametrize("code", _SEMI_CODES)
async def test_scan_rejects_when_a_semiconductor_leader_is_not_bearish(bear_setup, code):
    """삼성전자·SK하이닉스 중 하나라도 양봉(현재가 ≥ 시가)이면 진입하지 않는다."""
    strat, sqs, _, _, _, logger = bear_setup
    sqs._semis[code] = _price_resp("52000", open_price="51000", change_rate="-0.5")

    assert await strat.scan() == []
    assert _rejected_with(logger, "semiconductor_not_bearish")


@pytest.mark.asyncio
async def test_scan_rejects_when_semiconductor_leader_is_up_on_the_day(bear_setup):
    """시가 아래 음봉이어도 전일 대비 플러스면 약세로 보지 않는다."""
    strat, sqs, _, _, _, logger = bear_setup
    sqs._semis["000660"] = _price_resp("50000", open_price="51000", change_rate="0.8")

    assert await strat.scan() == []
    assert _rejected_with(logger, "semiconductor_not_bearish")


@pytest.mark.asyncio
async def test_scan_rejects_when_semiconductor_quote_is_unavailable(bear_setup):
    strat, sqs, _, _, _, logger = bear_setup
    sqs._semis["005930"] = ResCommonResponse(rt_cd="1", msg1="ERR", data=None)

    assert await strat.scan() == []
    assert _rejected_with(logger, "semiconductor_not_bearish")


@pytest.mark.asyncio
async def test_scan_buy_reason_includes_flow_and_semiconductor_confirmation(bear_setup):
    strat, _, _, _, _, _ = bear_setup

    sig = (await strat.scan())[0]

    assert "외인·기관 -1,500억" in sig.reason
    assert "반도체 음봉" in sig.reason


@pytest.mark.asyncio
async def test_scan_skips_confirmation_filters_when_disabled(bear_setup):
    strat, sqs, _, _, _, _ = bear_setup
    strat._cfg.smart_money_filter_enabled = False
    strat._cfg.semiconductor_filter_enabled = False
    sqs.get_index_investor_netbuy.return_value = None
    sqs._semis["005930"] = _price_resp("52000", open_price="51000", change_rate="1.0")

    assert len(await strat.scan()) == 1
    sqs.get_index_investor_netbuy.assert_not_awaited()


@pytest.mark.asyncio
async def test_scan_no_signal_when_not_bear(bear_setup):
    """레짐이 베어가 아니면(상승/횡보) 진입하지 않는다 — R-2 디코릴레이션 핵심."""
    strat, _, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bull")
    signals = await strat.scan()
    assert signals == []


@pytest.mark.asyncio
async def test_scan_no_signal_when_sideways(bear_setup):
    """횡보장에서도 진입하지 않는다(휩쏘 방지)."""
    strat, _, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("sideways")
    signals = await strat.scan()
    assert signals == []


@pytest.mark.asyncio
async def test_scan_no_signal_when_below_ma(bear_setup):
    """베어라도 인버스 ETF가 추세 미확인(현재가 <= MA)이면 진입하지 않는다."""
    strat, sqs, _, indicator, _, _ = bear_setup
    indicator.get_moving_average.return_value = _ma_resp(10500.0)  # current(10000) < MA
    signals = await strat.scan()
    assert signals == []


@pytest.mark.asyncio
async def test_scan_no_signal_when_ma_unavailable(bear_setup):
    """MA 조회 실패 시 진입하지 않는다(보수)."""
    strat, _, _, indicator, _, _ = bear_setup
    indicator.get_moving_average.return_value = ResCommonResponse(rt_cd="1", msg1="err", data=None)
    signals = await strat.scan()
    assert signals == []


@pytest.mark.asyncio
async def test_scan_skips_when_already_holding(bear_setup):
    """이미 포지션 보유 중이면 중복 진입하지 않는다."""
    strat, _, _, _, _, _ = bear_setup
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=9000, entry_date="20250101", peak_price=9000)
    }
    signals = await strat.scan()
    assert signals == []


@pytest.mark.asyncio
async def test_scan_buy_signal_has_stop_and_trailing_fields(bear_setup):
    """BUY 시그널은 손절선·트레일링 규칙 등 P3-4 9필드를 채운다."""
    strat, _, _, _, _, _ = bear_setup
    sig = (await strat.scan())[0]
    assert sig.stop_loss_price is not None
    assert sig.stop_loss_price < sig.price
    assert sig.trailing_rule is not None
    assert sig.required_data


# ── check_exits() 청산 테스트 ──────────────────────────────────────

def _hold(code="114800", buy_price=10000, qty=3):
    return {"code": code, "name": "KODEX 인버스", "buy_price": buy_price, "qty": qty}


@pytest.mark.asyncio
async def test_exit_when_regime_flips_to_bull(bear_setup):
    """레짐이 베어에서 이탈하면 즉시 청산(헤지 목적 종료)."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bull")
    sqs.get_current_price.return_value = _price_resp("10000")
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250101", peak_price=10000)
    }
    signals = await strat.check_exits([_hold()])
    assert len(signals) == 1
    assert signals[0].action == "SELL"
    assert "레짐" in signals[0].reason


@pytest.mark.asyncio
async def test_exit_on_hard_stop(bear_setup):
    """베어 유지 중이라도 진입가 대비 하드 스탑 도달 시 손절."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bear")
    sqs.get_current_price.return_value = _price_resp("9000")  # -10% < -5%
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250101", peak_price=10000)
    }
    signals = await strat.check_exits([_hold(buy_price=10000)])
    assert len(signals) == 1
    assert signals[0].action == "SELL"
    assert "스탑" in signals[0].reason or "손절" in signals[0].reason


@pytest.mark.asyncio
async def test_exit_when_intraday_inverse_trend_is_invalidated(bear_setup):
    """베어 일봉 캐시가 남아도 시가 아래·당일 -2% 이하면 하드 스탑 전에 청산한다."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bear")
    sqs.get_current_price.return_value = _price_resp(
        "9700", open_price="9800", change_rate="-3.0"
    )
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250101", peak_price=10000)
    }

    signals = await strat.check_exits([_hold(buy_price=10000)])

    assert len(signals) == 1
    assert signals[0].action == "SELL"
    assert "장중 추세 무효화" in signals[0].reason


@pytest.mark.asyncio
async def test_no_intraday_exit_for_minor_pullback(bear_setup):
    """시가 아래라도 당일 하락이 -2% 미만이면 작은 흔들림으로 청산하지 않는다."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bear")
    sqs.get_current_price.return_value = _price_resp(
        "9900", open_price="9950", change_rate="-1.5"
    )
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250101", peak_price=10000)
    }

    assert await strat.check_exits([_hold(buy_price=10000)]) == []


@pytest.mark.asyncio
async def test_no_intraday_exit_for_one_tick_open_breach(bear_setup):
    """당일 급락이어도 시가를 1틱만 밑돈 경우에는 장중 잡음으로 보고 보유한다."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bear")
    sqs.get_current_price.return_value = _price_resp(
        "1321", open_price="1322", change_rate="-2.8"
    )
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=1258, entry_date="20261113", peak_price=1359)
    }

    assert await strat.check_exits([_hold(buy_price=1258)]) == []


@pytest.mark.asyncio
async def test_exit_on_trailing_stop_from_peak(bear_setup):
    """고점 대비 트레일링 스톱(-8%) 도달 시 청산."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bear")
    # 고점 12000 기록 후 현재 11000 (고점 대비 -8.3% < -8%)
    sqs.get_current_price.return_value = _price_resp("11000")
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250101", peak_price=12000)
    }
    signals = await strat.check_exits([_hold(buy_price=10000)])
    assert len(signals) == 1
    assert signals[0].action == "SELL"
    assert "트레일" in signals[0].reason


@pytest.mark.asyncio
async def test_partial_profit_sells_half_once_and_keeps_runner(bear_setup):
    """순수익률 +12% 도달 시 절반만 익절하고 잔량 추적 상태를 유지한다."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bear")
    sqs.get_current_price.return_value = _price_resp("11400")
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250101", peak_price=11000)
    }

    signals = await strat.check_exits([_hold(buy_price=10000, qty=10)])

    assert len(signals) == 1
    assert signals[0].action == "SELL"
    assert signals[0].qty == 5
    assert "부분익절" in signals[0].reason
    assert strat._position_state["114800"].partial_exit_done is True
    assert "114800" not in strat._cooldown

    signals = await strat.check_exits([_hold(buy_price=10000, qty=5)])
    assert signals == []


@pytest.mark.asyncio
async def test_full_exit_sets_cooldown_and_blocks_same_cycle_reentry(bear_setup):
    """트레일링 전량청산도 쿨다운을 기록해 같은 실행 주기의 재매수를 막는다."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bear")
    sqs.get_current_price.return_value = _price_resp("11000")
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250101", peak_price=12000)
    }

    signals = await strat.check_exits([_hold(buy_price=10000)])

    assert len(signals) == 1
    assert strat._cooldown["114800"] == "20250104"
    regime.classify.reset_mock()
    assert await strat.scan() == []
    regime.classify.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_exit_when_bear_and_above_stops(bear_setup):
    """베어 유지 + 스탑/트레일링 미도달이면 보유 지속."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bear")
    sqs.get_current_price.return_value = _price_resp("10500")  # +5%, 고점 갱신
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250101", peak_price=10500)
    }
    signals = await strat.check_exits([_hold(buy_price=10000)])
    assert signals == []


@pytest.mark.asyncio
async def test_check_exits_updates_peak(bear_setup):
    """현재가가 기존 고점을 갱신하면 position_state.peak_price 가 올라간다."""
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bear")
    sqs.get_current_price.return_value = _price_resp("13000")
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250101", peak_price=11000)
    }
    await strat.check_exits([_hold(buy_price=10000)])
    assert strat._position_state["114800"].peak_price == 13000


@pytest.mark.asyncio
async def test_check_exits_empty_holdings(strategy):
    """보유가 없으면 빈 리스트."""
    signals = await strategy.check_exits([])
    assert signals == []


# ── 식별자 ────────────────────────────────────────────────────────

def test_strategy_identifiers(strategy):
    assert strategy.strategy_id == "inverse_etf_regime"
    assert isinstance(strategy.name, str) and strategy.name


# ── scan() 추가 거절 경로 ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_scan_skips_while_cooldown_is_active(bear_setup):
    strat, _, regime, _, _, _ = bear_setup
    strat._cooldown = {strat._cfg.inverse_etf_code: "20250110"}

    assert await strat.scan() == []
    regime.classify.assert_not_awaited()


@pytest.mark.asyncio
async def test_scan_resumes_after_cooldown_expires(bear_setup):
    strat, _, _, _, _, _ = bear_setup
    strat._cooldown = {strat._cfg.inverse_etf_code: "20250101"}

    assert len(await strat.scan()) == 1


@pytest.mark.asyncio
async def test_scan_rejects_invalid_current_price(bear_setup):
    strat, sqs, _, _, _, _ = bear_setup
    sqs.get_current_price.return_value = ResCommonResponse(rt_cd="1", msg1="fail", data=None)

    assert await strat.scan() == []
    assert strat._position_state == {}


@pytest.mark.asyncio
async def test_scan_rejects_when_calculated_qty_is_zero(bear_setup):
    strat, _, _, _, _, _ = bear_setup
    strat._cfg = InverseEtfRegimeConfig(
        total_portfolio_krw=0, position_size_pct=0, min_qty=0, use_fixed_qty=False
    )

    assert await strat.scan() == []


# ── _calculate_qty ────────────────────────────────────────────────

def test_calculate_qty_uses_min_qty_for_invalid_price_or_fixed_mode(strategy):
    strategy._cfg = InverseEtfRegimeConfig(min_qty=2, use_fixed_qty=False)
    assert strategy._calculate_qty(0) == 2
    assert strategy._calculate_qty(-100) == 2

    strategy._cfg = InverseEtfRegimeConfig(min_qty=3, use_fixed_qty=True)
    assert strategy._calculate_qty(10000) == 3


def test_calculate_qty_never_falls_below_min_qty(strategy):
    strategy._cfg = InverseEtfRegimeConfig(
        total_portfolio_krw=10_000, position_size_pct=1, min_qty=1, use_fixed_qty=False
    )

    assert strategy._calculate_qty(1_000_000) == 1


# ── 응답 파싱 헬퍼 ────────────────────────────────────────────────

@pytest.mark.parametrize(
    "resp, expected",
    [
        (None, 0),
        (ResCommonResponse(rt_cd="1", msg1="fail", data={"output": {"stck_prpr": "1"}}), 0),
        (ResCommonResponse(rt_cd="0", msg1="OK", data=None), 0),
        (ResCommonResponse(rt_cd="0", msg1="OK", data={"output": {}}), 0),
        (ResCommonResponse(rt_cd="0", msg1="OK", data={"output": {"stck_prpr": "가격"}}), 0),
        (ResCommonResponse(rt_cd="0", msg1="OK", data={"output": {"stck_prpr": "12000"}}), 12000),
    ],
)
def test_extract_current_price_handles_unusable_responses(resp, expected):
    assert InverseEtfRegimeStrategy._extract_current_price(resp) == expected


def test_extract_current_price_supports_object_payload():
    resp = ResCommonResponse(rt_cd="0", msg1="OK", data=MagicMock(stck_prpr="9500"))

    assert InverseEtfRegimeStrategy._extract_current_price(resp) == 9500


@pytest.mark.parametrize(
    "resp, expected",
    [
        (RuntimeError("조회 실패"), None),
        (None, None),
        (ResCommonResponse(rt_cd="1", msg1="fail", data=[{"ma": 1.0}]), None),
        (ResCommonResponse(rt_cd="0", msg1="OK", data=[]), None),
        (ResCommonResponse(rt_cd="0", msg1="OK", data=[{"ma": None}]), None),
        (ResCommonResponse(rt_cd="0", msg1="OK", data=[{"ma": "숫자아님"}]), None),
        (ResCommonResponse(rt_cd="0", msg1="OK", data=[{"ma": "9500"}]), 9500.0),
    ],
)
def test_latest_ma_handles_unusable_responses(resp, expected):
    assert InverseEtfRegimeStrategy._latest_ma(resp) == expected


# ── check_exits 추가 경로 ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_check_exits_skips_holdings_without_code(bear_setup):
    strat, sqs, _, _, _, _ = bear_setup

    assert await strat.check_exits([{"name": "코드없음"}]) == []
    sqs.get_current_price.assert_not_awaited()


@pytest.mark.asyncio
async def test_check_exits_skips_when_current_price_lookup_fails(bear_setup):
    strat, sqs, _, _, _, _ = bear_setup
    sqs.get_current_price.return_value = ResCommonResponse(rt_cd="1", msg1="fail", data=None)

    assert await strat.check_exits([_hold()]) == []


@pytest.mark.asyncio
async def test_check_exits_continues_after_single_symbol_error(bear_setup):
    strat, _, _, _, _, logger = bear_setup
    strat._check_single_exit = AsyncMock(side_effect=RuntimeError("평가 실패"))

    assert await strat.check_exits([_hold()]) == []
    logger.error.assert_called_once()


@pytest.mark.asyncio
async def test_check_exits_seeds_state_from_holding_when_missing(bear_setup):
    strat, sqs, _, _, _, _ = bear_setup
    sqs.get_current_price.return_value = _price_resp("10000")
    strat._position_state = {}

    await strat.check_exits([_hold(buy_price=9000)])

    state = strat._position_state["114800"]
    assert state.entry_price == 9000
    assert state.peak_price == 10000
    strat._save_state.assert_called_once()


@pytest.mark.asyncio
async def test_check_exits_uses_current_price_when_buy_price_missing(bear_setup):
    strat, sqs, _, _, _, _ = bear_setup
    sqs.get_current_price.return_value = _price_resp("10000")
    strat._position_state = {}

    assert await strat.check_exits([{"code": "114800", "buy_price": 0, "qty": 1}]) == []
    assert strat._position_state["114800"].entry_price == 10000


@pytest.mark.asyncio
async def test_hard_stop_exit_starts_a_cooldown(bear_setup):
    strat, sqs, _, _, _, _ = bear_setup
    sqs.get_current_price.return_value = _price_resp("9000")
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250102", peak_price=10000)
    }

    signals = await strat.check_exits([_hold(buy_price=10000)])

    assert signals[0].action == "SELL"
    assert "114800" in strat._cooldown
    assert "114800" not in strat._position_state


@pytest.mark.asyncio
async def test_regime_release_exit_starts_a_cooldown(bear_setup):
    strat, sqs, regime, _, _, _ = bear_setup
    regime.classify.return_value = _regime("bull")
    sqs.get_current_price.return_value = _price_resp("10000")
    strat._position_state = {
        "114800": InverseEtfPositionState(entry_price=10000, entry_date="20250102", peak_price=10000)
    }

    signals = await strat.check_exits([_hold()])

    assert "레짐 해제" in signals[0].reason
    assert strat._cooldown["114800"] == "20250104"


# ── 상태 저장/복원 ────────────────────────────────────────────────

def test_apply_loaded_state_ignores_non_dict_payload(strategy):
    strategy._apply_loaded_state(["리스트"])

    assert strategy._position_state == {}
    assert strategy._cooldown == {}


def test_apply_loaded_state_restores_positions_and_cooldown(strategy):
    strategy._apply_loaded_state({
        "positions": {
            "114800": {"entry_price": 10000, "entry_date": "20250102", "peak_price": 10500}
        },
        "cooldown": {"114800": "20250110"},
    })

    assert strategy._position_state["114800"].peak_price == 10500
    assert strategy._cooldown == {"114800": "20250110"}


def test_apply_loaded_state_tolerates_missing_sections(strategy):
    strategy._apply_loaded_state({})

    assert strategy._position_state == {}
    assert strategy._cooldown == {}


def test_payload_round_trips_positions_and_cooldown(strategy):
    strategy._position_state = {
        "114800": InverseEtfPositionState(
            entry_price=10000, entry_date="20250102", peak_price=10500, partial_exit_done=True
        )
    }
    strategy._cooldown = {"114800": "20250110"}

    payload = strategy._payload()

    assert payload["positions"]["114800"]["peak_price"] == 10500
    assert payload["positions"]["114800"]["partial_exit_done"] is True
    assert payload["cooldown"] == {"114800": "20250110"}


@pytest.mark.asyncio
async def test_load_state_async_absorbs_io_errors(mock_deps, tmp_path):
    sqs, regime, indicator, tm, logger = mock_deps
    strat = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(tmp_path / "state.json")
    )

    with patch(
        "strategies.inverse_etf_regime_strategy.StrategyStateIO.load",
        AsyncMock(side_effect=RuntimeError("로드 실패")),
    ):
        await strat.load_state()

    logger.error.assert_called()


@pytest.mark.asyncio
async def test_load_state_async_is_a_noop_for_missing_file(mock_deps, tmp_path):
    sqs, regime, indicator, tm, logger = mock_deps
    strat = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(tmp_path / "state.json")
    )

    with patch(
        "strategies.inverse_etf_regime_strategy.StrategyStateIO.load",
        AsyncMock(return_value=None),
    ):
        await strat.load_state()

    assert strat._position_state == {}


@pytest.mark.asyncio
async def test_load_state_async_applies_saved_payload(mock_deps, tmp_path):
    sqs, regime, indicator, tm, logger = mock_deps
    strat = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(tmp_path / "state.json")
    )

    with patch(
        "strategies.inverse_etf_regime_strategy.StrategyStateIO.load",
        AsyncMock(return_value={
            "positions": {
                "114800": {"entry_price": 1, "entry_date": "20250102", "peak_price": 2}
            },
            "cooldown": {},
        }),
    ):
        await strat.load_state()

    assert strat._position_state["114800"].peak_price == 2


@pytest.mark.asyncio
async def test_save_state_schedules_async_write_inside_event_loop(mock_deps, tmp_path):
    sqs, regime, indicator, tm, logger = mock_deps
    strat = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(tmp_path / "state.json")
    )

    with patch(
        "strategies.inverse_etf_regime_strategy.StrategyStateIO.schedule_save"
    ) as schedule_save:
        strat._save_state()

    schedule_save.assert_called_once()


@pytest.mark.asyncio
async def test_save_state_async_absorbs_io_errors(mock_deps, tmp_path):
    sqs, regime, indicator, tm, logger = mock_deps
    strat = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(tmp_path / "state.json")
    )

    with patch(
        "strategies.inverse_etf_regime_strategy.StrategyStateIO.save_atomic",
        AsyncMock(side_effect=RuntimeError("저장 실패")),
    ):
        await strat._save_state_async()

    logger.error.assert_called()


@pytest.mark.asyncio
async def test_save_state_async_writes_current_payload(mock_deps, tmp_path):
    sqs, regime, indicator, tm, logger = mock_deps
    strat = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(tmp_path / "state.json")
    )
    strat._cooldown = {"114800": "20250110"}

    save_atomic = AsyncMock()
    with patch("strategies.inverse_etf_regime_strategy.StrategyStateIO.save_atomic", save_atomic):
        await strat._save_state_async()

    assert save_atomic.await_args.args[1]["cooldown"] == {"114800": "20250110"}


def test_sync_state_io_reads_and_writes_outside_event_loop(mock_deps, tmp_path):
    """이벤트 루프 밖(부트스트랩 시점)에서는 동기 파일 경로를 쓴다."""
    sqs, regime, indicator, tm, logger = mock_deps
    state_file = tmp_path / "state.json"

    writer = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(state_file)
    )
    writer._cooldown = {"114800": "20250110"}
    writer._save_state()

    reader = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(state_file)
    )

    assert reader._cooldown == {"114800": "20250110"}


def test_sync_load_absorbs_broken_state_file(mock_deps, tmp_path):
    sqs, regime, indicator, tm, logger = mock_deps
    state_file = tmp_path / "state.json"
    state_file.write_text("{not json", encoding="utf-8")

    strat = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(state_file)
    )

    assert strat._position_state == {}
    logger.error.assert_called_once()


def test_sync_save_absorbs_write_failure(mock_deps, tmp_path):
    sqs, regime, indicator, tm, logger = mock_deps
    strat = InverseEtfRegimeStrategy(
        sqs, regime, indicator, tm, logger=logger, state_file=str(tmp_path / "state.json")
    )

    with patch(
        "strategies.inverse_etf_regime_strategy.write_json_atomic",
        side_effect=OSError("디스크 오류"),
    ):
        strat._save_state()

    logger.error.assert_called_once()
