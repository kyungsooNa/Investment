"""국내 종목의 업종 대비 밸류에이션 라벨.

"싸다/비싸다"를 절대가치가 아니라 **같은 업종 안에서의 상대 위치**로 판단한다.
업종 안에서 대표 지표(PER 또는 PBR)의 백분위를 3단계로 나눈다.

- 데이터: 장마감 배치가 쌓는 daily_prices 최근 거래일 스냅샷(최근 실적 기준 PER/PBR)
  + 네이버 업종 분류. 장중 KIS 추가 호출 없이 하루 1회 계산값을 재사용한다.
- 금융업종은 PER 이 이익 구조상 의미가 약해 PBR 만 본다.
- PER 이 없고 EPS 가 음수면 "적자"로 따로 표시한다(싸 보이는 것과 구분).
- 업종 정보가 없거나 비교 종목이 적으면 "판단불가".
"""
from math import isfinite
from statistics import median
from typing import Dict, Iterable, List, Optional

MIN_PEERS = 5
RULE_VERSION = 1
CHEAP_MAX_PCT = 0.3
EXPENSIVE_MIN_PCT = 0.7
PBR_ONLY_INDUSTRIES = frozenset({"은행", "증권", "생명보험", "손해보험", "기타금융", "카드", "창업투자"})

_TEXT = {"cheap": "업종 대비 낮음", "fair": "업종 대비 중간", "expensive": "업종 대비 높음",
         "loss": "적자", "unknown": "판단불가"}


def _positive(value) -> Optional[float]:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if isfinite(v) and v > 0 else None


def _percentile(value: float, peers: List[float]) -> float:
    """업종 내 상대 위치. 0 = 가장 낮음(쌈), 1 = 가장 높음(비쌈)."""
    if len(peers) <= 1:
        return 0.5
    below = sum(1 for p in peers if p < value)
    equal_others = sum(1 for p in peers if p == value) - 1
    return (below + equal_others / 2) / (len(peers) - 1)


def _result(label: str, trade_date: Optional[str], industry: Optional[str], reason: str = "", **extra) -> dict:
    return {"label": label, "text": _TEXT[label], "industry": industry,
            "trade_date": trade_date, "reason": reason, "rule_version": RULE_VERSION, **extra}


def build_valuation_labels(
    rows: Iterable[dict],
    industry_map: Dict[str, str],
    trade_date: Optional[str],
    pbr_only_industries: Iterable[str] = PBR_ONLY_INDUSTRIES,
) -> Dict[str, dict]:
    """{종목코드: 라벨 정보}. rows 는 daily_prices 행(code, per, pbr, eps).

    pbr_only_industries: PER 대신 PBR 로 판정할 업종명(국내 기본값, 미국장은 GICS 섹터명).
    """
    pbr_only_industries = frozenset(pbr_only_industries)
    rows = [r for r in rows if r.get("code")]
    per_by_industry: Dict[str, List[float]] = {}
    pbr_by_industry: Dict[str, List[float]] = {}
    for r in rows:
        industry = industry_map.get(r["code"])
        if not industry:
            continue
        per, pbr = _positive(r.get("per")), _positive(r.get("pbr"))
        if per is not None:
            per_by_industry.setdefault(industry, []).append(per)
        if pbr is not None:
            pbr_by_industry.setdefault(industry, []).append(pbr)

    labels: Dict[str, dict] = {}
    for r in rows:
        code = r["code"]
        industry = industry_map.get(code)
        if not industry:
            labels[code] = _result("unknown", trade_date, None, "업종 정보 없음")
            continue

        per, pbr = _positive(r.get("per")), _positive(r.get("pbr"))
        per_peers = per_by_industry.get(industry, [])
        pbr_peers = pbr_by_industry.get(industry, [])
        pbr_only = industry in pbr_only_industries
        detail = {
            "metric_basis": "PBR" if pbr_only else "PER",
            "per": per,
            "pbr": pbr,
            "industry_per_median": median(per_peers) if per_peers else None,
            "industry_pbr_median": median(pbr_peers) if pbr_peers else None,
        }

        if not pbr_only and per is None:
            try:
                eps = float(r.get("eps"))
            except (TypeError, ValueError):
                eps = None
            if eps is not None and eps < 0:
                labels[code] = _result("loss", trade_date, industry, "최근 실적 적자 — PER 비교 불가", **detail)
            else:
                labels[code] = _result("unknown", trade_date, industry, "PER 정보 없음", **detail)
            continue

        primary_peers = pbr_peers if pbr_only else per_peers
        primary_value = pbr if pbr_only else per
        if primary_value is None:
            labels[code] = _result("unknown", trade_date, industry, "PBR 정보 없음", **detail)
            continue
        peer_count = len(primary_peers) - 1  # 분포에는 본인도 들어가므로 비교 종목 수에서는 제외한다.
        if peer_count < MIN_PEERS:
            labels[code] = _result("unknown", trade_date, industry, "업종 내 비교 종목 부족", **detail)
            continue

        score = _percentile(primary_value, primary_peers)
        if score <= CHEAP_MAX_PCT:
            label = "cheap"
        elif score >= EXPENSIVE_MIN_PCT:
            label = "expensive"
        else:
            label = "fair"
        labels[code] = _result(
            label, trade_date, industry, "",
            score=score, peer_count=peer_count, **detail,
        )
    return labels


class ValuationLabelService:
    """최근 거래일 기준 라벨을 한 번 계산해 두고, 거래일이 바뀔 때만 다시 계산한다."""

    def __init__(self, stock_repository, classification_repository, logger=None):
        self._stock_repo = stock_repository
        self._class_repo = classification_repository
        self._logger = logger
        self._cache_date: Optional[str] = None
        self._cache: Dict[str, dict] = {}

    async def get_labels(self, codes: Iterable[str]) -> Dict[str, dict]:
        trade_date = await self._stock_repo.get_latest_trade_date()
        if not trade_date:
            return {}
        if trade_date != self._cache_date:
            rows = await self._stock_repo.get_all_daily_snapshots(trade_date)
            industry_map = {}
            if self._class_repo is not None:
                industry_map = await self._class_repo.get_code_category_map("industry") or {}
            self._cache = build_valuation_labels(rows, industry_map, trade_date)
            self._cache_date = trade_date
        return {c: self._cache[c] for c in codes if c in self._cache}
