"""미국장 전용 USD 원장 테스트.

핵심 계약 2가지:
1. **부분 매도 분할** — PR #700 의 진범이 `log_sell` 이 qty 를 무시하고 lot 전체를
   SOLD 로 뒤집은 것이었다. 잔량이 원장에서 사라지면 다음 대사에서 고아가 된다.
2. **국내 비용 모델 미사용** — 증권거래세 0.2% 는 한국 전용이다. 미국은 온라인
   수수료 0.25%/side(왕복 0.5%) 기준으로 계산해야 한다.
"""
import pytest

from common.overseas_types import OverseasExchange
from repositories.overseas_trade_repository import OverseasTradeRepository


@pytest.fixture
def repo(tmp_path):
    return OverseasTradeRepository(db_path=str(tmp_path / "overseas_trade.db"))


def test_log_buy_creates_hold_lot(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 3, source="manual")

    holds = repo.get_holds()
    assert len(holds) == 1
    assert holds[0]["symbol"] == "AAPL"
    assert holds[0]["exchange"] == "NASD"
    assert holds[0]["currency"] == "USD"
    assert holds[0]["qty"] == 3
    assert holds[0]["status"] == "HOLD"


def test_repeated_buy_keeps_separate_lots(repo):
    """같은 심볼 재매수는 평단 병합이 아니라 별도 lot — 진입가별 청산 추적을 유지한다."""
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 3)
    repo.log_buy("AAPL", OverseasExchange.NASD, 200.0, 2)

    holds = repo.get_holds()
    assert [h["qty"] for h in holds] == [3, 2]
    assert [h["buy_price"] for h in holds] == [190.0, 200.0]


def test_partial_sell_keeps_remainder_as_hold(repo):
    """체결분만 SOLD 로 분리하고 잔량은 HOLD 로 남는다 (#700 회귀 잠금)."""
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 10)

    repo.log_sell("AAPL", 200.0, qty=4)

    holds = repo.get_holds()
    assert len(holds) == 1
    assert holds[0]["qty"] == 6

    solds = [t for t in repo.get_all_trades() if t["status"] == "SOLD"]
    assert len(solds) == 1
    assert solds[0]["qty"] == 4
    assert solds[0]["sell_price"] == 200.0
    assert solds[0]["buy_price"] == 190.0


def test_full_sell_closes_lot(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 5)

    repo.log_sell("AAPL", 200.0)

    assert repo.get_holds() == []
    solds = [t for t in repo.get_all_trades() if t["status"] == "SOLD"]
    assert len(solds) == 1
    assert solds[0]["qty"] == 5


def test_sell_spans_oldest_lots_first(repo):
    """여러 lot 보유 시 오래된 lot 부터 청산한다."""
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 3)
    repo.log_buy("AAPL", OverseasExchange.NASD, 200.0, 4)

    repo.log_sell("AAPL", 210.0, qty=5)

    holds = repo.get_holds()
    assert [(h["buy_price"], h["qty"]) for h in holds] == [(200.0, 2)]
    solds = sorted(
        (t for t in repo.get_all_trades() if t["status"] == "SOLD"),
        key=lambda t: t["buy_price"],
    )
    assert [(s["buy_price"], s["qty"]) for s in solds] == [(190.0, 3), (200.0, 2)]


def test_sell_more_than_held_closes_only_held(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 2)

    result = repo.log_sell("AAPL", 200.0, qty=10)

    assert result.sold_qty == 2
    assert repo.get_holds() == []


def test_sell_without_position_is_noop(repo):
    result = repo.log_sell("AAPL", 200.0, qty=1)

    assert result.sold_qty == 0
    assert repo.get_all_trades() == []


def test_summary_counts_only_sold(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 100.0, 1)
    repo.log_buy("MSFT", OverseasExchange.NASD, 100.0, 1)
    repo.log_sell("AAPL", 110.0)

    summary = repo.get_summary()

    assert summary["total_trades"] == 2   # HOLD + SOLD
    assert summary["sold_trades"] == 1
    assert summary["win_rate"] == 100.0


def test_return_uses_us_cost_model_not_domestic_tax(repo):
    """국내 증권거래세(0.2%)가 아니라 미국 왕복 수수료 0.5% 를 반영한다."""
    gross = repo.calculate_return(100.0, 110.0, apply_cost=False)
    net = repo.calculate_return(100.0, 110.0, apply_cost=True)

    assert gross == 10.0
    # 매수 100*0.25% + 매도 110*0.25% = 0.525 → (110-100-0.525)/100 = 9.475%
    assert net == pytest.approx(9.48, abs=0.01)


def test_sold_row_stores_net_return(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 100.0, 1)
    repo.log_sell("AAPL", 110.0)

    sold = [t for t in repo.get_all_trades() if t["status"] == "SOLD"][0]
    assert sold["return_rate"] == pytest.approx(9.48, abs=0.01)


# --- 체결 대사 (Phase 2) ---
#
# 기록 시점이 *주문 접수* 이라 미체결 지정가도 HOLD 로 잡힌다. 대사가 lot 단위로
# 성립하려면 주문번호가 있어야 한다 — 같은 심볼의 lot 이 여러 개면 수량 총합만으로는
# 어느 lot 이 미체결인지 구분할 수 없다.


def test_log_buy_stores_order_no(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 3, source="manual", order_no="0001234")

    assert repo.get_holds()[0]["order_no"] == "0001234"


def test_log_buy_stores_strategy_config_metadata(repo):
    repo.log_buy(
        "AAPL",
        OverseasExchange.NASD,
        190.0,
        3,
        source="LarryWilliamsVBO_overseas_intraday",
        config_hash="abc123def456",
        strategy_version="1",
    )

    trade = repo.get_all_trades()[0]
    assert trade["config_hash"] == "abc123def456"
    assert trade["strategy_version"] == "1"


def test_order_no_defaults_to_empty(repo):
    """주문번호 없이 기록된 lot 도 유효하다(대사 대상에서 빠질 뿐)."""
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 3)

    assert repo.get_holds()[0]["order_no"] == ""


def test_mark_canceled_removes_from_holds_without_deleting_row(repo):
    """미체결 lot 은 행을 지우지 않고 CANCELED 로 표시한다 — 기록 파괴 금지."""
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 3, order_no="0001234")
    trade_id = repo.get_holds()[0]["id"]

    repo.mark_canceled(trade_id, reason="fill_reconcile: 미체결")

    assert repo.get_holds() == []
    rows = repo.get_all_trades()
    assert len(rows) == 1
    assert rows[0]["status"] == "CANCELED"
    assert rows[0]["reason"] == "fill_reconcile: 미체결"


def test_mark_canceled_ignores_non_hold_row(repo):
    """이미 청산된 lot 을 취소로 뒤집으면 실현 성과가 사라진다."""
    repo.log_buy("AAPL", OverseasExchange.NASD, 100.0, 1)
    repo.log_sell("AAPL", 110.0)
    trade_id = repo.get_all_trades()[0]["id"]

    assert repo.mark_canceled(trade_id, reason="fill_reconcile: 미체결") is False
    assert repo.get_all_trades()[0]["status"] == "SOLD"


def test_adjust_qty_shrinks_partially_filled_lot(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 5, order_no="0001234")
    trade_id = repo.get_holds()[0]["id"]

    assert repo.adjust_qty(trade_id, 2, reason="fill_reconcile: 부분체결") is True

    holds = repo.get_holds()
    assert holds[0]["qty"] == 2
    assert holds[0]["reason"] == "fill_reconcile: 부분체결"


def test_adjust_qty_rejects_increase(repo):
    """대사는 과다 기록을 줄이는 방향만 허용한다 — 늘리면 없는 보유를 만든다."""
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 2, order_no="0001234")
    trade_id = repo.get_holds()[0]["id"]

    assert repo.adjust_qty(trade_id, 5, reason="fill_reconcile") is False
    assert repo.get_holds()[0]["qty"] == 2


def test_adjust_qty_to_zero_marks_canceled(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 190.0, 2, order_no="0001234")
    trade_id = repo.get_holds()[0]["id"]

    assert repo.adjust_qty(trade_id, 0, reason="fill_reconcile: 미체결") is True

    assert repo.get_holds() == []
    assert repo.get_all_trades()[0]["status"] == "CANCELED"


def test_summary_excludes_canceled_lots(repo):
    """취소 lot 이 total 에 남으면 성과 분모가 부풀려진다."""
    repo.log_buy("AAPL", OverseasExchange.NASD, 100.0, 1)
    repo.log_buy("MSFT", OverseasExchange.NASD, 100.0, 1, order_no="0009999")
    repo.mark_canceled(repo.get_holds()[1]["id"], reason="fill_reconcile: 미체결")

    summary = repo.get_summary()

    assert summary["total_trades"] == 1
    assert summary["canceled_trades"] == 1


def test_existing_db_without_order_no_is_migrated(tmp_path):
    """order_no 도입 이전 DB 도 재기동 시 그대로 열려야 한다."""
    import sqlite3

    db_path = str(tmp_path / "legacy.db")
    conn = sqlite3.connect(db_path)
    conn.executescript(
        "CREATE TABLE overseas_trades ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, exchange TEXT NOT NULL,"
        "currency TEXT NOT NULL DEFAULT 'USD', buy_date TEXT NOT NULL, buy_price REAL NOT NULL,"
        "qty INTEGER NOT NULL, sell_date TEXT, sell_price REAL,"
        "return_rate REAL NOT NULL DEFAULT 0.0, status TEXT NOT NULL,"
        "reason TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '');"
        "INSERT INTO overseas_trades (symbol, exchange, buy_date, buy_price, qty, status) "
        "VALUES ('AAPL', 'NASD', '2026-08-13 10:00:00', 190.0, 3, 'HOLD');"
    )
    conn.commit()
    conn.close()

    repo = OverseasTradeRepository(db_path=db_path)

    holds = repo.get_holds()
    assert len(holds) == 1
    assert holds[0]["order_no"] == ""
    assert holds[0]["config_hash"] == ""
    assert holds[0]["strategy_version"] == ""


def test_partial_sell_preserves_strategy_config_metadata(repo):
    repo.log_buy(
        "AAPL",
        OverseasExchange.NASD,
        190.0,
        3,
        source="LarryWilliamsVBO_overseas_intraday",
        config_hash="abc123def456",
        strategy_version="1",
    )

    repo.log_sell(
        "AAPL",
        200.0,
        qty=1,
        source="LarryWilliamsVBO_overseas_intraday",
    )

    trades = repo.get_all_trades()
    assert len(trades) == 2
    assert {trade["config_hash"] for trade in trades} == {"abc123def456"}
    assert {trade["strategy_version"] for trade in trades} == {"1"}


# ── source 필터 매도 (자동 전략 lot 과 수동 lot 분리) ─────────────────────────

def test_log_sell_source_filter_only_closes_matching_lots(tmp_path):
    """전략 청산이 같은 심볼의 수동 lot 을 대신 닫으면 안 된다.

    원장이 심볼만으로 오래된 lot 부터 닫으므로, 자동 전략 기록이 들어오기 시작하면
    수동 보유가 전략 청산에 휩쓸린다.
    """
    repo = OverseasTradeRepository(db_path=str(tmp_path / "t.db"))
    repo.log_buy("AAPL", OverseasExchange.NASD, 100.0, 2, source="manual")
    repo.log_buy("AAPL", OverseasExchange.NASD, 110.0, 3, source="OverseasIntradayVBO")

    result = repo.log_sell("AAPL", 120.0, reason="eod", source="OverseasIntradayVBO")

    assert result.sold_qty == 3
    holds = repo.get_holds()
    assert len(holds) == 1
    assert holds[0]["source"] == "manual"
    assert holds[0]["qty"] == 2


def test_log_sell_without_source_filter_keeps_existing_behavior(tmp_path):
    repo = OverseasTradeRepository(db_path=str(tmp_path / "t.db"))
    repo.log_buy("AAPL", OverseasExchange.NASD, 100.0, 2, source="manual")
    repo.log_buy("AAPL", OverseasExchange.NASD, 110.0, 3, source="OverseasIntradayVBO")

    result = repo.log_sell("AAPL", 120.0, reason="manual")

    assert result.sold_qty == 5
    assert repo.get_holds() == []


def test_log_sell_source_filter_with_no_matching_lot_is_noop(tmp_path):
    repo = OverseasTradeRepository(db_path=str(tmp_path / "t.db"))
    repo.log_buy("AAPL", OverseasExchange.NASD, 100.0, 2, source="manual")

    result = repo.log_sell("AAPL", 120.0, reason="eod", source="OverseasIntradayVBO")

    assert result.sold_qty == 0
    assert len(repo.get_holds()) == 1


@pytest.mark.asyncio
async def test_log_sell_async_forwards_source(tmp_path):
    repo = OverseasTradeRepository(db_path=str(tmp_path / "t.db"))
    repo.log_buy("AAPL", OverseasExchange.NASD, 100.0, 2, source="manual")
    repo.log_buy("AAPL", OverseasExchange.NASD, 110.0, 3, source="OverseasIntradayVBO")

    result = await repo.log_sell_async("AAPL", 120.0, reason="eod", source="OverseasIntradayVBO")

    assert result.sold_qty == 3
    assert repo.get_holds()[0]["source"] == "manual"


# ── 진입 단위 성과: 부분청산 행으로 승률 표본을 늘리지 않는다 ──

def test_entry_id_survives_multiple_partial_sells_and_restart(tmp_path):
    path = str(tmp_path / "entry.db")
    repo = OverseasTradeRepository(db_path=path)
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 10, source="strategy")
    entry_id = repo.get_holds()[0]["entry_id"]
    repo.log_sell("AAPL", 110, qty=2)
    repo._db.close()
    repo = OverseasTradeRepository(db_path=path)
    repo.log_sell("AAPL", 105, qty=3)
    repo.log_sell("AAPL", 90)
    assert {row["entry_id"] for row in repo.get_all_trades()} == {entry_id}
    performance = repo.get_entry_performance()
    assert performance["summary"]["closed_entries"] == 1
    assert performance["summary"]["win_rate"] == 0
    assert performance["summary"]["avg_return"] == pytest.approx(-2.0)
    assert len(performance["closed_entries"]) == 1
    assert performance["closed_entries"][0]["qty"] == 10


def test_partly_open_entry_is_not_a_completed_trade(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 10)
    repo.log_sell("AAPL", 110, qty=1)
    summary = repo.get_entry_performance()["summary"]
    assert summary["total_entries"] == 1
    assert summary["open_entries"] == 1
    assert summary["closed_entries"] == 0


def test_same_symbol_and_timestamp_buys_are_separate_entries(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 2)
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 2)
    assert len({row["entry_id"] for row in repo.get_holds()}) == 2
    repo.log_sell("AAPL", 110)
    assert repo.get_entry_performance()["summary"]["closed_entries"] == 2


def test_canceled_entry_is_excluded_from_completed_performance(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 2)
    repo.mark_canceled(repo.get_holds()[0]["id"])
    summary = repo.get_entry_performance()["summary"]
    assert summary["total_entries"] == 0
    assert summary["closed_entries"] == 0
    assert summary["canceled_entries"] == 1


def test_legacy_unlinked_rows_are_not_guessed_as_entries(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 2)
    repo.log_sell("AAPL", 110)
    with repo._db:
        repo._db.execute("UPDATE overseas_trades SET entry_id=0")
    performance = repo.get_entry_performance()
    assert performance["summary"]["closed_entries"] == 0
    assert performance["summary"]["unlinked_rows"] == 1
    assert repo.get_summary()["sold_trades"] == 1


def test_closed_entry_preserves_cohort_and_completion_date(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 2, source="RSI",
                 config_hash="abc", strategy_version="2")
    repo.log_sell("AAPL", 105, qty=1)
    repo.log_sell("AAPL", 110)
    entry = repo.get_entry_performance()["closed_entries"][0]
    assert (entry["source"], entry["config_hash"], entry["strategy_version"]) == ("RSI", "abc", "2")
    assert entry["sell_date"] == max(t["sell_date"] for t in repo.get_all_trades())
    assert entry["return_rate"] == pytest.approx(6.98125)


def test_existing_db_migration_does_not_invent_entry_links(tmp_path):
    path = str(tmp_path / "legacy-entry.db")
    original = OverseasTradeRepository(db_path=path)
    original.log_buy("AAPL", OverseasExchange.NASD, 100, 2)
    original.log_sell("AAPL", 110)
    original._db.execute("ALTER TABLE overseas_trades DROP COLUMN entry_id")
    original._db.commit()
    original._db.close()
    migrated = OverseasTradeRepository(db_path=path)
    assert migrated.get_all_trades()[0]["entry_id"] == 0
    assert migrated.get_entry_performance()["summary"]["unlinked_rows"] == 1


def test_exact_break_even_after_cost_is_not_counted_as_a_win(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 39.9, 1)
    repo.log_sell("AAPL", 40.1)
    performance = repo.get_entry_performance()
    assert performance["closed_entries"][0]["net_profit"] == 0
    assert performance["summary"]["win_rate"] == 0


def test_entry_summary_rounding_matches_the_screen(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 1)
    repo.log_sell("AAPL", 110)
    assert repo.get_entry_performance()["summary"]["avg_return"] == 9.48


def test_entry_win_rate_rounding_matches_the_screen(repo):
    for index in range(32):
        symbol = f"T{index}"
        repo.log_buy(symbol, OverseasExchange.NASD, 100, 1)
        repo.log_sell(symbol, 110 if index == 0 else 90)
    assert repo.get_entry_performance()["summary"]["win_rate"] == 3.13


def test_entry_profit_metrics_can_be_negative_despite_a_high_win_rate(repo):
    for symbol, sell_price in [("WIN1", 110), ("WIN2", 110), ("LOSS", 50)]:
        repo.log_buy(symbol, OverseasExchange.NASD, 100, 1)
        repo.log_sell(symbol, sell_price)
    summary = repo.get_entry_performance()["summary"]
    assert summary["win_rate"] == 66.67
    assert summary["net_profit"] == pytest.approx(-31.425)
    assert summary["avg_net_profit"] == pytest.approx(-10.475)
    assert summary["gross_profit"] == pytest.approx(18.95)
    assert summary["gross_loss"] == pytest.approx(50.375)
    assert summary["profit_factor"] == pytest.approx(18.95 / 50.375)


@pytest.mark.parametrize("sell_price, net_profit, profit_factor", [
    (None, 0, None), (110, 9.475, None), (90, -10.475, 0), (40.1, 0, None),
])
def test_entry_profit_metrics_handle_empty_lossless_and_break_even_samples(
    repo, sell_price, net_profit, profit_factor,
):
    if sell_price is not None:
        repo.log_buy("AAPL", OverseasExchange.NASD, 39.9 if sell_price == 40.1 else 100, 1)
        repo.log_sell("AAPL", sell_price)
    summary = repo.get_entry_performance()["summary"]
    assert summary["net_profit"] == pytest.approx(net_profit)
    assert summary["avg_net_profit"] == (None if sell_price is None else pytest.approx(net_profit))
    assert summary["profit_factor"] == profit_factor


def test_entry_profit_metrics_net_partial_exits_before_computing_profit_factor(repo):
    repo.log_buy("AAPL", OverseasExchange.NASD, 100, 10)
    repo.log_sell("AAPL", 110, qty=2)
    repo.log_sell("AAPL", 105, qty=3)
    repo.log_sell("AAPL", 90)
    summary = repo.get_entry_performance()["summary"]
    assert summary["net_profit"] == pytest.approx(-19.9625)
    assert summary["gross_profit"] == 0
    assert summary["gross_loss"] == pytest.approx(19.9625)
    assert summary["profit_factor"] == 0


def test_entry_profit_metrics_exclude_open_canceled_and_unlinked_entries(repo):
    repo.log_buy("CLOSED", OverseasExchange.NASD, 100, 2)
    repo.log_sell("CLOSED", 110)
    repo.log_buy("OPEN", OverseasExchange.NASD, 100, 2)
    repo.log_sell("OPEN", 150, qty=1)
    repo.log_buy("CANCEL", OverseasExchange.NASD, 100, 1)
    repo.mark_canceled(next(t["id"] for t in repo.get_holds() if t["symbol"] == "CANCEL"))
    repo.log_buy("LEGACY", OverseasExchange.NASD, 100, 1)
    repo.log_sell("LEGACY", 500)
    with repo._db:
        repo._db.execute("UPDATE overseas_trades SET entry_id=0 WHERE symbol='LEGACY'")
    summary = repo.get_entry_performance()["summary"]
    assert summary["closed_entries"] == 1
    assert summary["net_profit"] == pytest.approx(18.95)
    assert summary["avg_net_profit"] == pytest.approx(18.95)
    assert summary["gross_loss"] == 0
    assert summary["profit_factor"] is None
