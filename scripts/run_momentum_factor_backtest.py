"""12-1 모멘텀 팩터 월간 리밸런싱 백테스트 러너 (국내).

데이터-ops (네트워크 필요, 로컬 PC 에서 실행):
    conda activate py310
    # 1) 현재 상장 보통주 일봉 (data/stock_code_list.db 의 KOSPI/KOSDAQ, ETF·우선주·스팩 제외)
    python -m scripts.run_momentum_factor_backtest download --out data/factor_backtest/listed --start 2010-01-01
    # 2) 같은 기간 상장폐지 종목 일봉 — 생존편향 제거 (기존 스크립트 재사용)
    python -m scripts.backfill_delisted_ohlcv --date-from 2010-01-01 --date-to 2026-12-31 \
        --exclude-spac --output-dir data/factor_backtest/delisted
    # 3) 백테스트
    python -m scripts.run_momentum_factor_backtest run \
        --csv-dir data/factor_backtest/listed --csv-dir data/factor_backtest/delisted --start 2012-01-01

download 는 이미 받은 종목 파일을 건너뛰므로 중단 후 다시 실행하면 이어서 받는다.
2) 를 생략하면 살아남은 종목만으로 계산되어 결과가 낙관적으로 나온다.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from scripts.backfill_delisted_ohlcv import normalize_ohlcv_frame, write_ohlcv_csv
from strategies.momentum_factor_backtest import MomentumFactorBacktest, MomentumFactorConfig
from task.background.after_market.ohlcv_update_task import _ETF_PREFIXES


def fetch_daily_ohlcv(code: str, start: str, end: str):
    import FinanceDataReader as fdr

    return fdr.DataReader(code, start, end)


def listed_common_stock_codes(df) -> List[str]:
    """종목코드 DB → KOSPI/KOSDAQ 보통주 (ohlcv 수집 태스크와 같은 기준)."""
    codes = df["종목코드"].astype(str)
    names = df["종목명"].astype(str)
    mask = (
        df["시장구분"].isin(("KOSPI", "KOSDAQ"))
        & (codes.str[-1] == "0")
        & ~names.str.startswith(_ETF_PREFIXES)
        & ~names.str.contains("스팩", na=False)
    )
    return codes[mask].tolist()


def download_codes(codes: Sequence[str], out_dir: Path, start: str, end: str) -> int:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    for i, code in enumerate(codes, 1):
        path = out_dir / f"{code}.csv"
        if path.exists():
            continue
        try:
            rows = normalize_ohlcv_frame(code, fetch_daily_ohlcv(code, start, end))
        except Exception as exc:  # 한 종목 실패로 전체 수집을 멈추지 않는다
            print(f"[WARN] {code} 수집 실패: {exc}")
            continue
        if rows:
            write_ohlcv_csv(rows, path)
            written += 1
        if i % 100 == 0:
            print(f"[INFO] {i}/{len(codes)} 진행, 신규 {written}")
    return written


def load_csv_dirs(dirs: Sequence[Path]) -> Dict[str, List[Dict[str, Any]]]:
    bars: Dict[str, List[Dict[str, Any]]] = {}
    for directory in dirs:
        for path in sorted(Path(directory).glob("*.csv")):
            with path.open(encoding="utf-8-sig", newline="") as fp:
                rows = [
                    {"date": r["date"], "close": float(r["close"]), "volume": float(r.get("volume") or 0)}
                    for r in csv.DictReader(fp)
                    if r.get("close") not in (None, "")
                ]
            if rows:
                bars.setdefault(path.stem, []).extend(rows)
    return bars


def _format_report(result: Dict[str, Any]) -> str:
    s, b = result["strategy"], result["benchmark"]
    lines = [
        "12-1 모멘텀 팩터 백테스트 (월간 리밸런싱)",
        f"  설정: top_n={result['config']['top_n']}, 비용 매수 {result['config']['buy_cost_pct']}% / "
        f"매도 {result['config']['sell_cost_pct']}%",
        f"{'':14}{'전략':>12}{'벤치마크':>12}",
    ]
    for label, key, fmt in (
        ("총수익률 %", "total_return_pct", "{:.1f}"),
        ("CAGR %", "cagr_pct", "{:.1f}"),
        ("MDD %", "max_drawdown_pct", "{:.1f}"),
        ("연변동성 %", "annual_volatility_pct", "{:.1f}"),
        ("샤프", "sharpe", "{:.2f}"),
        ("평균 보유수", "avg_holdings", "{:.1f}"),
        ("평균 회전율 %", "avg_turnover_pct", "{:.1f}"),
        ("상폐 청산", "delisted_exits", "{}"),
    ):
        lines.append(f"{label:14}{fmt.format(s[key]):>12}{fmt.format(b[key]):>12}")
    lines.append("연도별 수익률 % (전략 / 벤치마크)")
    for year, value in s["yearly_returns_pct"].items():
        lines.append(f"  {year}: {value:7.1f} / {b['yearly_returns_pct'].get(year, 0.0):7.1f}")
    lines.append("벤치마크 = 같은 날 자격 종목 전체 동일가중(비용 없음). 상폐는 마지막 종가 청산이라 낙관적.")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="12-1 모멘텀 팩터 백테스트")
    sub = parser.add_subparsers(dest="command", required=True)

    dl = sub.add_parser("download", help="상장 보통주 일봉을 CSV 로 받는다")
    dl.add_argument("--out", required=True)
    dl.add_argument("--start", default="2010-01-01")
    dl.add_argument("--end", default=None)
    dl.add_argument("--codes-file", help="한 줄에 종목코드 하나. 없으면 data/stock_code_list.db 사용")

    run = sub.add_parser("run", help="CSV 로 백테스트")
    run.add_argument("--csv-dir", action="append", required=True)
    run.add_argument("--start")
    run.add_argument("--end")
    defaults = MomentumFactorConfig()
    run.add_argument("--top-n", type=int, default=defaults.top_n)
    run.add_argument("--lookback", type=int, default=defaults.lookback_days)
    run.add_argument("--skip", type=int, default=defaults.skip_days)
    run.add_argument("--min-trading-value", type=float, default=defaults.min_avg_trading_value)
    run.add_argument("--min-price", type=float, default=defaults.min_price)
    run.add_argument("--buy-cost", type=float, default=defaults.buy_cost_pct)
    run.add_argument("--sell-cost", type=float, default=defaults.sell_cost_pct)
    run.add_argument("--output", choices=("text", "json"), default="text")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "download":
        if args.codes_file:
            codes = [c.strip() for c in Path(args.codes_file).read_text(encoding="utf-8").split() if c.strip()]
        else:
            from repositories.stock_code_repository import StockCodeRepository

            codes = listed_common_stock_codes(StockCodeRepository().df)
        end = args.end or date.today().isoformat()
        written = download_codes(codes, Path(args.out), args.start, end)
        print(f"[INFO] 상장 보통주 {len(codes)}종목 중 신규 {written}개 저장 -> {args.out}")
        return 0

    config = MomentumFactorConfig(
        lookback_days=args.lookback,
        skip_days=args.skip,
        top_n=args.top_n,
        min_avg_trading_value=args.min_trading_value,
        min_price=args.min_price,
        buy_cost_pct=args.buy_cost,
        sell_cost_pct=args.sell_cost,
    )
    result = MomentumFactorBacktest(config).run(
        load_csv_dirs([Path(d) for d in args.csv_dir]), start=args.start, end=args.end,
    )
    summary = {k: v for k, v in result.items() if k not in ("equity_curve", "benchmark_curve")}
    print(json.dumps(summary, ensure_ascii=False, indent=2) if args.output == "json" else _format_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
