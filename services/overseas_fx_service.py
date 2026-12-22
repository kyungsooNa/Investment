"""KIS USD/KRW 환율 조회와 장중 위험검사용 단기 캐시."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

from common.types import ErrorCode
from services.overseas_position_sizing_service import extract_fx_krw_per_usd


class OverseasFxService:
    CACHE_TTL_SEC = 300
    FAILURE_RETRY_SEC = 60

    def __init__(self, broker, *, logger=None, clock=time.monotonic):
        self._broker = broker
        self._logger = logger or logging.getLogger(__name__)
        self._clock = clock
        self._lock = asyncio.Lock()
        self._rate: Optional[float] = None
        self._source: Optional[str] = None
        self._updated_at: Optional[float] = None
        self._retry_after = 0.0
        self._last_error: Optional[str] = None

    def _age(self) -> Optional[float]:
        return None if self._updated_at is None else self._clock() - self._updated_at

    def get_status(self) -> dict:
        age = self._age()
        valid = self._rate is not None and age is not None and age < self.CACHE_TTL_SEC
        return {
            "state": "ready" if valid else "unavailable" if self._last_error else "pending",
            "rate": self._rate if valid else None,
            "source": self._source if valid else None,
            "age_seconds": int(age) if age is not None else None,
            "last_error": self._last_error,
        }

    async def get_rate(self) -> Optional[float]:
        async with self._lock:
            age = self._age()
            if self._rate is not None and age is not None and age < self.CACHE_TTL_SEC:
                return self._rate
            if self._clock() < self._retry_after:
                return None

            rate, error = await self._fetch("present_balance", self._broker.get_overseas_present_balance)
            source = "present_balance"
            if rate is None:
                source = "buying_power"
                # 공식 조회 예제와 동일한 QQQ·1.4 지정가. 매수가능금액 자체는 사용하지 않는다.
                rate, fallback_error = await self._fetch(
                    source, self._broker.get_overseas_buying_power, symbol="QQQ", limit_price="1.4",
                )
                error = f"{error}; {fallback_error}" if rate is None else None

            if rate is None:
                self._last_error = error
                self._retry_after = self._clock() + self.FAILURE_RETRY_SEC
                return None

            self._rate = rate
            self._source = source
            self._updated_at = self._clock()
            self._last_error = None
            self._logger.info({"event": "overseas_fx_updated", "source": source, "rate": rate})
            return rate

    async def _fetch(self, source, query, **kwargs) -> tuple[Optional[float], Optional[str]]:
        try:
            response = await query(**kwargs)
            if getattr(response, "rt_cd", None) == ErrorCode.SUCCESS.value:
                rate = extract_fx_krw_per_usd(getattr(response, "data", None), require_currency=True)
                if rate is not None:
                    return rate, None
                error = "USD 환율 누락 또는 비정상"
            else:
                error = f"조회 실패 ({getattr(response, 'rt_cd', None)})"
        except Exception as exc:
            error = type(exc).__name__
        self._logger.warning({"event": "overseas_fx_lookup_failed", "source": source, "error": error})
        return None, f"{source}: {error}"
