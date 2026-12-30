"""랭킹 표의 당일 미니 차트용 분봉 시리즈.

KIS 당일 분봉은 호출당 30개라 30종목이면 약 420콜이 들고, 그 한도를 전략의 시세 조회와
나눠 쓴다. 그래서 화면 장식용인 이 데이터는 KIS 를 쓰지 않고 외부 소스에서 받는다.

- 국내: 네이버 일중 차트(종목당 1콜, 1분봉). 시간외·NXT 체결이 섞여 있어 정규장만 남긴다.
- 미국: Yahoo spark(20종목당 1콜, 5분봉).
- S&P 500 일봉: Yahoo chart(1콜). 미국장 모의투자 수익률 차트의 비교선에 쓴다.

둘 다 비공식 API 다. 실패한 종목은 결과에서 빠질 뿐 표 표시는 막지 않는다.
"""
import asyncio
import logging
import re
import time
from datetime import datetime, timezone
from typing import Iterable, Optional

import httpx

_NAVER_URL = "https://api.stock.naver.com/chart/domestic/item/{code}"
_YAHOO_URL = "https://query1.finance.yahoo.com/v7/finance/spark"
_YAHOO_SP500_URL = "https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC"
_YAHOO_BATCH_SIZE = 20  # 21개부터 HTTP 400
_DOMESTIC_CODE = re.compile(r"[0-9A-Z]{6}")
_OVERSEAS_SYMBOL = re.compile(r"[0-9A-Z.\-]{1,10}")
_BUCKET_MINUTES = 5


async def _fetch_json(client: httpx.AsyncClient, url: str, params: dict):
    response = await client.get(url, params=params)
    response.raise_for_status()
    return response.json()


def _minutes(hhmmss: str) -> int:
    return int(hhmmss[:2]) * 60 + int(hhmmss[2:4])


class SparklineService:
    """종목별 {prev_close, points: [[세션 진행률 0~1, 가격], ...]} 를 TTL 캐시로 제공한다."""

    _MAX_CONCURRENCY = 6

    def __init__(
        self,
        market_clock,
        logger=None,
        # 랭킹 화면이 5분마다 되묻는다. TTL 이 그 주기 이상이면 한 주기씩 묵은 값이 나간다.
        ttl_sec: float = 240.0,
        failure_ttl_sec: float = 60.0,
        timeout_sec: float = 8.0,
        clock=time.monotonic,
        fetch_json=_fetch_json,
    ):
        self._market_clock = market_clock
        self._logger = logger or logging.getLogger(__name__)
        self._ttl_sec = ttl_sec
        self._failure_ttl_sec = failure_ttl_sec
        self._timeout_sec = timeout_sec
        self._clock = clock
        self._fetch_json = fetch_json
        # 시장별로 {코드: (만료 시각, 차트 또는 None)}
        self._caches: dict[str, dict] = {"domestic": {}, "overseas": {}, "sp500": {}}
        self._locks = {name: asyncio.Lock() for name in self._caches}

    async def get_domestic(self, codes: Iterable[str]) -> dict:
        wanted = [code for code in dict.fromkeys(codes) if _DOMESTIC_CODE.fullmatch(code)]
        return await self._get("domestic", wanted, 1, self._fetch_domestic)

    async def get_overseas(self, symbols: Iterable[str]) -> dict:
        wanted = [symbol for symbol in dict.fromkeys(symbols) if _OVERSEAS_SYMBOL.fullmatch(symbol)]
        return await self._get("overseas", wanted, _YAHOO_BATCH_SIZE, self._fetch_overseas)

    async def get_sp500_daily(self, start: str) -> list:
        """`start`(YYYY-MM-DD)부터의 S&P 500 [[미국 거래일, 종가], ...]. 실패하면 빈 목록."""
        return (await self._get("sp500", [start], 1, self._fetch_sp500)).get(start, [])

    async def _get(self, market: str, wanted: list[str], batch_size: int, fetch_batch) -> dict:
        cache = self._caches[market]
        async with self._locks[market]:
            now = self._clock()
            missing = [code for code in wanted if cache.get(code, (0, None))[0] <= now]
            if missing:
                fetched = await self._fetch_all(missing, batch_size, fetch_batch)
                for code in missing:
                    chart = fetched.get(code)
                    ttl = self._ttl_sec if chart else self._failure_ttl_sec
                    cache[code] = (now + ttl, chart)
            return {code: cache[code][1] for code in wanted if cache[code][1]}

    async def _fetch_all(self, codes: list[str], batch_size: int, fetch_batch) -> dict:
        semaphore = asyncio.Semaphore(self._MAX_CONCURRENCY)
        failures: list[str] = []

        async def _run(client, batch: list[str]) -> dict:
            async with semaphore:
                try:
                    return await fetch_batch(client, batch)
                except Exception as exc:
                    failures.append(f"{batch[0]}: {str(exc) or type(exc).__name__}")
                    return {}

        batches = [codes[i:i + batch_size] for i in range(0, len(codes), batch_size)]
        async with httpx.AsyncClient(
            timeout=self._timeout_sec, headers={"User-Agent": "Mozilla/5.0"}
        ) as client:
            results = await asyncio.gather(*(_run(client, batch) for batch in batches))
        if failures:
            self._logger.warning(
                f"미니 차트 조회 실패 {len(failures)}/{len(batches)}건 (예: {failures[0]})"
            )
        return {code: chart for result in results for code, chart in result.items()}

    async def _fetch_domestic(self, client, batch: list[str]) -> dict:
        code = batch[0]
        payload = await self._fetch_json(
            client, _NAVER_URL.format(code=code), {"periodType": "day"}
        )
        return {code: self._parse_naver(payload)}

    def _parse_naver(self, payload: dict) -> Optional[dict]:
        rows = payload.get("priceInfos") or []
        if not rows:
            return None
        day = rows[-1]["localDateTime"][:8]
        session_open, session_close = map(
            _minutes,
            self._market_clock.get_regular_session_hhmmss(datetime.strptime(day, "%Y%m%d")),
        )
        buckets: dict[int, list] = {}
        for row in rows:
            elapsed = _minutes(row["localDateTime"][8:]) - session_open
            if row["localDateTime"][:8] != day or not 0 <= elapsed <= session_close - session_open:
                continue
            position = round(elapsed / (session_close - session_open), 4)
            buckets[elapsed // _BUCKET_MINUTES] = [position, row["currentPrice"]]
        return self._chart(payload.get("lastClosePrice"), list(buckets.values()))

    async def _fetch_overseas(self, client, batch: list[str]) -> dict:
        # Yahoo 는 클래스주를 BRK-B 로 표기한다.
        requested = {symbol.replace(".", "-"): symbol for symbol in batch}
        payload = await self._fetch_json(
            client,
            _YAHOO_URL,
            {"symbols": ",".join(requested), "range": "1d", "interval": "5m"},
        )
        charts = {}
        for row in payload["spark"]["result"] or []:
            symbol = requested.get(row.get("symbol"))
            if symbol:
                charts[symbol] = self._parse_yahoo(row["response"][0])
        return charts

    def _parse_yahoo(self, response: dict) -> Optional[dict]:
        meta = response["meta"]
        periods = meta.get("tradingPeriods")
        if not periods:
            return None
        start, end = periods[0][0]["start"], periods[0][0]["end"]
        closes = response["indicators"]["quote"][0].get("close") or []
        points = [
            [round((ts - start) / (end - start), 4), close]
            for ts, close in zip(response.get("timestamp") or [], closes)
            if close is not None and start <= ts <= end
        ]
        return self._chart(meta.get("previousClose"), points)

    async def _fetch_sp500(self, client, batch: list[str]) -> dict:
        start = datetime.strptime(batch[0], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        payload = await self._fetch_json(
            client,
            _YAHOO_SP500_URL,
            {"period1": int(start.timestamp()), "period2": int(time.time()) + 86400, "interval": "1d"},
        )
        result = payload["chart"]["result"][0]
        offset = result["meta"]["gmtoffset"]
        closes = result["indicators"]["quote"][0]["close"]
        return {batch[0]: [
            [datetime.fromtimestamp(ts + offset, timezone.utc).strftime("%Y-%m-%d"), close]
            for ts, close in zip(result["timestamp"], closes)
            if close is not None
        ]}

    @staticmethod
    def _chart(prev_close, points: list) -> Optional[dict]:
        if not prev_close or not points:
            return None
        return {"prev_close": prev_close, "points": points}
