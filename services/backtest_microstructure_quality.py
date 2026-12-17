from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any, Optional


@dataclass(frozen=True)
class MicrostructureQualityThresholds:
    min_intraday_coverage_pct: float = 80.0
    min_program_overlay_coverage_pct: float = 80.0
    min_program_db_coverage_pct: float = 50.0
    min_program_intraday_db_coverage_pct: float = 50.0
    min_execution_strength_db_coverage_pct: float = 50.0
    min_orderbook_db_coverage_pct: float = 50.0
    warn_execution_strength_db_coverage_pct: float = 70.0
    warn_orderbook_db_coverage_pct: float = 70.0
    min_orderbook_rows_per_code: int = 30
    max_stale_rows: int = 0


def summarize_capture_quality(
    payload: dict[str, Any],
    *,
    fallback_codes: Optional[list[str]] = None,
    thresholds: Optional[MicrostructureQualityThresholds] = None,
) -> dict[str, Any]:
    thresholds = thresholds or MicrostructureQualityThresholds()
    metadata = payload.get("metadata") or {}
    daily_signal_only = _daily_signal_only_codes(metadata)
    codes = [
        str(code)
        for code in (metadata.get("codes") or fallback_codes or [])
        if str(code) not in daily_signal_only
    ]
    code_set = set(codes)
    code_count = len(codes)
    intraday = payload.get("intraday_minutes") or {}
    execution_strength = payload.get("execution_strength") or {}
    program_trades = payload.get("program_trades") or {}
    quality = metadata.get("quality") or {}
    program_fallback_codes = [
        str(code) for code in (metadata.get("program_fallback_codes") or [])
        if str(code) in code_set
    ]
    stale_by_code = quality.get("stale_minute_rows_dropped") or {}
    stale_rows = sum(_to_int(value) for value in stale_by_code.values())
    stale_by_code = {
        str(code): _to_int(value)
        for code, value in stale_by_code.items()
        if _to_int(value) > 0
    }

    valid_minute_codes = [code for code in codes if has_traded_minute(intraday.get(code) or [])]
    invalid_minute_codes = [code for code in codes if intraday.get(code) and code not in valid_minute_codes]
    intraday_available = len(valid_minute_codes)
    execution_strength_available = sum(
        1 for code in codes if execution_strength.get(code) is not None
    )
    program_overlay_available = sum(
        1 for code in codes if program_trades.get(code) is not None
    )
    program_source = str(metadata.get("program_source") or "")
    program_db_available: Optional[int] = None
    program_db_coverage_pct: Optional[float] = None
    if program_source == "program_db":
        program_db_available = max(0, program_overlay_available - len(program_fallback_codes))
        program_db_coverage_pct = coverage_pct(program_db_available, code_count)
    program_trades_intraday = payload.get("program_trades_intraday") or {}
    program_intraday_db_available: Optional[int] = None
    program_intraday_db_coverage_pct: Optional[float] = None
    if program_source == "program_db":
        program_intraday_db_available = sum(
            1 for code in codes if program_trades_intraday.get(code)
        )
        program_intraday_db_coverage_pct = coverage_pct(
            program_intraday_db_available, code_count
        )

    execution_strength_source = str(metadata.get("execution_strength_source") or "")
    execution_strength_intraday = payload.get("execution_strength_intraday") or {}
    execution_strength_db_available: Optional[int] = None
    execution_strength_db_coverage_pct: Optional[float] = None
    if execution_strength_source == "es_db":
        execution_strength_db_available = sum(
            1 for code in codes if execution_strength_intraday.get(code)
        )
        execution_strength_db_coverage_pct = coverage_pct(
            execution_strength_db_available, code_count
        )

    orderbook_source = str(metadata.get("orderbook_source") or "")
    orderbook_intraday = payload.get("orderbook_intraday") or {}
    orderbook_db_available: Optional[int] = None
    orderbook_db_coverage_pct: Optional[float] = None
    if orderbook_source == "orderbook_db":
        orderbook_db_available = sum(
            1
            for code in codes
            if len(orderbook_intraday.get(code) or [])
            >= thresholds.min_orderbook_rows_per_code
        )
        orderbook_db_coverage_pct = coverage_pct(orderbook_db_available, code_count)
    orderbook_sparse_codes = [
        code
        for code in codes
        if 0 < len(orderbook_intraday.get(code) or [])
        < thresholds.min_orderbook_rows_per_code
    ] if orderbook_source == "orderbook_db" else []

    intraday_coverage_pct = coverage_pct(intraday_available, code_count)
    execution_strength_coverage_pct = coverage_pct(
        execution_strength_available, code_count
    )
    program_overlay_coverage_pct = coverage_pct(program_overlay_available, code_count)

    issues: list[str] = []
    if code_count == 0:
        issues.append("no_codes")
    if intraday_coverage_pct < thresholds.min_intraday_coverage_pct:
        issues.append("intraday_coverage_below_threshold")
    if program_overlay_coverage_pct < thresholds.min_program_overlay_coverage_pct:
        issues.append("program_overlay_coverage_below_threshold")
    if (
        program_db_coverage_pct is not None
        and program_db_coverage_pct < thresholds.min_program_db_coverage_pct
    ):
        issues.append("program_db_coverage_below_threshold")
    if (
        program_intraday_db_coverage_pct is not None
        and program_intraday_db_coverage_pct
        < thresholds.min_program_intraday_db_coverage_pct
    ):
        issues.append("program_intraday_db_coverage_below_threshold")
    if (
        execution_strength_db_coverage_pct is not None
        and execution_strength_db_coverage_pct
        < thresholds.min_execution_strength_db_coverage_pct
    ):
        issues.append("execution_strength_db_coverage_below_threshold")
    if (
        orderbook_db_coverage_pct is not None
        and orderbook_db_coverage_pct < thresholds.min_orderbook_db_coverage_pct
    ):
        issues.append("orderbook_db_coverage_below_threshold")
    warnings: list[str] = []
    if (
        execution_strength_db_coverage_pct is not None
        and execution_strength_db_coverage_pct
        < thresholds.warn_execution_strength_db_coverage_pct
    ):
        warnings.append("execution_strength_db_coverage_below_target")
    if (
        orderbook_db_coverage_pct is not None
        and orderbook_db_coverage_pct < thresholds.warn_orderbook_db_coverage_pct
    ):
        warnings.append("orderbook_db_coverage_below_target")
    return {
        "trade_date": str(metadata.get("trade_date") or ""),
        "codes": code_count,
        "daily_signal_only_codes": len(daily_signal_only),
        "intraday_available": intraday_available,
        "intraday_coverage_pct": intraday_coverage_pct,
        "invalid_minute_codes": invalid_minute_codes,
        "execution_strength_available": execution_strength_available,
        "execution_strength_coverage_pct": execution_strength_coverage_pct,
        "program_overlay_available": program_overlay_available,
        "program_overlay_coverage_pct": program_overlay_coverage_pct,
        "program_source": program_source,
        "program_fallback_codes": program_fallback_codes,
        "program_fallback_pct": coverage_pct(len(program_fallback_codes), code_count),
        "program_db_available": program_db_available,
        "program_db_coverage_pct": program_db_coverage_pct,
        "program_intraday_db_available": program_intraday_db_available,
        "program_intraday_db_coverage_pct": program_intraday_db_coverage_pct,
        "execution_strength_source": execution_strength_source,
        "execution_strength_db_available": execution_strength_db_available,
        "execution_strength_db_coverage_pct": execution_strength_db_coverage_pct,
        "orderbook_source": orderbook_source,
        "orderbook_db_available": orderbook_db_available,
        "orderbook_db_coverage_pct": orderbook_db_coverage_pct,
        "orderbook_sparse_codes": orderbook_sparse_codes,
        "orderbook_min_rows_per_code": thresholds.min_orderbook_rows_per_code,
        "empty_minute_codes": quality.get("empty_minute_codes") or [],
        "stale_minute_rows_dropped": stale_rows,
        "stale_minute_rows_dropped_by_code": stale_by_code,
        "issues": issues,
        "warnings": warnings,
        "quality_gate_passed": not issues,
    }


def has_traded_minute(rows: list[dict]) -> bool:
    """가격과 체결량이 모두 양수인 분봉이 있는지 확인한다."""
    return any(
        isinstance(row, dict)
        and _positive_field(row, "stck_prpr", "prpr", "close", "price")
        and _positive_field(row, "cntg_vol", "acml_vol", "volume")
        for row in rows
    )


def _positive_field(row: dict, *keys: str) -> bool:
    value = next((row[key] for key in keys if row.get(key) not in (None, "")), 0)
    try:
        number = float(value)
        return isfinite(number) and number > 0
    except (TypeError, ValueError, OverflowError):
        return False


# 일봉·현재가만 쓰는 전략의 캡처 보충 소스. 수급(프로그램·체결강도·호가) 오버레이를
# 요구하지 않으므로 기존 코퍼스 품질 게이트의 분모에서 뺀다. base/랭킹과 겹친 종목은
# 그쪽 소스로 귀속되므로 여기에는 보충 전용 종목만 남는다. (todo 1-8)
DAILY_SIGNAL_ONLY_SOURCES = ("minervini_stage2",)


def _daily_signal_only_codes(metadata: dict[str, Any]) -> set[str]:
    sources = metadata.get("candidate_sources") or {}
    other = {
        str(code)
        for source, source_codes in sources.items()
        if source not in DAILY_SIGNAL_ONLY_SOURCES
        for code in (source_codes or [])
    }
    return {
        str(code)
        for source in DAILY_SIGNAL_ONLY_SOURCES
        for code in (sources.get(source) or [])
        if str(code) not in other
    }


def coverage_pct(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return numerator / denominator * 100.0


def format_optional_pct(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:.1f}%"
    return "-"


def _to_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
