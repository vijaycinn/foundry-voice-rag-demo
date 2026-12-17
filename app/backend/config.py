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
    openai_endpoint: str
    foundry_project_name: str
    chat_deployment: str
    embedding_deployment: str
    voice_live_model: str
    voice_live_api_version: str
    default_voice: str
    search_endpoint: str
    search_index: str
    search_api_key: str
    search_semantic_config: str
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
    def voice_live_ws_url(self) -> str:
        return (
            f"wss://{self.foundry_host}/voice-live/realtime"
            f"?api-version={self.voice_live_api_version}"
            f"&model={self.voice_live_model}"
        )


def load_settings() -> Settings:
    foundry_ep = os.getenv(
        "AZURE_FOUNDRY_ENDPOINT",
        "https://ghcp-harness-poc-resource.services.ai.azure.com",
    ).rstrip("/")
    openai_ep = os.getenv(
        "AZURE_OPENAI_ENDPOINT",
        foundry_ep.replace(".services.ai.azure.com", ".openai.azure.com"),
    ).rstrip("/")

    return Settings(
        foundry_endpoint=foundry_ep,
        openai_endpoint=openai_ep,
        foundry_project_name=os.getenv("AZURE_FOUNDRY_PROJECT_NAME", "ghcp-harness-poc"),
        chat_deployment=os.getenv("AZURE_CHAT_DEPLOYMENT", "gpt-5"),
        embedding_deployment=os.getenv(
            "AZURE_EMBEDDING_DEPLOYMENT", "text-embedding-3-small"
        ),
        voice_live_model=os.getenv(
            "AZURE_VOICE_LIVE_MODEL", "gpt-realtime-2.1-datazone"
        ),
        voice_live_api_version=os.getenv("AZURE_VOICE_LIVE_API_VERSION", "2025-10-01"),
        default_voice=os.getenv("AZURE_VOICE_NAME", "en-US-Ava:DragonHDLatestNeural"),
        search_endpoint=os.getenv(
            "AZURE_SEARCH_ENDPOINT",
            "https://aisearchrgaisquickstarteus2hfkmo941e86.search.windows.net",
        ).rstrip("/"),
        search_index=os.getenv("AZURE_SEARCH_INDEX", "foundry-voice-rag-index"),
        search_api_key=os.getenv("AZURE_SEARCH_API_KEY", ""),
        search_semantic_config=os.getenv("AZURE_SEARCH_SEMANTIC_CONFIG", "default"),
        azure_region=os.getenv("AZURE_FOUNDRY_REGION", "westus"),
        demo_title=os.getenv("DEMO_TITLE", "Foundry Voice & RAG Assistant"),
    )


class TokenProvider:
    """Thread-safe / async-friendly Entra ID bearer token cache."""

    def __init__(self) -> None:
        self._credential = DefaultAzureCredential()
        self._cache: dict[str, tuple[str, float]] = {}

    def get_token(self, scope: str = "https://cognitiveservices.azure.com/.default") -> str:
        cached = self._cache.get(scope)
        now = time.time()
        if cached and cached[1] - now > 180:
            return cached[0]
        token = self._credential.get_token(scope)
        self._cache[scope] = (token.token, float(token.expires_on))
        return token.token
