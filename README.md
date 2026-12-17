# Microsoft Foundry Voice & Retrieval-Augmented Generation (RAG) Assistant

A customer-ready conversational web application built on **Pattern 1 — Native Microsoft Foundry Agent Service**, combining **Voice Live Agent Mode** and **Foundry Responses API text chat** against a **single versioned Foundry Agent** (`foundry-voice-rag-agent`) that natively owns **Azure AI Search Retrieval-Augmented Generation (RAG)** and **Streamable HTTP Model Context Protocol (MCP) tools**.

Loosely inspired by the [Azure-Samples VoiceRAG pattern](https://github.com/Azure-Samples/aisearch-openai-rag-audio), modernized so **Microsoft Foundry Agent Service** executes RAG and tools server-side while the Container App acts purely as a thin web UI, Entra ID WebSocket auth proxy, and `/mcp` enterprise tool endpoint.

---

## Capabilities Demonstrated

| Capability | How It Works |
| --- | --- |
| **Single Native Foundry Agent** | One versioned prompt agent (`foundry-voice-rag-agent`, defined in `foundry/agent.json`) inside your Microsoft Foundry project owns system instructions, `gpt-5` reasoning, Azure AI Search RAG, and remote MCP tools. |
| **Voice Live Agent Mode** | Browser `AudioWorklet` captures 24 kHz 16-bit Linear PCM (`pcm16`) audio and streams through the thin Container App auth proxy directly to Microsoft Foundry Voice Live (`?agent-name=foundry-voice-rag-agent&agent-project-name=<project>`) with Azure deep noise suppression, server echo cancellation, semantic Voice Activity Detection (VAD), HD Neural Voices, and instant barge-in. |
| **Unified Text Chat (Responses API)** | Text chat calls the exact same Foundry Agent via `POST /api/projects/<project>/openai/v1/responses` (`agent_reference`), surfacing native Foundry tool traces (`foundry.azure_ai_search`, `enterprise_tools.*`) and grounding citations. |
| **Foundry-Managed RAG (Foundry IQ)** | Microsoft Foundry queries Azure AI Search (`foundry-voice-rag-index`) directly using the **Foundry Project Managed Identity** — the web container has zero Azure AI Search code, keys, or RBAC roles. |
| **Foundry-Managed MCP Tools** | The Container App exposes a lightweight stateless Streamable HTTP MCP server at `POST /mcp` (`lookup_service_ticket`, `create_service_ticket`, `estimate_azure_deployment`) invoked directly by Microsoft Foundry Agent Service with `require_approval: "never"`. |
| **Interactive Architecture Schematic** | Dedicated **Architecture Schematic** tab embedding a validated interactive Archify schematic (`docs/foundry-voice-rag.architecture.json` → `/architecture-schematic.html`) with Guided Views (`01`–`04`), Play Story, Live Trace animation, zoom/pan, and a full-screen presentation enlargement modal. |
| **Built-In Architecture FAQ** | Dedicated **FAQ** tab in the UI (and [`FAQ.md`](./FAQ.md) in this repository) answering common customer questions on Voice Live vs. Foundry Voice Agents, Foundry IQ vs. direct Azure AI Search, MCP hosting, and Public Sector GCC guidance. |
| **Zero-Secret Keyless Security** | All Azure authentication runs server-side via `DefaultAzureCredential` (Azure CLI locally; System-Assigned Managed Identity in Azure Container Apps). No API keys or bearer tokens ever reach the browser. |

---

## Architecture

```mermaid
flowchart LR
    User["Browser Client\nReact + TypeScript + PCM16 AudioWorklets\n(Text Chat & Live Microphone)"]
    ACA["Azure Container Apps\nThin UI · Entra ID WSS Proxy · /mcp Server"]
    VL["Microsoft Foundry Voice Live\nAgent Mode · Ava HD Neural Voice"]
    Agent["Microsoft Foundry Agent\nfoundry-voice-rag-agent (gpt-5)"]
    Search["Azure AI Search (Foundry IQ)\nfoundry-voice-rag-index"]

    User <-->|"HTTPS + WebSocket (No Keys)"| ACA
    ACA <-->|"WSS Auth Proxy (agent-name)"| VL
    ACA <-->|"Responses API (agent_reference)"| Agent
    VL <-->|"Native Agent Binding"| Agent
    Agent <-->|"Project Managed Identity"| Search
    Agent <-->|"Streamable HTTP MCP (/mcp)"| ACA
```

---

## Prerequisites

- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) (`az`) and [Azure Developer CLI](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd) (`azd`) for one-command deployment
- [Python 3.11+](https://www.python.org/downloads/) (for document indexing and optional local development)
- [Node.js 20+](https://nodejs.org/) (for optional local frontend development)
- An Azure subscription with permission to deploy Microsoft Foundry, Azure AI Search, Azure Container Apps, and Role-Based Access Control (RBAC) assignments
- **Region guidance**: Deploy the Microsoft Foundry resource in a region supporting the Voice Live API (for example, `westus`, `eastus2`, `centralus`, `westus2`, or `westus3`). See [Supported regions for Azure Speech / Voice Live](https://learn.microsoft.com/azure/ai-services/speech-service/regions#regions).
- **Government Cloud note**: Microsoft 365 Government Community Cloud (GCC) organizations host Azure workloads in Commercial Azure and can use US Data Zone models (`gpt-realtime-2.1-datazone`) in supported US regions to keep inference within the US data boundary. Azure Government (GCC High / DoD) has separate service availability.

---

## Option A: Deploy a Fresh Environment with Azure Developer CLI (`azd`)

Provisions a complete, keyless environment (Microsoft Foundry account + project + `gpt-5` & `text-embedding-3-small`, Azure AI Search Basic with Entra ID enabled, Azure Container Registry, Log Analytics, Azure Container Apps, and all RBAC assignments):

```bash
git clone https://github.com/vijaycinn/foundry-voice-rag-demo.git
cd foundry-voice-rag-demo

azd auth login
az login
azd env new my-voice-rag-demo
azd up
```

After `azd up` finishes, index the sample knowledge base documents and register the Foundry Agent (`foundry-voice-rag-agent`) in your new Foundry project:

```bash
# Load endpoints from your azd environment
azd env get-values > .env

python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r app/backend/requirements.txt

# 1. Seed Azure AI Search index
python scripts/index_documents.py

# 2. Register versioned Foundry Agent wired to Azure AI Search + /mcp
python scripts/sync_foundry_agent.py
```

Open the printed `SERVICE_WEB_URI` HTTPS URL in your browser and test both Text Chat and **Start Live Voice**.

---

## Option B: Deploy Using Existing Microsoft Foundry & Azure AI Search Resources

If you already have a Microsoft Foundry resource (with `gpt-5` and `text-embedding-3-small` deployed), an Azure AI Search service, an Azure Container Registry, and a Log Analytics workspace, use the provided PowerShell deployment script:

```powershell
# 1. Enable Microsoft Entra ID authentication alongside API keys on your Azure AI Search service (one-time)
az search service update `
  --subscription <SUBSCRIPTION_ID> `
  -g <SEARCH_RG> -n <SEARCH_SERVICE_NAME> `
  --auth-options aadOrApiKey `
  --aad-auth-failure-mode http401WithBearerChallenge

# 2. Index the sample knowledge base documents
$env:AZURE_OPENAI_ENDPOINT = "https://<FOUNDRY_RESOURCE>.openai.azure.com"
$env:AZURE_SEARCH_ENDPOINT = "https://<SEARCH_SERVICE_NAME>.search.windows.net"
$env:AZURE_SEARCH_INDEX    = "foundry-voice-rag-index"
python scripts/index_documents.py

# 3. Build in Azure Container Registry, provision Container App, assign RBAC & deploy
.\scripts\deploy-existing.ps1 `
  -SubscriptionId "<SUBSCRIPTION_ID>" `
  -AppResourceGroup "<APP_RG>" `
  -SearchResourceGroup "<SEARCH_RG>" `
  -FoundryAccountName "<FOUNDRY_RESOURCE>" `
  -FoundryProjectName "<FOUNDRY_PROJECT>" `
  -SearchServiceName "<SEARCH_SERVICE_NAME>" `
  -AcrName "<ACR_NAME>" `
  -LogAnalyticsWorkspaceName "<LOG_ANALYTICS_WORKSPACE>"
```

---

## Option C: Run Locally

1. Copy `.env.example` to `app/backend/.env` and fill in your Microsoft Foundry and Azure AI Search endpoints.
2. Sign in with `az login` (your user needs `Cognitive Services User`, `Cognitive Services OpenAI User`, and `Search Index Data Reader`).
3. Start the backend and frontend:

```bash
# Terminal 1 — Python FastAPI backend (port 8000)
cd app/backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload --port 8000

# Terminal 2 — React + Vite frontend (port 5173, proxies /api and /realtime to :8000)
cd app/frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173).

---

## Live Demo Script (UI Actions to Try)

The default home screen of the web application includes this exact **5-step interactive demo script** with one-click buttons so presenters and customers can follow along directly in the UI (click **Clear** in the top bar at any time to return to the home script view):

| Step | UI Action | Prompt / Interaction to Try | What to Point Out to the Customer |
| --- | --- | --- | --- |
| **01 — Hybrid RAG + Citations** | Click **Run Step** on Step `01` (or click the `RAG: P1 & P2 SLA Targets` chip) | *"What are our IT Service Desk P1 and P2 response and resolution Service-Level Agreement targets, and how does VPN onboarding work?"* | Watch `search_knowledge_base` execute in the **Tools** tab, click any `[1]` citation pill under the reply, and inspect verbatim Azure AI Search passages and relevance scores in the **Citations** tab. |
| **02 — Live Tool Read** | Click **Run Step** on Step `02` (or `Tool: Live Ticket Lookup`) | *"Check the live status of service tickets SR-1042 and SR-1045."* | Switch to the **Tools** tab to inspect structured JSON arguments, millisecond latency, and the live ticket payload returned by `lookup_service_ticket`. |
| **03 — Live Tool Action (Write)** | Click **Run Step** on Step `03` (or `Tool: Create Ticket + SLA`) | *"Create a P2 high-priority ticket for Alex Rivera in Public Works for a GIS mobile sync outage."* | Switch to the **Live Data** tab and watch newly created ticket `SR-1046` appear immediately with automatically computed P2 SLA targets (1 hour response / 8 business hours resolution). |
| **04 — Bidirectional Voice Live + Barge-In** | Click **Start Voice** (or the green **Start Live Voice** button) and speak into your microphone | Say: *"What approvals are required for a forty thousand dollar software purchase?"* — then try interrupting the assistant mid-sentence, or ask *"Check status of ticket SR-1046."* | Highlights 24 kHz PCM16 streaming, Azure deep noise suppression, server Voice Activity Detection (VAD), instant barge-in, and real-time voice-triggered RAG & tool calls. Try switching between **Ava HD**, **Andrew HD**, and **Alloy** in the top-bar Voice selector, or typing a message while Voice Live is active to hear a spoken reply. |
| **05 — Interactive Architecture Schematic** | Click **Open Tab** on Step `05` (or the **Architecture Schematic** tab in the header) | Step through **Guided Views (`01`–`04`)**, click **Play Story**, toggle **Live** trace motion, and click **Enlarge Full Screen** (press `Esc` to close). | Lets you talk around every component—Browser AudioWorklets, Container App middle tier, Microsoft Foundry (`gpt-5` + Voice Live `gpt-realtime-2.1-datazone`), Azure AI Search hybrid index, and keyless Microsoft Entra ID Managed Identity Role-Based Access Control—without leaving the demo site. |

**Bonus Combined Prompt (RAG + Cost Estimator Tool):**
> *"Estimate the monthly Azure cost for a production deployment with 150 daily users and summarize our keyless security requirements."*
- Triggers both `estimate_azure_deployment` and `search_knowledge_base` in the same turn and synthesizes an itemized monthly cost breakdown alongside governance requirements.

---

## Replacing Sample Data With Your Own Documents

Drop your own `.md` files into `data/` and re-run:

```bash
python scripts/index_documents.py
```

The script chunks by Markdown `## ` heading, generates 1,536-dimensional embeddings with `text-embedding-3-small`, and merges/uploads them idempotently to your Azure AI Search index.

---

## Security & Role-Based Access Control (RBAC) Summary

| Principal | Target Resource | Role |
| --- | --- | --- |
| Container App Managed Identity | Microsoft Foundry Resource | `Foundry User`, `Cognitive Services User`, `Cognitive Services OpenAI User` |
| Container App Managed Identity | Azure Container Registry | `AcrPull` |
| Foundry Project Managed Identity | Azure AI Search Service | `Search Index Data Reader`, `Search Service Contributor` |

Notice the separation of privilege: the web Container App holds **no Azure AI Search RBAC**—only Microsoft Foundry queries your Search index directly.

## References

- [Microsoft Foundry Voice Live API documentation](https://learn.microsoft.com/azure/ai-services/speech-service/voice-live-how-to)
- [Azure AI Search hybrid vector and semantic search](https://learn.microsoft.com/azure/search/hybrid-search-overview)
- [Azure Container Apps WebSockets and Managed Identity](https://learn.microsoft.com/azure/container-apps/ingress-overview)
- [Original VoiceRAG inspiration sample (`Azure-Samples/aisearch-openai-rag-audio`)](https://github.com/Azure-Samples/aisearch-openai-rag-audio)
