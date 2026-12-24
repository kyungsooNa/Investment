# brokers/korea_investment/korea_invest_account_api.py

from datetime import datetime

import httpx
from brokers.korea_investment.korea_invest_api_base import KoreaInvestApiBase
from brokers.korea_investment.korea_invest_env import KoreaInvestApiEnv
from brokers.korea_investment.korea_invest_params_provider import Params
from brokers.korea_investment.korea_invest_header_provider import KoreaInvestHeaderProvider
from brokers.korea_investment.korea_invest_url_provider import KoreaInvestUrlProvider
from brokers.korea_investment.korea_invest_url_keys import EndpointKey
from brokers.korea_investment.korea_invest_trid_provider import KoreaInvestTrIdProvider
from typing import Optional
from common.types import ErrorCode, ResCommonResponse, Exchange


def _account_exchange_code(exchange: Exchange) -> str:
    if exchange == Exchange.NXT:
        return "NX"
    if exchange == Exchange.KRX:
        return "KRX"
    return exchange.value


class KoreaInvestApiAccount(KoreaInvestApiBase):
    MAX_PAGES = 50  # 연속조회 상한 (1페이지 최소 15건: 모의 체결내역)

    def __init__(self,
                 env: KoreaInvestApiEnv,
                 logger=None,
                 market_clock=None,
                 async_client: Optional[httpx.AsyncClient] = None,
                 header_provider: Optional[KoreaInvestHeaderProvider] = None,
                 url_provider: Optional[KoreaInvestUrlProvider] = None,
                 trid_provider: Optional[KoreaInvestTrIdProvider] = None):
        super().__init__(env,
                         logger,
                         market_clock,
                         async_client=async_client,
                         header_provider=header_provider,
                         url_provider=url_provider,
                         trid_provider=trid_provider)

    async def get_account_balance(self, exchange: Exchange = Exchange.KRX) -> ResCommonResponse:
        """
        모의투자 또는 실전투자 계좌의 잔고를 조회하는 메서드.
        투자환경(env)에 따라 자동 분기된다.
        exchange=Exchange.NXT 인 경우 시간외단일가 파라미터(AFHR_FLPR_YN)를 "X"로 설정한다.

        보유 종목이 한 페이지를 넘으면 끝까지 이어서 조회한다(`_call_paged`).
        """
        full_config = self._env.active_config

        is_paper = self._env.is_paper_trading  # 모의투자 여부 판단
        tr_id = self._trid_provider.account_inquire_balance()  # 모드에 따라 자동

        full_account_number = full_config['stock_account_number']
        if '-' in full_account_number and len(full_account_number.split('-')[1]) == 2:
            cano, acnt_prdt_cd = full_account_number.split('-')
        else:
            cano = full_account_number
            acnt_prdt_cd = "01"

        # NXT 거래소는 AFHR_FLPR_YN을 "X"로 설정
        afhr_flpr_yn = "X" if exchange == Exchange.NXT else "N"

        mode_str = "모의투자" if is_paper else "실전투자"
        self._logger.info(f"{mode_str} 계좌 잔고 조회 시도...")

        params = Params.account_balance(cano=cano, acnt_prdt_cd=acnt_prdt_cd, afhr_flpr_yn=afhr_flpr_yn)
        return await self._call_paged(
            EndpointKey.INQUIRE_BALANCE, tr_id=tr_id, params=params, rows_key="output1", retry_count=3,
        )

    async def _call_paged(
        self, endpoint: EndpointKey, *, tr_id: str, params: dict, rows_key: str, retry_count: int,
    ) -> ResCommonResponse:
        """연속조회로 모든 페이지의 rows_key 목록을 합쳐 돌려준다. 나머지 필드는 첫 페이지 값이다.

        도중에 실패하면 일부 목록을 돌려주지 않고 전체를 실패로 처리한다. 빠진 종목·주문이
        청산되거나 취소된 것으로 처리되면 잘못된 대사나 중복 주문으로 이어지기 때문이다.
        """
        custtype = self._env.active_config["custtype"]
        first_page: Optional[ResCommonResponse] = None
        rows: list = []
        tr_cont = ""
        for _ in range(self.MAX_PAGES):
            # 헤더는 다른 계좌 API 와 공유되므로 페이지마다 다시 설정한다
            self._headers.set_tr_id(tr_id)
            self._headers.set_custtype(custtype)
            page = await self.call_api(
                "GET", endpoint, params=params, tr_cont=tr_cont,
                # 이어 부르는 페이지는 초당 호출 제한에 걸리기 쉬워 재시도를 보장한다
                retry_count=max(retry_count, 3) if tr_cont else retry_count,
            )
            if page.rt_cd != ErrorCode.SUCCESS.value:
                return page

            has_next = page.data.pop("tr_cont", "") in ("F", "M")
            if first_page is None:
                first_page = page
                if not has_next:
                    return page
            rows.extend(page.data.get(rows_key) or [])
            if not has_next:
                first_page.data[rows_key] = rows
                return first_page

            next_key = str(page.data.get("ctx_area_nk100") or "").strip()
            if not next_key:
                break
            params = {
                **params,
                "CTX_AREA_FK100": str(page.data.get("ctx_area_fk100") or "").strip(),
                "CTX_AREA_NK100": next_key,
            }
            tr_cont = "N"

        self._logger.error(f"연속조회 실패: endpoint={endpoint}, 누적 {len(rows)}건")
        return ResCommonResponse(
            rt_cd=ErrorCode.API_ERROR.value,
            msg1="연속조회를 끝까지 완료하지 못했습니다.",
            data=None,
        )

    async def inquire_daily_ccld(
        self,
        *,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        side_code: str = "00",
        stock_code: str = "",
        ccld_dvsn: str = "00",
        order_no: str = "",
        exchange: Exchange = Exchange.KRX,
    ) -> ResCommonResponse:
        """주문체결내역을 조회합니다. 활성 주문 polling 보정에 사용합니다."""
        today = datetime.now().strftime("%Y%m%d")
        start_date = start_date or today
        end_date = end_date or today

        full_config = self._env.active_config
        tr_id = self._trid_provider.account_inquire_daily_ccld()

        full_account_number = full_config["stock_account_number"]
        if "-" in full_account_number and len(full_account_number.split("-")[1]) == 2:
            cano, acnt_prdt_cd = full_account_number.split("-")
        else:
            cano = full_account_number
            acnt_prdt_cd = "01"

        exchange_code = _account_exchange_code(exchange)
        params = Params.inquire_daily_ccld(
            cano=cano,
            acnt_prdt_cd=acnt_prdt_cd,
            start_date=start_date,
            end_date=end_date,
            side_code=side_code,
            stock_code=stock_code,
            ccld_dvsn=ccld_dvsn,
            order_no=order_no,
            exchange_code=exchange_code,
        )

        self._logger.info(f"주문체결내역 조회 시도: 종목={stock_code or 'ALL'}, 주문번호={order_no or 'ALL'}")
        return await self._call_paged(
            EndpointKey.INQUIRE_DAILY_CCLD, tr_id=tr_id, params=params, rows_key="output1", retry_count=1,
        )

    async def inquire_unfilled_orders(
        self,
        exchange: Exchange = Exchange.KRX,
        inqr_dvsn_1: str = "0",
        inqr_dvsn_2: str = "0",
    ) -> ResCommonResponse:
        """미체결 주문(정정/취소 가능 주문) 목록을 조회합니다."""
        full_config = self._env.active_config
        tr_id = self._trid_provider.account_inquire_psbl_rvsecncl()

        full_account_number = full_config["stock_account_number"]
        if "-" in full_account_number and len(full_account_number.split("-")[1]) == 2:
            cano, acnt_prdt_cd = full_account_number.split("-")
        else:
            cano = full_account_number
            acnt_prdt_cd = "01"

        exchange_code = _account_exchange_code(exchange)
        params = Params.inquire_psbl_rvsecncl(
            cano=cano,
            acnt_prdt_cd=acnt_prdt_cd,
            inqr_dvsn_1=inqr_dvsn_1,
            inqr_dvsn_2=inqr_dvsn_2,
            exchange_code=exchange_code,
        )

        self._logger.info("미체결 주문 조회 시도...")
        return await self._call_paged(
            EndpointKey.INQUIRE_PSBL_RVSECNCL, tr_id=tr_id, params=params, rows_key="output", retry_count=1,
        )

    async def inquire_filled_history(
        self,
        *,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        exchange: Exchange = Exchange.KRX,
    ) -> ResCommonResponse:
        """당일 체결 내역만 조회합니다 (ccld_dvsn='01': 체결분만)."""
        return await self.inquire_daily_ccld(
            start_date=start_date,
            end_date=end_date,
            ccld_dvsn="01",
            exchange=exchange,
        )
