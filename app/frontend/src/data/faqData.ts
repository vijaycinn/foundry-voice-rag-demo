export interface FaqItem {
  id: string;
  category: "Voice & Agents" | "AI Search & RAG" | "MCP & Tools" | "Security & Cloud";
  question: string;
  answer: string;
  takeaway: string;
  docLabel?: string;
  docUrl?: string;
}

export const FAQ_ITEMS: FaqItem[] = [
  {
    id: "proxy-why",
    category: "Security & Cloud",
    question:
      "Why is there a Container App WebSocket proxy instead of connecting the browser directly to Microsoft Foundry?",
    answer:
      "Browser WebSocket APIs cannot attach custom Authorization: Bearer headers, Foundry voice endpoints reject bearer tokens passed via Sec-WebSocket-Protocol, and our Foundry resource disables local API keys (disableLocalAuth: true). The Container App authenticates server-side with its System-Assigned Managed Identity so zero secrets or tokens ever reach the browser.",
    takeaway: "Zero credentials in browser JavaScript; Managed Identity stays strictly server-side.",
    docLabel: "Voice agent WebSocket API reference",
    docUrl: "https://learn.microsoft.com/azure/foundry/reference/voice-agent-websocket-api-reference",
  },
  {
    id: "voice-mode-off",
    category: "Voice & Agents",
    question:
      "Why does Voice Mode appear OFF on foundry-voice-rag-agent in the Foundry portal while live voice works?",
    answer:
      "This demo implements Pattern 1 (Voice Live with Foundry Agent Service): foundry-voice-rag-agent is a single kind: prompt agent so both stateless HTTP Text Chat (/openai/v1/responses) and real-time Voice Live (/voice-live/realtime?agent-name=...) share one saved definition. Voice Live handles speech recognition, semantic VAD, barge-in, and HD Neural speech synthesis in front of the agent.",
    takeaway: "One saved prompt agent serves both text REST and Voice Live audio seamlessly.",
    docLabel: "Compare & migrate to Foundry voice agents",
    docUrl: "https://learn.microsoft.com/azure/foundry/agents/how-to/migrate-from-voice-live",
  },
  {
    id: "voice-kind-text",
    category: "Voice & Agents",
    question:
      "If we create a dedicated Foundry Voice Agent (kind: voice, Voice Mode = ON), does text interaction still work?",
    answer:
      "Core Foundry voice-based prompt agents are Generally Available (GA) and expose a real-time WebSocket protocol (/agents/{name}/endpoint/protocols/voice) instead of stateless HTTP Responses calls. Typed text works inside that WebSocket (via conversation.item.create + response.create), whereas pairing a kind: voice agent with a kind: prompt agent avoids Voice Live session charges for text-only users.",
    takeaway: "Voice agents accept typed text over WebSocket, not stateless HTTP REST.",
    docLabel: "How voice-based agents work",
    docUrl: "https://learn.microsoft.com/azure/foundry/agents/overview#how-voice-based-agents-work",
  },
  {
    id: "who-calls-tools",
    category: "MCP & Tools",
    question:
      "Who executes RAG retrieval and tool calls — the Container App or Microsoft Foundry Agent Service?",
    answer:
      "Microsoft Foundry Agent Service executes both natively on the server side. Foundry queries Azure AI Search directly using the Foundry Project Managed Identity (Search Index Data Reader) and calls enterprise action tools directly over Streamable HTTP MCP (/mcp). The Container App holds zero Azure AI Search code or RBAC permissions.",
    takeaway: "Strict separation of privilege: only Microsoft Foundry has Azure AI Search RBAC.",
  },
  {
    id: "search-source-data",
    category: "AI Search & RAG",
    question:
      "Where does the Azure AI Search source data come from, and why are Data Sources / Indexers empty in Azure Portal?",
    answer:
      "The 4 sample Markdown documents (data/*.md in GitHub) are chunked into 16 passages, embedded into 1,536-dim vectors with text-embedding-3-small, and uploaded via the Azure AI Search Push API (scripts/index_documents.py). Inspect all chunks and source_file metadata under Search management → Indexes → foundry-voice-rag-index → Search explorer. In production, use Import and vectorize data for managed Blob/SQL/Cosmos pull indexers.",
    takeaway: "Push API populates Indexes directly; Data Sources/Indexers are only for pull pipelines.",
  },
  {
    id: "tools-vs-knowledge-tab",
    category: "AI Search & RAG",
    question:
      "Why does our Azure AI Search service appear under Tools in the Foundry portal instead of Knowledge?",
    answer:
      "The Tools tab displays project-level service connections (such as aisearchrgaisquickstag6v944 for Azure AI Search), while the specific index (foundry-voice-rag-index) is configured on the agent itself. The Knowledge tab is dedicated to Foundry IQ Knowledge Bases (agentic retrieval wrappers).",
    takeaway: "Classic Search indexes live under Tools (service connection) + Agent (index binding).",
  },
  {
    id: "foundry-iq-vs-ai-search",
    category: "AI Search & RAG",
    question:
      "What is the difference between Build → Knowledge (Foundry IQ) vs. Agent → Tools → Azure AI Search?",
    answer:
      "Agent → Tools → Azure AI Search binds directly to one tuned Search index — GA, deterministic, and lowest latency for voice. Build → Knowledge (Foundry IQ Knowledge Base) wraps multiple Knowledge Sources (SharePoint, Blob, OneLake, Web, Search indexes) with managed ingestion, LLM-driven agentic multi-query planning, Microsoft Purview sensitivity labels, and document-level ACL security trimming.",
    takeaway: "Use direct AI Search for tuned low-latency indexes; use Foundry IQ for multi-source + ACLs.",
    docLabel: "What is Foundry IQ?",
    docUrl: "https://learn.microsoft.com/azure/foundry/agents/concepts/what-is-foundry-iq",
  },
  {
    id: "what-is-mcp",
    category: "MCP & Tools",
    question:
      "What is enterprise_tools (MCP), and how does it work alongside Voice Live?",
    answer:
      "Voice Live is the voice channel (ears & mouth: audio streaming, VAD, barge-in, HD neural voice). Azure AI Search provides read-only RAG knowledge. enterprise_tools is a stateless Streamable HTTP Model Context Protocol (MCP) server exposing lookup_service_ticket, create_service_ticket, and estimate_azure_deployment so Foundry can take live actions during both voice and text turns.",
    takeaway: "Voice Live = audio channel; AI Search = knowledge; MCP = live enterprise actions.",
  },
  {
    id: "where-mcp-and-tickets",
    category: "MCP & Tools",
    question:
      "Where is the enterprise_tools MCP server hosted, and where does ticket data come from?",
    answer:
      "For single-container simplicity, /mcp (app/backend/mcp_server.py) is co-hosted inside ca-foundry-voice-demo and backed by an in-memory ticket store pre-seeded with SR-1042 through SR-1045 (creating SR-1046+ live with auto-calculated SLAs). In production, host standalone MCP servers on Container Apps, Azure Functions, or Azure API Management's MCP gateway fronting ServiceNow, Jira, Dynamics 365, Azure SQL, or Cosmos DB.",
    takeaway: "Swap only the two Python handlers in mcp_server.py to connect ServiceNow or Jira.",
  },
  {
    id: "gcc-and-regions",
    category: "Security & Cloud",
    question:
      "How does this work for Public Sector / Government Community Cloud (GCC) vs. GCC High?",
    answer:
      "Microsoft 365 GCC customers host Azure workloads in Commercial Azure and can run Microsoft Foundry and Voice Live in supported US commercial regions (westus, eastus2, centralus, westus2, westus3) with US Data Zone processing. Azure Government (GCC High / DoD) has separate regional parity — verify current service availability on Microsoft Learn before targeting sovereign clouds.",
    takeaway: "M365 GCC uses Commercial Azure (US Data Zone); GCC High requires sovereign parity checks.",
    docLabel: "Supported regions for Voice Live",
    docUrl: "https://learn.microsoft.com/azure/ai-services/speech-service/regions#regions",
  },
];
