"""장전 양·음봉과 전일 대비 종가 방향 확률 예측 서비스 단위 테스트."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import json

import httpx
import pytest

from services.notification_service import NotificationCategory
from services.premarket_direction_service import (
    FORECAST_FEATURES,
    TARGETS,
    DailyHistoryFetcher,
    PremarketDirectionService,
    SIGNAL_POLICY_VERSION,
    _body_signal,
    body_calibration,
    build_dataset,
    summarize_reference_body_track,
    build_forecast_features,
    summarize_body_track,
    summarize_policy_track,
    summarize_track,
)


def _days(n, end=date(2026, 11, 18)):
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return list(reversed(out))


class FakeFetcher:
    """미국 지표가 오르면 다음 한국 거래일이 상승 마감하도록 만든 합성 데이터."""

    def __init__(self, n=400, today="2026-11-19", today_us_move=0.02, missing=None,
                 today_open=1.0, end=date(2026, 11, 18)):
        days = _days(n, end=end)
        self.kr, self.us = [], {}
        moves = [((i * 37) % 21 - 10) / 500.0 for i in range(n)]  # -2% ~ +2%
        moves[-1] = today_us_move  # 11-18 미국 세션 → 11-19 한국장 예측 입력
        price = 100.0
        us_rows = []
        for d, m in zip(days, moves):
            price *= 1 + m
            us_rows.append({"date": d, "close": price})
        k = 1000.0
        for i, d in enumerate(days):
            open_price = k
            if i > 0:
                k *= 1 + (0.01 if moves[i - 1] > 0 else -0.01)
            self.kr.append({"date": d, "open": open_price, "high": max(open_price, k),
                            "low": min(open_price, k), "close": k})
        # 오늘(장 시작 전) 행이 섞여 들어와도 학습/기준일에서 제외돼야 한다
        if today_open is not None:
            self.kr.append({"date": today, "open": today_open, "high": today_open,
                            "low": today_open, "close": today_open})
        for spec in {f for t in TARGETS for f in t.features}:
            sign = spec.sign
            self.us[spec.symbol] = [
                {"date": r["date"], "close": r["close"] if sign > 0 else 10000.0 / r["close"]}
                for r in us_rows
            ]
        if missing:
            self.us[missing] = []
        self.fetch_kr_index = AsyncMock(side_effect=lambda symbol, count: list(self.kr))
        self.fetch_us = AsyncMock(side_effect=lambda symbol: list(self.us[symbol]))


def _clock(ts=datetime(2026, 11, 19, 8, 35)):
    clock = MagicMock()
    clock.get_current_kst_time.return_value = ts
    return clock


def _service(fetcher, clock=None, notifier=None, history_path=None, market_calendar_service=None):
    kwargs = dict(
        fetcher=fetcher,
        market_clock=clock or _clock(),
        notification_service=notifier,
        logger=MagicMock(),
        min_train_days=250,
        history_path=history_path,
    )
    if market_calendar_service is not None:
        kwargs["market_calendar_service"] = market_calendar_service
    return PremarketDirectionService(**kwargs)


@pytest.mark.asyncio
async def test_hynix_daily_prices_use_yahoo_regular_session_ohlc(monkeypatch):
    payload = {"chart": {"result": [{
        "meta": {"gmtoffset": 32400},
        "timestamp": [1795392000, 1795478400],
        "indicators": {"quote": [{
            "open": [1079000, 1212000], "close": [1085000, 1158000],
        }]},
    }]}}
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=payload)

    original_client = httpx.AsyncClient
    with monkeypatch.context() as patch:
        patch.setattr(
            "services.premarket_direction_service.httpx.AsyncClient",
            lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs),
        )
        rows = await DailyHistoryFetcher().fetch_kr_index("000660", 2)

    assert len(requests) == 1
    assert requests[0].url.path == "/v8/finance/chart/000660.KS"
    assert requests[0].url.params["interval"] == "1d"
    assert rows == [
        {"date": "2026-11-23", "open": 1079000, "close": 1085000},
        {"date": "2026-11-24", "open": 1212000, "close": 1158000},
    ]


def test_build_forecast_features_uses_sessions_after_previous_korean_close():
    us = {"spx": [{"date": "2026-11-17", "close": 100.0}, {"date": "2026-11-18", "close": 103.0},
                  {"date": "2026-11-19", "close": 999.0}]}
    feats = build_forecast_features(us, prev_date="2026-11-18", date="2026-11-19")
    assert feats == {"spx": pytest.approx(0.03)}


def test_body_signal_requires_historical_skill_and_clear_probability():
    assert _body_signal("KOSPI", 0.99) is False
    assert _body_signal("KOSDAQ", 0.01) is False
    assert _body_signal("000660", 0.59) is False
    assert _body_signal("000660", 0.60) is True
    # 음봉 우세는 표본외 검증에서 '항상 음봉' 기준선과 적중률이 같았다(59.5% vs 59.5%) — 신호 아님.
    assert _body_signal("000660", 0.40) is False
    assert _body_signal("000660", 0.10) is False


@pytest.mark.asyncio
async def test_refresh_predicts_up_after_strong_us_session_and_notifies():
    notifier = MagicMock()
    notifier.emit = AsyncMock()
    svc = _service(FakeFetcher(today_us_move=0.02), notifier=notifier)

    result = await svc.refresh(notify=True)

    assert result["ok"] is True
    assert result["date"] == "2026-11-19"
    assert result["base_date"] == "2026-11-18"          # 오늘 행은 기준일이 아니다
    assert [t["code"] for t in result["targets"]] == ["KOSPI", "KOSDAQ", "000660"]
    for target in result["targets"]:
        assert target["probability"] > 0.6
        assert target["outlook"] == "상승 우세"
        assert 0.0 <= target["body_probability"] <= 1.0
        assert target["body_outlook"] in {"양봉 우세", "판단 보류"}
        assert target["body_signal"] is (target["code"] == "000660"
                                         and target["body_probability"] >= 0.6)
        assert target["train_days"] >= 250
    assert {f["name"] for f in result["features"]} == {"sox", "ndx", "spx", "ewy", "vix", "usdkrw", "mu"}
    spx = next(f for f in result["features"] if f["name"] == "spx")
    assert spx["value"] == pytest.approx(0.02)
    assert svc.get_latest() is result

    notifier.emit.assert_awaited_once()
    kwargs = notifier.emit.await_args.kwargs
    assert kwargs["category"] == NotificationCategory.STRATEGY
    assert "종가" in kwargs["title"]
    assert "• 코스피 ▲ 상승" in kwargs["message"]
    assert "판단 보류" not in kwargs["message"]           # 신호 없는 양음봉 추정치는 생략
    assert "코스닥" in kwargs["message"] and "SK하이닉스" in kwargs["message"]
    assert kwargs["metadata"]["event"] == "premarket_direction_forecast"


@pytest.mark.asyncio
async def test_refresh_predicts_down_after_weak_us_session():
    svc = _service(FakeFetcher(today_us_move=-0.02))
    result = await svc.refresh(notify=False)
    assert all(t["probability"] < 0.4 for t in result["targets"])
    assert all(t["outlook"] == "하락 우세" for t in result["targets"])


@pytest.mark.asyncio
async def test_refresh_skips_when_no_new_us_stock_session(tmp_path):
    fetcher = FakeFetcher(today="2026-11-27", end=date(2026, 11, 26))
    fetcher.us["^GSPC"].pop()  # 다른 지표가 갱신되어도 미국 주식 세션은 없음
    notifier = MagicMock()
    notifier.emit = AsyncMock()
    history_path = tmp_path / "history.json"

    result = await _service(
        fetcher, clock=_clock(datetime(2026, 11, 27, 8, 35)),
        notifier=notifier, history_path=history_path,
    ).refresh()

    assert result["ok"] is True
    assert result["skipped"] == "no_new_us_session"
    assert "미국장" in result["message"]
    assert result["targets"] == []
    assert not history_path.exists()
    notifier.emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_us_close_on_trading_day_is_retryable():
    fetcher = FakeFetcher()
    last_spx = fetcher.us["^GSPC"].pop()
    svc = _service(fetcher)

    first = await svc.get_or_compute()
    assert first["ok"] is False
    assert "미국장 종가 미갱신" in first["error"]

    fetcher.us["^GSPC"].append(last_spx)
    second = await svc.get_or_compute()
    assert second["ok"] is True
    assert "skipped" not in second
    assert [t["code"] for t in second["targets"]] == ["KOSPI", "KOSDAQ", "000660"]


@pytest.mark.asyncio
async def test_weekend_web_lookup_skips_without_fetch_or_history(tmp_path):
    fetcher = FakeFetcher(today="2026-11-28", end=date(2026, 11, 27))
    calendar = MagicMock()
    calendar.is_business_day = AsyncMock(return_value=False)
    history_path = tmp_path / "history.json"
    svc = _service(
        fetcher, clock=_clock(datetime(2026, 11, 28, 9, 0)),
        history_path=history_path, market_calendar_service=calendar,
    )

    result = await svc.get_or_compute()

    assert result == {"ok": True, "date": "2026-11-28", "skipped": "non_business_day",
                      "message": "국내 휴장일에는 예측하지 않습니다.", "targets": []}
    calendar.is_business_day.assert_awaited_with("20261128")
    fetcher.fetch_us.assert_not_awaited()
    fetcher.fetch_kr_index.assert_not_awaited()
    assert not history_path.exists()


@pytest.mark.asyncio
async def test_refresh_rejects_all_targets_stale_against_korean_calendar():
    fetcher = FakeFetcher()
    fetcher.fetch_kr_index = AsyncMock(
        return_value=[r for r in fetcher.kr if r["date"] < "2026-11-18"]
    )
    calendar = MagicMock()
    calendar.is_business_day = AsyncMock(side_effect=lambda day: day in {"20261118", "20261119"})

    result = await _service(fetcher, market_calendar_service=calendar).refresh(notify=False)

    assert result["ok"] is False
    assert "국내 직전 거래일" in result["error"]
    assert "2026-11-18" in result["error"]


@pytest.mark.asyncio
async def test_refresh_rejects_stale_korean_target_date():
    fetcher = FakeFetcher()
    fetcher.fetch_kr_index = AsyncMock(
        side_effect=lambda code, count: [r for r in fetcher.kr if code != "000660" or r["date"] < "2026-11-18"]
    )

    result = await _service(fetcher).refresh(notify=False)

    assert result["ok"] is False
    assert "000660" in result["error"]
    assert "기준일 불일치" in result["error"]


@pytest.mark.asyncio
async def test_hynix_target_uses_micron_on_top_of_base_features():
    kospi, kosdaq, hynix = TARGETS
    assert kospi.features == FORECAST_FEATURES
    assert kosdaq.features == FORECAST_FEATURES
    assert [f.name for f in hynix.features] == [f.name for f in FORECAST_FEATURES] + ["mu"]


@pytest.mark.asyncio
async def test_refresh_reports_error_without_raising_when_feature_missing():
    notifier = MagicMock()
    notifier.emit = AsyncMock()
    svc = _service(FakeFetcher(missing="^VIX"), notifier=notifier)

    result = await svc.refresh(notify=True)

    assert result["ok"] is False
    assert result["date"] == "2026-11-19"
    assert "vix" in result["error"]
    notifier.emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_reports_error_when_fetch_fails():
    fetcher = FakeFetcher()
    fetcher.fetch_us = AsyncMock(side_effect=RuntimeError("boom"))
    result = await _service(fetcher).refresh(notify=False)
    assert result == {"ok": False, "date": "2026-11-19", "error": "boom"}


@pytest.mark.asyncio
async def test_get_or_compute_caches_per_day_without_notifying():
    notifier = MagicMock()
    notifier.emit = AsyncMock()
    fetcher = FakeFetcher()
    clock = _clock()
    svc = _service(fetcher, clock=clock, notifier=notifier)

    first = await svc.get_or_compute()
    second = await svc.get_or_compute()
    assert first is second
    assert fetcher.fetch_kr_index.await_count == len(TARGETS)  # 대상별 1회
    notifier.emit.assert_not_awaited()

    clock.get_current_kst_time.return_value = datetime(2026, 11, 20, 8, 35)
    for rows in fetcher.us.values():
        rows.append({"date": "2026-11-19", "close": rows[-1]["close"] * 1.01})
    await svc.get_or_compute()
    assert fetcher.fetch_kr_index.await_count == 2 * len(TARGETS)


@pytest.mark.asyncio
async def test_get_or_compute_retries_after_failed_result():
    fetcher = FakeFetcher()
    svc = _service(fetcher)
    fetcher.fetch_us = AsyncMock(side_effect=RuntimeError("boom"))
    assert (await svc.get_or_compute())["ok"] is False

    fetcher.fetch_us = AsyncMock(side_effect=lambda symbol: list(fetcher.us[symbol]))
    assert (await svc.get_or_compute())["ok"] is True


# ── 적중률 추적 ───────────────────────────────────────────────────────

def test_summarize_track_counts_recent_hits_and_confident_hits():
    history = {
        "2026-11-13": {"KOSPI": {"probability": 0.70, "actual_change": 0.004}},   # 확신 적중
        "2026-11-16": {"KOSPI": {"probability": 0.55, "actual_change": -0.002}},  # 비확신 실패
        "2026-11-17": {"KOSPI": {"probability": 0.30, "actual_change": 0.001}},   # 확신 실패
        "2026-11-18": {"KOSPI": {"probability": 0.35, "actual_change": -0.006}},  # 확신 적중
        "2026-11-19": {"KOSPI": {"probability": 0.80, "actual_change": None}},    # 미확정 → 제외
        "2026-11-12": {"000660": {"probability": 0.9, "actual_change": 0.01}},    # 다른 대상
    }
    assert summarize_track(history, "KOSPI", window=20) == {
        "n": 4, "hits": 2, "confident_n": 3, "confident_hits": 2,
    }
    assert summarize_track(history, "KOSPI", window=2) == {
        "n": 2, "hits": 1, "confident_n": 2, "confident_hits": 1,
    }
    assert summarize_track({}, "KOSPI") == {"n": 0, "hits": 0, "confident_n": 0, "confident_hits": 0}


def test_summarize_body_track_counts_candle_direction_independently():
    history = {
        "2026-11-17": {"KOSPI": {"body_probability": 0.7, "actual_body_change": 0.01}},
        "2026-11-18": {"KOSPI": {"body_probability": 0.3, "actual_body_change": 0.02}},
        "2026-11-19": {"KOSPI": {"body_probability": 0.8, "actual_body_change": None}},
    }
    assert summarize_body_track(history, "KOSPI") == {
        "n": 2, "hits": 1, "confident_n": 2, "confident_hits": 1,
    }


def test_policy_track_counts_only_recorded_new_signals():
    history = {
        "2026-11-30": {"000660": {"probability": 0.9, "actual_change": 0.01,
                                    "body_probability": 0.8, "actual_body_change": 0.01}},
        "2026-12-01": {"000660": {"probability": 0.9, "actual_change": 0.01,
                                    "body_probability": 0.8, "actual_body_change": 0.01}},
        "2026-12-02": {"000660": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                    "probability": 0.7, "actual_change": 0.01,
                                    "body_probability": 0.7, "body_signal": True,
                                    "actual_body_change": 0.01}},
        "2026-12-03": {"000660": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                    "probability": 0.3, "actual_change": 0.01,
                                    "body_probability": 0.8, "body_signal": False,
                                    "actual_body_change": -0.01}},
        # 중립(40~60%)은 장전 알림에서 판단 보류이므로 신호 집계에서 뺀다.
        "2026-12-04": {"000660": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                    "probability": 0.55, "actual_change": -0.01}},
    }
    assert summarize_policy_track(history, "000660", body=False)["hits"] == 1
    assert summarize_policy_track(history, "000660", body=False)["n"] == 2
    assert summarize_policy_track(history, "000660", body=True)["hits"] == 1
    assert summarize_policy_track(history, "000660", body=True)["n"] == 1
    assert summarize_policy_track(history, "KOSPI", body=True)["n"] == 0


@pytest.mark.asyncio
async def test_refresh_records_prediction_and_fills_past_actual_change(tmp_path):
    path = tmp_path / "history.json"
    fetcher = FakeFetcher(today_open=None)          # 장 시작 전: 오늘 일봉 없음
    prev = fetcher.kr[-2]["close"]
    chg_1118 = fetcher.kr[-1]["close"] / prev - 1    # 11-18 실제 종가 등락
    path.write_text(json.dumps({
        "2026-11-18": {"KOSPI": {"probability": 0.8, "actual_change": None},
                       "000660": {"probability": 0.2, "actual_change": None}},
    }), encoding="utf-8")

    result = await _service(fetcher, history_path=path).refresh(notify=False)

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["2026-11-18"]["KOSPI"]["actual_change"] == pytest.approx(chg_1118)
    today = saved["2026-11-19"]
    assert today["KOSPI"]["probability"] == pytest.approx(result["targets"][0]["probability"])
    assert today["KOSPI"]["body_probability"] == pytest.approx(result["targets"][0]["body_probability"])
    assert today["KOSPI"]["signal_policy_version"] == SIGNAL_POLICY_VERSION
    assert today["KOSPI"]["body_signal"] is False
    assert today["KOSPI"]["actual_change"] is None
    assert today["KOSPI"]["actual_body_change"] is None
    kospi = result["targets"][0]
    assert kospi["track"]["n"] == 0
    assert kospi["previous"] is None


@pytest.mark.asyncio
async def test_refresh_does_not_reclassify_existing_forecast_as_new_policy(tmp_path):
    path = tmp_path / "history.json"
    path.write_text(json.dumps({"2026-11-19": {"000660": {
        "probability": 0.73, "body_probability": 0.38,
        "actual_change": None, "actual_body_change": None,
    }}}), encoding="utf-8")
    result = await _service(FakeFetcher(today_open=None), history_path=path).refresh(notify=False)
    entry = json.loads(path.read_text(encoding="utf-8"))["2026-11-19"]["000660"]
    assert "signal_policy_version" not in entry
    assert entry["probability"] == 0.73
    assert result["targets"][2]["body_signal"] is False
    assert result["targets"][2]["track"]["n"] == 0
    assert result["targets"][2]["previous"] is None


@pytest.mark.asyncio
async def test_intraday_today_bar_is_not_taken_as_actual_close(tmp_path):
    """장중 조회 시 오늘 일봉의 '종가'는 현재가라 확정값이 아니다 — 다음 날 채운다."""
    path = tmp_path / "history.json"
    fetcher = FakeFetcher(today_open=2000.0)
    await _service(fetcher, history_path=path).refresh(notify=False)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["2026-11-19"]["KOSPI"]["actual_change"] is None


@pytest.mark.asyncio
async def test_notification_goes_external_with_track_and_previous_result(tmp_path):
    path = tmp_path / "history.json"
    path.write_text(json.dumps({
        "2026-11-18": {"KOSPI": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                   "probability": 0.8, "actual_change": 0.0045},
                       "000660": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                  "probability": 0.2, "actual_change": 0.003}},
    }), encoding="utf-8")
    notifier = MagicMock()
    notifier.emit = AsyncMock()

    fetcher = FakeFetcher(today_open=None)
    await _service(fetcher, notifier=notifier, history_path=path).refresh(notify=True)

    kwargs = notifier.emit.await_args.kwargs
    assert kwargs["metadata"]["force_external"] is True        # 텔레그램(외부) 전송
    message = kwargs["message"]
    assert message.startswith("📅 오늘 예측 (2026-11-18 종가 대비)\n")
    hynix_change = fetcher.kr[-1]["close"] / fetcher.kr[-2]["close"] - 1
    hynix_hit = hynix_change < 0
    assert f"📋 전 거래일(2026-11-18) 전일 대비 {1 + hynix_hit}/2 적중" in message
    assert "• 코스피 ▲ 80% → +0.45% ✅" in message
    assert f"• SK하이닉스 ▼ 80% → {hynix_change * 100:+.2f}% {'✅' if hynix_hit else '❌'}" in message
    assert "📈 최근 20회 전일 대비 신호 적중: 코스피 1/1" in message


@pytest.mark.asyncio
async def test_notification_separates_forecast_previous_results_and_sample_sizes():
    notifier = MagicMock(emit=AsyncMock())
    svc = _service(FakeFetcher(today_open=None), notifier=notifier)
    result = {
        "base_date": "2026-11-23",
        "features": [{"name": "sox", "label": "필라델피아 반도체(SOX)", "value": 0.1403}],
        "targets": [{
            "code": "KOSPI", "name": "코스피", "body_probability": 0.48,
            "body_outlook": "중립", "probability": 0.99, "outlook": "상승 우세",
            "previous": {"date": "2026-11-23", "body_probability": 0.49,
                         "actual_body_change": -0.01, "probability": 0.03,
                         "actual_change": -0.0331},
            "body_track": {"hits": 1, "n": 1}, "track": {"hits": 1, "n": 1},
        }],
    }

    await svc._notify(result)

    message = notifier.emit.await_args.kwargs["message"]
    assert message == (
        "📅 오늘 예측 (2026-11-23 종가 대비)\n"
        "• 코스피 ▲ 상승 99% · 상승 우세\n"
        "• 양음봉: 신호 없음 (판단 보류)\n"
        "🌙 밤사이 SOX +14.03%\n"
        "\n📋 전 거래일(2026-11-23) 전일 대비 1/1 적중\n"
        "• 코스피 ▼ 97% → -3.31% ✅\n"
        "📈 최근 20회 전일 대비 신호 적중: 코스피 1/1(양음봉 신호 1/1) · 표본 부족\n"
        "※ 확률은 모델 추정치. 양음봉(종가>시가)은 하이닉스 양봉 우세 구간만 표시"
    )


@pytest.mark.asyncio
async def test_notification_keeps_clear_hynix_body_signal():
    notifier = MagicMock(emit=AsyncMock())
    svc = _service(FakeFetcher(today_open=None), notifier=notifier)
    await svc._notify({
        "base_date": "2026-11-18", "features": [],
        "targets": [{"code": "000660", "name": "SK하이닉스",
                     "body_probability": 0.69, "body_outlook": "양봉 우세",
                     "body_signal": True, "probability": 0.23, "outlook": "하락 우세",
                     "body_calibration": {"n": 15, "hits": 11}}],
    })
    message = notifier.emit.await_args.kwargs["message"]
    assert "• SK하이닉스 ▼ 하락 77% · 하락 우세 | 양봉 69% (과거 유사 15회 중 73% 적중)" in message
    assert "신호 없음" not in message
    assert "📈 적중 기록 쌓는 중" in message


@pytest.mark.asyncio
async def test_notification_shows_previous_body_result_only_for_signal():
    notifier = MagicMock(emit=AsyncMock())
    svc = _service(FakeFetcher(today_open=None), notifier=notifier)
    await svc._notify({
        "base_date": "2026-11-18", "features": [],
        "targets": [{"code": "000660", "name": "SK하이닉스",
                     "body_probability": 0.5, "body_outlook": "판단 보류",
                     "body_signal": False, "probability": 0.37, "outlook": "하락 우세",
                     "previous": {"date": "2026-11-18", "body_probability": 0.64, "body_signal": True,
                                  "actual_body_change": -0.01, "probability": 0.75,
                                  "actual_change": 0.0246}}],
    })
    message = notifier.emit.await_args.kwargs["message"]
    assert "• SK하이닉스 ▼ 하락 63% · 하락 우세\n" in message
    assert "• SK하이닉스 ▲ 75% → +2.46% ✅ | 양봉 64% → 음봉 ❌" in message


@pytest.mark.asyncio
async def test_notification_hides_previous_legacy_bearish_body_signal():
    """정책 변경 전 기록된 음봉 신호는 더 이상 신호로 보여주지 않는다."""
    notifier = MagicMock(emit=AsyncMock())
    svc = _service(FakeFetcher(today_open=None), notifier=notifier)
    await svc._notify({
        "base_date": "2026-11-18", "features": [],
        "targets": [{"code": "000660", "name": "SK하이닉스",
                     "body_probability": 0.5, "body_signal": False,
                     "probability": 0.37, "outlook": "하락 우세",
                     "previous": {"date": "2026-11-18", "body_probability": 0.41, "body_signal": True,
                                  "actual_body_change": -0.01, "probability": 0.75,
                                  "actual_change": 0.0246}}],
    })
    message = notifier.emit.await_args.kwargs["message"]
    assert "• SK하이닉스 ▲ 75% → +2.46% ✅\n" in message


@pytest.mark.asyncio
async def test_notification_marks_previous_neutral_direction_without_hit_count():
    notifier = MagicMock(emit=AsyncMock())
    svc = _service(FakeFetcher(today_open=None), notifier=notifier)
    await svc._notify({
        "base_date": "2026-12-03", "features": [],
        "targets": [{"code": "KOSPI", "name": "코스피", "body_probability": 0.5,
                     "probability": 0.5, "outlook": "중립",
                     "previous": {"date": "2026-12-03", "probability": 0.46, "actual_change": 0.0317}}],
    })
    message = notifier.emit.await_args.kwargs["message"]
    assert "📋 전 거래일(2026-12-03) 전일 대비 0/0 적중" in message
    assert "• 코스피 ▼ 54% → +3.17% · 중립" in message


@pytest.mark.asyncio
async def test_refresh_without_history_path_does_not_persist(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = await _service(FakeFetcher(today_open=None)).refresh(notify=False)
    assert result["ok"] is True
    assert result["targets"][0]["track"]["n"] == 0   # 기록 파일이 없으니 확정된 과거 예측도 없다
    assert not (tmp_path / "data").exists()


# ── 장 마감 후 결과 보고 ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_close_notification_shows_reference_body_accuracy_when_no_body_signal():
    notifier = MagicMock(emit=AsyncMock())
    svc = _service(FakeFetcher(today_open=None), notifier=notifier)
    targets = []
    for code, name, body_probability, body_change in (
        ("KOSPI", "코스피", 0.53, -0.0064),
        ("KOSDAQ", "코스닥", 0.58, -0.0113),
        ("000660", "SK하이닉스", 0.41, -0.0153),
    ):
        targets.append({
            "code": code, "name": name, "probability": 0.8,
            "actual_change": 0.01, "direction_hit": True, "direction_signal": True,
            "body_probability": body_probability, "actual_body_change": body_change,
            "body_hit": code == "000660", "body_signal": False,
            "score": {"hits": 1, "total": 1},
            "body_total": {"hits": 0, "n": 0}, "total": {"hits": 1, "n": 1},
        })

    await svc._notify_result({"date": "2026-12-02", "targets": targets})

    alert = notifier.emit.await_args.kwargs
    assert alert["title"] == "🎯 장마감 예측 결과 (2026-12-02) — 전일 대비 3/3 적중 · 양음봉 참고 1/3"
    assert "✅ 적중 | 코스피 전일 대비 ▲ 80% → +1.00%" in alert["message"]
    assert "🕯 양음봉 참고 1/3: 코스피 ❌ · 코스닥 ❌ · SK하이닉스 ✅" in alert["message"]
    assert alert["metadata"]["hits"]["000660"]["body"] is None


@pytest.mark.asyncio
async def test_december_2_close_scores_candles_and_previous_close_independently(tmp_path):
    path = tmp_path / "history.json"
    path.write_text(json.dumps({
        "2026-12-02": {
            "KOSPI": {"probability": 0.80, "body_probability": 0.53, "body_signal": False,
                      "actual_change": None, "actual_body_change": None,
                      "signal_policy_version": SIGNAL_POLICY_VERSION},
            "KOSDAQ": {"probability": 0.74, "body_probability": 0.58, "body_signal": False,
                       "actual_change": None, "actual_body_change": None,
                       "signal_policy_version": SIGNAL_POLICY_VERSION},
            "000660": {"probability": 0.75, "body_probability": 0.41, "body_signal": False,
                       "actual_change": None, "actual_body_change": None,
                       "signal_policy_version": SIGNAL_POLICY_VERSION},
        },
    }), encoding="utf-8")
    prices = {"KOSPI": (102, 101), "KOSDAQ": (103, 100.1), "000660": (103, 102)}
    fetcher = FakeFetcher(today_open=None)
    fetcher.fetch_kr_index = AsyncMock(side_effect=lambda code, _: [
        {"date": "2026-12-01", "open": 100, "close": 100},
        {"date": "2026-12-02", "open": prices[code][0], "close": prices[code][1]},
    ])
    notifier = MagicMock(emit=AsyncMock())

    result = await _service(fetcher, notifier=notifier, history_path=path).report_close("2026-12-02")

    assert [t["direction_hit"] for t in result["targets"]] == [True, True, True]
    assert [t["body_hit"] for t in result["targets"]] == [False, False, True]
    assert [t["score"] for t in result["targets"]] == [{"hits": 1, "total": 1}] * 3
    assert [t["total"]["hits"] for t in result["targets"]] == [1, 1, 1]
    assert [t["body_reference_total"]["hits"] for t in result["targets"]] == [0, 0, 1]
    assert [t["body_reference_total"]["n"] for t in result["targets"]] == [1, 1, 1]
    alert = notifier.emit.await_args.kwargs
    assert alert["title"] == "🎯 장마감 예측 결과 (2026-12-02) — 전일 대비 3/3 적중 · 양음봉 참고 1/3"
    assert "📈 누적 전일 대비 신호: 코스피 1/1 · 코스닥 1/1 · SK하이닉스 1/1" in alert["message"]
    assert "📈 누적 양음봉 참고: 코스피 0/1 · 코스닥 0/1 · SK하이닉스 1/1" in alert["message"]


def test_summarize_track_without_window_counts_all_history():
    history = {f"2026-10-{d:02d}": {"KOSPI": {"probability": 0.7, "actual_change": 0.01 if d % 3 else -0.01}}
               for d in range(1, 31)}
    total = summarize_track(history, "KOSPI", window=None)
    assert total["n"] == 30
    assert total["hits"] == 20          # d % 3 == 0 인 10일만 실패


@pytest.mark.asyncio
async def test_report_close_fills_today_actual_and_notifies_hit_and_totals(tmp_path):
    path = tmp_path / "history.json"
    fetcher = FakeFetcher(today_open=1.0)
    prev_close = fetcher.kr[-2]["close"]
    fetcher.kr[-1].update(open=prev_close * 0.97, close=prev_close * 0.98)  # 전일 대비 -2%, 양봉
    path.write_text(json.dumps({
        "2026-11-18": {"KOSPI": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                   "probability": 0.6, "actual_change": 0.01}},
        "2026-11-19": {
            "KOSPI": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                      "probability": 0.23, "body_probability": 0.8, "body_signal": False,
                      "actual_change": None, "actual_body_change": None},
            "000660": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                       "probability": 0.7, "body_probability": 0.8, "body_signal": True,
                       "actual_change": None, "actual_body_change": None},
        },
    }), encoding="utf-8")
    notifier = MagicMock()
    notifier.emit = AsyncMock()
    svc = _service(fetcher, notifier=notifier, history_path=path)

    result = await svc.report_close("2026-11-19", notify=True)

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["2026-11-19"]["KOSPI"]["actual_change"] == pytest.approx(-0.02)
    assert saved["2026-11-19"]["KOSPI"]["actual_body_change"] == pytest.approx(0.98 / 0.97 - 1)
    kospi = next(t for t in result["targets"] if t["code"] == "KOSPI")
    assert kospi["direction_hit"] is True                            # 하락 77% 예측 → -2% 마감
    assert kospi["body_hit"] is True                                 # 양봉 80% 예측 → 실제 양봉
    assert kospi["body_signal"] is False
    assert kospi["score"] == {"hits": 1, "total": 1}
    assert kospi["total"] == {"n": 2, "hits": 2, "confident_n": 2, "confident_hits": 2}
    hynix = next(t for t in result["targets"] if t["code"] == "000660")
    assert hynix["direction_hit"] is False                           # 상승 70% 예측 → -2% 마감
    assert hynix["body_hit"] is True
    assert hynix["body_signal"] is True
    assert hynix["score"] == {"hits": 1, "total": 2}

    kwargs = notifier.emit.await_args.kwargs
    assert kwargs["metadata"]["force_external"] is True
    assert kwargs["metadata"]["event"] == "premarket_direction_result"
    assert kwargs["title"] == "🎯 장마감 예측 결과 (2026-11-19) — 전일 대비 1/2 적중 · 양음봉 신호 1/1 적중 · 양음봉 참고 1/1"
    assert kwargs["message"] == (
        "🎯 전일 대비 1/2 적중 · 양음봉 신호 1/1 적중 · 양음봉 참고 1/1\n"
        "✅ 적중 | 코스피 전일 대비 ▼ 77% → -2.00%\n"
        "❌ 실패 | SK하이닉스 전일 대비 ▲ 70% → -2.00%\n"
        "✅ 적중 | SK하이닉스 양음봉 양봉 80% → 양봉(+1.03%)\n"
        "🕯 양음봉 참고 1/1: 코스피 ✅\n"
        "📈 누적 전일 대비 신호: 코스피 2/2 · SK하이닉스 0/1\n"
        "📈 누적 양음봉 신호: SK하이닉스 1/1\n"
        "📈 누적 양음봉 참고: 코스피 1/1\n"
        "※ 중립(40~60%)은 집계 제외 · 양음봉은 당일 시가, 전일 대비는 전일 종가 기준"
    )


@pytest.mark.asyncio
async def test_report_close_does_not_count_neutral_direction_as_signal(tmp_path):
    path = tmp_path / "history.json"
    fetcher = FakeFetcher(today_open=1.0)
    prev_close = fetcher.kr[-2]["close"]
    fetcher.kr[-1].update(open=prev_close, close=prev_close * 1.03)  # 전일 대비 +3%
    path.write_text(json.dumps({
        "2026-11-19": {"KOSPI": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                   "probability": 0.46, "actual_change": None}},
    }), encoding="utf-8")
    notifier = MagicMock(emit=AsyncMock())

    result = await _service(fetcher, notifier=notifier, history_path=path).report_close("2026-11-19")

    kospi = result["targets"][0]
    assert kospi["direction_signal"] is False
    assert kospi["score"] == {"hits": 0, "total": 0}
    kwargs = notifier.emit.await_args.kwargs
    assert kwargs["title"].endswith("전일 대비 0/0 적중")
    assert "➖ 중립 | 코스피 전일 대비 ▼ 54% → +3.00%" in kwargs["message"]
    assert kwargs["metadata"]["hits"]["KOSPI"]["direction"] is None


@pytest.mark.asyncio
async def test_report_close_skips_alert_for_records_before_signal_policy(tmp_path):
    path = tmp_path / "history.json"
    path.write_text(json.dumps({
        "2026-11-19": {"KOSPI": {"probability": 0.8, "actual_change": None}},
    }), encoding="utf-8")
    notifier = MagicMock(emit=AsyncMock())

    await _service(FakeFetcher(today_open=1.0), notifier=notifier, history_path=path).report_close("2026-11-19")

    notifier.emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_report_close_replaces_stale_hynix_actuals_from_price_feed(tmp_path):
    path = tmp_path / "history.json"
    fetcher = FakeFetcher(today_open=1.0)
    fetcher.kr[-3]["close"] = 1113000
    fetcher.kr[-2].update(open=1079000, close=1085000)
    fetcher.kr[-1].update(open=1212000, close=1158000)
    path.write_text(json.dumps({
        "2026-11-18": {"000660": {"probability": 0.2, "body_probability": 0.7,
                                    "actual_change": -0.0136, "actual_body_change": 0.02}},
        "2026-11-19": {"000660": {"probability": 0.98, "body_probability": 0.24,
                                    "actual_change": 0.0518, "actual_body_change": -0.0446}},
    }), encoding="utf-8")

    result = await _service(fetcher, history_path=path).report_close("2026-11-19", notify=False)
    assert result["targets"][0]["score"] == {"hits": 0, "total": 0}

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["2026-11-18"]["000660"]["actual_change"] == pytest.approx(1085000 / 1113000 - 1)
    assert saved["2026-11-18"]["000660"]["actual_body_change"] == pytest.approx(1085000 / 1079000 - 1)
    assert saved["2026-11-19"]["000660"]["actual_change"] == pytest.approx(1158000 / 1085000 - 1)
    assert saved["2026-11-19"]["000660"]["actual_body_change"] == pytest.approx(1158000 / 1212000 - 1)
    assert result["targets"][0]["actual_change"] == pytest.approx(1158000 / 1085000 - 1)


@pytest.mark.asyncio
async def test_report_close_skips_when_no_prediction_recorded_today(tmp_path):
    path = tmp_path / "history.json"
    notifier = MagicMock()
    notifier.emit = AsyncMock()
    result = await _service(FakeFetcher(), notifier=notifier, history_path=path).report_close("2026-11-19")
    assert result == {"ok": True, "date": "2026-11-19", "skipped": "no_prediction"}
    notifier.emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_report_close_reports_error_when_close_not_yet_available(tmp_path):
    path = tmp_path / "history.json"
    path.write_text(json.dumps({"2026-11-19": {"KOSPI": {"probability": 0.3, "actual_change": None}}}),
                    encoding="utf-8")
    notifier = MagicMock()
    notifier.emit = AsyncMock()
    result = await _service(FakeFetcher(today_open=None), notifier=notifier,
                            history_path=path).report_close("2026-11-19")
    assert result["ok"] is False
    assert "KOSPI" in result["error"]
    notifier.emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_error_message_names_exception_type_when_message_is_empty(tmp_path):
    """httpx.ReadTimeout 처럼 메시지가 빈 예외도 원인을 알 수 있어야 한다."""
    class ReadTimeout(Exception):
        pass

    fetcher = FakeFetcher()
    fetcher.fetch_us = AsyncMock(side_effect=ReadTimeout())
    assert (await _service(fetcher).refresh(notify=False))["error"] == "ReadTimeout"

    path = tmp_path / "history.json"
    path.write_text(json.dumps({"2026-11-19": {"KOSPI": {"probability": 0.3, "actual_change": None}}}),
                    encoding="utf-8")
    fetcher.fetch_kr_index = AsyncMock(side_effect=ReadTimeout())
    result = await _service(fetcher, history_path=path).report_close("2026-11-19")
    assert result["error"] == "ReadTimeout"


# ── 양음봉: 음봉 신호 제외 + 과거 유사 확률대 적중률 ───────────────────

def test_legacy_bearish_body_signal_moves_to_reference_track():
    """정책 변경 전 body_signal=True 로 기록된 음봉 예측은 신호 누적에서 빠지고 참고로 간다."""
    history = {
        "2026-12-02": {"000660": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                    "probability": 0.7, "actual_change": 0.01,
                                    "body_probability": 0.7, "body_signal": True,
                                    "actual_body_change": 0.01}},
        "2026-12-03": {"000660": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                    "probability": 0.7, "actual_change": 0.01,
                                    "body_probability": 0.3, "body_signal": True,
                                    "actual_body_change": -0.01}},
    }
    signal = summarize_policy_track(history, "000660", body=True, window=None)
    reference = summarize_reference_body_track(history, "000660", window=None)
    assert (signal["n"], signal["hits"]) == (1, 1)
    assert (reference["n"], reference["hits"]) == (1, 1)


def _calibration_rows(n=420):
    """us 가 크게 빠진 날(-2%)은 양봉, 나머지는 음봉인 합성 데이터."""
    rows = []
    for i in range(n):
        drop = i % 7 == 0
        rows.append({"spx": -0.02 if drop else ((i * 13) % 9 - 4) / 1000.0,
                     "up_body": 1 if drop else 0})
    return rows


def test_body_calibration_counts_out_of_sample_bullish_signals_near_probability():
    rows = _calibration_rows()
    calib = body_calibration(rows, ["spx"], 0.7, min_train=100, refit_every=10, band=0.3)
    assert calib["n"] > 0
    # 급락 다음날은 항상 양봉이므로 유사 확률대 신호는 전부 맞아야 한다.
    assert calib["hits"] == calib["n"]


def test_body_calibration_ignores_days_outside_band_and_without_history():
    rows = _calibration_rows()
    assert body_calibration(rows, ["spx"], 0.99, min_train=100, refit_every=10, band=0.001)["n"] == 0
    assert body_calibration(rows[:50], ["spx"], 0.7, min_train=100)["n"] == 0


@pytest.mark.asyncio
async def test_refresh_attaches_and_records_body_calibration_for_hynix_signal(tmp_path, monkeypatch):
    import services.premarket_direction_service as mod
    monkeypatch.setattr(mod, "_body_signal", lambda code, p: code == "000660")
    monkeypatch.setattr(mod, "body_calibration", lambda *a, **k: {"n": 12, "hits": 9})
    path = tmp_path / "history.json"
    svc = _service(FakeFetcher(today_open=None), history_path=path)

    result = await svc.refresh(notify=False)

    hynix = next(t for t in result["targets"] if t["code"] == "000660")
    kospi = next(t for t in result["targets"] if t["code"] == "KOSPI")
    assert hynix["body_calibration"] == {"n": 12, "hits": 9}
    assert "body_calibration" not in kospi
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["2026-11-19"]["000660"]["body_calibration"] == {"n": 12, "hits": 9}


@pytest.mark.asyncio
async def test_close_notification_shows_body_calibration_on_signal_line():
    notifier = MagicMock(emit=AsyncMock())
    svc = _service(FakeFetcher(today_open=None), notifier=notifier)
    await svc._notify_result({"date": "2026-12-11", "targets": [{
        "code": "000660", "name": "SK하이닉스", "probability": 0.23,
        "actual_change": -0.0812, "direction_hit": True, "direction_signal": True,
        "body_probability": 0.69, "actual_body_change": -0.0202,
        "body_hit": False, "body_signal": True,
        "body_calibration": {"n": 10, "hits": 7},
        "score": {"hits": 1, "total": 2},
        "body_total": {"hits": 0, "n": 1}, "total": {"hits": 1, "n": 1},
    }]})
    message = notifier.emit.await_args.kwargs["message"]
    assert ("❌ 실패 | SK하이닉스 양음봉 양봉 69% → 음봉(-2.02%) · 과거 유사 10회 중 70% 적중"
            in message)


@pytest.mark.asyncio
async def test_previous_legacy_bearish_body_signal_is_exposed_as_reference(tmp_path):
    """웹 홈 카드는 previous.body_signal 로 적중/참고를 가른다 — 옛 음봉 신호는 참고로 내보낸다."""
    path = tmp_path / "history.json"
    path.write_text(json.dumps({
        "2026-11-18": {"000660": {"signal_policy_version": SIGNAL_POLICY_VERSION,
                                    "probability": 0.3, "actual_change": None,
                                    "body_probability": 0.3, "body_signal": True,
                                    "actual_body_change": None}},
    }), encoding="utf-8")
    result = await _service(FakeFetcher(today_open=None), history_path=path).refresh(notify=False)

    hynix = next(t for t in result["targets"] if t["code"] == "000660")
    assert hynix["previous"]["date"] == "2026-11-18"
    assert hynix["previous"]["body_signal"] is False
