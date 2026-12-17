from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from services.backtest_microstructure_quality import (
    format_optional_pct,
    summarize_capture_quality,
)
from services.minervini_stage2_pit import load_pit_stage2_items
from services.notification_service import NotificationCategory, NotificationLevel
from strategies.minervini_stage2_transition_strategy import (
    MinerviniStage2TransitionConfig,
    select_stage2_candidates,
)
from task.background.after_market.after_market_task_base import AfterMarketTask
from task.background.capture_candidates import (
    price_observed_state_key,
    resolve_capture_codes_with_sources,
)


class MicrostructureCaptureTask(AfterMarketTask):
    """장마감 후 후보/보유 종목의 microstructure overlay를 캡처해 리플레이 코퍼스를 축적한다.

    todo 1-5: 체결강도·프로그램매매 수급 게이트는 장중 히스토리가 없어 백테스트
    검증이 불가능하다. 매 거래일 장마감 후 REST 경로로 당일 데이터를 수집해
    `data/backtest_microstructure/`에 replay fixture 규약 파일로 남긴다.
    """

    def __init__(
        self,
        capture_service,
        universe_service=None,
        virtual_trade_service=None,
        stock_query_service=None,
        market_calendar_service=None,
        market_clock=None,
        scheduler_store=None,
        output_dir: str | Path = "data/backtest_microstructure",
        program_db_path: str | Path = "data/program_subscribe/program_trading.db",
        execution_strength_db_path: str | Path = "data/execution_strength/execution_strength.db",
        orderbook_db_path: str | Path = "data/orderbook_snapshots/orderbook_snapshots.db",
        max_codes: int = 40,
        logger=None,
        notification_service=None,
        quality_retry_attempts: int = 1,
        quality_retry_delay_sec: float = 15 * 60,
        stage2_stock_repository=None,
    ):
        super().__init__(
            mcs=market_calendar_service,
            market_clock=market_clock,
            logger=logger or logging.getLogger(__name__),
            worker_pool=None,
        )
        self._service = capture_service
        self._universe_service = universe_service
        self._virtual_trade_service = virtual_trade_service
        self._stock_query_service = stock_query_service
        self._output_dir = Path(output_dir)
        self._program_db_path = Path(program_db_path)
        self._execution_strength_db_path = Path(execution_strength_db_path)
        self._orderbook_db_path = Path(orderbook_db_path)
        self._max_codes = max_codes
        self._stage2_stock_repository = stage2_stock_repository
        self._notification_service = notification_service
        self._quality_retry_attempts = max(0, int(quality_retry_attempts))
        self._quality_retry_delay_sec = max(0.0, float(quality_retry_delay_sec))
        # 재시작 시 catch-up 중복 캡처 방지를 위해 "마지막 캡처 날짜"를 영속화한다.
        self._scheduler_store = scheduler_store
        self._state_key = "microstructure_capture_last_date"
        self._last_captured_date: Optional[str] = self._load_last_captured_date()
        self._progress = {
            "running": False,
            "last_captured_date": self._last_captured_date,
            "last_result": None,
        }

    @property
    def task_name(self) -> str:
        return "microstructure_capture"

    @property
    def _scheduler_label(self) -> str:
        return "MicrostructureCapture"

    # 시총갭 리포트(15:50)·기본 after-market 루프(15:41)와 클러스터링을 피하고
    # 당일 프로그램매매 daily REST 데이터가 정리된 뒤 실행한다.
    @property
    def _loop_cron_hour(self) -> int:
        return 16

    @property
    def _loop_cron_minute(self) -> int:
        return 5

    def get_progress(self) -> dict:
        return dict(self._progress)

    def _annotate_execution_strength_missing_reasons(
        self, payload: dict, trade_date: str
    ) -> None:
        """체결강도 결손 종목을 '미구독' vs '구독했는데 무틱' 으로 분류해 기록한다.

        체결강도·호가 시계열은 PRICE 체결 틱에 무임승차하므로 결손 원인이 두 가지다.
        장중 구독 태스크가 남긴 당일 PRICE 관측 기록이 있을 때만 분류하고, 없으면
        추측하지 않고 생략한다. (todo 1-5)
        """
        if self._scheduler_store is None:
            return
        metadata = payload.get("metadata") or {}
        fallback_codes = metadata.get("execution_strength_fallback_codes") or []
        if not fallback_codes:
            return
        try:
            raw = self._scheduler_store.load_keyed(price_observed_state_key(trade_date))
        except Exception as exc:
            self._logger.warning(f"{self.task_name}: PRICE 관측 기록 로드 실패 — {exc}")
            return
        if not raw:
            return
        observed = {code for code in str(raw).split(",") if code}
        quality = metadata.setdefault("quality", {})
        quality["execution_strength_missing_reasons"] = {
            code: ("subscribed_no_tick" if code in observed else "not_subscribed")
            for code in fallback_codes
        }

    def _load_last_captured_date(self) -> Optional[str]:
        if self._scheduler_store is None:
            return None
        try:
            return self._scheduler_store.load_keyed(self._state_key)
        except Exception as exc:
            self._logger.warning(f"{self.task_name}: 마지막 캡처 날짜 로드 실패 — {exc}")
            return None

    def _save_last_captured_date(self, date_str: str) -> None:
        if self._scheduler_store is None:
            return
        try:
            self._scheduler_store.save_keyed(self._state_key, date_str)
        except Exception as exc:
            self._logger.warning(f"{self.task_name}: 마지막 캡처 날짜 저장 실패 — {exc}")

    async def _resolve_codes(
        self, latest_trading_date: str
    ) -> tuple[list[str], dict[str, list[str]]]:
        """캡처 대상 종목: 보유 종목 우선 + Pool B 워치리스트, 중복 제거 후 cap + 소스 구분."""
        codes, sources = await resolve_capture_codes_with_sources(
            virtual_trade_service=self._virtual_trade_service,
            universe_service=self._universe_service,
            stock_query_service=self._stock_query_service,
            max_codes=self._max_codes,
            logger=self._logger,
            task_name=self.task_name,
        )
        if self._stage2_stock_repository is None:
            return codes, sources
        stage2_codes = [
            code for code in await self._resolve_stage2_codes(latest_trading_date)
            if code not in codes
        ]
        sources["minervini_stage2"] = stage2_codes
        return codes + stage2_codes, sources

    async def _resolve_stage2_codes(self, latest_trading_date: str) -> list[str]:
        """Minervini Stage2 전환 전략이 당일 장중에 스캔한 후보 (todo 1-8).

        라이브 전략은 직전 거래일 장마감 Stage2 목록을 스캔하므로 같은 시점 목록과
        같은 선별 함수를 쓴다. 이 보충분은 max_codes cap 밖이라 기존 코퍼스 폭을
        잠식하지 않고, 품질 게이트 분모에서도 빠진다.
        """
        try:
            _, items = await load_pit_stage2_items(
                self._stage2_stock_repository, latest_trading_date
            )
        except Exception as exc:
            self._logger.warning(f"{self.task_name}: Minervini Stage2 후보 조회 실패 — {exc}")
            return []
        selected = select_stage2_candidates(items, MinerviniStage2TransitionConfig())
        return [str(item["code"]) for item in selected]

    async def _on_market_closed(self, latest_trading_date: str) -> None:
        if not latest_trading_date:
            return
        if self._last_captured_date == latest_trading_date:
            self._logger.info(
                f"{self.task_name}: {latest_trading_date} 이미 캡처됨 — skip"
            )
            return
        codes, candidate_sources = await self._resolve_codes(latest_trading_date)
        if not codes:
            # 날짜를 저장하지 않아 이후 재실행(예: force) 시 재시도 여지를 남긴다.
            self._logger.warning(f"{self.task_name}: 캡처 대상 종목 없음 — skip")
            return
        program_source = (
            "program_db" if self._program_db_path.exists() else "daily_rest"
        )
        execution_strength_source = (
            "es_db" if self._execution_strength_db_path.exists() else "rest_scalar"
        )
        orderbook_source = (
            "orderbook_db" if self._orderbook_db_path.exists() else "none"
        )
        self._progress["running"] = True
        try:
            payload, quality_summary = await self._capture_with_quality_retry(
                codes=codes,
                latest_trading_date=latest_trading_date,
                program_source=program_source,
                execution_strength_source=execution_strength_source,
                orderbook_source=orderbook_source,
                candidate_sources=candidate_sources,
            )
            payload.setdefault("metadata", {})["quality_gate"] = {
                "valid_for_backtest": quality_summary["quality_gate_passed"],
                "passed": quality_summary["quality_gate_passed"],
                "issues": list(quality_summary["issues"]),
                "warnings": list(quality_summary["warnings"]),
                "intraday_coverage_pct": quality_summary["intraday_coverage_pct"],
                "invalid_minute_codes": quality_summary["invalid_minute_codes"],
                "program_overlay_coverage_pct": quality_summary["program_overlay_coverage_pct"],
                "program_db_coverage_pct": quality_summary["program_db_coverage_pct"],
                "program_intraday_db_coverage_pct": quality_summary[
                    "program_intraday_db_coverage_pct"
                ],
                "execution_strength_db_coverage_pct": quality_summary[
                    "execution_strength_db_coverage_pct"
                ],
                "orderbook_db_coverage_pct": quality_summary[
                    "orderbook_db_coverage_pct"
                ],
                "orderbook_sparse_codes": quality_summary["orderbook_sparse_codes"],
                "orderbook_min_rows_per_code": quality_summary[
                    "orderbook_min_rows_per_code"
                ],
            }
            self._annotate_execution_strength_missing_reasons(
                payload, latest_trading_date
            )
            self._service.write_overlay_files(payload, self._output_dir)
            self._last_captured_date = latest_trading_date
            self._save_last_captured_date(latest_trading_date)
            self._progress["last_captured_date"] = latest_trading_date
            metadata = payload.get("metadata") or {}
            quality = metadata.get("quality") or {}
            program_fallback_codes = metadata.get("program_fallback_codes") or []
            execution_strength_fallback_codes = (
                metadata.get("execution_strength_fallback_codes") or []
            )
            self._progress["last_result"] = {
                "codes": len(codes),
                "candidate_source_counts": {
                    source: len(source_codes)
                    for source, source_codes in candidate_sources.items()
                },
                "program_source": program_source,
                "row_counts": metadata.get("row_counts"),
                "program_fallback_codes": program_fallback_codes,
                "quality": quality,
                "quality_gate_passed": quality_summary["quality_gate_passed"],
                "quality_issues": quality_summary["issues"],
                "quality_warnings": quality_summary["warnings"],
                "intraday_coverage_pct": quality_summary["intraday_coverage_pct"],
                "invalid_minute_codes": quality_summary["invalid_minute_codes"],
                "execution_strength_coverage_pct": quality_summary["execution_strength_coverage_pct"],
                "program_overlay_coverage_pct": quality_summary["program_overlay_coverage_pct"],
                "program_db_coverage_pct": quality_summary["program_db_coverage_pct"],
                "program_intraday_db_coverage_pct": quality_summary[
                    "program_intraday_db_coverage_pct"
                ],
                "execution_strength_source": execution_strength_source,
                "execution_strength_fallback_codes": execution_strength_fallback_codes,
                "execution_strength_db_coverage_pct": quality_summary["execution_strength_db_coverage_pct"],
                "orderbook_source": orderbook_source,
                "orderbook_fallback_codes": metadata.get("orderbook_fallback_codes") or [],
                "orderbook_db_coverage_pct": quality_summary["orderbook_db_coverage_pct"],
                "orderbook_sparse_codes": quality_summary["orderbook_sparse_codes"],
            }
            if not quality_summary["quality_gate_passed"] or quality_summary["warnings"]:
                status = "실패" if not quality_summary["quality_gate_passed"] else "경고"
                self._logger.warning(
                    f"{self.task_name}: {latest_trading_date} 캡처 품질 {status} "
                    f"(issues={quality_summary['issues']}, "
                    f"warnings={quality_summary['warnings']}, "
                    f"intraday={quality_summary['intraday_coverage_pct']:.1f}%, "
                    f"program={quality_summary['program_overlay_coverage_pct']:.1f}%, "
                    f"program_db={format_optional_pct(quality_summary['program_db_coverage_pct'])}, "
                    f"program_intraday={format_optional_pct(quality_summary['program_intraday_db_coverage_pct'])}, "
                    f"orderbook_db={format_optional_pct(quality_summary['orderbook_db_coverage_pct'])})"
                )
                await self._emit_quality_gate_warning(latest_trading_date, quality_summary)
            self._logger.info(
                f"{self.task_name}: {latest_trading_date} 캡처 완료 "
                f"(codes={len(codes)}, program_source={program_source}, "
                f"program_fallback={len(program_fallback_codes)}, "
                f"execution_strength_source={execution_strength_source}, "
                f"execution_strength_fallback={len(execution_strength_fallback_codes)}, "
                f"empty_minutes={len(quality.get('empty_minute_codes') or [])})"
            )
        except Exception as exc:
            self._logger.error(f"{self.task_name}: 캡처 실패 — {exc}", exc_info=True)
            self._progress["last_result"] = {"error": str(exc)}
        finally:
            self._progress["running"] = False

    async def _capture_with_quality_retry(
        self,
        *,
        codes: list[str],
        latest_trading_date: str,
        program_source: str,
        execution_strength_source: str,
        orderbook_source: str,
        candidate_sources: dict[str, list[str]] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        payload = await self._capture_once(
            codes=codes,
            latest_trading_date=latest_trading_date,
            program_source=program_source,
            execution_strength_source=execution_strength_source,
            orderbook_source=orderbook_source,
            candidate_sources=candidate_sources,
        )
        quality_summary = summarize_capture_quality(payload, fallback_codes=codes)

        for attempt in range(self._quality_retry_attempts):
            if "intraday_coverage_below_threshold" not in quality_summary["issues"]:
                break
            self._logger.warning(
                f"{self.task_name}: {latest_trading_date} intraday 분봉 품질 낮음 "
                f"(intraday={quality_summary['intraday_coverage_pct']:.1f}%) — "
                f"{self._quality_retry_delay_sec:.0f}초 후 재시도 "
                f"({attempt + 1}/{self._quality_retry_attempts})"
            )
            await asyncio.sleep(self._quality_retry_delay_sec)
            payload = await self._capture_once(
                codes=codes,
                latest_trading_date=latest_trading_date,
                program_source=program_source,
                execution_strength_source=execution_strength_source,
                orderbook_source=orderbook_source,
                candidate_sources=candidate_sources,
            )
            quality_summary = summarize_capture_quality(payload, fallback_codes=codes)

        return payload, quality_summary

    async def _capture_once(
        self,
        *,
        codes: list[str],
        latest_trading_date: str,
        program_source: str,
        execution_strength_source: str,
        orderbook_source: str,
        candidate_sources: dict[str, list[str]] | None = None,
    ) -> dict[str, Any]:
        session_window = {}
        if self._market_clock is not None:
            # 수능일 등 날짜별 임시 거래시간이면 캡처 구간도 그날의 정규장에 맞춘다.
            start_hhmmss, end_hhmmss = self._market_clock.get_regular_session_hhmmss(
                datetime.strptime(latest_trading_date, "%Y%m%d")
            )
            session_window = {"start_hhmmss": start_hhmmss, "end_hhmmss": end_hhmmss}
        return await self._service.capture(
            codes=codes,
            date_ymd=latest_trading_date,
            **session_window,
            program_source=program_source,
            execution_strength_source=execution_strength_source,
            orderbook_source=orderbook_source,
            candidate_sources=candidate_sources,
        )

    async def _emit_quality_gate_warning(
        self,
        latest_trading_date: str,
        quality_summary: dict[str, Any],
    ) -> None:
        if not self._notification_service:
            return
        empty_minute_codes = quality_summary.get("empty_minute_codes") or []
        invalid_minute_codes = quality_summary.get("invalid_minute_codes") or []
        stale_minute_rows_dropped = quality_summary.get("stale_minute_rows_dropped") or 0
        stale_minute_rows_dropped_by_code = (
            quality_summary.get("stale_minute_rows_dropped_by_code") or {}
        )
        program_fallback_codes = quality_summary.get("program_fallback_codes") or []
        empty_detail = _format_code_list(empty_minute_codes)
        stale_detail = _format_stale_by_code(stale_minute_rows_dropped_by_code)
        await self._notification_service.emit(
            NotificationCategory.BACKGROUND,
            NotificationLevel.WARNING,
            (
                "Microstructure 캡처 품질 게이트 실패"
                if quality_summary.get("issues")
                else "Microstructure 캡처 품질 경고"
            ),
            f"{latest_trading_date}: "
            f"intraday={quality_summary['intraday_coverage_pct']:.1f}%, "
            f"program={quality_summary['program_overlay_coverage_pct']:.1f}%, "
            f"program_db={format_optional_pct(quality_summary['program_db_coverage_pct'])}, "
            f"program_intraday={format_optional_pct(quality_summary['program_intraday_db_coverage_pct'])}, "
            f"orderbook_db={format_optional_pct(quality_summary['orderbook_db_coverage_pct'])}, "
            f"empty_minutes={len(empty_minute_codes)}{empty_detail}, "
            f"invalid_minutes={len(invalid_minute_codes)}{_format_code_list(invalid_minute_codes)}, "
            f"stale_dropped={stale_minute_rows_dropped}{stale_detail}",
            metadata={
                "alert_type": "microstructure_capture_quality_gate",
                "trade_date": latest_trading_date,
                "codes": quality_summary["codes"],
                "issues": quality_summary["issues"],
                "warnings": quality_summary["warnings"],
                "intraday_coverage_pct": quality_summary["intraday_coverage_pct"],
                "execution_strength_coverage_pct": quality_summary["execution_strength_coverage_pct"],
                "program_overlay_coverage_pct": quality_summary["program_overlay_coverage_pct"],
                "program_db_coverage_pct": quality_summary["program_db_coverage_pct"],
                "program_intraday_db_coverage_pct": quality_summary[
                    "program_intraday_db_coverage_pct"
                ],
                "orderbook_db_coverage_pct": quality_summary["orderbook_db_coverage_pct"],
                "orderbook_sparse_codes": quality_summary["orderbook_sparse_codes"],
                "empty_minute_codes": empty_minute_codes,
                "invalid_minute_codes": invalid_minute_codes,
                "stale_minute_rows_dropped": stale_minute_rows_dropped,
                "stale_minute_rows_dropped_by_code": stale_minute_rows_dropped_by_code,
                "program_fallback_codes": program_fallback_codes,
            },
        )


def _format_code_list(codes: list[str], *, limit: int = 8) -> str:
    if not codes:
        return ""
    visible = [str(code) for code in codes[:limit]]
    suffix = "" if len(codes) <= limit else f", +{len(codes) - limit}"
    return f" [{','.join(visible)}{suffix}]"


def _format_stale_by_code(stale_by_code: dict[str, int], *, limit: int = 8) -> str:
    if not stale_by_code:
        return ""
    items = list(stale_by_code.items())[:limit]
    visible = [f"{code}:{count}" for code, count in items]
    suffix = "" if len(stale_by_code) <= limit else f", +{len(stale_by_code) - limit}"
    return f" [{','.join(visible)}{suffix}]"
