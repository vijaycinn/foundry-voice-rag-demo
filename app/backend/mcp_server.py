from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

# In-memory live demo Service Desk tickets (mutated directly by Foundry Agent MCP calls)
SERVICE_TICKETS: dict[str, dict[str, Any]] = {
    "SR-1042": {
        "ticket_id": "SR-1042",
        "title": "VPN split-tunnel timeout for Field Engineering",
        "requester": "Jordan Alvarez",
        "department": "Public Works & Field Operations",
        "priority": "P2",
        "status": "In Progress",
        "assigned_to": "Tier-2 Infrastructure Lead",
        "sla_response": "1 hour",
        "sla_resolution": "8 business hours",
        "updated_at": "2026-12-17T08:45:00Z",
        "notes": "Gateway diagnostics complete; pushing updated Entra Private Access profile.",
    },
    "SR-1043": {
        "ticket_id": "SR-1043",
        "title": "Provision Entra ID Managed Identity RBAC for Foundry Pilot",
        "requester": "Priya Nair",
        "department": "Enterprise Architecture",
        "priority": "P3",
        "status": "Approved - Pending Automation",
        "assigned_to": "Cloud Platform Team",
        "sla_response": "4 business hours",
        "sla_resolution": "2 business days",
        "updated_at": "2026-12-16T16:20:00Z",
        "notes": "Assigned Foundry User and Search Index Data Reader roles.",
    },
    "SR-1044": {
        "ticket_id": "SR-1044",
        "title": "MFA FIDO2 security key enrollment for finance approvers",
        "requester": "Marcus Lindholm",
        "department": "Finance & Procurement",
        "priority": "P3",
        "status": "Completed",
        "assigned_to": "Identity Operations",
        "sla_response": "4 business hours",
        "sla_resolution": "2 business days",
        "updated_at": "2026-12-15T14:10:00Z",
        "notes": "12 YubiKey 5 FIPS tokens registered and verified via Conditional Access.",
    },
    "SR-1045": {
        "ticket_id": "SR-1045",
        "title": "Citizen permit portal intermittent 502 error",
        "requester": "Elena Kowalski",
        "department": "Digital Citizen Services",
        "priority": "P1",
        "status": "Mitigated - Monitoring",
        "assigned_to": "On-call Incident Commander",
        "sla_response": "15 minutes",
        "sla_resolution": "4 hours",
        "updated_at": "2026-12-17T09:30:00Z",
        "notes": "Scaled Container Apps minReplicas from 1 to 3; zero 502s over last 45 minutes.",
    },
}

SLA_BY_PRIORITY: dict[str, tuple[str, str, str]] = {
    "P1": ("15 minutes", "4 hours", "On-call Incident Commander"),
    "P2": ("1 hour", "8 business hours", "Tier-2 Infrastructure Lead"),
    "P3": ("4 business hours", "2 business days", "Standard Service Desk Queue"),
    "P4": ("1 business day", "5 business days", "Backlog Triage"),
}

# Recent MCP invocations captured so the UI Tools inspector can display live Foundry -> MCP calls
RECENT_MCP_CALLS: list[dict[str, Any]] = []
_next_ticket_num = 1046

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "lookup_service_ticket",
        "description": (
            "Look up one or more live IT Service Desk tickets by ticket ID (e.g., SR-1042), "
            "requester name, or return all open tickets when omitted."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket_id": {
                    "type": "string",
                    "description": "Exact ticket ID such as SR-1042.",
                },
                "requester": {
                    "type": "string",
                    "description": "Partial or full requester name to filter by.",
                },
            },
        },
    },
    {
        "name": "create_service_ticket",
        "description": "Create a new IT Service Desk support ticket and automatically compute its SLA targets.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short summary of the request or incident."},
                "requester": {"type": "string", "description": "Full name of the requester."},
                "priority": {
                    "type": "string",
                    "enum": ["P1", "P2", "P3", "P4"],
                    "description": "Priority level: P1 (Critical), P2 (High), P3 (Normal), P4 (Low).",
                },
                "department": {"type": "string", "description": "Department or agency unit."},
                "description": {"type": "string", "description": "Details of the issue or request."},
            },
            "required": ["title", "requester", "priority"],
        },
    },
    {
        "name": "estimate_azure_deployment",
        "description": (
            "Estimate monthly Azure infrastructure and Microsoft Foundry usage costs for deploying "
            "this Foundry Agent Voice & RAG solution in a customer environment."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "tier": {
                    "type": "string",
                    "enum": ["pilot", "production"],
                    "description": "Deployment tier: pilot (demo/PoC) or production (high availability).",
                },
                "daily_users": {
                    "type": "integer",
                    "description": "Estimated daily active users.",
                    "default": 25,
                },
                "avg_voice_minutes_per_user": {
                    "type": "number",
                    "description": "Average voice minutes per user per day.",
                    "default": 5.0,
                },
            },
            "required": ["tier"],
        },
    },
]


def lookup_service_ticket(
    ticket_id: str | None = None,
    requester: str | None = None,
) -> dict[str, Any]:
    if ticket_id:
        normalized = ticket_id.strip().upper()
        ticket = SERVICE_TICKETS.get(normalized)
        if ticket:
            return {"found": True, "ticket": ticket}
        return {
            "found": False,
            "message": f"No ticket found with ID {normalized}.",
            "available_ids": sorted(SERVICE_TICKETS.keys()),
        }
    if requester:
        needle = requester.strip().lower()
        matches = [t for t in SERVICE_TICKETS.values() if needle in t["requester"].lower()]
        return {"found": len(matches) > 0, "count": len(matches), "tickets": matches}
    return {"found": True, "count": len(SERVICE_TICKETS), "tickets": list(SERVICE_TICKETS.values())}


def create_service_ticket(
    title: str,
    requester: str,
    priority: str = "P3",
    department: str = "General Operations",
    description: str = "",
) -> dict[str, Any]:
    global _next_ticket_num
    prio = (priority or "P3").upper()
    if prio not in SLA_BY_PRIORITY:
        prio = "P3"
    resp_sla, res_sla, owner = SLA_BY_PRIORITY[prio]
    ticket_id = f"SR-{_next_ticket_num}"
    _next_ticket_num += 1
    record = {
        "ticket_id": ticket_id,
        "title": title.strip(),
        "requester": requester.strip(),
        "department": (department or "General Operations").strip(),
        "priority": prio,
        "status": "Open - Assigned",
        "assigned_to": owner,
        "sla_response": resp_sla,
        "sla_resolution": res_sla,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "notes": description.strip() or "Created live by Microsoft Foundry Agent via MCP.",
    }
    SERVICE_TICKETS[ticket_id] = record
    return {"created": True, "ticket": record}


def estimate_azure_deployment(
    tier: str = "pilot",
    daily_users: int = 25,
    avg_voice_minutes_per_user: float = 5.0,
) -> dict[str, Any]:
    t = (tier or "pilot").lower()
    users = max(1, int(daily_users or 25))
    voice_mins_month = round(users * float(avg_voice_minutes_per_user or 5.0) * 22, 1)

    if t == "production":
        container_apps = 210
        ai_search = 500
        acr_and_monitoring = 55
        networking_waf = 240
        search_sku = "Standard S1 (2 replicas + Semantic Ranker)"
        aca_sku = "1.0 vCPU / 2 GiB RAM, minReplicas=2, maxReplicas=10 (AZ redundant)"
    else:
        container_apps = 25
        ai_search = 75
        acr_and_monitoring = 15
        networking_waf = 0
        search_sku = "Basic (1 replica, 1 partition) or reuse existing Standard"
        aca_sku = "0.5 vCPU / 1 GiB RAM, Consumption plan (minReplicas=0..1)"

    foundry_ai_est = round(max(25.0, voice_mins_month * 0.06 + users * 0.85), 2)
    monthly_total = round(
        container_apps + ai_search + acr_and_monitoring + networking_waf + foundry_ai_est,
        2,
    )
    return {
        "tier": t,
        "assumptions": {
            "daily_active_users": users,
            "business_days_per_month": 22,
            "estimated_voice_minutes_per_month": voice_mins_month,
        },
        "line_items_usd_monthly": {
            "azure_container_apps": container_apps,
            "azure_ai_search": ai_search,
            "microsoft_foundry_agent_and_voice_live": foundry_ai_est,
            "container_registry_and_observability": acr_and_monitoring,
            "private_networking_and_front_door_waf": networking_waf,
        },
        "estimated_total_usd_monthly": monthly_total,
        "skus": {"container_apps": aca_sku, "ai_search": search_sku},
        "recommended_us_regions": ["westus", "eastus2", "centralus", "westus2"],
        "disclaimer": "Directional monthly estimate based on US commercial list rates; verify final SKU pricing with the Azure Pricing Calculator.",
    }


def dispatch_mcp_tool(name: str, args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    started = time.perf_counter()
    is_error = False
    try:
        if name == "lookup_service_ticket":
            result = lookup_service_ticket(
                ticket_id=args.get("ticket_id"),
                requester=args.get("requester"),
            )
            summary = (
                f"Found ticket {result['ticket']['ticket_id']}"
                if result.get("ticket")
                else f"Returned {result.get('count', 0)} ticket(s)"
            )
        elif name == "create_service_ticket":
            result = create_service_ticket(
                title=args.get("title", "Untitled Request"),
                requester=args.get("requester", "Demo User"),
                priority=args.get("priority", "P3"),
                department=args.get("department", "General Operations"),
                description=args.get("description", ""),
            )
            summary = f"Created {result['ticket']['ticket_id']} ({result['ticket']['priority']})"
        elif name == "estimate_azure_deployment":
            result = estimate_azure_deployment(
                tier=args.get("tier", "pilot"),
                daily_users=args.get("daily_users", 25),
                avg_voice_minutes_per_user=args.get("avg_voice_minutes_per_user", 5.0),
            )
            summary = f"{result['tier'].title()} estimate: ~${result['estimated_total_usd_monthly']:,.0f}/mo"
        else:
            is_error = True
            result = {"error": f"Unknown MCP tool: {name}"}
            summary = f"Unknown tool: {name}"
    except Exception as exc:
        is_error = True
        result = {"error": str(exc)}
        summary = f"Error: {exc}"

    duration_ms = round((time.perf_counter() - started) * 1000)
    RECENT_MCP_CALLS.insert(
        0,
        {
            "id": f"mcp-{int(time.time() * 1000)}-{len(RECENT_MCP_CALLS)}",
            "tool": name,
            "arguments": args,
            "status": "error" if is_error else "ok",
            "duration_ms": duration_ms,
            "summary": summary,
            "result": result,
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
        },
    )
    del RECENT_MCP_CALLS[30:]
    return result, is_error


mcp_router = APIRouter()


@mcp_router.post("/mcp")
async def mcp_jsonrpc(request: Request) -> JSONResponse:
    """
    Stateless Streamable HTTP Model Context Protocol (MCP) endpoint consumed
    directly by Microsoft Foundry Agent Service (JSON-RPC 2.0).
    """
    body = await request.json()
    req_id = body.get("id")
    method = body.get("method", "")
    params = body.get("params") or {}

    if method == "initialize":
        protocol_version = params.get("protocolVersion", "2025-03-26")
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": protocol_version,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": "enterprise_tools",
                        "version": "1.0.0",
                    },
                },
            }
        )

    if method in ("notifications/initialized", "ping"):
        if req_id is None:
            return JSONResponse({}, status_code=202)
        return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": {}})

    if method == "tools/list":
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": MCP_TOOLS},
            }
        )

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {}
        result, is_error = dispatch_mcp_tool(tool_name, arguments)
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result)}],
                    "isError": is_error,
                },
            }
        )

    return JSONResponse(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        },
        status_code=200,
    )
