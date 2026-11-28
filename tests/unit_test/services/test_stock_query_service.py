import io
import sys
import unittest
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from services.stock_query_service import StockQueryService
from common.types import ResCommonResponse, ResTopMarketCapApiItem, ResStockFullInfoApiOutput, ErrorCode, ResBasicStockInfo, ResFluctuation


# 모든 테스트를 하나의 AsyncioTestCase 클래스 내에 통합합니다.
# asyncSetUp 메서드가 모든 비동기 테스트 케이스에 대해 올바르게 mock 객체를 초기화하도록 합니다.
# 동기 메서드(_get_sign_from_code)도 이 클래스 내에서 테스트할 수 있습니다.
class TestDataHandlers(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        """
        각 테스트 메서드 실행 전에 필요한 Mock 객체와 DataHandlers 인스턴스를 초기화합니다.
        unittest.IsolatedAsyncioTestCase는 이 asyncSetUp을 각 async/sync 테스트 전에 실행합니다.
        """
        self.mock_logger = MagicMock()
        self.mock_market_clock = MagicMock()
        self.mock_market_clock.async_sleep = AsyncMock()
        self.mock_market_clock.get_regular_session_hhmmss.return_value = ("090000", "153000")
        self.mock_indicator_service = AsyncMock()
        self.mock_broker = AsyncMock()
        self.mock_market_data_service = AsyncMock()
        self.mock_market_data_service._env = AsyncMock()
        self.mock_streaming_logger = MagicMock()
        self._original_stdout = sys.stdout

        self.stockQueryService = StockQueryService(
            market_data_service=self.mock_market_data_service, 
            logger=self.mock_logger, market_clock=self.mock_market_clock, indicator_service=self.mock_indicator_service,
            broker_api_wrapper=self.mock_broker,
            streaming_logger=self.mock_streaming_logger,
        )

    def _create_dummy_stock_info(self, overrides=None):
        base_fields = {name: "0" for name in ResStockFullInfoApiOutput.model_fields}
        if overrides:
            base_fields.update(overrides)
        return ResStockFullInfoApiOutput.model_validate(base_fields)

    # --- _get_sign_from_code 함수 테스트 (Synchronous) ---
    def test_get_sign_from_code_plus(self):
        self.assertEqual(self.stockQueryService._get_sign_from_code('1'), "+")
        self.assertEqual(self.stockQueryService._get_sign_from_code('2'), "+")

    def test_get_sign_from_code_minus(self):
        self.assertEqual(self.stockQueryService._get_sign_from_code('4'), "-")
        self.assertEqual(self.stockQueryService._get_sign_from_code('5'), "-")

    def test_get_sign_from_code_no_sign(self):
        self.assertEqual(self.stockQueryService._get_sign_from_code('3'), "")
        self.assertEqual(self.stockQueryService._get_sign_from_code('9'), "")
        self.assertEqual(self.stockQueryService._get_sign_from_code('ABC'), "")

    # --- get_multi_price 함수 테스트 ---
    async def test_get_multi_price(self):
        """get_multi_price 위임 테스트"""
        codes = ["005930", "000660"]
        expected = ResCommonResponse(rt_cd="0", msg1="OK", data=[])
        self.mock_market_data_service.get_multi_price.return_value = expected
        
        result = await self.stockQueryService.get_multi_price(codes)
        
        self.mock_market_data_service.get_multi_price.assert_awaited_once_with(codes)
        self.assertEqual(result, expected)

    # --- handle_get_current_stock_price 함수 테스트 ---
    async def test_handle_get_current_stock_price_success(self):
        # ResStockFullInfoApiOutput 객체로 감싸서 반환해야 함
        mock_output = self._create_dummy_stock_info({
            "stck_prpr": "75000",
            "stck_shrn_iscd": "005930",
            "prdy_vrss": "1000",
            "prdy_vrss_sign": "2",
            "prdy_ctrt": "1.35"
        })

        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={"output": mock_output}
        )

        await self.stockQueryService.handle_get_current_stock_price("005930")
        self.mock_logger.info.assert_called()
        self.assertIn("현재가 및 상세 정보 조회 성공", self.mock_logger.info.call_args[0][0])

    async def test_handle_get_current_stock_price_failure_rt_cd(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="1",
            msg1="실패",
            data={"stck_prpr": "75000", "stck_shrn_iscd": "005930"}
        )

        await self.stockQueryService.handle_get_current_stock_price("005930")
        self.mock_logger.error.assert_called()
        self.mock_streaming_logger.log_missing_reason.assert_called_once_with("005930", "rest_failed")
        self.assertIn("현재가 및 상세 정보 조회 실패", self.mock_logger.error.call_args[0][0])

    async def test_handle_get_current_stock_price_none_response(self):
        """handle_get_current_stock_price: 응답이 None일 때 (Line 80 coverage)"""
        self.mock_market_data_service.get_current_price.return_value = None
        
        result = await self.stockQueryService.handle_get_current_stock_price("005930")
        
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.assertEqual(result.msg1, "응답 없음")
        self.mock_logger.error.assert_called()

    async def test_handle_get_current_stock_price_parsing_error(self):
        """handle_get_current_stock_price에서 응답 데이터 파싱 오류 테스트"""
        # Arrange
        # output이 ResStockFullInfoApiOutput이 아닌 경우
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={"output": {"some_unexpected": "data"}}
        )

        # Act
        result = await self.stockQueryService.handle_get_current_stock_price("005930")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.PARSING_ERROR.value)
        self.assertIn("잘못된 응답 데이터 타입 또는 output 없음", result.msg1)
        self.mock_logger.error.assert_called()

    # --- get_current_price 함수 테스트 ---
    async def test_get_current_price_success(self):
        """get_current_price 성공 케이스 테스트"""
        # Arrange
        expected_response = ResCommonResponse(rt_cd="0", msg1="정상", data={"stck_prpr": "10000"})
        self.mock_market_data_service.get_current_price.return_value = expected_response

        # Act
        result = await self.stockQueryService.get_current_price("005930")

        # Assert
        from common.types import Exchange
        self.mock_market_data_service.get_current_price.assert_awaited_once_with(
            "005930", exchange=Exchange.KRX, count_stats=True, caller="unknown", force_fresh=False
        )
        self.assertEqual(result, expected_response)

    async def test_get_current_price_failure(self):
        """get_current_price 실패 케이스 테스트"""
        # Arrange
        expected_response = ResCommonResponse(rt_cd="1", msg1="실패", data=None)
        self.mock_market_data_service.get_current_price.return_value = expected_response

        # Act
        result = await self.stockQueryService.get_current_price("005930")

        # Assert
        from common.types import Exchange
        self.mock_market_data_service.get_current_price.assert_awaited_once_with(
            "005930", exchange=Exchange.KRX, count_stats=True, caller="unknown", force_fresh=False
        )
        self.assertEqual(result, expected_response)

    # --- get_current_price snapshot-first 테스트 ---

    def _make_fresh_snap(self, price="75000", acml_vol=1000000, acml_tr_pbmn=5000000000, age_sec=0.0):
        import time
        return {
            "price": price,
            "change": "500",
            "rate": "0.67",
            "sign": "2",
            "acml_vol": acml_vol,
            "acml_tr_pbmn": acml_tr_pbmn,
            "received_at": time.time() - age_sec,
            "latency_sec": 0.01,
            "quality_status": "ok",
            "quality_reason": "ok",
        }

    def _setup_sqs_with_pss(self, snap=None, snapshot_max_age_sec=5.0):
        from unittest.mock import MagicMock
        mock_pss = MagicMock()
        mock_pss.get_cached_price.return_value = snap
        mock_pss.get_subscription_age.return_value = snapshot_max_age_sec + 1.0
        mock_pss.cache_price_snapshot = MagicMock()
        self.stockQueryService.price_stream_service = mock_pss
        self.stockQueryService._snapshot_max_age_sec = snapshot_max_age_sec
        return mock_pss

    async def test_get_current_price_snapshot_hit_skips_rest(self):
        """신선한 snapshot → REST 호출 0회, snapshot 값 반환."""
        from common.types import Exchange
        snap = self._make_fresh_snap(price="75000", acml_vol=500000, acml_tr_pbmn=3000000000)
        mock_pss = self._setup_sqs_with_pss(snap=snap)

        result = await self.stockQueryService.get_current_price("005930")

        self.mock_market_data_service.get_current_price.assert_not_awaited()
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        output = result.data["output"]
        self.assertEqual(output.stck_prpr, "75000")
        self.assertEqual(output.acml_vol, "500000")
        self.assertEqual(output.acml_tr_pbmn, "3000000000")

    async def test_get_current_price_snapshot_hit_increments_counter(self):
        """snapshot hit 시 _price_lookup_stats['snapshot_hit'] 증가."""
        snap = self._make_fresh_snap()
        self._setup_sqs_with_pss(snap=snap)
        before = self.stockQueryService._price_lookup_stats["snapshot_hit"]

        await self.stockQueryService.get_current_price("005930")

        self.assertEqual(self.stockQueryService._price_lookup_stats["snapshot_hit"], before + 1)

    async def test_get_current_price_nxt_bypasses_fresh_snapshot(self):
        """exchange=NXT → snapshot 캐시(종목코드 단위)를 우회하고 REST로 직행."""
        from common.types import Exchange
        snap = self._make_fresh_snap(price="75000")
        self._setup_sqs_with_pss(snap=snap)

        await self.stockQueryService.get_current_price("005930", exchange=Exchange.NXT)

        self.mock_market_data_service.get_current_price.assert_awaited_once()
        kwargs = self.mock_market_data_service.get_current_price.await_args.kwargs
        self.assertEqual(kwargs["exchange"], Exchange.NXT)
        self.assertTrue(kwargs["force_fresh"])

    async def test_get_current_price_un_bypasses_fresh_snapshot(self):
        """exchange=UN(통합)도 거래소별 값이 필요하므로 snapshot 우회."""
        from common.types import Exchange
        snap = self._make_fresh_snap(price="75000")
        self._setup_sqs_with_pss(snap=snap)

        await self.stockQueryService.get_current_price("005930", exchange=Exchange.UN)

        self.mock_market_data_service.get_current_price.assert_awaited_once()
        self.assertTrue(self.mock_market_data_service.get_current_price.await_args.kwargs["force_fresh"])

    async def test_get_current_price_krx_still_uses_fresh_snapshot(self):
        """기본 KRX 경로는 기존대로 snapshot hit 유지 (회귀 방지)."""
        from common.types import Exchange
        snap = self._make_fresh_snap(price="75000")
        self._setup_sqs_with_pss(snap=snap)

        result = await self.stockQueryService.get_current_price("005930", exchange=Exchange.KRX)

        self.mock_market_data_service.get_current_price.assert_not_awaited()
        self.assertEqual(result.data["output"].stck_prpr, "75000")

    async def test_get_current_price_nxt_does_not_backfill_snapshot(self):
        """NXT 응답을 종목코드 단위 snapshot에 backfill하면 KRX 값이 오염되므로 금지."""
        from common.types import Exchange
        mock_pss = self._setup_sqs_with_pss(snap=None)
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value,
            msg1="정상",
            data={"output": self._create_dummy_stock_info({"stck_prpr": "252000"})},
        )

        await self.stockQueryService.get_current_price("005930", exchange=Exchange.NXT)

        mock_pss.cache_price_snapshot.assert_not_called()

    async def test_get_current_price_krx_still_backfills_snapshot(self):
        """KRX 응답은 기존대로 snapshot backfill 유지 (회귀 방지)."""
        from common.types import Exchange
        mock_pss = self._setup_sqs_with_pss(snap=None)
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value,
            msg1="정상",
            data={"output": self._create_dummy_stock_info({"stck_prpr": "252000"})},
        )

        await self.stockQueryService.get_current_price("005930", exchange=Exchange.KRX)

        mock_pss.cache_price_snapshot.assert_called_once()

    async def test_get_current_price_stale_snapshot_falls_back_to_rest(self):
        """stale snapshot (age > threshold) → REST fallback."""
        from common.types import Exchange
        snap = self._make_fresh_snap(age_sec=10.0)  # 10초 경과 → stale
        mock_pss = self._setup_sqs_with_pss(snap=snap, snapshot_max_age_sec=5.0)
        expected = ResCommonResponse(rt_cd="0", msg1="정상", data={"output": self._create_dummy_stock_info()})
        self.mock_market_data_service.get_current_price.return_value = expected

        result = await self.stockQueryService.get_current_price("005930")

        self.mock_market_data_service.get_current_price.assert_awaited_once_with(
            "005930", exchange=Exchange.KRX, count_stats=True, caller="unknown", force_fresh=True
        )
        self.assertEqual(self.stockQueryService._price_lookup_stats["stale_fallback"], 1)

    async def test_get_current_price_no_tick_falls_back_to_rest(self):
        """snapshot None (구독 중이나 tick 미수신) → REST fallback."""
        from common.types import Exchange
        mock_pss = self._setup_sqs_with_pss(snap=None)
        expected = ResCommonResponse(rt_cd="0", msg1="정상", data={"output": self._create_dummy_stock_info()})
        self.mock_market_data_service.get_current_price.return_value = expected

        await self.stockQueryService.get_current_price("005930")

        self.mock_market_data_service.get_current_price.assert_awaited_once_with(
            "005930", exchange=Exchange.KRX, count_stats=True, caller="unknown", force_fresh=True
        )
        self.assertEqual(self.stockQueryService._price_lookup_stats["no_tick_fallback"], 1)

    async def test_get_current_price_count_stats_false_does_not_affect_lookup_stats(self):
        """배치/백그라운드 조회(count_stats=False)는 운영 Snap율 통계에서 제외."""
        from common.types import Exchange
        snap = self._make_fresh_snap(age_sec=10.0)
        self._setup_sqs_with_pss(snap=snap, snapshot_max_age_sec=5.0)
        expected = ResCommonResponse(rt_cd="0", msg1="정상", data={"output": self._create_dummy_stock_info()})
        self.mock_market_data_service.get_current_price.return_value = expected
        before = dict(self.stockQueryService._price_lookup_stats)

        await self.stockQueryService.get_current_price("005930", count_stats=False)

        self.mock_market_data_service.get_current_price.assert_awaited_once_with(
            "005930", exchange=Exchange.KRX, count_stats=False, caller="unknown", force_fresh=True
        )
        self.assertEqual(self.stockQueryService._price_lookup_stats, before)

    async def test_get_current_price_full_output_required_gets_separate_counter(self):
        """신선한 snapshot이 있어도 상세 필드 필요 시 full_output_required로 별도 집계."""
        snap = self._make_fresh_snap()
        self._setup_sqs_with_pss(snap=snap)
        expected = ResCommonResponse(rt_cd="0", msg1="정상", data={"output": self._create_dummy_stock_info()})
        self.mock_market_data_service.get_current_price.return_value = expected

        await self.stockQueryService.get_current_price("005930", allow_snapshot=False)

        stats = self.stockQueryService._price_lookup_stats
        self.assertEqual(stats["snapshot_hit"], 0)
        self.assertEqual(stats["stale_fallback"], 0)
        self.assertEqual(stats["no_tick_fallback"], 0)
        self.assertEqual(stats["full_output_required"], 1)
        self.assertEqual(stats["rest_fallback"], 1)

    async def test_get_current_price_force_fresh_gets_separate_counter(self):
        """강제 최신 조회는 snapshot 실패가 아니라 의도적 우회로 집계."""
        expected = ResCommonResponse(rt_cd="0", msg1="정상", data={"output": self._create_dummy_stock_info()})
        self.mock_market_data_service.get_current_price.return_value = expected

        await self.stockQueryService.get_current_price("005930", force_fresh=True)

        stats = self.stockQueryService._price_lookup_stats
        self.assertEqual(stats["force_fresh_bypass"], 1)
        self.assertEqual(stats["rest_fallback"], 1)

    async def test_get_current_price_unhealthy_streaming_drops_price_subscription(self):
        """stale/no-tick streaming은 REST 조회 후 가격 구독 목록에서 제거."""
        snap = self._make_fresh_snap(age_sec=10.0)
        self._setup_sqs_with_pss(snap=snap, snapshot_max_age_sec=5.0)
        mock_subscription_service = AsyncMock()
        self.stockQueryService.price_subscription_service = mock_subscription_service
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0", msg1="정상", data={"output": self._create_dummy_stock_info()}
        )

        await self.stockQueryService.get_current_price("005930")

        mock_subscription_service.drop_unhealthy_price_subscription.assert_awaited_once_with(
            "005930", reason="stale_snapshot"
        )

    async def test_get_current_price_force_fresh_bypasses_snapshot(self):
        """force_fresh=True → 신선한 snapshot 있어도 REST 직접 호출."""
        from common.types import Exchange
        snap = self._make_fresh_snap()
        mock_pss = self._setup_sqs_with_pss(snap=snap)
        expected = ResCommonResponse(rt_cd="0", msg1="정상", data={"output": self._create_dummy_stock_info()})
        self.mock_market_data_service.get_current_price.return_value = expected

        await self.stockQueryService.get_current_price("005930", force_fresh=True)

        self.mock_market_data_service.get_current_price.assert_awaited_once()
        mock_pss.get_cached_price.assert_not_called()

    async def test_get_current_price_no_pss_uses_rest(self):
        """price_stream_service=None → 기존 REST 경로 그대로 (backward compat)."""
        from common.types import Exchange
        self.stockQueryService.price_stream_service = None
        expected = ResCommonResponse(rt_cd="0", msg1="정상", data={"output": self._create_dummy_stock_info()})
        self.mock_market_data_service.get_current_price.return_value = expected

        result = await self.stockQueryService.get_current_price("005930")

        self.mock_market_data_service.get_current_price.assert_awaited_once_with(
            "005930", exchange=Exchange.KRX, count_stats=True, caller="unknown", force_fresh=False
        )

    async def test_sync_price_subscriptions_no_service_returns_false(self):
        """구독 서비스가 없으면 전략 선구독 요청은 조용히 no-op."""
        self.stockQueryService.price_subscription_service = None

        result = await self.stockQueryService.sync_price_subscriptions(
            ["005930"],
            category_key="strategy_test",
        )

        self.assertFalse(result)

    async def test_sync_price_subscriptions_delegates_unique_codes(self):
        """전략 선구독 요청은 중복/빈 코드를 정리해 구독 정책에 위임."""
        from services.price_subscription_service import SubscriptionPriority

        sub_svc = MagicMock()
        sub_svc.sync_subscriptions = AsyncMock()
        self.stockQueryService.price_subscription_service = sub_svc

        result = await self.stockQueryService.sync_price_subscriptions(
            ["005930", "", "005930", "000660"],
            category_key="strategy_test",
        )

        self.assertTrue(result)
        sub_svc.sync_subscriptions.assert_awaited_once_with(
            ["005930", "000660"],
            "strategy_test",
            SubscriptionPriority.MEDIUM,
        )

    async def test_get_current_price_rest_backfills_snapshot(self):
        """REST fallback 성공 시 cache_price_snapshot() 호출로 캐시 backfill."""
        snap = self._make_fresh_snap(age_sec=10.0)  # stale → REST fallback
        mock_pss = self._setup_sqs_with_pss(snap=snap)
        output = self._create_dummy_stock_info({
            "stck_prpr": "80000", "prdy_vrss": "1000", "prdy_ctrt": "1.27",
            "prdy_vrss_sign": "2", "acml_vol": "300000", "acml_tr_pbmn": "24000000000",
        })
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0", msg1="정상", data={"output": output}
        )

        await self.stockQueryService.get_current_price("005930")

        mock_pss.cache_price_snapshot.assert_called_once_with(
            "005930",
            price="80000",
            change="1000",
            rate="1.27",
            sign="2",
            volume="300000",
            acml_tr_pbmn="24000000000",
            high=None,
            low=None,
            open_price=None,
            evaluate_favorite_alert=False,
        )

    async def test_get_current_price_force_fresh_passed_through(self):
        """force_fresh=True가 market_data_service.get_current_price에 그대로 전달되는지 검증"""
        from common.types import Exchange
        expected = ResCommonResponse(rt_cd="0", msg1="정상", data={"stck_prpr": "80000"})
        self.mock_market_data_service.get_current_price.return_value = expected

        result = await self.stockQueryService.get_current_price("005930", force_fresh=True)

        self.mock_market_data_service.get_current_price.assert_awaited_once_with(
            "005930", exchange=Exchange.KRX, count_stats=True, caller="unknown", force_fresh=True
        )
        self.assertEqual(result, expected)

    async def test_handle_get_current_stock_price_force_fresh_passed_through(self):
        """handle_get_current_stock_price의 force_fresh=True가 market_data_service에 전달되는지 검증"""
        from common.types import Exchange
        mock_output = self._create_dummy_stock_info({"stck_prpr": "80000", "stck_shrn_iscd": "005930"})
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0", msg1="정상", data={"output": mock_output}
        )
        self.mock_market_data_service.get_name_by_code.return_value = "삼성전자"

        await self.stockQueryService.handle_get_current_stock_price("005930", force_fresh=True)

        call_kwargs = self.mock_market_data_service.get_current_price.call_args
        self.assertTrue(call_kwargs.kwargs.get("force_fresh", False))

    async def test_handle_get_current_stock_price_force_fresh_backfills_snapshot(self):
        """상세 현재가 REST 조회도 PriceStreamService snapshot을 갱신해 주문 품질 게이트와 기준을 맞춘다."""
        snap = self._make_fresh_snap(age_sec=40.0)
        mock_pss = self._setup_sqs_with_pss(snap=snap, snapshot_max_age_sec=5.0)
        mock_output = self._create_dummy_stock_info({
            "stck_prpr": "80000",
            "stck_shrn_iscd": "005930",
            "prdy_vrss": "1000",
            "prdy_ctrt": "1.27",
            "prdy_vrss_sign": "2",
            "acml_vol": "300000",
            "acml_tr_pbmn": "24000000000",
            "stck_hgpr": "81000",
            "stck_lwpr": "79000",
            "stck_oprc": "79500",
        })
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0", msg1="정상", data={"output": mock_output}
        )

        await self.stockQueryService.handle_get_current_stock_price("005930", force_fresh=True)

        mock_pss.cache_price_snapshot.assert_called_once_with(
            "005930",
            price="80000",
            change="1000",
            rate="1.27",
            sign="2",
            volume="300000",
            acml_tr_pbmn="24000000000",
            high="81000",
            low="79000",
            open_price="79500",
            evaluate_favorite_alert=False,
        )

    async def test_handle_get_current_stock_price_allow_snapshot_uses_basic_fields(self):
        """기본 가격 필드만 필요한 호출은 신선한 snapshot으로 view를 만들 수 있다."""
        snap = self._make_fresh_snap(price="75000", acml_vol=500000, acml_tr_pbmn=3000000000)
        snap.update({"open": 73000.0, "high": 76000.0, "low": 72000.0})
        self._setup_sqs_with_pss(snap=snap, snapshot_max_age_sec=5.0)
        self.mock_market_data_service.get_name_by_code.return_value = "삼성전자"

        result = await self.stockQueryService.handle_get_current_stock_price(
            "005930",
            allow_snapshot=True,
        )

        self.mock_market_data_service.get_current_price.assert_not_awaited()
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(result.data["price"], "75000")
        self.assertEqual(result.data["open"], "73000")
        self.assertEqual(result.data["high"], "76000")
        self.assertEqual(result.data["low"], "72000")
        self.assertEqual(self.stockQueryService._price_lookup_stats["snapshot_hit"], 1)

    async def test_handle_get_current_stock_price_stale_snapshot_refreshes_reference(self):
        """상세 현재가 조회 중 stale snapshot이 있으면 REST fresh fallback으로 주문 참조 가격을 갱신한다."""
        from common.types import Exchange

        self._setup_sqs_with_pss(snap=self._make_fresh_snap(age_sec=40.0), snapshot_max_age_sec=5.0)
        mock_output = self._create_dummy_stock_info({"stck_prpr": "81000", "stck_shrn_iscd": "005930"})
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0", msg1="정상", data={"output": mock_output}
        )

        await self.stockQueryService.handle_get_current_stock_price("005930", caller="래리윌리엄스VBO")

        self.mock_market_data_service.get_current_price.assert_awaited_with(
            "005930",
            exchange=Exchange.KRX,
            count_stats=True,
            caller="래리윌리엄스VBO",
            force_fresh=True,
        )

    # --- New Wrapper Methods Tests ---
    async def test_get_top_trading_value_stocks(self):
        """get_top_trading_value_stocks 위임 테스트"""
        expected = ResCommonResponse(rt_cd="0", msg1="OK", data=[])
        self.mock_market_data_service.get_top_trading_value_stocks.return_value = expected
        
        result = await self.stockQueryService.get_top_trading_value_stocks()
        
        self.mock_market_data_service.get_top_trading_value_stocks.assert_awaited_once()
        self.assertEqual(result, expected)

    async def test_get_top_rise_fall_stocks(self):
        """get_top_rise_fall_stocks 위임 테스트"""
        expected = ResCommonResponse(rt_cd="0", msg1="OK", data=[])
        self.mock_market_data_service.get_top_rise_fall_stocks.return_value = expected

        # Default (rise=True)
        result = await self.stockQueryService.get_top_rise_fall_stocks()
        self.mock_market_data_service.get_top_rise_fall_stocks.assert_awaited_with(True)
        self.assertEqual(result, expected)

        # rise=False
        await self.stockQueryService.get_top_rise_fall_stocks(rise=False)
        self.mock_market_data_service.get_top_rise_fall_stocks.assert_awaited_with(False)

    async def test_get_top_volume_stocks(self):
        """get_top_volume_stocks 위임 테스트"""
        expected = ResCommonResponse(rt_cd="0", msg1="OK", data=[])
        self.mock_market_data_service.get_top_volume_stocks.return_value = expected
        
        result = await self.stockQueryService.get_top_volume_stocks()
        self.mock_market_data_service.get_top_volume_stocks.assert_awaited_once()
        self.assertEqual(result, expected)

    async def test_get_financial_ratio(self):
        """get_financial_ratio 위임 테스트"""
        expected = ResCommonResponse(rt_cd="0", msg1="OK", data={})
        self.mock_market_data_service.get_financial_ratio.return_value = expected
        
        result = await self.stockQueryService.get_financial_ratio("005930")
        self.mock_market_data_service.get_financial_ratio.assert_awaited_once_with("005930")
        self.assertEqual(result, expected)

    async def test_get_stock_conclusion(self):
        """get_stock_conclusion 위임 테스트"""
        expected = ResCommonResponse(rt_cd="0", msg1="OK", data={})
        self.mock_market_data_service.get_stock_conclusion.return_value = expected
        
        result = await self.stockQueryService.get_stock_conclusion("005930")
        self.mock_market_data_service.get_stock_conclusion.assert_awaited_once_with("005930")
        self.assertEqual(result, expected)

    # --- handle_get_account_balance 함수 테스트 ---

    # --- handle_get_top_market_cap_stocks_code 함수 테스트 ---
    async def test_handle_get_top_market_cap_stocks_code_success(self):
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data=[
                {"data_rank": "1", "hts_kor_isnm": "삼성전자", "stck_avls": "400000000000000", "stck_prpr": "70000"},
                {"data_rank": "2", "hts_kor_isnm": "SK하이닉스", "stck_avls": "100000000000000", "stck_prpr": "150000"}
            ]
        )

        await self.stockQueryService.handle_get_top_market_cap_stocks_code("0000", 2)
        self.mock_logger.info.assert_called_once()
        self.assertIn("시가총액 상위 종목 조회 성공", self.mock_logger.info.call_args[0][0])

    async def test_handle_get_top_market_cap_stocks_no_output(self):
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data=[]
        )

        await self.stockQueryService.handle_get_top_market_cap_stocks_code("0000", 1)
        self.mock_logger.debug.assert_called()
        self.assertIn("상위 종목 없음", self.mock_logger.debug.call_args[0][0])

    async def test_handle_get_top_market_cap_stocks_failure_rt_cd(self):
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="1",
            msg1="에러 발생",
            data=None
        )

        await self.stockQueryService.handle_get_top_market_cap_stocks_code("0000", 1)
        self.mock_logger.error.assert_called_once()
        self.assertIn("상위 종목 목록 조회 실패", self.mock_logger.error.call_args[0][0])

    async def test_handle_get_top_market_cap_stocks_code_invalid_code(self):
        """handle_get_top_market_cap_stocks_code에서 종목코드가 없는 경우를 테스트"""
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data=[
                # iscd와 mksc_shrn_iscd가 모두 없는 아이템
                {"hts_kor_isnm": "InvalidStock", "prdy_vrss_sign": "1"}
            ]
        )

        result = await self.stockQueryService.handle_get_top_market_cap_stocks_code("0000", 1)

        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(len(result.data), 0) # 유효하지 않은 종목은 건너뛰므로 결과는 비어있음
        self.mock_logger.warning.assert_called_with(
            "유효하지 않은 종목코드: {'hts_kor_isnm': 'InvalidStock', 'prdy_vrss_sign': '1'}")

    async def test_handle_get_top_market_cap_stocks_code_filter_upper_limit(self):
        """handle_get_top_market_cap_stocks_code: 상한가 종목 필터링 테스트"""
        self.mock_market_data_service._env.is_paper_trading = False
        
        # Mock 데이터: 상한가 1개, 일반 상승 1개
        mock_data = [
            ResTopMarketCapApiItem(
                mksc_shrn_iscd="005930", hts_kor_isnm="삼성전자", 
                stck_prpr="70000", prdy_ctrt="30.00", prdy_vrss_sign="1", # 상한가
                data_rank="1", stck_avls="500000", acc_trdvol="1000000"
            ),
            ResTopMarketCapApiItem(
                mksc_shrn_iscd="000660", hts_kor_isnm="SK하이닉스", 
                stck_prpr="120000", prdy_ctrt="5.00", prdy_vrss_sign="2", # 일반 상승
                data_rank="2", stck_avls="300000", acc_trdvol="500000"
            )
        ]
        
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="0", msg1="OK", data=mock_data
        )

        result = await self.stockQueryService.handle_get_top_market_cap_stocks_code("0000", 10)
        
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(len(result.data), 1) # 상한가 종목 1개만 있어야 함
        self.assertEqual(result.data[0]["code"], "005930")
        self.assertEqual(result.data[0]["name"], "삼성전자")

    # --- handle_get_top_10_market_cap_stocks_with_prices 함수 테스트 ---
    async def test_handle_get_top_10_market_cap_stocks_with_prices_success(self):
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data=[
                {
                    "rank": 1, "name": "삼성전자", "code": "005930", "current_price": "70000"
                }
            ]
        )

        result = await self.stockQueryService.handle_get_top_market_cap_stocks_code(market_code="0000", limit=10)
        self.mock_logger.info.assert_called()
        self.assertTrue(result)

    async def test_handle_get_top_10_market_cap_stocks_with_prices_empty_list(self):
        # TC 5.2
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data=[]
        )

        result = await self.stockQueryService.handle_get_top_market_cap_stocks_code(market_code="0000", limit=10)
        self.mock_logger.debug.assert_called() # 빈 리스트는 Debug logging
        self.assertTrue(result)  # 빈 리스트는 True로 평가됨

    # --- handle_display_stock_change_rate 함수 테스트 ---
    async def test_handle_display_stock_change_rate_increase(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "70000",
                    "prdy_vrss": "1000",
                    "prdy_vrss_sign": "2",
                    "prdy_ctrt": "1.45"
                })
            }
        )

        await self.stockQueryService.get_stock_change_rate("005930")
        self.mock_logger.info.assert_called_once()

    async def test_handle_display_stock_change_rate_decrease(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "68000",
                    "prdy_vrss": "1000",
                    "prdy_vrss_sign": "5",  # 하락
                    "prdy_ctrt": "1.45"
                })
            }
        )

        await self.stockQueryService.get_stock_change_rate("005930")
        self.mock_logger.info.assert_called_once()

    async def test_handle_display_stock_change_rate_no_change(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "69000", "prdy_vrss": "0", "prdy_vrss_sign": "3", "prdy_ctrt": "0.00"
                })
            }
        )

        await self.stockQueryService.get_stock_change_rate("005930")
        self.mock_logger.info.assert_called_once()

    async def test_handle_display_stock_change_rate_missing_fields(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "N/A",
                    "prdy_vrss_sign": "N/A",
                    "prdy_ctrt": "N/A",
                    "prdy_vrss": "N/A"  # ✅ 누락된 필드 추가
                })
            }
        )

        await self.stockQueryService.get_stock_change_rate("005930")
        self.mock_logger.info.assert_called_once_with(
            "005930 전일대비 등락률 조회 성공: 현재가=N/A, 전일대비=N/A, 등락률=N/A%"
        )

    async def test_handle_display_stock_change_rate_invalid_prdy_vrss(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "70000", "prdy_vrss": "ABC", "prdy_vrss_sign": "2", "prdy_ctrt": "1.45"
                })
            }
        )

        await self.stockQueryService.get_stock_change_rate("005930")
        # Corrected assertion: expecting "ABC" without a sign because it's not a valid number
        self.mock_logger.info.assert_called_once_with(
            "005930 전일대비 등락률 조회 성공: 현재가=70000, 전일대비=ABC, 등락률=1.45%"
        )

    async def test_handle_display_stock_change_rate_failure(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="1",
            msg1="API 에러",
            data=None
        )

        await self.stockQueryService.get_stock_change_rate("005930")
        self.mock_logger.error.assert_called_once()
        self.assertIn("전일대비 등락률 조회 실패", self.mock_logger.error.call_args[0][0])

    # --- handle_upper_limit_stocks 함수 테스트 ---
    async def test_handle_upper_limit_stocks_get_top_stocks_failure(self):
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="1",
            msg1="API 에러",
            data=[]
        )

        result = await self.stockQueryService.handle_upper_limit_stocks()
        self.mock_logger.error.assert_called_once()
        self.assertEqual(result.rt_cd,ErrorCode.API_ERROR.value)


    async def test_handle_upper_limit_stocks_found_one_upper_limit(self):
        self.mock_market_data_service._env.is_paper_trading = False

        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data=[
                ResTopMarketCapApiItem(
                    iscd="005930",
                    mksc_shrn_iscd="005930",
                    stck_avls="500000000000",
                    data_rank="1",
                    hts_kor_isnm="삼성전자",
                    acc_trdvol="1000000"
                )
            ]
        )

        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": {
                    "prdy_vrss_sign": "1",
                    "stck_prpr": "70000",
                    "prdy_ctrt": "30.00"
                }
            }
        )

        result = await self.stockQueryService.handle_upper_limit_stocks()
        self.mock_logger.info.assert_called()
        self.assertTrue(result)

    async def test_handle_upper_limit_stocks_no_upper_limit_found(self):
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd= ErrorCode.SUCCESS.value,
            msg1="성공",
            data= [
                {"mksc_shrn_iscd": "005930", "hts_kor_isnm": "삼성전자"},
                {"mksc_shrn_iscd": "000660", "hts_kor_isnm": "SK하이닉스"}
            ]
    )

        result = await self.stockQueryService.handle_upper_limit_stocks()
        self.mock_logger.info.assert_called()
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)

    async def test_handle_upper_limit_stocks_exception_handling(self):
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_data_service.get_top_market_cap_stocks_code.side_effect = Exception("Test Exception")

        result = await self.stockQueryService.handle_upper_limit_stocks()
        self.mock_logger.exception.assert_called()
        self.assertIsNone(result.data)

    async def test_handle_upper_limit_stocks_limit_parameter(self):
        self.mock_market_data_service._env.is_paper_trading = False
        top_market_cap_items = [
            ResTopMarketCapApiItem(
                iscd="000660",
                mksc_shrn_iscd="000660",
                stck_avls="300000000000",
                data_rank="2",
                hts_kor_isnm="SK하이닉스",
                acc_trdvol="123456"
            ),
            ResTopMarketCapApiItem(
                iscd="000020",
                mksc_shrn_iscd="000020",
                stck_avls="150000000000",
                data_rank="3",
                hts_kor_isnm="동화약품",
                acc_trdvol="78901"
            ),
            ResTopMarketCapApiItem(
                iscd="000030",
                mksc_shrn_iscd="000030",
                stck_avls="120000000000",
                data_rank="4",
                hts_kor_isnm="우리금융지주",
                acc_trdvol="45678"
            ),
            ResTopMarketCapApiItem(
                iscd="000040",
                mksc_shrn_iscd="000040",
                stck_avls="100000000000",
                data_rank="5",
                hts_kor_isnm="KR모터스",
                acc_trdvol="34567"
            ),
        ]
        self.mock_market_data_service.get_top_market_cap_stocks_code.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data=top_market_cap_items
        )

        result = await self.stockQueryService.handle_upper_limit_stocks(limit=1)
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)

    # --- handle_display_stock_vs_open_price 함수 테스트 (Previously provided) ---
    async def test_handle_display_stock_vs_open_price_increase(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "70000",
                    "stck_oprc": "69000",
                    "oprc_vrss_prpr_sign": "2"
                })
            }
        )

        await self.stockQueryService.get_open_vs_current("005930")
        self.mock_logger.info.assert_called()

    async def test_handle_display_stock_vs_open_price_decrease(self):
        """TC: 시가대비 등락률이 하락하는 경우"""
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "68000",  # 현재가
                    "stck_oprc": "69000",  # 시가
                    "oprc_vrss_prpr_sign": "5"  # 시가대비 부호 (하락)
                })
            }
        )

        await self.stockQueryService.get_open_vs_current("005930")
        self.mock_logger.info.assert_called_once()

    async def test_handle_display_stock_vs_open_price_no_change(self):
        """TC: 시가대비 등락률이 0인 경우 (보합)"""
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "69000",  # 현재가
                    "stck_oprc": "69000",  # 시가
                    "oprc_vrss_prpr_sign": "3"  # 시가대비 부호 (보합)
                })
            }
        )

        await self.stockQueryService.get_open_vs_current("005930")
        self.mock_logger.info.assert_called_once()

    async def test_handle_display_stock_vs_open_price_zero_open_price(self):
        """TC: 시가가 0원인 경우 (나누기 0 방지 및 N/A 처리)"""
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "70000",
                    "stck_oprc": "0",
                })
            }
        )

        await self.stockQueryService.get_open_vs_current("005930")
        self.mock_logger.info.assert_called_once()

    async def test_handle_display_stock_vs_open_price_missing_price_data(self):
        """TC: 현재가 또는 시가 데이터가 누락되거나 'N/A'일 경우"""
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "N/A",  # 현재가 누락
                    "stck_oprc": "69000",
                    "oprc_vrss_prpr_sign": "2"
                })
            }
        )

        await self.stockQueryService.get_open_vs_current("005930")
        self.mock_logger.info.assert_called_once()

    async def test_handle_display_stock_vs_open_price_failure(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="1",
            msg1="API 에러",
            data=None
        )

        await self.stockQueryService.get_open_vs_current("005930")
        self.mock_logger.error.assert_called_once()
        self.assertIn("시가대비 조회 실패", self.mock_logger.error.call_args[0][0])

    async def test_handle_display_stock_vs_open_price_output_data_missing(self):
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info(
                    {}  # ✅ 빈 딕셔너리라도 명시적으로 output 키가 있어야 함
                )
            }
        )

        await self.stockQueryService.get_open_vs_current("005930")
        self.mock_logger.info.assert_called()

    async def test_handle_get_top_10_market_cap_stocks_with_prices_exception_covered(self):
        """
        TC: 시가총액 1~10위 종목 현재가 조회 중 예외 발생 시,
            except 블록이 실행되고 False를 반환하는지 테스트
        """
        # Arrange
        # market_data_service의 해당 메서드가 호출될 때 Exception을 발생시키도록 설정
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_data_service.get_top_market_cap_stocks_code.side_effect = Exception("테스트 예외 발생")

        # Act
        result = await self.stockQueryService.handle_get_top_market_cap_stocks_code(market_code="0000", limit=10)

        # Assert
        # market_data_service 메서드가 호출되었는지 확인
        self.mock_market_data_service.get_top_market_cap_stocks_code.assert_awaited_once()

        self.mock_logger.exception.assert_called_once()
        self.assertIn(
            "예외",
            self.mock_logger.exception.call_args[0][0]
        )
        # ✅ 핵심 검증
        self.assertIsInstance(result, ResCommonResponse)
        self.assertEqual(result.rt_cd, ErrorCode.UNKNOWN_ERROR.value)
        self.assertEqual(result.data, None)
        self.assertIn("예외 발생", result.msg1)


    async def test_handle_display_stock_change_rate_increase_sign_path(self):
        handler = self.stockQueryService  # 기존 asyncSetUp에서 생성된 handler

        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    "stck_prpr": "70000",
                    "prdy_vrss": "1500",
                    "prdy_vrss_sign": "2",
                    "prdy_ctrt": "2.19"
                })
            }
        )

        await handler.get_stock_change_rate("005930")

        self.mock_logger.info.assert_called_once()

    async def test_handle_display_stock_change_rate_positive_change(self):
        # Scenario 1: 양수 변화량
        stock_code = "005930"
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    'stck_prpr': '70000',
                    'prdy_vrss': '1500',  # 전일대비 +1500원
                    'prdy_vrss_sign': '2',  # 2:상승
                    'prdy_ctrt': '2.19'  # 전일대비율
                })
            }
        )

        # 테스트 실행
        await self.stockQueryService.get_stock_change_rate(stock_code)

        # 출력 확인 (실제 콘솔 출력 대신, 로그나 내부 상태를 검증하는 방식이 더 견고함)
        # 여기서는 로거가 올바르게 호출되었는지 확인
        self.mock_logger.info.assert_called_with(
            f"{stock_code} 전일대비 등락률 조회 성공: 현재가=70000, 전일대비=+1500, 등락률=2.19%"
        )

    async def test_handle_display_stock_change_rate_negative_change(self):
        # Scenario 2: 음수 변화량
        stock_code = "000660"
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    'stck_prpr': '90000',
                    'prdy_vrss': '2000',  # 전일대비 -2000원
                    'prdy_vrss_sign': '5',  # 5:하락
                    'prdy_ctrt': '2.17'  # 전일대비율
                })
            }
        )
        await self.stockQueryService.get_stock_change_rate(stock_code)

        self.mock_logger.info.assert_called_with(
            f"{stock_code} 전일대비 등락률 조회 성공: 현재가=90000, 전일대비=-2000, 등락률=2.17%"
        )

    async def test_handle_display_stock_change_rate_zero_change(self):
        # Scenario 3: 변화량 0
        stock_code = "000001"
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0",
            msg1="정상",
            data={
                "output": self._create_dummy_stock_info({
                    'stck_prpr': '50000',
                    'prdy_vrss': '0',  # 전일대비 0원
                    'prdy_vrss_sign': '3',  # 3:보합 (또는 기타)
                    'prdy_ctrt': '0.00'  # 전일대비율
                })
            }
        )

        await self.stockQueryService.get_stock_change_rate(stock_code)

        self.mock_logger.info.assert_called_with(
            f"{stock_code} 전일대비 등락률 조회 성공: 현재가=50000, 전일대비=0, 등락률=0.00%"
        )

    async def test_handle_get_current_stock_price_check_new_high_low(self):
        """신고가/신저가 필드가 뷰 모델에 올바르게 매핑되는지 테스트"""
        # Case 1: 신고가 ("1")
        mock_output_high = self._create_dummy_stock_info({
            "stck_prpr": "10000",
            "new_hgpr_lwpr_cls_code": "1"
        })
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0", msg1="정상", data={"output": mock_output_high}
        )
        
        resp = await self.stockQueryService.handle_get_current_stock_price("005930")
        self.assertEqual(resp.rt_cd, ErrorCode.SUCCESS.value)
        self.assertTrue(resp.data["is_new_high"])
        self.assertFalse(resp.data["is_new_low"])

        # Case 2: 신저가 ("신저가") - 문자열로 오는 경우
        mock_output_low = self._create_dummy_stock_info({
            "stck_prpr": "5000",
            "new_hgpr_lwpr_cls_code": "신저가"
        })
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0", msg1="정상", data={"output": mock_output_low}
        )
        
        resp = await self.stockQueryService.handle_get_current_stock_price("005930")
        self.assertEqual(resp.rt_cd, ErrorCode.SUCCESS.value)
        self.assertFalse(resp.data["is_new_high"])
        self.assertTrue(resp.data["is_new_low"])

    async def test_handle_get_current_stock_price_invalid_change_val(self):
        """handle_get_current_stock_price에서 change_val이 숫자가 아닐 때 테스트"""
        # Arrange
        mock_output = self._create_dummy_stock_info({
            "stck_prpr": "75000",
            "prdy_vrss": "NotANumber",
            "prdy_vrss_sign": "2",
            "prdy_ctrt": "1.35"
        })
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd="0", msg1="정상", data={"output": mock_output}
        )
        self.mock_market_data_service.get_name_by_code.return_value = "TestStock"

        # Act
        result = await self.stockQueryService.handle_get_current_stock_price("005930")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(result.data["change_absolute"], "NotANumber") # pass block, so original value is kept

    async def test_get_stock_change_rate_zero_change(self):
        """get_stock_change_rate에서 등락이 0일 때 '0'을 반환하는지 테스트"""
        # Arrange
        mock_output = self._create_dummy_stock_info({
            "stck_prpr": "70000",
            "prdy_vrss": "0",
            "prdy_vrss_sign": "3",
            "prdy_ctrt": "0.00"
        })
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data={"output": mock_output}
        )

        # Act
        result = await self.stockQueryService.get_stock_change_rate("005930")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(result.data["change_value_display"], "0")

    async def test_get_open_vs_current_invalid_price(self):
        """get_open_vs_current에서 가격이 숫자가 아닐 때 오류를 반환하는지 테스트"""
        # Arrange
        mock_output = self._create_dummy_stock_info({
            "stck_prpr": "70000",
            "stck_oprc": "InvalidPrice"
        })
        self.mock_market_data_service.get_current_price.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data={"output": mock_output}
        )

        # Act
        result = await self.stockQueryService.get_open_vs_current("005930")

        # Assert
        self.assertEqual(result.rt_cd, "1")
        self.assertEqual(result.msg1, "가격 파싱 오류")
        self.mock_logger.warning.assert_called_with(
            "005930 시가대비 조회 실패: 가격 파싱 오류 (현재가=70000, 시가=InvalidPrice)"
        )

    # --- handle_get_account_balance ---
    async def test_handle_get_account_balance(self):
        """handle_get_account_balance 위임 호출 테스트"""
        # Arrange
        expected_response = ResCommonResponse(rt_cd="0", msg1="정상", data={"balance": 10000})
        self.mock_broker.get_account_balance = AsyncMock(return_value=expected_response)

        # Act
        result = await self.stockQueryService.handle_get_account_balance()

        # Assert
        self.mock_broker.get_account_balance.assert_awaited_once()
        self.assertEqual(result, expected_response)

    # --- handle_get_asking_price ---
    async def test_handle_get_asking_price_success(self):
        """handle_get_asking_price 성공 케이스 테스트"""
        # Arrange
        mock_api_output = {
            "output1": {
                "askp1": "10100", "askp_rsqn1": "100",
                "bidp1": "10000", "bidp_rsqn1": "200",
                "stck_prpr": "10050", "aplm_hour": "090000"
            }
        }
        self.mock_market_data_service.get_asking_price.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=mock_api_output
        )

        # Act
        result = await self.stockQueryService.handle_get_asking_price("005930", depth=1)

        # Assert
        self.mock_market_data_service.get_asking_price.assert_awaited_once_with("005930")
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(result.data["code"], "005930")
        self.assertEqual(len(result.data["rows"]), 1)
        self.assertEqual(result.data["rows"][0]["ask_price"], "10100")
        self.assertEqual(result.data["meta"]["prpr"], "10050")
        self.mock_logger.info.assert_called_with("005930 호가 정보 조회 성공")

    async def test_handle_get_asking_price_none_response_coverage(self):
        """handle_get_asking_price: 응답이 None일 때 (Line 410 coverage)"""
        self.mock_market_data_service.get_asking_price.return_value = None
        
        result = await self.stockQueryService.handle_get_asking_price("005930")
        
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.assertEqual(result.msg1, "응답 없음")

    async def test_handle_get_asking_price_api_failure(self):
        """handle_get_asking_price API 실패 케이스 테스트"""
        # Arrange
        self.mock_market_data_service.get_asking_price.return_value = ResCommonResponse(
            rt_cd=ErrorCode.API_ERROR.value, msg1="API 오류", data=None
        )

        # Act
        result = await self.stockQueryService.handle_get_asking_price("005930")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.assertEqual(result.msg1, "API 오류")
        self.mock_logger.error.assert_called_with("005930 호가 정보 조회 실패: API 오류")

    async def test_handle_get_asking_price_no_response(self):
        """handle_get_asking_price API 응답이 없을 때 테스트"""
        # Arrange
        self.mock_market_data_service.get_asking_price.return_value = None

        # Act
        result = await self.stockQueryService.handle_get_asking_price("005930")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.assertEqual(result.msg1, "응답 없음")
        self.mock_logger.error.assert_called_with("005930 호가 정보 조회 실패: 응답 없음")

    # --- handle_get_time_concluded_prices ---
    async def test_handle_get_time_concluded_prices_success(self):
        """handle_get_time_concluded_prices 성공 케이스 테스트 (output이 list)"""
        # Arrange
        mock_api_output = {
            "output": [
                {"stck_cntg_hour": "090001", "stck_prpr": "10000", "prdy_vrss": "100", "cntg_vol": "50"},
                {"stck_cntg_hour": "090000", "stck_prpr": "9900", "prdy_vrss": "0", "cntg_vol": "10"},
            ]
        }
        self.mock_market_data_service.get_time_concluded_prices.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=mock_api_output
        )

        # Act
        result = await self.stockQueryService.handle_get_time_concluded_prices("005930")

        # Assert
        self.mock_market_data_service.get_time_concluded_prices.assert_awaited_once_with("005930")
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(len(result.data["rows"]), 2)
        self.assertEqual(result.data["rows"][0]["time"], "090001")
        self.mock_logger.info.assert_called_with("005930 시간대별 체결가 조회 성공")

    async def test_handle_get_time_concluded_prices_single_item(self):
        """handle_get_time_concluded_prices 성공 케이스 테스트 (output이 dict)"""
        # Arrange
        mock_api_output = {
            "output": {"stck_cntg_hour": "090001", "stck_prpr": "10000", "prdy_vrss": "100", "cntg_vol": "50"}
        }
        self.mock_market_data_service.get_time_concluded_prices.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=mock_api_output
        )

        # Act
        result = await self.stockQueryService.handle_get_time_concluded_prices("005930")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(len(result.data["rows"]), 1)
        self.assertEqual(result.data["rows"][0]["time"], "090001")

    async def test_handle_get_time_concluded_prices_failure(self):
        """handle_get_time_concluded_prices API 실패 케이스 테스트"""
        # Arrange
        self.mock_market_data_service.get_time_concluded_prices.return_value = ResCommonResponse(
            rt_cd=ErrorCode.API_ERROR.value, msg1="API 오류", data=None
        )

        # Act
        result = await self.stockQueryService.handle_get_time_concluded_prices("005930")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.mock_logger.error.assert_called_with("005930 시간대별 체결가 조회 실패: API 오류")

    # --- handle_get_top_stocks ---
    async def test_handle_get_top_stocks_success_rise(self):
        """handle_get_top_stocks 'rise' 카테고리 성공 케이스 테스트"""
        category = "rise"
        service_func_name = "get_top_rise_fall_stocks"
        param = True

        # Arrange
        service_func = AsyncMock(return_value=ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=[]))
        setattr(self.mock_market_data_service, service_func_name, service_func)

        # Act
        result = await self.stockQueryService.handle_get_top_stocks(category)

        # Assert
        service_func.assert_awaited_once_with(param)
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_logger.info.assert_called_with("상승률 상위 종목 조회 성공")

    async def test_handle_get_top_stocks_success_fall(self):
        """handle_get_top_stocks 'fall' 카테고리 성공 케이스 테스트"""
        category = "fall"
        service_func_name = "get_top_rise_fall_stocks"
        param = False

        # Arrange
        service_func = AsyncMock(return_value=ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=[]))
        setattr(self.mock_market_data_service, service_func_name, service_func)

        # Act
        result = await self.stockQueryService.handle_get_top_stocks(category)

        # Assert
        service_func.assert_awaited_once_with(param)
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_logger.info.assert_called_with("하락률 상위 종목 조회 성공")

    async def test_handle_get_top_stocks_success_volume(self):
        """handle_get_top_stocks 'volume' 카테고리 성공 케이스 테스트"""
        category = "volume"
        service_func_name = "get_top_volume_stocks"

        # Arrange
        service_func = AsyncMock(return_value=ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=[]))
        setattr(self.mock_market_data_service, service_func_name, service_func)

        # Act
        result = await self.stockQueryService.handle_get_top_stocks(category)

        # Assert
        service_func.assert_awaited_once_with()
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_logger.info.assert_called_with("거래량 상위 종목 조회 성공")

    async def test_handle_get_top_stocks_success_trading_value(self):
        """handle_get_top_stocks 'trading_value' 카테고리 성공 케이스 테스트"""
        category = "trading_value"
        service_func_name = "get_top_trading_value_stocks"

        # Arrange
        service_func = AsyncMock(return_value=ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=[]))
        setattr(self.mock_market_data_service, service_func_name, service_func)

        # Act
        result = await self.stockQueryService.handle_get_top_stocks(category)

        # Assert
        service_func.assert_awaited_once_with()
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_logger.info.assert_called_with("거래대금 상위 종목 조회 성공")

    async def test_handle_get_top_stocks_invalid_category(self):
        """handle_get_top_stocks 지원하지 않는 카테고리 테스트"""
        # Act
        result = await self.stockQueryService.handle_get_top_stocks("invalid_category")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.INVALID_INPUT.value)
        self.assertIn("지원하지 않는 카테고리", result.msg1)
        self.mock_logger.error.assert_called_with("지원하지 않는 카테고리: invalid_category")

    async def test_handle_get_top_stocks_failure(self):
        """handle_get_top_stocks API 실패 케이스 테스트"""
        # Arrange
        self.mock_market_data_service.get_top_rise_fall_stocks.return_value = ResCommonResponse(
            rt_cd=ErrorCode.API_ERROR.value, msg1="API 오류", data=None
        )

        # Act
        result = await self.stockQueryService.handle_get_top_stocks("rise")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.mock_logger.error.assert_called_with("상승률 상위 종목 조회 실패: API 오류")

    # --- handle_get_etf_info ---
    async def test_handle_get_etf_info_success(self):
        """handle_get_etf_info 성공 케이스 테스트"""
        # Arrange
        mock_api_output = {
            "output": {
                "etf_rprs_bstp_kor_isnm": "KODEX 200",
                "stck_prpr": "30000",
                "nav": "30005.5",
                "stck_llam": "1000000000000"
            }
        }
        self.mock_market_data_service.get_etf_info.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=mock_api_output
        )

        # Act
        result = await self.stockQueryService.handle_get_etf_info("122630")

        # Assert
        self.mock_market_data_service.get_etf_info.assert_awaited_once_with("122630")
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(result.data["name"], "KODEX 200")
        self.assertEqual(result.data["price"], "30000")
        self.mock_logger.info.assert_called_with("122630 ETF 정보 조회 성공")

    async def test_handle_get_etf_info_failure(self):
        """handle_get_etf_info API 실패 케이스 테스트"""
        # Arrange
        self.mock_market_data_service.get_etf_info.return_value = ResCommonResponse(
            rt_cd=ErrorCode.API_ERROR.value, msg1="API 오류"
        )

        # Act
        result = await self.stockQueryService.handle_get_etf_info("122630")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.assertEqual(result.data["code"], "122630")
        self.mock_logger.error.assert_called_with("122630 ETF 정보 조회 실패: API 오류")

    # --- get_ohlcv ---
    async def test_get_ohlcv_delegation(self):
        """get_ohlcv가 TradingService로 정상 위임하는지 테스트"""
        # Arrange
        expected_response = ResCommonResponse(rt_cd="0", msg1="정상", data=[{"date": "20230101"}])
        self.mock_market_data_service.get_ohlcv.return_value = expected_response

        # Act
        result = await self.stockQueryService.get_ohlcv("005930", period="D")

        # Assert
        from common.types import Exchange
        self.mock_market_data_service.get_ohlcv.assert_awaited_once_with("005930", period="D", caller="unknown", exchange=Exchange.KRX)
        self.assertEqual(result, expected_response)

    # --- get_ohlcv_range ---
    async def test_get_ohlcv_range_success(self):
        """get_ohlcv_range 성공 케이스 테스트"""
        # Arrange
        expected_response = ResCommonResponse(rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=[{"date": "20230101"}])
        self.mock_market_data_service.get_ohlcv_range.return_value = expected_response

        # Act
        result = await self.stockQueryService.get_ohlcv_range("005930", period="D", start_date="20230101", end_date="20230131")

        # Assert
        from common.types import Exchange
        self.mock_market_data_service.get_ohlcv_range.assert_awaited_once_with("005930", "D", "20230101", "20230131", exchange=Exchange.KRX)
        self.assertEqual(result, expected_response)

    # --- get_ohlcv_with_indicators ---
    async def test_get_ohlcv_with_indicators_success(self):
        """get_ohlcv_with_indicators 성공 케이스 테스트"""
        # Arrange
        ohlcv_data = [{"date": "20230101", "close": 100}]
        self.mock_market_data_service.get_ohlcv.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=ohlcv_data
        )

        indicators_data = {
            "ma5": [{"date": "20230101", "close": 100, "ma": 100}],
            "ma10": [{"date": "20230101", "close": 100, "ma": None}],
            "ma20": [{"date": "20230101", "close": 100, "ma": None}],
            "ma60": [{"date": "20230101", "close": 100, "ma": None}],
            "ma120": [{"date": "20230101", "close": 100, "ma": None}],
            "bb": [{"date": "20230101", "upper": 105, "middle": 100, "lower": 95}],
            "rs": [{"date": "20230101", "rs": None}],
        }
        self.mock_indicator_service.get_chart_indicators.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="성공", data=indicators_data
        )

        # Act
        result = await self.stockQueryService.get_ohlcv_with_indicators("005930", "D")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(result.data["ohlcv"], ohlcv_data)
        self.assertEqual(len(result.data["indicators"]["ma5"]), 1)
        self.assertEqual(len(result.data["indicators"]["bb"]), 1)
        self.mock_market_data_service.get_ohlcv.assert_awaited_once_with("005930", period="D", caller="unknown")
        self.mock_indicator_service.get_chart_indicators.assert_awaited_once_with("005930", ohlcv_data)

    async def test_get_ohlcv_with_indicators_includes_minervini_stage(self):
        """minervini_stage_service 주입 시 일자별 Stage 배열이 ohlcv와 1:1 정렬되어 포함된다."""
        from services.minervini_stage_service import MinerviniStageService

        n = 260
        ohlcv_data = [
            {"date": f"2023{i:04d}", "close": 5000 + i * 30, "low": (5000 + i * 30) * 0.95}
            for i in range(n)
        ]
        self.mock_market_data_service.get_ohlcv.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=ohlcv_data
        )
        self.mock_indicator_service.get_chart_indicators.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="성공", data={"ma5": []}
        )
        self.stockQueryService.set_minervini_stage_service(
            MinerviniStageService(stock_query_service=AsyncMock())
        )

        result = await self.stockQueryService.get_ohlcv_with_indicators("005930", "D")

        stages = result.data["indicators"]["minervini_stage"]
        self.assertEqual(len(stages), n)  # ohlcv와 동일 길이 (인덱스 정렬)
        self.assertTrue(all(s == 0 for s in stages[:199]))  # 룩백 부족 구간
        self.assertEqual(stages[-1], MinerviniStageService.STAGE_2_ADVANCING)

    async def test_get_ohlcv_with_indicators_skips_stage_when_too_few_rows(self):
        """200봉 미만이면 Stage 시리즈를 계산/포함하지 않는다."""
        from services.minervini_stage_service import MinerviniStageService

        ohlcv_data = [{"date": f"2023{i:04d}", "close": 100 + i} for i in range(50)]
        self.mock_market_data_service.get_ohlcv.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=ohlcv_data
        )
        self.mock_indicator_service.get_chart_indicators.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="성공", data={"ma5": []}
        )
        self.stockQueryService.set_minervini_stage_service(
            MinerviniStageService(stock_query_service=AsyncMock())
        )

        result = await self.stockQueryService.get_ohlcv_with_indicators("005930", "D")

        self.assertNotIn("minervini_stage", result.data["indicators"])

    async def test_get_ohlcv_with_indicators_none_response(self):
        """get_ohlcv_with_indicators: 응답이 None일 때 (Line 602-604 coverage)"""
        self.mock_market_data_service.get_ohlcv.return_value = None
        
        result = await self.stockQueryService.get_ohlcv_with_indicators("005930")
        
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.assertEqual(result.msg1, "OHLCV 조회 실패")

    async def test_get_ohlcv_with_indicators_empty_data(self):
        """get_ohlcv_with_indicators: 데이터가 비어있을 때 (Line 602-604 coverage)"""
        self.mock_market_data_service.get_ohlcv.return_value = ResCommonResponse(
            rt_cd="0", msg1="OK", data=[]
        )
        
        result = await self.stockQueryService.get_ohlcv_with_indicators("005930")
        
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.assertEqual(result.msg1, "OHLCV 조회 실패")

    async def test_get_ohlcv_with_indicators_ohlcv_failure(self):
        """get_ohlcv_with_indicators에서 OHLCV 조회 실패 시 테스트"""
        # Arrange
        self.mock_market_data_service.get_ohlcv.return_value = ResCommonResponse(
            rt_cd=ErrorCode.API_ERROR.value, msg1="OHLCV 조회 실패", data=None
        )

        # Act
        result = await self.stockQueryService.get_ohlcv_with_indicators("005930", "D")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.API_ERROR.value)
        self.mock_indicator_service.get_moving_average.assert_not_called()

    async def test_get_ohlcv_with_indicators_indicator_failure(self):
        """get_ohlcv_with_indicators에서 지표 계산 실패 시 테스트"""
        # Arrange
        ohlcv_data = [{"date": "20230101", "close": 100}]
        self.mock_market_data_service.get_ohlcv.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=ohlcv_data
        )
        # get_chart_indicators 실패 시 빈 지표 반환
        self.mock_indicator_service.get_chart_indicators.return_value = ResCommonResponse(
            rt_cd=ErrorCode.UNKNOWN_ERROR.value, msg1="계산 오류", data=None
        )

        # Act
        result = await self.stockQueryService.get_ohlcv_with_indicators("005930", "D")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertIsNotNone(result.data["ohlcv"])
        # 지표 계산 실패 시 빈 배열로 fallback
        self.assertEqual(len(result.data["indicators"]["ma5"]), 0)
        self.assertEqual(len(result.data["indicators"]["bb"]), 0)

    # --- get_recent_daily_ohlcv ---
    async def test_get_recent_daily_ohlcv_success(self):
        """get_recent_daily_ohlcv 성공 케이스 테스트"""
        # Arrange
        rows = [{"date": "20230101"}]
        self.mock_market_data_service.get_recent_daily_ohlcv.return_value = rows

        # Act
        result = await self.stockQueryService.get_recent_daily_ohlcv("005930", limit=10)

        # Assert
        from common.types import Exchange
        self.mock_market_data_service.get_recent_daily_ohlcv.assert_awaited_once_with(
            "005930",
            limit=10,
            end_date=None,
            exchange=Exchange.KRX,
            force_refresh=False,
        )
        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.assertEqual(result.data, rows)

    async def test_get_recent_daily_ohlcv_empty(self):
        """get_recent_daily_ohlcv 데이터가 없을 때 테스트"""
        # Arrange
        self.mock_market_data_service.get_recent_daily_ohlcv.return_value = []

        # Act
        result = await self.stockQueryService.get_recent_daily_ohlcv("005930")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.EMPTY_VALUES.value)
        self.assertEqual(result.data, [])

    async def test_get_recent_daily_ohlcv_exception(self):
        """get_recent_daily_ohlcv에서 예외 발생 시 테스트"""
        # Arrange
        self.mock_market_data_service.get_recent_daily_ohlcv.side_effect = Exception("Test Exception")

        # Act
        result = await self.stockQueryService.get_recent_daily_ohlcv("005930")

        # Assert
        self.assertEqual(result.rt_cd, ErrorCode.EMPTY_VALUES.value)
        self.assertEqual(result.msg1, "Test Exception")
        self.mock_logger.error.assert_called_with("[OHLCV] 005930 조회 실패: Test Exception", exc_info=True)

    # --- get_day_intraday_minutes_list ---
    async def test_get_day_intraday_minutes_list_today_regular_session(self):
        """get_day_intraday_minutes_list 오늘, 정규장 세션 테스트"""
        # Arrange
        self.mock_market_data_service._env.is_paper_trading = True # 모의투자 환경
        self.mock_market_clock.get_current_kst_time.return_value = MagicMock(strftime=MagicMock(return_value="20230101"))
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x.ljust(6, '0')
        self.mock_market_clock.dec_minute.side_effect = ["152800", "085900"]

        # API 응답 모킹 (페이지네이션)
        resp1 = ResCommonResponse(rt_cd="0", msg1="정상", data=[
            {"stck_cntg_hour": "153000", "stck_prpr": "100"},
            {"stck_cntg_hour": "152900", "stck_prpr": "99"},
        ])
        resp2 = ResCommonResponse(rt_cd="0", msg1="정상", data=[
            {"stck_cntg_hour": "090100", "stck_prpr": "90"},
            {"stck_cntg_hour": "090000", "stck_prpr": "89"},
        ])
        resp3 = ResCommonResponse(rt_cd="0", msg1="정상", data=[]) # End of data
        self.mock_market_data_service.get_intraday_minutes_today.side_effect = [resp1, resp2, resp3]

        # Act
        result = await self.stockQueryService.get_day_intraday_minutes_list("005930", session="REGULAR")

        # Assert
        self.assertEqual(len(result), 4)
        self.assertEqual(result[0]["stck_cntg_hour"], "090000") # 시간 오름차순 정렬 확인
        self.assertEqual(result[3]["stck_cntg_hour"], "153000")
        self.assertEqual(self.mock_market_data_service.get_intraday_minutes_today.call_count, 2)
        # 첫 호출 커서 확인
        self.mock_market_data_service.get_intraday_minutes_today.assert_any_call(stock_code="005930", input_hour_1="153000")

    async def test_get_day_intraday_minutes_list_regular_session_follows_special_market_hours(self):
        """수능일처럼 개장·마감이 늦춰진 날은 REGULAR 기본 구간도 시계의 당일 구간을 따른다."""
        self.mock_market_clock.get_current_kst_time.return_value = MagicMock(
            strftime=MagicMock(return_value="20261119")
        )
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x
        self.mock_market_clock.get_regular_session_hhmmss.return_value = ("100000", "163000")
        self.mock_market_data_service.get_intraday_minutes_today.side_effect = [
            ResCommonResponse(rt_cd="0", msg1="OK", data=[
                {"stck_cntg_hour": "163000"},
                {"stck_cntg_hour": "100000"},
                {"stck_cntg_hour": "095900"},
            ]),
            ResCommonResponse(rt_cd="0", msg1="OK", data=[]),
        ]
        self.mock_market_clock.dec_minute.return_value = "095800"

        result = await self.stockQueryService.get_day_intraday_minutes_list("005930", session="REGULAR")

        self.mock_market_data_service.get_intraday_minutes_today.assert_any_call(
            stock_code="005930", input_hour_1="163000"
        )
        self.assertEqual([r["stck_cntg_hour"] for r in result], ["100000", "163000"])
        target = self.mock_market_clock.get_regular_session_hhmmss.call_args.args[0]
        self.assertEqual(target.strftime("%Y%m%d"), "20261119")

    async def test_get_day_intraday_minutes_list_today_with_date_uses_today_api(self):
        """오늘 날짜를 명시해도 모의투자 지원 당일 분봉 API를 사용한다."""
        self.mock_market_data_service._env.is_paper_trading = True
        self.mock_market_clock.get_current_kst_time.return_value = MagicMock(
            strftime=MagicMock(return_value="20250101")
        )
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x.ljust(6, "0")
        self.mock_market_clock.dec_minute.return_value = "085900"

        resp = ResCommonResponse(
            rt_cd="0",
            msg1="OK",
            data={"output2": [{"stck_bsop_date": "20250101", "stck_cntg_hour": "090000"}]},
        )
        self.mock_market_data_service.get_intraday_minutes_today.side_effect = [
            resp,
            ResCommonResponse(rt_cd="0", msg1="OK", data=[]),
        ]

        result = await self.stockQueryService.get_day_intraday_minutes_list(
            "005930", date_ymd="20250101", start_hhmmss="090000", end_hhmmss="090000"
        )

        self.assertEqual(len(result), 1)
        self.mock_market_data_service.get_intraday_minutes_today.assert_called()
        self.mock_market_data_service.get_intraday_minutes_by_date.assert_not_called()

    async def test_get_day_intraday_minutes_list_extract_rows_dict_unknown_key(self):
        """_extract_rows: dict 응답이지만 알려진 키가 없을 때 (Line 697 coverage)"""
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x
        
        # _fetch_batch returns a dict without output2/rows/data
        resp = ResCommonResponse(rt_cd="0", msg1="OK", data={"unknown": []})
        self.mock_market_data_service.get_intraday_minutes_by_date.return_value = resp
        
        result = await self.stockQueryService.get_day_intraday_minutes_list("005930", date_ymd="20250101")
        
        self.assertEqual(result, [])

    async def test_get_day_intraday_minutes_list_extract_rows_dict_not_list(self):
        """_extract_rows: dict 응답의 값이 리스트가 아닐 때 (Line 697 coverage)"""
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x
        
        resp = ResCommonResponse(rt_cd="0", msg1="OK", data={"output2": "not_a_list"})
        self.mock_market_data_service.get_intraday_minutes_by_date.return_value = resp
        
        result = await self.stockQueryService.get_day_intraday_minutes_list("005930", date_ymd="20250101")
        
        self.assertEqual(result, [])

    async def test_get_day_intraday_minutes_list_loop_break_on_none_resp(self):
        """루프 중 resp가 None이면 중단 (Line 723 coverage)"""
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x
        
        self.mock_market_data_service.get_intraday_minutes_by_date.return_value = None
        
        result = await self.stockQueryService.get_day_intraday_minutes_list("005930", date_ymd="20250101")
        self.assertEqual(result, [])

    async def test_get_day_intraday_minutes_list_loop_break_on_fail_rt_cd(self):
        """루프 중 rt_cd가 0이 아니면 중단 (Line 723 coverage)"""
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x
        
        self.mock_market_data_service.get_intraday_minutes_by_date.return_value = ResCommonResponse(
            rt_cd="1", msg1="Fail", data=[]
        )
        
        result = await self.stockQueryService.get_day_intraday_minutes_list("005930", date_ymd="20250101")
        self.assertEqual(result, [])

    async def test_get_day_intraday_minutes_list_pagination_and_filtering(self):
        """페이지네이션, 필터링, added==0 로직 테스트 (Line 739-744, 751 coverage)"""
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x
        # dec_minute: 단순히 1분 뺀 문자열 반환 (HHMMSS)
        def mock_dec_minute(t, m):
            return f"{int(t)-m:06d}"
        self.mock_market_clock.dec_minute.side_effect = mock_dec_minute

        # Batch 1: 10:00:00 (valid), 09:01:00 (valid) -> min 090100 -> next cursor 090099 (mock logic)
        data1 = [
            {"stck_bsop_date": "20250101", "stck_cntg_hour": "100000", "price": 100},
            {"stck_bsop_date": "20250101", "stck_cntg_hour": "090100", "price": 90}
        ]
        resp1 = ResCommonResponse(rt_cd="0", msg1="OK", data=data1)
        
        # Batch 2 (Filtered out) -> added=0 -> next cursor 085800 -> break loop if < start
        data2 = [
            {"stck_bsop_date": "20250101", "stck_cntg_hour": "085900", "price": 80}
        ]
        resp2 = ResCommonResponse(rt_cd="0", msg1="OK", data=data2)
        
        self.mock_market_data_service.get_intraday_minutes_by_date.side_effect = [resp1, resp2]
        
        # Call with range 09:00:00 to 15:40:00
        result = await self.stockQueryService.get_day_intraday_minutes_list(
            "005930", date_ymd="20250101", start_hhmmss="090000", end_hhmmss="153000"
        )
        
        # Result should contain only valid items, sorted by time
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["stck_cntg_hour"], "090100")
        self.assertEqual(result[1]["stck_cntg_hour"], "100000")
        
        # Verify calls
        self.assertEqual(self.mock_market_data_service.get_intraday_minutes_by_date.call_count, 2)

    async def test_get_day_intraday_minutes_list_stops_when_duplicate_batch_does_not_advance_cursor(self):
        """동일 응답으로 다음 커서가 진행하지 않으면 반복 호출을 중단한다."""
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x
        self.mock_market_clock.dec_minute.return_value = "095900"

        # Batch 1: 10:00:00
        data1 = [{"stck_bsop_date": "20250101", "stck_cntg_hour": "100000", "price": 100}]
        resp1 = ResCommonResponse(rt_cd="0", msg1="OK", data=data1)
        
        # Batch 2: 같은 10:00:00만 다시 반환되어 다음 커서도 09:59:00으로 동일하다.
        data2 = [{"stck_bsop_date": "20250101", "stck_cntg_hour": "100000", "price": 100}]
        resp2 = ResCommonResponse(rt_cd="0", msg1="OK", data=data2)

        self.mock_market_data_service.get_intraday_minutes_by_date.side_effect = [resp1, resp2]
        
        result = await self.stockQueryService.get_day_intraday_minutes_list(
            "005930", date_ymd="20250101", start_hhmmss="090000", end_hhmmss="120000"
        )
        
        self.assertEqual(result, data1)
        self.assertEqual(self.mock_market_data_service.get_intraday_minutes_by_date.call_count, 2)

    async def test_get_day_intraday_minutes_list_ignores_rows_without_trade_time(self):
        """체결시간 없는 행은 23:59 커서를 만들지 않고 무시한다."""
        self.mock_market_data_service._env.is_paper_trading = False

        def normalize_hhmmss(value):
            digits = "".join(ch for ch in str(value or "") if ch.isdigit())
            return digits[-6:].rjust(6, "0")

        self.mock_market_clock.to_hhmmss.side_effect = normalize_hhmmss
        self.mock_market_clock.dec_minute.return_value = "235900"
        resp = ResCommonResponse(
            rt_cd="0",
            msg1="OK",
            data=[{"stck_bsop_date": "20250101", "stck_cntg_hour": ""}],
        )
        self.mock_market_data_service.get_intraday_minutes_by_date.return_value = resp

        result = await self.stockQueryService.get_day_intraday_minutes_list(
            "005930",
            date_ymd="20250101",
            start_hhmmss="090000",
            end_hhmmss="153000",
        )

        self.assertEqual(result, [])
        self.mock_market_data_service.get_intraday_minutes_by_date.assert_called_once()

    async def test_get_day_intraday_minutes_list_by_date_extended_session(self):
        """get_day_intraday_minutes_list 특정일, 확장 세션 테스트"""
        # Arrange
        self.mock_market_data_service._env.is_paper_trading = False # 실전투자 환경
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x.ljust(6, '0')
        self.mock_market_clock.dec_minute.side_effect = ["080000"]

        # API 응답 모킹
        resp1 = ResCommonResponse(rt_cd="0", msg1="정상", data={"output2": [
            {"stck_bsop_date": "20230101", "stck_cntg_hour": "195900", "stck_prpr": "100"},
            {"stck_bsop_date": "20230101", "stck_cntg_hour": "080100", "stck_prpr": "90"},
        ]})
        resp2 = ResCommonResponse(rt_cd="0", msg1="정상", data=[])
        self.mock_market_data_service.get_intraday_minutes_by_date.side_effect = [resp1, resp2]

        # Act
        result = await self.stockQueryService.get_day_intraday_minutes_list(
            "005930", date_ymd="20230101", session="EXTENDED"
        )

        # Assert
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["stck_cntg_hour"], "080100")
        self.assertEqual(result[1]["stck_cntg_hour"], "195900")
        self.assertEqual(self.mock_market_data_service.get_intraday_minutes_by_date.call_count, 2)
        # 첫 호출 커서 확인
        self.mock_market_data_service.get_intraday_minutes_by_date.assert_any_call(
            stock_code="005930", input_date_1="20230101", input_hour_1="200000"
        )

    async def test_get_day_intraday_minutes_list_extract_rows_output2(self):
        """_extract_rows가 output2 키를 처리하는지 테스트"""
        await self._helper_test_extract_rows("output2")

    async def test_get_day_intraday_minutes_list_extract_rows_rows(self):
        """_extract_rows가 rows 키를 처리하는지 테스트"""
        await self._helper_test_extract_rows("rows")

    async def test_get_day_intraday_minutes_list_extract_rows_data(self):
        """_extract_rows가 data 키를 처리하는지 테스트"""
        await self._helper_test_extract_rows("data")

    async def _helper_test_extract_rows(self, data_key):
        """_extract_rows가 다양한 응답 구조를 처리하는지 테스트"""
        # Arrange
        self.mock_market_data_service._env.is_paper_trading = False
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x.ljust(6, '0')
        self.mock_market_clock.dec_minute.return_value = "085900"

        api_data = {data_key: [{"stck_bsop_date": "20230101", "stck_cntg_hour": "090000"}]}
        resp = ResCommonResponse(rt_cd="0", msg1="정상", data=api_data)
        self.mock_market_data_service.get_intraday_minutes_by_date.side_effect = [resp, ResCommonResponse(rt_cd="0", msg1="정상", data=[])]

        # Act
        result = await self.stockQueryService.get_day_intraday_minutes_list(
            "005930", date_ymd="20230101", start_hhmmss="090000", end_hhmmss="090000"
        )

        # Assert
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["stck_cntg_hour"], "090000")

    async def test_get_day_intraday_minutes_list_api_fail(self):
        """get_day_intraday_minutes_list API 실패 시 중단 테스트"""
        # Arrange
        self.mock_market_data_service._env.is_paper_trading = True
        self.mock_market_clock.get_current_kst_time.return_value = MagicMock(strftime=MagicMock(return_value="20230101"))
        self.mock_market_clock.to_hhmmss.side_effect = lambda x: x.ljust(6, '0')

        resp_fail = ResCommonResponse(rt_cd="1", msg1="API 오류")
        self.mock_market_data_service.get_intraday_minutes_today.return_value = resp_fail

        # Act
        result = await self.stockQueryService.get_day_intraday_minutes_list("005930")

        # Assert
        self.assertEqual(len(result), 0)
        self.mock_market_data_service.get_intraday_minutes_today.assert_called_once()



class TestHandleCurrentUpperLimitStocks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.mock_market_data_service = AsyncMock()
        self.mock_logger = MagicMock()

        from services.stock_query_service import StockQueryService  # 필요 시 수정
        self.service = StockQueryService(
            market_data_service=self.mock_market_data_service,
            logger=self.mock_logger,
            market_clock=None
        )

    def _create_dummy_fluctuation(self, overrides=None):
        data = {
            "stck_shrn_iscd": "000000", "data_rank": "1", "hts_kor_isnm": "Dummy", "stck_prpr": "1000",
            "prdy_vrss": "10", "prdy_vrss_sign": "2", "prdy_ctrt": "1.0", "acml_vol": "10000",
            "stck_hgpr": "1100", "hgpr_hour": "100000", "acml_hgpr_date": "20230101", "stck_lwpr": "900",
            "lwpr_hour": "090000", "acml_lwpr_date": "20230101", "lwpr_vrss_prpr_rate": "10.0",
            "dsgt_date_clpr_vrss_prpr_rate": "0.0", "cnnt_ascn_dynu": "1", "hgpr_vrss_prpr_rate": "-10.0",
            "cnnt_down_dynu": "0", "oprc_vrss_prpr_sign": "2", "oprc_vrss_prpr": "100",
            "oprc_vrss_prpr_rate": "10.0", "prd_rsfl": "100", "prd_rsfl_rate": "10.0"
        }
        if overrides:
            data.update(overrides)
        return ResFluctuation.from_dict(data)

    async def test_success_case(self):
        """Test the successful case where upper limit stocks are found."""
        # 1) 상승률 상위 목록 모킹 (서비스가 이걸 먼저 호출함)
        top30_sample = [
            self._create_dummy_fluctuation({
                "stck_shrn_iscd": "000660",
                "hts_kor_isnm": "SK하이닉스",
                "stck_prpr": "120000",
                "prdy_ctrt": "29.9",
                "prdy_vrss": "30000",
                "data_rank": "1",
            }),
        ]
        self.mock_market_data_service.get_top_rise_fall_stocks.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=top30_sample
        )

        # 2) 상한가 필터 결과 모킹 (서비스가 위 data로 이걸 호출함)
        self.mock_market_data_service.get_current_upper_limit_stocks.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value,
            msg1="성공",
            data=[
                ResBasicStockInfo(
                    name="SK하이닉스",
                    code="000660",
                    current_price=120000,
                    change_rate=29.9,
                    prdy_ctrt=29.9
                )
            ]
        )

        # 실행
        res = await self.service.handle_current_upper_limit_stocks()

        # 로그(부분 포함) 검증
        assert any(
            "현재 상한가" in call.args[0] for call in self.mock_logger.info.call_args_list
        ), "로그에 '현재 상한가' 문구가 포함되지 않았습니다."

        # 호출 검증
        self.mock_market_data_service.get_top_rise_fall_stocks.assert_called_once_with(rise=True)
        self.mock_market_data_service.get_current_upper_limit_stocks.assert_called_once()

        # 결과 검증
        assert res.rt_cd == ErrorCode.SUCCESS.value
        assert isinstance(res.data, list) and len(res.data) == 1
        item = res.data[0]
        assert item.code == "000660"
        assert item.name == "SK하이닉스"
        assert item.current_price == 120000
        assert item.prdy_ctrt == 29.9
        assert item.change_rate == 29.9

    @pytest.mark.asyncio
    async def test_no_upper_limit_stocks(self):
        """상한가 종목이 하나도 없을 때"""

        # 1) 현재 코드가 실제로 호출하는 메서드를 모킹
        top30 = [
            self._create_dummy_fluctuation({
                "stck_shrn_iscd": "000660",
                "hts_kor_isnm": "종목A",
                "stck_prpr": "10000",
                "prdy_ctrt": "5.0",  # 상한가 아님
                "prdy_vrss": "500",
                "data_rank": "1",
            })
        ]
        self.mock_market_data_service.get_top_rise_fall_stocks.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="정상", data=top30
        )

        # 2) 상한가 필터 결과: 없음
        self.mock_market_data_service.get_current_upper_limit_stocks.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value,  # 또는 실패코드여도 됨 — 구현에 맞춰 조정
            msg1="데이터 없음",
            data=[]
        )

        # 실행
        res = await self.service.handle_current_upper_limit_stocks()

        # 호출 검증 (키워드 인자 rise=True로 호출됨 주의)
        self.mock_market_data_service.get_top_rise_fall_stocks.assert_called_once_with(rise=True)
        self.mock_market_data_service.get_current_upper_limit_stocks.assert_called_once_with(top30)

        # 반환값 검증: 데이터가 비어있음
        assert isinstance(res.data, list)
        assert len(res.data) == 0

        # 로그 검증은 '문구 포함' 또는 '시작 로그 존재' 정도로 완화
        # 정확한 마지막 호출값 강제 X
        assert any(
            "현재 상한가" in call.args[0] for call in self.mock_logger.info.call_args_list
        ), "info 로그에 '현재 상한가' 문구가 포함되어야 합니다."

    async def test_handle_current_upper_limit_stocks_rise_fail(self):
        """handle_current_upper_limit_stocks: 상승률 조회 실패 (Line 378 coverage)"""
        self.mock_market_data_service.get_top_rise_fall_stocks.return_value = ResCommonResponse(
            rt_cd="1", msg1="Fail", data=None
        )
        
        result = await self.service.handle_current_upper_limit_stocks()
        
        self.assertEqual(result.rt_cd, "1")
        self.mock_logger.warning.assert_called_with("상승률 조회 실패.")

    async def test_handle_current_upper_limit_stocks_filter_fail(self):
        """handle_current_upper_limit_stocks: 상한가 필터링 실패 (Line 385 coverage)"""
        self.mock_market_data_service.get_top_rise_fall_stocks.return_value = ResCommonResponse(
            rt_cd="0", msg1="OK", data=[]
        )
        self.mock_market_data_service.get_current_upper_limit_stocks.return_value = ResCommonResponse(
            rt_cd="1", msg1="Fail", data=None
        )
        
        result = await self.service.handle_current_upper_limit_stocks()
        
        self.assertEqual(result.rt_cd, "1")
        self.mock_logger.info.assert_called_with("현재 상한가 종목 없음.")


    @pytest.mark.asyncio
    async def test_exception_during_processing(self):
        # ✅ 현재 코드 경로에서 실제로 호출되는 메서드를 터뜨림
        self.mock_market_data_service.get_top_rise_fall_stocks.side_effect = Exception("예외 발생")

        # 실행
        with pytest.raises(Exception, match="예외 발생"):
            await self.service.handle_current_upper_limit_stocks()

        # 에러 로그가 찍혔는지 확인
        self.mock_logger.error.assert_called()
        # (선택) 메시지 내용까지 확인하고 싶으면:
        assert any("오류 발생" in str(call.args[0]) for call in self.mock_logger.error.call_args_list)


# ── 외국인 순매수/순매도 카테고리 (RankingTask 연동) ───

class TestHandleGetTopStocksForeign(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.mock_market_data_service = AsyncMock()
        self.mock_logger = MagicMock()
        self.mock_market_clock = MagicMock()
        self.mock_ranking_task = MagicMock()

        # Configure AsyncMock for async methods
        self.mock_ranking_task.get_foreign_net_buy_ranking = AsyncMock()
        self.mock_ranking_task.get_foreign_net_sell_ranking = AsyncMock()
        self.mock_ranking_task.get_inst_net_buy_ranking = AsyncMock()
        self.mock_ranking_task.get_inst_net_sell_ranking = AsyncMock()
        self.mock_ranking_task.get_prsn_net_buy_ranking = AsyncMock()
        self.mock_ranking_task.get_prsn_net_sell_ranking = AsyncMock()
        self.mock_ranking_task.get_trading_value_ranking = AsyncMock()

        self.service = StockQueryService(
            market_data_service=self.mock_market_data_service,
            logger=self.mock_logger,
            market_clock=self.mock_market_clock,
            ranking_task=self.mock_ranking_task,
        )

    async def test_foreign_buy_calls_ranking_task(self):
        """foreign_buy → ranking_task.get_foreign_net_buy_ranking() 호출."""
        self.mock_ranking_task.get_foreign_net_buy_ranking.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK",
            data=[{"data_rank": "1", "hts_kor_isnm": "삼성전자", "glob_ntby_qty": "500"}]
        )

        result = await self.service.handle_get_top_stocks("foreign_buy")

        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_ranking_task.get_foreign_net_buy_ranking.assert_called_once()
        self.mock_logger.info.assert_called_with("외인 순매수 상위 종목 조회 성공")

    async def test_foreign_sell_calls_ranking_task(self):
        """foreign_sell → ranking_task.get_foreign_net_sell_ranking() 호출."""
        self.mock_ranking_task.get_foreign_net_sell_ranking.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK",
            data=[{"data_rank": "1", "hts_kor_isnm": "SK하이닉스", "glob_ntby_qty": "-200"}]
        )

        result = await self.service.handle_get_top_stocks("foreign_sell")

        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_ranking_task.get_foreign_net_sell_ranking.assert_called_once()

    async def test_foreign_buy_without_ranking_task(self):
        """ranking_task 없으면 foreign_buy는 지원하지 않는 카테고리."""
        service_no_bg = StockQueryService(
            market_data_service=self.mock_market_data_service,
            logger=self.mock_logger,
            market_clock=self.mock_market_clock,
            ranking_task=None,
        )

        result = await service_no_bg.handle_get_top_stocks("foreign_buy")
        self.assertEqual(result.rt_cd, ErrorCode.INVALID_INPUT.value)

    async def test_inst_buy_calls_ranking_task(self):
        """inst_buy → ranking_task.get_inst_net_buy_ranking() 호출."""
        self.mock_ranking_task.get_inst_net_buy_ranking.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK",
            data=[{"data_rank": "1", "hts_kor_isnm": "삼성전자", "orgn_ntby_qty": "300"}]
        )

        result = await self.service.handle_get_top_stocks("inst_buy")

        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_ranking_task.get_inst_net_buy_ranking.assert_called_once()

    async def test_inst_sell_calls_ranking_task(self):
        """inst_sell → ranking_task.get_inst_net_sell_ranking() 호출."""
        self.mock_ranking_task.get_inst_net_sell_ranking.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK",
            data=[{"data_rank": "1", "hts_kor_isnm": "NAVER", "orgn_ntby_qty": "-100"}]
        )

        result = await self.service.handle_get_top_stocks("inst_sell")

        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_ranking_task.get_inst_net_sell_ranking.assert_called_once()

    async def test_prsn_buy_calls_ranking_task(self):
        """prsn_buy → ranking_task.get_prsn_net_buy_ranking() 호출."""
        self.mock_ranking_task.get_prsn_net_buy_ranking.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK",
            data=[{"data_rank": "1", "hts_kor_isnm": "카카오", "prsn_ntby_qty": "1000"}]
        )

        result = await self.service.handle_get_top_stocks("prsn_buy")

        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_ranking_task.get_prsn_net_buy_ranking.assert_called_once()

    async def test_prsn_sell_calls_ranking_task(self):
        """prsn_sell → ranking_task.get_prsn_net_sell_ranking() 호출."""
        self.mock_ranking_task.get_prsn_net_sell_ranking.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK",
            data=[{"data_rank": "1", "hts_kor_isnm": "SK하이닉스", "prsn_ntby_qty": "-500"}]
        )

        result = await self.service.handle_get_top_stocks("prsn_sell")

        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_ranking_task.get_prsn_net_sell_ranking.assert_called_once()

    async def test_trading_value_calls_ranking_task(self):
        """trading_value → ranking_task.get_trading_value_ranking() 호출."""
        self.mock_ranking_task.get_trading_value_ranking.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK",
            data=[{"data_rank": "1", "hts_kor_isnm": "삼성전자", "acml_tr_pbmn": "5000000000"}]
        )

        result = await self.service.handle_get_top_stocks("trading_value")

        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_ranking_task.get_trading_value_ranking.assert_called_once()

    async def test_trading_value_without_ranking_task_uses_trading_service(self):
        """ranking_task 없으면 trading_value는 trading_service.get_top_trading_value_stocks() 호출."""
        service_no_bg = StockQueryService(
            market_data_service=self.mock_market_data_service,
            logger=self.mock_logger,
            market_clock=self.mock_market_clock,
            ranking_task=None,
        )
        self.mock_market_data_service.get_top_trading_value_stocks.return_value = ResCommonResponse(
            rt_cd=ErrorCode.SUCCESS.value, msg1="OK",
            data=[{"data_rank": "1", "hts_kor_isnm": "삼성전자", "acml_tr_pbmn": "3000000000"}]
        )

        result = await service_no_bg.handle_get_top_stocks("trading_value")

        self.assertEqual(result.rt_cd, ErrorCode.SUCCESS.value)
        self.mock_market_data_service.get_top_trading_value_stocks.assert_awaited_once()

    async def test_rise_uses_basic_ranking_cache(self):
        """장마감 후 캐시가 있으면 캐시 우선 사용."""
        cached_resp = ResCommonResponse(rt_cd="0", msg1="캐시", data=[{"cached": True}])
        self.mock_ranking_task.get_basic_ranking_cache.return_value = cached_resp

        result = await self.service.handle_get_top_stocks("rise")
        assert result == cached_resp
        self.mock_ranking_task.get_basic_ranking_cache.assert_called_once_with("rise")

    async def test_rise_falls_through_when_no_cache(self):
        """캐시 없으면 trading_service 호출."""
        self.mock_ranking_task.get_basic_ranking_cache.return_value = None
        self.mock_market_data_service.get_top_rise_fall_stocks.return_value = ResCommonResponse(
            rt_cd="0", msg1="OK", data=[{"name": "live"}]
        )

        result = await self.service.handle_get_top_stocks("rise")
        assert result.data[0]["name"] == "live"
