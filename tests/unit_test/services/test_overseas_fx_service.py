import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from common.types import ErrorCode, ResCommonResponse
from services.overseas_fx_service import OverseasFxService


def response(data, code=ErrorCode.SUCCESS.value):
    return ResCommonResponse(rt_cd=code, msg1="test", data=data)


@pytest.fixture
def broker():
    return SimpleNamespace(
        get_overseas_present_balance=AsyncMock(return_value=response({"output2": [
            {"crcy_cd": "CNY", "frst_bltn_exrt": "200.28"},
            {"crcy_cd": "USD", "frst_bltn_exrt": "1340.90"},
        ]})),
        get_overseas_buying_power=AsyncMock(return_value=response({"output": {
            "tr_crcy_cd": "USD", "exrt": "1340.90",
        }})),
    )


async def test_present_balance_empty_holdings_selects_usd_and_cache(broker):
    now = [0.0]
    service = OverseasFxService(broker, clock=lambda: now[0])
    assert service.get_status()["state"] == "pending"
    assert await asyncio.gather(service.get_rate(), service.get_rate()) == [1340.9, 1340.9]
    now[0] = 299
    assert await service.get_rate() == 1340.9
    broker.get_overseas_present_balance.assert_awaited_once()
    broker.get_overseas_buying_power.assert_not_awaited()
    assert service.get_status()["source"] == "present_balance"
    now[0] = 300
    broker.get_overseas_present_balance.return_value = response({"output2": [
        {"crcy_cd": "USD", "frst_bltn_exrt": "1350"},
    ]})
    assert await service.get_rate() == 1350
    assert broker.get_overseas_present_balance.await_count == 2


@pytest.mark.parametrize("primary", [
    response({"output2": [{"crcy_cd": "JPY", "frst_bltn_exrt": "8.28"}]}),
    response({"output2": [{"crcy_cd": "USD", "frst_bltn_exrt": "nan"}]}),
    response({"output2": [{"crcy_cd": "USD", "frst_bltn_exrt": "1340"}]}, code=ErrorCode.API_ERROR.value),
    RuntimeError("unavailable"),
])
async def test_falls_back_to_buying_power(broker, primary):
    if isinstance(primary, Exception):
        broker.get_overseas_present_balance.side_effect = primary
    else:
        broker.get_overseas_present_balance.return_value = primary
    service = OverseasFxService(broker)
    assert await service.get_rate() == 1340.9
    assert service.get_status()["source"] == "buying_power"
    broker.get_overseas_buying_power.assert_awaited_once()


async def test_expired_rate_never_used_and_failures_are_retried_with_cooldown(broker):
    now = [0.0]
    service = OverseasFxService(broker, clock=lambda: now[0])
    assert await service.get_rate() == 1340.9
    now[0] = 300
    broker.get_overseas_present_balance.return_value = response({"output2": []})
    broker.get_overseas_buying_power.return_value = response({"output": {"tr_crcy_cd": "CNY", "exrt": "200"}})
    assert await service.get_rate() is None
    assert service.get_status()["state"] == "unavailable"
    assert service.get_status()["rate"] is None
    assert service.get_status()["last_error"]
    now[0] = 359
    assert await service.get_rate() is None
    assert broker.get_overseas_present_balance.await_count == 2
    now[0] = 360
    broker.get_overseas_buying_power.return_value = response({"output": {"tr_crcy_cd": "USD", "exrt": "1350"}})
    assert await service.get_rate() == 1350
    assert service.get_status()["last_error"] is None
