from __future__ import annotations

import json
import time
from typing import Any

import httpx

from config import Settings, TokenProvider
from tools import SYSTEM_PROMPT, ToolExecutor, openai_chat_tools


class ChatService:
    """Text chat orchestrator backed by Microsoft Foundry GPT-5 + shared RAG & action tools."""

    def __init__(
        self,
        settings: Settings,
        token_provider: TokenProvider,
        tool_executor: ToolExecutor,
    ) -> None:
        self.settings = settings
        self.tokens = token_provider
        self.tools = tool_executor

    async def chat(
        self,
        messages: list[dict[str, Any]],
        max_tool_rounds: int = 5,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        conversation: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        for msg in messages[-16:]:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role in ("user", "assistant") and content:
                conversation.append({"role": role, "content": content})

        tool_traces: list[dict[str, Any]] = []
        citations_by_id: dict[str, dict[str, Any]] = {}
        total_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        reply_text = ""

        url = (
            f"{self.settings.openai_endpoint}/openai/deployments/"
            f"{self.settings.chat_deployment}/chat/completions?api-version=2025-04-01-preview"
        )
        tools_payload = openai_chat_tools()

        async with httpx.AsyncClient() as client:
            for _ in range(max_tool_rounds):
                token = self.tokens.get_token("https://cognitiveservices.azure.com/.default")
                payload = {
                    "messages": conversation,
                    "tools": tools_payload,
                    "tool_choice": "auto",
                    "max_completion_tokens": 1800,
                }
                resp = await client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=60.0,
                )
                resp.raise_for_status()
                data = resp.json()

                usage = data.get("usage") or {}
                for key in total_usage:
                    total_usage[key] += int(usage.get(key, 0))

                choice = data["choices"][0]
                assistant_msg = choice["message"]
                tool_calls = assistant_msg.get("tool_calls") or []

                if not tool_calls:
                    reply_text = assistant_msg.get("content") or ""
                    break

                conversation.append(
                    {
                        "role": "assistant",
                        "content": assistant_msg.get("content"),
                        "tool_calls": tool_calls,
                    }
                )

                for call in tool_calls:
                    fn = call["function"]
                    exec_out = await self.tools.execute(fn["name"], fn.get("arguments", "{}"))
                    for cite in exec_out["citations"]:
                        citations_by_id[cite["chunk_id"]] = cite
                    tool_traces.append(
                        {
                            "id": call["id"],
                            "tool": exec_out["tool"],
                            "arguments": exec_out["arguments"],
                            "status": exec_out["status"],
                            "duration_ms": exec_out["duration_ms"],
                            "summary": exec_out["summary"],
                            "result": exec_out["result"],
                        }
                    )
                    conversation.append(
                        {
                            "role": "tool",
                            "tool_call_id": call["id"],
                            "content": json.dumps(exec_out["result"]),
                        }
                    )

        return {
            "reply": reply_text,
            "citations": list(citations_by_id.values()),
            "tool_traces": tool_traces,
            "model": self.settings.chat_deployment,
            "usage": total_usage,
            "latency_ms": round((time.perf_counter() - started) * 1000),
        }
