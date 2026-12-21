import json
from datetime import date, timedelta

import pandas as pd

from scripts import run_momentum_factor_backtest as mod


def _write_csv(path, symbol, closes, start=date(2024, 1, 1)):
    rows, d = [], start
    for close in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        rows.append({"date": d.isoformat(), "symbol": symbol, "open": close, "high": close,
                     "low": close, "close": close, "volume": 1_000_000, "change": 0})
        d += timedelta(days=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")


def test_load_csv_dirs_reads_listed_and_delisted_folders(tmp_path):
    _write_csv(tmp_path / "listed" / "005930.csv", "005930", [100, 101])
    _write_csv(tmp_path / "delisted" / "230980.csv", "230980", [50])

    bars = mod.load_csv_dirs([tmp_path / "listed", tmp_path / "delisted"])

    assert set(bars) == {"005930", "230980"}
    assert bars["005930"][1] == {"date": "2024-01-02", "close": 101.0, "volume": 1_000_000.0}


def test_run_command_prints_strategy_and_benchmark_json(tmp_path, capsys):
    _write_csv(tmp_path / "d" / "000001.csv", "000001", [1000 + 10 * i for i in range(90)])
    _write_csv(tmp_path / "d" / "000002.csv", "000002", [1000] * 90)

    code = mod.main([
        "run", "--csv-dir", str(tmp_path / "d"), "--output", "json",
        "--lookback", "10", "--skip", "2", "--top-n", "1",
        "--min-trading-value", "0", "--min-price", "0",
    ])

    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["config"]["top_n"] == 1
    assert payload["rebalances"][0]["holdings"] == ["000001"]
    assert {"strategy", "benchmark"} <= set(payload)
    assert "equity_curve" not in payload  # 콘솔/JSON 출력은 요약만


def test_run_command_text_report_compares_with_benchmark(tmp_path, capsys):
    _write_csv(tmp_path / "d" / "000001.csv", "000001", [1000 + 10 * i for i in range(90)])

    mod.main(["run", "--csv-dir", str(tmp_path / "d"), "--lookback", "10", "--skip", "2",
              "--min-trading-value", "0", "--min-price", "0"])

    out = capsys.readouterr().out
    assert "CAGR" in out and "MDD" in out and "벤치마크" in out


def test_download_writes_one_csv_per_code_and_skips_existing(tmp_path, monkeypatch):
    calls = []

    def fake_fetch(code, start, end):
        calls.append(code)
        return pd.DataFrame(
            {"Open": [1], "High": [1], "Low": [1], "Close": [1], "Volume": [5], "Change": [0]},
            index=pd.to_datetime(["2024-01-02"]),
        )

    monkeypatch.setattr(mod, "fetch_daily_ohlcv", fake_fetch)
    out = tmp_path / "listed"
    _write_csv(out / "000002.csv", "000002", [7])

    written = mod.download_codes(["000001", "000002"], out, "2010-01-01", "2024-12-31")

    assert calls == ["000001"]
    assert written == 1
    assert pd.read_csv(out / "000001.csv", dtype={"symbol": str})["symbol"].tolist() == ["000001"]


def test_listed_common_stock_codes_excludes_etf_spac_preferred_and_konex():
    df = pd.DataFrame({
        "종목코드": ["005930", "005935", "069500", "451700", "123450", "000660"],
        "종목명": ["삼성전자", "삼성전자우", "KODEX 200", "엔에이치스팩29호", "코넥스종목", "SK하이닉스"],
        "시장구분": ["KOSPI", "KOSPI", "KOSPI", "KOSDAQ", "KONEX", "KOSPI"],
    })

    assert mod.listed_common_stock_codes(df) == ["005930", "000660"]
