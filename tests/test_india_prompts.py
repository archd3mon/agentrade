"""Unit tests for Phase 3 config-gated India prompts, tools, and offline identity."""

from __future__ import annotations

from unittest import mock

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from tradingagents.agents.analysts import fundamentals_analyst
from tradingagents.agents.context import (
    build_instrument_context,
    get_india_domain_instruction,
    is_india_prompts_enabled,
)
from tradingagents.dataflows import router
from tradingagents.dataflows.config import set_config
from tradingagents.default_config import build_default_config, build_india_config
from tradingagents.graph.trading_graph import TradingAgentsGraph


class _CapturingFakeLLM(BaseChatModel):
    prompts_seen: list[str] = []
    bound_tool_names: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "capturing-fake"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        text = "\n".join(str(getattr(m, "content", m)) for m in messages)
        self.prompts_seen.append(text)
        if "Portfolio Manager" in text or "FINAL" in text:
            reply = (
                "- **Rating**: Hold\n"
                "- **Executive Summary**: Hold pending clearer catalyst.\n"
                "- **Investment Thesis**: Grounded in ₹ Cr filings."
            )
        elif "Research Manager" in text:
            reply = (
                "- **Recommendation**: Hold\n"
                "- **Rationale**: Balanced evidence.\n"
                "- **Strategic Actions**: Maintain position."
            )
        elif "trading agent analyzing market data" in text:
            reply = (
                "- **Action**: Hold\n"
                "- **Reasoning**: Wait for breakout.\n"
                "- **Entry Price**: ₹1,650.00\n"
                "- **Stop Loss**: ₹1,580.00"
            )
        else:
            reply = "Analysis complete in ₹ Cr."
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=reply))])

    def bind_tools(self, tools, **kwargs):
        self.bound_tool_names.extend(getattr(t, "name", str(t)) for t in tools)
        return self

    def with_structured_output(self, *args, **kwargs):
        raise NotImplementedError


@pytest.mark.unit
def test_india_prompts_disabled_by_default():
    set_config(build_default_config())
    assert is_india_prompts_enabled() is False
    for role in ("fundamentals", "news", "market", "trader", "manager", "risk"):
        assert get_india_domain_instruction(role) == ""


@pytest.mark.unit
def test_india_prompts_enabled_injects_role_rules():
    set_config(build_india_config(india_prompts=True))
    assert is_india_prompts_enabled() is True
    assert "₹ crore" in get_india_domain_instruction("fundamentals")
    assert "April–March" in get_india_domain_instruction("fundamentals")
    assert "get_shareholding_pattern" in get_india_domain_instruction("fundamentals")
    assert "rbi_repo_rate" in get_india_domain_instruction("news")
    assert "INR" in get_india_domain_instruction("market")
    assert "STCG" in get_india_domain_instruction("trader")
    assert "pledging" in get_india_domain_instruction("risk")


@pytest.mark.unit
def test_offline_indian_instrument_context_on_historical_date():
    ctx = build_instrument_context("HDFCBANK.NS", "stock", None, "2025-02-03")
    assert "HDFC Bank Limited" in ctx
    assert "may have been named differently" in ctx


@pytest.mark.unit
def test_india_graph_runs_without_social_and_binds_shareholding_tools(tmp_path):
    cfg = build_india_config(india_prompts=True)
    cfg["results_dir"] = str(tmp_path / "results")
    cfg["data_cache_dir"] = str(tmp_path / "cache")
    cfg["memory_log_path"] = str(tmp_path / "memory.md")
    cfg["india_pit_db_path"] = str(tmp_path / "pit.sqlite")

    fake_llm = _CapturingFakeLLM()
    fake_llm.prompts_seen = []
    fake_llm.bound_tool_names = []

    with (
        mock.patch("tradingagents.graph.trading_graph.create_tier_client") as tier_mock,
        mock.patch.object(router, "route_to_vendor", return_value="NO_DATA_AVAILABLE"),
    ):
        tier_mock.return_value.get_llm.return_value = fake_llm
        graph = TradingAgentsGraph(selected_analysts=cfg["india_default_analysts"], config=cfg)
        state, rating = graph.propagate("HDFCBANK.NS", "2025-02-03")

    assert rating == "Hold"
    assert state["sentiment_report"] == ""
    assert "HDFC Bank Limited" in state["instrument_context"]
    assert "get_shareholding_pattern" in fake_llm.bound_tool_names
    assert "get_corporate_actions" in fake_llm.bound_tool_names
    # Confirm India prompt instructions reached the model
    joined = "\n".join(fake_llm.prompts_seen)
    assert "₹ crore" in joined
    assert "rbi_repo_rate" in joined
    assert "STCG" in joined
    # Ensure upstream default TOOLS tuple was NOT mutated
    assert "get_shareholding_pattern" not in {t.name for t in fundamentals_analyst.TOOLS}
