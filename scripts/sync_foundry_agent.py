"""
Idempotent Foundry Agent sync script for Pattern 1.

Creates or updates a versioned Microsoft Foundry prompt agent (`foundry-voice-rag-agent`)
directly inside the target Foundry project with:
  1. Native `azure_ai_search` tool bound to the project's AI Search connection
  2. Native `mcp` tool pointing at the Container App's `/mcp` Streamable HTTP endpoint

Authenticates via Microsoft Entra ID (`DefaultAzureCredential`).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = REPO_ROOT / "foundry" / "agent.json"


def main() -> None:
    foundry_ep = os.getenv(
        "AZURE_FOUNDRY_ENDPOINT",
        "https://ghcp-harness-poc-resource.services.ai.azure.com",
    ).rstrip("/")
    project = os.getenv("AZURE_FOUNDRY_PROJECT_NAME", "ghcp-harness-poc")
    search_conn_id = os.environ["AZURE_SEARCH_CONNECTION_ID"]
    search_index = os.getenv("AZURE_SEARCH_INDEX", "foundry-voice-rag-index")
    mcp_url = os.environ["MCP_SERVER_URL"]
    api_version = os.getenv("AZURE_FOUNDRY_AGENTS_API_VERSION", "2025-05-15-preview")

    raw = MANIFEST_PATH.read_text(encoding="utf-8")
    raw = (
        raw.replace("${AZURE_SEARCH_CONNECTION_ID}", search_conn_id)
        .replace("${AZURE_SEARCH_INDEX}", search_index)
        .replace("${MCP_SERVER_URL}", mcp_url)
    )
    manifest = json.loads(raw)
    agent_name = manifest["name"]

    token = DefaultAzureCredential().get_token("https://ai.azure.com/.default").token
    url = (
        f"{foundry_ep}/api/projects/{project}/agents/{agent_name}/versions"
        f"?api-version={api_version}"
    )

    body = {
        "description": manifest.get("description", ""),
        "definition": manifest["definition"],
    }

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json=body,
        )
        if resp.status_code not in (200, 201):
            print(f"Sync failed ({resp.status_code}): {resp.text}", file=sys.stderr)
            sys.exit(1)
        data = resp.json()
        print(
            f"Synced Foundry Agent '{data.get('name', agent_name)}' "
            f"version={data.get('version')} id={data.get('id')}"
        )


if __name__ == "__main__":
    main()
