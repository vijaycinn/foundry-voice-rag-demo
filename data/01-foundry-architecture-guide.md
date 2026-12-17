# Microsoft Foundry Voice & RAG Reference Architecture

## Overview

The Foundry Voice & RAG Accelerator demonstrates a modern, enterprise-ready conversational assistant supporting both **real-time bidirectional voice** and **rich text chat** over private organizational data.

It adapts the VoiceRAG middle-tier pattern for **Microsoft Foundry**, replacing browser-exposed API keys with server-side **Microsoft Entra ID** keyless authentication and **Voice Live API** streaming.

## Core Components

1. **Web Client (React + TypeScript + Web Audio API)**:
   - Captures microphone audio at 24 kHz PCM16 via an `AudioWorklet` processor and streams base64 audio chunks over WebSockets to the middle-tier backend.
   - Plays streamed assistant PCM16 audio via a dedicated playback `AudioWorklet` with immediate barge-in interruption when the user begins speaking.
   - Supports unified text chat, voice chat, clickable grounding citations, and live tool-execution inspection in a single interface.

2. **Middle-Tier Backend (Python FastAPI + Uvicorn)**:
   - Terminates client WebSocket (`/realtime`) and HTTP (`/api/chat`) connections so credentials never reach the browser.
   - Authenticates to Microsoft Foundry using `DefaultAzureCredential` (Azure CLI locally; System-Assigned Managed Identity in Azure Container Apps).
   - Executes server-side tools—including Azure AI Search hybrid retrieval, service-ticket lookup/creation, and deployment sizing estimates—for both voice and text turns.

3. **Microsoft Foundry (`AIServices` Resource & Project)**:
   - **Real-time Voice**: Uses the Microsoft Foundry **Voice Live API** (`gpt-realtime-2.1-datazone` or `gpt-4o`) with built-in server Voice Activity Detection (VAD), Azure deep noise suppression, server echo cancellation, and Azure High-Definition Neural Voices (for example, `en-US-Ava:DragonHDLatestNeural`).
   - **Text Reasoning & Tool Calling**: Uses `gpt-5` deployed in the Foundry project for structured markdown responses, multi-step tool calling, and grounded synthesis.
   - **Embeddings**: Uses `text-embedding-3-small` (1,536 dimensions) for vectorizing documents and user queries.

4. **Azure AI Search (Hybrid Vector + Semantic RAG)**:
   - Stores chunked organizational documents with vector embeddings (`HNSW` cosine similarity) alongside full-text fields.
   - Uses hybrid search (keyword + vector + semantic ranker where enabled) to retrieve top-K grounded passages with source titles, section headings, and chunk identifiers.

5. **Azure Container Apps**:
   - Hosts the unified frontend and backend container with HTTPS and native WebSocket support, scale-to-zero or min-replica warm pools, and Log Analytics diagnostics.

## Commercial Azure vs. Government Cloud Guidance

- **Microsoft 365 Government Community Cloud (GCC)** customers run their Azure infrastructure in **Commercial Azure** (`portal.azure.com`). Using US Data Zone models (such as `gpt-realtime-2.1-datazone`) in supported US regions (`westus`, `eastus2`, `centralus`, `westus2`, `westus3`) ensures prompts and responses remain inside the United States data boundary.
- **Azure Government (GCC High / DoD)** currently has narrower model and Voice Live availability; confirm regional service parity on Microsoft Learn before targeting sovereign clouds.
