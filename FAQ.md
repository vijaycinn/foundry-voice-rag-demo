# Architecture & Implementation FAQ

Frequently asked technical questions for customers and solution engineers evaluating or deploying the **Microsoft Foundry Agent Voice & Retrieval-Augmented Generation (RAG) Assistant**.

---

## Voice & Microsoft Foundry Agents

### 1. Why is there a Container App WebSocket proxy instead of connecting the browser directly to Microsoft Foundry?
Browser `WebSocket` APIs cannot set a custom `Authorization: Bearer <token>` header during the handshake, Microsoft Foundry voice routes do not accept bearer tokens via `Sec-WebSocket-Protocol`, and our Foundry resource enforces keyless authentication (`disableLocalAuth: true`). Routing browser traffic through the Azure Container App proxy lets the backend authenticate with its **System-Assigned Managed Identity** so zero API keys or bearer tokens ever reach the browser.

- Reference: [Voice agent WebSocket API reference](https://learn.microsoft.com/azure/foundry/reference/voice-agent-websocket-api-reference)

### 2. Why does Voice Mode appear OFF on `foundry-voice-rag-agent` in the Foundry portal while live voice works?
This reference architecture uses **Pattern 1 (Voice Live with Foundry Agent Service)**: `foundry-voice-rag-agent` is a standard **`kind: prompt`** agent so **one** versioned agent serves both stateless HTTP Text Chat (`/openai/v1/responses`) and real-time Voice Live (`/voice-live/realtime?agent-name=...`). Voice Live sits in front of the agent to handle speech recognition, semantic Voice Activity Detection (VAD), barge-in interruption, and High-Definition Neural text-to-speech, which is why Voice Mode shows OFF on the prompt agent definition itself.

- Reference: [Compare and migrate to Microsoft Foundry voice agents](https://learn.microsoft.com/azure/foundry/agents/how-to/migrate-from-voice-live)

### 3. If we create a Foundry Voice Agent (`kind: voice`, Voice Mode = ON), does text interaction still work?
Core Microsoft Foundry voice-based prompt agents are **Generally Available (GA)**. They expose a real-time WebSocket protocol (`/agents/{name}/endpoint/protocols/voice`) rather than stateless HTTP `/openai/v1/responses` calls.
- **Typed text inside the WebSocket:** **Yes** — clients can send `conversation.item.create` (`input_text`) + `response.create` over the voice agent's WebSocket.
- **Stateless HTTP text chat:** **No** — if you want text-only users to avoid opening a Voice Live WebSocket session (and its session usage), pair a `kind: voice` agent for voice with a `kind: prompt` agent for text, both connected to the same Azure AI Search index and Model Context Protocol (MCP) server.

- Reference: [Agents in Microsoft Foundry — How voice-based agents work](https://learn.microsoft.com/azure/foundry/agents/overview#how-voice-based-agents-work)

---

## Azure AI Search, Foundry IQ & RAG

### 4. Who executes RAG retrieval and tool calls—the Container App or Microsoft Foundry?
**Microsoft Foundry Agent Service** executes both natively on the server side:
- Foundry queries **Azure AI Search** directly using the **Foundry Project Managed Identity** (`Search Index Data Reader`).
- Foundry invokes enterprise action tools directly over **Streamable HTTP MCP** (`/mcp`).
- The web Container App holds **zero Azure AI Search code, keys, or Role-Based Access Control (RBAC) assignments**, enforcing strict separation of privilege.

### 5. Where does the Azure AI Search source data come from, and why are Data Sources / Indexers empty in Azure Portal?
The 4 sample Markdown knowledge documents (`data/*.md`) are chunked into 16 passages, embedded into 1,536-dimensional vectors with `text-embedding-3-small`, and uploaded via the **Azure AI Search Push API** (`scripts/index_documents.py`). Because no scheduled pull indexer was created, **Data sources** and **Indexers** appear empty in the Azure Portal.
- To visually inspect the indexed chunks and source filenames (`source_file`, `title`, `section`, `content`), open your Azure AI Search service → **Search management → Indexes → `foundry-voice-rag-index` → Search explorer**.
- For turnkey managed ingestion in production (Azure Blob Storage, Azure SQL, Cosmos DB), use **Import and vectorize data** in Azure AI Search.

### 6. Why does Azure AI Search appear under `Tools` in the Foundry portal rather than `Knowledge`?
In the Microsoft Foundry portal:
- **Tools** lists project-level service connections (such as an `Azure AI search` connection to the Search service). The specific index (`foundry-voice-rag-index`) is bound inside **Agents → `foundry-voice-rag-agent`**.
- **Knowledge** specifically displays **Foundry IQ Knowledge Bases** (multi-source agentic retrieval wrappers).

### 7. What is the difference between `Build → Knowledge` (Foundry IQ) and `Agent → Tools → Azure AI Search`?

| Dimension | `Build → Knowledge` (Foundry IQ Knowledge Base) | `Agent → Tools → Azure AI Search` (used in this demo) |
| --- | --- | --- |
| **Scope** | Wraps 1+ **Knowledge Sources** (SharePoint, Blob, OneLake, Web, Search indexes). | Binds directly to **one tuned Azure AI Search index**. |
| **Ingestion** | Managed chunking, embeddings, and scheduled indexers. | Full control over custom schema, chunking, and push/CI-CD pipelines. |
| **Retrieval** | **Agentic retrieval** (LLM query planning across parallel sub-queries + reranking). | Direct index query (`semantic`, `vector`, or hybrid) with lower voice latency. |
| **Permissions** | Built-in Access Control List (ACL) sync, Microsoft Purview sensitivity labels, and caller Entra ID pass-through. | Application/index-level filtering via OData `filter` expressions. |
| **Reuse** | Shared across multiple Foundry agents and Microsoft Copilot Studio. | Configured per agent version. |

- Reference: [What is Foundry IQ?](https://learn.microsoft.com/azure/foundry/agents/concepts/what-is-foundry-iq)

---

## Model Context Protocol (MCP) & Live Action Tools

### 8. What is `enterprise_tools` (MCP), and how does it work alongside Voice Live?
Think of the three layers separately:
- **Voice Live** = *ears & mouth* (real-time audio streaming, noise suppression, VAD, barge-in, HD neural voice).
- **Azure AI Search** = *read-only knowledge* (policies, Service-Level Agreements, procurement rules, architecture guides).
- **`enterprise_tools` (MCP)** = *hands* (live action tools: `lookup_service_ticket`, `create_service_ticket`, and `estimate_azure_deployment`), invoked directly by Microsoft Foundry during both voice and text turns.

### 9. Where is the MCP server hosted, and where do the tickets live?
- **Hosting (demo):** Co-hosted inside the same Azure Container App (`ca-foundry-voice-demo`) as a stateless Streamable HTTP JSON-RPC 2.0 endpoint at `POST /mcp` (`app/backend/mcp_server.py`).
- **Ticket store (demo):** Pre-seeded in-memory Python store (`SR-1042`–`SR-1045`) that supports live creation (`SR-1046+`) with automatic Priority-to-SLA calculation and instant visibility in the **Live Data** tab. State resets on container restart.
- **Production pattern:** Host standalone MCP servers (Azure Container Apps, Azure Functions, or **Azure API Management's MCP gateway**) fronting ServiceNow, Jira, Dynamics 365, Azure SQL, or Cosmos DB with Entra ID authentication—no changes required on the Foundry Agent or Voice Live side.

---

## Security, Compliance & Cloud Availability

### 10. How does this architecture apply to Public Sector / Government Community Cloud (GCC) vs. GCC High?
- **Microsoft 365 GCC** organizations host Azure workloads in **Commercial Azure** (`portal.azure.com`). Deploying Microsoft Foundry in supported US regions (`westus`, `eastus2`, `centralus`, `westus2`, `westus3`) with US Data Zone processing keeps inference inside the US data boundary.
- **Azure Government (GCC High / DoD)** has separate regional availability for Microsoft Foundry models and Voice Live; verify current service parity on Microsoft Learn before targeting sovereign clouds.

- Reference: [Supported regions for Azure Speech / Voice Live](https://learn.microsoft.com/azure/ai-services/speech-service/regions#regions)
