from __future__ import annotations

import os
import time
from dataclasses import dataclass
from dotenv import load_dotenv
from azure.identity import DefaultAzureCredential

load_dotenv()


@dataclass(frozen=True)
class Settings:
    foundry_endpoint: str
    foundry_project_name: str
    agent_name: str
    voice_live_api_version: str
    default_voice: str
    azure_region: str
    demo_title: str

    @property
    def foundry_host(self) -> str:
        return (
            self.foundry_endpoint.replace("https://", "")
            .replace("http://", "")
            .rstrip("/")
        )

    @property
    def project_endpoint(self) -> str:
        return f"{self.foundry_endpoint}/api/projects/{self.foundry_project_name}"

    @property
    def voice_live_agent_ws_url(self) -> str:
        return (
            f"wss://{self.foundry_host}/voice-live/realtime"
            f"?api-version={self.voice_live_api_version}"
            f"&agent-name={self.agent_name}"
            f"&agent-project-name={self.foundry_project_name}"
        )


def load_settings() -> Settings:
    foundry_ep = os.getenv(
        "AZURE_FOUNDRY_ENDPOINT",
        "https://ghcp-harness-poc-resource.services.ai.azure.com",
    ).rstrip("/")

    return Settings(
        foundry_endpoint=foundry_ep,
        foundry_project_name=os.getenv("AZURE_FOUNDRY_PROJECT_NAME", "ghcp-harness-poc"),
        agent_name=os.getenv("AZURE_FOUNDRY_AGENT_NAME", "foundry-voice-rag-agent"),
        voice_live_api_version=os.getenv(
            "AZURE_VOICE_LIVE_API_VERSION", "2026-01-01-preview"
        ),
        default_voice=os.getenv("AZURE_VOICE_NAME", "en-US-Ava:DragonHDLatestNeural"),
        azure_region=os.getenv("AZURE_FOUNDRY_REGION", "westus"),
        demo_title=os.getenv("DEMO_TITLE", "Foundry Voice & RAG Assistant"),
    )


class TokenProvider:
    """Thread-safe / async-friendly Entra ID bearer token cache."""

    def __init__(self) -> None:
        self._credential = DefaultAzureCredential()
        self._cache: dict[str, tuple[str, float]] = {}

    def get_token(self, scope: str = "https://ai.azure.com/.default") -> str:
        cached = self._cache.get(scope)
        now = time.time()
        if cached and cached[1] - now > 180:
            return cached[0]
        token = self._credential.get_token(scope)
        self._cache[scope] = (token.token, float(token.expires_on))
        return token.token
