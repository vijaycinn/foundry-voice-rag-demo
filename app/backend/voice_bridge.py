from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import websockets
from fastapi import WebSocket, WebSocketDisconnect

from config import Settings, TokenProvider

logger = logging.getLogger("voice_bridge")

OPENAI_VOICES = {"alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse"}


def build_voice_config(voice_name: str) -> Any:
    if voice_name in OPENAI_VOICES:
        return voice_name
    return {
        "name": voice_name,
        "type": "azure-standard",
        "temperature": 0.7,
    }


def build_agent_session_update(voice_name: str) -> dict[str, Any]:
    """
    Audio & turn-detection session settings for Voice Live Agent Mode.
    Instructions, Azure AI Search RAG, and MCP tools are owned natively by the
    Microsoft Foundry Agent (`foundry-voice-rag-agent`) — NOT configured here.
    """
    return {
        "type": "session.update",
        "session": {
            "modalities": ["text", "audio"],
            "voice": build_voice_config(voice_name),
            "input_audio_format": "pcm16",
            "output_audio_format": "pcm16",
            "input_audio_sampling_rate": 24000,
            "input_audio_noise_reduction": {"type": "azure_deep_noise_suppression"},
            "input_audio_echo_cancellation": {"type": "server_echo_cancellation"},
            "turn_detection": {
                "type": "azure_semantic_vad",
                "threshold": 0.5,
                "prefix_padding_ms": 300,
                "silence_duration_ms": 600,
                "create_response": True,
                "interrupt_response": True,
            },
        },
    }


class VoiceLiveBridge:
    """
    Thin Entra ID authenticated WebSocket proxy between the browser audio client
    and Microsoft Foundry Voice Live API in Agent Mode (`agent-name` + `agent-project-name`).

    Foundry Agent Service natively handles all RAG retrieval (Azure AI Search) and
    tool execution (MCP server) — this proxy performs zero local tool loops.
    """

    def __init__(self, settings: Settings, token_provider: TokenProvider) -> None:
        self.settings = settings
        self.tokens = token_provider

    async def handle_client(self, client_ws: WebSocket, voice_name: str | None = None) -> None:
        await client_ws.accept()
        selected_voice = voice_name or self.settings.default_voice

        try:
            token = self.tokens.get_token("https://ai.azure.com/.default")
        except Exception as exc:
            await client_ws.send_json(
                {"type": "extension.error", "message": f"Entra ID token acquisition failed: {exc}"}
            )
            await client_ws.close(code=1011)
            return

        upstream_url = self.settings.voice_live_agent_ws_url
        headers = {"Authorization": f"Bearer {token}"}

        try:
            async with websockets.connect(
                upstream_url,
                additional_headers=headers,
                max_size=16 * 1024 * 1024,
                open_timeout=20,
            ) as upstream_ws:
                await upstream_ws.send(json.dumps(build_agent_session_update(selected_voice)))
                await client_ws.send_json(
                    {
                        "type": "extension.connected",
                        "agent_name": self.settings.agent_name,
                        "voice": selected_voice,
                        "foundry_project": self.settings.foundry_project_name,
                    }
                )

                c2u = asyncio.create_task(self._client_to_upstream(client_ws, upstream_ws))
                u2c = asyncio.create_task(self._upstream_to_client(client_ws, upstream_ws))

                done, pending = await asyncio.wait(
                    {c2u, u2c}, return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                for task in done:
                    if not task.cancelled():
                        exc = task.exception()
                        if exc and not isinstance(exc, WebSocketDisconnect):
                            logger.warning("Voice bridge task error: %s", exc)
        except Exception as exc:
            logger.exception("Voice Live agent-mode connection error")
            try:
                await client_ws.send_json(
                    {"type": "extension.error", "message": f"Voice Live connection error: {exc}"}
                )
                await client_ws.close(code=1011)
            except Exception:
                pass

    async def _client_to_upstream(self, client_ws: WebSocket, upstream_ws: Any) -> None:
        while True:
            raw = await client_ws.receive_text()
            msg = json.loads(raw)
            msg_type = msg.get("type", "")

            if msg_type == "extension.change_voice":
                new_voice = msg.get("voice") or self.settings.default_voice
                await upstream_ws.send(
                    json.dumps(
                        {
                            "type": "session.update",
                            "session": {"voice": build_voice_config(new_voice)},
                        }
                    )
                )
                continue

            if msg_type == "extension.send_text":
                text = (msg.get("text") or "").strip()
                if not text:
                    continue
                await upstream_ws.send(
                    json.dumps(
                        {
                            "type": "conversation.item.create",
                            "item": {
                                "type": "message",
                                "role": "user",
                                "content": [{"type": "input_text", "text": text}],
                            },
                        }
                    )
                )
                await upstream_ws.send(json.dumps({"type": "response.create"}))
                continue

            await upstream_ws.send(raw)

    async def _upstream_to_client(self, client_ws: WebSocket, upstream_ws: Any) -> None:
        async for raw in upstream_ws:
            if isinstance(raw, bytes):
                continue
            await client_ws.send_text(raw)
