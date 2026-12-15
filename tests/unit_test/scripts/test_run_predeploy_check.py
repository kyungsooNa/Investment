"""The CLI validates the same account mode used for its broker checks."""

from argparse import Namespace
from types import SimpleNamespace

import pytest

from scripts import run_predeploy_check
from services.predeploy_check_service import PreDeployCheckSummary


@pytest.mark.parametrize("paper", [False, True])
async def test_online_predeploy_checks_selected_broker_mode(monkeypatch, paper):
    import config.config_loader as config_loader

    config = SimpleNamespace(is_paper_trading=True)
    config.model_copy = lambda *, update: SimpleNamespace(**{
        "is_paper_trading": update["is_paper_trading"],
    })
    monkeypatch.setattr(config_loader, "load_configs", lambda: config)
    monkeypatch.setattr(run_predeploy_check, "_bootstrap_live", _no_broker)
    selected_modes = []

    class FakeService:
        def __init__(self, *, config_loader, **kwargs):
            selected_modes.append(config_loader().is_paper_trading)

        async def run_all(self, *, offline):
            return PreDeployCheckSummary()

    monkeypatch.setattr(run_predeploy_check, "PreDeployCheckService", FakeService)
    args = Namespace(
        offline=False, paper=paper, event_shadow_dir="unused",
        expected_config_hash=None, as_json=True,
    )

    assert await run_predeploy_check._run(args) == 0
    assert selected_modes == [paper]


async def _no_broker(*args):
    return None, None, None
