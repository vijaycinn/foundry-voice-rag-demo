"""
Idempotent Azure AI Search indexer for the Foundry Voice & RAG Assistant.

Chunks markdown documents under `data/` by section heading, generates 1,536-dim
embeddings via Microsoft Foundry (`text-embedding-3-small`) using Entra ID auth,
and uploads them to Azure AI Search with HNSW vector + semantic configuration.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import httpx
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"

CATEGORY_MAP = {
    "01-foundry-architecture-guide.md": "Architecture",
    "02-enterprise-it-security-policy.md": "Governance",
    "03-civic-employee-services-handbook.md": "Operations",
    "04-deployment-cost-and-sizing.md": "Cost",
}


def slugify(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", text.lower()).strip("-")[:48]


def chunk_markdown(path: Path) -> list[dict[str, str]]:
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    doc_title = path.stem
    for line in lines:
        if line.startswith("# "):
            doc_title = line[2:].strip()
            break

    sections: list[tuple[str, list[str]]] = []
    current_heading = "Overview"
    buf: list[str] = []

    for line in lines:
        if line.startswith("## "):
            if buf:
                sections.append((current_heading, buf))
            current_heading = line[3:].strip()
            buf = [line]
        else:
            buf.append(line)
    if buf:
        sections.append((current_heading, buf))

    chunks: list[dict[str, str]] = []
    category = CATEGORY_MAP.get(path.name, "General")
    file_slug = slugify(path.stem)

    for idx, (heading, body_lines) in enumerate(sections, start=1):
        content = "\n".join(body_lines).strip()
        if len(content) < 60:
            continue
        chunk_id = f"{file_slug}-{idx:02d}-{slugify(heading)}"[:100]
        chunks.append(
            {
                "chunk_id": chunk_id,
                "title": doc_title,
                "section": heading,
                "category": category,
                "source_file": path.name,
                "content": content,
            }
        )
    return chunks


def build_index_schema(index_name: str) -> dict:
    return {
        "name": index_name,
        "fields": [
            {"name": "chunk_id", "type": "Edm.String", "key": True, "filterable": True},
            {"name": "title", "type": "Edm.String", "searchable": True, "filterable": True},
            {"name": "section", "type": "Edm.String", "searchable": True, "filterable": True},
            {"name": "category", "type": "Edm.String", "searchable": True, "filterable": True, "facetable": True},
            {"name": "source_file", "type": "Edm.String", "filterable": True},
            {"name": "content", "type": "Edm.String", "searchable": True},
            {
                "name": "content_vector",
                "type": "Collection(Edm.Single)",
                "searchable": True,
                "dimensions": 1536,
                "vectorSearchProfile": "hnsw-cosine",
            },
        ],
        "vectorSearch": {
            "algorithms": [
                {
                    "name": "hnsw-alg",
                    "kind": "hnsw",
                    "hnswParameters": {"metric": "cosine", "m": 4, "efConstruction": 400, "efSearch": 500},
                }
            ],
            "profiles": [
                {"name": "hnsw-cosine", "algorithm": "hnsw-alg"}
            ],
        },
        "semantic": {
            "configurations": [
                {
                    "name": "default",
                    "prioritizedFields": {
                        "titleField": {"fieldName": "title"},
                        "prioritizedContentFields": [{"fieldName": "content"}],
                        "prioritizedKeywordsFields": [{"fieldName": "category"}, {"fieldName": "section"}],
                    },
                }
            ]
        },
    }


def main() -> None:
    openai_ep = os.getenv(
        "AZURE_OPENAI_ENDPOINT",
        "https://ghcp-harness-poc-resource.openai.azure.com",
    ).rstrip("/")
    embed_deployment = os.getenv("AZURE_EMBEDDING_DEPLOYMENT", "text-embedding-3-small")
    search_ep = os.getenv(
        "AZURE_SEARCH_ENDPOINT",
        "https://aisearchrgaisquickstarteus2hfkmo941e86.search.windows.net",
    ).rstrip("/")
    index_name = os.getenv("AZURE_SEARCH_INDEX", "foundry-voice-rag-index")
    search_key = os.getenv("AZURE_SEARCH_API_KEY", "")

    cred = DefaultAzureCredential()
    cog_token = cred.get_token("https://cognitiveservices.azure.com/.default").token

    search_headers = {"Content-Type": "application/json"}
    if search_key:
        search_headers["api-key"] = search_key
    else:
        search_token = cred.get_token("https://search.azure.com/.default").token
        search_headers["Authorization"] = f"Bearer {search_token}"

    with httpx.Client(timeout=30.0) as client:
        # 1. Create or update index
        idx_url = f"{search_ep}/indexes/{index_name}?api-version=2024-07-01"
        resp = client.put(idx_url, headers=search_headers, json=build_index_schema(index_name))
        if resp.status_code not in (200, 201, 204):
            print(f"Index create failed ({resp.status_code}): {resp.text}", file=sys.stderr)
            sys.exit(1)
        print(f"Index '{index_name}' ready ({resp.status_code}).")

        # 2. Chunk & embed all markdown docs
        md_files = sorted(DATA_DIR.glob("*.md"))
        all_chunks: list[dict] = []
        for path in md_files:
            all_chunks.extend(chunk_markdown(path))
        print(f"Prepared {len(all_chunks)} chunks from {len(md_files)} documents.")

        embed_url = (
            f"{openai_ep}/openai/deployments/{embed_deployment}/embeddings?api-version=2024-06-01"
        )
        texts = [f"{c['title']} — {c['section']}\n{c['content']}" for c in all_chunks]
        emb_resp = client.post(
            embed_url,
            headers={"Authorization": f"Bearer {cog_token}", "Content-Type": "application/json"},
            json={"input": texts},
        )
        emb_resp.raise_for_status()
        vectors = [item["embedding"] for item in emb_resp.json()["data"]]

        docs_payload = {
            "value": [
                {"@search.action": "mergeOrUpload", **chunk, "content_vector": vec}
                for chunk, vec in zip(all_chunks, vectors)
            ]
        }

        upload_url = f"{search_ep}/indexes/{index_name}/docs/index?api-version=2024-07-01"
        up_resp = client.post(upload_url, headers=search_headers, json=docs_payload)
        up_resp.raise_for_status()
        results = up_resp.json().get("value", [])
        succeeded = sum(1 for r in results if r.get("status"))
        print(f"Indexed {succeeded}/{len(all_chunks)} chunks into '{index_name}'.")


if __name__ == "__main__":
    main()
