import pytest

from services.backtest_microstructure_quality import (
    MicrostructureQualityThresholds,
    format_optional_pct,
    summarize_capture_quality,
)


def test_quality_gate_excludes_nontrading_minute_series():
    payload = {
        "metadata": {"codes": ["live", "zero", "missing", "bad"]},
        "intraday_minutes": {
            "live": [
                {"stck_prpr": "10000", "cntg_vol": "0"},
                {"stck_prpr": "10010", "cntg_vol": "10"},
            ],
            "zero": [{"stck_prpr": "18720", "cntg_vol": "0"}] * 391,
            "missing": [{"stck_prpr": "10000"}],
            "bad": [{"stck_prpr": "0", "cntg_vol": "10"}],
        },
        "program_trades": {code: {} for code in ("live", "zero", "missing", "bad")},
    }

    summary = summarize_capture_quality(payload)

    assert summary["intraday_available"] == 1
    assert summary["intraday_coverage_pct"] == 25.0
    assert summary["invalid_minute_codes"] == ["zero", "missing", "bad"]
    assert "intraday_coverage_below_threshold" in summary["issues"]
    assert summary["quality_gate_passed"] is False


def test_summarize_capture_quality_uses_metadata_codes_and_program_db_fallbacks():
    payload = {
        "metadata": {
            "trade_date": "20260702",
            "codes": ["005930", "000660", "035420", "068270"],
            "program_source": "program_db",
            "program_fallback_codes": ["035420", "999999"],
            "quality": {
                "empty_minute_codes": ["068270"],
                "stale_minute_rows_dropped": {"005930": "2", "000660": None},
            },
        },
        "intraday_minutes": {
            "005930": [{"stck_prpr": "10000", "cntg_vol": "10"}],
            "000660": [{"stck_prpr": "10000", "cntg_vol": "10"}],
            "035420": [],
            "068270": [{"stck_prpr": "10000", "cntg_vol": "10"}],
        },
        "execution_strength": {
            "005930": 120.0,
            "000660": 130.0,
            "035420": None,
            "068270": 110.0,
        },
        "program_trades": {
            "005930": {"program_net_buy_qty": 1},
            "000660": {"program_net_buy_qty": -1},
            "035420": {"program_net_buy_qty": 0},
            "068270": None,
        },
        "program_trades_intraday": {
            "005930": [{"time": "100000", "program_net_buy_qty": 1}],
            "000660": [{"time": "100000", "program_net_buy_qty": -1}],
        },
    }

    summary = summarize_capture_quality(
        payload,
        thresholds=MicrostructureQualityThresholds(max_stale_rows=0),
    )

    assert summary["trade_date"] == "20260702"
    assert summary["codes"] == 4
    assert summary["intraday_coverage_pct"] == pytest.approx(75.0)
    assert summary["execution_strength_coverage_pct"] == pytest.approx(75.0)
    assert summary["program_overlay_coverage_pct"] == pytest.approx(75.0)
    assert summary["program_db_available"] == 2
    assert summary["program_db_coverage_pct"] == pytest.approx(50.0)
    assert summary["program_intraday_db_coverage_pct"] == pytest.approx(50.0)
    assert summary["program_fallback_codes"] == ["035420"]
    assert summary["stale_minute_rows_dropped"] == 2
    assert summary["issues"] == [
        "intraday_coverage_below_threshold",
        "program_overlay_coverage_below_threshold",
    ]


def test_quality_gate_requires_point_in_time_program_series_for_program_db_capture():
    payload = {
        "metadata": {
            "trade_date": "20260512",
            "codes": ["000001", "000002"],
            "program_source": "program_db",
            "program_fallback_codes": [],
        },
        "intraday_minutes": {code: [{"price": 10000, "volume": 10}] for code in ("000001", "000002")},
        "execution_strength": {"000001": 120.0, "000002": 121.0},
        "program_trades": {
            "000001": {"program_net_buy_qty": 10},
            "000002": {"program_net_buy_qty": 20},
        },
        "program_trades_intraday": {
            "000001": [{"time": "100000", "program_net_buy_qty": 10}],
            "000002": [],
        },
    }

    summary = summarize_capture_quality(payload)

    assert summary["program_intraday_db_coverage_pct"] == pytest.approx(50.0)
    assert "program_intraday_db_coverage_below_threshold" not in summary["issues"]

    payload["program_trades_intraday"] = {}
    summary = summarize_capture_quality(payload)
    assert "program_intraday_db_coverage_below_threshold" in summary["issues"]


def test_summarize_capture_quality_keeps_stale_rows_as_diagnostic_only():
    payload = {
        "metadata": {
            "trade_date": "20260702",
            "codes": ["005930", "000660"],
            "program_source": "program_db",
            "quality": {
                "empty_minute_codes": [],
                "stale_minute_rows_dropped": {"005930": 57},
            },
        },
        "intraday_minutes": {code: [{"price": 10000, "volume": 10}] for code in ("005930", "000660")},
        "execution_strength": {"005930": 120.0, "000660": 130.0},
        "program_trades": {
            "005930": {"program_net_buy_qty": 1},
            "000660": {"program_net_buy_qty": -1},
        },
        "program_trades_intraday": {
            "005930": [{"time": "100000", "program_net_buy_qty": 1}],
            "000660": [{"time": "100000", "program_net_buy_qty": -1}],
        },
    }

    summary = summarize_capture_quality(
        payload,
        thresholds=MicrostructureQualityThresholds(max_stale_rows=0),
    )

    assert summary["stale_minute_rows_dropped"] == 57
    assert "stale_minute_rows_present" not in summary["issues"]
    assert summary["quality_gate_passed"] is True


def test_summarize_capture_quality_falls_back_to_resolved_codes_when_metadata_missing():
    summary = summarize_capture_quality(
        {
            "metadata": {"program_source": "daily_rest"},
            "intraday_minutes": {"005930": [{"price": 10000, "volume": 10}]},
            "execution_strength": {"005930": 120.0},
            "program_trades": {"005930": {"program_net_buy_qty": 1}},
        },
        fallback_codes=["005930"],
    )

    assert summary["codes"] == 1
    assert summary["quality_gate_passed"] is True


def test_format_optional_pct_formats_numbers_and_missing_values():
    assert format_optional_pct(12.345) == "12.3%"
    assert format_optional_pct(None) == "-"


def _es_payload(intraday_by_code):
    codes = list(intraday_by_code)
    return {
        "metadata": {
            "trade_date": "20260704",
            "codes": codes,
            "execution_strength_source": "es_db",
        },
        "intraday_minutes": {code: [{"price": 10000, "volume": 10}] for code in codes},
        "execution_strength": {code: 100.0 for code in codes},
        "execution_strength_intraday": intraday_by_code,
        "program_trades": {code: {"program_net_buy_qty": 1} for code in codes},
    }


def test_execution_strength_db_coverage_computed_for_es_db_source():
    summary = summarize_capture_quality(
        _es_payload({
            "A": [{"time": "090001", "strength": 110.0}],
            "B": [],
        })
    )

    assert summary["execution_strength_source"] == "es_db"
    assert summary["execution_strength_db_available"] == 1
    assert summary["execution_strength_db_coverage_pct"] == 50.0
    assert "execution_strength_db_coverage_below_threshold" not in summary["issues"]


def test_execution_strength_db_coverage_below_threshold_flags_issue():
    summary = summarize_capture_quality(_es_payload({"A": [], "B": []}))

    assert summary["execution_strength_db_coverage_pct"] == 0.0
    assert "execution_strength_db_coverage_below_threshold" in summary["issues"]
    assert summary["quality_gate_passed"] is False


def test_execution_strength_db_coverage_absent_for_non_es_db_payload():
    # 구 payload(소스 메타 없음) 하위호환 — 커버리지 미계산, issue 없음
    payload = {
        "metadata": {"trade_date": "20260702", "codes": ["A"]},
        "intraday_minutes": {"A": [{"price": 10000, "volume": 10}]},
        "execution_strength": {"A": 100.0},
        "program_trades": {"A": {"program_net_buy_qty": 1}},
    }

    summary = summarize_capture_quality(payload)

    assert summary["execution_strength_source"] == ""
    assert summary["execution_strength_db_available"] is None
    assert summary["execution_strength_db_coverage_pct"] is None
    assert "execution_strength_db_coverage_below_threshold" not in summary["issues"]


def test_orderbook_db_coverage_is_gated_for_new_payloads():
    payload = _es_payload({
        "A": [{"time": "090001", "strength": 110.0}],
        "B": [{"time": "090001", "strength": 120.0}],
    })
    payload["metadata"]["orderbook_source"] = "orderbook_db"
    payload["orderbook_intraday"] = {
        "A": [{"time": "090001", "ask_price": 101, "bid_price": 100}],
        "B": [],
    }

    summary = summarize_capture_quality(
        payload,
        thresholds=MicrostructureQualityThresholds(
            min_orderbook_db_coverage_pct=60.0,
            min_orderbook_rows_per_code=1,
        ),
    )

    assert summary["orderbook_db_available"] == 1
    assert summary["orderbook_db_coverage_pct"] == 50.0
    assert "orderbook_db_coverage_below_threshold" in summary["issues"]


def test_orderbook_sparse_code_is_not_counted_as_db_coverage():
    payload = _es_payload({
        "A": [{"time": "090001", "strength": 110.0}],
    })
    payload["metadata"]["orderbook_source"] = "orderbook_db"
    payload["orderbook_intraday"] = {
        "A": [{"time": "090001", "ask_price": 101, "bid_price": 100}],
    }

    summary = summarize_capture_quality(payload)

    assert summary["orderbook_db_available"] == 0
    assert summary["orderbook_sparse_codes"] == ["A"]
    assert "orderbook_db_coverage_below_threshold" in summary["issues"]


def test_time_series_coverage_warns_below_target_but_passes_at_hard_floor():
    rows = [{"time": f"0900{i:02d}", "ask_price": 101, "bid_price": 100} for i in range(30)]
    payload = _es_payload({
        "A": [{"time": "090001", "strength": 110.0}],
        "B": [],
    })
    payload["metadata"]["orderbook_source"] = "orderbook_db"
    payload["orderbook_intraday"] = {"A": rows, "B": []}

    summary = summarize_capture_quality(payload)

    assert summary["execution_strength_db_coverage_pct"] == 50.0
    assert summary["orderbook_db_coverage_pct"] == 50.0
    assert summary["quality_gate_passed"] is True
    assert summary["warnings"] == [
        "execution_strength_db_coverage_below_target",
        "orderbook_db_coverage_below_target",
    ]


def test_time_series_coverage_fails_below_fifty_percent_hard_floor():
    rows = [{"time": f"0900{i:02d}", "ask_price": 101, "bid_price": 100} for i in range(30)]
    payload = _es_payload({
        "A": [{"time": "090001", "strength": 110.0}],
        "B": [],
        "C": [],
    })
    payload["metadata"]["orderbook_source"] = "orderbook_db"
    payload["orderbook_intraday"] = {"A": rows, "B": [], "C": []}

    summary = summarize_capture_quality(payload)

    assert "execution_strength_db_coverage_below_threshold" in summary["issues"]
    assert "orderbook_db_coverage_below_threshold" in summary["issues"]
    assert summary["quality_gate_passed"] is False


def test_minervini_stage2_supplement_codes_do_not_dilute_microstructure_gate():
    """일봉 신호 전략 보충 종목은 수급 오버레이가 없어도 기존 코퍼스 게이트를 깨지 않는다 (todo 1-8)."""
    payload = {
        "metadata": {
            "trade_date": "20261106",
            "codes": ["000001", "000002", "900001", "900002", "900003"],
            "candidate_sources": {
                "base": ["000001"],
                "ranking_supplement": ["000002"],
                "minervini_stage2": ["900001", "900002", "900003"],
            },
            "program_source": "program_db",
            "program_fallback_codes": [],
        },
        "intraday_minutes": {code: [{"price": 10000, "volume": 10}] for code in ["000001", "000002", "900001", "900002", "900003"]},
        "execution_strength": {"000001": 120.0, "000002": 121.0},
        "program_trades": {
            "000001": {"program_net_buy_qty": 10},
            "000002": {"program_net_buy_qty": 20},
        },
        "program_trades_intraday": {
            "000001": [{"time": "100000", "program_net_buy_qty": 10}],
            "000002": [{"time": "100000", "program_net_buy_qty": 20}],
        },
    }

    summary = summarize_capture_quality(payload)

    assert summary["codes"] == 2
    assert summary["daily_signal_only_codes"] == 3
    assert summary["program_overlay_coverage_pct"] == pytest.approx(100.0)
    assert summary["program_intraday_db_coverage_pct"] == pytest.approx(100.0)
    assert summary["quality_gate_passed"] is True


def test_minervini_stage2_code_shared_with_base_stays_in_gate():
    payload = {
        "metadata": {
            "trade_date": "20261106",
            "codes": ["000001"],
            "candidate_sources": {"base": ["000001"], "minervini_stage2": []},
        },
        "intraday_minutes": {"000001": [{"price": 10000, "volume": 10}]},
        "program_trades": {"000001": {"program_net_buy_qty": 1}},
    }

    summary = summarize_capture_quality(payload)

    assert summary["codes"] == 1
    assert summary["daily_signal_only_codes"] == 0
