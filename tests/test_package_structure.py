"""Smoke tests for the initial application package layout."""

from importlib import import_module
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PACKAGE_MODULES = (
    "app",
    "app.core",
    "app.orchestration",
    "app.agents",
    "app.agents.agent_01_market_data",
    "app.agents.agent_02_quant_analysis",
    "app.agents.agent_03_news_collector",
    "app.agents.agent_04_news_intelligence",
    "app.agents.agent_05_forecasting",
    "app.agents.agent_06_decision",
    "app.agents.agent_07_execution",
    "app.agents.agent_08_risk_portfolio",
    "app.agents.agent_09_research_learning",
    "app.agents.agent_10_testing_evaluation",
    "app.domain",
    "app.services",
    "app.adapters",
    "app.adapters.mt5",
    "app.adapters.news",
    "app.adapters.llm",
    "app.data",
    "app.backtesting",
    "app.dashboard",
)


def test_all_initial_packages_import() -> None:
    for module_name in PACKAGE_MODULES:
        import_module(module_name)


def test_application_version_is_declared() -> None:
    import app

    assert app.__version__ == "0.1.0"


def test_package_directories_are_inside_repository() -> None:
    assert (ROOT / "app" / "__init__.py").is_file()
    assert (ROOT / "app" / "agents" / "agent_10_testing_evaluation" / "__init__.py").is_file()
