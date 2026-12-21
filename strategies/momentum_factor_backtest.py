"""12-1 모멘텀 팩터 월간 리밸런싱 백테스트 (독립 일봉 백테스트).

단기 돌파 전략들이 왕복비용(국내 약 0.3%)을 넘지 못하는 문제를 피하려고 회전율이 낮은
팩터 포트폴리오를 검증한다. 운영 전략이 아니라 연구용 엔진이며 주문 경로와 무관하다.

규칙
- 신호일: 매월 마지막 거래일 종가 기준. 모멘텀 = close[t-skip] / close[t-lookback] - 1
  (종목 자신의 거래일 기준. 직전 skip 거래일의 단기 반전 구간은 제외한다).
- 자격: 신호일에 거래됐고, lookback+1 거래일 이상 이력, 최근 window 일 평균 거래대금 하한,
  신호일 종가 하한을 모두 충족.
- 체결: 신호 다음 거래일 종가(룩어헤드 없음). 상위 top_n 을 동일 비중으로 맞춘다.
  매도 먼저, 매수는 남은 현금 안에서 비례 축소한다. 소수 주식을 허용한다.
- 비용: 매수/매도 각각 금액 대비 % (수수료·거래세·슬리피지를 합친 값).
- 상장폐지: 보유 종목의 데이터가 끝나면 다음 거래일에 마지막 종가로 매도 처리하고 건수를 센다.
  실제 상폐는 정리매매에서 더 낮은 가격일 수 있어 이 처리는 낙관적이다.
- 벤치마크: 같은 날 자격을 갖춘 전 종목 동일가중, 비용 없음 — "선별이 가치를 더했는가"를 본다.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence


@dataclass(frozen=True)
class MomentumFactorConfig:
    lookback_days: int = 252
    skip_days: int = 21
    top_n: int = 20
    min_avg_trading_value: float = 1_000_000_000  # 최근 window 일 평균 거래대금(원)
    trading_value_window: int = 20
    min_price: float = 1_000
    buy_cost_pct: float = 0.05   # 수수료 + 슬리피지
    sell_cost_pct: float = 0.25  # 수수료 + 거래세 + 슬리피지
    initial_capital: float = 100_000_000


class _Series:
    def __init__(self, rows: Sequence[Mapping[str, Any]]):
        ordered = sorted(
            (r for r in rows if r.get("close") not in (None, "") and float(r["close"]) > 0),
            key=lambda r: str(r["date"]),
        )
        self.dates: List[str] = [str(r["date"]) for r in ordered]
        self.closes: List[float] = [float(r["close"]) for r in ordered]
        self.volumes: List[float] = [float(r.get("volume") or 0) for r in ordered]
        self.index = {d: i for i, d in enumerate(self.dates)}

    @property
    def last_date(self) -> str:
        return self.dates[-1]

    def close_on_or_before(self, day: str) -> Optional[float]:
        i = bisect_right(self.dates, day) - 1
        return self.closes[i] if i >= 0 else None


class MomentumFactorBacktest:
    def __init__(self, config: Optional[MomentumFactorConfig] = None):
        self.config = config or MomentumFactorConfig()

    # ── 공개 API ─────────────────────────────────────────────
    def run(
        self,
        bars: Mapping[str, Sequence[Mapping[str, Any]]],
        start: Optional[str] = None,
        end: Optional[str] = None,
    ) -> Dict[str, Any]:
        series = {code: _Series(rows) for code, rows in bars.items()}
        series = {code: s for code, s in series.items() if s.dates}
        calendar = sorted({d for s in series.values() for d in s.dates})
        calendar = [d for d in calendar if (start is None or d >= start) and (end is None or d <= end)]

        schedule = []  # (signal_date, exec_date, ranked eligible codes)
        for i in range(len(calendar) - 1):
            day, nxt = calendar[i], calendar[i + 1]
            if day[:7] != nxt[:7]:
                schedule.append((day, nxt, self._rank(series, day)))

        cfg = self.config
        strategy = self._simulate(
            series, calendar, [(s, e, ranked[: cfg.top_n]) for s, e, ranked in schedule],
            cfg.buy_cost_pct, cfg.sell_cost_pct,
        )
        benchmark = self._simulate(
            series, calendar, [(s, e, sorted(ranked)) for s, e, ranked in schedule], 0.0, 0.0,
        )
        return {
            "config": asdict(cfg),
            "strategy": strategy["stats"],
            "benchmark": benchmark["stats"],
            "rebalances": strategy["rebalances"],
            "equity_curve": strategy["curve"],
            "benchmark_curve": benchmark["curve"],
        }

    # ── 신호 ────────────────────────────────────────────────
    def _rank(self, series: Mapping[str, _Series], day: str) -> List[str]:
        cfg = self.config
        scored = []
        for code, s in series.items():
            i = s.index.get(day)
            if i is None or i < cfg.lookback_days or i < cfg.trading_value_window - 1:
                continue
            if s.closes[i] < cfg.min_price:
                continue
            lo = i - cfg.trading_value_window + 1
            avg_value = sum(c * v for c, v in zip(s.closes[lo:i + 1], s.volumes[lo:i + 1])) / cfg.trading_value_window
            if avg_value < cfg.min_avg_trading_value:
                continue
            momentum = s.closes[i - cfg.skip_days] / s.closes[i - cfg.lookback_days] - 1
            scored.append((-momentum, code))
        return [code for _, code in sorted(scored)]

    # ── 체결/장부 ────────────────────────────────────────────
    def _simulate(self, series, calendar, schedule, buy_cost_pct, sell_cost_pct) -> Dict[str, Any]:
        buy_cost, sell_cost = buy_cost_pct / 100.0, sell_cost_pct / 100.0
        exec_plan = {exec_date: (signal_date, targets) for signal_date, exec_date, targets in schedule}
        cash = float(self.config.initial_capital)
        shares: Dict[str, float] = {}
        curve, rebalances = [], []
        delisted = 0
        holding_counts: List[int] = []

        for day in calendar:
            # 데이터가 끝난 보유 종목 → 마지막 종가로 정리
            for code in [c for c in shares if series[c].last_date < day]:
                cash += shares.pop(code) * series[code].closes[-1] * (1 - sell_cost)
                delisted += 1

            if day in exec_plan:
                signal_date, targets = exec_plan[day]
                targets = [c for c in targets if day in series[c].index]
                prices = {c: series[c].closes[series[c].index[day]] for c in set(targets) | set(shares)
                          if day in series[c].index}
                equity = cash + sum(q * self._price(series, c, day) for c, q in shares.items())
                target_value = equity / len(targets) if targets else 0.0

                for code in list(shares):  # 매도 먼저
                    current = shares[code] * self._price(series, code, day)
                    goal = target_value if code in targets else 0.0
                    if current > goal and code in prices:
                        sell_qty = (current - goal) / prices[code]
                        cash += sell_qty * prices[code] * (1 - sell_cost)
                        shares[code] -= sell_qty
                        if shares[code] <= 1e-12:
                            del shares[code]

                wants = {}
                for code in targets:
                    gap = target_value - shares.get(code, 0.0) * prices[code]
                    if gap > 0:
                        wants[code] = gap
                need = sum(wants.values()) * (1 + buy_cost)
                scale = min(1.0, cash / need) if need > 0 else 0.0
                bought = 0.0
                for code, gap in wants.items():
                    value = gap * scale
                    shares[code] = shares.get(code, 0.0) + value / prices[code]
                    cash -= value * (1 + buy_cost)
                    bought += value
                rebalances.append({
                    "signal_date": signal_date,
                    "exec_date": day,
                    "holdings": sorted(targets),
                    "turnover_pct": bought / equity * 100 if equity > 0 else 0.0,
                })
                holding_counts.append(len(targets))

            equity = cash + sum(q * self._price(series, c, day) for c, q in shares.items())
            curve.append({"date": day, "equity": equity})

        stats = compute_metrics([r["date"] for r in curve], [r["equity"] for r in curve])
        stats.update({
            "rebalances": len(rebalances),
            "avg_turnover_pct": _mean([r["turnover_pct"] for r in rebalances]),
            "avg_holdings": _mean(holding_counts),
            "delisted_exits": delisted,
        })
        return {"stats": stats, "rebalances": rebalances, "curve": curve}

    @staticmethod
    def _price(series, code: str, day: str) -> float:
        price = series[code].close_on_or_before(day)
        return price if price is not None else 0.0


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def compute_metrics(dates: Sequence[str], equity: Sequence[float]) -> Dict[str, Any]:
    """일별 평가금 곡선 → 총수익률·CAGR·MDD·변동성·샤프·연도별 수익률(%)."""
    if not equity or equity[0] <= 0:
        return {"total_return_pct": 0.0, "cagr_pct": 0.0, "max_drawdown_pct": 0.0,
                "annual_volatility_pct": 0.0, "sharpe": 0.0, "yearly_returns_pct": {}}
    total = equity[-1] / equity[0] - 1
    years = 0.0
    if len(dates) > 1:
        from datetime import date as _date
        d0, d1 = (_date.fromisoformat(dates[0]), _date.fromisoformat(dates[-1]))
        years = (d1 - d0).days / 365.25
    cagr = (equity[-1] / equity[0]) ** (1 / years) - 1 if years > 0 and equity[-1] > 0 else 0.0

    peak, mdd = equity[0], 0.0
    for value in equity:
        peak = max(peak, value)
        mdd = max(mdd, 1 - value / peak if peak > 0 else 0.0)

    rets = [b / a - 1 for a, b in zip(equity, equity[1:]) if a > 0]
    mean = _mean(rets)
    std = math.sqrt(sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)) if len(rets) > 1 else 0.0

    yearly, prev = {}, equity[0]
    for i, day in enumerate(dates):
        last_of_year = i == len(dates) - 1 or dates[i + 1][:4] != day[:4]
        if last_of_year:
            yearly[day[:4]] = (equity[i] / prev - 1) * 100
            prev = equity[i]

    return {
        "total_return_pct": total * 100,
        "cagr_pct": cagr * 100,
        "max_drawdown_pct": mdd * 100,
        "annual_volatility_pct": std * math.sqrt(252) * 100,
        "sharpe": mean / std * math.sqrt(252) if std > 0 else 0.0,
        "yearly_returns_pct": yearly,
    }
