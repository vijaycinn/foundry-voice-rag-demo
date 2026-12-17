from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import TokenProvider, load_settings
from foundry_agent_client import FoundryAgentClient
from mcp_server import MCP_TOOLS, RECENT_MCP_CALLS, SERVICE_TICKETS, mcp_router
from voice_bridge import VoiceLiveBridge

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("foundry_voice_rag")

settings = load_settings()
token_provider = TokenProvider()
agent_client = FoundryAgentClient(settings, token_provider)
voice_bridge = VoiceLiveBridge(settings, token_provider)

app = FastAPI(title=settings.demo_title, version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(mcp_router)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    conversation_id: str | None = None


SAMPLE_PROMPTS = [
    {
        "label": "RAG: P1 & P2 SLA Targets",
        "prompt": "What are our IT Service Desk P1 and P2 response and resolution SLA targets, and how does VPN onboarding work?",
        "badge": "RAG",
    },
    {
        "label": "RAG: Procurement Thresholds",
        "prompt": "What approvals are required for a $40,000 software purchase versus a $120,000 project?",
        "badge": "RAG",
    },
    {
        "label": "Tool: Live Ticket Lookup",
        "prompt": "Check the live status of service tickets SR-1042 and SR-1045.",
        "badge": "Tool",
    },
    {
        "label": "Tool: Create Ticket + SLA",
        "prompt": "Create a P2 high-priority ticket for Alex Rivera in Public Works for a GIS mobile sync outage.",
        "badge": "Action",
    },
    {
        "label": "Tool + RAG: Cost Sizing",
        "prompt": "Estimate the monthly Azure cost for a production deployment with 150 daily users and summarize our keyless security requirements.",
        "badge": "RAG + Tool",
    },
]

VOICE_OPTIONS = [
    {"id": "en-US-Ava:DragonHDLatestNeural", "label": "Ava HD (Azure Neural)"},
    {"id": "en-US-Andrew:DragonHDLatestNeural", "label": "Andrew HD (Azure Neural)"},
    {"id": "alloy", "label": "Alloy (Realtime)"},
    {"id": "shimmer", "label": "Shimmer (Realtime)"},
    {"id": "echo", "label": "Echo (Realtime)"},
]


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "architecture": "Pattern 1 — Native Microsoft Foundry Agent + Voice Live Agent Mode + MCP Server",
        "foundry_project": settings.foundry_project_name,
        "foundry_agent": settings.agent_name,
        "foundry_endpoint": settings.foundry_endpoint,
        "auth_mode": "Entra ID (Managed Identity / Azure CLI)",
    }


@app.get("/api/config")
async def get_config() -> dict[str, Any]:
    return {
        "title": settings.demo_title,
        "foundry_project": settings.foundry_project_name,
        "foundry_region": settings.azure_region,
        "chat_model": f"{settings.agent_name} (gpt-5)",
        "embedding_model": "Foundry IQ (server-side)",
        "voice_live_model": f"Voice Live → {settings.agent_name}",
        "search_index": "foundry-voice-rag-index (Foundry-managed)",
        "default_voice": settings.default_voice,
        "voices": VOICE_OPTIONS,
        "tools": [
            {"name": "foundry.azure_ai_search", "description": "Native Foundry Agent Azure AI Search tool"},
            *[{"name": f"mcp.{t['name']}", "description": t["description"]} for t in MCP_TOOLS],
        ],
        "sample_prompts": SAMPLE_PROMPTS,
    }


@app.get("/api/tickets")
async def list_tickets() -> dict[str, Any]:
    return {"tickets": list(SERVICE_TICKETS.values())}


@app.get("/api/mcp-calls")
async def list_mcp_calls() -> dict[str, Any]:
    return {"calls": RECENT_MCP_CALLS}


@app.post("/api/chat")
async def chat_endpoint(body: ChatRequest) -> dict[str, Any]:
    try:
        return await agent_client.respond(
            [m.model_dump() for m in body.messages],
            conversation_id=body.conversation_id,
        )
    except Exception as exc:
        logger.exception("Foundry Agent chat request failed")
        raise HTTPException(status_code=500, detail=str(exc))


@app.websocket("/realtime")
async def realtime_endpoint(
    websocket: WebSocket,
    voice: str | None = Query(default=None),
) -> None:
    await voice_bridge.handle_client(websocket, voice_name=voice)


# Serve built frontend in production container
STATIC_DIR = Path(__file__).parent / "static"
if STATIC_DIR.exists():
    assets_dir = STATIC_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str) -> Any:
        candidate = STATIC_DIR / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(STATIC_DIR / "index.html")
