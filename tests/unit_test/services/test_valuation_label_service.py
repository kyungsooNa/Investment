"""국내 종목 업종 대비 밸류에이션 라벨(저평가/적정/고평가) 계산 테스트."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.valuation_label_service import (
    ValuationLabelService,
    build_valuation_labels,
)


def _row(code, per, pbr, eps=1000.0):
    return {"code": code, "name": code, "per": per, "pbr": pbr, "eps": eps}


def _semis(per_values, pbr_values=None):
    pbr_values = pbr_values or [1.0] * len(per_values)
    rows = [_row(f"S{i}", per, pbr) for i, (per, pbr) in enumerate(zip(per_values, pbr_values))]
    industry = {r["code"]: "반도체와반도체장비" for r in rows}
    return rows, industry


def test_lowest_per_and_pbr_in_industry_is_cheap():
    rows, industry = _semis([5, 10, 15, 20, 25, 30], [0.5, 1, 1.5, 2, 2.5, 3])

    labels = build_valuation_labels(rows, industry, trade_date="20261214")

    s0 = labels["S0"]
    assert s0["label"] == "cheap"
    assert s0["text"] == "업종 대비 낮음"
    assert s0["rule_version"] == 1
    assert s0["industry"] == "반도체와반도체장비"
    assert s0["peer_count"] == 5
    assert s0["industry_per_median"] == pytest.approx(17.5)
    assert s0["trade_date"] == "20261214"
    assert labels["S5"]["label"] == "expensive"
    assert labels["S5"]["text"] == "업종 대비 높음"


def test_middle_of_industry_is_fair():
    rows, industry = _semis([5, 10, 15, 20, 25, 30], [0.5, 1, 1.5, 2, 2.5, 3])

    labels = build_valuation_labels(rows, industry, trade_date="20261214")

    assert labels["S2"]["label"] == "fair"
    assert labels["S2"]["text"] == "업종 대비 중간"


def test_per_is_primary_when_pbr_points_in_the_opposite_direction():
    rows, industry = _semis([5, 10, 15, 20, 25, 30], [3, 2.5, 2, 1.5, 1, 0.5])

    labels = build_valuation_labels(rows, industry, trade_date="20261214")

    assert labels["S0"]["label"] == "cheap"
    assert labels["S0"]["metric_basis"] == "PER"
    assert labels["S0"]["pbr"] == 3


def test_negative_eps_without_per_is_loss_not_cheap():
    rows, industry = _semis([5, 10, 15, 20, 25, 30])
    rows.append(_row("L", None, 0.4, eps=-500.0))
    industry["L"] = "반도체와반도체장비"

    labels = build_valuation_labels(rows, industry, trade_date="20261214")

    assert labels["L"]["label"] == "loss"
    assert labels["L"]["text"] == "적자"


def test_loss_makers_are_excluded_from_per_peers():
    rows, industry = _semis([5, 10, 15, 20, 25, 30])
    rows.append(_row("L", 0, 0.4, eps=-500.0))
    industry["L"] = "반도체와반도체장비"

    labels = build_valuation_labels(rows, industry, trade_date="20261214")

    assert labels["S0"]["peer_count"] == 5


def test_too_few_peers_is_unknown():
    rows, industry = _semis([5, 10, 15, 20, 25])

    labels = build_valuation_labels(rows, industry, trade_date="20261214")

    assert labels["S0"]["label"] == "unknown"
    assert labels["S0"]["text"] == "판단불가"
    assert "부족" in labels["S0"]["reason"]


def test_missing_industry_is_unknown():
    rows, industry = _semis([5, 10, 15, 20, 25, 30])
    rows.append(_row("X", 3, 0.2))

    labels = build_valuation_labels(rows, industry, trade_date="20261214")

    assert labels["X"]["label"] == "unknown"
    assert "업종" in labels["X"]["reason"]


def test_financial_industry_uses_pbr_only():
    # PER 은 가장 비싸지만 PBR 이 가장 싸면 금융업종은 저평가로 본다.
    rows = [_row(f"B{i}", per, pbr) for i, (per, pbr) in
            enumerate(zip([30, 25, 20, 15, 10, 5], [0.2, 0.4, 0.6, 0.8, 1.0, 1.2]))]
    industry = {r["code"]: "은행" for r in rows}

    labels = build_valuation_labels(rows, industry, trade_date="20261214")

    assert labels["B0"]["label"] == "cheap"
    assert labels["B0"]["metric_basis"] == "PBR"


def test_financial_loss_maker_still_labeled_by_pbr():
    rows = [_row(f"B{i}", 5, pbr) for i, pbr in enumerate([0.2, 0.4, 0.6, 0.8, 1.0, 1.2])]
    rows[0]["per"] = None
    rows[0]["eps"] = -100.0
    industry = {r["code"]: "은행" for r in rows}

    labels = build_valuation_labels(rows, industry, trade_date="20261214")

    assert labels["B0"]["label"] == "cheap"


def _service(rows, industry, trade_date="20261214"):
    stock_repo = MagicMock()
    stock_repo.get_latest_trade_date = AsyncMock(return_value=trade_date)
    stock_repo.get_all_daily_snapshots = AsyncMock(return_value=rows)
    class_repo = MagicMock()
    class_repo.get_code_category_map = AsyncMock(return_value=industry)
    return ValuationLabelService(stock_repo, class_repo), stock_repo, class_repo


async def test_service_returns_only_requested_codes():
    rows, industry = _semis([5, 10, 15, 20, 25, 30])
    service, _, class_repo = _service(rows, industry)

    labels = await service.get_labels(["S0", "S5", "NOPE"])

    assert set(labels) == {"S0", "S5"}
    class_repo.get_code_category_map.assert_awaited_once_with("industry")


async def test_service_reuses_computation_for_same_trade_date():
    rows, industry = _semis([5, 10, 15, 20, 25, 30])
    service, stock_repo, _ = _service(rows, industry)

    await service.get_labels(["S0"])
    await service.get_labels(["S1"])

    assert stock_repo.get_all_daily_snapshots.await_count == 1


async def test_service_recomputes_when_trade_date_changes():
    rows, industry = _semis([5, 10, 15, 20, 25, 30])
    service, stock_repo, _ = _service(rows, industry)

    await service.get_labels(["S0"])
    stock_repo.get_latest_trade_date.return_value = "20261215"
    await service.get_labels(["S0"])

    assert stock_repo.get_all_daily_snapshots.await_count == 2


async def test_service_without_snapshot_returns_empty():
    service, _, _ = _service([], {}, trade_date=None)

    assert await service.get_labels(["S0"]) == {}


def test_custom_pbr_only_industries_for_us_sectors():
    """미국장은 GICS 섹터명을 쓰므로 PBR 전용 업종 목록을 호출자가 넘긴다."""
    rows = [_row(f"F{i}", per, pbr) for i, (per, pbr) in
            enumerate(zip([30, 25, 20, 15, 10, 5], [0.2, 0.4, 0.6, 0.8, 1.0, 1.2]))]
    industry = {r["code"]: "Financials" for r in rows}

    labels = build_valuation_labels(
        rows, industry, trade_date="20261214", pbr_only_industries={"Financials"}
    )

    assert labels["F0"]["metric_basis"] == "PBR"
    assert labels["F0"]["label"] == "cheap"
