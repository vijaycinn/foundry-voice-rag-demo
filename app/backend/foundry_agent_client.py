from __future__ import annotations

import json
import time
from typing import Any

import httpx

from config import Settings, TokenProvider


class FoundryAgentClient:
    """
    Thin client that invokes a versioned Microsoft Foundry Agent in a project via
    the Foundry Responses API (`POST /api/projects/{project}/openai/v1/responses`).

    Foundry Agent Service owns instructions, Azure AI Search RAG execution, and
    remote MCP tool execution — this client performs zero local RAG or tool loops.
    """

    def __init__(self, settings: Settings, token_provider: TokenProvider) -> None:
        self.settings = settings
        self.tokens = token_provider

    async def respond(
        self,
        messages: list[dict[str, Any]],
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        token = self.tokens.get_token("https://ai.azure.com/.default")
        url = f"{self.settings.project_endpoint}/openai/v1/responses"

        # If continuing a Foundry conversation, send only the latest user message;
        # otherwise pass recent turns as structured input.
        if conversation_id:
            latest = next(
                (m["content"] for m in reversed(messages) if m.get("role") == "user"),
                "",
            )
            payload: dict[str, Any] = {
                "agent_reference": {
                    "type": "agent_reference",
                    "name": self.settings.agent_name,
                },
                "conversation": conversation_id,
                "input": latest,
            }
        else:
            formatted = [
                {"role": m.get("role", "user"), "content": m.get("content", "")}
                for m in messages[-12:]
                if m.get("role") in ("user", "assistant") and m.get("content")
            ]
            payload = {
                "agent_reference": {
                    "type": "agent_reference",
                    "name": self.settings.agent_name,
                },
                "input": formatted,
            }

        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Foundry Responses API error ({resp.status_code}): {resp.text[:500]}"
                )
            data = resp.json()

        reply_parts: list[str] = []
        tool_traces: list[dict[str, Any]] = []
        citations: list[dict[str, Any]] = []
        seen_cites: set[str] = set()

        for item in data.get("output") or []:
            item_type = item.get("type", "")

            if item_type == "mcp_call":
                raw_args = item.get("arguments") or "{}"
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except json.JSONDecodeError:
                    parsed_args = {"raw": raw_args}

                raw_out = item.get("output")
                try:
                    parsed_out = json.loads(raw_out) if isinstance(raw_out, str) else raw_out
                except json.JSONDecodeError:
                    parsed_out = raw_out

                status = "error" if item.get("error") else "ok"
                tool_traces.append(
                    {
                        "id": item.get("id") or f"mcp-{len(tool_traces)}",
                        "tool": f"{item.get('server_label', 'mcp')}.{item.get('name', 'tool')}",
                        "arguments": parsed_args,
                        "status": status,
                        "duration_ms": 0,
                        "summary": f"Executed server-side by Foundry Agent ({item.get('status', status)})",
                        "result": parsed_out if status == "ok" else {"error": item.get("error")},
                    }
                )

            elif item_type in ("file_search_call", "azure_ai_search_call", "search_call"):
                queries = item.get("queries") or ([item.get("query")] if item.get("query") else [])
                results = item.get("results") or []
                tool_traces.append(
                    {
                        "id": item.get("id") or f"search-{len(tool_traces)}",
                        "tool": "foundry.azure_ai_search",
                        "arguments": {"queries": queries},
                        "status": "ok" if item.get("status") != "failed" else "error",
                        "duration_ms": 0,
                        "summary": f"Foundry Agent queried Azure AI Search directly ({len(results)} results)",
                        "result": {"queries": queries, "result_count": len(results)},
                    }
                )
                for idx, r in enumerate(results):
                    cid = str(r.get("file_id") or r.get("chunk_id") or r.get("id") or f"rag-{idx + 1}")
                    if cid in seen_cites:
                        continue
                    seen_cites.add(cid)
                    citations.append(
                        {
                            "chunk_id": cid,
                            "title": r.get("filename") or r.get("title") or "Azure AI Search Passage",
                            "section": r.get("section") or "Foundry IQ Grounding",
                            "category": r.get("category") or "Azure AI Search",
                            "source_file": r.get("source_file") or r.get("filename") or cid,
                            "content": r.get("text") or r.get("content") or "",
                            "score": round(float(r.get("score") or 1.0), 4),
                        }
                    )

            elif item_type == "message":
                for block in item.get("content") or []:
                    if block.get("type") in ("output_text", "text"):
                        text = block.get("text") or ""
                        if text:
                            reply_parts.append(text)
                        for idx, ann in enumerate(block.get("annotations") or []):
                            ann_type = ann.get("type", "")
                            cid = str(
                                ann.get("file_id")
                                or ann.get("url")
                                or ann.get("title")
                                or f"cite-{len(citations) + 1}"
                            )
                            if cid in seen_cites:
                                continue
                            seen_cites.add(cid)
                            citations.append(
                                {
                                    "chunk_id": cid,
                                    "title": ann.get("title")
                                    or ann.get("filename")
                                    or f"Foundry Grounding Citation {idx + 1}",
                                    "section": ann_type or "Azure AI Search",
                                    "category": "Foundry Agent RAG",
                                    "source_file": ann.get("filename") or ann.get("url") or cid,
                                    "content": ann.get("quote")
                                    or ann.get("text")
                                    or f"Grounded directly by Microsoft Foundry Agent from Azure AI Search ({ann.get('title') or cid}).",
                                    "score": 1.0,
                                }
                            )

        # Fallback if output_text shorthand exists
        reply_text = "\n\n".join(reply_parts).strip() or (data.get("output_text") or "").strip()
        conv_obj = data.get("conversation")
        returned_conv_id = (
            conv_obj.get("id") if isinstance(conv_obj, dict) else conv_obj
        )

        usage = data.get("usage") or {}
        return {
            "reply": reply_text,
            "citations": citations,
            "tool_traces": tool_traces,
            "model": f"{self.settings.agent_name} (Foundry Agent)",
            "response_id": data.get("id"),
            "conversation_id": returned_conv_id,
            "usage": {
                "prompt_tokens": int(usage.get("input_tokens", 0)),
                "completion_tokens": int(usage.get("output_tokens", 0)),
                "total_tokens": int(usage.get("total_tokens", 0)),
            },
            "latency_ms": round((time.perf_counter() - started) * 1000),
        }
