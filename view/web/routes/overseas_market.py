"""
미국장 시가총액/랭킹 API 엔드포인트 (overseas_marketcap.html).
"""
import asyncio
from datetime import date
from fastapi import APIRouter, HTTPException, Query, Response
from services.overseas_market_stats_service import RANKING_CATEGORIES
from view.web.api_common import _get_ctx
from view.web.market_mode_utils import is_market_enabled

router = APIRouter(tags=["overseas-market"])


def _disable_http_cache(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


def _require_overseas(ctx, what: str):
    if not is_market_enabled(ctx, "overseas_us"):
        raise HTTPException(
            status_code=400,
            detail=f"{what}은 overseas_us가 enabled된 run에서만 사용할 수 있습니다.",
        )
    service = getattr(ctx, "overseas_market_stats_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail=f"{what} 서비스가 준비되지 않았습니다.")
    return service


_VALUATION_LABELS_MAX_SYMBOLS = 100


@router.get("/overseas/valuation-labels")
async def get_overseas_valuation_labels(symbols: str = ""):
    """S&P 500 종목의 GICS 섹터 대비 밸류에이션 라벨 일괄 조회 (자동완성·종목명 배지용)."""
    wanted = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if len(wanted) > _VALUATION_LABELS_MAX_SYMBOLS:
        raise HTTPException(status_code=400, detail=f"symbols는 최대 {_VALUATION_LABELS_MAX_SYMBOLS}개입니다.")
    if not wanted:
        return {"rt_cd": "0", "msg1": "", "data": {}}

    ctx = _get_ctx()
    service = _require_overseas(ctx, "미국주식 밸류에이션 라벨")
    try:
        data = await asyncio.wait_for(service.get_valuation_labels(wanted), timeout=30.0)
    except Exception as exc:
        ctx.logger.warning(f"[overseas_market] 미국주식 밸류에이션 라벨 조회 실패: {exc}")
        return {"rt_cd": "1", "msg1": "미국주식 밸류에이션 라벨 조회 실패", "data": {}}
    return {"rt_cd": "0", "msg1": "", "data": data}


_SPARKLINE_MAX_CODES = 100


@router.get("/overseas/sparklines")
async def get_overseas_sparklines(symbols: str = ""):
    """미국 랭킹 표의 당일 미니 차트 일괄 조회."""
    wanted = [c.strip().upper() for c in symbols.split(",") if c.strip()]
    if len(wanted) > _SPARKLINE_MAX_CODES:
        raise HTTPException(status_code=400, detail=f"symbols는 최대 {_SPARKLINE_MAX_CODES}개입니다.")

    ctx = _get_ctx()
    _require_overseas(ctx, "미국주식 미니 차트")
    try:
        data = await ctx.sparkline_service.get_overseas(wanted)
    except Exception as exc:
        ctx.logger.warning(f"미국 미니 차트 조회 실패: {exc}")
        return {"rt_cd": "1", "msg1": "미니 차트 조회 실패", "data": {}}
    return {"rt_cd": "0", "msg1": "", "data": data}


@router.get("/overseas/top-market-cap")
async def get_overseas_top_market_cap(
    response: Response,
    limit: int = Query(30, ge=1, le=500),
):
    """S&P 500 유니버스 기준 미국 시가총액 상위 종목."""
    _disable_http_cache(response)
    ctx = _get_ctx()
    service = _require_overseas(ctx, "미국주식 시가총액")
    try:
        data = await asyncio.wait_for(service.get_top_market_cap(limit=limit), timeout=30.0)
    except asyncio.TimeoutError:
        ctx.logger.warning("[overseas_market] 미국 시가총액 조회 타임아웃 (30s 초과)")
        return {"rt_cd": "1", "msg1": "미국 시가총액 조회 시간이 초과되었습니다. 잠시 후 다시 시도해주세요.", "data": None}
    except Exception as exc:
        ctx.logger.warning(f"[overseas_market] 미국 시가총액 조회 실패: {exc}")
        return {"rt_cd": "1", "msg1": "미국 시가총액을 조회하지 못했습니다. 잠시 후 다시 시도해주세요.", "data": None}

    return {"rt_cd": "0", "msg1": "미국 시가총액 조회 성공", "data": data}


@router.get("/overseas/trades")
async def get_overseas_trades():
    """미국장 USD 원장의 성과 요약 + 거래 목록.

    국내 `/api/virtual/*` 와 원장이 분리돼 있다 — 통화가 달라 같은 표에 섞을 수 없다.
    """
    ctx = _get_ctx()
    if not is_market_enabled(ctx, "overseas_us"):
        raise HTTPException(
            status_code=400,
            detail="미국주식 거래 기록은 overseas_us가 enabled된 run에서만 사용할 수 있습니다.",
        )
    ledger = getattr(ctx, "overseas_trade_repository", None)
    if ledger is None:
        raise HTTPException(status_code=503, detail="미국주식 거래 원장이 준비되지 않았습니다.")

    trades = ledger.get_all_trades()
    return {
        "rt_cd": "0",
        "msg1": "미국주식 거래 기록 조회 성공",
        "data": {
            "summary": ledger.get_summary(), "trades": trades,
            "entry_performance": ledger.get_entry_performance(trades),
        },
    }


@router.get("/overseas/benchmark")
async def get_overseas_benchmark(start: date):
    """미국장 모의투자 수익률 차트의 S&P 500 비교선 — [[미국 거래일, 종가], ...]."""
    ctx = _get_ctx()
    if not is_market_enabled(ctx, "overseas_us"):
        raise HTTPException(
            status_code=400,
            detail="S&P 500 비교선은 overseas_us가 enabled된 run에서만 사용할 수 있습니다.",
        )
    data = await ctx.sparkline_service.get_sp500_daily(start.isoformat())
    if not data:
        return {"rt_cd": "1", "msg1": "S&P 500 조회 실패", "data": []}
    return {"rt_cd": "0", "msg1": "", "data": data}


@router.post("/overseas/trades/reconcile")
async def reconcile_overseas_trades(
    start_date: str = Query(..., min_length=8, max_length=8),
    end_date: str = Query(..., min_length=8, max_length=8),
    exchange: str = Query("NASD"),
    apply: bool = Query(False),
):
    """USD 원장 HOLD lot 을 브로커 체결내역과 대조한다.

    원장은 *주문 접수* 시점 기록이라 미체결 지정가도 보유로 잡힌다. `apply=true` 일 때만
    원장을 보정하고, 기본은 판정만 반환한다.
    """
    ctx = _get_ctx()
    if not is_market_enabled(ctx, "overseas_us"):
        raise HTTPException(
            status_code=400,
            detail="미국주식 체결 대사는 overseas_us가 enabled된 run에서만 사용할 수 있습니다.",
        )
    service = getattr(ctx, "overseas_fill_reconcile_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="미국주식 체결 대사 서비스가 준비되지 않았습니다.")

    resp = await service.reconcile(
        start_date=start_date, end_date=end_date, exchange=exchange, apply=apply,
    )
    return {"rt_cd": resp.rt_cd, "msg1": resp.msg1, "data": resp.data}


@router.get("/overseas/ranking/{category}")
async def get_overseas_ranking(
    category: str, limit: int = Query(30, ge=1, le=500), regular_session_only: bool = False,
):
    """S&P 500 유니버스 기준 미국 랭킹 (rise/fall/volume/trading_value)."""
    ctx = _get_ctx()
    service = _require_overseas(ctx, "미국주식 랭킹")
    if category not in RANKING_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"category는 {', '.join(RANKING_CATEGORIES)} 중 하나여야 합니다.",
        )
    try:
        data = await asyncio.wait_for(
            service.get_ranking(category, limit=limit, regular_session_only=regular_session_only),
            timeout=30.0,
        )
    except asyncio.TimeoutError:
        ctx.logger.warning(f"[overseas_market] 미국 랭킹 조회 타임아웃 ({category}, 30s 초과)")
        return {"rt_cd": "1", "msg1": "미국 랭킹 조회 시간이 초과되었습니다. 잠시 후 다시 시도해주세요.", "data": None}
    except Exception as exc:
        ctx.logger.warning(f"[overseas_market] 미국 랭킹 조회 실패 ({category}): {exc}")
        return {"rt_cd": "1", "msg1": "미국 랭킹을 조회하지 못했습니다. 잠시 후 다시 시도해주세요.", "data": None}

    return {"rt_cd": "0", "msg1": "미국 랭킹 조회 성공", "data": data}
