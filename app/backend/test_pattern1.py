from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import app
from config import load_settings
from voice_bridge import build_agent_session_update, build_voice_config


def test_mcp_initialize_and_list_tools() -> None:
    client = TestClient(app)

    init = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
    )
    assert init.status_code == 200
    assert init.json()["result"]["serverInfo"]["name"] == "enterprise_tools"

    listed = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    assert listed.status_code == 200
    names = [t["name"] for t in listed.json()["result"]["tools"]]
    assert set(names) == {
        "lookup_service_ticket",
        "create_service_ticket",
        "estimate_azure_deployment",
    }


def test_mcp_lookup_create_and_estimate() -> None:
    client = TestClient(app)

    r1 = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "lookup_service_ticket", "arguments": {"ticket_id": "SR-1042"}},
        },
    )
    payload1 = json.loads(r1.json()["result"]["content"][0]["text"])
    assert payload1["found"] is True
    assert payload1["ticket"]["priority"] == "P2"

    r2 = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "create_service_ticket",
                "arguments": {"title": "MCP Test", "requester": "Taylor Kim", "priority": "P1"},
            },
        },
    )
    payload2 = json.loads(r2.json()["result"]["content"][0]["text"])
    assert payload2["created"] is True
    assert payload2["ticket"]["sla_response"] == "15 minutes"

    r3 = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "estimate_azure_deployment",
                "arguments": {"tier": "production", "daily_users": 150},
            },
        },
    )
    payload3 = json.loads(r3.json()["result"]["content"][0]["text"])
    assert payload3["tier"] == "production"
    assert payload3["estimated_total_usd_monthly"] > 900


def test_voice_live_agent_mode_contract() -> None:
    settings = load_settings()
    assert "agent-name=foundry-voice-rag-agent" in settings.voice_live_agent_ws_url
    assert "agent-project-name=ghcp-harness-poc" in settings.voice_live_agent_ws_url
    assert build_voice_config("alloy") == "alloy"
    session = build_agent_session_update("en-US-Ava:DragonHDLatestNeural")["session"]
    # Pattern 1 invariant: agent owns instructions & tools, not Voice Live session.update
    assert "tools" not in session
    assert "instructions" not in session
