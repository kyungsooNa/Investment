"""인버스 ETF 진입에 사용하는 당일 장전 코스피 방향 판정."""
import math


def allows_inverse_entry(forecast: dict | None, trade_date: str) -> bool:
    """전일 대비 코스피 하락 우세일 때만 진입한다. 양음봉 확률은 사용하지 않는다."""
    if not isinstance(forecast, dict) or not forecast.get("ok"):
        return False
    if forecast.get("date") != trade_date or forecast.get("skipped"):
        return False
    targets = forecast.get("targets")
    if not isinstance(targets, list):
        return False
    kospi = next((target for target in targets
                  if isinstance(target, dict) and target.get("code") == "KOSPI"), None)
    if kospi is None:
        return False
    probability = kospi.get("probability")
    return (isinstance(probability, (int, float)) and not isinstance(probability, bool)
            and math.isfinite(probability) and 0 <= probability < 0.5)
