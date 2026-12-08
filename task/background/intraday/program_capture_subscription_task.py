"""장중 캡처 후보 종목 프로그램매매 WS 구독 태스크."""
from __future__ import annotations

import asyncio
import logging
from typing import Dict, List, Optional

from interfaces.schedulable_task import SchedulableTask, TaskPriority, TaskState
from repositories.streaming_stock_repo import StreamingStockRepo, StreamingType
from services.subscription_policy import SubscriptionPriority
from task.background.capture_candidates import (
    price_observed_state_key,
    resolve_capture_codes,
)


class ProgramCaptureSubscriptionTask(SchedulableTask):
    """캡처 후보를 순환 구독해 PT·체결강도·최우선 호가 시계열을 축적한다.

    todo 1-5: 캡처 코퍼스의 program overlay가 daily_rest(일 단위 aggregate)에
    의존하는 한계 보완 — 장중 프로그램 순매수 시계열은 pt_history(WS 수신 DB)에만
    쌓이는데 구독이 수동 UI 종목뿐이라 후보 종목 데이터가 축적되지 않았다.

    안전 설계:
      - SubscriptionPriority.LOW → 트레이딩용 price 구독(HIGH/MEDIUM)을 밀어내지
        않으며, 30분마다 제한된 묶음을 순환한다.
      - 모든 후보에 PRICE를 동반 구독해 체결강도·최우선 호가 커버리지를 보장하고,
        프로그램매매 tick이 없는 우선주는 PRICE 전용으로 수집한다.
      - 수동 UI로 이미 PT desired인 종목은 대상에서 제외해 해지/영속 상태 간섭을 막는다.
      - 구독 목록을 scheduler_store에 영속화 — 크래시 잔재를 재시작 시 카테고리로
        재편입한 뒤 해지해 pt_subscriptions 영구 오염을 방지한다.
    """

    CATEGORY_KEY = "microstructure_capture"
    PRICE_CATEGORY_KEY = "microstructure_capture_price"
    CHECK_INTERVAL_SEC = 60
    ROTATION_INTERVAL_MINUTES = 30
    MAX_CODES = 10  # 캡처용 상한 (트레이딩 슬롯 여유 보존)
    MANUAL_PT_RETAIN_CODES = 2
    MANUAL_PT_YIELD_MAX_CODES = 4
    CAPTURE_END_HOUR = 15
    CAPTURE_END_MINUTE = 20

    def __init__(
        self,
        *,
        subscription_policy,
        streaming_stock_repo=None,
        streaming_service=None,
        universe_service=None,
        virtual_trade_service=None,
        stock_query_service=None,
        market_calendar_service=None,
        market_clock=None,
        scheduler_store=None,
        max_codes: Optional[int] = None,
        check_interval_sec: Optional[int] = None,
        rotation_interval_minutes: Optional[int] = None,
        logger=None,
    ) -> None:
        self._policy = subscription_policy
        self._streaming_stock_repo = streaming_stock_repo
        self._streaming_service = streaming_service
        self._universe_service = universe_service
        self._virtual_trade_service = virtual_trade_service
        self._stock_query_service = stock_query_service
        self._mcs = market_calendar_service
        self._market_clock = market_clock
        self._scheduler_store = scheduler_store
        self._max_codes = max_codes if max_codes is not None else self.MAX_CODES
        self._check_interval_sec = check_interval_sec or self.CHECK_INTERVAL_SEC
        self._rotation_interval_minutes = (
            rotation_interval_minutes or self.ROTATION_INTERVAL_MINUTES
        )
        self._logger = logger or logging.getLogger(__name__)
        self._state = TaskState.IDLE
        self._tasks: List[asyncio.Task] = []
        self._state_key = "program_capture_subscribed_codes"
        self._price_state_key = "price_capture_subscribed_codes"
        self._synced_date: Optional[str] = None
        self._synced_codes: List[str] = []
        self._synced_pt_codes: List[str] = []
        self._synced_price_codes: List[str] = []
        self._synced_window: Optional[str] = None
        self._candidate_count = 0
        self._adopted = False  # 프로세스 시작 후 store 잔재 재편입 1회 수행 여부
        self._last_candidates: List[str] = []
        self._observed_date: Optional[str] = None
        self._observed_price_codes: set = set()

    @property
    def task_name(self) -> str:
        return "program_capture_subscription"

    @property
    def priority(self) -> TaskPriority:
        return TaskPriority.LOW

    @property
    def state(self) -> TaskState:
        return self._state

    async def start(self) -> None:
        if any(not task.done() for task in self._tasks):
            return
        if self._state == TaskState.STOPPED:
            self._state = TaskState.IDLE
        self._tasks.append(asyncio.create_task(self._loop()))

    async def stop(self) -> None:
        for task in self._tasks:
            if not task.done():
                task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        self._state = TaskState.STOPPED

    async def suspend(self) -> None:
        if self._state == TaskState.RUNNING:
            self._state = TaskState.SUSPENDED

    async def resume(self) -> None:
        if self._state == TaskState.SUSPENDED:
            self._state = TaskState.IDLE

    def get_progress(self) -> Dict:
        return {
            "running": self._state == TaskState.RUNNING,
            "synced_date": self._synced_date,
            "synced_codes": list(self._synced_codes),
            "synced_pt_codes": list(self._synced_pt_codes),
            "synced_price_codes": list(self._synced_price_codes),
            "rotation_window": self._synced_window,
            "candidate_count": self._candidate_count,
        }

    @staticmethod
    def _is_preferred_stock_code(code: str) -> bool:
        """국내 6자리 종목코드 중 끝자리가 0이 아닌 우선주를 판별한다."""
        normalized = str(code).strip()
        return len(normalized) == 6 and normalized.isdigit() and normalized[-1] != "0"

    async def _loop(self) -> None:
        while True:
            try:
                if self._state != TaskState.SUSPENDED:
                    self._state = TaskState.RUNNING
                    try:
                        await self._tick()
                    finally:
                        if self._state == TaskState.RUNNING:
                            self._state = TaskState.IDLE
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._logger.error(f"{self.task_name}: loop error — {exc}", exc_info=True)
            await asyncio.sleep(self._check_interval_sec)

    async def _tick(self) -> None:
        if self._policy is None or self._market_clock is None:
            return
        if not self._adopted:
            stored = self._load_stored_codes()
            stored_price = self._load_stored_codes(self._price_state_key)
            if stored:
                # 크래시/재시작 잔재 재편입 — 이후 sync가 카테고리를 교체/해지하며 정리한다.
                await self._policy.sync_subscriptions(
                    stored, self.CATEGORY_KEY,
                    SubscriptionPriority.LOW, StreamingType.PROGRAM_TRADING,
                )
                self._synced_codes = stored
                self._synced_pt_codes = stored
            if stored_price:
                await self._policy.sync_subscriptions(
                    stored_price, self.PRICE_CATEGORY_KEY,
                    SubscriptionPriority.LOW, StreamingType.UNIFIED_PRICE,
                )
                self._synced_price_codes = stored_price
                self._synced_codes = list(dict.fromkeys(stored + stored_price))
            await self._prune_orphan_pt_desired(stored)
            self._adopted = True

        now = self._market_clock.get_current_kst_time()
        capture_open = (
            await self._is_market_open_now()
            and (now.hour, now.minute) < (self.CAPTURE_END_HOUR, self.CAPTURE_END_MINUTE)
        )
        if capture_open:
            today = self._market_clock.get_current_kst_date_str()
            rotation_window = self._rotation_window_key(today, now)
            if self._synced_window == rotation_window:
                if self._candidate_count:
                    await self._yield_manual_pt_slots()
                self._observe_price_subscribed(today)
                return
            codes = await self._resolve_target_codes()
            self._candidate_count = len(codes)
            self._last_candidates = list(codes)
            self._observe_price_subscribed(today)
            if codes:
                await self._yield_manual_pt_slots()
            batch_limit = self._get_available_batch_limit()
            codes = self._select_rotation_batch(codes, now, max_codes=batch_limit)
            pt_codes = [code for code in codes if not self._is_preferred_stock_code(code)]
            price_codes = list(codes)
            await self._policy.sync_subscriptions(
                pt_codes, self.CATEGORY_KEY,
                SubscriptionPriority.LOW, StreamingType.PROGRAM_TRADING,
            )
            await self._policy.sync_subscriptions(
                price_codes, self.PRICE_CATEGORY_KEY,
                SubscriptionPriority.LOW, StreamingType.UNIFIED_PRICE,
            )
            self._synced_date = today
            self._synced_codes = codes
            self._synced_pt_codes = pt_codes
            self._synced_price_codes = price_codes
            self._synced_window = rotation_window
            self._save_codes(pt_codes)
            self._save_codes(price_codes, self._price_state_key)
            self._logger.info(
                f"{self.task_name}: {today} 캡처 후보 순환 동기화 — "
                f"PT {len(pt_codes)}종목, PRICE {len(price_codes)}종목, "
                f"전체 후보 {self._candidate_count}종목"
            )
        elif self._synced_codes or self._get_paused_manual_pt():
            await self._policy.sync_subscriptions(
                [], self.CATEGORY_KEY,
                SubscriptionPriority.LOW, StreamingType.PROGRAM_TRADING,
            )
            await self._policy.sync_subscriptions(
                [], self.PRICE_CATEGORY_KEY,
                SubscriptionPriority.LOW, StreamingType.UNIFIED_PRICE,
            )
            self._synced_date = None
            self._synced_codes = []
            self._synced_pt_codes = []
            self._synced_price_codes = []
            self._synced_window = None
            self._candidate_count = 0
            self._save_codes([])
            self._save_codes([], self._price_state_key)
            await self._restore_manual_pt_slots()
            self._logger.info(f"{self.task_name}: 캡처 종료 — 후보 순환 구독 해지")

    def _get_paused_manual_pt(self) -> set[str]:
        getter = getattr(self._streaming_stock_repo, "get_capture_paused_manual_pt", None)
        paused = getter() if callable(getter) else set()
        return paused if isinstance(paused, set) else set()

    async def _yield_manual_pt_slots(self) -> None:
        if self._streaming_stock_repo is None or self._streaming_service is None:
            return
        desired = self._streaming_stock_repo.get_desired(StreamingType.PROGRAM_TRADING)
        sources = self._streaming_stock_repo.get_pt_subscription_sources()
        manual = sorted(code for code in desired if sources.get(code) == "manual")
        targets = set(manual[
            self.MANUAL_PT_RETAIN_CODES:
            self.MANUAL_PT_RETAIN_CODES + self.MANUAL_PT_YIELD_MAX_CODES
        ])
        paused = self._get_paused_manual_pt() & targets
        active = self._streaming_stock_repo.get_active(StreamingType.PROGRAM_TRADING)
        for code in sorted(targets):
            if code in paused and code not in active:
                continue
            newly_paused = code not in paused
            paused.add(code)
            self._streaming_stock_repo.set_capture_paused_manual_pt(paused)
            if code in active:
                try:
                    if not await self._streaming_service.unsubscribe_program_trading(code):
                        if newly_paused:
                            paused.discard(code)
                            self._streaming_stock_repo.set_capture_paused_manual_pt(paused)
                        continue
                    await self._streaming_stock_repo.mark_inactive(code, StreamingType.PROGRAM_TRADING)
                except Exception as exc:
                    self._logger.warning(f"{self.task_name}: 수동 PT 양보 실패 {code} — {exc}")
                    if newly_paused:
                        paused.discard(code)
                        self._streaming_stock_repo.set_capture_paused_manual_pt(paused)
                    continue

    async def _restore_manual_pt_slots(self) -> None:
        if self._streaming_stock_repo is None:
            return
        paused = self._get_paused_manual_pt()
        # 장 마감 후에는 다음 개장 시 워치독이 desired 목록에서 복원한다.
        if not await self._is_market_open_now() or self._streaming_service is None:
            self._streaming_stock_repo.set_capture_paused_manual_pt(set())
            return
        desired = self._streaming_stock_repo.get_desired(StreamingType.PROGRAM_TRADING)
        for code in sorted(paused & desired):
            try:
                sent = await self._streaming_service.subscribe_program_trading(code)
                if sent and await self._streaming_service.wait_program_trading_ack(code):
                    await self._streaming_stock_repo.mark_active(code, StreamingType.PROGRAM_TRADING)
            except Exception as exc:
                self._logger.warning(f"{self.task_name}: 수동 PT 복원 실패 {code} — {exc}")
        self._streaming_stock_repo.set_capture_paused_manual_pt(set())

    def _observe_price_subscribed(self, today: str) -> None:
        """캡처 후보 중 PRICE 구독이 실제로 활성인 종목을 당일 누적 기록한다.

        체결강도·호가 시계열은 기존 PRICE 체결 틱에 무임승차하므로, 결손 종목이
        '캡처 후보인데 PRICE 미구독' 인지 '구독했는데 무틱' 인지는 구독 상태를
        남기지 않으면 사후 구분이 불가능하다. (todo 1-5)
        """
        if not self._last_candidates or self._policy is None:
            return
        try:
            status = self._policy.get_status()
        except Exception as exc:
            self._logger.warning(f"{self.task_name}: 구독 현황 조회 실패 — {exc}")
            return
        active = status.get("active_codes_price") if isinstance(status, dict) else None
        if not isinstance(active, (list, set, tuple)):
            return
        if self._observed_date != today:
            self._observed_date = today
            self._observed_price_codes = set()
        observed = self._observed_price_codes | (set(self._last_candidates) & set(active))
        if observed == self._observed_price_codes:
            return
        self._observed_price_codes = observed
        self._save_codes(sorted(observed), price_observed_state_key(today))

    async def _prune_orphan_pt_desired(self, owned_codes: List[str]) -> None:
        """재시작 시 소유자가 없는 PT desired 잔재를 정리한다 (수동 구독은 보존)."""
        if self._streaming_stock_repo is None:
            return
        try:
            pruned = await self._streaming_stock_repo.prune_orphan_pt_desired(owned_codes)
        except Exception as exc:
            self._logger.warning(f"{self.task_name}: PT desired 잔재 정리 실패 — {exc}")
            return
        if pruned:
            self._logger.info(
                f"{self.task_name}: PT desired 잔재 {len(pruned)}종목 정리 — {pruned}"
            )

    async def _is_market_open_now(self) -> bool:
        now = self._market_clock.get_current_kst_time()
        if not self._market_clock.is_market_operating_hours(now):
            return False
        if self._mcs is not None:
            try:
                if not await self._mcs.is_business_day(now.strftime("%Y%m%d")):
                    return False
            except Exception:
                return False
        return True

    async def _resolve_target_codes(self) -> List[str]:
        codes = await resolve_capture_codes(
            virtual_trade_service=self._virtual_trade_service,
            universe_service=self._universe_service,
            stock_query_service=self._stock_query_service,
            max_codes=None,
            logger=self._logger,
            task_name=self.task_name,
        )
        already_desired: set = set()
        pt_sources: dict = {}
        if self._streaming_stock_repo is not None:
            try:
                already_desired = set(
                    self._streaming_stock_repo.get_desired(StreamingType.PROGRAM_TRADING)
                )
                pt_sources = self._streaming_stock_repo.get_pt_subscription_sources()
            except Exception as exc:
                self._logger.warning(f"{self.task_name}: PT desired 조회 실패 — {exc}")
        # 수동 UI 구독만 제외한다. program/legacy 출처까지 빼면 우리가 올린 desired가
        # 후보에서 영구 제외돼 어떤 카테고리도 소유하지 않는 잔재로 굳는다.
        manual_desired = {
            code for code in already_desired
            if pt_sources.get(code) == StreamingStockRepo.SOURCE_MANUAL
        }
        return [
            code for code in codes
            if code not in manual_desired
        ]

    def _rotation_window_key(self, date: str, now) -> str:
        market_minutes = max(0, now.hour * 60 + now.minute - 9 * 60)
        return f"{date}:{market_minutes // self._rotation_interval_minutes}"

    def _get_available_batch_limit(self) -> int:
        """PRICE+PT 두 슬롯을 쓰는 일반주 기준으로 안전한 캡처 수를 계산한다."""
        budget_getter = getattr(self._policy, "get_replacement_slot_budget", None)
        if not callable(budget_getter):
            return self._max_codes
        try:
            slot_budget = budget_getter({self.CATEGORY_KEY, self.PRICE_CATEGORY_KEY})
        except Exception as exc:
            self._logger.warning(f"{self.task_name}: 구독 슬롯 예산 조회 실패 — {exc}")
            return self._max_codes
        if not isinstance(slot_budget, int) or isinstance(slot_budget, bool):
            return self._max_codes
        return min(self._max_codes, max(0, slot_budget // 2))

    def _select_rotation_batch(self, codes: List[str], now, max_codes: Optional[int] = None) -> List[str]:
        limit = self._max_codes if max_codes is None else max(0, max_codes)
        if limit == 0:
            return []
        if len(codes) <= limit:
            return list(codes)
        market_minutes = max(0, now.hour * 60 + now.minute - 9 * 60)
        window = market_minutes // self._rotation_interval_minutes
        start = (window * limit) % len(codes)
        return [codes[(start + offset) % len(codes)] for offset in range(limit)]

    def _load_stored_codes(self, state_key: Optional[str] = None) -> List[str]:
        if self._scheduler_store is None:
            return []
        try:
            raw = self._scheduler_store.load_keyed(state_key or self._state_key)
        except Exception as exc:
            self._logger.warning(f"{self.task_name}: 구독 목록 로드 실패 — {exc}")
            return []
        if not raw:
            return []
        codes = [code for code in str(raw).split(",") if code]
        if state_key in (None, self._state_key):
            return [code for code in codes if not self._is_preferred_stock_code(code)]
        if state_key == self._price_state_key:
            return codes
        return codes

    def _save_codes(self, codes: List[str], state_key: Optional[str] = None) -> None:
        if self._scheduler_store is None:
            return
        try:
            self._scheduler_store.save_keyed(state_key or self._state_key, ",".join(codes))
        except Exception as exc:
            self._logger.warning(f"{self.task_name}: 구독 목록 저장 실패 — {exc}")
