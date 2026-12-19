"""Every script must import cleanly with no database, network, secrets file or env vars."""
import importlib
import os

import pytest

MODULES = [
    "draft_live",
    "draft_sim",
    "export_intel",
    "ingest_auction",
    "ingest_external",
    "ingest_fantasypros",
    "ingest_ffcoach",
    "ingest_games",
    "ingest_history",
    "ingest_picks",
    "ingest_sleeper",
    "ingest_transactions",
    "warehouse_db",
]


@pytest.mark.parametrize("name", MODULES)
def test_module_imports_without_side_effects(name, monkeypatch):
    for var in ("DATABASE_URL", "SLEEPER_USER_ID", "DRAFT_ID"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("HOME", "/nonexistent-home")
    assert importlib.import_module(name) is not None


def test_every_top_level_script_is_covered():
    here = os.path.dirname(os.path.dirname(__file__))
    scripts = {f[:-3] for f in os.listdir(here) if f.endswith(".py")}
    assert scripts == set(MODULES)
