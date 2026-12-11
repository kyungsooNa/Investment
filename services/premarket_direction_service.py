"""장전 양·음봉 및 전일 대비 종가 방향 예측.

밤사이 미국장·VIX·환율 지표로 오늘 코스피·코스닥·SK하이닉스가 전일 종가보다 높게
마감(B)할 확률과 시가보다 높게 마감(C, 양봉)할 확률을 각각 로지스틱 회귀로 추정한다.
운영 모델의 특징값·매일 재학습 기준 표본외 성능은
`scripts/run_premarket_direction_backtest.py`로 확인한다.

주의: 전일 대비 방향 예측력의 대부분은 시가 갭에서 나온다. 양·음봉 예측은 장중 방향을
나타내지만 과거 적중률이 약 50%로 낮으므로 별도 확률·적중률로 표시한다.

정렬 규칙(미래참조 방지): 한국 거래일 D 의 특징값은 미국 세션 날짜 T < D 인 종가만 쓴다.
미국 T 세션은 KST 로 T+1 새벽에 마감하므로 D 장 시작 전에 확정된다. 값은
"한국 직전 거래일 이후 새로 확정된 미국 세션들의 누적 수익률"이다(한국 휴장 자동 처리).

데이터: 국내 지수 = 네이버 fchart, SK하이닉스·해외 지표 = Yahoo Finance chart API.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from bisect import bisect_left
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Union

import httpx

from services.notification_service import NotificationCategory, NotificationLevel
from services.us_market_calendar_service import USMarketCalendarService


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    label: str
    sign: int  # +1: 상승이 호재, -1: 상승이 악재
    symbol: str = ""


US_FEATURES: tuple[FeatureSpec, ...] = (
    FeatureSpec("sox", "필라델피아 반도체(SOX)", +1, "^SOX"),
    FeatureSpec("ndx", "나스닥100", +1, "^NDX"),
    FeatureSpec("spx", "S&P500", +1, "^GSPC"),
    FeatureSpec("ewy", "EWY(미국상장 한국ETF)", +1, "EWY"),
    FeatureSpec("vix", "VIX 변화율", -1, "^VIX"),
    FeatureSpec("usdkrw", "원/달러 환율 변화율", -1, "KRW=X"),
    FeatureSpec("tnx", "미국 10년물 금리 변화율", -1, "^TNX"),
)
KR_PREV = FeatureSpec("kr_prev_ret", "전일 지수 등락(모멘텀)", +1)
GAP = FeatureSpec("gap", "시가 갭(역추세, 시가 확정 후)", -1)
# 백테스트에서 의미 없던 금리·전일 모멘텀은 운영 예측에서 뺀다.
FORECAST_FEATURES: tuple[FeatureSpec, ...] = tuple(
    f for f in US_FEATURES if f.name in ("sox", "ndx", "spx", "ewy", "vix", "usdkrw")
)
MU = FeatureSpec("mu", "마이크론(MU)", +1, "MU")
# 알림 한 줄에 담기 위한 짧은 표기.
_SHORT_FEATURE_LABELS = {"sox": "SOX", "ndx": "나스닥100", "spx": "S&P500", "ewy": "EWY",
                         "vix": "VIX", "usdkrw": "환율", "mu": "MU"}


@dataclass(frozen=True)
class ForecastTarget:
    code: str  # 네이버 fchart 심볼
    name: str
    features: tuple[FeatureSpec, ...]


# 하이닉스는 메모리 동종(마이크론) 지표를 추가한다. 지수는 SOX 로 충분하다.
TARGETS: tuple[ForecastTarget, ...] = (
    ForecastTarget("KOSPI", "코스피", FORECAST_FEATURES),
    ForecastTarget("KOSDAQ", "코스닥", FORECAST_FEATURES),
    ForecastTarget("000660", "SK하이닉스", FORECAST_FEATURES + (MU,)),
)


# ── 파서 ─────────────────────────────────────────────────────────────

def parse_naver_fchart(text: str) -> List[dict]:
    rows = []
    for data in re.findall(r'data="([^"]+)"', text):
        d, o, h, l, c, *_ = data.split("|")
        rows.append({
            "date": f"{d[:4]}-{d[4:6]}-{d[6:8]}",
            "open": float(o), "high": float(h), "low": float(l), "close": float(c),
        })
    rows.sort(key=lambda r: r["date"])
    return rows


def parse_yahoo_chart(text: str, *, include_open: bool = False) -> List[dict]:
    result = json.loads(text)["chart"]["result"][0]
    tz = timezone(timedelta(seconds=result["meta"].get("gmtoffset", 0)))
    quote = result["indicators"]["quote"][0]
    closes = quote["close"]
    opens = quote.get("open", [None] * len(closes))
    rows = {}
    for ts, o, c in zip(result.get("timestamp") or [], opens, closes):
        if c is None or (include_open and o is None):
            continue
        rows[datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d")] = (
            {"open": float(o), "close": float(c)} if include_open else {"close": float(c)}
        )
    return [{"date": d, **rows[d]} for d in sorted(rows)]


# ── 데이터셋 ─────────────────────────────────────────────────────────

def asof_return(series: Sequence[dict], prev_date: str, date: str) -> Optional[float]:
    """date 미만 마지막 종가 / prev_date 미만 마지막 종가 - 1."""
    dates = [r["date"] for r in series]
    base_idx = bisect_left(dates, prev_date) - 1
    now_idx = bisect_left(dates, date) - 1
    if base_idx < 0 or now_idx < 0:
        return None
    return series[now_idx]["close"] / series[base_idx]["close"] - 1.0


def build_dataset(kr_rows: Sequence[dict], us: Dict[str, Sequence[dict]]) -> List[dict]:
    rows = []
    for i in range(1, len(kr_rows)):
        prev, cur = kr_rows[i - 1], kr_rows[i]
        row = {"date": cur["date"]}
        for name, series in us.items():
            row[name] = asof_return(series, prev["date"], cur["date"])
        row[KR_PREV.name] = prev["close"] / kr_rows[i - 2]["close"] - 1.0 if i >= 2 else None
        row[GAP.name] = cur["open"] / prev["close"] - 1.0
        row["up_close"] = int(cur["close"] > prev["close"])
        row["up_body"] = int(cur["close"] > cur["open"])
        row["up_gap"] = int(cur["open"] > prev["close"])
        rows.append(row)
    return rows


def _fit_logit(X: List[List[float]], y: List[int], iters: int = 400, lr: float = 0.5, l2: float = 1e-2):
    import numpy as np

    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    mu, sd = X.mean(axis=0), X.std(axis=0)
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    w = np.zeros(Z.shape[1])
    b = 0.0
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-(Z @ w + b)))
        g = p - y
        w -= lr * (Z.T @ g / len(y) + l2 * w)
        b -= lr * g.mean()
    return mu, sd, w, b




# ── 운영 예측 ─────────────────────────────────────────────────────────

UP_THRESHOLD = 0.6
DOWN_THRESHOLD = 0.4


def build_forecast_features(us: Dict[str, Sequence[dict]], prev_date: str, date: str) -> Dict[str, Optional[float]]:
    """오늘(date) 장 시작 전에 확정된 미국 세션의 직전 한국 거래일(prev_date) 대비 변화."""
    return {name: asof_return(series, prev_date, date) for name, series in us.items()}


TRACK_WINDOW = 20
SIGNAL_POLICY_VERSION = 2


def actual_changes(rows: Sequence[dict], before: str) -> Dict[str, float]:
    """일봉 → {날짜: 종가/전일종가-1}, before 미만 날짜만.

    장중 조회 시 오늘 일봉의 '종가'는 현재가라 확정값이 아니므로 오늘(before)은 제외한다.
    """
    return {rows[i]["date"]: rows[i]["close"] / rows[i - 1]["close"] - 1.0
            for i in range(1, len(rows)) if rows[i]["date"] < before}


def actual_body_changes(rows: Sequence[dict], before: str) -> Dict[str, float]:
    """일봉 → {날짜: 종가/시가-1}, before 미만 날짜만."""
    return {row["date"]: row["close"] / row["open"] - 1.0
            for row in rows if row["date"] < before and row.get("open")}


def _is_hit(probability: float, actual_change: float) -> bool:
    return (probability > 0.5) == (actual_change > 0)


def _is_body_hit(probability: float, actual_change: float) -> bool:
    return actual_change != 0 and _is_hit(probability, actual_change)


def describe(probability: float) -> str:
    """우세한 쪽 기준 표기 — '7%' 를 '7% 하락'으로 오해하지 않도록 '▼ 하락 마감 93%' 로 쓴다."""
    if probability >= 0.5:
        return f"▲ 상승 마감 {probability * 100:.0f}%"
    return f"▼ 하락 마감 {(1 - probability) * 100:.0f}%"


def describe_body(probability: float) -> str:
    if probability >= 0.5:
        return f"양봉 {probability * 100:.0f}%"
    return f"음봉 {(1 - probability) * 100:.0f}%"


def _is_confident(probability: float) -> bool:
    """장전 알림의 '우세' 구간. 중립(판단 보류)은 신호로 집계하지 않는다."""
    return probability >= UP_THRESHOLD or probability <= DOWN_THRESHOLD


def _arrow(probability: float) -> str:
    return f"{'▲' if probability >= 0.5 else '▼'} {max(probability, 1 - probability) * 100:.0f}%"


def _body_name(change: float) -> str:
    return "양봉" if change > 0 else "음봉" if change < 0 else "도지"


def _body_signal(code: str, probability: float) -> bool:
    # 지수 양음봉은 장기 표본외 검증에서 기준선보다 나빴다. 하이닉스는 양봉 우세만 신호로 쓴다 —
    # 음봉 우세는 '항상 음봉' 기준선과 적중률이 같아(2021-11~2026-12 표본외 444회, 59.5% vs 59.5%)
    # 정보가 없고, 양봉 우세는 기준선 30% 대비 70%(43회)였다.
    return code == "000660" and probability >= UP_THRESHOLD


def _body_outlook(probability: float, code: str) -> str:
    return "양봉 우세" if _body_signal(code, probability) else "판단 보류"


def _is_body_signal_record(entry: dict) -> bool:
    """기록된 양음봉 예측이 현재 기준의 신호인지. 정책 변경 전 음봉 신호 기록은 참고로 돌린다."""
    return (entry.get("body_signal") is True
            and (entry.get("body_probability") or 0.0) >= UP_THRESHOLD)


def body_calibration(rows: Sequence[dict], names: List[str], probability: float, *,
                     min_train: int = 250, refit_every: int = 5, band: float = 0.05) -> Dict[str, int]:
    """오늘 양봉 확률과 비슷했던 과거 양봉 신호일의 표본외 적중 수.

    확장 윈도우 walk-forward 로 각 날을 그 이전 데이터만으로 학습해 양봉 확률을 낸다
    (재학습 `refit_every` 일 주기 — 운영은 매일이라 근사치). 그중 양봉 신호(≥UP)이면서
    오늘 확률 ±band 인 날의 실제 양봉 비율을 센다. 알림에서 '원래 몇 % 틀리는 신호인지'를
    보여주기 위함이다.
    """
    n = hits = 0
    model = None
    for i in range(min_train, len(rows)):
        if model is None or (i - min_train) % refit_every == 0:
            model = _fit_logit([[r[k] for k in names] for r in rows[:i]],
                               [r["up_body"] for r in rows[:i]])
        mu, sd, w, b = model
        z = sum(w[j] * (rows[i][k] - mu[j]) / sd[j] for j, k in enumerate(names)) + b
        p = 1.0 / (1.0 + math.exp(-z))
        if p >= UP_THRESHOLD and abs(p - probability) <= band:
            n += 1
            hits += int(rows[i]["up_body"] == 1)
    return {"n": n, "hits": hits}


def _calibration_text(calibration: Optional[dict]) -> str:
    if not calibration or not calibration.get("n"):
        return ""
    rate = calibration["hits"] / calibration["n"] * 100
    return f"과거 유사 {calibration['n']}회 중 {rate:.0f}% 적중"


def _summarize_metric(
    history: Dict[str, dict],
    code: str,
    *,
    probability_key: str,
    actual_key: str,
    window: Optional[int],
    hit_fn=_is_hit,
) -> Dict[str, int]:
    records = [
        history[d][code] for d in sorted(history, reverse=True)
        if code in history[d]
        and history[d][code].get(probability_key) is not None
        and history[d][code].get(actual_key) is not None
    ][:window]
    confident = [
        r for r in records
        if r[probability_key] >= UP_THRESHOLD or r[probability_key] <= DOWN_THRESHOLD
    ]
    return {
        "n": len(records),
        "hits": sum(hit_fn(r[probability_key], r[actual_key]) for r in records),
        "confident_n": len(confident),
        "confident_hits": sum(hit_fn(r[probability_key], r[actual_key]) for r in confident),
    }


def summarize_track(history: Dict[str, dict], code: str,
                    window: Optional[int] = TRACK_WINDOW) -> Dict[str, int]:
    """실제 종가가 확정된 최근 window 일(None 이면 전체)의 적중 수 (확신 = 확률 ≥UP 또는 ≤DOWN 인 날)."""
    return _summarize_metric(
        history, code, probability_key="probability", actual_key="actual_change",
        window=window,
    )


def summarize_body_track(history: Dict[str, dict], code: str,
                         window: Optional[int] = TRACK_WINDOW) -> Dict[str, int]:
    """실제 양·음봉이 확정된 최근 window 일의 별도 적중 수."""
    return _summarize_metric(
        history, code, probability_key="body_probability", actual_key="actual_body_change",
        window=window, hit_fn=_is_body_hit,
    )


def summarize_policy_track(history: Dict[str, dict], code: str, *, body: bool,
                           window: Optional[int] = TRACK_WINDOW) -> Dict[str, int]:
    """새 기준으로 실제 기록된 방향 신호만 집계한다. 이전 기록은 소급하지 않는다."""
    eligible = {
        day: {code: record[code]} for day, record in history.items()
        if code in record and record[code].get("signal_policy_version") == SIGNAL_POLICY_VERSION
        and (_is_body_signal_record(record[code]) if body
             else _is_confident(record[code].get("probability", 0.5)))
    }
    return (summarize_body_track(eligible, code, window) if body
            else summarize_track(eligible, code, window))


def summarize_reference_body_track(history: Dict[str, dict], code: str,
                                   window: Optional[int] = TRACK_WINDOW) -> Dict[str, int]:
    """현재 기준에서 신호로 채택하지 않은 양음봉 예측의 참고 성적."""
    eligible = {
        day: {code: record[code]} for day, record in history.items()
        if code in record and record[code].get("signal_policy_version") == SIGNAL_POLICY_VERSION
        and not _is_body_signal_record(record[code])
    }
    return summarize_body_track(eligible, code, window)


def _describe_error(exc: Exception) -> str:
    """httpx.ReadTimeout 처럼 메시지가 빈 예외는 타입 이름이라도 남긴다."""
    return str(exc) or type(exc).__name__


def _outlook(probability: float) -> str:
    if probability >= UP_THRESHOLD:
        return "상승 우세"
    if probability <= DOWN_THRESHOLD:
        return "하락 우세"
    return "중립"


class DailyHistoryFetcher:
    """국내 지수(네이버 fchart)·해외 지표(Yahoo chart) 일봉 수집기."""

    _NAVER_URL = "https://fchart.stock.naver.com/sise.nhn"
    _YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    _HEADERS = {"User-Agent": "Mozilla/5.0"}

    def __init__(self, timeout_sec: float = 15.0, yahoo_range: str = "7y"):
        self._timeout_sec = timeout_sec
        self._yahoo_range = yahoo_range

    async def fetch_kr_index(self, symbol: str, count: int) -> List[dict]:
        if symbol == "000660":
            async with httpx.AsyncClient(timeout=self._timeout_sec, headers=self._HEADERS) as client:
                resp = await client.get(
                    self._YAHOO_URL.format(symbol="000660.KS"),
                    params={"range": self._yahoo_range, "interval": "1d"},
                )
                resp.raise_for_status()
                return parse_yahoo_chart(resp.text, include_open=True)[-count:]
        async with httpx.AsyncClient(timeout=self._timeout_sec, headers=self._HEADERS) as client:
            resp = await client.get(
                self._NAVER_URL,
                params={"symbol": symbol, "timeframe": "day", "count": count, "requestType": 0},
            )
            resp.raise_for_status()
            return parse_naver_fchart(resp.content.decode("euc-kr", errors="replace"))

    async def fetch_us(self, symbol: str) -> List[dict]:
        async with httpx.AsyncClient(timeout=self._timeout_sec, headers=self._HEADERS) as client:
            resp = await client.get(
                self._YAHOO_URL.format(symbol=symbol),
                params={"range": self._yahoo_range, "interval": "1d"},
            )
            resp.raise_for_status()
            return parse_yahoo_chart(resp.text)


class PremarketDirectionService:
    """장전 1회 양·음봉과 전일 대비 종가 방향 확률을 각각 계산·보관·알림한다."""

    def __init__(
        self,
        *,
        fetcher,
        market_clock,
        notification_service=None,
        logger: Optional[logging.Logger] = None,
        history_count: int = 1500,
        min_train_days: int = 250,
        history_path: Union[str, Path, None] = None,
        market_calendar_service=None,
    ):
        self._fetcher = fetcher
        self._clock = market_clock
        self._notification_service = notification_service
        self._logger = logger or logging.getLogger(__name__)
        self._history_count = history_count
        self._min_train_days = min_train_days
        self._market_calendar_service = market_calendar_service
        self._us_calendar = USMarketCalendarService(market_clock=None)
        # None 이면 적중 기록을 남기지 않는다(테스트·스크립트용). 운영 조립은 경로를 넘긴다.
        self._history_path = Path(history_path) if history_path is not None else None
        self._latest: Optional[dict] = None

    def get_latest(self) -> Optional[dict]:
        return self._latest

    async def get_or_compute(self) -> dict:
        """오늘 성공 결과가 없으면 알림 없이 계산한다 (장전 태스크를 놓친 날의 웹 조회용)."""
        today = self._clock.get_current_kst_time().strftime("%Y-%m-%d")
        if not await self._is_korean_business_day(today):
            return self._closed_day_result(today)
        latest = self._latest
        if latest is not None and latest.get("date") == today and latest.get("ok"):
            return self._latest
        return await self.refresh(notify=False)

    async def refresh(self, notify: bool = True) -> dict:
        today = self._clock.get_current_kst_time().strftime("%Y-%m-%d")
        try:
            result = (await self._compute(today) if await self._is_korean_business_day(today)
                      else self._closed_day_result(today))
        except Exception as exc:
            result = {"ok": False, "date": today, "error": _describe_error(exc)}
            self._logger.warning("장전 양음봉·종가 방향 예측 실패: %s", result["error"])
        self._latest = result
        if notify and result["ok"] and not result.get("skipped") and self._notification_service is not None:
            await self._notify(result)
        return result

    async def _is_korean_business_day(self, today: str) -> bool:
        if self._market_calendar_service is not None:
            return await self._market_calendar_service.is_business_day(today.replace("-", ""))
        return date.fromisoformat(today).weekday() < 5

    @staticmethod
    def _closed_day_result(today: str) -> dict:
        return {"ok": True, "date": today, "skipped": "non_business_day",
                "message": "국내 휴장일에는 예측하지 않습니다.", "targets": []}

    async def _compute(self, today: str) -> dict:
        expected_base_date = await self._previous_korean_trading_date(today)
        specs = list(dict.fromkeys(f for t in TARGETS for f in t.features))
        us = {f.name: await self._fetcher.fetch_us(f.symbol) for f in specs}
        empty = [f.name for f in specs if not us[f.name]]
        if empty:
            raise ValueError(f"시세 수신 실패: {', '.join(empty)}")

        targets, feats, base_date, actuals, body_actuals = [], {}, None, {}, {}
        for target in TARGETS:
            rows = await self._fetcher.fetch_kr_index(target.code, self._history_count)
            kr = [r for r in rows if r["date"] < today]
            if not kr:
                raise ValueError(f"시세 수신 실패: {target.code}")
            if base_date is None:
                base_date = kr[-1]["date"]
                if expected_base_date is not None and base_date != expected_base_date:
                    raise ValueError(
                        f"국내 직전 거래일 종가 미갱신: {base_date} != {expected_base_date}"
                    )
                expected_us_date = self._latest_us_session(base_date, today)
                if expected_us_date is None:
                    return {
                        "ok": True, "date": today, "skipped": "no_new_us_session",
                        "message": "미국장 신규 종가가 없어 장전 예측을 보류합니다.", "targets": [],
                    }
                if not any(row["date"] == expected_us_date for row in us["spx"]):
                    raise ValueError(f"미국장 종가 미갱신: S&P500 {expected_us_date}")
            elif kr[-1]["date"] != base_date:
                raise ValueError(
                    f"국내 종가 기준일 불일치: {target.code} {kr[-1]['date']} != {base_date}"
                )
            names = [f.name for f in target.features]
            prediction, target_feats = self._predict(kr, {n: us[n] for n in names}, names, today,
                                                     target.code)
            if prediction["body_signal"]:
                body_rows = [r for r in build_dataset(kr, {n: us[n] for n in names})
                             if all(r.get(n) is not None for n in names)]
                # walk-forward 재학습이 수 초 걸려 이벤트 루프를 막지 않게 스레드에서 돈다.
                prediction["body_calibration"] = await asyncio.to_thread(
                    body_calibration, body_rows, names, prediction["body_probability"])
            targets.append({"code": target.code, "name": target.name, **prediction})
            feats.update(target_feats)
            actuals[target.code] = actual_changes(rows, before=today)
            body_actuals[target.code] = actual_body_changes(rows, before=today)
        self._track(today, targets, actuals, body_actuals)
        return {
            "ok": True,
            "date": today,
            "base_date": base_date,
            "targets": targets,
            "features": [{"name": f.name, "label": f.label, "value": feats[f.name]} for f in specs],
        }

    async def _previous_korean_trading_date(self, today: str) -> Optional[str]:
        if self._market_calendar_service is None:
            return None
        day = date.fromisoformat(today) - timedelta(days=1)
        for _ in range(14):
            if await self._market_calendar_service.is_business_day(day.strftime("%Y%m%d")):
                return day.isoformat()
            day -= timedelta(days=1)
        raise ValueError("국내 직전 거래일 확인 실패")

    def _latest_us_session(self, base_date: str, today: str) -> Optional[str]:
        day = date.fromisoformat(base_date)
        end = date.fromisoformat(today)
        latest = None
        while day < end:
            if self._us_calendar.is_trading_day(day.strftime("%Y%m%d")):
                latest = day.isoformat()
            day += timedelta(days=1)
        return latest

    def _track(
        self,
        today: str,
        targets: List[dict],
        actuals: Dict[str, Dict[str, float]],
        body_actuals: Dict[str, Dict[str, float]],
    ) -> None:
        """오늘 두 예측을 기록하고 지난 예측의 실제 결과와 별도 적중 요약을 붙인다."""
        history = self._load_history()
        for date, record in history.items():
            for code, entry in record.items():
                if (entry.get("actual_change") is None or code == "000660") and date in actuals.get(code, {}):
                    entry["actual_change"] = actuals[code][date]
                if (entry.get("body_probability") is not None
                        and (entry.get("actual_body_change") is None or code == "000660")
                        and date in body_actuals.get(code, {})):
                    entry["actual_body_change"] = body_actuals[code][date]
        today_record = history.setdefault(today, {})
        for t in targets:
            entry = today_record.get(t["code"])
            if entry is None:
                today_record[t["code"]] = {
                    "actual_change": None, "actual_body_change": None,
                    "probability": t["probability"], "body_probability": t["body_probability"],
                    "body_signal": t["body_signal"],
                    "signal_policy_version": SIGNAL_POLICY_VERSION,
                    **({"body_calibration": t["body_calibration"]}
                       if t.get("body_calibration") else {}),
                }
            else:
                # 같은 날 재조회로 최초 장전 예측이나 적용 기준을 바꾸지 않는다.
                t["probability"] = entry["probability"]
                t["body_probability"] = entry.get("body_probability", t["body_probability"])
                t["outlook"] = _outlook(t["probability"])
                t["body_signal"] = (entry.get("signal_policy_version") == SIGNAL_POLICY_VERSION
                                    and _is_body_signal_record(entry))
                t.pop("body_calibration", None)
                if t["body_signal"] and entry.get("body_calibration"):
                    t["body_calibration"] = entry["body_calibration"]
                t["body_outlook"] = (_body_outlook(t["body_probability"], t["code"])
                                     if t["body_signal"] else "판단 보류")
        self._save_history(history)

        for t in targets:
            t["track"] = summarize_policy_track(history, t["code"], body=False)
            t["body_track"] = summarize_policy_track(history, t["code"], body=True)
            past = [d for d in sorted(history, reverse=True)
                    if d < today
                    and history[d].get(t["code"], {}).get("signal_policy_version") == SIGNAL_POLICY_VERSION
                    and history[d][t["code"]].get("actual_change") is not None]
            t["previous"] = ({"date": past[0], **history[past[0]][t["code"]],
                              "body_signal": _is_body_signal_record(history[past[0]][t["code"]])}
                             if past else None)

    def _load_history(self) -> Dict[str, dict]:
        if self._history_path is None or not self._history_path.exists():
            return {}
        try:
            data = json.loads(self._history_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self._logger.warning("장전 방향 예측 기록 로드 실패 (%s): %s", self._history_path, exc)
            return {}
        return data if isinstance(data, dict) else {}

    def _save_history(self, history: Dict[str, dict]) -> None:
        if self._history_path is None:
            return
        try:
            self._history_path.parent.mkdir(parents=True, exist_ok=True)
            self._history_path.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as exc:
            self._logger.warning("장전 방향 예측 기록 저장 실패 (%s): %s", self._history_path, exc)

    def _predict(self, kr: List[dict], us: Dict[str, List[dict]], names: List[str], today: str,
                 code: str):
        train = [r for r in build_dataset(kr, us) if all(r.get(n) is not None for n in names)]
        if len(train) < self._min_train_days:
            raise ValueError(f"학습 데이터 부족: {len(train)}일 < {self._min_train_days}일")
        feats = build_forecast_features(us, prev_date=kr[-1]["date"], date=today)
        missing = [n for n in names if feats.get(n) is None]
        if missing:
            raise ValueError(f"오늘 지표 누락: {', '.join(missing)}")

        def predict(label: str) -> float:
            mu, sd, w, b = _fit_logit(
                [[r[n] for n in names] for r in train], [r[label] for r in train],
            )
            z = [(feats[n] - mu[i]) / sd[i] for i, n in enumerate(names)]
            return 1.0 / (1.0 + math.exp(-(sum(w[i] * z[i] for i in range(len(names))) + b)))

        probability = predict("up_close")
        body_probability = predict("up_body")
        prediction = {
            "probability": probability,
            "outlook": _outlook(probability),
            "body_probability": body_probability,
            "body_outlook": _body_outlook(body_probability, code),
            "body_signal": _body_signal(code, body_probability),
            "train_days": len(train),
        }
        return prediction, feats

    async def report_close(self, date: str, notify: bool = True) -> dict:
        """장 마감 후: date 의 예측을 확정 종가로 채점하고 결과·누적 성적을 알린다."""
        try:
            result = await self._score_close(date)
        except Exception as exc:
            error = _describe_error(exc)
            self._logger.warning("장마감 종가 예측 채점 실패 (%s): %s", date, error)
            return {"ok": False, "date": date, "error": error}
        if (notify and any(t.get("current_policy") for t in result.get("targets", []))
                and self._notification_service is not None):
            await self._notify_result(result)
        return result

    async def _score_close(self, date: str) -> dict:
        history = self._load_history()
        record = history.get(date)
        if not record:
            return {"ok": True, "date": date, "skipped": "no_prediction"}
        # 장 마감 후라 date 당일 종가도 확정값이다 — 다음 날 미만까지 채운다.
        until = (datetime.strptime(date, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        names = {t.code: t.name for t in TARGETS}
        pending = []
        for code, entry in record.items():
            rows = await self._fetcher.fetch_kr_index(code, 30)
            actual = actual_changes(rows, before=until)
            body_actual = actual_body_changes(rows, before=until)
            for d, rec in history.items():
                if code in rec and (rec[code].get("actual_change") is None or code == "000660") and d in actual:
                    rec[code]["actual_change"] = actual[d]
                if (code in rec and rec[code].get("body_probability") is not None
                        and (rec[code].get("actual_body_change") is None or code == "000660")
                        and d in body_actual):
                    rec[code]["actual_body_change"] = body_actual[d]
            if entry.get("actual_change") is None:
                pending.append(code)
            if entry.get("body_probability") is not None and entry.get("actual_body_change") is None:
                pending.append(code)
        self._save_history(history)
        if pending:
            raise ValueError(f"확정 종가 미수신: {', '.join(dict.fromkeys(pending))}")
        targets = []
        for code, entry in record.items():
            direction_hit = _is_hit(entry["probability"], entry["actual_change"])
            current_policy = entry.get("signal_policy_version") == SIGNAL_POLICY_VERSION
            direction_signal = current_policy and _is_confident(entry["probability"])
            target = {
                "code": code,
                "name": names.get(code, code),
                "probability": entry["probability"],
                "actual_change": entry["actual_change"],
                "hit": direction_hit,  # 기존 소비자 호환
                "direction_hit": direction_hit,
                "direction_signal": direction_signal,
                "current_policy": current_policy,
                "track": summarize_policy_track(history, code, body=False),
                "total": summarize_policy_track(history, code, body=False, window=None),
            }
            if entry.get("body_probability") is not None:
                body_hit = _is_body_hit(entry["body_probability"], entry["actual_body_change"])
                body_signal = current_policy and _is_body_signal_record(entry)
                target.update({
                    **({"body_calibration": entry["body_calibration"]}
                       if body_signal and entry.get("body_calibration") else {}),
                    "body_probability": entry["body_probability"],
                    "actual_body_change": entry["actual_body_change"],
                    "body_hit": body_hit,
                    "body_signal": body_signal,
                    "body_track": summarize_policy_track(history, code, body=True),
                    "body_total": summarize_policy_track(history, code, body=True, window=None),
                    "body_reference_total": summarize_reference_body_track(history, code, window=None),
                    "score": {"hits": int(direction_hit and direction_signal) + int(body_hit and body_signal),
                              "total": int(direction_signal) + int(body_signal)},
                })
            else:
                target["score"] = {"hits": int(direction_hit and direction_signal),
                                   "total": int(direction_signal)}
            targets.append(target)
        return {"ok": True, "date": date, "targets": targets}

    async def _notify_result(self, result: dict) -> None:
        direction_targets = [t for t in result["targets"] if t["direction_signal"]]
        direction_hits = sum(t["direction_hit"] for t in direction_targets)
        body_targets = [t for t in result["targets"] if t.get("body_signal")]
        body_hits = sum(t["body_hit"] for t in body_targets)
        reference_bodies = [t for t in result["targets"]
                            if "body_probability" in t and not t.get("body_signal")]
        reference_hits = sum(t["body_hit"] for t in reference_bodies)
        summary = f"전일 대비 {direction_hits}/{len(direction_targets)} 적중"
        if body_targets:
            summary += f" · 양음봉 신호 {body_hits}/{len(body_targets)} 적중"
        if reference_bodies:
            summary += f" · 양음봉 참고 {reference_hits}/{len(reference_bodies)}"
        lines = [f"🎯 {summary}"]
        for t in result["targets"]:
            # 웹 알림은 '✅ 적중'/'❌ 실패' 로 시작하는 줄에 색을 입힌다.
            mark = ("✅ 적중" if t["direction_hit"] else "❌ 실패") if t["direction_signal"] else "➖ 중립"
            lines.append(f"{mark} | {t['name']} 전일 대비 {_arrow(t['probability'])} → {t['actual_change'] * 100:+.2f}%")
        for t in body_targets:
            lines.append(
                f"{'✅ 적중' if t['body_hit'] else '❌ 실패'} | {t['name']} 양음봉 "
                f"{describe_body(t['body_probability'])} → "
                f"{_body_name(t['actual_body_change'])}({t['actual_body_change'] * 100:+.2f}%)"
                + (f" · {_calibration_text(t.get('body_calibration'))}"
                   if _calibration_text(t.get("body_calibration")) else "")
            )
        if reference_bodies:
            lines.append(f"🕯 양음봉 참고 {reference_hits}/{len(reference_bodies)}: " + " · ".join(
                f"{t['name']} {'✅' if t['body_hit'] else '❌'}" for t in reference_bodies
            ))
        def cumulative(key: str) -> str:
            return " · ".join(
                f"{t['name']} {t[key]['hits']}/{t[key]['n']}"
                for t in result["targets"] if t.get(key, {}).get("n")
            )

        lines.append("📈 누적 전일 대비 신호: " + cumulative("total"))
        if any(t.get("body_total", {}).get("n") for t in result["targets"]):
            lines.append("📈 누적 양음봉 신호: " + cumulative("body_total"))
        if any(t.get("body_reference_total", {}).get("n") for t in result["targets"]):
            lines.append("📈 누적 양음봉 참고: " + cumulative("body_reference_total"))
        lines.append("※ 중립(40~60%)은 집계 제외 · 양음봉은 당일 시가, 전일 대비는 전일 종가 기준")
        await self._notification_service.emit(
            category=NotificationCategory.STRATEGY,
            level=NotificationLevel.INFO,
            title=f"🎯 장마감 예측 결과 ({result['date']}) — {summary}",
            message="\n".join(lines),
            metadata={
                "force_external": True,
                "event": "premarket_direction_result",
                "hits": {
                    t["code"]: {
                        "body": t.get("body_hit") if t.get("body_signal") else None,
                        "direction": t["direction_hit"] if t["direction_signal"] else None,
                    } for t in result["targets"]
                },
            },
        )

    async def _notify(self, result: dict) -> None:
        lines = [f"📅 오늘 예측 ({result['base_date']} 종가 대비)"]
        for t in result["targets"]:
            body = ""
            if t.get("body_signal"):
                calib = _calibration_text(t.get("body_calibration"))
                body = f" | {describe_body(t['body_probability'])}" + (f" ({calib})" if calib else "")
            lines.append(f"• {t['name']} {describe(t['probability']).replace(' 마감', '')} · {t['outlook']}{body}")
        if not any(t.get("body_signal") for t in result["targets"]):
            lines.append("• 양음봉: 신호 없음 (판단 보류)")
        if result["features"]:
            lines.append("🌙 밤사이 " + " · ".join(
                f"{_SHORT_FEATURE_LABELS.get(f.get('name'), f['label'])} {f['value'] * 100:+.2f}%"
                for f in result["features"]
            ))
        previous = [t for t in result["targets"] if t.get("previous")]
        if previous:
            signals = [t["previous"] for t in previous if _is_confident(t["previous"]["probability"])]
            hits = sum(_is_hit(p["probability"], p["actual_change"]) for p in signals)
            lines.append(f"\n📋 전 거래일({previous[0]['previous']['date']}) 전일 대비 {hits}/{len(signals)} 적중")
            for t in previous:
                past = t["previous"]
                mark = (("✅" if _is_hit(past["probability"], past["actual_change"]) else "❌")
                        if _is_confident(past["probability"]) else "· 중립")
                line = f"• {t['name']} {_arrow(past['probability'])} → {past['actual_change'] * 100:+.2f}% {mark}"
                if _is_body_signal_record(past) and past.get("actual_body_change") is not None:
                    line += (f" | {describe_body(past['body_probability'])} → {_body_name(past['actual_body_change'])} "
                             f"{'✅' if _is_body_hit(past['body_probability'], past['actual_body_change']) else '❌'}")
                lines.append(line)
        tracked = [t for t in result["targets"] if t.get("track", {}).get("n") or t.get("body_track", {}).get("n")]
        if tracked:
            parts = []
            for t in tracked:
                body = t.get("body_track", {"hits": 0, "n": 0})
                part = f"{t['name']} {t['track']['hits']}/{t['track']['n']}"
                if body["n"]:
                    part += f"(양음봉 신호 {body['hits']}/{body['n']})"
                parts.append(part)
            sample_count = min(n for t in tracked
                               for n in (t.get("track", {}).get("n", 0),
                                         t.get("body_track", {}).get("n", 0)) if n)
            note = " · 표본 부족" if sample_count < TRACK_WINDOW else ""
            lines.append(f"📈 최근 {TRACK_WINDOW}회 전일 대비 신호 적중: " + " · ".join(parts) + note)
        else:
            lines.append("📈 적중 기록 쌓는 중")
        lines.append("※ 확률은 모델 추정치. 양음봉(종가>시가)은 하이닉스 양봉 우세 구간만 표시")
        message = "\n".join(lines)
        await self._notification_service.emit(
            category=NotificationCategory.STRATEGY,
            level=NotificationLevel.INFO,
            title="장전 양음봉·종가 방향 예측",
            message=message,
            metadata={
                # 기본 route_levels 는 STRATEGY/info 를 외부로 보내지 않는다 — 마켓타이밍 알림처럼 강제 전송.
                "force_external": True,
                "event": "premarket_direction_forecast",
                "targets": {t["code"]: round(t["probability"], 4) for t in result["targets"]},
            },
        )
