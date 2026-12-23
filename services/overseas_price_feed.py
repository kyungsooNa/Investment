"""미국장 관심종목과 장중 전략이 공유하는 최근 REST 현재가."""
from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import dataclass
from typing import Callable, Optional

from common.types import ErrorCode


@dataclass(frozen=True)
class OverseasQuote:
    symbol: str
    exchange: str
    price: float
    volume: Optional[float]
    change_rate: Optional[float]
    received_at: float
    sequence: int

    @property
    def key(self) -> tuple[str, str]:
        return self.symbol, self.exchange


class OverseasPriceFeed:
    CACHE_TTL_SEC = 5.0
    FETCH_TIMEOUT_SEC = 15.0

    def __init__(self, broker, *, logger=None, clock=time.monotonic):
        self._broker = broker
        self._logger = logger or logging.getLogger(__name__)
        self._clock = clock
        self._cache: dict[tuple[str, str], OverseasQuote] = {}
        self._in_flight: dict[tuple[str, str], asyncio.Task] = {}
        self._sequence = 0
        self._favorite_listener: Optional[Callable[[OverseasQuote], None]] = None

    def set_favorite_listener(self, listener: Optional[Callable[[OverseasQuote], None]]) -> None:
        self._favorite_listener = listener

    def publish_favorite(self, quote: OverseasQuote) -> None:
        if self._favorite_listener is not None:
            self._favorite_listener(quote)

    def is_fresh(self, quote: OverseasQuote, max_age_sec: float = CACHE_TTL_SEC) -> bool:
        return 0 <= self._clock() - quote.received_at < max_age_sec

    async def get_quote(self, symbol: str, exchange="NASD") -> Optional[OverseasQuote]:
        key = (str(symbol).strip().upper(), str(getattr(exchange, "value", exchange)).upper())
        cached = self._cache.get(key)
        if cached is not None and self.is_fresh(cached):
            return cached
        if key not in self._in_flight:
            self._in_flight[key] = asyncio.create_task(self._fetch(key))
        # 한 소비자가 종료되더라도 다른 소비자의 공유 조회는 완료될 수 있다.
        return await asyncio.shield(self._in_flight[key])

    async def _fetch(self, key: tuple[str, str]) -> Optional[OverseasQuote]:
        symbol, exchange = key
        try:
            response = await asyncio.wait_for(
                self._broker.get_overseas_price(symbol, exchange=exchange),
                timeout=self.FETCH_TIMEOUT_SEC,
            )
            if getattr(response, "rt_cd", None) != ErrorCode.SUCCESS.value:
                self._logger.warning("해외현재가 %s/%s 조회 실패 — %s", symbol, exchange,
                                     getattr(response, "msg1", ""))
                return None
            data = getattr(response, "data", None)
            price = self._number(getattr(data, "price", None))
            if price is None or price <= 0:
                return None
            volume = self._number(getattr(data, "volume", None))
            self._sequence += 1
            quote = OverseasQuote(symbol, exchange, price,
                                  volume if volume and volume > 0 else None,
                                  self._number(getattr(data, "change_rate", None)),
                                  self._clock(), self._sequence)
            self._cache[key] = quote
            return quote
        except Exception as exc:
            self._logger.warning("해외현재가 %s/%s 조회 예외 — %s", symbol, exchange,
                                 str(exc) or type(exc).__name__)
            return None
        finally:
            self._in_flight.pop(key, None)

    @staticmethod
    def _number(value) -> Optional[float]:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None
