from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import load_settings
from tools import ToolExecutor
from voice_bridge import build_session_update, build_voice_config


class DummyTokens:
    def get_token(self, scope: str = "") -> str:
        return "dummy-token"


def test_lookup_and_create_ticket() -> None:
    executor = ToolExecutor(load_settings(), DummyTokens())  # type: ignore[arg-type]

    found = executor.lookup_service_ticket(ticket_id="SR-1042")
    assert found["found"] is True
    assert found["ticket"]["priority"] == "P2"

    created = executor.create_service_ticket(
        title="Test VPN request",
        requester="Jane Doe",
        priority="P1",
        department="IT",
    )
    assert created["created"] is True
    tid = created["ticket"]["ticket_id"]
    assert created["ticket"]["sla_response"] == "15 minutes"

    again = executor.lookup_service_ticket(ticket_id=tid)
    assert again["found"] is True
    assert again["ticket"]["requester"] == "Jane Doe"


def test_cost_estimator_tiers() -> None:
    executor = ToolExecutor(load_settings(), DummyTokens())  # type: ignore[arg-type]
    pilot = executor.estimate_azure_deployment(tier="pilot", daily_users=25)
    prod = executor.estimate_azure_deployment(tier="production", daily_users=200)
    assert prod["estimated_total_usd_monthly"] > pilot["estimated_total_usd_monthly"]
    assert "azure_ai_search" in prod["line_items_usd_monthly"]


def test_execute_dispatch_unknown_tool() -> None:
    executor = ToolExecutor(load_settings(), DummyTokens())  # type: ignore[arg-type]
    res = asyncio.run(executor.execute("nonexistent", "{}"))
    assert res["status"] == "error"


def test_voice_live_session_payload() -> None:
    assert build_voice_config("alloy") == "alloy"
    hd = build_voice_config("en-US-Ava:DragonHDLatestNeural")
    assert hd["type"] == "azure-standard"
    payload = build_session_update("en-US-Ava:DragonHDLatestNeural")
    assert payload["type"] == "session.update"
    assert len(payload["session"]["tools"]) == 4
