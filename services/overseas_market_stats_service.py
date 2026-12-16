"""
미국장 시가총액/랭킹 통계 서비스.

KIS 에는 이 저장소가 배선한 해외 순위 TR 이 없으므로, 이미 시총 리포트에서 쓰고 있는
Yahoo batch quote(`YahooUsMarketCapProvider`)로 유니버스 전체 스냅샷을 모아 정렬한다.
유니버스는 S&P 500 구성종목(`SP500Repository`)이다.

한 번의 스냅샷 수집으로 시총·등락률·거래량을 모두 낼 수 있어, 화면이 여러 개여도
`ttl_sec` 동안은 외부 호출을 재사용한다.
"""
import asyncio
import logging
import time
from datetime import datetime
from typing import Iterable, Optional

import pytz

from services.valuation_label_service import build_valuation_labels

# 국내 랭킹의 외국인·기관·개인 수급은 KRX 전용 데이터라 미국장에서는 만들 수 없다.
# Yahoo 스냅샷 한 건에서 유도 가능한 4종만 제공한다.
RANKING_CATEGORIES = ("rise", "fall", "volume", "trading_value")

_RANKING_SORTS = {
    "rise": (lambda snap: snap.change_rate, True),
    "fall": (lambda snap: snap.change_rate, False),
    "volume": (lambda snap: snap.volume, True),
    "trading_value": (lambda snap: snap.price * snap.volume, True),
}

# 미국장 밸류에이션 라벨에서 PER 대신 PBR 로 판정하는 GICS 섹터.
US_PBR_ONLY_SECTORS = frozenset({"Financials"})
_US_EASTERN = pytz.timezone("America/New_York")


class OverseasMarketStatsService:
    def __init__(
        self,
        universe_factory,
        provider,
        logger=None,
        # 히트맵이 60초마다 되묻는다 — TTL 이 그 주기 이상이면 폴링이 캐시만 되받아
        # 화면이 실제로는 최대 2주기만큼 늦어진다. 갱신은 요청이 올 때만 일어나므로
        # 짧게 잡아도 외부 호출은 '화면을 열어둔 시간'에만 발생한다.
        ttl_sec: float = 45.0,
        clock=time.monotonic,
        wall_clock=time.time,
        # 미국 정규장 진행 여부. 랭킹 화면이 장중에만 자동 갱신하도록 응답에 실어 보낸다.
        market_open_fn=None,
    ):
        # 유니버스는 첫 조회 시점에 만든다. 구성종목 DB 가 없으면 생성에 외부 다운로드가
        # 따라붙는데, 이를 웹 시작 경로에 두면 아무도 안 보는 화면 때문에 부팅이 늦어진다.
        self._universe_factory = universe_factory
        self._universe = None
        self._universe_failed = False
        self._provider = provider
        self._logger = logger or logging.getLogger(__name__)
        self._ttl_sec = ttl_sec
        self._clock = clock
        self._wall_clock = wall_clock
        self._market_open_fn = market_open_fn
        self._lock = asyncio.Lock()
        self._cached_at: Optional[float] = None
        self._updated_at: Optional[float] = None
        self._snapshots: list = []
        self._fx_rate: Optional[float] = None
        self._labels_for: Optional[float] = None
        self._labels: dict = {}

    def _get_universe(self):
        if self._universe is not None or self._universe_failed:
            return self._universe
        try:
            self._universe = self._universe_factory()
        except Exception as exc:
            # 매 요청마다 다운로드를 재시도하지 않도록 실패를 기억한다.
            self._universe_failed = True
            self._logger.warning(f"미국장 유니버스 준비 실패, 시총/랭킹을 비웁니다: {exc}")
        return self._universe

    async def get_snapshots(self) -> tuple[list, Optional[float]]:
        """(스냅샷 목록, USD/KRW 환율)을 TTL 캐시와 함께 반환한다."""
        universe = self._get_universe()
        symbols = universe.all_symbols() if universe else []
        if not symbols:
            return [], None, None

        async with self._lock:
            if self._cached_at is not None and (self._clock() - self._cached_at) <= self._ttl_sec:
                return self._snapshots, self._fx_rate, self._updated_at

            # TTL 은 수집 '완료'가 아니라 '시작'부터 잰다. 완료 시각으로 재면 수집이
            # 느린 날일수록 남은 TTL 이 화면 폴링 주기 안쪽으로 밀려들어와, 60초마다
            # 되묻는데도 같은 스냅샷만 돌아오는 주기가 생긴다.
            started = self._clock()
            snapshots, fx_rate = await asyncio.gather(
                self._provider.fetch_snapshots(symbols),
                self._fetch_fx_rate(),
            )
            self._snapshots = snapshots
            self._fx_rate = fx_rate
            self._cached_at = started
            self._updated_at = self._wall_clock()
            return self._snapshots, self._fx_rate, self._updated_at

    async def _fetch_fx_rate(self) -> Optional[float]:
        try:
            return await self._provider.fetch_usdkrw()
        except Exception as exc:
            # 환율은 원화 환산 표시에만 쓰이므로 실패해도 USD 기준 결과는 그대로 낸다.
            self._logger.warning(f"USD/KRW 환율 조회 실패, 원화 환산을 생략합니다: {exc}")
            return None

    async def get_top_market_cap(self, limit: int = 30) -> dict:
        """시가총액 상위 종목. market_cap 이 없는 심볼은 제외한다."""
        snapshots, fx_rate, updated_at = await self.get_snapshots()
        ranked = sorted(
            (snap for snap in snapshots if snap.market_cap > 0),
            key=lambda snap: snap.market_cap,
            reverse=True,
        )[:limit]

        items = [
            self._to_item(snap, rank, fx_rate)
            for rank, snap in enumerate(ranked, 1)
        ]
        return {"fx_rate": fx_rate, "items": items, "updated_at": updated_at}

    def _is_market_open(self) -> bool:
        return bool(self._market_open_fn and self._market_open_fn())

    async def get_ranking(
        self, category: str, limit: int = 30, *, regular_session_only: bool = False,
    ) -> dict:
        """등락률/거래량/거래대금 랭킹. 시가총액 화면과 스냅샷 캐시를 공유한다."""
        sort = _RANKING_SORTS.get(category)
        if sort is None:
            raise ValueError(f"지원하지 않는 미국장 랭킹 구분: {category}")
        key, descending = sort
        if regular_session_only and not self._is_market_open():
            return {"fx_rate": None, "items": [], "updated_at": None, "market_open": False}

        snapshots, fx_rate, updated_at = await self.get_snapshots()
        ranked = sorted(snapshots, key=key, reverse=descending)[:limit]

        items = [
            self._to_item(snap, rank, fx_rate)
            for rank, snap in enumerate(ranked, 1)
        ]
        return {
            "fx_rate": fx_rate,
            "items": items,
            "updated_at": updated_at,
            "market_open": self._is_market_open(),
        }

    async def get_valuation_labels(self, symbols: Iterable[str]) -> dict:
        """{심볼: 라벨 정보}. S&P 500 을 GICS 섹터로 묶어 업종 대비 PER(금융은 PBR) 위치를 판정한다.

        랭킹·시총 화면과 같은 스냅샷 캐시를 쓰므로 외부 호출이 늘지 않는다. 라벨은
        스냅샷이 바뀔 때만 다시 계산한다. 유니버스 밖 심볼은 결과에서 빠진다.
        """
        snapshots, _, updated_at = await self.get_snapshots()
        if updated_at != self._labels_for:
            sectors = {}
            rows = []
            for snap in snapshots:
                meta = self._universe.get_meta(snap.symbol) if self._universe else None
                sector = (meta or {}).get("sector") if isinstance(meta, dict) else None
                if sector:
                    sectors[snap.symbol] = sector
                rows.append({"code": snap.symbol, "per": snap.trailing_pe,
                             "pbr": snap.price_to_book, "eps": snap.eps_ttm})
            trade_date = (
                datetime.fromtimestamp(updated_at, _US_EASTERN).strftime("%Y%m%d") if updated_at else None
            )
            self._labels = build_valuation_labels(
                rows, sectors, trade_date, pbr_only_industries=US_PBR_ONLY_SECTORS
            )
            self._labels_for = updated_at
        wanted = (str(symbol).upper() for symbol in symbols)
        return {symbol: self._labels[symbol] for symbol in wanted if symbol in self._labels}

    def _to_item(self, snap, rank: int, fx_rate: Optional[float]) -> dict:
        meta = self._universe.get_meta(snap.symbol) if self._universe else None
        meta = meta if isinstance(meta, dict) else None
        return {
            "rank": rank,
            "symbol": snap.symbol,
            "name": (meta or {}).get("name") or snap.name,
            "sector": (meta or {}).get("sector") or "",
            "price": snap.price,
            "change_rate": snap.change_rate,
            "volume": snap.volume,
            "trading_value_usd": int(snap.price * snap.volume),
            "market_cap_usd": snap.market_cap,
            "market_cap_krw": int(snap.market_cap * fx_rate) if fx_rate else None,
        }
