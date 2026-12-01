from unittest.mock import MagicMock, patch

import pytest

from scripts.probe_overseas_paper_order import GuardFailed, check_guards


def test_check_guards_reports_paper_sell_tr():
    env = MagicMock()
    env.is_paper_trading = True
    env.get_base_url.return_value = "https://openapivts.koreainvestment.com:29443"
    env.active_config = {"stock_account_number": "paper-account"}
    tr_ids = {"overseas_stock": {
        "order_buy_paper": "VTTT1002U",
        "order_sell_paper": "VTTT1001U",
        "order_rvsecncl_paper": "VTTT1004U",
    }}
    with patch("config.config_loader.load_config", return_value={"tr_ids": tr_ids}):
        info = check_guards(env, {"paper_stock_account_number": "paper-account"})

    assert info["sell_tr"] == "VTTT1001U"


def test_check_guards_rejects_real_sell_tr():
    env = MagicMock()
    env.is_paper_trading = True
    env.get_base_url.return_value = "https://openapivts.koreainvestment.com:29443"
    env.active_config = {"stock_account_number": "paper-account"}
    tr_ids = {"overseas_stock": {
        "order_buy_paper": "VTTT1002U",
        "order_sell_paper": "TTTT1006U",
        "order_rvsecncl_paper": "VTTT1004U",
    }}
    with patch("config.config_loader.load_config", return_value={"tr_ids": tr_ids}):
        with pytest.raises(GuardFailed, match="매도 TR"):
            check_guards(env, {"paper_stock_account_number": "paper-account"})
