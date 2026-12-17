from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import websockets
from fastapi import WebSocket, WebSocketDisconnect

from config import Settings, TokenProvider
from tools import SYSTEM_PROMPT, TOOL_DEFINITIONS, ToolExecutor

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


def build_session_update(voice_name: str) -> dict[str, Any]:
    return {
        "type": "session.update",
        "session": {
            "modalities": ["text", "audio"],
            "instructions": SYSTEM_PROMPT,
            "voice": build_voice_config(voice_name),
            "input_audio_format": "pcm16",
            "output_audio_format": "pcm16",
            "input_audio_sampling_rate": 24000,
            "input_audio_noise_reduction": {"type": "azure_deep_noise_suppression"},
            "input_audio_echo_cancellation": {"type": "server_echo_cancellation"},
            "input_audio_transcription": {"model": "azure-speech"},
            "turn_detection": {
                "type": "server_vad",
                "threshold": 0.5,
                "prefix_padding_ms": 300,
                "silence_duration_ms": 600,
                "create_response": True,
                "interrupt_response": True,
            },
            "tools": TOOL_DEFINITIONS,
            "tool_choice": "auto",
        },
    }


class VoiceLiveBridge:
    """
    Middle-tier WebSocket bridge between the browser audio client and Microsoft Foundry
    Voice Live API (loosely modeled on the Azure-Samples VoiceRAG RTMiddleTier pattern).
    Authenticates server-side via Microsoft Entra ID so zero credentials reach the browser.
    """

    def __init__(
        self,
        settings: Settings,
        token_provider: TokenProvider,
        tool_executor: ToolExecutor,
    ) -> None:
        self.settings = settings
        self.tokens = token_provider
        self.tools = tool_executor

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

        upstream_url = self.settings.voice_live_ws_url
        headers = {"Authorization": f"Bearer {token}"}

        try:
            async with websockets.connect(
                upstream_url,
                additional_headers=headers,
                max_size=16 * 1024 * 1024,
                open_timeout=20,
            ) as upstream_ws:
                await upstream_ws.send(json.dumps(build_session_update(selected_voice)))
                await client_ws.send_json(
                    {
                        "type": "extension.connected",
                        "model": self.settings.voice_live_model,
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
            logger.exception("Voice Live upstream connection error")
            try:
                await client_ws.send_json(
                    {"type": "extension.error", "message": f"Voice Live connection error: {exc}"}
                )
                await client_ws.close(code=1011)
            except Exception:
                pass

    async def _client_to_upstream(
        self, client_ws: WebSocket, upstream_ws: Any
    ) -> None:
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

            # Forward standard Realtime / Voice Live audio & control events directly
            await upstream_ws.send(raw)

    async def _upstream_to_client(
        self, client_ws: WebSocket, upstream_ws: Any
    ) -> None:
        async for raw in upstream_ws:
            if isinstance(raw, bytes):
                continue
            msg = json.loads(raw)
            msg_type = msg.get("type", "")

            if msg_type == "response.function_call_arguments.done":
                asyncio.create_task(
                    self._handle_tool_call(msg, client_ws, upstream_ws)
                )
                continue

            # Forward relevant events to browser
            await client_ws.send_text(raw)

    async def _handle_tool_call(
        self,
        msg: dict[str, Any],
        client_ws: WebSocket,
        upstream_ws: Any,
    ) -> None:
        call_id = msg.get("call_id", "")
        name = msg.get("name", "")
        arguments = msg.get("arguments", "{}")

        try:
            parsed_args = json.loads(arguments) if isinstance(arguments, str) else arguments
        except json.JSONDecodeError:
            parsed_args = {}

        await client_ws.send_json(
            {
                "type": "extension.tool_call.started",
                "call_id": call_id,
                "tool": name,
                "arguments": parsed_args,
            }
        )

        exec_out = await self.tools.execute(name, arguments)

        await client_ws.send_json(
            {
                "type": "extension.tool_call.completed",
                "call_id": call_id,
                "tool": exec_out["tool"],
                "arguments": exec_out["arguments"],
                "status": exec_out["status"],
                "duration_ms": exec_out["duration_ms"],
                "summary": exec_out["summary"],
                "result": exec_out["result"],
            }
        )

        if exec_out["citations"]:
            await client_ws.send_json(
                {
                    "type": "extension.citations",
                    "citations": exec_out["citations"],
                }
            )

        await upstream_ws.send(
            json.dumps(
                {
                    "type": "conversation.item.create",
                    "item": {
                        "type": "function_call_output",
                        "call_id": call_id,
                        "output": json.dumps(exec_out["result"]),
                    },
                }
            )
        )
        await upstream_ws.send(json.dumps({"type": "response.create"}))
