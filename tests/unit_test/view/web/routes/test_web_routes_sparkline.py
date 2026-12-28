"""랭킹 표 당일 미니 차트 API 테스트."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

CHART = {"prev_close": 100.0, "points": [[0.0, 101.0], [1.0, 102.0]]}
CASES = [
    ("ranking", "/api/sparklines?codes=", "get_domestic", "005930"),
    ("overseas_market", "/api/overseas/sparklines?symbols=", "get_overseas", "AAPL"),
]


def _prepare(ctx, method, **kwargs):
    ctx.enabled_market_modes = ["domestic", "overseas_us"]
    ctx.sparkline_service = MagicMock()
    mock = AsyncMock(**kwargs)
    setattr(ctx.sparkline_service, method, mock)
    return mock


@pytest.mark.parametrize("module,url,method,code", CASES)
async def test_sparklines_return_requested_codes(web_client, mock_web_ctx, module, url, method, code):
    with patch(f"view.web.routes.{module}._get_ctx", return_value=mock_web_ctx):
        mock = _prepare(mock_web_ctx, method, return_value={code: CHART})
        response = web_client.get(f"{url}{code}, ,")

    assert response.json() == {"rt_cd": "0", "msg1": "", "data": {code: CHART}}
    mock.assert_awaited_once_with([code])


@pytest.mark.parametrize("module,url,method,code", CASES)
async def test_sparklines_reject_more_than_100(web_client, mock_web_ctx, module, url, method, code):
    with patch(f"view.web.routes.{module}._get_ctx", return_value=mock_web_ctx):
        mock = _prepare(mock_web_ctx, method, return_value={})
        response = web_client.get(url + ",".join(f"A{i}" for i in range(101)))

    assert response.status_code == 400
    mock.assert_not_awaited()


@pytest.mark.parametrize("module,url,method,code", CASES)
async def test_sparklines_failure_degrades_to_empty(web_client, mock_web_ctx, module, url, method, code):
    with patch(f"view.web.routes.{module}._get_ctx", return_value=mock_web_ctx):
        _prepare(mock_web_ctx, method, side_effect=RuntimeError("boom"))
        response = web_client.get(url + code)

    assert response.status_code == 200
    assert response.json()["rt_cd"] == "1"
    assert response.json()["data"] == {}
