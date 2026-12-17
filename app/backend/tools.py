from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from config import Settings, TokenProvider

# In-memory live demo Service Desk tickets (shared across text & voice sessions)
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
        "notes": "Assigned Cognitive Services User and Search Index Data Reader roles.",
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

SYSTEM_PROMPT = """You are the Foundry Voice & RAG Assistant — a knowledgeable, helpful, and concise enterprise & civic AI assistant powered by Microsoft Foundry and Azure AI Search.

You have access to four live tools:
1. `search_knowledge_base`: Hybrid vector + semantic search over organizational architecture guides, AI governance policies, IT Service Desk SLAs, procurement thresholds, and Azure deployment sizing documentation.
2. `lookup_service_ticket`: Look up live IT service desk tickets (e.g., SR-1042, SR-1043, SR-1044, SR-1045) by ID or requester name.
3. `create_service_ticket`: Create a new live service desk ticket and compute its SLA targets automatically.
4. `estimate_azure_deployment`: Calculate itemized monthly Azure deployment cost and sizing recommendations for Pilot vs. Production tiers.

Operating rules:
- ALWAYS call `search_knowledge_base` before answering questions about policies, SLAs, procurement rules, security standards, regions, or architecture.
- When citing knowledge base passages in text responses, reference the chunk ID in square brackets like [chunk-id] so the user can inspect the exact excerpt.
- When speaking in voice mode, keep answers clear, conversational, and concise (2 to 4 sentences unless asked for detail), and do not read raw bracketed IDs aloud awkwardly.
- Never fabricate policy thresholds, ticket numbers, or SLAs. If the knowledge base or tools do not have the answer, say so clearly.
"""

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "search_knowledge_base",
        "description": (
            "Search the Azure AI Search knowledge base using hybrid vector and keyword retrieval "
            "for enterprise architecture, AI security policy, IT Service Desk SLAs, procurement rules, "
            "travel policy, and deployment sizing."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural language search query.",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of passages to retrieve (1-6, default 4).",
                    "default": 4,
                },
                "category": {
                    "type": "string",
                    "description": "Optional category filter: Architecture, Governance, Operations, Cost.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "lookup_service_ticket",
        "description": (
            "Look up one or more live IT Service Desk tickets by ticket ID (e.g. SR-1042), "
            "requester name, or list all open tickets if neither is provided."
        ),
        "parameters": {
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
        "type": "function",
        "name": "create_service_ticket",
        "description": "Create a new IT Service Desk support ticket and return its confirmation ID and SLA targets.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short summary of the request or incident."},
                "requester": {"type": "string", "description": "Full name of the person requesting support."},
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
        "type": "function",
        "name": "estimate_azure_deployment",
        "description": (
            "Estimate monthly Azure infrastructure and AI usage costs for deploying this Foundry Voice & RAG "
            "application in a customer environment."
        ),
        "parameters": {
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
                    "description": "Average voice session minutes per user per day.",
                    "default": 5.0,
                },
            },
            "required": ["tier"],
        },
    },
]


def openai_chat_tools() -> list[dict[str, Any]]:
    """Wrap function definitions in the Chat Completions `tools` envelope."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["parameters"],
            },
        }
        for t in TOOL_DEFINITIONS
    ]


class ToolExecutor:
    def __init__(self, settings: Settings, token_provider: TokenProvider) -> None:
        self.settings = settings
        self.tokens = token_provider
        self._next_ticket_num = 1046

    async def _embed(self, text: str, client: httpx.AsyncClient) -> list[float]:
        token = self.tokens.get_token("https://cognitiveservices.azure.com/.default")
        url = (
            f"{self.settings.openai_endpoint}/openai/deployments/"
            f"{self.settings.embedding_deployment}/embeddings?api-version=2024-06-01"
        )
        resp = await client.post(
            url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"input": text},
            timeout=20.0,
        )
        resp.raise_for_status()
        return resp.json()["data"][0]["embedding"]

    def _search_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.settings.search_api_key:
            headers["api-key"] = self.settings.search_api_key
        else:
            token = self.tokens.get_token("https://search.azure.com/.default")
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def search_knowledge_base(
        self,
        query: str,
        top_k: int = 4,
        category: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        top_k = max(1, min(int(top_k or 4), 6))
        async with httpx.AsyncClient() as client:
            vector = await self._embed(query, client)
            url = (
                f"{self.settings.search_endpoint}/indexes/{self.settings.search_index}"
                "/docs/search?api-version=2024-07-01"
            )
            payload: dict[str, Any] = {
                "search": query,
                "top": top_k,
                "select": "chunk_id,title,section,category,source_file,content",
                "vectorQueries": [
                    {
                        "kind": "vector",
                        "vector": vector,
                        "fields": "content_vector",
                        "k": top_k,
                    }
                ],
            }
            if category:
                safe_cat = category.replace("'", "''")
                payload["filter"] = f"category eq '{safe_cat}'"

            # Attempt semantic hybrid first; gracefully fall back to standard hybrid if semantic config unavailable
            semantic_payload = {
                **payload,
                "queryType": "semantic",
                "semanticConfiguration": self.settings.search_semantic_config,
            }
            headers = self._search_headers()
            resp = await client.post(url, headers=headers, json=semantic_payload, timeout=20.0)
            mode = "hybrid+semantic"
            if resp.status_code >= 400:
                resp = await client.post(url, headers=headers, json=payload, timeout=20.0)
                mode = "hybrid-vector-keyword"
            resp.raise_for_status()
            docs = resp.json().get("value", [])

        citations: list[dict[str, Any]] = []
        for doc in docs:
            citations.append(
                {
                    "chunk_id": doc.get("chunk_id", ""),
                    "title": doc.get("title", "Document"),
                    "section": doc.get("section", ""),
                    "category": doc.get("category", ""),
                    "source_file": doc.get("source_file", ""),
                    "content": doc.get("content", ""),
                    "score": round(
                        float(doc.get("@search.rerankerScore") or doc.get("@search.score") or 0.0),
                        4,
                    ),
                }
            )

        result = {
            "query": query,
            "retrieval_mode": mode,
            "index": self.settings.search_index,
            "count": len(citations),
            "passages": citations,
        }
        return result, citations

    def lookup_service_ticket(
        self,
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
            matches = [
                t for t in SERVICE_TICKETS.values() if needle in t["requester"].lower()
            ]
            return {"found": len(matches) > 0, "count": len(matches), "tickets": matches}
        return {
            "found": True,
            "count": len(SERVICE_TICKETS),
            "tickets": list(SERVICE_TICKETS.values()),
        }

    def create_service_ticket(
        self,
        title: str,
        requester: str,
        priority: str = "P3",
        department: str = "General Operations",
        description: str = "",
    ) -> dict[str, Any]:
        prio = (priority or "P3").upper()
        if prio not in SLA_BY_PRIORITY:
            prio = "P3"
        resp_sla, res_sla, owner = SLA_BY_PRIORITY[prio]
        ticket_id = f"SR-{self._next_ticket_num}"
        self._next_ticket_num += 1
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
            "notes": description.strip() or "Created live via Foundry Voice & RAG Assistant.",
        }
        SERVICE_TICKETS[ticket_id] = record
        return {"created": True, "ticket": record}

    def estimate_azure_deployment(
        self,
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

        # Illustrative variable estimate: ~$0.06/min blended audio + text tokens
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
                "microsoft_foundry_models_and_voice_live": foundry_ai_est,
                "container_registry_and_observability": acr_and_monitoring,
                "private_networking_and_front_door_waf": networking_waf,
            },
            "estimated_total_usd_monthly": monthly_total,
            "skus": {
                "container_apps": aca_sku,
                "ai_search": search_sku,
                "foundry_voice_model": self.settings.voice_live_model,
                "foundry_text_model": self.settings.chat_deployment,
            },
            "recommended_us_regions": ["westus", "eastus2", "centralus", "westus2"],
            "disclaimer": "Directional monthly estimate based on US commercial list rates; verify final SKU pricing with the Azure Pricing Calculator.",
        }

    async def execute(
        self,
        name: str,
        raw_arguments: str | dict[str, Any],
    ) -> dict[str, Any]:
        started = time.perf_counter()
        if isinstance(raw_arguments, str):
            try:
                args = json.loads(raw_arguments) if raw_arguments.strip() else {}
            except json.JSONDecodeError:
                args = {}
        else:
            args = dict(raw_arguments or {})

        citations: list[dict[str, Any]] = []
        status = "ok"
        try:
            if name == "search_knowledge_base":
                result, citations = await self.search_knowledge_base(
                    query=args.get("query", ""),
                    top_k=args.get("top_k", 4),
                    category=args.get("category"),
                )
                summary = f"Retrieved {len(citations)} grounded passages ({result['retrieval_mode']})"
            elif name == "lookup_service_ticket":
                result = self.lookup_service_ticket(
                    ticket_id=args.get("ticket_id"),
                    requester=args.get("requester"),
                )
                summary = (
                    f"Found ticket {result['ticket']['ticket_id']}"
                    if result.get("ticket")
                    else f"Returned {result.get('count', 0)} ticket(s)"
                )
            elif name == "create_service_ticket":
                result = self.create_service_ticket(
                    title=args.get("title", "Untitled Request"),
                    requester=args.get("requester", "Demo User"),
                    priority=args.get("priority", "P3"),
                    department=args.get("department", "General Operations"),
                    description=args.get("description", ""),
                )
                summary = f"Created {result['ticket']['ticket_id']} ({result['ticket']['priority']})"
            elif name == "estimate_azure_deployment":
                result = self.estimate_azure_deployment(
                    tier=args.get("tier", "pilot"),
                    daily_users=args.get("daily_users", 25),
                    avg_voice_minutes_per_user=args.get("avg_voice_minutes_per_user", 5.0),
                )
                summary = f"{result['tier'].title()} estimate: ~${result['estimated_total_usd_monthly']:,.0f}/mo"
            else:
                status = "error"
                result = {"error": f"Unknown tool: {name}"}
                summary = f"Unknown tool: {name}"
        except Exception as exc:
            status = "error"
            result = {"error": str(exc)}
            summary = f"Error: {exc}"

        duration_ms = round((time.perf_counter() - started) * 1000)
        return {
            "tool": name,
            "arguments": args,
            "status": status,
            "duration_ms": duration_ms,
            "summary": summary,
            "result": result,
            "citations": citations,
        }
